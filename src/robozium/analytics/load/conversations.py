"""Prepare stable logs outside the writer and commit bounded batches atomically."""

import os
import sqlite3
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import batched
from pathlib import Path

from roboz.runtime.persistence import active_marker_paths

from robozium.project_identity import ensure_project_id

from ..context import AnalyticsContext
from ..extract.discovery import discover, projects
from ..models import Document, Ingestion, InvalidConversation, ProjectSource, Version
from ..transform.aggregates import apply_tool_deltas, refresh_project, tool_counts
from ..transform.facts import insert_facts
from ..transform.prepare import PreparedConversation, prepare
from .metadata import insert_metadata


@dataclass(frozen=True)
class Change:
    document: Document
    previous: str | None
    facts: PreparedConversation | None


def _versions(ctx: AnalyticsContext, project: ProjectSource) -> dict[str, Version]:
    with ctx.writer() as db:
        db.execute(
            """INSERT INTO dim_project (project_id, name, archived) VALUES (?, ?, ?)
               ON CONFLICT(project_id) DO UPDATE SET
                   name = excluded.name, archived = excluded.archived
               WHERE name != excluded.name OR archived IS NOT excluded.archived""",
            (project.project_id, project.name, project.archived),
        )
        return {
            cid: Version(digest, bool(live))
            for cid, digest, live in db.execute(
                """SELECT conversation_id, sha256, status = 'running' AND interrupted = 0
                   FROM conversation_metadata JOIN raw_conversations USING (raw_id)
                   WHERE project_id = ?""",
                (project.project_id,),
            )
        }


def _changes(
    ctx: AnalyticsContext, project: ProjectSource, report: Ingestion, project_only: bool
) -> Iterator[Change]:
    versions = _versions(ctx, project)
    for doc in discover(ctx, project, report, versions, project_only):
        cid = Path(doc.source_path).stem
        version = versions.get(cid)
        header = doc.header
        if header is None:
            if version or doc.active:
                report.report(doc.source_path, "invalid conversation header")
            else:
                yield Change(doc, None, None)
            continue
        label = header.metadata.custom.project_id
        if header.conversation_id != cid or (label and str(label) != project.project_id):
            report.report(doc.source_path, "conversation or project identity mismatch")
            continue
        if doc.active and header.status != "running":
            report.skipped_active += 1
            if version:
                report.report(doc.source_path, "unstable replacement")
            continue
        try:
            facts = prepare(doc.content)
        except InvalidConversation as error:
            if project_only or version:
                report.report(doc.source_path, str(error))
            if version or doc.active:
                continue
            facts = None
        yield Change(doc, version.digest if version else None, facts)


def _check_file(ctx: AnalyticsContext, doc: Document) -> None:
    path = ctx.sandbox.resolved_root / doc.source_path
    if doc.header and doc.header.status == "running":
        agent = path.parents[3]
        markers = active_marker_paths(agent.parent, [agent.name])
        if doc.active != any(marker.stem == path.stem for marker in markers):
            raise InvalidConversation("activity changed during synchronization")
    current = path.lstat()
    if not os.path.samestat(doc.info, current) or current.st_ctime_ns != doc.info.st_ctime_ns:
        raise InvalidConversation("log changed during synchronization")


def _replace(db: sqlite3.Connection, change: Change) -> None:
    doc = change.document
    header = doc.header
    assert header is not None and change.facts is not None
    cid = header.conversation_id
    row = db.execute(
        """SELECT raw_id FROM conversation_metadata AS m JOIN raw_conversations USING (raw_id)
           JOIN dim_conversation USING (conversation_id) JOIN dim_agent USING (agent_id)
           WHERE conversation_id = ? AND m.project_id = ? AND m.started_at = ?
           AND name = ? AND agent_type = ? AND agent_family = ?
           AND m.status = 'running' AND m.interrupted = 0 AND sha256 = ?""",
        (cid, doc.project.project_id, header.started_at, *change.facts.agent, change.previous),
    ).fetchone()
    if row is None:
        raise InvalidConversation("stale conversation version or changed identity")
    models = db.execute(
        "SELECT DISTINCT model_id FROM fact_llm_calls WHERE conversation_id = ?", (cid,)
    ).fetchall()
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
        (header.status, header.ended_at, doc.interrupted, cid),
    )
    insert_facts(db, change.facts)
    db.executemany(
        """DELETE FROM dim_model WHERE model_id = ? AND NOT EXISTS
           (SELECT 1 FROM fact_llm_calls WHERE model_id = dim_model.model_id)""",
        models,
    )


def _store(
    db: sqlite3.Connection, change: Change, report: Ingestion, project_only: bool
) -> None:
    if change.previous is not None:
        _replace(db, change)
        return
    doc = change.document
    header = doc.header
    db.execute(
        """INSERT INTO raw_conversations (content, sha256, source_path)
           VALUES (?, ?, ?) ON CONFLICT (sha256) DO NOTHING""",
        (doc.content, doc.sha256, doc.source_path),
    )
    if header is None:
        return
    raw_id, = db.execute(
        "SELECT raw_id FROM raw_conversations WHERE sha256 = ?", (doc.sha256,)
    ).fetchone()
    insert_metadata(db, raw_id, doc.project, header, doc.interrupted)
    if change.facts:
        try:
            insert_facts(db, change.facts)
        except InvalidConversation as error:
            if doc.active:
                raise
            if project_only:
                report.report(doc.source_path, f"{error}, preserved in archive")


def _commit(
    ctx: AnalyticsContext, project: ProjectSource, batch: tuple[Change, ...],
    report: Ingestion, project_only: bool,
) -> None:
    with ctx.writer() as db:
        if ensure_project_id(ctx.sandbox.projects_dir / project.name) != project.project_id:
            report.report(project.name, "project identity changed")
            return
        deltas: Counter[int] = Counter()
        removed_tools: set[int] = set()
        added_metadata = False
        for change in batch:
            ctx.check_stop()
            doc = change.document
            previous: dict[int, int] = {}
            if change.previous is not None:
                assert doc.header is not None
                previous = tool_counts(db, doc.header.conversation_id)
            db.execute("SAVEPOINT conversation")
            try:
                _store(db, change, report, project_only)
                _check_file(ctx, doc)
            except (InvalidConversation, sqlite3.IntegrityError, OverflowError, OSError) as error:
                db.execute("ROLLBACK TO conversation")
                reason = "cannot read log safely" if isinstance(error, OSError) else str(error)
                report.report(doc.source_path, reason)
            else:
                if doc.header is None:
                    report.report(doc.source_path, "invalid or unsupported log archived as raw bytes")
                else:
                    current = tool_counts(db, doc.header.conversation_id)
                    deltas.subtract(previous)
                    deltas.update(current)
                    removed_tools.update(previous.keys() - current.keys())
                    if change.previous is None:
                        added_metadata = True
                    report.imported += 1
                    if doc.interrupted:
                        report.interrupted += 1
            db.execute("RELEASE conversation")
        if added_metadata:
            refresh_project(db, project.project_id)
        apply_tool_deltas(db, deltas)
        db.executemany(
            """DELETE FROM dim_tool WHERE tool_id = ? AND NOT EXISTS
               (SELECT 1 FROM fact_tool_calls WHERE tool_id = dim_tool.tool_id)""",
            ((key,) for key in removed_tools),
        )


def ingest(ctx: AnalyticsContext, *, project_only: bool = False) -> Ingestion:
    """Backfill finished logs or reconcile one project's active and finished logs."""
    ctx.check_stop()
    report = Ingestion()
    for project in projects(ctx, report, project_only):
        for batch in batched(_changes(ctx, project, report, project_only), 20):
            _commit(ctx, project, batch, report, project_only)
    return report
