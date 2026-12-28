import json
import os
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import time

import pytest
from roboz.runtime import EventPipe
from roboz.runtime.persistence import mark_conversation_active
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database import relations
from robozium.analytics.database.connection import archive, archive_path
from robozium.analytics.extract.reader import agent_directory
from robozium.analytics.pipeline import ingest


def _write(sandbox: Sandbox, name: str, status: str, project: str = "first") -> Path:
    logs = sandbox.for_project(project).logs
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
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    assert ingest(ctx).imported == 1
    assert ingest(ctx).unchanged == 1
    path.write_bytes(original + b" ")
    report = ingest(ctx)
    assert report.errors == 1
    assert "content changed" in report.issues[0]
    path.unlink()
    assert ingest(ctx).imported == 0
    with archive(ctx.tool_data_dir) as db:
        assert db.execute(f"SELECT content, sha256, source_path FROM {relations.RAW_LOGS}").fetchall() == [
            (original, sha256(original).hexdigest(), path.relative_to(tmp_path).as_posix())
        ]


def test_active_interrupted_and_terminal_conversations_across_projects(tmp_path):
    sandbox = Sandbox(tmp_path)
    active = _write(sandbox, "live", "running")
    marker = mark_conversation_active(agent_dir=agent_directory(active), conversation_id="live")
    _write(sandbox, "stopped", "cancelled")
    _write(sandbox, "crash", "running")
    _write(sandbox, "failed", "failed", project="second")
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert (report.projects, report.imported, report.skipped_active, report.interrupted) == (2, 3, 1, 1)
        assert db.execute(
            f"SELECT project, status, interrupted FROM {relations.METADATA} ORDER BY conversation_id"
        ).fetchall() == [
            ("first", "running", 1), ("second", "failed", 0), ("first", "cancelled", 0)
        ]
    assert marker.exists()
    _write(sandbox, "live", "completed")
    marker.unlink()
    assert ingest(ctx).imported == 1


def test_invalid_documents_are_preserved_without_inventing_metadata(tmp_path):
    sandbox = Sandbox(tmp_path)
    path = _write(sandbox, "ok", "completed")
    path.with_name("bad.json").write_bytes(b"broken")
    path.with_name("future.json").write_bytes(path.read_bytes().replace(b'"schema_version": 6', b'"schema_version": 99'))
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    for _ in range(2):
        assert ingest(ctx).errors == 2
    with archive(ctx.tool_data_dir) as db:
        assert db.execute(f"SELECT count(*) FROM {relations.RAW_LOGS}").fetchone() == (3,)
        assert db.execute(f"SELECT conversation_id FROM {relations.METADATA}").fetchall() == [("ok",)]


def test_discovery_avoids_links_and_files_replaced_during_scan(tmp_path):
    sandbox = Sandbox(tmp_path)
    path = _write(sandbox, "changed", "completed")
    future = time() + 60
    os.utime(path, (future, future))
    other = tmp_path / "other"
    other.write_text("outside")
    path.with_name("linked.json").symlink_to(other)
    path.with_name("hard.json").hardlink_to(other)
    (sandbox.projects / "alias").symlink_to(path.parents[4])
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert report.errors == 2
        assert report.skipped_active == 1
        assert db.execute(f"SELECT count(*) FROM {relations.RAW_LOGS}").fetchone() == (0,)


def test_archive_has_one_writer_and_releases_it_after_failure(tmp_path):
    with pytest.raises(BlockingIOError), archive(tmp_path), archive(tmp_path):
        pytest.fail("two writers")
    with archive(tmp_path) as db:
        assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
    assert archive_path(tmp_path).stat().st_mode & 0o777 == 0o600
