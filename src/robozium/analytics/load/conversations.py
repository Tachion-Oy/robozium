"""Insert new logs and replace provisional conversations in the caller's savepoint."""

import sqlite3

from ..models import InvalidConversation
from ..transform.facts import insert_facts
from ..transform.prepare import ConversationChange
from .metadata import insert_metadata


def insert_conversation(db: sqlite3.Connection, change: ConversationChange) -> str | None:
    """Return a warning if a finished log can be archived only without its facts."""
    doc = change.document
    header = doc.header
    db.execute(
        """INSERT INTO raw_conversations (content, sha256, source_path)
           VALUES (?, ?, ?) ON CONFLICT (sha256) DO NOTHING""",
        (doc.content, doc.sha256, doc.source_path),
    )
    if header is None:
        return None
    raw_id, = db.execute(
        "SELECT raw_id FROM raw_conversations WHERE sha256 = ?", (doc.sha256,)
    ).fetchone()
    insert_metadata(db, raw_id, doc.project, header, doc.interrupted)
    if change.facts:
        try:
            insert_facts(db, change.facts)
        except InvalidConversation as error:
            if doc.active:
                raise
            return f"{error}, preserved in archive"
    return None


def replace_conversation(db: sqlite3.Connection, change: ConversationChange) -> None:
    doc = change.document
    header = doc.header
    assert header is not None and change.facts is not None
    cid = header.conversation_id
    row = db.execute(
        """SELECT raw_id FROM raw_conversation_metadata AS m JOIN raw_conversations USING (raw_id)
           JOIN dim_conversation USING (conversation_id) JOIN dim_agent USING (agent_id)
           WHERE conversation_id = ? AND m.project_id = ? AND m.started_at = ?
           AND name = ? AND agent_type = ? AND agent_family = ?
           AND m.status = 'running' AND m.interrupted = 0 AND sha256 = ?""",
        (cid, doc.project.project_id, header.started_at, *change.facts.agent, change.previous_digest),
    ).fetchone()
    if row is None:
        raise InvalidConversation("stale conversation version or changed identity")
    models = db.execute(
        "SELECT DISTINCT model_id FROM fact_llm_calls WHERE conversation_id = ?", (cid,)
    ).fetchall()
    for table in ("fact_messages", "fact_llm_calls", "fact_tool_calls", "dim_conversation"):
        db.execute(f"DELETE FROM {table} WHERE conversation_id = ?", (cid,))
    db.execute(
        """UPDATE raw_conversations SET content = ?, sha256 = ?, source_path = ?,
               ingested_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE raw_id = ?""",
        (doc.content, doc.sha256, doc.source_path, row[0]),
    )
    db.execute(
        """UPDATE raw_conversation_metadata SET status = ?, ended_at = ?, interrupted = ?
           WHERE conversation_id = ?""",
        (header.status, header.ended_at, doc.interrupted, cid),
    )
    insert_facts(db, change.facts)
    db.executemany(
        """DELETE FROM dim_model WHERE model_id = ? AND NOT EXISTS
           (SELECT 1 FROM fact_llm_calls WHERE model_id = dim_model.model_id)""",
        models,
    )
