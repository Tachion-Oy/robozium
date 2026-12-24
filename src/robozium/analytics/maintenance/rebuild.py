"""Rebuild analytics using only archived bytes and their original provenance."""

import sqlite3
from collections.abc import Callable

from ..database.connection import create_indexes, create_tables, schema
from ..load.facts import try_insert
from ..models import Ingestion, InvalidConversation, Totals
from ..transform.prepare import prepare
from .aggregates import refresh_project, refresh_tool, totals


def rebuild(
    db: sqlite3.Connection, report: Ingestion, check_stop: Callable[[], None]
) -> Totals:
    """Replace all derived tables in one transaction, even across schema changes."""
    with db:
        db.executescript(schema("reset.sql"))
        create_tables(db)
        rows = db.execute("SELECT raw_id FROM conversation_metadata ORDER BY raw_id").fetchall()
        for (raw_id,) in rows:
            check_stop()
            source, content = db.execute(
                "SELECT source_path, content FROM raw_conversations WHERE raw_id = ?", (raw_id,)
            ).fetchone()
            try:
                run = prepare(content)
            except InvalidConversation as error:
                report.report(source, f"{error}, preserved in archive")
                continue
            issue = try_insert(db, run)
            if issue:
                report.report(source, f"{issue}, preserved in archive")

        check_stop()
        create_indexes(db)
        refresh_project(db)
        refresh_tool(db)
        return totals(db)
