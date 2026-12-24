"""Agent interface to the conversation archive."""

import logging
import sqlite3
from typing import Literal

from roboz.exceptions import ExternalCallCancelledError, ExternalCallInterruptedError
from roboz.models import NO_MESSAGE, All, Empty, Message, Str
from roboz.tooling.decorators import factory

from .context import AnalyticsContext
from .models import Ingestion, Totals
from .pipeline import sync_project, update_analytics

logger = logging.getLogger(__name__)


class UpdateResult(Empty):
    status: Literal["updated", "partial", "busy", "failed"]
    ingestion: Ingestion | None = None
    totals: Totals | None = None
    error: str | None = None


@factory
def update_conversation_analytics(
    input: Empty, messages: list[Message], ctx: AnalyticsContext
) -> UpdateResult:
    """Refresh the hub's evaluation database from all projects' finished conversations."""
    try:
        report, totals = update_analytics(ctx)
    except BlockingIOError:
        return UpdateResult(status="busy", error="Another update is running. Try again later.")
    except (OSError, sqlite3.Error, ValueError) as error:
        return UpdateResult(
            status="failed",
            error=(
                f"Analytics update failed ({type(error).__name__}). Check hub storage "
                "and permissions. Retry to pick up any logs already archived."
            ),
        )
    return UpdateResult(
        status="partial" if report.errors else "updated", ingestion=report, totals=totals
    )


@factory(default=True)
def sync_project_analytics(
    input: All, messages: list[Message], ctx: AnalyticsContext
) -> Str:
    """Collect active and finished project conversations before native maintenance."""
    try:
        report = sync_project(ctx)
    except (ExternalCallCancelledError, ExternalCallInterruptedError):
        raise
    except Exception as error:
        logger.warning("Project analytics sync failed (%s)", type(error).__name__)
    else:
        if report.errors:
            logger.warning("Project analytics sync incomplete (errors=%d)", report.errors)
    return Str(value="Project analytics sync attempted", truncation=NO_MESSAGE)
