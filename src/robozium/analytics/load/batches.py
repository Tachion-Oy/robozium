"""Commit a project's prepared changes with one savepoint per conversation."""

import sqlite3

from robozium.project_identity import ensure_project_id

from ..context import AnalyticsContext
from ..extract.reader import verify_document
from ..models import Ingestion, InvalidConversation, ProjectSource
from ..transform.aggregates import BatchAggregates, tool_counts
from ..transform.prepare import ConversationChange
from .conversations import insert_conversation, replace_conversation


def commit_batch(
    ctx: AnalyticsContext, project: ProjectSource, batch: tuple[ConversationChange, ...],
    report: Ingestion, project_only: bool,
) -> None:
    with ctx.writer() as db:
        if ensure_project_id(ctx.sandbox.projects_dir / project.name) != project.project_id:
            report.report(project.name, "project identity changed")
            return

        aggregates = BatchAggregates()
        for change in batch:
            ctx.check_stop()
            doc = change.document
            previous = None
            if change.previous_digest is not None:
                assert doc.header is not None
                previous = tool_counts(db, doc.header.conversation_id)

            if not _save(db, ctx, change, report, project_only):
                continue
            if doc.header is None:
                report.report(doc.source_path, "invalid or unsupported log archived as raw bytes")
                continue

            aggregates.record(db, doc.header.conversation_id, previous)
            report.imported += 1
            if doc.interrupted:
                report.interrupted += 1

        aggregates.apply(db, project.project_id)


def _save(
    db: sqlite3.Connection, ctx: AnalyticsContext, change: ConversationChange,
    report: Ingestion, project_only: bool,
) -> bool:
    doc = change.document
    db.execute("SAVEPOINT conversation")
    try:
        if change.previous_digest is None:
            warning = insert_conversation(db, change)
            if warning and project_only:
                report.report(doc.source_path, warning)
        else:
            replace_conversation(db, change)
        verify_document(ctx.sandbox.resolved_root, doc)
    except (InvalidConversation, sqlite3.IntegrityError, OverflowError, OSError) as error:
        if not db.in_transaction:
            raise
        db.execute("ROLLBACK TO conversation")
        reason = "cannot read log safely" if isinstance(error, OSError) else str(error)
        report.report(doc.source_path, reason)
        return False
    finally:
        if db.in_transaction:
            db.execute("RELEASE conversation")
    return True
