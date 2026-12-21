"""Project messages in the source timeline, including gaps between sequences."""

import sqlite3

from ..models import Conversation


def insert_messages(db: sqlite3.Connection, run: Conversation, linked: set[str]) -> None:
    db.executemany(
        """INSERT INTO fact_messages
           (conversation_id, message_id, sequence, created_at, role, message_kind,
            caller, content, tool_call_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            (
                run.conversation_id, row.message_id, row.sequence, row.created_at,
                row.role, row.message_kind, row.caller, row.content,
                row.tool_call_id if row.tool_call_id in linked else None,
            )
            for row in run.messages
        ),
    )
