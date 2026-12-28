import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from urllib.parse import quote

import pytest

from robozium.analytics.database import relations as r
from robozium.analytics.database.connection import RAW_SCHEMA, archive, schema
from robozium.analytics.load.metadata import insert_metadata, register_project
from robozium.analytics.models import Header, ProjectSource
from scripts.recovery.sources import LEGACY_METADATA, collect


def test_original_month_identifies_renamed_project_and_conflicts(tmp_path):
    hub = tmp_path / "Test Hub"
    trash = tmp_path / "Trash"
    info = trash / "info"
    info.mkdir(parents=True)
    month = "projects/current/conversation_logs/agent/2026/11"
    for name, root in (("11.2", hub), ("11", tmp_path / "other")):
        original = quote(str(root / month))
        (info / f"{name}.trashinfo").write_text(f"[Trash Info]\nPath={original}\n")
    path = trash / "files/11.2/01/log.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"conversation_id": "log", "schema_version": 5}))
    copy = tmp_path / "copy"
    duplicate = copy / month.replace("current", "old") / "01/log.json"
    duplicate.parent.mkdir(parents=True)
    duplicate.write_bytes(path.read_bytes())
    with archive(tmp_path) as db:
        project = ProjectSource("id", "current", False)
        register_project(db, project)
        sources = collect(db, hub, trash, [copy], [])
        assert list(sources) == ["log"]
        assert sources["log"].project == project
        duplicate.write_bytes(path.read_bytes() + b" ")
        with pytest.raises(ValueError, match="Conflicting"):
            collect(db, hub, trash, [copy], [])


def test_reused_folder_cannot_override_recorded_id(tmp_path):
    copy = tmp_path / "copy"
    log = copy / "projects/new/conversation_logs/agent/2026/10/31/log.json"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps(dict(conversation_id="log", schema_version=5,
                                   metadata={"custom": {"project_id": "old"}})))
    with archive(tmp_path) as db:
        register_project(db, ProjectSource("old", "renamed", False))
        found = collect(db, tmp_path, tmp_path, [copy], [])
        assert found["log"].project.name == "renamed"
        register_project(db, ProjectSource("other", "new", False))
        with pytest.raises(ValueError, match="Conflicting project"):
            collect(db, tmp_path, tmp_path, [copy], [])


def test_sqlite_export_and_early_indexed_log(tmp_path):
    dump = tmp_path / "dump"
    project = ProjectSource("id", "sample", False)
    row = dict(agent_name="orchestrator", started_at="2026-01-01", status="completed")

    def raw(db, version):
        blob = json.dumps(dict(row, schema_version=version, conversation_id="run")).encode()
        db.execute(f"INSERT INTO {r.RAW_LOGS} (content, sha256, source_path) VALUES (?, ?, ?)",
                   (blob, sha256(blob).hexdigest(), "run.json"))

    with closing(sqlite3.connect(dump)) as old, archive(tmp_path) as db:
        old.executescript(schema(RAW_SCHEMA))
        old.execute(f"CREATE TABLE {LEGACY_METADATA} (project_id, raw_id, schema_version)")
        old.execute(f"INSERT INTO {LEGACY_METADATA} VALUES ('id', 1, 5)")
        raw(old, 5)
        old.commit()
        register_project(db, project)
        assert collect(db, tmp_path, tmp_path, [], [dump])["run"].project == project

        raw(db, 6)
        header = Header(**row, schema_version=6, conversation_id="run")
        insert_metadata(db, 1, project, header, False)
        assert collect(db, tmp_path, tmp_path, [], [])["run"].project == project
        db.execute(f"INSERT INTO {r.AGENT} VALUES (1, 'orchestrator', 'root', 'orchestrator')")
        db.execute(f"INSERT INTO {r.CONVERSATION} VALUES "
                   "('run', 1, 'id', '2026-01-01', NULL, 'completed', 0)")
        with pytest.raises(ValueError, match="Already present"):
            collect(db, tmp_path, tmp_path, [], [dump])

        old.execute(f"UPDATE {r.RAW_LOGS} SET sha256 = 'invalid'")
        old.commit()
        with pytest.raises(ValueError, match="Damaged export"):
            collect(db, tmp_path, tmp_path, [], [dump])
