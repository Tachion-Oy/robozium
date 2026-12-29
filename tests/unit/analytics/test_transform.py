import json
from pathlib import Path
from threading import Lock

import pytest
from roboz.agent import Agent, AgentMode
from roboz.exceptions import LLMOutputFormatError
from roboz.llm import MockLLMEndpoint, call_llm_api
from roboz.models import Empty, Message, Str
from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox
from roboz.tooling.decorators import tool
from roboz.tools import stop

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database import relations
from robozium.analytics.database.connection import archive
from robozium.analytics.models import Totals
from robozium.analytics.pipeline import ingest
from robozium.analytics.transform import rebuild
from robozium.api.run_manager import chat_log_sinks


def test_real_agent_repeated_tool_with_two_models_per_invocation(tmp_path, outputs):
    sandbox = Sandbox(tmp_path).for_project("reviews")
    logs = sandbox.logs
    pipe = EventPipe(event_sinks=chat_log_sinks(logs, "reviewer"))
    writer = MockLLMEndpoint(["draft", "revision"], model_name="writer")
    editor = MockLLMEndpoint(["edit", "done"], model_name="editor")

    @tool
    def revise(input: Empty, messages: list[Message]) -> Empty:
        """Write and edit a paragraph."""
        for endpoint in (writer, editor):
            call_llm_api(endpoint, messages, pipe=pipe)
        return Empty()

    agent = Agent(
        name="reviewer",
        event_pipe=pipe,
        tools=[revise, stop],
        system_prompt="Revise twice.",
        agent_endpoint=MockLLMEndpoint([
            {"action": "revise", "rationale": "draft"},
            {"action": "revise", "rationale": "revision"},
            {"action": "stop", "rationale": "done", "value": "ok"},
        ]),
    )
    agent.invoke()
    (log,) = logs.rglob("*.json")
    source = json.loads(log.read_bytes())
    assert source["schema_version"] == 6
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        log.unlink()
        totals = rebuild(db, report, lambda: None)
        assert report.errors == 0
        assert totals == Totals(1, len(source["messages"]), 6, 7)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        joined = db.execute(
            f"""SELECT t.tool_call_id, m.message_id, model_name, call_id
               FROM {relations.TOOL_CALLS} t JOIN {relations.TOOL} USING (tool_id)
               JOIN {relations.MESSAGES} m USING (conversation_id, tool_call_id)
               JOIN {relations.LLM_CALLS} l USING (conversation_id, tool_call_id)
               JOIN {relations.MODEL} USING (model_id)
               WHERE name = 'revise' ORDER BY l.sequence"""
        ).fetchall()
        results = [row for row in source["messages"] if row["caller"] == "revise"]
        assert len({row["tool_call_id"] for row in results}) == 2
        assert [(invocation, message, model) for invocation, message, model, _ in joined] == [
            (row["tool_call_id"], row["message_id"], model)
            for row in results for model in ["writer", "editor"]
        ]
        assert len({call for *_, call in joined}) == 4
        assert [call for *_, call in joined] == [
            event["data"]["call_id"] for event in source["runtime_events"]
            if event["category"] == "llm" and event["kind"] == "succeeded"
            and event["data"]["model"] in {"writer", "editor"}
        ]
        assert db.execute(
            f"""SELECT tool_name, model_name, action, reprompts, output_rejected, count(*)
               FROM {outputs} GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3"""
        ).fetchall() == [
            ("prompt_llm", "mock", "revise", 0, 0, 2),
            ("prompt_llm", "mock", "stop", 0, 0, 1),
            ("revise", "editor", None, None, None, 2),
            ("revise", "writer", None, None, None, 2),
        ]
        assert rebuild(db, report, lambda: None) == totals


@pytest.mark.parametrize("exhausted", [False, True])
def test_output_view_tracks_automatic_corrections(tmp_path, exhausted, outputs):
    sandbox = Sandbox(tmp_path).for_project("reviews")
    responses = ["", "invalid JSON", {"action": "missing", "rationale": "try"}]
    if exhausted:
        responses.extend(["", ""])
    else:
        responses.extend(["", {"action": "stop", "rationale": "done", "value": "ok"}])
    agent = Agent(
        name="reviewer",
        mode=AgentMode.AUTONOMOUS,
        event_sinks=chat_log_sinks(sandbox.logs, "reviewer"),
        tools=[stop],
        system_prompt="Review the draft.",
        agent_endpoint=MockLLMEndpoint(responses),
    )
    if exhausted:
        with pytest.raises(LLMOutputFormatError):
            agent.invoke()
    else:
        agent.invoke()
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    assert ingest(ctx).imported == 1
    with archive(ctx.tool_data_dir) as db:
        results = db.execute(
            f"""SELECT action, provider_retries, reprompts, output_rejected
               FROM {outputs} ORDER BY reprompts"""
        ).fetchall()
        expected = [(None, 0, i, 1) for i in range(5 if exhausted else 4)]
        if not exhausted:
            from robozium.analytics.skill import ERROR_RATE

            expected.append(("stop", 0, 4, 0))
            assert db.execute(ERROR_RATE.format(outputs=outputs)).fetchone()[2:] == (5, 4, 80.0)
        assert results == expected


def test_messages_and_model_counts_distinguish_same_named_tools(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("reviews")
    logs = sandbox.logs
    pipe = EventPipe(event_sinks=chat_log_sinks(logs, "reviewer"))

    @tool
    def review(input: Empty, messages: list[Message]) -> Str:
        """Review the draft."""
        call_llm_api(MockLLMEndpoint(["approved"]), messages, pipe=pipe)
        return Str(value="done")

    agent = Agent(
        name="reviewer",
        event_pipe=pipe,
        tools=[review, stop.copy(name="review", chained_to=review)],
        system_prompt="Review the draft.",
        agent_endpoint=MockLLMEndpoint([{"action": "review", "rationale": "check"}]),
    )
    agent.invoke()
    (log,) = logs.rglob("*.json")
    original = log.read_bytes()
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        for _ in range(2):
            assert rebuild(db, report, lambda: None) == Totals(1, 4, 3, 2)
            assert db.execute(
                f"""SELECT t.name, t.tool_type, m.action, t.observed_llm_calls
                   FROM {relations.MESSAGES} m
                   JOIN {relations.TOOL_CALLS} c USING (conversation_id, tool_call_id)
                   JOIN {relations.TOOL} t USING (tool_id) ORDER BY m.sequence"""
            ).fetchall() == [
                ("prompt_llm", "default", "review", 1),
                ("review", "active", None, 1),
                ("review", "passive", None, 0),
            ]
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert db.execute(f"SELECT content FROM {relations.RAW_LOGS}").fetchone() == (original,)


def _write_run(sandbox: Sandbox, name: str, version: int = 6) -> Path:
    path = sandbox.logs / "agent/2026/12/21" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    time = "2026-12-21T12:00:00Z"
    link = {"tool_call_id": "one"}
    tool_data = {"tool": "generate", "tool_type": "active", **link}
    model = {"model": "same", "endpoint": name, "call_id": "model-call", **link}
    events = [
        ("tool", "started", tool_data),
        ("llm", "started", model),
        ("llm", "retrying", model),
        ("llm", "progress", {**model, "reasoning_tokens": 1}),
        ("llm", "succeeded", {**model, "token_input": 5, "token_output": 8,
                              "reasoning_tokens": 3, "duration_ms": 111}),
        ("tool", "failed", {**tool_data, "error_type": "ValueError"}),
        ("llm", "images_omitted", {"endpoint": "other", "model": "text", **link}),
        ("llm", "failed", link),
    ]
    path.write_text(json.dumps({
        "conversation_id": name, "schema_version": version, "agent_name": "agent",
        "metadata": {"custom": {"agent_type": "root", "agent_family": "agent"}},
        "started_at": time, "status": "failed",
        "messages": [{"message_id": "msg", "sequence": 8, "created_at": time,
                      "role": "error", "content": "one\x00two", **link}],
        "runtime_events": [
            {"sequence": i, "event_id": str(i), "created_at": time,
             "category": category, "kind": kind, "data": data}
            for i, (category, kind, data) in enumerate(events)
        ],
    }))
    return path


def test_v5_is_raw_only_and_v6_preserves_failures_and_counts_retries_once(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("mixed")
    historical = _write_run(sandbox, "v5", 5).read_bytes()
    _write_run(sandbox, "v6")
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert rebuild(db, report, lambda: None) == Totals(1, 1, 1, 1)
        assert report.errors == report.imported == 1
        assert "v5.json" in report.issues[0]
        assert db.execute(f"SELECT schema_version FROM {relations.METADATA}").fetchall() == [(6,)]
        assert db.execute(
            f"SELECT content FROM {relations.RAW_LOGS} WHERE source_path LIKE '%/v5.json'"
        ).fetchone() == (historical,)
        assert db.execute(
            f"""SELECT endpoint, model_name, retries, token_input, token_output,
                      reasoning_tokens, duration_ms, tool_call_id
               FROM {relations.LLM_CALLS} JOIN {relations.MODEL} USING (model_id) ORDER BY endpoint"""
        ).fetchall() == [
            ("v6", "same", 1, 5, 8, 3, 111, "one")
        ]
        assert db.execute(
            f"""SELECT content, status, error_type, tool_type, observed_llm_calls FROM {relations.MESSAGES}
               JOIN {relations.TOOL_CALLS} USING (conversation_id, tool_call_id)
               JOIN {relations.TOOL} USING (tool_id)"""
        ).fetchall() == [("one\x00two", "failed", "ValueError", "active", 1)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_cancelled_rebuild_preserves_previous_facts_and_new_archive(tmp_path, outputs):
    sandbox = Sandbox(tmp_path).for_project("cancel")
    _write_run(sandbox, "first")
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        rebuild(db, report, lambda: None)
    _write_run(sandbox, "second")
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:

        def cancel():
            raise InterruptedError

        with pytest.raises(InterruptedError):
            rebuild(db, report, cancel)
        assert db.execute(f"SELECT conversation_id FROM {relations.MESSAGES} ORDER BY 1").fetchall() == [
            ("first",), ("second",)
        ]
        assert db.execute(f"SELECT count(*) FROM {relations.RAW_LOGS}").fetchone() == (2,)
        assert db.execute(f"SELECT count(*) FROM {outputs}").fetchone() == (2,)
        assert rebuild(db, report, lambda: None) == Totals(2, 2, 2, 2)


def test_duplicate_message_only_excludes_its_conversation_on_every_rebuild(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("mixed")
    bad = _write_run(sandbox, "bad")
    document = json.loads(bad.read_bytes())
    document["messages"] *= 2
    bad.write_text(json.dumps(document))
    _write_run(sandbox, "good")
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        bad.unlink()
        for attempt in (1, 2):
            assert rebuild(db, report, lambda: None) == Totals(1, 1, 1, 1)
            assert report.errors == attempt
            assert "bad.json" in report.issues[-1]
            assert db.execute(f"SELECT conversation_id FROM {relations.CONVERSATION}").fetchall() == [
                ("good",)
            ]
            assert db.execute(f"SELECT count(*) FROM {relations.RAW_LOGS}").fetchone() == (2,)
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(("event", "changes", "reason"), [
    (0, {"tool_call_id": None}, "tool_call_id"),
    (0, {"tool": " "}, "data.tool"),
    (0, {"tool": None}, "tool name"),
    (0, {"tool_type": None}, "tool_type"),
    (0, {"tool_type": "unknown"}, "tool_type"),
    (5, {"tool_type": "passive"}, "inconsistent tool"),
    (5, {"tool": "another"}, "inconsistent tool"),
    (1, {"call_id": None}, "call_id"),
    (1, {"tool_call_id": None}, "tool_call_id"),
    (1, {"tool_call_id": "missing"}, "unresolved tool_call_id"),
    (1, {"endpoint": None}, "endpoint"),
    (1, {"model": None}, "model"),
    (2, {"tool_call_id": "missing"}, "inconsistent tool_call_id"),
    (3, {"endpoint": "another"}, "inconsistent"),
    (4, {"model": "another"}, "inconsistent"),
])
def test_bad_event_excludes_only_its_conversation_and_reports_reason(tmp_path, event, changes, reason):
    sandbox = Sandbox(tmp_path).for_project("mixed")
    bad = _write_run(sandbox, "bad")
    document = json.loads(bad.read_bytes())
    document["runtime_events"][event]["data"].update(changes)
    original = json.dumps(document, indent=2).encode()
    bad.write_bytes(original)
    _write_run(sandbox, "good")
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        bad.unlink()
        assert rebuild(db, report, lambda: None) == Totals(1, 1, 1, 1)
        assert report.errors == 1
        assert "bad.json" in report.issues[0] and reason in report.issues[0]
        assert "one\x00two" not in report.issues[0]
        assert db.execute(f"SELECT conversation_id FROM {relations.CONVERSATION}").fetchall() == [("good",)]
        assert db.execute(
            f"SELECT content FROM {relations.RAW_LOGS} WHERE source_path LIKE '%/bad.json'"
        ).fetchone() == (original,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(("message", "reason"), [
    ({"role": "assistant", "tool_call_id": None}, "message_requires_tool_call"),
    ({"role": "user", "message_kind": "auto_loaded_skill", "tool_call_id": None},
     "message_requires_tool_call"),
    ({"role": "error", "tool_call_id": "absent"}, "unresolved tool_call_id"),
    ({"role": "system", "tool_call_id": "absent"}, "unresolved tool_call_id"),
    ({"role": "user", "tool_call_id": "absent"}, "unresolved tool_call_id"),
])
def test_message_with_invalid_link_rolls_back_tool_and_agent(tmp_path, message, reason):
    sandbox = Sandbox(tmp_path).for_project("invalid")
    path = _write_run(sandbox, "bad")
    document = json.loads(path.read_bytes())
    document["messages"][0].update(message)
    path.write_text(json.dumps(document))
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert rebuild(db, report, lambda: None) == Totals(0, 0, 0, 0)
        assert report.errors == 1 and reason in report.issues[0]
        assert db.execute(f"SELECT * FROM {relations.AGENT}").fetchall() == []
        assert db.execute(f"SELECT * FROM {relations.TOOL}").fetchall() == []
        assert db.execute(f"SELECT content FROM {relations.RAW_LOGS}").fetchone() == (path.read_bytes(),)


@pytest.mark.parametrize("event", [0, 1, 2])
def test_reused_call_id_does_not_merge_two_invocations(tmp_path, event):
    sandbox = Sandbox(tmp_path).for_project("invalid")
    path = _write_run(sandbox, "bad")
    document = json.loads(path.read_bytes())
    events = document["runtime_events"]
    events.append({**events[event], "sequence": 9, "event_id": "again"})
    path.write_text(json.dumps(document))
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert rebuild(db, report, lambda: None) == Totals(0, 0, 0, 0)
        assert report.errors == 1 and "reused" in report.issues[0]


@pytest.mark.parametrize("status", ["running", "failed"])
def test_unfinished_and_failed_calls_keep_identity_without_usage(tmp_path, status, outputs):
    sandbox = Sandbox(tmp_path).for_project("review")
    path = _write_run(sandbox, "review")
    document = json.loads(path.read_bytes())
    document.update(status=status, messages=[])
    events = document["runtime_events"]
    if status == "running":
        document["runtime_events"] = events[:3]
    else:
        events[4].update(kind="failed", data={**events[1]["data"], "error_type": "ModelError"})
    path.write_text(json.dumps(document))
    ctx = AnalyticsContext(sandbox, tmp_path / "tool-data", EventPipe(), Lock())
    report = ingest(ctx)
    with archive(ctx.tool_data_dir) as db:
        assert rebuild(db, report, lambda: None) == Totals(1, 0, 1, 1)
        assert report.errors == 0
        assert db.execute(f"SELECT * FROM {outputs}").fetchall() == []
        interrupted = status == "running"
        outcome = "incomplete" if interrupted else "failed"
        assert db.execute(
            f"""SELECT interrupted, t.status, l.status, l.error_type, retries, token_output,
                      model_name, observed_llm_calls
               FROM {relations.CONVERSATION} JOIN {relations.TOOL_CALLS} t USING (conversation_id)
               JOIN {relations.LLM_CALLS} l USING (conversation_id, tool_call_id)
               JOIN {relations.TOOL} USING (tool_id) JOIN {relations.MODEL} USING (model_id)"""
        ).fetchall() == [(interrupted, outcome, outcome, None if interrupted else "ModelError",
                          1, None, "same", 1)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_prepare_retains_natural_keys_without_a_database(tmp_path):
    from robozium.analytics.transform.prepare import prepare

    content = _write_run(Sandbox(tmp_path).for_project("reviews"), "model-route").read_bytes()
    prepared = prepare(content)
    assert prepared == prepare(content)
    assert prepared.agent == ("agent", "root", "agent")
    tool, = prepared.tools
    call, = prepared.calls
    assert (tool.name, tool.tool_type) == ("generate", "active")
    assert (call.endpoint, call.model, call.retries) == ("model-route", "same", 1)
    assert call.invocation == tool.invocation == prepared.messages[0].invocation


def test_ingestion_uses_successful_stream_boundaries(tmp_path, outputs):
    sandbox = Sandbox(tmp_path).for_project("metrics")
    path = _write_run(sandbox, "openrouter")
    data = json.loads(path.read_bytes())
    for event in data["runtime_events"]:
        if event["category"] == "llm" and event["kind"] == "succeeded":
            event["data"].update(first_content_ms=60, last_content_ms=100)
    path.write_text(json.dumps(data))
    ctx = AnalyticsContext(sandbox, tmp_path / "data", EventPipe(), Lock())
    assert ingest(ctx).imported == 1
    with archive(ctx.tool_data_dir) as db:
        assert db.execute(f"""
            SELECT first_content_ms, last_content_ms, stream_duration_ms, visible_tokens,
                   stream_tokens_per_second, stream_ms_per_token, duration_ms FROM {outputs}
        """).fetchone() == (60, 100, 40, 5, 100, 10, 111)
