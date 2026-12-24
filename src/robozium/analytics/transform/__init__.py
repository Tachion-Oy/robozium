"""Prepare one conversation and share its projection with explicit rebuilds."""

import sqlite3
from collections.abc import Callable

from pydantic import ValidationError

from ..database.connection import create_indexes, create_tables, schema
from ..models import Conversation, Ingestion, InvalidConversation, Totals
from . import dimensions
from .aggregates import refresh_project, refresh_tool, totals
from .llm_calls import insert_calls
from .messages import insert_messages
from .tool_calls import insert_tools


def prepare(content: bytes) -> Conversation | str:
    """Decode and order events before taking the writer lock, or return the validation issue."""
    try:
        run = Conversation.model_validate_json(content)
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        field = ".".join(map(str, issue["loc"]))
        return f"invalid {field} ({issue['type']})"
    run.runtime_events.sort(key=lambda event: event.sequence)
    return run


def insert_facts(db: sqlite3.Connection, run: Conversation | str) -> str | None:
    if isinstance(run, str):
        return run
    db.execute("SAVEPOINT facts")
    try:
        dimensions.conversation(db, run)
        outcomes = insert_tools(db, run)
        insert_messages(db, run, outcomes)
        insert_calls(db, run, outcomes.keys())
    except (InvalidConversation, sqlite3.IntegrityError, OverflowError) as error:
        db.execute("ROLLBACK TO facts")
        return str(error)
    finally:
        db.execute("RELEASE facts")
    return None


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
            issue = insert_facts(db, prepare(content))
            if issue:
                report.report(source, f"{issue}, preserved in archive")

        check_stop()
        create_indexes(db)
        refresh_project(db)
        refresh_tool(db)
        return totals(db)
