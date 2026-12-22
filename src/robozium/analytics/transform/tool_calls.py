"""Record each invocation under the ID supplied by the executing tool."""

import sqlite3
from collections import defaultdict

from ..models import Conversation, Event, InvalidConversation, append_call_event
from . import dimensions


def insert_tools(db: sqlite3.Connection, run: Conversation) -> dict[str, str | None]:
    tools: dict[str, list[Event]] = defaultdict(list)
    for event in run.runtime_events:
        if event.category != "tool":
            continue
        invocation = event.data.tool_call_id
        if invocation is None:
            raise InvalidConversation("tool event missing tool_call_id")
        append_call_event(tools[invocation], event)

    outcomes = {}
    for invocation, events in tools.items():
        first, last = events[0], events[-1]
        name, tool_type = first.data.tool, first.data.tool_type
        if name is None or tool_type is None:
            raise InvalidConversation("tool event missing tool name or tool_type")
        if any((e.data.tool, e.data.tool_type) != (name, tool_type) for e in events):
            raise InvalidConversation("inconsistent tool name or tool_type for one tool_call_id")
        db.execute(
            """INSERT INTO fact_tool_calls
               (conversation_id, event_id, tool_call_id, tool_id, sequence,
                created_at, status, duration_ms, error_type)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run.conversation_id, first.event_id, invocation,
                dimensions.tool(db, name, tool_type), first.sequence, first.created_at,
                last.outcome, last.data.duration_ms, last.data.error_type,
            ),
        )
        outcomes[invocation] = last.data.input_outcome if last.kind == "succeeded" else None
    return outcomes
