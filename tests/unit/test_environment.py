"""Folder import confirms real exports, preserves package files, and survives restart."""

import json
import os
import subprocess
import sys

import pytest
from config_support import write_config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from roboz.endpoints import decrypt_env_values, encrypt_env_values, serialize_env

from robozium.api import environment_service
from robozium.api.app import create_app
from robozium.api.credentials import load_environment_files
from robozium.api.errors import RestartRequiredError
from robozium.hub import local
from robozium.hub.utils import load_hub

URL = "/credentials/environment"
TOOL = """from roboz.deployment import Capability
from roboz.tools import stop
from .nested import NAME
class Tools(Capability):
    def build(self, agent, pipe):
        return (stop,)
TOOLS = Tools(name=NAME, selectable=True)
ALIAS = TOOLS
"""
SKILL = """from roboz.deployment import Capability, SkillLoading
class Guide(Capability):
    def __init__(self):
        super().__init__(name='actual_guide', selectable=True, loading=SkillLoading.ON_DEMAND)
    def build(self, agent, pipe):
        assert '.upload-' not in __file__, 'discovery must not build capabilities'
        return ()
"""


def catalog(tools=("tools/actual",), skills=("skills/guide",), env=("env.example",)):
    return json.dumps({"version": "1", "requires_roboz": ">=0.37", "tools": list(tools), "skills": list(skills), "env": list(env)})


FOLDER = {
    "robozium.json": catalog(),
    "tools/actual/__init__.py": TOOL,
    "tools/actual/nested/__init__.py": "NAME = 'actual_tool'\n",
    "tools/actual/nested/resource.bin": b"\x00\xff\x01",
    "tools/actual/.env": "PRIVATE=not-a-suggestion\n",
    "skills/guide/__init__.py": SKILL,
    "env.example": "SERVICE_TOKEN=\n# HOST=localhost\n",
}


def tool(source, env="", **extra):
    """A folder whose catalog lists one tool package and one example settings file."""
    return {
        "robozium.json": catalog(tools=["pkg"], skills=[]),
        "pkg/__init__.py": source,
        "env.example": env,
    } | extra


@pytest.fixture
def client(tmp_path, monkeypatch):
    write_config(tmp_path)
    monkeypatch.setenv("ROBOZIUM_ENCRYPTED_ENV_PATH", str(tmp_path / ".env.encrypt"))
    return TestClient(create_app(deployment=load_hub(start=tmp_path)))


def upload(client, files=None, name="bundle"):
    content = FOLDER if files is None else files
    return client.post(
        URL + "/import",
        files=[
            ("files", (f"{name}/{path}", data, "application/octet-stream"))
            for path, data in content.items()
        ],
    )


def save(client, entries, password=None, revision=None):
    return client.post(
        URL,
        json={
            "revision": revision or client.get(URL).json()["revision"],
            "entries": entries,
            "password": password,
        },
    )


def key_file(values, password="password", secret_names=None):
    secret = set(values) if secret_names is None else secret_names
    return serialize_env(
        encrypt_env_values(values, secret_names=secret, password=password)
    ).encode()


def replace_file(client, content, password="password", revision=None):
    data = {"revision": revision or client.get(URL).json()["revision"]}
    if password is not None:
        data["password"] = password
    return client.post(
        URL + "/file",
        data=data,
        files={"file": (".env.encrypt", content, "application/octet-stream")},
    )


def test_import_confirms_actual_names_and_copies_entire_subtree_before_restart(
    client, tmp_path
):
    response = upload(client)
    assert response.status_code == 200, response.text
    imported = response.json()["imported"]
    assert [(item["name"], item["kind"]) for item in imported["capabilities"]] == [
        ("actual_tool", "tool"),
        ("actual_guide", "skill"),
    ]
    assert imported["active"] is False
    assert imported["variables"] == ["SERVICE_TOKEN", "HOST"]
    assert (
        tmp_path / "local/imports/bundle/tools/actual/nested/resource.bin"
    ).read_bytes() == b"\x00\xff\x01"
    assert (
        tmp_path / "local/imports/bundle/tools/actual/.env"
    ).read_text() == "PRIVATE=not-a-suggestion\n"
    view = client.get(URL).json()
    assert view["imports"] == [imported]
    assert {row["name"] for row in view["suggestions"]} == {"SERVICE_TOKEN", "HOST"}
    assert "actual_tool" not in {
        row["name"] for row in client.get("/capabilities").json()
    }
    assert not (tmp_path / ".env.encrypt").exists()


def test_legacy_upload_must_match_every_byte(client, tmp_path, monkeypatch):
    # Stand in for the private release with a fixed manifest and skill.
    monkeypatch.setattr(local, "_ROBOZIFY_021", (
        "f2a34b7d048a3d48b34a46f5ed02455a123532acd807f36a354cc7ecfdd085c8",
        "fc2046781bbc450747bbf5fbbe5d68286eda1b7e2cfb8201a68a9a2b8f2e6787",
    ))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    files = {"robozium.json": '{"skills":["guide"]}', "guide/__init__.py": SKILL}
    edited = upload(client, files | {"guide/__init__.py": SKILL + " "})
    assert edited.status_code == 400 and "requires_roboz" in edited.text
    assert upload(client, files).status_code == 200
    restarted = tmp_path / "restart"
    restarted.mkdir()
    (tmp_path / "local").rename(restarted / "local")
    assert local.load_local_packages(restarted).capabilities


@pytest.mark.parametrize("mode", ["mock", "live"])
def test_restart_loads_copied_capabilities_and_recovers_confirmation(
    client, tmp_path, mode
):
    assert upload(client).status_code == 200
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json; from fastapi.testclient import TestClient; "
            f"from robozium.api.app import {mode}_app; "
            f"\nwith TestClient({mode}_app()) as client:\n"
            " assert client.get('/ready').json() == {'status': 'ready'}\n"
            " print(json.dumps([client.get('/capabilities').json(), client.get('/credentials/environment').json()['imports']]))",
        ],
        cwd=tmp_path,
        env=os.environ | {"ROBOZIUM_CONFIG": str(tmp_path / "hub.config.py")},
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    capabilities, imported = json.loads(result.stdout)
    assert {"actual_tool", "actual_guide"} <= {row["name"] for row in capabilities}
    assert imported[0]["active"] is True
    assert imported[0]["variables"] == ["SERVICE_TOKEN", "HOST"]


@pytest.mark.parametrize(
    "files, error",
    [
        ({"pkg/__init__.py": TOOL}, "robozium.json is missing"),
        ({"robozium.json": "{", "pkg/__init__.py": ""}, "not valid JSON"),
        ({"robozium.json": '{"other": []}'}, "only"),
        ({"robozium.json": '{"tools": "pkg"}'}, "list of paths"),
        ({"robozium.json": '{"tools": []}'}, "lists no tools or skills"),
        ({"robozium.json": '{"tools": ["../pkg"]}'}, "relative path inside"),
        ({"robozium.json": '{"tools": ["/pkg"]}'}, "relative path inside"),
        ({"robozium.json": '{"tools": ["pkg/"]}'}, "relative path inside"),
        ({"robozium.json": '{"tools": ["my-pkg"]}', "my-pkg/__init__.py": ""}, "valid Python package path"),
        ({"robozium.json": '{"tools": ["pkg"], "skills": ["pkg"]}', "pkg/__init__.py": ""}, "listed twice"),
        ({"robozium.json": '{"tools": ["pkg", "pkg/inner"]}', "pkg/__init__.py": "", "pkg/inner/__init__.py": ""}, "inside another listed package"),
        ({"robozium.json": '{"tools": ["pkg"]}', "pkg/__init__.py": ""}, "requires_roboz"),
        (FOLDER | {"robozium.json": catalog().replace(">=0.37", "<0.34")}, "requires RoboZ <0.34"),
        ({"robozium.json": catalog(tools=["pkg"], skills=[], env=[]), "pkg/helper.py": ""}, "listed in robozium.json but not in the folder: pkg/__init__.py"),
        (tool(TOOL) | {"robozium.json": catalog(tools=["pkg"], skills=[], env=["missing.example"])}, "missing.example"),
        (
            tool(TOOL) | {"robozium.json": catalog(tools=["pkg"], skills=[], env=["a/env.example", "b/.env.example"])},
            "listed in robozium.json but not in the folder: a/env.example, b/.env.example",
        ),
        (tool(TOOL, **{"stray.txt": ""}), "stray.txt is not listed"),
        (
            tool(TOOL, **{".env": "TOKEN=real"}) | {"robozium.json": catalog(tools=["pkg"], skills=[], env=[".env"])},
            "must be named env.example or .env.example",
        ),
        (
            tool(TOOL) | {"robozium.json": catalog(tools=["pkg"], skills=[], env=["env.example", "env.example"])},
            "env.example is listed twice",
        ),
        (tool(SKILL), "listed under tools in robozium.json but exports skill 'actual_guide'"),
        (tool("CAPABILITY = None"), "Capability instance"),
        (
            tool("from roboz.deployment import Capability\nCAPABILITY = Capability(name='unbound')"),
            "abstract method 'build'",
        ),
        (tool("broken python!"), "__init__.py"),
        (tool("import nonexistent_dependency"), "nonexistent_dependency"),
        (tool("", env="KEY=1\nKEY=2"), "duplicate dotenv"),
        ({"../outside": "escape"}, "relative path"),
        ({"nested": "file", "nested/child.py": ""}, "both a file and a directory"),
        ({"nested//child.py": ""}, "relative path"),
        (tool("", env=b"\xffprivate-value"), "must be UTF-8"),
    ],
)
def test_invalid_import_never_commits_or_claims_success(client, tmp_path, files, error):
    response = upload(client, files)
    assert response.status_code == 400, response.text
    assert error in response.json()["detail"]
    assert not (tmp_path / "local/imports/bundle").exists()
    assert client.get(URL).json()["imports"] == []
    assert not list((tmp_path / "local/imports").glob(".upload-*"))


def test_existing_folder_and_duplicate_labels_preserve_committed_package(
    client, tmp_path
):
    assert upload(client).status_code == 200
    original = (tmp_path / "local/imports/bundle/robozium.json").read_bytes()
    assert upload(client).status_code == 409
    response = upload(client, name="another")
    assert response.status_code == 400 and "actual_tool" in response.text
    assert not (tmp_path / "local/imports/another").exists()
    assert (tmp_path / "local/imports/bundle/robozium.json").read_bytes() == original


def test_remove_deletes_the_copy_and_allows_reimport_before_restart(client, tmp_path):
    assert upload(client).status_code == 200
    response = client.delete(URL + "/imports/bundle")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert not (tmp_path / "local/imports/bundle").exists()
    assert client.get(URL).json()["imports"] == []
    assert upload(client).status_code == 200
    assert (tmp_path / "local/imports/bundle/robozium.json").is_file()


def test_removing_a_loaded_package_frees_its_labels_for_reimport(tmp_path, monkeypatch):
    folder = tmp_path / "local/imports/bundle"
    for relative, content in FOLDER.items():
        (folder / relative).parent.mkdir(parents=True, exist_ok=True)
        (folder / relative).write_bytes(
            content if isinstance(content, bytes) else content.encode()
        )
    (folder / "tools/__init__.py").write_text("raise AssertionError('executed')\n")
    write_config(tmp_path)
    monkeypatch.setenv("ROBOZIUM_ENCRYPTED_ENV_PATH", str(tmp_path / ".env.encrypt"))
    client = TestClient(create_app(deployment=load_hub(start=tmp_path)))
    assert client.get(URL).json()["imports"][0]["active"] is True
    assert upload(client).status_code == 409
    assert client.delete(URL + "/imports/bundle").status_code == 200
    assert upload(client, name="replacement").status_code == 200
    assert (tmp_path / "local/imports/replacement/robozium.json").is_file()
    assert client.delete(URL + "/imports/replacement").status_code == 200
    response = upload(client, name="again")
    assert response.status_code == 200, response.text
    assert (tmp_path / "local/imports/again/robozium.json").is_file()


@pytest.mark.parametrize("name", ["missing", "%2E%2E", "bundle%2Fnested"])
def test_remove_rejects_unknown_names_without_touching_imports(client, tmp_path, name):
    assert upload(client).status_code == 200
    assert client.delete(f"{URL}/imports/{name}").status_code in (404, 405)
    assert (tmp_path / "local/imports/bundle/tools/actual/nested/__init__.py").is_file()
    assert client.get(URL).json()["imports"][0]["name"] == "bundle"


def test_remove_rejects_cross_origin_requests_and_queued_runs(client, tmp_path):
    assert upload(client).status_code == 200
    response = client.delete(
        URL + "/imports/bundle", headers={"Origin": "https://elsewhere.example"}
    )
    assert response.status_code == 403
    client.app.state.loaded_credentials.restart_required = False
    client.post("/projects", json={"name": "busy"})
    assert client.post("/run/create", json={"project": "busy"}).status_code == 200
    assert client.delete(URL + "/imports/bundle").status_code == 409
    assert (tmp_path / "local/imports/bundle/robozium.json").is_file()


def test_dunder_all_supports_a_constructed_subclass_without_constructing_it_again(
    client,
):
    source = """from roboz.deployment import Capability
from roboz.tools import stop
class Configured(Capability):
    def __init__(self, name):
        super().__init__(name=name, selectable=True)
    def build(self, agent, pipe):
        return (stop,)
CAPABILITY = Configured('configured')
__all__ = ['Configured', 'CAPABILITY']
"""
    response = upload(client, tool(source, env="VALUE='${LITERAL}'\n"))
    assert response.status_code == 200, response.text
    assert [cap["name"] for cap in response.json()["imported"]["capabilities"]] == [
        "configured"
    ]
    assert response.json()["suggestions"][0]["value"] == "${LITERAL}"


def test_encrypted_edit_stale_save_and_manual_override(client, tmp_path):
    (tmp_path / ".env").write_text("TOKEN=manual-private\n")
    initial = client.get(URL).json()["revision"]
    assert (
        save(
            client,
            [{"name": "TOKEN", "value": "synthetic", "secret": True}],
            "password",
        ).status_code
        == 200
    )
    stored = (tmp_path / ".env.encrypt").read_bytes()
    assert b"synthetic" not in stored
    assert decrypt_env_values(
        dotenv_values(tmp_path / ".env.encrypt"), password="password"
    ) == {"TOKEN": "synthetic"}
    view = client.get(URL)
    assert "synthetic" not in view.text and "manual-private" not in view.text
    assert view.json()["entries"][0]["overridden"] is True
    assert save(client, [], "password", initial).status_code == 409
    assert save(client, [], "wrong").status_code == 400
    assert (tmp_path / ".env.encrypt").read_bytes() == stored
    assert save(client, [], "password").status_code == 200
    assert (tmp_path / ".env").read_text() == "TOKEN=manual-private\n"


@pytest.mark.parametrize(
    "entries, error",
    [
        (
            [{"name": "SETTING", "value": "one"}, {"name": "SETTING", "value": "two"}],
            "Variable names must be unique",
        ),
        (
            [{"name": "ROBOZIUM_ENCRYPTED_ENV_PATH", "value": "elsewhere"}],
            "ROBOZIUM_ENCRYPTED_ENV_PATH is controlled by the application. Delete it, then save.",
        ),
        (
            [{"name": "ROBOZIUM_HUB_ROOT", "value": "/hub"}],
            "ROBOZIUM_HUB_ROOT is controlled by the application. Delete it, then save.",
        ),
    ],
)
def test_invalid_edits_preserve_saved_settings(client, tmp_path, entries, error):
    path = tmp_path / ".env.encrypt"
    path.write_text("SETTING=original\n")
    response = save(client, entries, password="synthetic-password")
    assert response.status_code == 400
    assert response.json()["detail"] == error
    assert path.read_text() == "SETTING=original\n"


def test_retained_secret_requires_explicit_replacement_to_become_public(
    client, tmp_path
):
    assert (
        save(
            client,
            [{"name": "TOKEN", "value": "synthetic-secret", "secret": True}],
            password="password",
        ).status_code
        == 200
    )
    assert (
        save(
            client, [{"name": "TOKEN", "secret": True}], password="password"
        ).status_code
        == 200
    )
    path = tmp_path / ".env.encrypt"
    assert decrypt_env_values(dotenv_values(path), password="password") == {
        "TOKEN": "synthetic-secret"
    }
    stored = path.read_bytes()
    response = save(client, [{"name": "TOKEN", "secret": False}], password="password")
    assert response.status_code == 400
    assert (
        response.json()["detail"] == "Enter a replacement value to make a secret public"
    )
    assert path.read_bytes() == stored
    assert (
        save(client, [{"name": "TOKEN", "value": ""}], password="password").status_code
        == 200
    )
    assert dotenv_values(path) == {"TOKEN": ""}


def test_queued_run_blocks_the_key_file_import_and_reset_but_not_a_save(client):
    client.post("/projects", json={"name": "busy"})
    client.post("/run/create", json={"project": "busy"})
    assert client.get(URL).json()["idle"] is False
    assert save(client, [{"name": "SETTING", "value": "during-run"}]).status_code == 200
    assert os.environ["SETTING"] == "during-run"
    assert replace_file(client, key_file({"TOKEN": "synthetic"})).status_code == 409
    assert upload(client).status_code == 409
    assert client.delete(URL).status_code == 409
    client.post("/projects/busy/cancel")
    assert upload(client).status_code == 200


def test_reset_deletes_unreadable_settings_without_password_and_preserves_imports(
    client, tmp_path
):
    assert upload(client).status_code == 200
    path = tmp_path / ".env.encrypt"
    path.write_bytes(b"\xffunreadable-settings")
    manual = tmp_path / ".env"
    manual.write_text("MANUAL=keep\n")
    assert client.get(URL).status_code == 400
    response = client.delete(URL)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert not path.exists()
    view = client.get(URL).json()
    assert view["entries"] == []
    assert view["requires_password"] is False
    assert view["imports"][0]["name"] == "bundle"
    assert (tmp_path / "local/imports/bundle/robozium.json").is_file()
    assert manual.read_text() == "MANUAL=keep\n"
    assert client.delete(URL).status_code == 200


@pytest.mark.parametrize("unlocked", [False, True])
def test_reset_forgets_cached_secrets_and_accepts_a_new_password(
    client, tmp_path, monkeypatch, unlocked
):
    name = "TEST_RESET_TOKEN"
    monkeypatch.delenv(name, raising=False)
    assert (
        save(
            client, [{"name": name, "value": "old-secret", "secret": True}], "forgotten"
        ).status_code
        == 200
    )
    ciphertext = dotenv_values(tmp_path / ".env.encrypt")[name + "_ENCRYPTED"]
    monkeypatch.delenv(name)
    monkeypatch.setenv(name + "_ENCRYPTED", ciphertext)
    restarted = TestClient(create_app(deployment=load_hub(start=tmp_path)))
    if unlocked:
        assert (
            restarted.post(
                "/credentials/unlock", json={"password": "forgotten"}
            ).status_code
            == 200
        )
        assert os.environ[name] == "old-secret"
    assert restarted.delete(URL).status_code == 200
    assert name not in os.environ
    assert name + "_ENCRYPTED" not in os.environ
    assert restarted.get("/credentials").json() == {
        "available": False,
        "locked": False,
        "removable": False,
        "setup_required": False,
        "restart_required": True,
    }
    assert (
        save(
            restarted,
            [{"name": name, "value": "new-secret", "secret": True}],
            "new-password",
        ).status_code
        == 200
    )
    assert (
        restarted.post(
            "/credentials/unlock", json={"password": "new-password"}
        ).status_code
        == 200
    )
    assert os.environ[name] == "new-secret"


def test_failed_reset_preserves_settings(client, tmp_path, monkeypatch):
    path = tmp_path / ".env.encrypt"
    path.write_text("SETTING=keep\n")
    unlink = type(path).unlink

    def unavailable(target, *args, **kwargs):
        if target == path:
            raise PermissionError("cannot delete")
        return unlink(target, *args, **kwargs)

    monkeypatch.setattr(type(path), "unlink", unavailable)
    response = client.delete(URL)
    assert response.status_code == 503
    assert path.read_text() == "SETTING=keep\n"


def test_reset_rejects_cross_origin_requests(client, tmp_path):
    path = tmp_path / ".env.encrypt"
    path.write_text("SETTING=keep\n")
    response = client.delete(URL, headers={"Origin": "https://elsewhere.example"})
    assert response.status_code == 403
    assert path.read_text() == "SETTING=keep\n"


def test_configuration_boundaries_reject_cross_origin_oversized_and_private_errors(
    client,
):
    assert (
        client.post(
            URL, json={}, headers={"Origin": "https://elsewhere.example"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            URL,
            content="x" * (256 * 1024 + 1),
            headers={"Content-Type": "application/json"},
        ).status_code
        == 413
    )
    response = client.post(
        URL, json={"entries": "private-secret", "password": "private-password"}
    )
    assert response.status_code == 400 and "private" not in response.text


def test_example_comments_do_not_change_multiline_values(client, tmp_path):
    (tmp_path / ".env.example").write_text(
        'MESSAGE="first\n# TOKEN=inside the value\nlast"\n'
        "# OPTIONAL=default\nLITERAL='${UNCHANGED}'\n"
    )
    response = client.get(URL)
    assert response.status_code == 200
    assert {
        entry["name"]: entry["value"] for entry in response.json()["suggestions"]
    } == {
        "MESSAGE": "first\n# TOKEN=inside the value\nlast",
        "OPTIONAL": "default",
        "LITERAL": "${UNCHANGED}",
    }


def test_broken_example_does_not_prevent_editing_valid_settings(client, tmp_path):
    (tmp_path / ".env.example").write_text("BROKEN='unterminated\n")
    response = client.get(URL)
    assert response.status_code == 200
    assert response.json()["example_errors"] == [
        "Could not read the application environment example"
    ]
    assert save(client, [{"name": "SETTING", "value": "value"}]).status_code == 200


def test_broken_import_example_preserves_confirmation_and_other_sources(
    client, tmp_path
):
    imported = upload(client).json()["imported"]
    (tmp_path / ".env.example").write_text("EXAMPLE_SETTING=value\n")
    (tmp_path / "local/imports/bundle/env.example").write_text("BROKEN='unterminated\n")
    response = client.get(URL)
    assert response.status_code == 200
    view = response.json()
    assert view["imports"] == [imported]
    assert view["example_errors"] == ["Could not read environment example for bundle"]
    assert [row["name"] for row in view["suggestions"]] == ["EXAMPLE_SETTING"]


def test_ambiguous_stored_names_are_rejected_without_exposing_values(client, tmp_path):
    (tmp_path / ".env.encrypt").write_text(
        "TOKEN=private-value\nTOKEN_ENCRYPTED=private-ciphertext\n"
    )
    response = client.get(URL)
    assert response.status_code == 400
    assert "collide" in response.json()["detail"]
    assert "private" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_save_detects_changes_made_during_encryption_before_replacing_file(
    client, tmp_path, monkeypatch
):
    original = "SETTING=original\n"
    path = tmp_path / ".env.encrypt"
    path.write_text(original)
    fsync = os.fsync

    def external_edit(fd):
        fsync(fd)
        path.write_text("SETTING=external-edit\n")

    monkeypatch.setattr("robozium.api.environment_service.os.fsync", external_edit)
    response = save(client, [{"name": "SETTING", "value": "api-edit"}])
    assert response.status_code == 409
    assert path.read_text() == "SETTING=external-edit\n"
    assert not list(tmp_path.glob(".environment-*"))


def test_failed_replacement_preserves_settings_and_removes_temporary_file(
    client, tmp_path, monkeypatch
):
    path = tmp_path / ".env.encrypt"
    path.write_text("SETTING=original\n")

    def unavailable(*args):
        raise OSError("disk unavailable")

    monkeypatch.setattr("robozium.api.environment_service.os.replace", unavailable)
    response = save(client, [{"name": "SETTING", "value": "replacement"}])
    assert response.status_code == 503
    assert path.read_text() == "SETTING=original\n"
    assert not list(tmp_path.glob(".environment-*"))


def test_dependency_timeout_leaves_import_retryable(client, tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise subprocess.TimeoutExpired("uv", 180)

    with monkeypatch.context() as patch:
        patch.setattr("robozium.hub.local.subprocess.run", unavailable)
        response = upload(
            client,
            tool("", **{"pkg/requirements.txt": "synthetic-package==1\n"}),
        )
    assert response.status_code == 503
    assert "timed out" in response.text
    assert not list((tmp_path / "local/imports").iterdir())
    assert upload(client).status_code == 200


def test_streamed_requests_cannot_bypass_size_limit(client):
    response = client.post(
        URL,
        content=(b"x" * 65536 for _ in range(5)),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "headers, status",
    [
        ({"Origin": "https://testserver"}, 403),
        ({"Origin": "http://["}, 403),
        ({"Content-Type": "text/plain"}, 415),
        ({"Content-Length": "-1"}, 400),
        ({"Content-Length": str(32 * 1024 * 1024 + 1)}, 413),
    ],
)
def test_invalid_upload_headers_are_rejected_before_copying(
    client, tmp_path, headers, status
):
    response = client.post(
        URL + "/import",
        content=b"unused",
        headers={"Content-Type": "multipart/form-data; boundary=test"} | headers,
    )
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert not (tmp_path / "local").exists()


def test_key_file_replaces_settings_only_when_its_password_opens_it(client, tmp_path):
    path = tmp_path / ".env.encrypt"
    path.write_text("SETTING=original\n")
    initial = client.get(URL).json()["revision"]
    content = key_file({"TOKEN": "synthetic"})

    wrong = replace_file(client, content, password="wrong")
    assert wrong.status_code == 400
    assert path.read_text() == "SETTING=original\n"

    adopted = replace_file(client, content)
    assert adopted.json() == {"status": "replaced", "loaded": False}
    assert path.read_bytes() == content
    assert decrypt_env_values(dotenv_values(path), password="password") == {
        "TOKEN": "synthetic"
    }
    assert "TOKEN" not in os.environ
    assert replace_file(client, content, revision=initial).status_code == 409
    assert path.read_bytes() == content


@pytest.mark.parametrize(
    "content, error",
    [
        (b"A=1\nA=2\n", "Invalid or duplicate dotenv assignment"),
        (
            b"ROBOZIUM_ENCRYPTED_ENV_PATH=elsewhere\n",
            "ROBOZIUM_ENCRYPTED_ENV_PATH is controlled by the application. Remove it from the file.",
        ),
        (
            key_file({"ROBOZIUM_HUB_ROOT": "/hub"}),
            "ROBOZIUM_HUB_ROOT is controlled by the application. Remove it from the file.",
        ),
        (b"TOKEN=\xff\n", "Environment file must be UTF-8"),
        (b"A" * (256 * 1024 + 1), "Environment file is too large"),
    ],
)
def test_invalid_key_files_preserve_saved_settings(client, tmp_path, content, error):
    path = tmp_path / ".env.encrypt"
    path.write_text("SETTING=original\n")
    response = replace_file(client, content)
    assert response.status_code == 400
    assert response.json()["detail"] == error
    assert path.read_text() == "SETTING=original\n"


def test_a_variable_in_two_example_files_is_suggested_once(client):
    files = tool(TOOL, env="SHARED=first\n", **{
        "pkg/nested/__init__.py": "NAME = 'shared_tool'\n",
        "pkg/env.example": "SHARED=second\nOWN=\n",
    }) | {"robozium.json": catalog(tools=["pkg"], skills=[], env=["env.example", "pkg/env.example"])}
    response = upload(client, files)
    assert response.status_code == 200, response.text
    assert [(row["name"], row["value"], row["folder"]) for row in response.json()["suggestions"]] == [
        ("SHARED", "first", "bundle"), ("OWN", "", "pkg"),
    ]


def test_a_broken_package_keeps_its_folder_example_settings(client, tmp_path):
    assert upload(client).status_code == 200
    (tmp_path / "local/imports/bundle/skills/guide/__init__.py").unlink()
    view = client.get(URL).json()
    assert view["example_errors"] == []
    assert {row["name"] for row in view["suggestions"]} == {"SERVICE_TOKEN", "HOST"}


def test_a_broken_import_is_reported_and_removable_while_others_load(tmp_path, monkeypatch):
    for name, files in (("bundle", FOLDER), ("legacy", {"__init__.py": TOOL})):
        for relative, content in files.items():
            target = tmp_path / "local/imports" / name / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content if isinstance(content, bytes) else content.encode())
    write_config(tmp_path)
    monkeypatch.setenv("ROBOZIUM_ENCRYPTED_ENV_PATH", str(tmp_path / ".env.encrypt"))
    client = TestClient(create_app(deployment=load_hub(start=tmp_path)))
    assert {"actual_tool", "actual_guide"} <= {row["name"] for row in client.get("/capabilities").json()}
    view = client.get(URL).json()
    broken = next(item for item in view["imports"] if item["name"] == "legacy")
    assert broken["capabilities"] == [] and broken["active"] is False
    assert "robozium.json is missing" in broken["error"]
    assert view["example_errors"] == []
    assert client.delete(URL + "/imports/legacy").status_code == 200
    assert not (tmp_path / "local/imports/legacy").exists()
    assert [item["name"] for item in client.get(URL).json()["imports"]] == ["bundle"]

    assert client.delete(URL + "/imports/bundle").status_code == 200
    builtin = next(
        row["name"] for row in client.get("/capabilities").json()
        if row["kind"] == "tool" and row["name"] != "actual_tool"
    )
    source = TOOL.replace("from .nested import NAME", f"NAME = {builtin!r}")
    response = upload(client, tool(source), name="clash")
    assert response.status_code == 400
    assert f"A capability named {builtin!r} already exists" in response.json()["detail"]
    assert upload(client, name="bundle").status_code == 200


def test_changes_that_apply_on_restart_lock_runs_and_dependency_checks(client, tmp_path):
    client.post("/projects", json={"name": "idle"})
    assert client.get("/credentials").json()["restart_required"] is False
    assert upload(client).status_code == 200
    assert client.get("/credentials").json()["restart_required"] is True
    for path, body in (("/run/create", {"project": "idle"}), ("/admin/dependencies/check", None)):
        response = client.post(path, json=body)
        assert response.status_code == 423
        assert response.json()["detail"] == "Restart the app to apply your environment changes"
    assert client.get("/projects").json()[0]["run_id"] is None
    assert save(client, [{"name": "SETTING", "value": "value"}]).status_code == 200
    other = tool(TOOL, **{"pkg/nested/__init__.py": "NAME = 'other_tool'\n"})
    assert upload(client, other, name="other").status_code == 200
    assert client.delete(URL + "/imports/bundle").status_code == 200


@pytest.mark.parametrize("write", ["key_file", "reset", "import", "remove"])
def test_each_change_that_applies_on_restart_sets_the_lock(client, tmp_path, write):
    if write == "remove":
        assert upload(client).status_code == 200
        client.app.state.loaded_credentials.restart_required = False
    response = {
        "key_file": lambda: replace_file(client, key_file({"TOKEN": "synthetic"})),
        "reset": lambda: client.delete(URL),
        "import": lambda: upload(client),
        "remove": lambda: client.delete(URL + "/imports/bundle"),
    }[write]()
    assert response.status_code == 200, response.text
    assert client.get("/credentials").json()["restart_required"] is True


def test_a_save_replaces_what_the_process_held_from_the_settings(client):
    first = [
        {"name": "KEPT", "value": "one"},
        {"name": "DROPPED", "value": "gone-next"},
        {"name": "TOKEN", "value": "first-secret", "secret": True},
    ]
    assert save(client, first, "password").status_code == 200
    assert (os.environ["KEPT"], os.environ["DROPPED"], os.environ["TOKEN"]) == (
        "one",
        "gone-next",
        "first-secret",
    )
    second = [
        {"name": "KEPT", "value": "two"},
        {"name": "TOKEN", "value": "now-public", "secret": False},
        {"name": "ADDED", "value": "new-secret", "secret": True},
    ]
    assert save(client, second, "password").status_code == 200
    assert os.environ["KEPT"] == "two"
    assert "DROPPED" not in os.environ
    assert os.environ["TOKEN"] == "now-public"
    assert "TOKEN_ENCRYPTED" not in os.environ
    assert os.environ["ADDED"] == "new-secret"
    assert client.get("/credentials").json()["restart_required"] is False
    assert client.post("/credentials/clear").json()["locked"] is True
    assert "ADDED" not in os.environ
    assert os.environ["TOKEN"] == "now-public"


def test_a_save_leaves_values_the_container_or_the_manual_file_set(
    client, tmp_path, monkeypatch
):
    monkeypatch.setenv("CONTAINER_SET", "from-container")
    (tmp_path / ".env").write_text("TOKEN=manual\n")
    load_environment_files()
    entries = [
        {"name": "CONTAINER_SET", "value": "saved"},
        {"name": "TOKEN", "value": "saved-secret", "secret": True},
    ]
    assert save(client, entries, "password").status_code == 200
    assert os.environ["CONTAINER_SET"] == "from-container"
    assert os.environ["TOKEN"] == "manual"


def test_a_save_unlocks_locked_secrets_and_a_wrong_password_changes_nothing(
    tmp_path, monkeypatch
):
    write_config(tmp_path)
    path = tmp_path / ".env.encrypt"
    monkeypatch.setenv("ROBOZIUM_ENCRYPTED_ENV_PATH", str(path))
    path.write_bytes(key_file({"OLD": "old-secret"}))
    load_environment_files()
    client = TestClient(create_app(deployment=load_hub(start=tmp_path)))
    assert client.get("/credentials").json()["locked"] is True
    entries = [
        {"name": "OLD", "secret": True},
        {"name": "NEW", "value": "new-secret", "secret": True},
    ]
    assert save(client, entries, "wrong").status_code == 400
    assert "OLD" not in os.environ and "NEW" not in os.environ
    assert save(client, entries, "password").status_code == 200
    assert (os.environ["OLD"], os.environ["NEW"]) == ("old-secret", "new-secret")
    assert client.get("/credentials").json()["locked"] is False


def test_a_refused_change_leaves_the_app_unlocked(client):
    assert upload(client, {"env.example": ""}).status_code == 400
    assert save(client, [{"name": "1BAD", "value": ""}]).status_code == 400
    assert client.get("/credentials").json()["restart_required"] is False


def test_a_run_waiting_on_a_change_does_not_start(client):
    client.post("/projects", json={"name": "idle"})
    client.app.state.loaded_credentials.restart_required = True
    with pytest.raises(RestartRequiredError):
        client.app.state.projects.prepare_run("idle")


def test_a_failed_remove_still_locks(client, monkeypatch):
    assert upload(client).status_code == 200
    client.app.state.loaded_credentials.restart_required = False

    def fail(path, *args, **kwargs):
        raise OSError("disk failed partway")

    monkeypatch.setattr(environment_service.shutil, "rmtree", fail)
    assert client.delete(URL + "/imports/bundle").status_code == 503
    assert client.get("/credentials").json()["restart_required"] is True
