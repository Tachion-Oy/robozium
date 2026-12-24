"""Archive each conversation independently, keeping the first version intact."""

import sqlite3
from collections.abc import Callable

from roboz.runtime.persistence import RunStatus
from roboz.shed.sandbox import Sandbox

from ..extract.discovery import discover
from ..models import Document, Ingestion, ProjectSource
from .metadata import insert_metadata


def register_project(db: sqlite3.Connection, project: ProjectSource) -> None:
    db.execute(
        """INSERT INTO dim_project (project_id, name, archived) VALUES (?, ?, ?)
           ON CONFLICT(project_id) DO UPDATE SET
               name = excluded.name, archived = excluded.archived
           WHERE name IS NOT excluded.name OR archived IS NOT excluded.archived""",
        (project.project_id, project.name, project.archived),
    )


def store(db: sqlite3.Connection, document: Document, report: Ingestion) -> bool:
    """Return whether the conversation is newly available for transformation."""
    header = document.header
    if header is not None:
        previous = db.execute(
            """SELECT sha256 FROM conversation_metadata
               JOIN raw_conversations USING (raw_id) WHERE conversation_id = ?""",
            (header.conversation_id,),
        ).fetchone()
        if previous:
            if previous[0] == document.sha256:
                report.unchanged += 1
            else:
                report.report(document.source_path, "content changed for an archived conversation ID")
            return False

    db.execute(
        """INSERT INTO raw_conversations (content, sha256, source_path)
           VALUES (?, ?, ?) ON CONFLICT (sha256) DO NOTHING""",
        (document.content, document.sha256, document.source_path),
    )
    if header is None:
        report.report(document.source_path, "invalid or unsupported log archived as raw bytes")
        return False
    raw_id, = db.execute(
        "SELECT raw_id FROM raw_conversations WHERE sha256 = ?", (document.sha256,)
    ).fetchone()
    insert_metadata(db, raw_id, document.project, header)
    report.imported += 1
    if header.status == RunStatus.RUNNING:
        report.interrupted += 1
    return True


def ingest(
    db: sqlite3.Connection, sandbox: Sandbox, check_stop: Callable[[], None]
) -> Ingestion:
    """Commit a complete raw record and its metadata before advancing to the next file."""
    report = Ingestion()
    for document in discover(sandbox, report, check_stop):
        with db:
            if isinstance(document, ProjectSource):
                register_project(db, document)
            else:
                store(db, document, report)
    return report
