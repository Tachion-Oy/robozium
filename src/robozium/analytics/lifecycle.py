"""Reconcile just the logs owned by exiting workers or left open at shutdown."""

import logging
import sqlite3
from pathlib import Path

from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox

from robozium.api.projects import Project

from .context import AnalyticsContext, AnalyticsSharedState
from .database.connection import archive
from .pipeline import sync_project

logger = logging.getLogger(__name__)


def finalize(
    sandbox: Sandbox, storage: Path, shared: AnalyticsSharedState, ids: frozenset[str]
) -> None:
    """Finalize even after cancellation, independently of the stopped agents' signals."""
    try:
        ctx = AnalyticsContext(sandbox, storage, EventPipe(), shared, writer_timeout=-1)
        report = sync_project(ctx, only=ids)
        if report.errors:
            logger.warning("Analytics finalization reported %d issues", report.errors)
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as error:
        logger.warning("Analytics finalization deferred (%s)", type(error).__name__)


def recover_analytics(
    storage: Path, shared: AnalyticsSharedState, interrupted: list[tuple[Project, set[str]]]
) -> None:
    """Also pick up finalized files written just before a previous process exited."""
    pending: dict[str, set[str]] = {}
    try:
        if (storage / "conversation_analytics/conversations.sqlite3").is_file():
            with shared.writer(), archive(storage) as db:
                for project_id, cid in db.execute(
                    """SELECT project_id, conversation_id FROM conversation_metadata
                       WHERE status = 'running' AND interrupted = 0"""
                ):
                    pending.setdefault(project_id, set()).add(cid)
    except (OSError, sqlite3.Error, ValueError) as error:
        logger.warning("Analytics recovery deferred (%s)", type(error).__name__)
    for project, ids in interrupted:
        if pending:
            try:
                ids.update(pending.get(project.ensure_id(), ()))
            except (OSError, ValueError):
                logger.warning("Cannot reconcile project identity")
                continue
        if ids:
            finalize(project.sandbox, storage, shared, frozenset(ids))
