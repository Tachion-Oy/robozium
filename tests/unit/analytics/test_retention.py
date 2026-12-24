import json
import os

import pytest
from roboz.runtime import EventPipe
from roboz.runtime.persistence import mark_conversation_active
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext, AnalyticsSharedState
from robozium.analytics.database.connection import archive
from robozium.analytics.maintenance.retention import MAX_LOG_FILES, prune_logs
from robozium.analytics.pipeline import sync_project


@pytest.fixture
def project(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("review")
    ctx = AnalyticsContext(sandbox, tmp_path / "data", EventPipe(), AnalyticsSharedState())
    folder = sandbox.project_logs_dir() / "agent/2026/12/21"
    folder.mkdir(parents=True)
    logs = []
    for index in range(3):
        path = folder / f"{index}.json"
        path.write_text(json.dumps({
            "schema_version": 6, "conversation_id": str(index), "started_at": "now",
            "agent_name": "agent", "status": "completed",
            "metadata": {"custom": {"agent_type": "root", "agent_family": "agent"}},
        }))
        os.utime(path, (index, index))
        logs.append(path)
    return ctx, logs


def test_pruning_requires_the_current_bytes_and_preserves_history(project):
    ctx, logs = project
    assert MAX_LOG_FILES == 2000
    assert prune_logs(ctx, 1) == 0
    assert sync_project(ctx).imported == 3
    with ctx.shared.writer(), pytest.raises(BlockingIOError):
        prune_logs(ctx, 1)
    assert all(p.exists() for p in logs)
    logs[0].write_bytes(logs[0].read_bytes() + b" ")
    os.utime(logs[0], (0, 0))
    assert prune_logs(ctx, 1) == 1
    assert [p.exists() for p in logs] == [True, False, True]
    with archive(ctx.tool_data_dir) as db:
        assert db.execute("SELECT COUNT(*) FROM raw_conversations").fetchone() == (3,)
        assert db.execute("SELECT COUNT(*) FROM dim_conversation").fetchone() == (3,)


def test_pruning_respects_active_markers_and_links(project):
    ctx, logs = project
    assert sync_project(ctx).imported == 3
    marker = mark_conversation_active(agent_dir=logs[0].parents[3], conversation_id="0")
    alias = logs[0].with_name("alias.json")
    alias.symlink_to(logs[0])
    assert prune_logs(ctx, 2) == 0
    assert alias.is_symlink() and logs[0].exists()
    marker.unlink()
    assert prune_logs(ctx, 2) == 1
    assert alias.is_symlink() and not logs[0].exists()


def test_retention_protects_raw_only_logs_and_failed_transformations(project):
    ctx, logs = project
    logs[0].write_bytes(b"invalid")
    data = json.loads(logs[1].read_bytes())
    del data["metadata"]
    logs[1].write_text(json.dumps(data))
    assert sync_project(ctx).errors == 2
    with archive(ctx.tool_data_dir) as db:
        assert db.execute("SELECT COUNT(*) FROM raw_conversations").fetchone() == (3,)
    assert prune_logs(ctx, 0) == 1
    assert [p.exists() for p in logs] == [True, True, False]
