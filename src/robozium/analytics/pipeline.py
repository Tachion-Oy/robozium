"""Run one hub-wide update under the archive's single-writer lock."""

from .context import AnalyticsContext
from .database.connection import archive
from .load.conversations import ingest
from .maintenance.rebuild import rebuild
from .models import Ingestion, Totals


def update_analytics(ctx: AnalyticsContext) -> tuple[Ingestion, Totals]:
    ctx.check_stop()
    with ctx.shared.writer(), archive(ctx.tool_data_dir) as db:
        report = ingest(db, ctx.sandbox, ctx.check_stop)
        ctx.check_stop()
        totals = rebuild(db, report, ctx.check_stop)
        return report, totals
