from dataclasses import replace
from pathlib import Path

import pytest
from config_support import write_config
from deployment_support import configured_hub
from roboz.models import Empty
from roboz.shed.models import ActionVerdict, GuardFileSingle, Operation
from roboz.shed.sandbox import Sandbox
from roboz.shed.tools import FilesystemContext
from roboz.shed.tools.guard import guard_items

from robozium.hub import environment as env
from robozium.hub.utils import load_hub


def test_load_hub_resolves_base_and_relative_paths(tmp_path):
    write_config(tmp_path)
    hub = load_hub(start=tmp_path)
    assert hub.settings.name == "TestHub"
    assert hub.settings.sandbox.root == tmp_path / "sandbox"
    assert hub.settings.sandbox.projects == tmp_path / "sandbox/projects"
    assert hub.settings.sandbox.readonly == tmp_path / "sandbox/readonly"
    assert hub.settings.sandbox.shared == tmp_path / "sandbox/workspace"
    assert hub.settings.logging.path == tmp_path / "technical_logs/backend.jsonl"
    assert (hub.settings.dependency_health.interval_s, hub.settings.dependency_health.timeout_s) == (
        60,
        20,
    )
    project = hub.project("demo")
    root = tmp_path / "sandbox/projects/demo"
    assert project.logs == root / "conversation_logs"
    assert project.snapshots == root / "conversation_snapshots"
    assert project.memory == root / "persistent_memory"


def test_sandbox_rejects_absolute_area_name(tmp_path):
    with pytest.raises(ValueError):
        Sandbox(tmp_path, readonly="/etc")


@pytest.mark.parametrize("area", ["workspace", "projects/demo", "readonly"])
def test_tool_storage_must_be_separate_from_sandbox_areas(tmp_path, monkeypatch, area):
    write_config(tmp_path)
    monkeypatch.setenv(env.HUB_ROOT, str(tmp_path / "sandbox"))
    monkeypatch.setenv(env.TOOL_DATA_DIR, str(tmp_path / "sandbox" / area / "tool-data"))
    with pytest.raises(RuntimeError, match="sandbox areas must not overlap"):
        load_hub(start=tmp_path)


@pytest.mark.parametrize("suffix", ["", "tool-data"])
def test_tool_storage_rejects_symlink_redirection(tmp_path, monkeypatch, suffix):
    write_config(tmp_path)
    root = tmp_path / "sandbox"
    monkeypatch.setenv(env.HUB_ROOT, str(root))
    redirected = root / "redirected"
    redirected.mkdir(parents=True)
    link = root / "storage"
    link.symlink_to(redirected, target_is_directory=True)
    monkeypatch.setenv(env.TOOL_DATA_DIR, str(link / suffix))
    with pytest.raises(RuntimeError, match="must not traverse symlinks"):
        load_hub(start=tmp_path)
    assert not list(redirected.iterdir())


def test_tool_storage_must_be_inside_the_hub(tmp_path, monkeypatch):
    write_config(tmp_path)
    monkeypatch.setenv(env.HUB_ROOT, str(tmp_path / "sandbox"))
    monkeypatch.setenv(env.TOOL_DATA_DIR, str(tmp_path / "external"))
    with pytest.raises(RuntimeError, match="not in the subpath"):
        load_hub(start=tmp_path)


def test_agents_require_the_tool_data_folder_but_reading_settings_does_not(tmp_path, monkeypatch):
    write_config(tmp_path)
    monkeypatch.delenv(env.TOOL_DATA_DIR)
    hub = load_hub(start=tmp_path)
    with pytest.raises(ValueError, match="must name the folder tools and skills save in"):
        _configure(hub)


def _configure(hub):
    project = hub.project("quotes")
    return hub.configure_deployment(
        project.sandbox,
        project.slug,
        endpoint_getter=lambda: hub.settings.default_model,
        downloads_dir=project.attachments_dir,
    )


@pytest.mark.parametrize("value", [0, -1, True, 1.5])
def test_attachment_limits_require_positive_integers(tmp_path, value):
    config = write_config(tmp_path)
    with config.open("a") as file:
        file.write(f"\nATTACHMENTS = replace(ATTACHMENTS, max_files={value!r})\n")
    with pytest.raises(RuntimeError, match="max_files must be a positive integer"):
        load_hub(start=tmp_path)


def test_hub_accepts_explicit_absolute_sandbox(tmp_path):
    write_config(tmp_path)
    hub = load_hub(start=tmp_path)
    selected = configured_hub(
        hub, sandbox=hub.settings.sandbox.copy(root=tmp_path / "elsewhere")
    )
    assert selected.project("test").root == tmp_path / "elsewhere/projects/test"


def test_hub_rejects_technical_log_inside_projects(tmp_path):
    write_config(tmp_path)
    hub = load_hub(start=tmp_path)
    with pytest.raises(ValueError, match="outside projects"):
        configured_hub(
            hub,
            logging=replace(
                hub.settings.logging, path=hub.settings.sandbox.projects / "backend.jsonl"
            ),
        )


@pytest.mark.parametrize("level", ["trace", "verbose", ""])
def test_unknown_log_level_is_rejected(tmp_path, level):
    write_config(tmp_path)
    with pytest.raises(ValueError, match="console_level"):
        replace(load_hub(start=tmp_path).settings.logging, console_level=level)


@pytest.mark.parametrize("on_error", ["ignore", "warn", None])
def test_unknown_file_error_policy_is_rejected(tmp_path, on_error):
    write_config(tmp_path)
    with pytest.raises(ValueError, match="on_error"):
        replace(load_hub(start=tmp_path).settings.logging, on_error=on_error)


def test_orchestrator_sandbox_permits_writes_at_project_root(tmp_path: Path) -> None:
    """Configured project paths match the shared permission boundaries."""
    write_config(tmp_path)
    hub = load_hub(start=tmp_path)
    project = hub.project("My Project")
    sandbox = project.sandbox
    assert sandbox.root == tmp_path / "sandbox"
    assert sandbox.root != project.root
    assert sandbox.shared == sandbox.root / "workspace"

    context = FilesystemContext(permissions=sandbox.permissions())

    def _verdict(location: Path, op: Operation) -> ActionVerdict:
        result = guard_items(
            items_to_guard=[
                GuardFileSingle(location=location, operation=op, value=Empty())
            ],
            original_input=Empty(),
            ctx=context,
        )
        return result.items[0].verdict

    in_project = project.root / "draft.md"
    in_readonly = sandbox.readonly / "ref.md"
    assert _verdict(in_project, Operation.CREATE) == ActionVerdict.allow
    assert _verdict(in_readonly, Operation.CREATE) == ActionVerdict.deny
    saved = sandbox.tool_data_dir / "email" / "signature.json"
    assert _verdict(saved, Operation.READ) == ActionVerdict.allow
    assert _verdict(saved, Operation.CREATE) == ActionVerdict.deny
    assert _verdict(saved, Operation.DELETE) == ActionVerdict.deny


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("My Project", "my-project"),
        ("my_project", "my-project"),
        ("Café Plan", "cafe-plan"),
        ("  __My   Project!!  ", "my-project"),
        ("Alpha/Bravo: Charlie", "alphabravo-charlie"),
        ("one---two", "one-two"),
    ],
)
def test_project_paths_slug_derivation(tmp_path: Path, name: str, slug: str) -> None:
    write_config(tmp_path)

    paths = load_hub(start=tmp_path).project(name)

    assert paths.slug == slug


def test_project_paths_uses_slug_as_project_identity(tmp_path: Path) -> None:
    write_config(tmp_path)

    mixed_case = load_hub(start=tmp_path).project("My Project")
    lower_case = load_hub(start=tmp_path).project("my project")

    assert mixed_case.slug == lower_case.slug
    assert mixed_case.root == lower_case.root


@pytest.mark.parametrize("name", ["", "   ", "東京"])
def test_project_paths_rejects_unsluggable_names(tmp_path: Path, name: str) -> None:
    write_config(tmp_path)

    with pytest.raises(RuntimeError, match="Project name"):
        load_hub(start=tmp_path).project(name)


def test_project_paths_derives_project_layout_without_creating_dirs(
    tmp_path: Path,
) -> None:
    write_config(tmp_path)

    paths = load_hub(start=tmp_path).project("My Project")
    root = tmp_path / "sandbox" / "projects" / "my-project"

    assert paths.root == root
    assert paths.logs == root / "conversation_logs"
    assert paths.snapshots == root / "conversation_snapshots"
    assert paths.memory == root / "persistent_memory"
    assert not root.exists()


@pytest.mark.parametrize("folder", ["../outside", "/outside"])
def test_shared_project_rejects_escaping_artifacts(tmp_path, folder):
    write_config(tmp_path)
    project = load_hub(start=tmp_path).project("My Project")
    with pytest.raises(ValueError):
        project.artifact_dir(folder)


def test_shared_paths_reject_symlink_escapes(tmp_path):
    write_config(tmp_path)
    config = load_hub(start=tmp_path)
    project = config.project("My Project")
    project.root.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (project.root / "documents").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        project.artifact_dir("documents")
    (project.root / "persistent_memory").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        config.project("My Project")
    project.sandbox.shared.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        config.settings.sandbox.shared


@pytest.mark.parametrize(
    "source",
    [
        "NAME = 'incomplete'",
        "def build_config(): return {}",
        "raise ValueError('broken choice')",
        "not valid python!",
    ],
)
def test_loader_reports_invalid_constant_file(tmp_path, source):
    path = tmp_path / "hub.config.py"
    path.write_text(source)
    with pytest.raises(RuntimeError, match="Invalid hub config") as error:
        load_hub(config_file=path)
    assert str(path) in str(error.value)
    assert error.value.__cause__ is not None


def test_loader_rejects_json_configuration(tmp_path):
    path = tmp_path / "hub.config.json"
    path.write_text("{}")
    with pytest.raises(RuntimeError, match="Python file"):
        load_hub(config_file=path)
