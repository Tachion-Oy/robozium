"""Resolve natural identities in the destination and write a conversation's facts."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..transform.prepare import PreparedConversation
from . import dimensions


def insert_facts(db: sqlite3.Connection, run: PreparedConversation) -> None:
    dimensions.conversation(db, run)
    cid = run.conversation_id
    tools = {(t.name, t.tool_type) for t in run.tools}
    tool_ids = {key: dimensions.tool(db, *key) for key in tools}
    db.executemany(
        """INSERT INTO fact_tool_calls
           (conversation_id, event_id, tool_call_id, tool_id, sequence,
            created_at, status, duration_ms, error_type)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            (cid, t.event_id, t.invocation, tool_ids[t.name, t.tool_type],
             t.sequence, t.created_at, t.status, t.duration_ms, t.error_type)
            for t in run.tools
        ),
    )
    db.executemany(
        """INSERT INTO fact_messages
           (conversation_id, message_id, sequence, created_at, role, message_kind,
            caller, content, tool_call_id, action)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        ((cid, *row) for row in run.messages),
    )
    models = {(c.endpoint, c.model) for c in run.calls}
    model_ids = {key: dimensions.model(db, *key) for key in models}
    db.executemany(
        """INSERT INTO fact_llm_calls
           (conversation_id, call_id, tool_call_id, model_id, sequence, created_at,
            status, retries, token_input, token_output, reasoning_tokens, duration_ms,
            finish_reason, error_type)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            (cid, c.call_id, c.invocation, model_ids[c.endpoint, c.model],
             c.sequence, c.created_at, c.status, c.retries, c.token_input, c.token_output,
             c.reasoning_tokens, c.duration_ms, c.finish_reason, c.error_type)
            for c in run.calls
        ),
    )


def try_insert(db: sqlite3.Connection, run: PreparedConversation) -> str | None:
    """Keep archived bytes when a constraint excludes the derived records."""
    db.execute("SAVEPOINT conversation")
    try:
        insert_facts(db, run)
    except (sqlite3.IntegrityError, OverflowError) as error:
        db.execute("ROLLBACK TO conversation")
        return str(error)
    finally:
        db.execute("RELEASE conversation")
    return None
