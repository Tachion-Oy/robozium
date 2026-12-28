"""Convert legacy model lifecycles into the current analytics input format."""

import json
from datetime import datetime, timedelta
from typing import Final

from robozium.analytics.models import LOG_VERSION

from .invocations import PROMPT, generated, labels, link, result_event, timeline
from .sources import Source

REPLY_FIELDS: Final = ("model", "endpoint", "token_input", "token_output")
REPAIRS: Final = ("JSONDecodeError", "ValidationError", "NonexistentTool")


def start_event(cid: str, end: dict) -> dict:
    data = end["data"]
    start = datetime.fromisoformat(end["created_at"]) - timedelta(milliseconds=data["duration_ms"])
    return dict(
        event_id=generated(cid, "request", data["call_id"]),
        category="llm", kind="started", created_at=start.isoformat(),
        data={field: data[field] for field in ("call_id", "endpoint", "model")},
    )


def restore_prompts(run: dict, rows: list[dict], estimates: list[str]) -> list[dict]:
    """Recover the v5 interval where starts and successful tool events were filtered out."""
    cid = run["conversation_id"]
    successes = {
        row["data"]["call_id"]: row for row in rows
        if row.get("category") == "llm" and row["kind"] == "succeeded"
    }
    if not successes:
        return rows
    if run["agent_name"] != "orchestrator":
        raise ValueError("Unexpected filtered agent")
    restored: list[dict] = []
    attempt = None
    repair = None
    for i, row in enumerate(rows):
        if (repair is not None and row.get("category") == "tool"
                and row["data"]["tool"] == PROMPT
                and row["kind"] in ("failed", "cancelled", "interrupted", "timed_out")):
            attempt = repair = None
        if row.get("category") != "llm" or row["data"].get("call_id") not in successes:
            restored.append(row)
            continue
        call = row["data"]["call_id"]
        end = successes[call]
        if attempt != call:
            start = start_event(cid, end)
            previous = rows[i - 1] if i else {}
            if attempt is None:
                if previous.get("caller") != "start_background_agent_librarian":
                    raise ValueError("Unverified prompt boundary")
                restored.append(dict(
                    event_id=generated(cid, "prompt", call), category="tool", kind="started",
                    created_at=start["created_at"], data={"tool": PROMPT, "tool_type": "default"},
                ))
            elif previous is not repair or any(
                end["data"][k] != successes[attempt]["data"][k] for k in ("model", "endpoint")
            ):
                raise ValueError("Unverified prompt retry")
            repair = None
            restored.append(start)
            estimates.append(call)
            attempt = call

        restored.append(row)
        if row is not end:
            continue
        reply = rows[i + 1] if i + 1 < len(rows) else {}
        if reply.get("role") == "error" and any(k in reply["content"] for k in REPAIRS):
            repair = reply
            continue
        if (reply.get("role") != "assistant" or not json.loads(reply["content"]).get("action")
                or any(reply.get(k) is None or reply[k] != end["data"].get(k) for k in REPLY_FIELDS)):
            raise ValueError("Unverified prompt reply")
        restored.append(result_event(cid, reply, PROMPT))
        attempt = None
    if attempt is not None:
        raise ValueError("Incomplete prompt recovery")
    return restored


def convert(source: Source) -> tuple[bytes, dict]:
    run = json.loads(source.content)
    version = run["schema_version"]
    labels(run)
    custom = run["metadata"]["custom"]
    if custom.get("project_id") not in (None, source.project.project_id):
        raise ValueError("Unexpected project identity")
    custom["project_id"] = source.project.project_id
    estimates: list[str] = []
    omitted: list[str] = []
    if version < LOG_VERSION:
        rows = timeline(run)
        if version == 5 and not any(
            e["category"] == "tool" and e["kind"] == "started" for e in run["runtime_events"]
        ):
            rows = restore_prompts(run, rows, estimates)
        omitted = link(run, rows)

    refusals = []
    for event in run["runtime_events"]:
        if event["category"] != "llm" or event["kind"] != "succeeded":
            continue
        data = event["data"]
        if data.get("finish_reason") == "content_filter":
            event["kind"] = "failed"
            data.update(error_kind="content_filter", error_type="LLMContentFilteredError")
            refusals.append(data["call_id"])
    run["schema_version"] = LOG_VERSION
    audit = dict(
        conversation_id=run["conversation_id"], original_sha256=source.digest,
        version=version, estimated_starts=estimates, provider_refusals=refusals,
        original_only_messages=omitted,
    )
    return json.dumps(run, ensure_ascii=False).encode(), audit
