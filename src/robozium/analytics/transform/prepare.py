"""Validate one log and prepare its facts without assigning database identities."""

from dataclasses import dataclass

from pydantic import ValidationError
from roboz.models import AgentType

from ..models import Conversation, InvalidConversation
from .llm_calls import ModelCall, calls_for
from .messages import MessageFact, messages_for
from .tool_calls import ToolCall, tools_for


@dataclass(frozen=True)
class PreparedConversation:
    conversation_id: str
    agent: tuple[str, AgentType, str]
    tools: tuple[ToolCall, ...]
    messages: tuple[MessageFact, ...]
    calls: tuple[ModelCall, ...]


def prepare(content: bytes) -> PreparedConversation:
    try:
        run = Conversation.model_validate_json(content)
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        field = ".".join(map(str, issue["loc"]))
        raise InvalidConversation(f"invalid {field} ({issue['type']})") from error
    labels = run.metadata.custom
    if labels.agent_type is None or labels.agent_family is None:
        raise InvalidConversation("missing agent_type or agent_family")
    run.runtime_events.sort(key=lambda event: event.sequence)
    tools = tuple(tools_for(run))
    outcomes = {tool.invocation: tool.input_outcome for tool in tools}
    return PreparedConversation(
        run.conversation_id,
        (run.agent_name, labels.agent_type, labels.agent_family),
        tools,
        tuple(messages_for(run, outcomes)),
        tuple(calls_for(run, outcomes.keys())),
    )
