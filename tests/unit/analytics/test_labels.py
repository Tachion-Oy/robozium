import json
from threading import Lock

from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database import relations
from robozium.analytics.database.connection import archive
from robozium.analytics.models import Totals
from robozium.analytics.pipeline import ingest
from robozium.analytics.transform import rebuild


def test_rebuild_uses_launch_metadata_and_classifies_messages(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("research")
    logs = sandbox.logs / "agent/2026/12/21"
    logs.mkdir(parents=True)
    time = "2026-12-21T12:00:00Z"
    action = '{"action":"browse_web","operation":"search"}'
    tools = [
        ("prompt_user", "replied"), ("prompt_user", "timed_out"), ("fetch", None),
        ("prompt_llm", None), ("prompt_llm", None), ("prompt_llm", None), ("prompt_llm", None),
        ("prompt_user_at_start", None),
    ]
    events = [
        dict(event_id=str(i), sequence=i, created_at=time, category="tool", kind="succeeded",
             data=dict(tool=name, tool_call_id=str(i), input_outcome=outcome,
                       tool_type="default" if name == "prompt_llm" else "active"))
        for i, (name, outcome) in enumerate(tools)
    ]
    messages = [
        dict(role="system", message_kind="system_message"),
        dict(role="user", caller="startup_context", message_kind="startup_context"),
        dict(role="user", message_kind="auto_load_banner"),
        dict(role="error"),
        dict(role="user", caller="prompt_user", tool_call_id="0"),
        dict(role="user", caller="prompt_user", tool_call_id="1"),
        dict(role="user", caller="fetch", content=action, tool_call_id="2"),
        dict(role="error", tool_call_id="2"),
        dict(role="assistant", content=action, tool_call_id="3"),
        dict(role="assistant", content='{"action":"stop"}', tool_call_id="4"),
        dict(role="assistant", content="{", tool_call_id="5"),
        dict(role="assistant", content="[]", tool_call_id="6"),
        dict(role="user", caller="prompt_user_at_start", tool_call_id="7"),
        dict(role="user", tool_call_id="2"),
    ]
    rows = [
        {"sequence": i, "message_id": str(i), "created_at": time, "content": "same", **m}
        for i, m in enumerate(messages, len(events))
    ]
    run = dict(agent_name="web_searcher_2", conversation_id="current", schema_version=6,
               started_at=time, status="completed", runtime_events=events,
               messages=rows, metadata={"custom": {"agent_type": "nested", "agent_family": "reviewer"}})
    (logs / "current.json").write_text(json.dumps(run))

    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert rebuild(db, report, lambda: None) == Totals(1, len(rows), len(events), 0)
        assert report.errors == 0
        assert db.execute(f"SELECT name, agent_type, agent_family FROM {relations.AGENT}").fetchall() == [
            ("web_searcher_2", "nested", "reviewer")
        ]
        assert "operation" not in {row[1] for row in db.execute(f"PRAGMA table_info({relations.MESSAGES})")}
        result = db.execute(
            f"SELECT message_kind, action, content, tool_call_id FROM {relations.MESSAGES} ORDER BY sequence"
        ).fetchall()
        assert [row[0] for row in result] == [
            "system_message", "startup_context", "auto_load_banner", "error",
            "human_reply", "prompt_timeout", "tool_result", "error",
            "assistant_action", "assistant_action", "assistant_other", "assistant_other",
            "prompt_result", "unknown",
        ]
        assert [row[1] for row in result if row[1]] == ["browse_web", "stop"]
        assert [row[2] for row in result] == [row["content"] for row in rows]
        assert [row[3] for row in result] == [row.get("tool_call_id") for row in rows]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_agent_name_cannot_substitute_for_launch_identity(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("research")
    logs = sandbox.logs / "agent/2026/12/21"
    logs.mkdir(parents=True)
    (logs / "unlabelled.json").write_text(json.dumps({
        "agent_name": "orchestrator", "conversation_id": "unlabelled", "schema_version": 6,
        "started_at": "2026-12-21T12:00:00Z", "status": "completed",
    }))
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert rebuild(db, report, lambda: None) == Totals(0, 0, 0, 0)
        assert report.errors == 1 and "agent_type" in report.issues[0]
        assert db.execute(f"SELECT * FROM {relations.AGENT}").fetchall() == []
