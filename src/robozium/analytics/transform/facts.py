"""Resolve natural identities in the destination and write a conversation's facts."""

import sqlite3

from ..database import relations
from ..models import InvalidConversation
from . import dimensions
from .prepare import PreparedConversation


def insert_facts(db: sqlite3.Connection, run: PreparedConversation) -> None:
    db.execute("SAVEPOINT facts")
    try:
        _insert(db, run)
    except (sqlite3.IntegrityError, OverflowError) as error:
        if not db.in_transaction:
            raise
        db.execute("ROLLBACK TO facts")
        db.execute("RELEASE facts")
        raise InvalidConversation(str(error)) from error
    db.execute("RELEASE facts")


def _insert(db: sqlite3.Connection, run: PreparedConversation) -> None:
    dimensions.conversation(db, run)
    cid = run.conversation_id
    tools = dict.fromkeys((t.name, t.tool_type) for t in run.tools)
    tool_ids = {key: dimensions.tool(db, *key) for key in tools}
    db.executemany(
        f"""INSERT INTO {relations.TOOL_CALLS}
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
        f"""INSERT INTO {relations.MESSAGES}
           (conversation_id, message_id, sequence, created_at, role, message_kind,
            caller, content, tool_call_id, action)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        ((cid, *row) for row in run.messages),
    )
    models = dict.fromkeys((c.endpoint, c.model) for c in run.calls)
    model_ids = {key: dimensions.model(db, *key) for key in models}
    db.executemany(
        f"""INSERT INTO {relations.LLM_CALLS}
           (conversation_id, call_id, tool_call_id, model_id, sequence, created_at,
            status, retries, token_input, token_output, reasoning_tokens, duration_ms,
            finish_reason, error_type, first_content_ms, last_content_ms)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            (cid, c.call_id, c.invocation, model_ids[c.endpoint, c.model],
             c.sequence, c.created_at, c.status, c.retries, c.token_input, c.token_output,
             c.reasoning_tokens, c.duration_ms, c.finish_reason, c.error_type,
             c.first_content_ms, c.last_content_ms)
            for c in run.calls
        ),
    )
