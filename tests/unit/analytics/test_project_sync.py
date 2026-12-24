import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from roboz.exceptions import ExternalCallCancelledError
from roboz.runtime import EventPipe
from roboz.runtime.persistence import mark_conversation_active
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext, AnalyticsSharedState
from robozium.analytics.database.connection import archive
from robozium.analytics.pipeline import sync_project, update_analytics


def start(ctx, cid):
    agent = ctx.sandbox.project_logs_dir() / "orchestrator"
    log = agent / "2026/12/21" / f"{cid}.json"
    log.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "schema_version": 6, "conversation_id": cid, "agent_name": "orchestrator",
        "metadata": {"custom": {"agent_type": "root", "agent_family": "orchestrator"}},
        "started_at": "now", "status": "running",
    }
    log.write_text(json.dumps(data))
    marker = mark_conversation_active(agent_dir=agent, conversation_id=cid)
    return log, marker, data


def test_local_sync_preserves_live_state_across_manual_rebuild(tmp_path):
    sandbox = Sandbox(tmp_path)
    shared = AnalyticsSharedState()
    data_dir = tmp_path / "data"
    one, two = (
        AnalyticsContext(sandbox.for_project(project), data_dir, EventPipe(), shared)
        for project in ("one", "two")
    )
    log, marker, data = start(one, "a")
    start(two, "b")
    assert sync_project(one).imported == 1
    assert not (two.sandbox.project_dir() / ".robozium").exists()
    assert sync_project(one).unchanged == 1
    report, totals = update_analytics(one)
    assert report.skipped_active == 2 and totals.conversations == 1
    with archive(data_dir) as db:
        assert db.execute("SELECT status, interrupted FROM dim_conversation").fetchall() == [
            ("running", 0)
        ]
    log.write_text(json.dumps({**data, "status": "completed"}))
    marker.unlink()
    assert sync_project(one).imported == 1
    with archive(data_dir) as db:
        assert db.execute("SELECT status FROM dim_conversation").fetchall() == [("completed",)]


def test_concurrent_librarians_and_cancelled_or_busy_writes(tmp_path):
    sandbox = Sandbox(tmp_path)
    shared = AnalyticsSharedState()
    data_dir = tmp_path / "data"
    contexts = [
        AnalyticsContext(sandbox.for_project(name), data_dir, EventPipe(), shared)
        for name in ("alpha", "beta")
    ]
    for ctx in contexts:
        start(ctx, ctx.sandbox.scope)
    with shared.writer(), pytest.raises(BlockingIOError):
        sync_project(contexts[0])
    barrier = Barrier(2)

    def sync(ctx):
        barrier.wait(timeout=5)
        return sync_project(ctx)

    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = list(pool.map(sync, contexts))
    assert [(r.projects, r.imported, r.errors) for r in reports] == [(1, 1, 0), (1, 1, 0)]
    with archive(data_dir) as db:
        assert db.execute("SELECT COUNT(*) FROM dim_conversation").fetchone() == (2,)
        assert db.execute("SELECT COUNT(*) FROM dim_agent").fetchone() == (1,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    contexts[0].pipe.cancel()
    with pytest.raises(ExternalCallCancelledError):
        sync_project(contexts[0])


def test_startup_reconciles_crash_and_log_finalized_before_cleanup():
    from types import SimpleNamespace

    from robozium.api.credentials import LoadedCredentials
    from robozium.api.project_service import ProjectService
    from robozium.hub.utils import load_hub

    hub = load_hub()
    project = hub.project("recovery")
    storage = hub.tool_data_dir(project.sandbox)
    ctx = AnalyticsContext(project.sandbox, storage, EventPipe(), hub.analytics_shared)
    _, crashed, _ = start(ctx, "interrupted")
    log, marker, data = start(ctx, "finished")
    assert sync_project(ctx).imported == 2
    log.write_text(json.dumps({**data, "status": "cancelled"}))
    marker.unlink()
    _, unrelated, _ = start(ctx, "unrelated")
    unrelated.unlink()
    ProjectService(hub, SimpleNamespace(), LoadedCredentials()).recover()
    assert not crashed.exists()
    with archive(storage) as db:
        assert db.execute(
            "SELECT conversation_id, status, interrupted FROM dim_conversation ORDER BY 1"
        ).fetchall() == [("finished", "cancelled", 0), ("interrupted", "running", 1)]


def test_overlapping_projects_refresh_shared_tool_usage_without_double_counting(tmp_path):
    from robozium.analytics.maintenance.aggregates import totals

    shared = AnalyticsSharedState()
    storage = tmp_path / "data"
    contexts = [
        AnalyticsContext(Sandbox(tmp_path).for_project(name), storage, EventPipe(), shared)
        for name in ("alpha", "beta")
    ]
    logs = [start(ctx, ctx.sandbox.scope) for ctx in contexts]
    tool = dict(tool_call_id="t", tool="prompt_llm", tool_type="default")
    model = dict(tool_call_id="t", call_id="m", endpoint="shared", model="writer")
    events = [
        ("tool", "started", tool),
        ("llm", "started", model),
        ("llm", "retrying", model),
        ("llm", "succeeded", {**model, "token_output": 8}),
        ("tool", "succeeded", tool),
    ]
    for count in (2, 3, 5):
        for log, marker, data in logs:
            data["runtime_events"] = [
                dict(event_id=str(i), sequence=i, created_at="now",
                     category=category, kind=kind, data=values)
                for i, (category, kind, values) in enumerate(events[:count])
            ]
            if count == 5:
                data["status"] = "completed"
            log.write_text(json.dumps(data))
            if count == 5:
                marker.unlink()
        with ThreadPoolExecutor(max_workers=2) as pool:
            reports = list(pool.map(sync_project, contexts))
        assert all(r.errors == 0 and r.imported == 1 for r in reports)
        with archive(storage) as db:
            assert db.execute("SELECT observed_llm_calls FROM dim_tool").fetchall() == [(2,)]
            assert db.execute("SELECT COUNT(*) FROM dim_model").fetchone() == (1,)
            assert db.execute("SELECT status, retries, token_output FROM fact_llm_calls").fetchall() == [
                ("succeeded" if count == 5 else "incomplete", int(count >= 3), 8 if count == 5 else None)
            ] * 2
            before = totals(db)
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        report, rebuilt = update_analytics(contexts[0])
        assert report.errors == 0 and rebuilt == before
