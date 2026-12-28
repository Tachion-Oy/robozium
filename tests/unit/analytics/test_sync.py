import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from uuid import uuid4

import pytest
from roboz.exceptions import ExternalCallCancelledError
from roboz.runtime import EventPipe
from roboz.runtime.persistence import mark_conversation_active
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database import relations
from robozium.analytics.database.connection import archive
from robozium.analytics.extract.reader import agent_directory
from robozium.analytics.pipeline import sync_project, update_analytics
from robozium.api.projects import Project
from tests.unit.analytics.test_transform import _write_run


@pytest.fixture
def ctx(tmp_path):
    return AnalyticsContext(Sandbox(tmp_path).for_project("alpha"), tmp_path / "data", EventPipe(), Lock())


def _live(ctx, cid="first"):
    path = _write_run(ctx.sandbox, cid)
    data = json.loads(path.read_bytes())
    data["status"] = "running"
    for event in data["runtime_events"]:
        if "model" in event["data"]:
            event["data"]["endpoint"] = "shared"
    path.write_text(json.dumps(data))
    marker = mark_conversation_active(agent_dir=agent_directory(path), conversation_id=cid)
    return path, marker, data


def _contents(ctx):
    with archive(ctx.tool_data_dir) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        return {
            table: sorted(db.execute(f"SELECT * FROM {table}"))
            for table in (
                relations.RAW_LOGS, relations.METADATA, relations.RAW_PROJECTS,
                relations.PROJECT, relations.AGENT,
                relations.CONVERSATION, relations.TOOL, relations.MODEL, relations.MESSAGES,
                relations.TOOL_CALLS, relations.LLM_CALLS,
            )
        }


def test_concurrent_projects_share_dimensions_and_match_complete_rebuild(ctx):
    beta = AnalyticsContext(ctx.sandbox.for_project("beta"), ctx.tool_data_dir, EventPipe(), ctx.lock)
    contexts = (ctx, beta)
    logs = [_live(project, project.sandbox.scope) for project in contexts]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for count in (2, 3, 8):
            for path, marker, data in logs:
                status = "completed" if count == 8 else "running"
                path.write_text(json.dumps({
                    **data, "status": status, "runtime_events": data["runtime_events"][:count],
                }))
                if count == 8:
                    marker.unlink()
            reports = list(pool.map(sync_project, contexts))
            assert [(r.projects, r.imported, r.errors) for r in reports] == [(1, 1, 0)] * 2
            before = _contents(ctx)
            assert before[relations.TOOL] == [(1, "generate", "active", 2)]
            assert before[relations.MODEL] == [(1, "shared", "same")]
            assert [row[6:10] for row in before[relations.LLM_CALLS]] == [
                ("succeeded", 1, 5, 8) if count == 8 else ("incomplete", int(count == 3), None, None)
            ] * 2
            report, totals = update_analytics(ctx)
            assert report.errors == 0 and totals.conversations == 2
            assert report.skipped_active == (0 if count == 8 else 2)
            assert _contents(ctx) == before


def test_replacements_only_write_changed_tool_totals_and_preserve_project_start(ctx):
    path, _, data = _live(ctx)
    other, _, second = _live(ctx, "second")
    assert sync_project(ctx).imported == 2
    with archive(ctx.tool_data_dir) as db, db:
        db.executescript(f"""
            CREATE TRIGGER unchanged_total BEFORE UPDATE OF observed_llm_calls ON {relations.TOOL}
            WHEN OLD.observed_llm_calls = NEW.observed_llm_calls
            BEGIN SELECT RAISE(ABORT, 'redundant recount'); END;
            CREATE TRIGGER unchanged_start BEFORE UPDATE OF first_conversation_at ON {relations.PROJECT}
            BEGIN SELECT RAISE(ABORT, 'replacement cannot change project start'); END;
        """)

    tool, call = data["runtime_events"][:2]
    extra = {
        **call, "sequence": 2, "event_id": "extra",
        "data": {**call["data"], "call_id": "extra"},
    }
    for events, total in (([tool, call], 2), ([tool, call, extra], 3), ([tool], 1), ([], 1)):
        path.write_text(json.dumps({**data, "runtime_events": events, "messages": []}))
        assert sync_project(ctx).imported == 1
        assert _contents(ctx)[relations.TOOL] == [(1, "generate", "active", total)]

    other.write_text(json.dumps({**second, "runtime_events": [tool]}))
    assert sync_project(ctx).imported == 1
    assert _contents(ctx)[relations.TOOL] == [(1, "generate", "active", 0)]
    other.write_text(json.dumps({**second, "runtime_events": [], "messages": []}))
    assert sync_project(ctx).imported == 1
    before = _contents(ctx)
    assert before[relations.TOOL] == []
    with archive(ctx.tool_data_dir) as db, db:
        db.execute("DROP TRIGGER unchanged_start")
    assert update_analytics(ctx)[0].errors == 0
    assert _contents(ctx) == before


@pytest.mark.parametrize("manual", [False, True])
def test_interrupted_unchanged_bytes_finalize_once_even_for_archived_projects(ctx, manual):
    path, marker, data = _live(ctx)
    assert sync_project(ctx).imported == 1
    assert sync_project(ctx).unchanged == 1
    marker.unlink()
    if manual:
        Project(ctx.sandbox, ctx.sandbox.scope).archived_file.touch()
        report, _ = update_analytics(ctx)
    else:
        report = sync_project(ctx)
    assert report.imported == report.interrupted == 1
    before = _contents(ctx)
    assert before[relations.CONVERSATION][0][-2:] == ("running", 1)
    assert before[relations.METADATA][0][-2:] == ("running", 1)
    assert before[relations.PROJECT][0][2] == int(manual)
    path.write_text(json.dumps({**data, "status": "completed"}))
    assert sync_project(ctx).unchanged == 1
    assert update_analytics(ctx)[0].errors == 1
    assert _contents(ctx) == before


@pytest.mark.parametrize("manual", [False, True])
def test_invalid_terminal_replacement_rolls_back_raw_metadata_and_facts(ctx, manual):
    path, marker, data = _live(ctx)
    assert sync_project(ctx).imported == 1
    before = _contents(ctx)
    marker.unlink()
    data["status"] = "failed"
    for invalid in (
        b"broken", json.dumps({**data, "messages": [{}]}),
        json.dumps({**data, "messages": data["messages"] * 2}),
        json.dumps({**data, "started_at": "different"}),
        json.dumps({**data, "conversation_id": "different"}),
        json.dumps({**data, "metadata": {"custom": {"project_id": str(uuid4())}}}),
        None,
    ):
        if invalid is None:
            path.unlink()
        else:
            path.write_bytes(invalid if isinstance(invalid, bytes) else invalid.encode())
        report = update_analytics(ctx)[0] if manual else sync_project(ctx)
        assert report.errors == 1 and report.imported == 0
        assert _contents(ctx) == before
    path.write_text(json.dumps(data))
    assert sync_project(ctx).imported == 1
    assert _contents(ctx)[relations.CONVERSATION][0][-2:] == ("failed", 0)


def test_savepoints_isolate_bad_rows_and_retry_after_batch_rollback(ctx):
    path, marker, data = _live(ctx)
    assert sync_project(ctx).imported == 1
    marker.unlink()
    path.write_text(json.dumps({**data, "status": "cancelled", "messages": data["messages"] * 2}))
    for i in range(24):
        _write_run(ctx.sandbox, f"z{i:02}")
    with archive(ctx.tool_data_dir) as db, db:
        db.execute(f"""CREATE TRIGGER stop_batch BEFORE INSERT ON {relations.MESSAGES}
                      WHEN NEW.conversation_id = 'z21' BEGIN
                      SELECT RAISE(ROLLBACK, 'transaction failed'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="transaction failed"):
        sync_project(ctx)
    with archive(ctx.tool_data_dir) as db, db:
        assert db.execute(f"SELECT COUNT(*) FROM {relations.CONVERSATION}").fetchone() == (20,)
        assert db.execute(f"SELECT observed_llm_calls FROM {relations.TOOL}").fetchone() == (20,)
        db.execute("DROP TRIGGER stop_batch")
    report = sync_project(ctx)
    assert (report.errors, report.imported, report.unchanged) == (1, 5, 19)
    path.write_text(json.dumps({**data, "status": "cancelled"}))
    assert sync_project(ctx).imported == 1
    assert _contents(ctx)[relations.TOOL][0][-1] == 25


def test_preparation_releases_writer_and_rechecks_version_at_commit(ctx, monkeypatch):
    path, _, data = _live(ctx)
    assert sync_project(ctx).imported == 1
    path.write_text(json.dumps({**data, "messages": []}))
    original = os.stat
    read, resume = Event(), Event()

    def pause_after_read(name, *args, **kwargs):
        info = original(name, *args, **kwargs)
        if name == path.name and kwargs.get("dir_fd") is not None and not read.is_set():
            read.set()
            assert resume.wait(5)
        return info

    monkeypatch.setattr(os, "stat", pause_after_read)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(sync_project, ctx)
        try:
            assert read.wait(5)
            assert not ctx.lock.locked()
            with archive(ctx.tool_data_dir) as db, db:
                db.execute(f"UPDATE {relations.RAW_LOGS} SET sha256 = 'concurrent-version'")
        finally:
            resume.set()
        report = pending.result()
    assert report.imported == 0 and "stale" in report.issues[0]
    assert _contents(ctx)[relations.RAW_LOGS][0][2] == "concurrent-version"


@pytest.mark.parametrize("starting", [False, True])
def test_marker_changes_during_read_defer_interruption(ctx, monkeypatch, starting):
    path, marker, _ = _live(ctx)
    if starting:
        marker.unlink()
    original = os.stat

    def change_marker(name, *args, **kwargs):
        info = original(name, *args, **kwargs)
        if name == path.name and kwargs.get("dir_fd") is not None:
            if starting:
                marker.touch()
            else:
                marker.unlink()
        return info

    with monkeypatch.context() as patch:
        patch.setattr(os, "stat", change_marker)
        report = sync_project(ctx)
    assert report.errors == 1 and report.interrupted == report.imported == 0
    assert sync_project(ctx).interrupted == int(not starting)


def test_waiting_for_another_writer_is_cancellable(ctx):
    _live(ctx)
    with ThreadPoolExecutor(max_workers=1) as pool, ctx.lock:
        waiting = pool.submit(sync_project, ctx)
        ctx.pipe.cancel()
        with pytest.raises(ExternalCallCancelledError):
            waiting.result(timeout=3)
