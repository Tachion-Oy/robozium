"""Index one decoded header while preserving its original lifecycle status."""

import sqlite3

from ..models import Header, ProjectSource


def insert_metadata(
    db: sqlite3.Connection, raw_id: int, project: ProjectSource, header: Header, interrupted: bool
) -> None:
    labels = header.metadata.custom
    db.execute(
        """INSERT INTO conversation_metadata
           (conversation_id, raw_id, schema_version, project_id, project, agent,
            started_at, ended_at, status, interrupted)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            header.conversation_id,
            raw_id,
            header.schema_version,
            project.project_id,
            labels.project_name or project.name,
            header.agent_name,
            header.started_at,
            header.ended_at,
            header.status,
            interrupted,
        ),
    )
