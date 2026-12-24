"""Coordinate automatic project maintenance and explicit hub-wide rebuilds."""

from itertools import batched

from .context import AnalyticsContext
from .extract.discovery import discover, projects
from .load.batches import commit_batch
from .load.metadata import register_project, stored_versions
from .models import Ingestion, Totals
from .transform import rebuild
from .transform.prepare import prepare_changes


def sync_project(ctx: AnalyticsContext) -> Ingestion:
    """Reconcile the scoped project's logs, including active conversations."""
    return ingest(ctx, project_only=True)


def update_analytics(ctx: AnalyticsContext) -> tuple[Ingestion, Totals]:
    """Collect finished logs across the hub and rebuild from the archive."""
    report = ingest(ctx)
    with ctx.writer() as db:
        return report, rebuild(db, report, ctx.check_stop)


def ingest(ctx: AnalyticsContext, *, project_only: bool = False) -> Ingestion:
    """Prepare up to 20 changes at a time outside the writer lock."""
    ctx.check_stop()
    report = Ingestion()
    for project in projects(ctx, report, project_only):
        with ctx.writer() as db:
            register_project(db, project)
            versions = stored_versions(db, project.project_id)

        documents = discover(ctx, project, report, versions, project_only)
        changes = prepare_changes(documents, report, project_only)
        for batch in batched(changes, 20):
            commit_batch(ctx, project, batch, report, project_only)
    return report
