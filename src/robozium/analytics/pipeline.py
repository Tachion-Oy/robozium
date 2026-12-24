"""Coordinate project maintenance and explicit hub-wide rebuilds."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from .context import AnalyticsContext
from .database.connection import archive
from .extract.discovery import discover
from .load.archive import register_project
from .load.conversations import ingest
from .load.incremental import apply_change, prepare_change
from .maintenance.rebuild import rebuild
from .models import Ingestion, ProjectSource, Totals


def update_analytics(ctx: AnalyticsContext) -> tuple[Ingestion, Totals]:
    ctx.check_stop()
    with ctx.shared.writer(), archive(ctx.tool_data_dir) as db:
        report = ingest(db, ctx.sandbox, ctx.check_stop)
        ctx.check_stop()
        totals = rebuild(db, report, ctx.check_stop)
        return report, totals


@contextmanager
def _project_writer(ctx: AnalyticsContext) -> Iterator[sqlite3.Connection]:
    ctx.check_stop()
    with ctx.shared.writer(timeout=ctx.writer_timeout), archive(ctx.tool_data_dir) as db:
        ctx.check_stop()
        yield db


def _versions(ctx: AnalyticsContext, project: ProjectSource) -> dict[str, tuple[str, bool]]:
    """Read the base versions before opening any logs, without holding a read transaction."""
    with _project_writer(ctx) as db, db:
        register_project(db, project)
        return {
            cid: (digest, bool(active))
            for cid, digest, active in db.execute(
                """SELECT conversation_id, sha256, status = 'running' AND interrupted = 0
                   FROM conversation_metadata JOIN raw_conversations USING (raw_id)
                   WHERE project_id = ?""",
                (project.project_id,),
            )
        }


def sync_project(ctx: AnalyticsContext, *, only: frozenset[str] | None = None) -> Ingestion:
    """Prepare changes one file at a time, serializing only the individual merges."""
    report = Ingestion()
    versions: dict[str, tuple[str, bool]] = {}
    for item in discover(
        ctx.sandbox, report, ctx.check_stop, project_only=True, include_active=True, only=only
    ):
        if isinstance(item, ProjectSource):
            versions = _versions(ctx, item)
            continue
        previous = None
        if item.header is not None:
            labels = item.header.metadata.custom
            if labels.project_id and str(labels.project_id) != item.project.project_id:
                report.report(item.source_path, "log belongs to a different project")
                continue
            version = versions.get(item.header.conversation_id)
            if version == (item.sha256, item.active):
                report.unchanged += 1
                continue
            if version and version[1]:
                previous = version[0]
        change = prepare_change(item, previous)
        with _project_writer(ctx) as db:
            apply_change(db, change, report)
    return report
