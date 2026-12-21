"""Archive each conversation independently, keeping the first version intact."""

import sqlite3
from collections.abc import Callable

from roboz.runtime.persistence import RunStatus
from roboz.shed.sandbox import Sandbox

from ..extract.discovery import discover
from ..models import Document, Ingestion, ProjectSource
from .metadata import insert_metadata


def _store(db: sqlite3.Connection, document: Document, report: Ingestion) -> None:
    header = document.header
    if header is not None:
        previous = db.execute(
            """SELECT sha256 FROM conversation_metadata
               JOIN raw_conversations USING (raw_id) WHERE conversation_id = ?""",
            (header.conversation_id,),
        ).fetchone()
        if previous:
            if previous[0] == document.sha256:
                db.execute(
                    """UPDATE conversation_metadata SET project_id = ?
                       WHERE conversation_id = ? AND project_id GLOB 'legacy:*'""",
                    (document.project.project_id, header.conversation_id),
                )
                report.unchanged += 1
            else:
                report.report(document.source_path, "content changed for an archived conversation ID")
            return

    db.execute(
        """INSERT INTO raw_conversations (content, sha256, source_path)
           VALUES (?, ?, ?) ON CONFLICT (sha256) DO NOTHING""",
        (document.content, document.sha256, document.source_path),
    )
    if header is None:
        report.report(document.source_path, "invalid or unsupported log archived as raw bytes")
        return
    raw_id, = db.execute(
        "SELECT raw_id FROM raw_conversations WHERE sha256 = ?", (document.sha256,)
    ).fetchone()
    insert_metadata(db, raw_id, document.project, header)
    report.imported += 1
    if header.status == RunStatus.RUNNING:
        report.interrupted += 1


def ingest(
    db: sqlite3.Connection, sandbox: Sandbox, check_stop: Callable[[], None]
) -> Ingestion:
    """Commit a complete raw record and its metadata before advancing to the next file."""
    report = Ingestion()
    for document in discover(sandbox, report, check_stop):
        with db:
            if isinstance(document, ProjectSource):
                db.execute(
                    """INSERT INTO dim_project (project_id, name, archived) VALUES (?, ?, ?)
                       ON CONFLICT(project_id) DO UPDATE SET
                           name = excluded.name, archived = excluded.archived""",
                    (document.project_id, document.name, document.archived),
                )
            else:
                _store(db, document, report)
    return report
