import json
from hashlib import sha256

import pytest

from robozium.analytics.database.connection import archive
from robozium.analytics.load.incremental import apply_change, prepare_change
from robozium.analytics.models import Document, Header, Ingestion, ProjectSource


def version(text, *, status="running", active=True, duplicate=False):
    message = dict(message_id="one", sequence=1, created_at="now", role="system", content=text)
    content = json.dumps(dict(
        schema_version=6, conversation_id="a", started_at="now", status=status,
        agent_name="orchestrator", messages=[message] * (2 if duplicate else 1),
        metadata={"custom": {"agent_type": "root", "agent_family": "orchestrator"}},
    )).encode()
    return Document(
        ProjectSource("p", "project", False), "a.json", content,
        sha256(content).hexdigest(), Header.model_validate_json(content), active,
    )


@pytest.mark.parametrize("status", ["completed", "failed", "cancelled", "running"])
def test_one_live_record_then_immutable_final_version(tmp_path, status):
    report = Ingestion()
    first, second = version("one"), version("two")
    last = version("two", status=status, active=False)
    with archive(tmp_path) as db:
        apply_change(db, prepare_change(first), report)
        apply_change(db, prepare_change(second, first.sha256), report)
        assert report.errors == 0
        assert db.execute("SELECT status, interrupted FROM dim_conversation").fetchall() == [
            ("running", 0)
        ]
        for change in (
            prepare_change(version("late"), first.sha256),
            prepare_change(version("invalid", duplicate=True), second.sha256),
        ):
            apply_change(db, change, report)
        assert report.errors == 2
        assert db.execute("SELECT content FROM fact_messages").fetchall() == [("two",)]
        assert db.execute("SELECT content FROM raw_conversations").fetchall() == [(second.content,)]
        apply_change(db, prepare_change(last, second.sha256), report)
        assert report.errors == 2
        apply_change(db, prepare_change(first, second.sha256), report)
        apply_change(db, prepare_change(version("conflict")), report)
        assert report.errors == 4
        assert db.execute("SELECT status, interrupted FROM dim_conversation").fetchall() == [
            (status, int(status == "running"))
        ]
        assert db.execute("SELECT content FROM raw_conversations").fetchall() == [(last.content,)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
