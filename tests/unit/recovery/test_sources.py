import json
from urllib.parse import quote

import pytest

from robozium.analytics.database.connection import archive
from robozium.analytics.load.metadata import register_project
from robozium.analytics.models import ProjectSource
from scripts.recovery.sources import collect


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
