"""Merge stable documents into the archive, replacing only a known live version."""

import sqlite3
from collections.abc import Callable, Iterable
from itertools import batched

from roboz.shed.sandbox import Sandbox

from ..extract.discovery import discover, projects
from ..models import (
    Conversation,
    Document,
    Ingestion,
    InvalidConversation,
    ProjectSource,
)
from ..transform import insert_facts, prepare
from ..transform.aggregates import refresh_project, refresh_tool
from .metadata import insert_metadata

BATCH_SIZE = 20


def register_project(db: sqlite3.Connection, project: ProjectSource) -> None:
    db.execute(
        """INSERT INTO dim_project (project_id, name, archived) VALUES (?, ?, ?)
           ON CONFLICT(project_id) DO UPDATE SET
               name = excluded.name, archived = excluded.archived""",
        (project.project_id, project.name, project.archived),
    )


def _tools(db: sqlite3.Connection, cid: str) -> set[int]:
    return {row[0] for row in db.execute(
        "SELECT DISTINCT tool_id FROM fact_tool_calls WHERE conversation_id = ?", (cid,)
    )}


def _replace_live(
    db: sqlite3.Connection, doc: Document, previous: tuple[int, str, int, str, str, str],
    versions: dict[str, str] | None,
) -> None:
    header = doc.header
    assert header is not None
    cid = header.conversation_id
    raw_id, digest, live, project_id, agent, started_at = previous
    if not live:
        raise InvalidConversation("content changed for an archived conversation ID")
    if versions is not None and versions.get(cid) != digest:
        raise InvalidConversation("stale conversation update")
    if (project_id, agent, started_at) != (doc.project.project_id, header.agent_name, header.started_at):
        raise InvalidConversation("live conversation identity changed")
    for table in ("fact_messages", "fact_llm_calls", "fact_tool_calls",
                  "dim_conversation", "conversation_metadata"):
        db.execute(f"DELETE FROM {table} WHERE conversation_id = ?", (cid,))
    db.execute(
        """UPDATE raw_conversations SET content = ?, sha256 = ?, source_path = ?,
           ingested_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE raw_id = ?""",
        (doc.content, doc.sha256, doc.source_path, raw_id),
    )


def _store(
    db: sqlite3.Connection, doc: Document, report: Ingestion,
    versions: dict[str, str] | None, tools: set[int],
) -> None:
    header = doc.header
    previous = None
    if header is not None:
        previous = db.execute(
            """SELECT raw_id, sha256, status = 'running' AND interrupted = 0,
                      project_id, agent, started_at
               FROM conversation_metadata JOIN raw_conversations USING (raw_id)
               WHERE conversation_id = ?""", (header.conversation_id,)
        ).fetchone()
        project_id = str(header.metadata.custom.project_id or doc.project.project_id)
        if (versions is not None or previous) and project_id != doc.project.project_id:
            raise InvalidConversation("log belongs to a different project")
        if previous and previous[1] == doc.sha256 and (not previous[2] or doc.active):
            report.unchanged += 1
            return
    affected = []
    if previous and header is not None:
        for dimension, facts, key in (
            ("dim_tool", "fact_tool_calls", "tool_id"),
            ("dim_model", "fact_llm_calls", "model_id"),
            ("dim_agent", "dim_conversation", "agent_id"),
        ):
            ids = db.execute(
                f"SELECT DISTINCT {key} FROM {facts} WHERE conversation_id = ?",
                (header.conversation_id,),
            ).fetchall()
            if dimension == "dim_tool":
                tools.update(row[0] for row in ids)
            affected.append((dimension, facts, key, ids))
        _replace_live(db, doc, previous, versions)
    else:
        db.execute(
            """INSERT INTO raw_conversations (content, sha256, source_path)
               VALUES (?, ?, ?) ON CONFLICT (sha256) DO NOTHING""",
            (doc.content, doc.sha256, doc.source_path),
        )
    if header is None:
        report.report(doc.source_path, "invalid or unsupported log archived as raw bytes")
        return
    raw_id, = db.execute("SELECT raw_id FROM raw_conversations WHERE sha256 = ?", (doc.sha256,)).fetchone()
    insert_metadata(db, raw_id, doc.project, header, doc.active)
    if versions is not None or previous:
        if versions is None:
            issue = insert_facts(db, prepare(doc.content))
        elif isinstance(header, Conversation):
            issue = insert_facts(db, header)
        else:
            issue = "invalid conversation"
        if issue:
            if previous or doc.active:
                raise InvalidConversation(issue)
            report.report(doc.source_path, f"{issue}, preserved in archive")
        for dimension, facts, key, ids in affected:
            db.executemany(
                f"DELETE FROM {dimension} WHERE {key} = ? AND NOT EXISTS "
                f"(SELECT 1 FROM {facts} WHERE {facts}.{key} = {dimension}.{key})", ids,
            )
        tools.update(_tools(db, header.conversation_id))
    report.imported += 1
    if header.status == "running" and not doc.active:
        report.interrupted += 1


def store_batch(
    db: sqlite3.Connection, documents: Iterable[Document], report: Ingestion,
    versions: dict[str, str] | None = None,
) -> None:
    """Isolate malformed updates and commit related aggregates with the batch."""
    tools: set[int] = set()
    changed_projects: set[str] = set()
    for doc in documents:
        db.execute("SAVEPOINT document")
        try:
            _store(db, doc, report, versions, tools)
            changed_projects.add(doc.project.project_id)
        except (InvalidConversation, sqlite3.IntegrityError, OverflowError) as error:
            db.execute("ROLLBACK TO document")
            report.report(doc.source_path, str(error))
        finally:
            db.execute("RELEASE document")
    for project_id in changed_projects:
        refresh_project(db, project_id)
    for tool_id in tools:
        refresh_tool(db, tool_id)


def ingest(db: sqlite3.Connection, sandbox: Sandbox, check_stop: Callable[[], None]) -> Ingestion:
    """Backfill inactive logs across the hub under the explicit rebuild's writer lock."""
    report = Ingestion()
    for project in projects(sandbox, report, check_stop):
        with db:
            register_project(db, project)
        for batch in batched(discover(sandbox, project, report, check_stop), BATCH_SIZE):
            with db:
                store_batch(db, batch, report)
    return report
