"""Insert new logs and replace provisional conversations in the caller's savepoint."""

import sqlite3

from ..database import relations
from ..models import InvalidConversation
from ..transform.facts import insert_facts
from ..transform.prepare import ConversationChange
from .metadata import insert_metadata


def insert_conversation(db: sqlite3.Connection, change: ConversationChange) -> str | None:
    """Return a warning if a finished log can be archived only without its facts."""
    doc = change.document
    header = doc.header
    db.execute(
        f"""INSERT INTO {relations.RAW_LOGS} (content, sha256, source_path)
           VALUES (?, ?, ?) ON CONFLICT (sha256) DO NOTHING""",
        (doc.content, doc.sha256, doc.source_path),
    )
    if header is None:
        return None
    raw_id, = db.execute(
        f"SELECT raw_id FROM {relations.RAW_LOGS} WHERE sha256 = ?", (doc.sha256,)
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
        f"""SELECT raw_id FROM {relations.METADATA} AS m JOIN {relations.RAW_LOGS} USING (raw_id)
           JOIN {relations.CONVERSATION} USING (conversation_id) JOIN {relations.AGENT} USING (agent_id)
           WHERE conversation_id = ? AND m.project_id = ? AND m.started_at = ?
           AND name = ? AND agent_type = ? AND agent_family = ?
           AND m.status = 'running' AND m.interrupted = 0 AND sha256 = ?""",
        (cid, doc.project.project_id, header.started_at, *change.facts.agent, change.previous_digest),
    ).fetchone()
    if row is None:
        raise InvalidConversation("stale conversation version or changed identity")
    models = db.execute(
        f"SELECT DISTINCT model_id FROM {relations.LLM_CALLS} WHERE conversation_id = ?", (cid,)
    ).fetchall()
    for table in (relations.MESSAGES, relations.LLM_CALLS, relations.TOOL_CALLS, relations.CONVERSATION):
        db.execute(f"DELETE FROM {table} WHERE conversation_id = ?", (cid,))
    db.execute(
        f"""UPDATE {relations.RAW_LOGS} SET content = ?, sha256 = ?, source_path = ?,
               ingested_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE raw_id = ?""",
        (doc.content, doc.sha256, doc.source_path, row[0]),
    )
    db.execute(
        f"""UPDATE {relations.METADATA} SET status = ?, ended_at = ?, interrupted = ?
           WHERE conversation_id = ?""",
        (header.status, header.ended_at, doc.interrupted, cid),
    )
    insert_facts(db, change.facts)
    db.executemany(
        f"""DELETE FROM {relations.MODEL} WHERE model_id = ? AND NOT EXISTS
           (SELECT 1 FROM {relations.LLM_CALLS} WHERE model_id = {relations.MODEL}.model_id)""",
        models,
    )
