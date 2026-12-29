"""Archive headers and the persisted fields used by conversation analytics."""

from dataclasses import dataclass, field
from os import stat_result
from typing import Annotated, Final, Literal, NamedTuple, get_args
from uuid import UUID

from pydantic import BaseModel, Field
from roboz.models import AgentType, MessageKind, Role, ToolType
from roboz.runtime.observability import (
    FailureKind,
    LifecycleKind,
    RuntimeEventCategory,
    RuntimeEventKind,
)
from roboz.runtime.persistence import RunStatus

LogVersion = Literal[6]
LOG_VERSION: Final[LogVersion]
LOG_VERSION, = get_args(LogVersion)

type Identifier = Annotated[str, Field(pattern=r"\S")]


class InvalidConversation(ValueError):
    """A relationship in an archived conversation cannot be represented faithfully."""


class RunLabels(BaseModel):
    project_id: UUID | None = None
    project_name: str | None = None
    agent_type: AgentType | None = None
    agent_family: Identifier | None = None


class RunMetadata(BaseModel):
    custom: RunLabels = Field(default_factory=RunLabels)


class Header(BaseModel):
    metadata: RunMetadata = Field(default_factory=RunMetadata)
    schema_version: LogVersion
    conversation_id: Identifier
    agent_name: Identifier
    started_at: str
    ended_at: str | None = None
    status: RunStatus


class MessageRow(BaseModel):
    message_id: Identifier
    sequence: int
    created_at: str
    role: Role
    content: str
    caller: str | None = None
    message_kind: MessageKind | None = None
    tool_call_id: Identifier | None = None


class RuntimeEventData(BaseModel):
    input_outcome: str | None = None
    tool: Identifier | None = None
    tool_type: ToolType | None = None
    tool_call_id: Identifier | None = None
    call_id: Identifier | None = None
    endpoint: Identifier | None = None
    model: Identifier | None = None
    token_input: int | None = None
    token_output: int | None = None
    reasoning_tokens: int | None = None
    duration_ms: int | None = None
    first_content_ms: int | None = None
    last_content_ms: int | None = None
    finish_reason: str | None = None
    error_type: str | None = None


class Event(BaseModel):
    event_id: Identifier
    sequence: int
    created_at: str
    category: RuntimeEventCategory
    kind: RuntimeEventKind
    data: RuntimeEventData = Field(default_factory=RuntimeEventData)

    @property
    def is_model_notice(self) -> bool:
        """Image omissions and provider failure notices do not represent calls."""
        return self.category == "llm" and (
            self.kind == "images_omitted"
            or (self.kind == "failed" and self.data.model_fields_set <= {"tool_call_id"})
        )

    @property
    def is_terminal(self) -> bool:
        return self.kind == LifecycleKind.SUCCEEDED or isinstance(self.kind, FailureKind)

    @property
    def outcome(self) -> str:
        return self.kind if self.is_terminal else "incomplete"


def append_call_event(events: list[Event], event: Event) -> None:
    if events and event.kind == "started":
        raise InvalidConversation(f"reused {event.category} call ID: repeated start")
    if events and events[-1].is_terminal:
        raise InvalidConversation(f"reused {event.category} call ID: event after completion")
    events.append(event)


class Conversation(Header):
    messages: list[MessageRow] = Field(default_factory=list)
    runtime_events: list[Event] = Field(default_factory=list)


@dataclass(frozen=True)
class Totals:
    conversations: int
    messages: int
    tool_calls: int
    llm_calls: int


@dataclass(frozen=True)
class ProjectSource:
    project_id: str
    name: str
    archived: bool


class Version(NamedTuple):
    digest: str
    provisional: bool


@dataclass(frozen=True)
class Document:
    project: ProjectSource
    source_path: str
    content: bytes
    sha256: str
    header: Header | None
    active: bool
    info: stat_result

    @property
    def interrupted(self) -> bool:
        return self.header is not None and self.header.status == RunStatus.RUNNING and not self.active


@dataclass
class Ingestion:
    projects: int = 0
    imported: int = 0
    unchanged: int = 0
    skipped_active: int = 0
    interrupted: int = 0
    errors: int = 0
    issues: list[str] = field(default_factory=list)

    def report(self, source: str, reason: str) -> None:
        self.errors += 1
        if len(self.issues) < 5:
            self.issues.append(f"{source}: {reason}")
