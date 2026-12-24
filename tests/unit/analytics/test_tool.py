import json

import pytest
from roboz.exceptions import ExternalCallCancelledError
from roboz.models import Empty
from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext, AnalyticsSharedState
from robozium.analytics.database.connection import archive
from robozium.analytics.models import Totals
from robozium.analytics.tool import update_conversation_analytics


def test_repeated_updates_report_issues_and_retry_after_another_writer(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("review")
    data = tmp_path / "tool-data"
    update = update_conversation_analytics(AnalyticsContext(sandbox, data, EventPipe(), AnalyticsSharedState()))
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
    update = update_conversation_analytics(AnalyticsContext(sandbox, data, pipe, AnalyticsSharedState()))
    pipe.cancel()
    with pytest.raises(ExternalCallCancelledError):
        update(Empty(), [])
    assert not data.exists()
    data.mkdir()
    (data / "conversation_analytics").symlink_to(tmp_path)
    update = update_conversation_analytics(AnalyticsContext(sandbox, data, EventPipe(), AnalyticsSharedState()))
    assert update(Empty(), []).status == "failed"
    assert not (tmp_path / "conversations.sqlite3").exists()


def test_hub_coordinates_deployments_and_releases_writer_after_failure():
    from robozium.hub.utils import load_hub

    hub = load_hub()

    def bind(name):
        project = hub.project(name)
        definition = hub.configure_deployment(
            project.sandbox, name,
            endpoint_getter=lambda: hub.settings.default_model,
            downloads_dir=project.attachments_dir,
        )
        definition.set_capability_selection({"conversation_analytics": True})
        agent, _ = definition.build()
        return next(t for t in agent.tools if t.name == "update_conversation_analytics")

    first, second = bind("one"), bind("two")
    with pytest.raises(RuntimeError, match="aborted"), hub.analytics_shared.writer():
        assert first(Empty(), []).status == second(Empty(), []).status == "busy"
        with load_hub().analytics_shared.writer():
            raise RuntimeError("aborted")
    hub.settings.sandbox.projects_dir.mkdir(parents=True, exist_ok=True)
    assert second(Empty(), []).status == "updated"
