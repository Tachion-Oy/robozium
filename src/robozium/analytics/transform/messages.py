"""Classify persisted messages without changing their role or payload."""

import json
import sqlite3

from ..models import Conversation, MessageRow


def _action(row: MessageRow) -> tuple[str | None, str | None]:
    if row.role != "assistant":
        return None, None
    try:
        payload = json.loads(row.content)
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(payload, dict):
        return None, None
    action = payload.get("action")
    if not isinstance(action, str) or not action.strip():
        return None, None
    operation = payload.get("operation")
    if not isinstance(operation, str) or not operation.strip():
        operation = None
    return action, operation


def _kind(row: MessageRow, action: str | None, outcome: str | None) -> str:
    if row.message_kind:
        return row.message_kind
    if row.role == "assistant":
        return "assistant_action" if action else "assistant_other"
    if row.role == "system":
        return "system_message"
    if row.role == "error":
        return "error"
    if row.role == "user":
        if outcome == "replied":
            return "human_reply"
        if outcome == "timed_out":
            return "prompt_timeout"
        if row.caller in ("prompt_user", "prompt_user_at_start"):
            return "prompt_result"
        if row.caller:
            return "tool_result"
    return "unknown"


def insert_messages(db: sqlite3.Connection, run: Conversation, linked: set[str]) -> None:
    outcomes = {
        event.data.tool_call_id: event.data.input_outcome
        for event in run.runtime_events
        if event.category == "tool" and event.kind == "succeeded"
        and event.data.tool_call_id in linked and event.data.input_outcome
    }
    for row in run.messages:
        invocation = row.tool_call_id if row.tool_call_id in linked else None
        action, operation = _action(row)
        kind = _kind(row, action, outcomes.get(invocation) if invocation else None)
        db.execute(
            """INSERT INTO fact_messages
               (conversation_id, message_id, sequence, created_at, role, message_kind,
                caller, content, tool_call_id, action, operation)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run.conversation_id, row.message_id, row.sequence, row.created_at,
                row.role, kind, row.caller, row.content, invocation, action, operation,
            ),
        )
