"""Rebuild analytics using only archived bytes and their original provenance."""

import sqlite3
from collections.abc import Callable

from pydantic import ValidationError

from ..database.connection import schema
from ..models import Conversation, Ingestion, Totals
from . import dimensions
from .llm_calls import insert_calls
from .messages import insert_messages
from .tool_calls import insert_tools


def rebuild(
    db: sqlite3.Connection, report: Ingestion, check_stop: Callable[[], None]
) -> Totals:
    """Replace all derived tables in one transaction, even across schema changes."""
    with db:
        db.executescript(schema("dimensions.sql"))
        db.executescript(schema("facts.sql"))
        rows = db.execute("SELECT raw_id FROM conversation_metadata ORDER BY raw_id").fetchall()
        for (raw_id,) in rows:
            check_stop()
            source, content = db.execute(
                "SELECT source_path, content FROM raw_conversations WHERE raw_id = ?", (raw_id,)
            ).fetchone()
            try:
                run = Conversation.model_validate_json(content)
            except ValidationError:
                report.report(source, "invalid messages or events, preserved in archive")
                continue
            run.runtime_events.sort(key=lambda event: event.sequence)
            db.execute("SAVEPOINT conversation")
            try:
                dimensions.conversation(db, run)
                linked = insert_tools(db, run)
                insert_messages(db, run, linked)
                insert_calls(db, run, linked)
            except (sqlite3.IntegrityError, OverflowError):
                db.execute("ROLLBACK TO conversation")
                report.report(source, "inconsistent messages or events, preserved in archive")
            db.execute("RELEASE conversation")

        check_stop()
        db.executescript(schema("indexes.sql"))
        db.execute(
            """DELETE FROM dim_project WHERE project_id GLOB 'legacy:*'
               AND NOT EXISTS (SELECT 1 FROM conversation_metadata m
                               WHERE m.project_id = dim_project.project_id)"""
        )
        db.execute(
            """UPDATE dim_project SET first_conversation_at = (
                   SELECT min(started_at) FROM conversation_metadata m
                   WHERE m.project_id = dim_project.project_id
               )"""
        )
        db.execute(
            """UPDATE dim_tool SET observed_llm_calls = (
                   SELECT count(*) FROM fact_tool_calls AS tool
                   JOIN fact_llm_calls USING (conversation_id, tool_call_id)
                   WHERE tool.tool_id = dim_tool.tool_id
               )"""
        )
        counts = db.execute(
            """SELECT (SELECT count(*) FROM dim_conversation),
                      (SELECT count(*) FROM fact_messages),
                      (SELECT count(*) FROM fact_tool_calls),
                      (SELECT count(*) FROM fact_llm_calls)"""
        ).fetchone()
        return Totals(*counts)
