import json

from roboz.shed.sandbox import Sandbox

from robozium.analytics.database.connection import archive
from robozium.analytics.load.conversations import ingest
from robozium.analytics.transform import rebuild


def test_rebuild_uses_launch_metadata_and_classifies_old_and_new_logs(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("research")
    logs = sandbox.project_logs_dir() / "agent/2026/12/21"
    logs.mkdir(parents=True)
    time = "2026-12-21T12:00:00Z"
    action = '{"action":"browse_web","operation":"search"}'
    events = [
        dict(event_id=str(i), sequence=i, created_at=time, category="tool", kind="succeeded",
             data=dict(tool="prompt_user", tool_call_id=str(i), input_outcome=outcome))
        for i, outcome in enumerate(("replied", "timed_out"))
    ]
    messages = [
        dict(role="user", caller="prompt_user", tool_call_id="0"),
        dict(role="user", caller="prompt_user", tool_call_id="1"),
        dict(role="user", caller="prompt_user"),
        dict(role="user", caller="fetch", content=action),
        dict(role="user", caller="fetch", message_kind="startup_context"),
        dict(role="assistant", content=action),
        dict(role="assistant", content='{"action":"stop"}'),
        dict(role="assistant", content="{"),
        dict(role="assistant", content="[]"),
        dict(role="system"),
        dict(role="error"),
        dict(role="user"),
    ]
    rows = [
        {"sequence": i, "message_id": str(i), "created_at": time, "content": "same", **m}
        for i, m in enumerate(messages, 2)
    ]
    for name in ("web_searcher_2", "other_2", "orchestrator", "librarian", "current"):
        run = dict(agent_name=name, conversation_id=name, schema_version=5,
                   started_at=time, status="completed")
        if name == "current":
            run.update(agent_name="other_2", schema_version=6, runtime_events=events,
                       messages=rows, metadata={"custom": {"agent_type": "nested",
                                                         "agent_family": "reviewer"}})
        if name == "other_2":
            run.update(messages=rows[:1], runtime_events=events)
        (logs / f"{name}.json").write_text(json.dumps(run))

    with archive(tmp_path / "tool-data") as db:
        report = ingest(db, sandbox, lambda: None)
        assert rebuild(db, report, lambda: None).conversations == 5
        assert report.errors == 0
        assert db.execute(
            """SELECT conversation_id, agent_type, agent_family FROM dim_conversation
               JOIN dim_agent USING (agent_id) ORDER BY conversation_id"""
        ).fetchall() == [
            ("current", "nested", "reviewer"),
            ("librarian", "background", "librarian"),
            ("orchestrator", "root", "orchestrator"),
            ("other_2", "unknown", "other_2"),
            ("web_searcher_2", "subagent", "web_searcher"),
        ]
        assert db.execute(
            "SELECT message_kind FROM fact_messages WHERE conversation_id='other_2'"
        ).fetchone() == ("prompt_result",)
        assert "operation" not in {row[1] for row in db.execute("PRAGMA table_info(fact_messages)")}
        result = db.execute(
            """SELECT message_kind, action, content FROM fact_messages
               WHERE conversation_id='current' ORDER BY sequence"""
        ).fetchall()
        assert [row[0] for row in result] == [
            "human_reply", "prompt_timeout", "prompt_result", "tool_result", "startup_context",
            "assistant_action", "assistant_action", "assistant_other", "assistant_other",
            "system_message", "error", "unknown",
        ]
        assert [a for _, a, _ in result if a] == ["browse_web", "stop"]
        assert [row[2] for row in result] == [row["content"] for row in rows]
