"""Rebuild analytics using only archived bytes and their original provenance."""

import sqlite3
from collections.abc import Callable

from ..database import relations
from ..database.connection import (
    RESET_SCHEMA,
    create_indexes_and_views,
    create_tables,
    evaluation_sources,
    identifier,
    schema,
)
from ..models import Ingestion, InvalidConversation, Totals
from .aggregates import refresh_project, refresh_tools, totals
from .facts import insert_facts
from .prepare import prepare


def rebuild(
    db: sqlite3.Connection, report: Ingestion, check_stop: Callable[[], None]
) -> Totals:
    """Replace all derived tables in one transaction, even across schema changes."""
    with db:
        for source in evaluation_sources():
            if source.kind == "view":
                db.execute(f"DROP VIEW IF EXISTS {identifier(source.name)}")
        db.executescript(schema(RESET_SCHEMA))
        create_tables(db)
        refresh_project(db)
        rows = db.execute(f"SELECT raw_id FROM {relations.METADATA} ORDER BY raw_id").fetchall()
        for (raw_id,) in rows:
            check_stop()
            source, content = db.execute(
                f"SELECT source_path, content FROM {relations.RAW_LOGS} WHERE raw_id = ?", (raw_id,)
            ).fetchone()
            try:
                insert_facts(db, prepare(content))
            except InvalidConversation as error:
                report.report(source, f"{error}, preserved in archive")

        check_stop()
        create_indexes_and_views(db)
        refresh_tools(db)
        return totals(db)
