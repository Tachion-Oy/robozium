"""Application-owned recipe contracts using shared RoboZ components."""

from threading import Lock
from types import SimpleNamespace

import pytest
from deployment_support import Returning
from roboz.deployment import (
    DeployableAgent,
)
from roboz.llm import LLMEndpoint, MockLLMEndpoint
from roboz.models import Empty
from roboz.runtime import default_event_sinks
from roboz.shed.capabilities import Stop
from roboz.shed.sandbox import Sandbox
from roboz.shed.tools.safe_scripts import RunShellScriptInput
from roboz.shed.tools.snapshot_conversation_prompts import SnapshotSection

from robozium.hub.deployment import robozium


def _specialist(name, *, nested_agents=(), background_agents=()):
    definition = DeployableAgent(
        name=name,
        system_prompt="Complete specialist work.",
        capabilities=(Stop(),),
        nested_agents=nested_agents,
        background_agents=background_agents,
    )
    definition.set_agent_endpoint(MockLLMEndpoint([]))
    return definition


def test_recipe_builds_independent_graphs_without_materializing_clients(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("project")

    def forbidden():
        raise AssertionError("Build and discovery initialized the selected client")

    selected = LLMEndpoint(
        client=SimpleNamespace(
            chat=object(), models=object(), close=forbidden, materialize=forbidden
        ),
        api_name="test",
        model_name="selected",
    )
    hidden = _specialist("hidden")
    specialist = _specialist(
        "specialist",
        nested_agents=(_specialist("nested"),),
        background_agents=(hidden,),
    )
    events = []

    def build():
        return _build_recipe(
            sandbox,
            endpoint_getter=lambda: selected,
            memory_endpoint=MockLLMEndpoint([]),
            additional_capabilities=(Returning(name="empty", value=()),),
            specialists=(specialist,),
            event_sinks=(events.append,),
        )

    first, first_backgrounds = build()
    second, second_backgrounds = build()

    assert [agent.name for agent in first_backgrounds] == ["hidden", "librarian"]
    assert [agent.name for agent in second_backgrounds] == ["hidden", "librarian"]
    assert first is not second
    assert first.pipe is not second.pipe
    for previous, fresh in zip(first_backgrounds, second_backgrounds, strict=True):
        assert previous is not fresh
        assert previous.pipe is not fresh.pipe
    assert first.initial_messages[0] == sandbox.project_memory_dir()
    assert "Project: project" in first.initial_messages[1]
    assert events.append in first.pipe.event_sinks
    assert all(
        events.append not in agent.pipe.event_sinks for agent in first_backgrounds
    )
    assert selected in first.external_dependencies()
    assert "materialized" not in selected.__dict__


def _endpoint(name):
    def forbidden():
        pytest.fail("Building and inspecting must not initialize a client")

    return LLMEndpoint(
        client=SimpleNamespace(
            chat=object(), models=object(), close=forbidden, materialize=forbidden
        ),
        api_name="test",
        model_name=name,
    )


def _define_recipe(sandbox, **choices):
    return robozium(
        sandbox,
        tool_data_dir=sandbox.resolved_root / "tool-data",
        analytics_lock=Lock(),
        endpoint_getter=choices.pop("endpoint_getter", lambda: _endpoint("selected")),
        memory_endpoint=choices.pop("memory_endpoint", _endpoint("memory")),
        **choices,
    )


def _build_recipe(sandbox, **choices):
    event_sinks = choices.pop("event_sinks", ())
    additional = choices.pop("additional_capabilities", ())
    definition = _define_recipe(sandbox, **choices)
    definition.add_capabilities(*additional)
    return definition.build(
        event_sinks=event_sinks,
        event_sink_factory=lambda name: default_event_sinks(
            data_path=sandbox.project_logs_dir() / name,
            include_cli=False,
        ),
    )


def test_recipe_composes_safe_scripts_without_running_them(tmp_path):
    scripts = tmp_path / "trusted-scripts"
    scripts.mkdir()
    (scripts / "hello.sh").write_text("#!/bin/bash\n# Print a greeting.\necho hello\n")
    sandbox = Sandbox(tmp_path / "data").for_project("project")
    root, (librarian,) = _build_recipe(sandbox, scripts_dir=scripts)
    tools = {tool.name: tool for tool in root.active_tools.values()}
    assert "run_shell_script" in tools
    assert "run_shell_script" not in {tool.name for tool in librarian.active_tools.values()}
    listed = tools["run_shell_script"](RunShellScriptInput(), [])
    assert [(entry.script, entry.description) for entry in listed.scripts] == [
        ("hello.sh", "Print a greeting.")
    ]
    assert not sandbox.resolved_root.exists()


def test_build_requires_a_valid_scoped_sandbox(tmp_path):
    with pytest.raises(ValueError, match="configure_scope"):
        _build_recipe(Sandbox(tmp_path))
    assert not list(tmp_path.iterdir())


def test_librarian_watches_only_recursive_foreground_names(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("project")
    specialists = (
        _specialist(
            "specialist",
            nested_agents=(_specialist("nested"),),
            background_agents=(_specialist("hidden"),),
        ),
    )
    _, (_, maintenance) = _build_recipe(
        sandbox,
        specialists=specialists,
        memory_endpoint=MockLLMEndpoint(
            [{"value": "\n".join(f"{h}\n- None." for h in SnapshotSection)}] * 3
        ),
    )
    for name in ("orchestrator", "specialist", "nested", "hidden", "unrelated"):
        recorder = _specialist(name)
        recorder.set_agent_endpoint(
            MockLLMEndpoint(
                [
                    {"action": "stop", "rationale": "record", "value": "x" * 21_000},
                ]
            )
        )
        recorder.build(
            event_sinks=default_event_sinks(
                data_path=sandbox.project_logs_dir() / name,
                include_cli=False,
            )
        )[0].invoke()

    snapshot = next(t for t in maintenance.default_tools if t.name == "snapshot_conversations")
    snapshot(input=Empty(), messages=[])

    snapshots = list(sandbox.project_snapshots_dir().rglob("*.md"))
    assert len(snapshots) == 3
    watched_ids = {
        path.stem
        for name in ("orchestrator", "specialist", "nested")
        for path in (sandbox.project_logs_dir() / name).rglob("*.json")
    }
    assert {path.parent.name for path in snapshots} == watched_ids


def test_new_conversation_gets_the_snapshots_memory_lacks(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("project")
    snapshot = sandbox.project_snapshots_dir() / "run" / "20260102T000000000000Z.md"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("# Snapshot\n", encoding="utf-8")

    agent, _ = _build_recipe(sandbox)

    memory, waiting, context = agent.initial_messages
    assert (memory, waiting) == (sandbox.project_memory_dir(), snapshot)
    assert "Project: project" in context


def test_later_build_preserves_built_paths_permissions_and_sinks(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("one")
    first_events, second_events = [], []
    first, (first_memory,) = _build_recipe(sandbox, event_sinks=(first_events.append,))
    sandbox.configure_scope("two")
    second, (second_memory,) = _build_recipe(
        sandbox, event_sinks=(second_events.append,)
    )
    one, two = sandbox.for_project("one"), sandbox.for_project("two")
    assert first.pipe.data_path == one.project_logs_dir() / "orchestrator"
    assert first_memory.pipe.data_path == one.project_logs_dir() / "librarian"
    assert second.pipe.data_path == two.project_logs_dir() / "orchestrator"
    assert second_memory.pipe.data_path == two.project_logs_dir() / "librarian"
    assert "Project: one" in first.initial_messages[1]
    assert "Project: two" in second.initial_messages[1]
    for project in (one, two):
        target = project.project_dir() / "note.txt"
        target.parent.mkdir(parents=True)
        target.write_text("before")
    first.copy(
        tools=[tool for tool in first.tools if not tool.default],
        agent_endpoint=MockLLMEndpoint(
            [
                {
                    "action": "apply_patch",
                    "rationale": "edit own project",
                    "path": "projects/one/note.txt",
                    "old_string": "before",
                    "new_string": "after",
                },
                {
                    "action": "apply_patch",
                    "rationale": "try another project",
                    "path": "projects/two/note.txt",
                    "old_string": "before",
                    "new_string": "wrong",
                },
                {"action": "stop", "rationale": "done", "value": "finished"},
            ]
        ),
    ).invoke()
    assert (one.project_dir() / "note.txt").read_text() == "after"
    assert (two.project_dir() / "note.txt").read_text() == "before"
    assert first_events and not second_events
    assert list(one.project_logs_dir().rglob("*.json"))
    assert not two.project_logs_dir().exists()


def test_built_root_keeps_live_selection_and_independent_memory_endpoint(tmp_path):
    selected, replacement, memory = (
        _endpoint(name) for name in ("one", "two", "memory")
    )
    root, (maintenance,) = _build_recipe(
        Sandbox(tmp_path).for_project("project"),
        endpoint_getter=lambda: selected,
        memory_endpoint=memory,
    )
    assert selected in root.external_dependencies()
    assert memory in maintenance.external_dependencies()

    selected = replacement

    assert replacement in root.external_dependencies()
    assert memory in maintenance.external_dependencies()
    assert not list(tmp_path.iterdir())


def test_recipe_owns_builtins_and_only_script_and_shell_tools_are_selectable(tmp_path):
    definition = _define_recipe(Sandbox(tmp_path).for_project("project"))
    capabilities = {cap.name: cap for cap in definition.capabilities}
    assert {name for name, cap in capabilities.items() if cap.selectable} == {
        "safe_scripts", "shell_commands"
    }
    assert set(capabilities) == {
        "stop", "filesystem", "pdf", "robozium", "compactification",
        "context_maintenance", "sleep", "safe_scripts", "shell_commands",
    }
    definition.set_capability_selection({})
    fixed, (maintenance,) = definition.build()
    assert {skill.name for skill in fixed.skills if skill.auto_load} == {
        "filesystem", "pdf", "robozium"
    }
    assert not {"run_shell_script", "run_shell_command"} & {
        tool.name for tool in fixed.tools
    }
    assert "sleep" in {tool.name for tool in fixed.tools}
    definition.set_capability_selection({"safe_scripts": True, "shell_commands": True})
    selected, (selected_maintenance,) = definition.build()
    assert {"run_shell_script", "run_shell_command"} <= {
        tool.name for tool in selected.tools
    }
    shell = next(tool for tool in selected.tools if tool.name == "run_shell_command")
    assert "Time limit: 600 seconds" in shell.description
    assert [tool.name for tool in maintenance.default_tools] == [
        tool.name for tool in selected_maintenance.default_tools
    ]
    assert not list(tmp_path.iterdir())


def test_librarian_keeps_native_maintenance_running_when_archive_is_busy(tmp_path, caplog):
    from roboz.shed.tools.consolidate_memory_prompts import MemorySection

    from robozium.analytics.database.connection import archive

    sandbox = Sandbox(tmp_path).for_project("project")
    data = tmp_path / "tool-data"
    logs = sandbox.project_logs_dir()
    snapshots = sandbox.project_snapshots_dir()
    memory = sandbox.project_memory_dir()
    for folder, count, suffix in ((logs, 2000, "json"), (snapshots, 100, "md"), (memory, 10, "md")):
        folder.mkdir(parents=True)
        for i in range(count):
            (folder / f"old-{i}.{suffix}").touch()

    recorder = _specialist("orchestrator")
    recorder.set_agent_endpoint(MockLLMEndpoint([
        {"action": "stop", "rationale": "record", "value": "recorded work"}
    ]))
    recorder.build(
        event_sinks=default_event_sinks(data_path=logs / "orchestrator", include_cli=False)
    )[0].invoke()
    original, = (logs / "orchestrator").rglob("*.json")
    endpoint = MockLLMEndpoint([
        {"value": "\n".join(f"{h}\n- Recorded work." for h in sections)}
        for sections in (SnapshotSection, MemorySection)
    ])
    _, (maintenance,) = _build_recipe(sandbox, memory_endpoint=endpoint)
    with archive(data):
        maintenance.invoke()
    warnings = [
        record.getMessage() for record in caplog.records
        if record.name == "robozium.analytics.tool"
    ]
    assert warnings and set(warnings) == {"Project analytics sync failed (BlockingIOError)"}
    assert len(list(logs.rglob("*.json"))) == 2000
    assert len(list(snapshots.rglob("*.md"))) == 100
    assert len(list(memory.rglob("*.md"))) == 10
    snapshot, = (snapshots / original.stem).glob("*.md")
    assert "Recorded work." in snapshot.read_text()
    assert any(original.stem in path.read_text() for path in memory.glob("*.md"))

    maintenance.invoke()
    with archive(data) as db:
        assert db.execute(
            "SELECT status FROM dim_conversation WHERE conversation_id = ?", (original.stem,)
        ).fetchone() == ("completed",)
