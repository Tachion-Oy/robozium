"""Run one hub-wide update under the archive's single-writer lock."""

from collections.abc import Callable
from pathlib import Path

from roboz.shed.sandbox import Sandbox

from .database.connection import archive
from .load.conversations import ingest
from .models import Ingestion, Totals
from .transform import rebuild


def update_analytics(
    sandbox: Sandbox, tool_data_dir: Path, check_stop: Callable[[], None]
) -> tuple[Ingestion, Totals]:
    check_stop()
    with archive(tool_data_dir) as db:
        report = ingest(db, sandbox, check_stop)
        check_stop()
        totals = rebuild(db, report, check_stop)
        return report, totals
