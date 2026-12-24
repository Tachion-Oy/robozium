"""Apply a prepared conversation in a single transaction."""

import sqlite3
from dataclasses import dataclass

from ..maintenance.aggregates import refresh_project, refresh_tool
from ..models import Document, Ingestion, InvalidConversation
from ..transform.prepare import PreparedConversation, prepare
from .archive import register_project, store
from .facts import try_insert


@dataclass(frozen=True)
class Change:
    document: Document
    previous: str | None
    facts: PreparedConversation | None = None
    issue: str | None = None


def prepare_change(document: Document, previous: str | None = None) -> Change:
    if document.header is None:
        return Change(document, previous)
    try:
        return Change(document, previous, prepare(document.content))
    except InvalidConversation as error:
        return Change(document, previous, issue=str(error))


def affected_tools(db: sqlite3.Connection, conversation_id: str) -> set[int]:
    return {
        row[0] for row in db.execute(
            "SELECT DISTINCT tool_id FROM fact_tool_calls WHERE conversation_id = ?",
            (conversation_id,),
        )
    }


def live_digest(db: sqlite3.Connection, cid: str) -> str | None:
    row = db.execute(
        """SELECT sha256 FROM conversation_metadata JOIN raw_conversations USING (raw_id)
           WHERE conversation_id = ? AND status = 'running' AND interrupted = 0""",
        (cid,),
    ).fetchone()
    return row[0] if row else None


def _replace_live(db: sqlite3.Connection, change: Change) -> None:
    doc = change.document
    header = doc.header
    assert header is not None
    cid = header.conversation_id
    project_id = str(header.metadata.custom.project_id or doc.project.project_id)
    row = db.execute(
        """SELECT raw_id FROM conversation_metadata
           WHERE conversation_id = ? AND project_id = ? AND agent = ? AND started_at = ?
           AND status = 'running' AND interrupted = 0""",
        (cid, project_id, header.agent_name, header.started_at),
    ).fetchone()
    if row is None:
        raise InvalidConversation("live conversation identity changed")
    for table in ("fact_messages", "fact_llm_calls", "fact_tool_calls", "dim_conversation"):
        db.execute(f"DELETE FROM {table} WHERE conversation_id = ?", (cid,))
    db.execute(
        """UPDATE raw_conversations SET content = ?, sha256 = ?, source_path = ?,
           ingested_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE raw_id = ?""",
        (doc.content, doc.sha256, doc.source_path, row[0]),
    )
    db.execute(
        """UPDATE conversation_metadata SET status = ?, ended_at = ?, interrupted = ?
           WHERE conversation_id = ?""",
        (header.status, header.ended_at, header.status == "running" and not doc.active, cid),
    )


def apply_change(db: sqlite3.Connection, change: Change, report: Ingestion) -> None:
    """Roll back an invalid live version while preserving finalized source bytes."""
    doc = change.document
    before = report.imported
    try:
        with db:
            _merge(db, change, report)
    except InvalidConversation as error:
        report.imported = before
        report.report(doc.source_path, str(error))


def _merge(db: sqlite3.Connection, change: Change, report: Ingestion) -> None:
    document = change.document
    header = document.header
    if document.active and (header is None or header.status != "running"):
        raise InvalidConversation("unstable active conversation")
    register_project(db, document.project)
    if header is None:
        store(db, document, report)
        return
    cid = header.conversation_id
    previous = live_digest(db, cid)
    if previous != change.previous:
        raise InvalidConversation("stale conversation update")
    tools: set[int] = set()
    if previous is not None:
        if previous == document.sha256 and document.active:
            report.unchanged += 1
            return
        tools = affected_tools(db, cid)
        _replace_live(db, change)
        report.imported += 1
        if header.status == "running" and not document.active:
            report.interrupted += 1
    elif not store(db, document, report):
        return

    issue = change.issue
    if change.facts is not None:
        issue = try_insert(db, change.facts)
    if issue:
        if document.active:
            raise InvalidConversation(issue)
        report.report(document.source_path, f"{issue}, preserved in archive")
    project_id = header.metadata.custom.project_id
    refresh_project(db, str(project_id) if project_id else document.project.project_id)
    for tool_id in tools | affected_tools(db, cid):
        refresh_tool(db, tool_id)
