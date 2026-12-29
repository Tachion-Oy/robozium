import json
from pathlib import Path
from uuid import uuid4

import pytest
from roboz.shed.sandbox import Sandbox

from robozium.analytics.database import relations as r
from robozium.analytics.database.connection import archive, archive_path, read_archive
from robozium.analytics.load.metadata import register_project
from robozium.analytics.models import ProjectSource
from robozium.project_identity import PROJECT_ID_FILE
from scripts.recovery.__main__ import MANIFEST, recover, tool_folder
from scripts.recovery.migrate import CANDIDATE, INVENTORY, ORIGINAL, digest, prepare


def inputs(tmp_path):
    hub = tmp_path / "hub"
    trash = tmp_path / "trash"
    for folder in ("files", "info"):
        (trash / folder).mkdir(parents=True)
    with archive(hub / tool_folder()) as db, db:
        register_project(db, ProjectSource(str(uuid4()), "sample", False))
    return hub, trash


def test_refuse_sources_existing_and_symlinked_destinations(tmp_path):
    hub, trash = inputs(tmp_path)
    alias = tmp_path / "alias"
    alias.symlink_to(hub)
    other = tmp_path / "other"
    other.mkdir()
    for path in (hub, hub / "child", alias / "child", trash / "child", other):
        with pytest.raises((ValueError, FileExistsError)):
            recover(hub, path, trash, [], [])
    assert not (hub / "child").exists()


def test_rebuild_uses_converted_bytes_and_preserves_input(tmp_path):
    hub, trash = inputs(tmp_path)
    copy = tmp_path / "copy"
    log = copy / "projects/sample/conversation_logs/agent/2026/10/31/run.json"
    log.parent.mkdir(parents=True)
    at = "2026-10-31T12:00:00Z"
    start = dict(event_id="one", sequence=1, category="tool", kind="started",
                 created_at=at, data={"tool": "prompt_agent"})
    output = dict(event_id="two", sequence=2, category="llm", kind="succeeded",
                  created_at=at, data=dict(model="m", endpoint="p", call_id="original"))
    end = dict(start, event_id="three", sequence=3, kind="succeeded")
    reply = dict(role="assistant", message_id="msg", sequence=4, created_at=at,
                 content='{"action":"stop"}')
    content = json.dumps(dict(
        conversation_id="run", schema_version=4, agent_name="orchestrator", started_at=at,
        status="completed", runtime_events=[start, output, end], messages=[reply],
    )).encode()
    log.write_bytes(content)
    live = archive_path(hub / tool_folder())
    before = live.read_bytes()
    manifests = []
    for name in ("first", "second"):
        output_hub = tmp_path / name
        stats = recover(hub, output_hub, trash, [copy], [])
        assert stats == dict(recovered=1, conversations=1, calls=1, outputs=1)
        folder = output_hub / tool_folder()
        manifests.append((folder / MANIFEST).read_bytes())
        with read_archive(folder) as db:
            assert db.execute(f"SELECT action, reprompts FROM {r.OUTPUTS}").fetchall() == [
                ("stop", 0)
            ]
            assert db.execute(f"SELECT call_id FROM {r.LLM_CALLS}").fetchall() == [("original",)]
            assert (content,) in db.execute(f"SELECT content FROM {r.RAW_LOGS}").fetchall()
            native = db.execute(
                f"SELECT content FROM {r.RAW_LOGS} JOIN {r.METADATA} USING(raw_id)"
            ).fetchone()[0]
            original_rows = db.execute(f"SELECT * FROM {r.OUTPUTS}").fetchall()
    assert manifests[0] == manifests[1]
    assert live.read_bytes() == before
    assert log.read_bytes() == content

    extra = tmp_path / "extra"
    v6 = extra / log.relative_to(copy).with_name("another.json")
    v6.parent.mkdir(parents=True)
    record = json.loads(native)
    record.update(conversation_id="another", status="running")
    v6.write_text(json.dumps(record))
    combined = tmp_path / "combined"
    stats = recover(tmp_path / "first", combined, trash, [extra], [])
    assert stats == dict(recovered=1, conversations=2, calls=2, outputs=2)
    with read_archive(combined / tool_folder()) as db:
        assert db.execute(
            f"SELECT * FROM {r.OUTPUTS} WHERE conversation_id = 'run'"
        ).fetchall() == original_rows

    check_staging(hub, combined, record, log.relative_to(copy), content, before)


def check_staging(hub, combined, record, relative, content, before):
    tmp_path = hub.parent
    live = archive_path(hub / tool_folder())
    sandbox = Sandbox(hub, logs=Path("conversation_logs"))
    project = sandbox.for_project("renamed")
    identity = project.project / PROJECT_ID_FILE
    identity.parent.mkdir(parents=True)
    identity.write_text(json.dumps({"project_id": record["metadata"]["custom"]["project_id"]}))
    work = tmp_path / "work"
    assert prepare(sandbox, combined, work) == dict(
        recovered=1, moves=0, conversations=1, calls=1, outputs=1,
    )
    staged = sandbox.copy(root=work / CANDIDATE)
    with archive(staged.root / tool_folder()) as db, db:
        assert db.execute(f"SELECT conversation_id, project_name FROM {r.OUTPUTS}").fetchall() == [
            ("another", "renamed")
        ]
        db.execute(f"UPDATE {r.METADATA} SET interrupted = 0")
    assert prepare(staged, combined, tmp_path / "interrupted")["calls"] == 1

    conflict = project.project / relative.relative_to("projects/sample")
    conflict.parent.mkdir(parents=True)
    conflict.write_bytes(content)
    work = tmp_path / "verified"
    assert prepare(sandbox, tmp_path / "first", work) == dict(
        recovered=1, moves=1, conversations=1, calls=1, outputs=1,
    )
    inventory = json.loads((work / INVENTORY).read_text())
    assert inventory["logs"] == {str(conflict.relative_to(hub)): digest(conflict)}
    assert archive_path(work / ORIGINAL / tool_folder()).read_bytes() == before
    assert live.read_bytes() == before
    assert conflict.read_bytes() == content

    conflict.write_bytes(content + b" ")
    with pytest.raises(ValueError, match="Conflicting log"):
        prepare(sandbox, tmp_path / "first", tmp_path / "changed")
    assert live.read_bytes() == before
    assert conflict.read_bytes() == content + b" "


def test_failure_never_publishes_partial_database(tmp_path):
    hub, trash = inputs(tmp_path)
    output = tmp_path / "empty"
    with pytest.raises(ValueError, match="No historical logs"):
        recover(hub, output, trash, [], [])
    assert not list(output.iterdir())
