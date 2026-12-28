import pytest

from scripts.recovery.invocations import labels, link, timeline


def event(seq, kind, name="prompt_agent"):
    return dict(sequence=seq, category="tool", kind=kind, event_id=f"e{seq}",
                data={"tool": name})


def test_invocation_links_retries_and_result_by_stable_id():
    start, end = event(1, "started"), event(5, "succeeded")
    calls = [dict(category="llm", sequence=i, data={"call_id": str(i)}) for i in (2, 4)]
    messages = [dict(role="error", sequence=3), dict(role="assistant", sequence=6)]
    run = dict(agent_name="web_searcher_2", conversation_id="run", schema_version=4,
               runtime_events=[start, *calls, end], messages=messages)
    labels(run)
    assert not link(run, timeline(run))
    assert run["metadata"]["custom"]["agent_family"] == "web_searcher"
    assert start["data"]["tool"] == "prompt_llm"
    assert start["data"]["tool_type"] == "default"
    assert {e["data"]["tool_call_id"] for e in run["runtime_events"]} == {
        messages[0]["tool_call_id"]
    }
    assert messages[0]["tool_call_id"] == messages[1]["tool_call_id"]


def test_old_caller_and_tied_sequence():
    start, end = [event(i, k, "read_email") for i, k in enumerate(("started", "succeeded"))]
    for e in (start, end):
        e["created_at"] = f"2026-01-02T00:00:0{e['sequence']}Z"
        e["sequence"] = 1
    reply = dict(role="user", content='{"caller":"read_email","n":1}', sequence=1,
                 created_at="2026-01-02T00:00:02Z")
    run = dict(agent_name="orchestrator", conversation_id="run", schema_version=3,
               runtime_events=[end, start], messages=[reply])
    labels(run)
    assert not link(run, timeline(run))
    assert reply["caller"] == "read_email"
    assert reply["tool_call_id"] == start["data"]["tool_call_id"]


def test_ambiguous_tool_order_stops_recovery():
    run = dict(conversation_id="run", runtime_events=[event(1, "started"), event(2, "started")])
    with pytest.raises(ValueError, match="Overlapping"):
        link(run, run["runtime_events"])


def test_terminal_only_provider_failure_is_paired_by_outcome():
    failure = dict(sequence=1, category="llm", kind="failed", data={"call_id": "request"})
    tool = event(2, "failed", "prompt_llm")
    run = dict(conversation_id="run", schema_version=5, runtime_events=[failure, tool])
    assert not link(run, run["runtime_events"])
    assert failure["data"]["tool_call_id"] == tool["data"]["tool_call_id"]
    tool["kind"] = "cancelled"
    with pytest.raises(ValueError, match="Unresolved"):
        link(run, run["runtime_events"])


def test_auxiliary_result_without_observed_boundaries():
    reply = dict(sequence=1, role="user", message_id="m", caller="prompt_user",
                 created_at="2026-01-02T00:00:02Z")
    run = dict(conversation_id="run", schema_version=5, runtime_events=[])
    assert not link(run, [reply])
    tool, = run["runtime_events"]
    assert tool["data"]["tool_call_id"] == reply["tool_call_id"]
    assert tool["sequence"] < reply["sequence"]


def test_recorded_v6_agent_and_invocation_need_no_inference():
    custom = dict(agent_type="nested", agent_family="custom")
    tool = event(1, "started", "prompt_llm")
    tool["data"]["tool_call_id"] = "recorded"
    run = dict(agent_name="another", metadata={"custom": custom}, schema_version=6,
               runtime_events=[tool], messages=[])
    labels(run)
    assert not link(run, timeline(run))
    assert tool["data"]["tool_call_id"] == "recorded"
    assert custom == dict(agent_type="nested", agent_family="custom")


def test_tied_prompt_uses_assistant_result_without_caller():
    start, end = event(1, "started"), event(2, "succeeded")
    reply = dict(role="assistant", sequence=2)
    for i, row in enumerate([start, end, reply]):
        row["created_at"] = f"2026-01-02T00:00:0{i}Z"
    run = dict(agent_name="orchestrator", conversation_id="run", schema_version=3,
               runtime_events=[start, end], messages=[reply])
    labels(run)
    assert not link(run, timeline(run))
    assert reply["tool_call_id"] == start["data"]["tool_call_id"]
