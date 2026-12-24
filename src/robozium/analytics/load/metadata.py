"""Register projects and index archived conversation headers and versions."""

import sqlite3

from ..models import Header, ProjectSource, Version


def register_project(db: sqlite3.Connection, project: ProjectSource) -> None:
    db.execute(
        """INSERT INTO dim_project (project_id, name, archived) VALUES (?, ?, ?)
           ON CONFLICT(project_id) DO UPDATE SET
               name = excluded.name, archived = excluded.archived
           WHERE name != excluded.name OR archived IS NOT excluded.archived""",
        (project.project_id, project.name, project.archived),
    )


def stored_versions(db: sqlite3.Connection, project_id: str) -> dict[str, Version]:
    return {
        cid: Version(digest, bool(live))
        for cid, digest, live in db.execute(
            """SELECT conversation_id, sha256, status = 'running' AND interrupted = 0
               FROM conversation_metadata JOIN raw_conversations USING (raw_id)
               WHERE project_id = ?""",
            (project_id,),
        )
    }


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
