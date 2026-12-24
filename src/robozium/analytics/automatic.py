"""Deterministic project maintenance with no model or user interaction."""

import logging
import sqlite3

from roboz.models import NO_MESSAGE, All, Message, Str
from roboz.tooling.decorators import factory

from .context import AnalyticsContext
from .maintenance.retention import prune_logs

logger = logging.getLogger(__name__)


def _deferred(operation: str, error: Exception) -> Str:
    logger.warning("Deferred %s (%s)", operation, type(error).__name__)
    return Str(value=f"{operation}: deferred", truncation=NO_MESSAGE)


@factory(default=True)
def purge_logs(input: All, messages: list[Message], ctx: AnalyticsContext) -> Str:
    """Apply the project log limit to inactive conversations already archived."""
    try:
        count = prune_logs(ctx)
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as error:
        return _deferred("purge_logs", error)
    return Str(value=f"purge_logs: deleted={count}", truncation=NO_MESSAGE)
