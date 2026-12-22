"""Classify persisted messages without changing their role or payload."""

import json
import sqlite3

from ..models import Conversation, InvalidConversation, MessageRow


def _action(row: MessageRow) -> str | None:
    if row.role != "assistant":
        return None
    try:
        payload = json.loads(row.content)
    except (ValueError, RecursionError):
        return None
    if not isinstance(payload, dict):
        return None
    action = payload.get("action")
    return action if isinstance(action, str) and action.strip() else None


def _kind(row: MessageRow, action: str | None, outcome: str | None) -> str:
    if row.message_kind:
        return row.message_kind
    match row.role:
        case "assistant":
            return "assistant_action" if action else "assistant_other"
        case "system":
            return "system_message"
        case "error":
            return "error"
        case "user" if outcome == "replied":
            return "human_reply"
        case "user" if outcome == "timed_out":
            return "prompt_timeout"
        case "user" if row.caller in ("prompt_user", "prompt_user_at_start"):
            return "prompt_result"
        case "user" if row.caller:
            return "tool_result"
        case _:
            return "unknown"


def insert_messages(
    db: sqlite3.Connection, run: Conversation, tool_outcomes: dict[str, str | None]
) -> None:
    for row in run.messages:
        invocation = row.tool_call_id
        outcome = None
        if invocation is not None:
            if invocation not in tool_outcomes:
                raise InvalidConversation("message has an unresolved tool_call_id")
            outcome = tool_outcomes[invocation]
        action = _action(row)
        kind = _kind(row, action, outcome)
        db.execute(
            """INSERT INTO fact_messages
               (conversation_id, message_id, sequence, created_at, role, message_kind,
                caller, content, tool_call_id, action)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run.conversation_id, row.message_id, row.sequence, row.created_at,
                row.role, kind, row.caller, row.content, invocation, action,
            ),
        )
