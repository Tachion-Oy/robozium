import json
from hashlib import sha256

import pytest

from robozium.analytics.database.connection import archive
from robozium.analytics.load.conversations import register_project, store_batch
from robozium.analytics.models import Document, Ingestion, ProjectSource
from robozium.analytics.transform import prepare


def version(text, *, status="running", active=True, duplicate=False, cid="a"):
    message = dict(message_id="one", sequence=1, created_at="now", role="system", content=text)
    content = json.dumps(dict(
        schema_version=6, conversation_id=cid, started_at="now", status=status,
        agent_name="orchestrator", messages=[message] * (2 if duplicate else 1),
        metadata={"custom": {"agent_type": "root", "agent_family": "orchestrator"}},
    )).encode()
    return Document(
        ProjectSource("p", "project", False), f"{cid}.json", content,
        sha256(content).hexdigest(), prepare(content), active,
    )


@pytest.mark.parametrize("status", ["completed", "failed", "cancelled", "running"])
def test_one_live_record_then_immutable_final_version(tmp_path, status):
    report = Ingestion()
    first, second = version("one"), version("two")
    last = version("two", status=status, active=False)
    with archive(tmp_path) as db, db:
        register_project(db, first.project)
        store_batch(db, [first], report, {})
        store_batch(db, [second], report, {"a": first.sha256})
        assert report.errors == 0
        assert db.execute("SELECT status, interrupted FROM dim_conversation").fetchall() == [
            ("running", 0)
        ]
        store_batch(db, [version("late")], report, {"a": first.sha256})
        for active in (True, False):
            invalid = version("invalid", duplicate=True, active=active)
            store_batch(db, [invalid], report, {"a": second.sha256})
        assert report.errors == 3
        assert db.execute("SELECT content FROM fact_messages").fetchall() == [("two",)]
        assert db.execute("SELECT content FROM raw_conversations").fetchall() == [(second.content,)]
        store_batch(db, [last], report, {"a": second.sha256})
        assert report.errors == 3
        store_batch(db, [first, version("conflict")], report, {"a": second.sha256})
        assert report.errors == 5
        assert db.execute("SELECT status, interrupted FROM dim_conversation").fetchall() == [
            (status, int(status == "running"))
        ]
        assert db.execute("SELECT content FROM raw_conversations").fetchall() == [(last.content,)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_bad_entry_does_not_roll_back_other_conversations_in_batch(tmp_path):
    report = Ingestion()
    good = version("one")
    with archive(tmp_path) as db, db:
        register_project(db, good.project)
        store_batch(db, [good, version("bad", duplicate=True, cid="b"), version("three", cid="c")], report, {})
        assert report.imported == 2 and report.errors == 1
        assert db.execute("SELECT content FROM fact_messages ORDER BY 1").fetchall() == [("one",), ("three",)]
        assert db.execute("SELECT count(*) FROM raw_conversations").fetchone() == (2,)
