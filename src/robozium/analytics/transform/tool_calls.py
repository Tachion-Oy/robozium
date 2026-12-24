"""Record each invocation under the ID supplied by the executing tool."""

from collections import defaultdict
from collections.abc import Iterator
from typing import NamedTuple

from roboz.models import ToolType

from ..models import Conversation, Event, InvalidConversation, append_call_event


class ToolCall(NamedTuple):
    event_id: str
    invocation: str
    name: str
    tool_type: ToolType
    sequence: int
    created_at: str
    status: str
    duration_ms: int | None
    error_type: str | None
    input_outcome: str | None


def tools_for(run: Conversation) -> Iterator[ToolCall]:
    tools: dict[str, list[Event]] = defaultdict(list)
    for event in run.runtime_events:
        if event.category != "tool":
            continue
        invocation = event.data.tool_call_id
        if invocation is None:
            raise InvalidConversation("tool event missing tool_call_id")
        append_call_event(tools[invocation], event)

    for invocation, events in tools.items():
        first, last = events[0], events[-1]
        name, tool_type = first.data.tool, first.data.tool_type
        if name is None or tool_type is None:
            raise InvalidConversation("tool event missing tool name or tool_type")
        if any((e.data.tool, e.data.tool_type) != (name, tool_type) for e in events):
            raise InvalidConversation("inconsistent tool name or tool_type for one tool_call_id")
        yield ToolCall(
            first.event_id, invocation, name, tool_type, first.sequence, first.created_at,
            last.outcome, last.data.duration_ms, last.data.error_type,
            last.data.input_outcome if last.kind == "succeeded" else None,
        )
