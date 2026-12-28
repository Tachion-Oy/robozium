import json
from uuid import uuid4

import pytest

from robozium.analytics.models import ProjectSource
from robozium.analytics.transform.prepare import prepare
from scripts.recovery.models import convert
from scripts.recovery.sources import Source

TIME = "2026-01-02T03:04:05Z"


def model(seq, kind="succeeded", **fields):
    return dict(category="llm", kind=kind, sequence=seq, event_id=f"e{seq}", created_at=TIME,
                data=dict(model="m", endpoint="p", token_input=4, token_output=3, duration_ms=500, call_id=f"c{seq}", **fields))


def message(seq, role, content="", **fields):
    return dict(sequence=seq, role=role, created_at=TIME, message_id=f"m{seq}",
                content=content, **fields)


def source(events, messages, version=5):
    run = dict(agent_name="orchestrator", conversation_id="run", schema_version=version,
               started_at=TIME, status="completed", runtime_events=events, messages=messages)
    return Source(json.dumps(run).encode(), "run.json",
                  ProjectSource(str(uuid4()), "sample", False), "hash")


def filtered():
    return [
        message(1, "user", caller="start_background_agent_librarian"),
        message(3, "error", "JSONDecodeError"),
        message(6, "assistant", '{"action":"stop"}', model="m", endpoint="p", token_input=4, token_output=3),
    ]


def test_recover_filtered_retry_and_progress():
    progress = model(4, "progress")
    progress["data"]["call_id"] = "c5"
    old = source([model(2), progress, model(5)], filtered())
    data, audit = convert(old)
    assert convert(old)[0] == data
    assert audit["estimated_starts"] == ["c2", "c5"]
    run = prepare(data)
    first, second = run.calls
    assert first.created_at == "2026-01-02T03:04:04.500000+00:00"
    assert first.invocation == second.invocation == run.messages[-1].invocation
    assert run.messages[1].invocation == first.invocation
    assert run.messages[-1].action == "stop"


def test_reject_mismatched_metadata():
    rows = filtered()
    rows[-1]["model"] = "other"
    with pytest.raises(ValueError, match="reply"):
        convert(source([model(2), model(5)], rows))


def test_keep_v6_ids_and_reclassify_content_filter():
    tool = dict(category="tool", kind="started", sequence=1, event_id="e1", created_at=TIME,
                data=dict(tool="prompt_llm", tool_call_id="existing"))
    refused = model(2, finish_reason="content_filter", tool_call_id="existing")
    data, audit = convert(source([tool, refused], [], version=6))
    run = prepare(data)
    assert run.calls[0].invocation == "existing"
    assert run.calls[0].status == "failed"
    assert audit["provider_refusals"] == ["c2"]


def test_unrelated_error_does_not_create_a_retry():
    rows = filtered()
    rows[1]["content"] = "user disconnected"
    with pytest.raises(ValueError, match="reply"):
        convert(source([model(2), model(5)], rows))


@pytest.mark.parametrize("kind", ["failed", "cancelled", "interrupted", "timed_out"])
def test_filtered_rejection_followed_by_terminal_prompt_failure(kind):
    terminal = dict(category="tool", kind=kind, sequence=5, event_id="e5",
                    created_at=TIME, data={"tool": "prompt_llm"})
    events = [model(2), model(4, kind), terminal]
    data, audit = convert(source(events, filtered()[:2]))
    run = prepare(data)
    assert audit["estimated_starts"] == ["c2"]
    first, second = run.calls
    assert first.invocation == second.invocation == run.messages[-1].invocation
    assert first.status == "succeeded"
    assert second.status == kind
    assert run.tools[-1].status == kind
