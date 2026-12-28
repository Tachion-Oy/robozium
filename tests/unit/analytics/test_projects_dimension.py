import json
from pathlib import Path
from threading import Lock
from uuid import uuid4

from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database import relations
from robozium.analytics.database.connection import archive
from robozium.analytics.pipeline import sync_project, update_analytics
from robozium.api.projects import Project
from robozium.project_identity import PROJECT_ID_FILE


def _write(sandbox: Sandbox, name: str, **labels: str) -> Path:
    path = sandbox.logs / "agent/2026/12/21" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schema_version": 6, "agent_name": "agent", "conversation_id": name,
        "started_at": "2026-12-21T11:00:00Z", "status": "completed",
        "metadata": {"custom": {"agent_type": "root", "agent_family": "agent", **labels}},
    }))
    return path


def test_project_rename_before_import_archive_name_reuse_and_deletion(tmp_path):
    sandbox = Sandbox(tmp_path)
    old = sandbox.for_project("old")
    old.project.mkdir(parents=True)
    identity = Project(old, "old").ensure_id()
    _write(old, "one", project_id=identity, project_name="old")
    renamed = sandbox.for_project("new")
    old.project.rename(renamed.project)
    data = tmp_path / "tool-data"
    ctx = AnalyticsContext(sandbox, data, EventPipe(), Lock())
    report, totals = update_analytics(ctx)
    assert report.errors == 0 and totals.conversations == 1
    marker = Project(renamed, renamed.scope).archived_file
    marker.touch()
    _write(old, "two")
    report, totals = update_analytics(ctx)
    assert report.unchanged == 1 and totals.conversations == 2
    renamed.project.rename(tmp_path / "removed")
    update_analytics(ctx)
    with archive(data) as db:
        assert db.execute(
            f"""SELECT name, archived, first_conversation_at FROM {relations.PROJECT}
               WHERE project_id = ?""", (identity,)
        ).fetchone() == ("new", 1, "2026-12-21T11:00:00Z")
        assert db.execute(f"SELECT DISTINCT project FROM {relations.METADATA}").fetchall() == [
            ("old",)
        ]
        assert db.execute(f"SELECT count(DISTINCT project_id) FROM {relations.CONVERSATION}").fetchone() == (2,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_empty_project_changes_sync_and_survive_rebuild_without_folder(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("empty")
    sandbox.project.mkdir(parents=True)
    ctx = AnalyticsContext(sandbox, tmp_path / "data", EventPipe(), Lock())
    assert sync_project(ctx).errors == 0
    Project(sandbox, sandbox.scope).archived_file.touch()
    assert sync_project(ctx).errors == 0
    with archive(ctx.tool_data_dir) as db, db:
        assert db.execute(f"SELECT name, archived FROM {relations.RAW_PROJECTS}").fetchall() == [("empty", 1)]
        expected = db.execute(f"SELECT * FROM {relations.PROJECT}").fetchall()
        assert expected[0][1:] == ("empty", 1, None)
        db.execute(f"DELETE FROM {relations.PROJECT}")

    sandbox.project.rename(tmp_path / "removed")
    update_analytics(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert db.execute(f"SELECT * FROM {relations.PROJECT}").fetchall() == expected


def test_duplicate_project_id_is_reported(tmp_path):
    sandbox = Sandbox(tmp_path)
    key = str(uuid4())
    for name in ("alpha", "beta"):
        project = sandbox.for_project(name)
        path = project.project / PROJECT_ID_FILE
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"project_id": key}))
        _write(project, name)
    report, totals = update_analytics(AnalyticsContext(sandbox, tmp_path / "data", EventPipe(), Lock()))
    assert report.errors == 2
    assert totals.conversations == 0
    assert "duplicate project ID" in report.issues[0]
