"""Count one model call across its start, progress, retries and final outcome."""

from collections import defaultdict
from collections.abc import Iterator, Set
from typing import NamedTuple

from ..models import Conversation, Event, InvalidConversation, append_call_event


class ModelCall(NamedTuple):
    call_id: str
    invocation: str
    endpoint: str
    model: str
    sequence: int
    created_at: str
    status: str
    retries: int
    token_input: int | None
    token_output: int | None
    reasoning_tokens: int | None
    duration_ms: int | None
    first_content_ms: int | None
    last_content_ms: int | None
    finish_reason: str | None
    error_type: str | None


def calls_for(run: Conversation, tool_ids: Set[str]) -> Iterator[ModelCall]:
    calls: dict[str, list[Event]] = defaultdict(list)
    for event in run.runtime_events:
        if event.category != "llm" or event.is_model_notice:
            continue
        call_id = event.data.call_id
        if call_id is None:
            raise InvalidConversation("model event missing call_id")
        append_call_event(calls[call_id], event)

    for call_id, events in calls.items():
        first, last = events[0], events[-1]
        invocation, endpoint, model = first.data.tool_call_id, first.data.endpoint, first.data.model
        if invocation is None or invocation not in tool_ids:
            raise InvalidConversation("model call has a missing or unresolved tool_call_id")
        if endpoint is None or model is None:
            raise InvalidConversation("model call missing endpoint or model")
        if any(
            (e.data.tool_call_id, e.data.endpoint, e.data.model) != (invocation, endpoint, model)
            for e in events
        ):
            raise InvalidConversation("inconsistent tool_call_id, endpoint or model for one call_id")
        data = last.data
        yield ModelCall(
            call_id, invocation, endpoint, model, first.sequence, first.created_at,
            last.outcome, sum(event.kind == "retrying" for event in events),
            data.token_input, data.token_output, data.reasoning_tokens,
            data.duration_ms, data.first_content_ms, data.last_content_ms,
            data.finish_reason, data.error_type,
        )
