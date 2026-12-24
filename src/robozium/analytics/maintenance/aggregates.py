"""Refresh only the affected dimensions or all rows after a rebuild."""

import sqlite3

from ..models import Totals


def refresh_project(db: sqlite3.Connection, project_id: str | None = None) -> None:
    query = """UPDATE dim_project SET first_conversation_at = (
                   SELECT min(started_at) FROM conversation_metadata m
                   WHERE m.project_id = dim_project.project_id
               )"""
    if project_id is None:
        db.execute(query)
    else:
        db.execute(query + " WHERE project_id = ?", (project_id,))


def refresh_tool(db: sqlite3.Connection, tool_id: int | None = None) -> None:
    query = """UPDATE dim_tool SET observed_llm_calls = (
                   SELECT count(*) FROM fact_tool_calls AS tool
                   JOIN fact_llm_calls USING (conversation_id, tool_call_id)
                   WHERE tool.tool_id = dim_tool.tool_id
               )"""
    if tool_id is None:
        db.execute(query)
    else:
        db.execute(query + " WHERE tool_id = ?", (tool_id,))


def totals(db: sqlite3.Connection) -> Totals:
    counts = db.execute(
        """SELECT (SELECT count(*) FROM dim_conversation),
                  (SELECT count(*) FROM fact_messages),
                  (SELECT count(*) FROM fact_tool_calls),
                  (SELECT count(*) FROM fact_llm_calls)"""
    ).fetchone()
    return Totals(*counts)
