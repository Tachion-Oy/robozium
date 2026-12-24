"""Coordinate automatic project maintenance and explicit hub-wide rebuilds."""

from .context import AnalyticsContext
from .load.conversations import ingest
from .models import Ingestion, Totals
from .transform import rebuild


def sync_project(ctx: AnalyticsContext) -> Ingestion:
    """Reconcile the scoped project's logs, including active conversations."""
    return ingest(ctx, project_only=True)


def update_analytics(ctx: AnalyticsContext) -> tuple[Ingestion, Totals]:
    """Collect finished logs across the hub and rebuild from the archive."""
    report = ingest(ctx)
    with ctx.writer() as db:
        return report, rebuild(db, report, ctx.check_stop)
