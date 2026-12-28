"""Restore graph roles and connect events from the serial per-agent event pipe."""

import json
import re
from collections import defaultdict, deque
from datetime import datetime
from typing import Final
from uuid import NAMESPACE_URL, uuid5

PROMPT: Final = "prompt_llm"
DEFAULT: Final = frozenset("""
    prompt_llm compactify_messages compactify_messages_when_needed consolidate_memory
    mark_interrupted_runs purge_logs purge_memory purge_snapshots read_parallel_web_search_notes
    sleep sleep_between_runs snapshot_conversations start_background_agent_librarian
    stop_when_watched_agents_inactive
""".split())
PASSIVE: Final = frozenset("""
    confirm_email_deletion confirm_mutation confirm_parallel_web_search continue_file_command
    continue_read_images execute_apply_patch_replace execute_attachment_download
    execute_email_draft execute_email_operation execute_file_command execute_pdf
    execute_pdf_operation execute_read_image execute_reply_draft execute_shell_command
    execute_signature guard_file_command operation_guard present_timesheet
    run_file_command_passive share_note stop_after_finalize
""".split())
ACTIVE: Final = frozenset("""
    apply_patch browse_web cli_tools context_maintenance control_parallel_web_search
    create_email_draft create_reply_draft delete_email_drafts download_email_attachment
    download_web_file email_tools fetch_web_image file_editing filesystem hub_orientation
    hud_file_links inspect_self librarian_orientation list_timesheet_projects maintain_context
    manage_email_drafts manage_spotify manage_timesheet parallel_web_search pdf pdf_tools
    process_pdf prompt_user read_email read_images read_shared_notes read_timesheet
    read_web_page record_timesheet_hours remove_timesheet_day robozium run_file_command
    run_shell_command run_shell_script scrape_web_page search_email search_web set_email_signature
    set_timesheet_month_status spotify start_parallel_web_search startup_context stop
    timesheet update_conversation_analytics web web_research work_with_pdf
""".split())


def labels(run: dict) -> None:
    name = run["agent_name"]
    custom = run.setdefault("metadata", {}).setdefault("custom", {})
    if not custom.get("agent_type") or not custom.get("agent_family"):
        if re.fullmatch(r"web_searcher_[1-9][0-9]*", name):
            kind, family = "subagent", "web_searcher"
        else:
            kind, family = {"orchestrator": "root", "librarian": "background"}[name], name
        custom["agent_type"] = custom.get("agent_type") or kind
        custom["agent_family"] = custom.get("agent_family") or family
    for event in run["runtime_events"]:
        if event["category"] == "tool":
            data = event["data"]
            if data["tool"] == "prompt_agent":
                data["tool"] = PROMPT
            if not data.get("tool_type"):
                data["tool_type"] = role(data["tool"])


def role(name: str) -> str:
    if name in DEFAULT:
        return "default"
    if name in PASSIVE:
        return "passive"
    if name in ACTIVE:
        return "active"
    raise ValueError(f"Unclassified historical tool: {name}")


def timeline(run: dict) -> list[dict]:
    rows = run["runtime_events"] + run["messages"]
    if len({row["sequence"] for row in rows}) < len(rows):
        if run["schema_version"] != 3:
            raise ValueError("Unexpected sequence collision")
        return sorted(rows, key=lambda row: datetime.fromisoformat(row["created_at"]))
    return sorted(rows, key=lambda row: row["sequence"])


def generated(cid: str, kind: str, seed: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"robozium/{cid}/{kind}/{seed}"))


def result_event(cid: str, message: dict, tool: str) -> dict:
    """An auxiliary tool result may be the only recorded evidence of invocation."""
    return dict(
        category="tool", kind="succeeded", created_at=message["created_at"],
        event_id=generated(cid, "result", message["message_id"]),
        data={"tool": tool, "tool_type": role(tool)},
    )


def caller_from_content(message: dict) -> None:
    if message["role"] != "user":
        return
    try:
        body = json.loads(message["content"])
    except ValueError:
        return
    if isinstance(body, dict) and isinstance(body.get("caller"), str):
        message["caller"] = body.pop("caller")
        message["content"] = json.dumps(body, ensure_ascii=False)


def link(run: dict, rows: list[dict]) -> list[str]:
    """Pair serial tool boundaries. Return IDs of messages retained only in the original."""
    if run.get("schema_version") == 6:
        return []
    cid = run["conversation_id"]
    active = last = None
    omitted = []
    filtered = not any(e.get("category") == "tool" and e["kind"] == "started"
                       for e in run["runtime_events"])
    tied = run.get("schema_version") == 3 and len({row["sequence"] for row in rows}) < len(rows)
    results: dict[str, deque[dict]] = defaultdict(deque)
    events, messages = [], []
    for i, row in enumerate(rows):
        row["sequence"] = 2 * i + 2
        if "role" not in row:
            last = None
            events.append(row)
            data = row["data"]
            if row["category"] == "tool":
                if active and (row["kind"] == "started" or active["tool"] != data["tool"]):
                    raise ValueError("Overlapping historical invocations")
                data["tool_call_id"] = (
                    active["tool_call_id"] if active else generated(cid, "tool", row["event_id"])
                )
                active = data if row["kind"] == "started" else None
                last = None if active else data
                if tied and row["kind"] == "succeeded":
                    results[data["tool"]].append(data)
            elif row["category"] == "llm" and data.get("call_id"):
                if active:
                    data["tool_call_id"] = active["tool_call_id"]
                else:
                    terminal = rows[i + 1] if i + 1 < len(rows) else {}
                    if (terminal.get("category") != "tool" or terminal["kind"] != row["kind"]
                            or row["kind"] not in ("failed", "cancelled")):
                        raise ValueError("Unresolved historical model call")
                    data["tool_call_id"] = generated(cid, "tool", terminal["event_id"])
            continue

        if run["schema_version"] < 5:
            caller_from_content(row)
        caller = row.get("caller")
        kind = row.get("message_kind")
        tool = active or last
        last = None
        producer = PROMPT if row["role"] == "assistant" and results.get(PROMPT) else caller
        if tied and producer:
            if not results[producer]:
                raise ValueError("No matching v3 result")
            tool = results[producer].popleft()
        elif caller and (not tool or tool["tool"] != caller):
            tool = None
            if filtered or kind == "auto_loaded_skill" or caller == "prompt_user":
                event = result_event(cid, row, caller)
                event["sequence"] = row["sequence"] - 1
                tool = event["data"]
                tool["tool_call_id"] = generated(cid, "tool", event["event_id"])
                events.append(event)
        if tool and (caller or kind not in ("startup_context", "auto_load_banner")):
            row["tool_call_id"] = tool["tool_call_id"]
        elif row["role"] == "assistant" or (
            row["role"] == "user" and kind not in ("startup_context", "auto_load_banner")
        ):
            omitted.append(row["message_id"])
            continue
        messages.append(row)
    if any(results.values()):
        raise ValueError("Unpaired tool results in v3 timeline")
    run.update(messages=messages, runtime_events=events)
    return omitted
