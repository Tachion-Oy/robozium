import json

import pytest
from roboz.exceptions import ExternalCallCancelledError
from roboz.models import Empty

from robozium.analytics.database.connection import archive
from robozium.hub.utils import load_hub


def test_librarian_bound_without_optional_tool_uses_hub_lock_and_own_pipe():
    hub = load_hub()
    project = hub.project("demo")
    definition = hub.configure_deployment(
        project.sandbox, project.slug, endpoint_getter=lambda: hub.settings.default_model,
        downloads_dir=project.attachments_dir,
    )
    definition.set_capability_selection({})
    agent, (background,) = definition.build()
    assert "update_conversation_analytics" not in {tool.name for tool in agent.tools}
    tools = {t.name: t for t in background.default_tools}
    sync = tools["sync_project_analytics"]
    assert not sync.external_dependencies()
    log = project.logs / "agent/2026/12/21/run.json"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({
        "schema_version": 6, "conversation_id": "run", "agent_name": "agent",
        "started_at": "now", "status": "completed",
        "metadata": {"custom": {"agent_type": "root", "agent_family": "agent"}},
    }))
    with hub.analytics_shared.writer():
        assert "deferred" in sync(Empty(), []).value
    assert "imported=1" in sync(Empty(), []).value
    assert tools["purge_logs"](Empty(), []).value == "purge_logs: deleted=0"
    with archive(hub.tool_data_dir(project.sandbox)) as db:
        assert db.execute("SELECT conversation_id FROM dim_conversation").fetchall() == [("run",)]
    background.pipe.cancel()
    with pytest.raises(ExternalCallCancelledError):
        sync(Empty(), [])
