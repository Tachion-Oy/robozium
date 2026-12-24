"""Agent interface to the conversation archive."""

import sqlite3
from typing import Literal

from roboz.models import Empty, Message
from roboz.tooling.decorators import factory

from .context import AnalyticsContext
from .models import Ingestion, Totals
from .pipeline import update_analytics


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
