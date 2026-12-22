"""Archive headers and the persisted fields used by conversation analytics."""

from dataclasses import dataclass, field
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field
from roboz.models import AgentType, ToolType
from roboz.runtime.persistence import RunStatus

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
    schema_version: Literal[6]
    conversation_id: Identifier
    agent_name: Identifier
    started_at: str
    ended_at: str | None = None
    status: RunStatus


class MessageRow(BaseModel):
    message_id: str
    sequence: int
    created_at: str
    role: str
    content: str
    caller: str | None = None
    message_kind: str | None = None
    tool_call_id: str | None = None


class RuntimeEventData(BaseModel):
    input_outcome: str | None = None
    tool: str | None = None
    tool_type: ToolType | None = None
    tool_call_id: str | None = None
    call_id: str | None = None
    endpoint: str | None = None
    model: str | None = None
    token_input: int | None = None
    token_output: int | None = None
    reasoning_tokens: int | None = None
    duration_ms: int | None = None
    finish_reason: str | None = None
    error_type: str | None = None


class Event(BaseModel):
    event_id: str
    sequence: int
    created_at: str
    category: str
    kind: str
    data: RuntimeEventData = Field(default_factory=RuntimeEventData)

    @property
    def outcome(self) -> str:
        if self.kind in ("started", "progress", "retrying"):
            return "incomplete"
        return self.kind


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


@dataclass(frozen=True)
class Document:
    project: ProjectSource
    source_path: str
    content: bytes
    sha256: str
    header: Header | None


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
