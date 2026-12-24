"""Synchronize one live project or explicitly rebuild the entire hub."""

from itertools import batched

from .context import AnalyticsContext
from .extract.discovery import discover, projects
from .load.conversations import BATCH_SIZE, ingest, register_project, store_batch
from .models import Ingestion, Totals
from .transform import rebuild


def update_analytics(ctx: AnalyticsContext) -> tuple[Ingestion, Totals]:
    with ctx.database(timeout=0) as db:
        report = ingest(db, ctx.sandbox, ctx.check_stop)
        ctx.check_stop()
        return report, rebuild(db, report, ctx.check_stop)


def sync_project(
    ctx: AnalyticsContext, *, timeout: float = 0.25, only: frozenset[str] | None = None
) -> Ingestion:
    """Snapshot base versions before reading files and serialize only the merges."""
    report = Ingestion()
    for project in projects(ctx.sandbox, report, ctx.check_stop, live=True):
        with ctx.database(timeout) as db, db:
            register_project(db, project)
            rows = db.execute(
                """SELECT conversation_id, sha256, status = 'running' AND interrupted = 0
                   FROM conversation_metadata JOIN raw_conversations USING (raw_id)
                   WHERE project_id = ?""", (project.project_id,)
            ).fetchall()
        versions = {cid: digest for cid, digest, live in rows if live}
        known = {digest: bool(live) for _, digest, live in rows}
        documents = discover(ctx.sandbox, project, report, ctx.check_stop, known=known, only=only)
        for batch in batched(documents, BATCH_SIZE):
            with ctx.database(timeout) as db, db:
                store_batch(db, batch, report, versions)
    return report
