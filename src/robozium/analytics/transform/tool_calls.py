"""Use invocation IDs where available and retain independent v5 terminal events."""

import sqlite3

from roboz.runtime.observability import FailureKind, LifecycleKind

from ..models import Conversation, Event
from . import dimensions


def insert_tools(db: sqlite3.Connection, run: Conversation) -> set[str]:
    invocations: dict[tuple[str, str], list[Event]] = {}
    linked: set[str] = set()
    for event in run.runtime_events:
        if event.category != "tool" or not event.data.tool:
            continue
        invocation = event.data.tool_call_id if run.schema_version == 6 else None
        if invocation:
            linked.add(invocation)
        elif event.kind != LifecycleKind.SUCCEEDED and event.kind not in FailureKind:
            continue
        key = (event.data.tool, invocation or event.event_id)
        invocations.setdefault(key, []).append(event)

    for (name, key), events in invocations.items():
        first, last = events[0], events[-1]
        tool_type = first.data.tool_type or last.data.tool_type
        db.execute(
            """INSERT INTO fact_tool_calls
               (conversation_id, event_id, tool_call_id, tool_id, sequence,
                created_at, status, duration_ms, error_type)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run.conversation_id, first.event_id, key if key in linked else None,
                dimensions.tool(db, name, tool_type), first.sequence, first.created_at,
                last.outcome, last.data.duration_ms, last.data.error_type,
            ),
        )
    return linked
