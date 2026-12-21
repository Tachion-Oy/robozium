"""Index one decoded header while preserving its original lifecycle status."""

import sqlite3

from roboz.runtime.persistence import RunStatus

from ..models import Header


def insert_metadata(
    db: sqlite3.Connection, raw_id: int, project: str, header: Header
) -> None:
    db.execute(
        """INSERT INTO conversation_metadata
           (conversation_id, raw_id, schema_version, project, agent,
            started_at, ended_at, status, interrupted)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            header.conversation_id,
            raw_id,
            header.schema_version,
            project,
            header.agent_name,
            header.started_at,
            header.ended_at,
            header.status,
            header.status == RunStatus.RUNNING,
        ),
    )
