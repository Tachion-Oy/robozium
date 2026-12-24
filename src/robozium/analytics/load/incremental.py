"""Apply a prepared conversation in a single transaction."""

import sqlite3
from dataclasses import dataclass

from ..maintenance.aggregates import refresh_project, refresh_tool
from ..models import Document, Ingestion, InvalidConversation
from ..transform.prepare import PreparedConversation, prepare
from .conversations import register_project, store
from .facts import try_insert


@dataclass(frozen=True)
class Change:
    document: Document
    facts: PreparedConversation | None = None
    issue: str | None = None


def prepare_change(document: Document) -> Change:
    if document.header is None:
        return Change(document)
    try:
        return Change(document, prepare(document.content))
    except InvalidConversation as error:
        return Change(document, issue=str(error))


def affected_tools(db: sqlite3.Connection, conversation_id: str) -> set[int]:
    return {
        row[0] for row in db.execute(
            "SELECT DISTINCT tool_id FROM fact_tool_calls WHERE conversation_id = ?",
            (conversation_id,),
        )
    }


def apply_change(db: sqlite3.Connection, change: Change, report: Ingestion) -> None:
    document = change.document
    header = document.header
    with db:
        register_project(db, document.project)
        if not store(db, document, report) or header is None:
            return

        issue = change.issue
        if change.facts is not None:
            issue = try_insert(db, change.facts)
        if issue:
            report.report(document.source_path, f"{issue}, preserved in archive")
        project_id = header.metadata.custom.project_id
        refresh_project(db, str(project_id) if project_id else document.project.project_id)
        for tool_id in affected_tools(db, header.conversation_id):
            refresh_tool(db, tool_id)
