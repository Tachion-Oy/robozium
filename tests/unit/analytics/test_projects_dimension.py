import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from roboz.shed.sandbox import Sandbox

from robozium.analytics.database.connection import archive
from robozium.analytics.pipeline import update_analytics
from robozium.api.projects import Project


def _write(sandbox: Sandbox, name: str, **labels: str) -> Path:
    path = sandbox.project_logs_dir() / "agent/2026/12/21" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schema_version": 6, "agent_name": "agent", "conversation_id": name,
        "started_at": "2026-12-21T11:00:00Z", "status": "completed",
        "metadata": {"custom": labels},
    }))
    return path


def test_project_rename_before_import_archive_name_reuse_and_deletion(tmp_path):
    sandbox = Sandbox(tmp_path)
    old = sandbox.for_project("old")
    old.project_dir().mkdir(parents=True)
    identity = Project(old, "old").ensure_id()
    _write(old, "one", project_id=identity, project_name="old")
    renamed = sandbox.for_project("new")
    old.project_dir().rename(renamed.project_dir())
    data = tmp_path / "tool-data"
    report, totals = update_analytics(sandbox, data, lambda: None)
    assert report.errors == 0 and totals.conversations == 1
    marker = renamed.project_dir() / ".robozium/archived"
    marker.touch()
    _write(old, "two")
    report, totals = update_analytics(sandbox, data, lambda: None)
    assert report.unchanged == 1 and totals.conversations == 2
    renamed.project_dir().rename(tmp_path / "removed")
    update_analytics(sandbox, data, lambda: None)
    with archive(data) as db:
        assert db.execute(
            """SELECT name, archived, first_conversation_at FROM dim_project
               WHERE project_id = ?""", (identity,)
        ).fetchone() == ("new", 1, "2026-12-21T11:00:00Z")
        assert db.execute("SELECT DISTINCT project FROM conversation_metadata").fetchall() == [
            ("old",)
        ]
        assert db.execute("SELECT count(DISTINCT project_id) FROM dim_conversation").fetchone() == (2,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_existing_archive_only_adopts_project_ids_for_verified_logs(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("current")
    data = tmp_path / "tool-data"
    folder = data / "conversation_analytics"
    folder.mkdir(parents=True)
    original = {}
    with closing(sqlite3.connect(folder / "conversations.sqlite3")) as db:
        db.executescript("""
            CREATE TABLE raw_conversations (
                raw_id INTEGER PRIMARY KEY, content BLOB, sha256 TEXT UNIQUE, source_path TEXT,
                ingested_at TEXT);
            CREATE TABLE conversation_metadata (
                conversation_id TEXT PRIMARY KEY, raw_id INTEGER UNIQUE REFERENCES raw_conversations,
                schema_version INTEGER, project TEXT, agent TEXT, started_at TEXT, ended_at TEXT,
                status TEXT, interrupted INTEGER);
        """)
        for idx, name in enumerate(("present", "missing", "changed")):
            path = _write(sandbox, name)
            raw = original[name] = path.read_bytes()
            db.execute("INSERT INTO raw_conversations VALUES (?,?,?,?,?)",
                       (idx, raw, sha256(raw).hexdigest(), name, "original"))
            db.execute("INSERT INTO conversation_metadata VALUES (?,?,6,'old','agent',?,NULL,'completed',0)",
                       (name, idx, "2026-12-21T11:00:00Z"))
            if name == "missing":
                path.unlink()
            if name == "changed":
                path.write_bytes(raw + b" ")
        db.commit()

    for _ in range(2):
        report, totals = update_analytics(sandbox, data, lambda: None)
        assert report.errors == report.unchanged == 1
        assert totals.conversations == 3
        with archive(data) as db:
            assert dict(db.execute("SELECT conversation_id, project_id FROM dim_conversation")) == {
                "present": Project(sandbox, "current").ensure_id(),
                "missing": "legacy:old", "changed": "legacy:old",
            }
            assert dict(db.execute("SELECT source_path, content FROM raw_conversations")) == original
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_duplicate_project_id_is_reported(tmp_path):
    sandbox = Sandbox(tmp_path)
    key = str(uuid4())
    for name in ("alpha", "beta"):
        project = sandbox.for_project(name)
        path = project.project_dir() / ".robozium/project.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"project_id": key}))
        _write(project, name)
    report, totals = update_analytics(sandbox, tmp_path / "data", lambda: None)
    assert report.errors == 2
    assert totals.conversations == 0
    assert "duplicate project ID" in report.issues[0]
