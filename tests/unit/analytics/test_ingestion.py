import json
import os
from hashlib import sha256
from pathlib import Path
from time import time

import pytest
from roboz.runtime.persistence import mark_conversation_active
from roboz.shed.sandbox import Sandbox

from robozium.analytics.database.connection import archive
from robozium.analytics.load.conversations import ingest


def _write(sandbox: Sandbox, name: str, status: str, project: str = "first") -> Path:
    logs = sandbox.for_project(project).project_logs_dir()
    path = logs / "agent/2026/12/21" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "conversation_id": name,
        "schema_version": 6,
        "agent_name": "agent",
        "metadata": {"custom": {"agent_type": "root", "agent_family": "agent"}},
        "started_at": "2026-12-21T12:00:00Z",
        "status": status,
        "custom": "東京\u0000",
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return path


def test_archive_is_lossless_idempotent_and_preserves_original_on_conflict(tmp_path):
    sandbox = Sandbox(tmp_path, logs=Path("custom/logs"))
    path = _write(sandbox, "one", "completed")
    original = path.read_bytes()
    with archive(tmp_path / "tool-data") as db:
        assert ingest(db, sandbox, lambda: None).imported == 1
        assert ingest(db, sandbox, lambda: None).unchanged == 1
        path.write_bytes(original + b" ")
        report = ingest(db, sandbox, lambda: None)
        assert report.errors == 1
        assert "content changed" in report.issues[0]
        path.unlink()
        assert ingest(db, sandbox, lambda: None).imported == 0
        assert db.execute("SELECT content, sha256, source_path FROM raw_conversations").fetchall() == [
            (original, sha256(original).hexdigest(), path.relative_to(tmp_path).as_posix())
        ]


def test_active_interrupted_and_terminal_conversations_across_projects(tmp_path):
    sandbox = Sandbox(tmp_path)
    active = _write(sandbox, "live", "running")
    marker = mark_conversation_active(agent_dir=active.parents[3], conversation_id="live")
    _write(sandbox, "stopped", "cancelled")
    _write(sandbox, "crash", "running")
    _write(sandbox, "failed", "failed", project="second")
    with archive(tmp_path / "tool-data") as db:
        report = ingest(db, sandbox, lambda: None)
        assert (report.projects, report.imported, report.skipped_active, report.interrupted) == (2, 3, 1, 1)
        assert db.execute(
            "SELECT project, status, interrupted FROM conversation_metadata ORDER BY conversation_id"
        ).fetchall() == [
            ("first", "running", 1), ("second", "failed", 0), ("first", "cancelled", 0)
        ]
        assert marker.exists()
        _write(sandbox, "live", "completed")
        marker.unlink()
        assert ingest(db, sandbox, lambda: None).imported == 1


def test_invalid_documents_are_preserved_without_inventing_metadata(tmp_path):
    sandbox = Sandbox(tmp_path)
    path = _write(sandbox, "ok", "completed")
    path.with_name("bad.json").write_bytes(b"broken")
    path.with_name("future.json").write_bytes(path.read_bytes().replace(b'"schema_version": 6', b'"schema_version": 99'))
    with archive(tmp_path / "tool-data") as db:
        for _ in range(2):
            assert ingest(db, sandbox, lambda: None).errors == 2
        assert db.execute("SELECT count(*) FROM raw_conversations").fetchone() == (3,)
        assert db.execute("SELECT conversation_id FROM conversation_metadata").fetchall() == [("ok",)]


def test_discovery_avoids_links_and_files_replaced_during_scan(tmp_path):
    sandbox = Sandbox(tmp_path)
    path = _write(sandbox, "changed", "completed")
    future = time() + 60
    os.utime(path, (future, future))
    other = tmp_path / "other"
    other.write_text("outside")
    path.with_name("linked.json").symlink_to(other)
    path.with_name("hard.json").hardlink_to(other)
    (sandbox.projects_dir / "alias").symlink_to(path.parents[4])
    with archive(tmp_path / "tool-data") as db:
        report = ingest(db, sandbox, lambda: None)
        assert report.errors == 2
        assert report.skipped_active == 1
        assert db.execute("SELECT count(*) FROM raw_conversations").fetchone() == (0,)


def test_archive_has_one_writer_and_releases_it_after_failure(tmp_path):
    with pytest.raises(BlockingIOError), archive(tmp_path), archive(tmp_path):
        pytest.fail("two writers")
    with archive(tmp_path) as db:
        assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
    assert (tmp_path / "conversation_analytics/conversations.sqlite3").stat().st_mode & 0o777 == 0o600


def test_live_ingestion_refreshes_a_marked_log(tmp_path):
    sandbox = Sandbox(tmp_path)
    log = _write(sandbox, "live", "running")
    marker = mark_conversation_active(agent_dir=log.parents[3], conversation_id="live")
    with archive(tmp_path / "data") as db:
        assert ingest(db, sandbox, lambda: None, include_active=True).imported == 1
        data = json.loads(log.read_bytes())
        data["messages"] = [dict(message_id="m", role="system", sequence=1,
                                 created_at="now", content="new")]
        log.write_text(json.dumps(data))
        assert ingest(db, sandbox, lambda: None, include_active=True).imported == 1
        assert db.execute("SELECT content FROM fact_messages").fetchall() == [("new",)]
        assert db.execute("SELECT interrupted FROM dim_conversation").fetchall() == [(0,)]
        marker.unlink()
        assert ingest(db, sandbox, lambda: None).interrupted == 1
