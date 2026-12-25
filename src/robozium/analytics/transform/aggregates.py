"""Maintain batch totals and recompute them from all facts on explicit rebuild."""

import sqlite3
from collections import Counter

from ..models import Totals


class BatchAggregates:
    """Accumulate the contributions of successfully stored conversations."""

    def __init__(self) -> None:
        self._deltas: Counter[int] = Counter()
        self._removed_tools: set[int] = set()
        self._added_metadata = False

    def record(
        self, db: sqlite3.Connection, conversation_id: str, previous: dict[int, int] | None
    ) -> None:
        """Only a new conversation passes None. An existing one can have zero tools."""
        current = tool_counts(db, conversation_id)
        self._deltas.update(current)
        if previous is None:
            self._added_metadata = True
        else:
            self._deltas.subtract(previous)
            self._removed_tools.update(previous.keys() - current.keys())

    def apply(self, db: sqlite3.Connection, project_id: str) -> None:
        if self._added_metadata:
            refresh_project(db, project_id)
        apply_tool_deltas(db, self._deltas)
        db.executemany(
            """DELETE FROM dim_tool WHERE tool_id = ? AND NOT EXISTS
               (SELECT 1 FROM fact_tool_calls WHERE tool_id = dim_tool.tool_id)""",
            ((key,) for key in self._removed_tools),
        )


def refresh_project(db: sqlite3.Connection, project_id: str | None = None) -> None:
    query = """INSERT INTO dim_project (project_id, name, archived, first_conversation_at)
               SELECT p.project_id, p.name, p.archived,
                      (SELECT min(started_at) FROM raw_conversation_metadata m
                       WHERE m.project_id = p.project_id)
               FROM raw_projects p"""
    if project_id is None:
        db.execute(query)
    else:
        db.execute(
            query + """ WHERE p.project_id = ?
                        ON CONFLICT(project_id) DO UPDATE SET
                            name = excluded.name, archived = excluded.archived,
                            first_conversation_at = excluded.first_conversation_at""",
            (project_id,),
        )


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
