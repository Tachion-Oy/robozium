"""Index one decoded header while preserving its original lifecycle status."""

import sqlite3

from roboz.runtime.persistence import RunStatus

from ..models import Header, ProjectSource


def insert_metadata(
    db: sqlite3.Connection, raw_id: int, project: ProjectSource, header: Header,
    *, active: bool
) -> None:
    labels = header.metadata.custom
    identity = str(labels.project_id) if labels.project_id else project.project_id
    name = labels.project_name or project.name
    if identity != project.project_id:
        db.execute(
            "INSERT OR IGNORE INTO dim_project (project_id, name) VALUES (?, ?)",
            (identity, name),
        )
    db.execute(
        """INSERT INTO conversation_metadata
           (conversation_id, raw_id, schema_version, project_id, project, agent,
            started_at, ended_at, status, interrupted)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            header.conversation_id,
            raw_id,
            header.schema_version,
            identity,
            name,
            header.agent_name,
            header.started_at,
            header.ended_at,
            header.status,
            header.status == RunStatus.RUNNING and not active,
        ),
    )
