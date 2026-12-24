"""Validate logs and prepare changes without assigning database identities."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError
from roboz.models import AgentType

from ..models import Conversation, Document, Ingestion, InvalidConversation, Version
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


@dataclass(frozen=True)
class ConversationChange:
    document: Document
    previous_digest: str | None
    facts: PreparedConversation | None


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


def prepare_changes(
    documents: Iterable[tuple[Document, Version | None]], report: Ingestion, project_only: bool
) -> Iterator[ConversationChange]:
    """Preserve unreadable finished logs as raw bytes but never replace valid data with them."""
    for doc, version in documents:
        header = doc.header
        if header is None:
            if version or doc.active:
                report.report(doc.source_path, "invalid conversation header")
            else:
                yield ConversationChange(doc, None, None)
            continue
        label = header.metadata.custom.project_id
        if header.conversation_id != Path(doc.source_path).stem or (
            label and str(label) != doc.project.project_id
        ):
            report.report(doc.source_path, "conversation or project identity mismatch")
            continue
        if doc.active and header.status != "running":
            report.skipped_active += 1
            if version:
                report.report(doc.source_path, "unstable replacement")
            continue
        try:
            facts = prepare(doc.content)
        except InvalidConversation as error:
            if project_only or version:
                report.report(doc.source_path, str(error))
            if version or doc.active:
                continue
            facts = None
        yield ConversationChange(doc, version.digest if version else None, facts)
