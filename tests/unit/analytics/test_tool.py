import json
from threading import Lock

import pytest
from roboz.exceptions import ExternalCallCancelledError
from roboz.models import Empty
from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database.connection import archive
from robozium.analytics.models import Totals
from robozium.analytics.tool import (
    sync_project_analytics,
    update_conversation_analytics,
)


def test_repeated_updates_report_issues_and_retry_after_another_writer(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("review")
    data = tmp_path / "tool-data"
    update = update_conversation_analytics(AnalyticsContext(sandbox, data, EventPipe(), Lock()))
    folder = sandbox.project_logs_dir() / "agent/2026/12/21"
    folder.mkdir(parents=True)
    (folder / "closed.json").write_text(json.dumps({
        "conversation_id": "closed", "schema_version": 6, "agent_name": "agent",
        "metadata": {"custom": {"agent_type": "root", "agent_family": "agent"}},
        "started_at": "2026-12-21T11:00:00Z", "status": "completed",
    }))
    with archive(data):
        assert update(Empty(), []).status == "busy"
    first = update(Empty(), [])
    assert first.status == "updated"
    assert first.ingestion.imported == 1
    assert first.totals == Totals(1, 0, 0, 0)
    (folder / "broken.json").write_text("private-log-content")
    second = update(Empty(), [])
    assert second.status == "partial"
    assert second.ingestion.unchanged == second.ingestion.errors == 1
    assert "broken.json" in second.ingestion.issues[0]
    assert "private-log-content" not in second.model_dump_json()
    assert second.totals == first.totals


def test_cancellation_and_invalid_storage_do_not_start_an_update(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("review")
    data = tmp_path / "tool-data"
    pipe = EventPipe()
    update = update_conversation_analytics(AnalyticsContext(sandbox, data, pipe, Lock()))
    pipe.cancel()
    with pytest.raises(ExternalCallCancelledError):
        update(Empty(), [])
    assert not data.exists()
    data.mkdir()
    (data / "conversation_analytics").symlink_to(tmp_path)
    update = update_conversation_analytics(AnalyticsContext(sandbox, data, EventPipe(), Lock()))
    assert update(Empty(), []).status == "failed"
    assert not (tmp_path / "conversations.sqlite3").exists()


def test_automatic_sync_sanitizes_issues_and_respects_cancellation(tmp_path, caplog):
    sandbox = Sandbox(tmp_path).for_project("review")
    folder = sandbox.project_logs_dir() / "agent/2026/12/21"
    folder.mkdir(parents=True)
    (folder / "private-name.json").write_text("private-content")
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    sync = sync_project_analytics(ctx)
    result = sync(Empty(), [])
    assert "Project analytics sync incomplete (errors=1)" in caplog.text
    assert "private" not in caplog.text + result.model_dump_json()
    ctx.pipe.cancel()
    with pytest.raises(ExternalCallCancelledError):
        sync(Empty(), [])
