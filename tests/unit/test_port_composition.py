"""Exercise the port's public-API composition, not only construction shapes."""

import json
import os
import subprocess
import sys
from dataclasses import replace
from threading import Event, Thread
from types import SimpleNamespace

import pytest
from deployment_support import configured_deployment, configured_hub, foreground_agent
from roboz.llm import LLMEndpoint, MockLLMEndpoint, estimate_conversation_tokens
from roboz.models import MessageKind, Str
from roboz.runtime import bind_api_user_io, default_event_sinks, reset_api_user_io
from roboz.runtime.events import MessageEvent
from roboz.shed.capabilities import Compactification
from roboz.shed.tools.compactification import CompactifyStatus

from robozium.hub.utils import load_hub


def _compaction_project(tmp_path):
    config = load_hub()
    project = configured_hub(
        config, sandbox=replace(config.settings.sandbox, root=tmp_path / "sandbox")
    ).project("compaction-test")
    project.root.mkdir(parents=True)
    return project


def _write_action():
    return {
        "action": "apply_patch",
        "rationale": "record progress " * 2000,
        "path": "projects/compaction-test/note.txt",
        "old_string": "",
        "new_string": "work in progress",
    }


def test_orchestrator_compacts_with_shed_and_persists_summary(tmp_path):
    project = _compaction_project(tmp_path)
    events = []
    endpoint = MockLLMEndpoint(
        [
            _write_action(),
            {"value": "Keep editing the local file."},
            {"action": "stop", "rationale": "done", "value": "done"},
        ],
        max_context_tokens=30000,
    )
    deployment = configured_deployment(
        project,
        endpoint,
        event_sinks=(events.append,),
    )
    agent = foreground_agent(deployment)
    assert [tool.OutputModel for tool in agent.default_tools] == [CompactifyStatus]
    result, messages = agent.invoke()
    assert result.value == "done"
    assert (project.root / "note.txt").read_text() == "work in progress"
    assert messages[0].message_kind == MessageKind.SYSTEM_MESSAGE
    compacted = next(
        m for m in messages if m.message_kind == MessageKind.COMPACTED_CONTEXT
    )
    payload = json.loads(compacted.content)
    assert compacted.caller == "compactify_messages_when_needed"
    assert payload["threshold_percent"] == 60
    assert payload["summary_markdown"] == "Keep editing the local file."
    assert estimate_conversation_tokens(messages) < endpoint.max_context_tokens * 0.6
    statuses = [
        json.loads(event.message.content)
        for event in events
        if isinstance(event, MessageEvent)
        and event.message.content.startswith("{")
        and '"compaction_summary"' in event.message.content
    ]
    assert any(
        s["compaction_summary"] == payload["summary_markdown"] and s["compactions"] == 1
        for s in statuses
    )
    logs = [json.loads(path.read_text()) for path in project.logs.rglob("*.json")]
    assert len(logs) == 1 and logs[0]["status"] == "completed"
    assert any(
        '"compaction_summary": "Keep editing the local file."' in row["content"]
        for row in logs[0]["messages"]
    )
    sequences = [event.sequence for event in events]
    assert sequences == sorted(set(sequences))


@pytest.mark.parametrize("control", ["cancel", "timeout"])
def test_orchestrator_controls_reach_compaction_provider(tmp_path, control):
    project = _compaction_project(tmp_path)
    started, release, finished = Event(), Event(), Event()
    calls = []

    def create(**request):
        calls.append(request)
        if len(calls) == 1:
            value = _write_action()
        else:
            started.set()
            release.wait(timeout=5)
            finished.set()
            value = {"value": "late summary"}
        return SimpleNamespace(
            usage=None,
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=json.dumps(value)),
                )
            ],
        )

    endpoint = LLMEndpoint(
        client=SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
            models=SimpleNamespace(
                list=lambda **kwargs: (_ for _ in ()).throw(
                    AssertionError("Model discovery was not requested")
                )
            ),
            close=lambda: None,
        ),
        api_name="test",
        model_name="compaction",
        max_context_tokens=30000,
        stream=False,
    )
    definition = load_hub().configure_deployment(
        project.sandbox, project.slug, endpoint_getter=lambda: endpoint, downloads_dir=project.attachments_dir,
    )
    compactification = next(
        cap for cap in definition.capabilities if isinstance(cap, Compactification)
    )
    compactification.timeout_s = 0.1 if control == "timeout" else None
    deployment = definition.build(
        event_sink_factory=lambda name: default_event_sinks(
            data_path=project.logs / name, include_cli=False,
        ),
    )
    agent = foreground_agent(deployment)
    errors = []
    asked = []

    class UserWhoStopsWhenAsked:
        def request_input(self, message, timeout=None, *, accepts_images=False):
            asked.append(message)
            agent.pipe.cancel()
            return Str(value="")

        def notify(self, message):
            del message

    def invoke():
        token = bind_api_user_io(UserWhoStopsWhenAsked())
        try:
            agent.invoke()
        except Exception as error:
            errors.append(error)
        finally:
            reset_api_user_io(token)

    caller = Thread(target=invoke)
    caller.start()
    try:
        assert started.wait(timeout=2)
        original = list(agent.messages)
        if control == "cancel":
            agent.pipe.cancel()
        caller.join(timeout=2)
        assert not caller.is_alive()
        assert not finished.is_set()
        assert not any(
            m.message_kind == MessageKind.COMPACTED_CONTEXT for m in agent.messages
        )
        if control == "timeout":
            assert len(asked) == 1
        else:
            assert asked == []
            assert agent.messages == original
        assert errors == []
        logs = [json.loads(path.read_text()) for path in project.logs.rglob("*.json")]
        assert len(logs) == 1
        assert logs[0]["status"] == "cancelled"
    finally:
        release.set()
        caller.join(timeout=2)
        assert finished.wait(timeout=2)


def test_file_agent_loads_memory_writes_project_and_denies_escape(tmp_path):
    config = load_hub()
    project = configured_hub(
        config, sandbox=replace(config.settings.sandbox, root=tmp_path / "sandbox")
    ).project("patch-test")
    project.memory.mkdir(parents=True)
    (project.memory / "memory.md").write_text("REMEMBER-LOCAL-MARKER")
    outside = tmp_path / "outside.txt"
    outside.write_text("untouched")
    endpoint = MockLLMEndpoint(
        [
            {
                "action": "apply_patch",
                "rationale": "write project",
                "path": "projects/patch-test/note.txt",
                "old_string": "",
                "new_string": "hello",
            },
            {
                "action": "apply_patch",
                "rationale": "attempt escape",
                "path": str(outside),
                "old_string": "",
                "new_string": "changed",
            },
            {"action": "stop", "rationale": "done", "value": "done"},
        ]
    )
    deployment = configured_deployment(project, endpoint)
    agent = foreground_agent(deployment)
    result, messages = agent.invoke()
    assert result.value == "done"
    assert (project.root / "note.txt").read_text() == "hello"
    assert outside.read_text() == "untouched"
    logs = list(project.logs.rglob("*.json"))
    assert logs
    assert "REMEMBER-LOCAL-MARKER" in logs[0].read_text()


def test_mock_import_never_constructs_live_deployment():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import robozium.hub.application as application

def reject(*args, **kwargs):
    raise AssertionError('live deployment constructed')
application.robozium = reject
from robozium.api.app import mock_app
from fastapi.testclient import TestClient
with TestClient(mock_app()) as client:
    assert client.get('/ready').status_code == 200
    import logging
    from robozium.hub.utils import load_hub
    assert any(getattr(handler, "baseFilename", None) == str(load_hub().settings.logging.path) for handler in logging.getLogger("robozium").handlers)
    records = client.get('/admin/dependencies').json()
    assert {row['dependency_id'] for row in records if row['kind'] == 'model_endpoint'} == {model['model_id'] for model in client.get('/models').json()['models']}
""",
        ],
        env={
            key: value
            for key, value in os.environ.items()
            if key not in {"OPENAI_API_KEY", "OPENROUTER_API_KEY", "CEREBRAS_API_KEY"}
        },
        check=True,
    )
