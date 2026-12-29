"""Capability discovery, saved choices, and run selection have separate contracts."""

import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from config_support import write_config
from deployment_support import Returning, configured_hub
from fastapi.testclient import TestClient
from roboz.deployment import (
    Capability,
    SkillLoading,
)
from roboz.models import Empty, Message
from roboz.skill import Skill
from roboz.tooling.decorators import tool
from roboz.tools import stop

from robozium.analytics.database import relations
from robozium.analytics.database.connection import archive_path, read_archive
from robozium.analytics.extract.reader import agent_directory
from robozium.api.app import create_app
from robozium.hub.utils import load_hub


class RebuiltTool(Capability):
    """Selectable tool that is a fresh copy at every build, as RoboZ's own are."""

    def __init__(self):
        super().__init__(name="optional_tool", selectable=True)

    def build(self, agent, pipe):
        return (stop.copy(name="optional_stop"),)


class SkillWithADefaultTool(Capability):
    """Selectable skill that brings a default tool, rebuilt at every build."""

    def __init__(self):
        super().__init__(name="search_team", selectable=True, loading=SkillLoading.ON_DEMAND)
        self.notes_read = 0

    def build(self, agent, pipe):
        @tool(default=True)
        def read_team_notes(input: Empty, messages: list[Message]) -> Empty:
            self.notes_read += 1
            return Empty()

        skill = Skill(name="search_team_tools", description="Test skill", instructions="Test.")
        return (skill, read_team_notes)


@pytest.fixture
def launch_api(tmp_path):
    hub = load_hub(config_file=write_config(tmp_path))
    hub = configured_hub(
        hub,
        additional_capabilities=(
            *hub.additional_capabilities,
            Returning(
                name="email", selectable=True, loading=SkillLoading.AUTOMATIC,
                value=Skill(name="email_tools", description="Test skill", instructions="Test."),
            ),
            RebuiltTool(),
            SkillWithADefaultTool(),
        ),
    )
    app = create_app(deployment=hub)
    client = TestClient(app)
    assert client.post("/projects", json={"name": "alpha"}).status_code == 200
    yield hub, app.state.run_manager, client
    app.state.run_manager.shutdown()


def catalogue(client):
    response = client.get("/capabilities")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return {row["name"]: row for row in response.json()}


def saved_file(hub, data):
    path = hub.project("alpha").capabilities_file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


def test_catalogue_uses_only_deployment_labels(launch_api):
    hub, _, client = launch_api
    labels = catalogue(client)
    assert labels["filesystem"] == {
        "name": "filesystem",
        "kind": "skill",
        "selectable": False,
        "loading": "automatic",
    }
    assert labels["optional_tool"] == {
        "name": "optional_tool",
        "kind": "tool",
        "selectable": True,
        "loading": None,
    }
    assert "snapshot_conversations" not in labels
    saved_file(hub, "{broken")
    assert catalogue(client) == labels


def test_save_and_read_are_independent_of_runs_and_other_projects(launch_api):
    hub, manager, client = launch_api
    assert client.post("/projects", json={"name": "beta"}).status_code == 200
    assert client.get("/capabilities/alpha").json() is None
    choices = {"email": "on_demand", "optional_tool": True, "removed": False}
    for response in (
        client.post("/capabilities/alpha", json=choices),
        client.get("/capabilities/alpha"),
    ):
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == choices
    path = hub.project("alpha").capabilities_file
    assert json.loads(path.read_text()) == choices
    assert client.get("/capabilities/beta").json() is None
    assert manager.list_project_runs() == []
    assert client.post("/capabilities/alpha", json={}).json() == {}
    assert client.get("/capabilities/alpha").json() == {}
    assert client.delete("/projects/alpha").status_code == 200
    assert not path.exists()


@pytest.mark.parametrize("slug, status", [("unknown", 404), ("%20", 400)])
def test_settings_require_an_existing_valid_project(launch_api, slug, status):
    _, _, client = launch_api
    assert client.get(f"/capabilities/{slug}").status_code == status
    assert client.post(f"/capabilities/{slug}", json={}).status_code == status
    assert [row["slug"] for row in client.get("/projects").json()] == ["alpha"]


def test_saved_choices_survive_restart_and_catalogue_changes_unchanged(launch_api):
    hub, manager, client = launch_api
    choices = {"email": "on_demand", "optional_tool": True}
    assert client.post("/capabilities/alpha", json=choices).status_code == 200
    path = hub.project("alpha").capabilities_file
    original, modified = path.read_bytes(), path.stat().st_mtime_ns
    manager.shutdown()
    updated = configured_hub(
        hub,
        additional_capabilities=(
            Returning(
                name="new_tool", selectable=True,
                value=stop.copy(name="new_stop"),
            ),
        ),
    )
    app = create_app(deployment=updated)
    try:
        app.state.projects.recover()
        fresh = TestClient(app)
        assert fresh.get("/capabilities/alpha").json() == choices
        labels = catalogue(fresh)
        assert "new_tool" in labels
        assert "optional_tool" not in labels
        assert path.read_bytes() == original
        assert path.stat().st_mtime_ns == modified
    finally:
        app.state.run_manager.shutdown()


@pytest.mark.parametrize(
    "selection", [None, [], {"email": 1}, {"email": "true"}, {"email": "invalid"}]
)
def test_invalid_save_preserves_previous_choices(launch_api, selection):
    hub, _, client = launch_api
    path = saved_file(hub, '{"email": "on_demand"}')
    original = path.read_bytes()
    response = client.post("/capabilities/alpha", json=selection)
    assert response.status_code == 422
    assert path.read_bytes() == original


def test_atomic_save_failure_preserves_previous_choices(launch_api, monkeypatch):
    hub, manager, client = launch_api
    path = saved_file(hub, '{"email": "on_demand"}')
    original = path.read_bytes()
    replace_file = os.replace

    def reject_replace(source, target):
        if Path(target) == path:
            raise PermissionError("read-only destination")
        return replace_file(source, target)

    monkeypatch.setattr(os, "replace", reject_replace)
    response = client.post("/capabilities/alpha", json={})
    assert response.status_code == 500
    assert response.json() == {"detail": "Could not save project capabilities"}
    assert path.read_bytes() == original
    assert not list(path.parent.glob("*.tmp"))
    assert manager.list_project_runs() == []


@pytest.mark.parametrize(
    "data", ["{broken", "[]", '{"email": "invalid"}', '{"email": 1}']
)
def test_invalid_saved_file_explains_recovery_and_can_be_replaced(launch_api, data):
    hub, _, client = launch_api
    path = saved_file(hub, data)
    response = client.get("/capabilities/alpha")
    assert response.status_code == 500
    relative = path.relative_to(hub.project("alpha").root)
    assert f"Repair or remove {relative}" in response.json()["detail"]
    assert path.read_text() == data
    assert client.post("/capabilities/alpha", json={}).status_code == 200
    assert client.get("/capabilities/alpha").json() == {}


@pytest.mark.parametrize("selection", [None, {}, {"email": "on_demand"}])
def test_run_creation_does_not_read_or_write_saved_choices(launch_api, selection):
    hub, _, client = launch_api
    path = saved_file(hub, "{broken")
    original, modified = path.read_bytes(), path.stat().st_mtime_ns
    response = client.post(
        "/run/create", json={"project": "alpha", "capabilities": selection}
    )
    assert response.status_code == 200
    effective = client.get(f"/run/{response.json()['run_id']}").json()["capabilities"]
    assert effective["email"] == (
        "automatic" if selection is None else selection.get("email", False)
    )
    assert path.read_bytes() == original
    assert path.stat().st_mtime_ns == modified


def test_saving_choices_does_not_change_an_active_run(launch_api):
    _, _, client = launch_api
    run = client.post(
        "/run/create", json={"project": "alpha", "capabilities": {}}
    ).json()["run_id"]
    choices = {"email": "on_demand"}
    assert client.post("/capabilities/alpha", json=choices).status_code == 200
    assert client.get(f"/run/{run}").json()["capabilities"]["email"] is False
    assert client.get("/capabilities/alpha").json() == choices


@pytest.mark.parametrize("symlink", [False, True])
def test_saving_leaves_existing_user_capabilities_artifact_untouched(
    launch_api, symlink
):
    hub, _, client = launch_api
    root = hub.project("alpha").root
    artifact = root / "capabilities.json"
    if symlink:
        report = root / "report.txt"
        report.write_text("User document", encoding="utf-8")
        artifact.symlink_to(report.name)
    else:
        artifact.write_text('{"generated_report": {"tools": []}}', encoding="utf-8")
    original = artifact.read_bytes()
    assert client.get("/capabilities/alpha").json() is None
    assert client.post("/capabilities/alpha", json={"email": True}).status_code == 200
    assert artifact.read_bytes() == original


@pytest.mark.parametrize("redirect", ["file", "directory"])
def test_metadata_symlinks_are_rejected_without_overwriting_targets(
    launch_api, redirect
):
    hub, _, client = launch_api
    project = hub.project("legacy")
    project.root.mkdir()
    target = project.root / "user-data"
    target.mkdir()
    report = target / "capabilities.json"
    report.write_text('{"email": true}', encoding="utf-8")
    path = project.capabilities_file
    if redirect == "file":
        path.parent.mkdir()
        path.symlink_to(report)
    else:
        path.parent.symlink_to(target, target_is_directory=True)
    assert client.get("/capabilities/legacy").status_code == 500
    assert client.post("/capabilities/legacy", json={}).status_code == 500
    assert report.read_text() == '{"email": true}'


def test_saving_cannot_recreate_a_project_being_deleted(launch_api, monkeypatch):
    hub, _, client = launch_api
    entered, release, attempted, returned = Event(), Event(), Event(), Event()
    remove = shutil.rmtree

    def blocking_remove(path):
        entered.set()
        assert release.wait(3)
        remove(path)

    def save():
        attempted.set()
        try:
            return client.post("/capabilities/alpha", json={"email": True})
        finally:
            returned.set()

    monkeypatch.setattr(shutil, "rmtree", blocking_remove)
    with ThreadPoolExecutor(max_workers=2) as pool:
        deletion = pool.submit(client.delete, "/projects/alpha")
        try:
            assert entered.wait(3)
            saving = pool.submit(save)
            assert attempted.wait(3)
            assert not returned.wait(0.05)
        finally:
            release.set()
        assert deletion.result(timeout=3).status_code == 200
        assert saving.result(timeout=3).status_code == 404
    assert not hub.project("alpha").root.exists()


def test_duplicate_project_creation_preserves_saved_choices(launch_api):
    hub, _, client = launch_api
    path = saved_file(hub, '{"email": true}')
    assert client.post("/projects", json={"name": "Alpha"}).status_code == 409
    assert path.read_text() == '{"email": true}'


@pytest.mark.parametrize(
    "selection",
    [
        {"missing": True},
        {"stop": False},
        {"filesystem": False},
        {"email": "invalid"},
        {"email": 1},
        {"email": "true"},
        {"optional_tool": "on_demand"},
    ],
)
def test_invalid_selection_does_not_register_a_run(launch_api, selection):
    hub, manager, client = launch_api
    response = client.post(
        "/run/create", json={"project": "alpha", "capabilities": selection}
    )
    assert response.status_code == 422
    assert manager.list_project_runs() == []
    assert not hub.project("alpha").capabilities_file.exists()


@pytest.mark.parametrize(
    "selection, email, optional",
    [
        (None, "automatic", True),
        ({}, False, False),
        ({"email": True}, "automatic", False),
        ({"email": "on_demand", "optional_tool": True}, "on_demand", True),
    ],
)
def test_effective_selection_controls_the_build(launch_api, selection, email, optional):
    hub, manager, client = launch_api
    body = {"project": "alpha"}
    if selection is not None:
        body["capabilities"] = selection
    response = client.post("/run/create", json=body)
    assert response.status_code == 200
    run_id = response.json()["run_id"]
    choices = client.get(f"/run/{run_id}").json()["capabilities"]
    assert choices["email"] == email
    assert choices["optional_tool"] is optional
    assert manager.get_run(run_id)["worker_alive"] is False
    project = hub.project("alpha")
    definition = hub.configure_deployment(
        project.sandbox,
        project.slug,
        endpoint_getter=lambda: hub.settings.default_model,
        downloads_dir=project.attachments_dir,
    )
    definition.set_capability_selection(manager.get_run(run_id)["capabilities"])
    root, (maintenance,) = definition.build()
    loading = {skill.name: skill.auto_load for skill in root.skills}
    assert loading["filesystem"] and not loading["context_maintenance"]
    assert ("optional_stop" in {tool.name for tool in root.tools}) is optional
    assert loading.get("email_tools") == {"automatic": True, "on_demand": False}.get(email)
    assert maintenance.name == "librarian"
    assert maintenance.default_tools[0].name == "sync_project_analytics"
    assert maintenance.default_tools[1].name == "snapshot_conversations"


def test_reuse_compares_effective_choices_and_projects_are_independent(launch_api):
    _, _, client = launch_api
    first = client.post(
        "/run/create", json={"project": "alpha", "capabilities": {"email": True}}
    )
    assert first.status_code == 200
    for body in (
        {"project": "alpha"},
        {"project": "alpha", "capabilities": {"email": "automatic"}},
    ):
        assert client.post("/run/create", json=body).json() == first.json()
    assert (
        client.post(
            "/run/create", json={"project": "alpha", "capabilities": {}}
        ).status_code
        == 409
    )
    assert client.post("/projects", json={"name": "beta"}).status_code == 200
    second = client.post(
        "/run/create", json={"project": "beta", "capabilities": {}}
    ).json()["run_id"]
    assert client.get(f"/run/{second}").json()["capabilities"]["email"] is False
    assert (
        client.get(f"/run/{first.json()['run_id']}").json()["capabilities"]["email"]
        == "automatic"
    )


def test_relaunch_replaces_choices_and_preserves_project_memory(launch_api):
    hub, _, client = launch_api
    project = hub.project("alpha")
    project.memory.mkdir(parents=True)
    memory = project.memory / "memory.md"
    memory.write_text("Remember the user's project preferences.")
    first = client.post(
        "/run/create", json={"project": "alpha", "capabilities": {"email": True}}
    ).json()["run_id"]
    assert client.post("/projects/alpha/cancel").status_code == 200
    second = client.post(
        "/run/create",
        json={"project": "alpha", "capabilities": {"optional_tool": True}},
    ).json()["run_id"]
    assert second != first
    choices = client.get(f"/run/{second}").json()["capabilities"]
    assert choices["email"] is False
    assert choices["optional_tool"] is True
    assert client.get(f"/run/{first}").json()["capabilities"]["email"] == "automatic"
    assert memory.read_text() == "Remember the user's project preferences."
    assert list(project.memory.iterdir()) == [memory]


@pytest.mark.parametrize("enabled", [False, True])
def test_worker_builds_with_the_creation_selection(launch_api, enabled):
    from types import SimpleNamespace

    from roboz.llm import LLMEndpoint, LLMPricing, MockLLMEndpoint

    hub, _, _ = launch_api
    requests = []

    def complete(**request):
        requests.append(request)
        return SimpleNamespace(
            usage=None,
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "action": "stop",
                                "rationale": "done",
                                "value": "finished",
                            }
                        )
                    ),
                )
            ],
        )

    endpoint = LLMEndpoint(
        client=SimpleNamespace(
            models=object(),
            close=lambda: None,
            chat=SimpleNamespace(completions=SimpleNamespace(create=complete)),
        ),
        api_name="test",
        model_name="selection",
        prices=LLMPricing(
            input_price_per_million_tokens=0.1, output_price_per_million_tokens=0.4
        ),
        stream=False,
    )
    hub = configured_hub(
        hub,
        models={"Test": endpoint},
        default_model=endpoint,
        memory_endpoint=MockLLMEndpoint([]),
    )
    app = create_app(deployment=hub)
    client = TestClient(app)
    try:
        run_id = client.post(
            "/run/create",
            json={
                "project": "alpha",
                "capabilities": {"optional_tool": enabled},
            },
        ).json()["run_id"]
        assert client.get(f"/run/{run_id}/stream").status_code == 200
        assert client.get(f"/run/{run_id}").json()["status"] == "completed"
        assert ("optional_stop" in json.dumps(requests[0]["messages"])) is enabled
    finally:
        app.state.run_manager.shutdown()


def scripted_api(hub, replies, *, memory_responses=()):
    from types import SimpleNamespace

    from roboz.llm import LLMEndpoint, LLMPricing, MockLLMEndpoint

    requests = []

    def complete(**request):
        requests.append(json.dumps(request["messages"]))
        reply = replies.pop(0)
        if callable(reply):
            reply = reply(json.loads(request["messages"][-1]["content"]))
        return SimpleNamespace(
            usage=None,
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=json.dumps(reply))
                )
            ],
        )

    endpoint = LLMEndpoint(
        client=SimpleNamespace(
            models=object(),
            close=lambda: None,
            chat=SimpleNamespace(completions=SimpleNamespace(create=complete)),
        ),
        api_name="test",
        model_name="selection",
        prices=LLMPricing(
            input_price_per_million_tokens=0.1, output_price_per_million_tokens=0.4
        ),
        stream=False,
    )
    hub = configured_hub(
        hub,
        models={"Test": endpoint},
        default_model=endpoint,
        memory_endpoint=MockLLMEndpoint(list(memory_responses)),
    )
    app = create_app(deployment=hub)
    return app.state.run_manager, TestClient(app), requests


def launch(manager, client, selection):
    run_id = client.post(
        "/run/create", json={"project": "alpha", "capabilities": selection}
    ).json()["run_id"]
    assert manager.start_run(run_id)
    return run_id


def wait_for_status(client, run_id, status):
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        state = client.get(f"/run/{run_id}").json()
        if state["status"] == status:
            return
        assert state["status"] != "failed", state
        time.sleep(0.02)
    raise AssertionError(f"run did not reach {status}")


WAIT = {"action": "prompt_user", "rationale": "", "value": "waiting"}
CALL_OPTIONAL = {"action": "optional_stop", "rationale": "", "value": "finished"}
INSPECT = {"action": "inspect_self", "rationale": "", "operation": "tools"}


def test_tool_added_to_a_waiting_run_is_listed_callable_and_saved(launch_api):
    hub, _, _ = launch_api
    manager, client, requests = scripted_api(hub, [WAIT, INSPECT, CALL_OPTIONAL])
    try:
        run_id = launch(manager, client, {})
        wait_for_status(client, run_id, "awaiting_user_input")
        assert "optional_stop" not in requests[0]
        choices = {"optional_tool": True}
        response = client.post(
            "/capabilities/alpha", params={"run_id": run_id}, json=choices
        )
        assert response.status_code == 200
        assert response.json() == choices
        assert client.get("/capabilities/alpha").json() == choices
        assert client.get(f"/run/{run_id}").json()["capabilities"]["optional_tool"] is True
        assert client.post(f"/run/{run_id}/reply", json={"content": "go"}).status_code == 200
        wait_for_status(client, run_id, "completed")
        assert "Added during this conversation" in requests[2]
        assert "optional_stop" in requests[2]
    finally:
        manager.shutdown()


def test_conversation_analytics_enabled_in_details_updates_shared_database(launch_api):
    hub, _, client = launch_api
    data = hub.tool_data_dir(hub.settings.sandbox)
    database = archive_path(data)
    assert catalogue(client)["conversation_analytics"] == {
        "name": "conversation_analytics", "selectable": True, "kind": "tool", "loading": None
    }
    hub.definition.external_dependencies()
    assert not database.parent.exists()
    other = hub.project("history")
    other.archived_file.parent.mkdir(parents=True)
    other.archived_file.touch()
    source = other.logs / "agent/2026/12/21/old.json"
    source.parent.mkdir(parents=True)
    source.write_text(json.dumps({
        "schema_version": 6, "conversation_id": "old", "agent_name": "agent",
        "metadata": {"custom": {"agent_type": "root", "agent_family": "agent"}},
        "status": "completed", "started_at": "2026-12-21T12:00:00Z",
        "messages": [{"message_id": "one", "sequence": 1, "role": "system",
                      "created_at": "2026-12-21T12:00:01Z", "content": "private-history"}],
    }))
    update = {"action": "update_conversation_analytics", "rationale": "refresh"}
    finish = {"action": "stop", "rationale": "done", "value": "finished"}
    manager, client, requests = scripted_api(hub, [WAIT, INSPECT, update, finish])
    try:
        run_id = launch(manager, client, {})
        wait_for_status(client, run_id, "awaiting_user_input")
        assert update["action"] not in requests[0]
        choices = {"conversation_analytics": True}
        response = client.post("/capabilities/alpha", params={"run_id": run_id}, json=choices)
        assert response.status_code == 200
        assert client.get("/capabilities/alpha").json() == choices
        assert client.post(
            f"/run/{run_id}/reply", json={"content": "Update the conversation database"}
        ).status_code == 200
        wait_for_status(client, run_id, "completed")
        assert update["action"] in requests[2]
        assert "skipped_active" in requests[3] and "private-history" not in requests[3]
        with read_archive(data) as db:
            assert db.execute(
                f"""SELECT name, archived FROM {relations.CONVERSATION} JOIN {relations.PROJECT} USING (project_id)
                   WHERE conversation_id = 'old'"""
            ).fetchall() == [("history", 1)]
            assert db.execute(
                f"SELECT content FROM {relations.MESSAGES} WHERE conversation_id = 'old'"
            ).fetchall() == [("private-history",)]
    finally:
        manager.shutdown()


def test_launch_tool_switched_off_answers_with_a_notice_and_on_again_runs(launch_api):
    hub, _, _ = launch_api
    manager, client, requests = scripted_api(
        hub, [WAIT, CALL_OPTIONAL, WAIT, CALL_OPTIONAL]
    )
    try:
        run_id = launch(manager, client, {"optional_tool": True})
        for selection in ({}, {"optional_tool": True}):
            wait_for_status(client, run_id, "awaiting_user_input")
            response = client.post(
                "/capabilities/alpha", params={"run_id": run_id}, json=selection
            )
            assert response.status_code == 200
            assert client.post(f"/run/{run_id}/reply", json={"content": "go"}).status_code == 200
            wait_for_status(client, run_id, "running")
        wait_for_status(client, run_id, "completed")
        assert "`optional_stop` is no longer available" in requests[2]
    finally:
        manager.shutdown()


def test_three_changes_before_one_reply_leave_the_run_alive(launch_api):
    hub, _, _ = launch_api
    load_skill = {"action": "search_team_tools", "rationale": ""}
    manager, client, _ = scripted_api(
        hub, [WAIT, load_skill, {"action": "stop", "rationale": "", "value": "finished"}]
    )
    try:
        run_id = launch(manager, client, {})
        wait_for_status(client, run_id, "awaiting_user_input")
        for selection in ({"search_team": "on_demand"}, {}, {"search_team": "on_demand"}):
            response = client.post(
                "/capabilities/alpha", params={"run_id": run_id}, json=selection
            )
            assert response.status_code == 200
        assert client.post(f"/run/{run_id}/reply", json={"content": "go"}).status_code == 200
        wait_for_status(client, run_id, "completed")
        assert client.get(f"/run/{run_id}").json()["capabilities"]["search_team"] == "on_demand"
        search_team = next(c for c in hub.additional_capabilities if c.name == "search_team")
        assert search_team.notes_read == 2
    finally:
        manager.shutdown()


def test_a_finished_or_unknown_run_is_not_changed_and_nothing_is_saved(launch_api):
    hub, _, _ = launch_api
    manager, client, _ = scripted_api(
        hub, [{"action": "stop", "rationale": "", "value": "finished"}]
    )
    try:
        run_id = launch(manager, client, {})
        wait_for_status(client, run_id, "completed")
        for run, status in ((run_id, 409), ("unknown", 404)):
            response = client.post(
                "/capabilities/alpha", params={"run_id": run}, json={"optional_tool": True}
            )
            assert response.status_code == status
        assert not hub.project("alpha").capabilities_file.exists()
    finally:
        manager.shutdown()


def test_invalid_selection_for_a_run_changes_and_saves_nothing(launch_api):
    hub, _, _ = launch_api
    manager, client, _ = scripted_api(hub, [WAIT])
    try:
        run_id = launch(manager, client, {})
        wait_for_status(client, run_id, "awaiting_user_input")
        response = client.post(
            "/capabilities/alpha", params={"run_id": run_id}, json={"filesystem": False}
        )
        assert response.status_code == 422
        assert client.get(f"/run/{run_id}").json()["capabilities"]["optional_tool"] is False
        assert not hub.project("alpha").capabilities_file.exists()
    finally:
        manager.shutdown()


@pytest.fixture
def fast_librarian(monkeypatch):
    from importlib import import_module

    sleep_tool = import_module("roboz.shed.tools.sleep")
    monkeypatch.setattr(sleep_tool, "pause", lambda seconds: time.sleep(seconds / 1000))


def _observed_logs(hub):
    data = hub.tool_data_dir(hub.settings.sandbox)
    if not archive_path(data).exists():
        return {}
    with read_archive(data) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_schema WHERE name = ?", (relations.CONVERSATION,)
        ).fetchone():
            return {}
        return {
            cid: (agent, status, interrupted, content)
            for cid, agent, status, interrupted, content in db.execute(
                f"""SELECT conversation_id, name, d.status, d.interrupted, content
                   FROM {relations.CONVERSATION} d JOIN {relations.AGENT} USING (agent_id)
                   JOIN {relations.METADATA} USING (conversation_id)
                   JOIN {relations.RAW_LOGS} USING (raw_id)"""
            )
        }


def _wait_for_cycles(hub, projects=1):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        rows = _observed_logs(hub)
        synced = [
            cid for cid, (agent, status, _, content) in rows.items()
            if agent == "librarian" and status == "running" and any(
                event["kind"] == "succeeded" and event["data"].get("tool") == "sync_project_analytics"
                for event in json.loads(content)["runtime_events"]
            )
        ]
        if len(synced) == projects and len(rows) == projects * 2:
            return rows
        time.sleep(0.02)
    pytest.fail("Librarian cycles did not collect both running agents per project")


def _wait_for_idle(manager):
    deadline = time.monotonic() + 15
    while manager.project_is_busy("alpha"):
        if time.monotonic() >= deadline:
            pytest.fail("Background maintenance did not finish")
        time.sleep(0.02)


def test_librarians_collect_both_agents_in_parallel_without_optional_tool(launch_api, fast_librarian):
    hub, _, _ = launch_api
    manager, client, _ = scripted_api(hub, [WAIT, WAIT])
    try:
        assert client.post("/projects", json={"name": "beta"}).status_code == 200
        for slug in ("alpha", "beta"):
            run_id = client.post(
                "/run/create", json={"project": slug, "capabilities": {}}
            ).json()["run_id"]
            assert manager.start_run(run_id)
            wait_for_status(client, run_id, "awaiting_user_input")
            assert not manager.get_run(run_id)["capabilities"]["conversation_analytics"]
        rows = _wait_for_cycles(hub, projects=2)
        assert sorted(row[:3] for row in rows.values()) == [
            ("librarian", "running", 0), ("librarian", "running", 0),
            ("orchestrator", "running", 0), ("orchestrator", "running", 0),
        ]
    finally:
        assert manager.shutdown()


@pytest.mark.parametrize("outcome", ["completed", "failed", "cancelled", "shutdown", "crash"])
def test_next_launch_reconciles_previous_agents(launch_api, fast_librarian, outcome):
    from roboz.runtime.persistence import mark_conversation_active
    from roboz.shed.tools.consolidate_memory_prompts import MemorySection
    from roboz.shed.tools.snapshot_conversation_prompts import SnapshotSection

    hub, _, _ = launch_api
    hub = configured_hub(hub, transcription_endpoint=None, additional_dependencies=())
    finish = {"action": "stop", "rationale": "done", "value": "finished"}
    if outcome == "failed":
        @tool
        def fail_run(input: Empty, messages: list[Message]) -> Empty:
            """End the scripted run with a tool failure."""
            raise RuntimeError("scripted failure")

        hub = configured_hub(hub, additional_capabilities=(Returning(name="fail", value=fail_run),))
        finish = {"action": "fail_run", "rationale": "fail"}
    memory = [
        {"value": "\n".join(f"{h}\n- None." for h in sections)}
        for sections in (SnapshotSection, MemorySection)
    ]
    manager, client, _ = scripted_api(hub, [WAIT, finish], memory_responses=memory)
    with client:
        run_id = launch(manager, client, {})
        wait_for_status(client, run_id, "awaiting_user_input")
        live = _wait_for_cycles(hub)
        if outcome in ("completed", "failed"):
            assert client.post(f"/run/{run_id}/reply", json={"content": "go"}).status_code == 200
            wait_for_status(client, run_id, outcome)
            _wait_for_idle(manager)
        elif outcome == "cancelled":
            manager.cancel_runs_for_project("alpha")
            wait_for_status(client, run_id, "cancelled")
            _wait_for_idle(manager)

    logs = hub.project("alpha").logs
    paths = {path.stem: path for path in logs.rglob("*.json")}
    assert paths.keys() == live.keys()
    if outcome in ("completed", "failed"):
        after = _observed_logs(hub)
        assert sorted(row[:3] for row in after.values()) == [
            ("librarian", "running", 0), ("orchestrator", outcome, 0)
        ]
        assert all(json.loads(path.read_bytes())["status"] != "running" for path in paths.values())
    if outcome == "crash":
        for cid, path in paths.items():
            path.write_bytes(live[cid][3])
            mark_conversation_active(agent_dir=agent_directory(path), conversation_id=cid)
    previous = {cid: path.read_bytes() for cid, path in paths.items()}
    manager, client, _ = scripted_api(hub, [WAIT])
    with client:
        run_id = launch(manager, client, {})
        wait_for_status(client, run_id, "awaiting_user_input")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            rows = _observed_logs(hub)
            if len(rows) == 4 and all(
                rows[cid][1:] == (json.loads(raw)["status"], int(outcome == "crash"), raw)
                for cid, raw in previous.items()
            ):
                break
            time.sleep(0.02)
        else:
            pytest.fail("Previous run did not reconcile on relaunch")


@pytest.mark.parametrize("extension", ["png", "chart.json"])
def test_evaluations_conversation(launch_api, outputs, extension):
    from robozium.analytics import EVALUATIONS
    from robozium.analytics.database.connection import archive, identifier
    from robozium.analytics.skill import DAILY_LATENCY, REJECTION_RATE

    hub, _, client = launch_api
    assert catalogue(client)["evaluations"]["loading"] == "on_demand"
    data = hub.tool_data_dir(hub.settings.sandbox)
    with archive(data) as db, db:
        db.executescript(f"""
            INSERT INTO {relations.RAW_PROJECTS} VALUES ('p', 'Review', 0);
            INSERT INTO {relations.PROJECT} VALUES ('p', 'Review', 0, NULL);
            INSERT INTO {relations.RAW_LOGS} (content, sha256, source_path) VALUES (X'01', 'a', 'a');
            INSERT INTO {relations.METADATA}
                VALUES ('p', 'c', 1, 6, 'Review', 'agent', 'now', NULL, 'running', 0);
            INSERT INTO {relations.AGENT} VALUES (1, 'agent', 'root', 'agent');
            INSERT INTO {relations.CONVERSATION} VALUES ('c', 1, 'p', 'now', NULL, 'running', 0);
            INSERT INTO {relations.TOOL} VALUES (1, 'prompt_llm', 'default', 3),
                                        (2, 'snapshot_conversations', 'default', 1);
            INSERT INTO {relations.MODEL} VALUES (1, 'api', 'A'), (2, 'api', 'B');
            INSERT INTO {relations.TOOL_CALLS} VALUES
                ('c','e1','a',1,1,'now','succeeded',NULL,NULL),
                ('c','e2','b',1,4,'now','succeeded',NULL,NULL),
                ('c','e3','c',1,7,'now','succeeded',NULL,NULL),
                ('c','e4','d',2,9,'now','succeeded',NULL,NULL);
            INSERT INTO {relations.LLM_CALLS} (conversation_id,call_id,tool_call_id,model_id,sequence,
                                        created_at,status,retries,duration_ms) VALUES
                ('c','1','a',1,2,'2026-12-01','succeeded',0,300),
                ('c','2','b',1,5,'2026-12-02','succeeded',0,100),
                ('c','3','c',2,8,'2026-12-02','succeeded',0,200),
                ('c','4','d',2,10,'2026-12-02','succeeded',0,400);
            INSERT INTO {relations.MESSAGES} VALUES
                ('c','1',3,'now','error','error',NULL,NULL,'','a'),
                ('c','2',6,'now','assistant','assistant_action','stop',NULL,'','b');
        """)
        assert ("2026-12-02", "snapshot_conversations", "default", 1, 400) in db.execute(
            DAILY_LATENCY.format(outputs=outputs)
        ).fetchall()

    scoped = REJECTION_RATE.replace("WHERE", "WHERE project_name = 'Review' AND")
    comparison = scoped.format(outputs=outputs)
    daily = scoped.replace("SELECT", "SELECT date(created_at) AS day,").replace(
        "GROUP BY", "GROUP BY day,"
    ).format(outputs=outputs)

    latency = f"""SELECT date(created_at) AS day, model_name, count(duration_ms) AS timed,
                        avg(duration_ms) AS mean_ms
                 FROM {outputs}
                 WHERE project_name = 'Review' AND model_name IN ('A', 'B')
                 GROUP BY day, model_name ORDER BY day, model_name"""
    means = latency.replace("count(duration_ms) AS timed,", "")
    with archive(data) as db:
        assert db.execute(comparison).fetchall() == [
            ("api", "A", 2, 1, 50.0), ("api", "B", 0, None, None),
        ]
        expected = [[list(row) for row in db.execute(sql)] for sql in (comparison, daily, means, latency)]

    previews = []
    paths = []
    latest = None

    def query(sql):
        return {"action": "query_evaluations", "rationale": "count", "sql": sql}

    def compare(result):
        source = next(name for name, columns in result["sources"].items()
                      if {"model_name", "reprompts", "output_rejected"} <= set(columns))
        return query(scoped.format(outputs=identifier(source)))

    def plot(metric, title, *, trend=True):
        def call(result):
            nonlocal latest
            if "path" in result:
                paths.append(result["path"])
            else:
                previews.append(result["preview"])
                latest = result["result_id"]
            return {
                "action": "plot_evaluations", "rationale": "compare", "result_id": latest,
                "filename": f"{metric}.{extension}", "chart": "line" if trend else "bar",
                "x": "day" if trend else "model_name", "y": metric, "title": title,
                "hue": "model_name" if trend else None,
            }
        return call

    def inline(result):
        paths.append(result["path"])
        return dict(WAIT, value="\n".join(f"![Review]({path})" for path in paths))

    def number(result):
        return dict(WAIT, value=f'{result["preview"][0][0]} rejected in Review.')

    def matches(result):
        return dict(WAIT, value=f'{result["row_count"]} matching responses in Review.')

    manager, client, requests = scripted_api(hub, [
        WAIT, {"action": "evaluations", "rationale": "compare models"},
        {"action": "query_evaluations", "rationale": "discover sources"},
        compare, plot("rejection_pct", "Rejected (%)", trend=False), inline,
        query(daily), plot("rejection_pct", "Daily rejections (%)"), inline,
        query(means), plot("mean_ms", "Mean latency (ms)"), inline,
        query(latency), plot("mean_ms", "Mean latency (ms)"), plot("timed", "Timed calls"), inline,
        query(f"SELECT sum(output_rejected) FROM {outputs} WHERE project_name='Review'"),
        number,
        query(f"SELECT model_name FROM {outputs} "
              "WHERE project_name='Review' AND model_name='Missing'"),
        matches, {"action": "stop", "rationale": "", "value": "done"},
    ])
    try:
        run_id = launch(manager, client, {})

        def ask(question):
            paths.clear()
            assert client.post(f"/run/{run_id}/reply", json={"content": question}).status_code == 200
            wait_for_status(client, run_id, "awaiting_user_input")
            return manager.get_run(run_id)["current_prompt"]

        wait_for_status(client, run_id, "awaiting_user_input")
        assert "query_evaluations" not in requests[0]
        saved = {}
        for question, names in [
            ("Compare first-response rejection rates by model in Review", ["rejection_pct"]),
            ("Show that by day", ["rejection_pct-2"]),
            ("Compare daily latency for models A and B across all calls", ["mean_ms"]),
            ("Show both mean latency and timed calls", ["mean_ms-2", "timed"]),
        ]:
            folder = hub.project("alpha").artifact_dir(EVALUATIONS)
            relative = folder.relative_to(hub.settings.sandbox.root)
            files = [f"{relative}/{name}.{extension}" for name in names]
            assert ask(question) == "\n".join(f"![Review]({path})" for path in files)
            for path in files:
                response = client.get(f"/files/{path}")
                assert response.status_code == 200
                if extension == "png":
                    assert response.content.startswith(b"\x89PNG")
                else:
                    assert int(response.headers["content-length"]) == len(response.content)
                    assert response.json()["version"] == 1
                    assert response.json()["series"]
                saved[path] = response.content
        assert previews == expected
        assert "plot_evaluations" in requests[2]
        assert ask("How many outputs were rejected?") == "1 rejected in Review."
        assert ask("Any responses from model Missing?") == "0 matching responses in Review."
        assert client.post(f"/run/{run_id}/reply", json={"content": "done"}).status_code == 200
        wait_for_status(client, run_id, "completed")
        for path, content in saved.items():
            assert client.get(f"/files/{path}").content == content
    finally:
        manager.shutdown()
