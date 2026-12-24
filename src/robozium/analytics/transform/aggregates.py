"""Maintain batch totals and recompute them from all facts on explicit rebuild."""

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


def tool_counts(db: sqlite3.Connection, conversation_id: str) -> dict[int, int]:
    """Include tools with zero calls so a replacement can remove unused dimensions."""
    return dict(db.execute(
        """SELECT tool.tool_id, count(llm.tool_call_id)
           FROM fact_tool_calls AS tool
           LEFT JOIN fact_llm_calls AS llm USING (conversation_id, tool_call_id)
           WHERE tool.conversation_id = ?
           GROUP BY tool.tool_id""",
        (conversation_id,),
    ))


def apply_tool_deltas(db: sqlite3.Connection, deltas: dict[int, int]) -> None:
    db.executemany(
        """UPDATE dim_tool SET observed_llm_calls = observed_llm_calls + ?
           WHERE tool_id = ?""",
        ((delta, key) for key, delta in deltas.items() if delta),
    )


def refresh_tools(db: sqlite3.Connection) -> None:
    db.execute(
        """UPDATE dim_tool SET observed_llm_calls = (
               SELECT count(*) FROM fact_tool_calls AS tool
               JOIN fact_llm_calls USING (conversation_id, tool_call_id)
               WHERE tool.tool_id = dim_tool.tool_id
           )"""
    )


def totals(db: sqlite3.Connection) -> Totals:
    counts = db.execute(
        """SELECT (SELECT count(*) FROM dim_conversation),
                  (SELECT count(*) FROM fact_messages),
                  (SELECT count(*) FROM fact_tool_calls),
                  (SELECT count(*) FROM fact_llm_calls)"""
    ).fetchone()
    return Totals(*counts)
