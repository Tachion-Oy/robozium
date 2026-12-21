"""Count one model call across its start, progress, retries and final outcome."""

import sqlite3
from collections import defaultdict

from ..models import Conversation, Event
from . import dimensions


def insert_calls(db: sqlite3.Connection, run: Conversation, linked: set[str]) -> None:
    calls: dict[str, list[Event]] = defaultdict(list)
    for event in run.runtime_events:
        if event.category == "llm" and event.data.call_id:
            calls[event.data.call_id].append(event)

    for call_id, events in calls.items():
        first, last = events[0], events[-1]
        data = last.data
        model_id = dimensions.model(
            db, data.endpoint or first.data.endpoint, data.model or first.data.model
        )
        invocation = data.tool_call_id or first.data.tool_call_id
        db.execute(
            """INSERT INTO fact_llm_calls
               (conversation_id, call_id, tool_call_id, model_id, sequence, created_at,
                status, retries, token_input, token_output, reasoning_tokens, duration_ms,
                finish_reason, error_type)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run.conversation_id, call_id, invocation if invocation in linked else None,
                model_id, first.sequence, first.created_at, last.outcome,
                sum(event.kind == "retrying" for event in events),
                data.token_input, data.token_output, data.reasoning_tokens,
                data.duration_ms, data.finish_reason, data.error_type,
            ),
        )
