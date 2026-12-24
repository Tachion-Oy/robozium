"""Archive each conversation independently, keeping the first version intact."""

import sqlite3
from collections.abc import Callable

from roboz.shed.sandbox import Sandbox

from ..extract.discovery import discover
from ..models import Document, Ingestion, ProjectSource
from .archive import register_project, store
from .incremental import apply_change, live_digest, prepare_change


def ingest(
    db: sqlite3.Connection, sandbox: Sandbox, check_stop: Callable[[], None],
    *, include_active: bool = False,
) -> Ingestion:
    """Commit a complete raw record and its metadata before advancing to the next file."""
    report = Ingestion()
    for document in discover(sandbox, report, check_stop, include_active=include_active):
        if isinstance(document, Document) and document.header is not None:
            current = live_digest(db, document.header.conversation_id)
            if document.active or current is not None:
                apply_change(db, prepare_change(document, current), report)
                continue
        with db:
            if isinstance(document, ProjectSource):
                register_project(db, document)
            else:
                store(db, document, report)
    return report
