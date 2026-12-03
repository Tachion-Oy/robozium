"""HTTP request and response models."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool
from roboz.deployment import SkillLoading
from roboz.models import MessageKind

from robozium.api.projects import ProjectStatus
from robozium.api.state import RunStatus
from robozium.hub import environment as env


class ProjectSummary(BaseModel):
    slug: str
    status: ProjectStatus
    run_id: str | None
    created_at: float | None


class CreateBody(BaseModel):
    project: str
    capabilities: dict[str, StrictBool | SkillLoading] | None = None


class CapabilityView(BaseModel, from_attributes=True):
    name: str
    kind: Literal["tool", "skill"]
    selectable: bool
    loading: SkillLoading | None = None


class ProjectCreateBody(BaseModel):
    name: str


class ProjectRenameBody(BaseModel):
    name: str


class ModelSelectBody(BaseModel):
    model_id: str
    run_id: str | None = None


class AvailableModelView(BaseModel):
    model_id: str
    label: str
    accepts_images: bool
    input_price_per_million_tokens: float
    output_price_per_million_tokens: float


class ModelSelectionView(BaseModel):
    models: list[AvailableModelView]
    selected_model_id: str


class CredentialStatus(BaseModel):
    available: bool
    locked: bool
    removable: bool
    setup_required: bool
    restart_required: bool


class EnvironmentEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    value: str | None = Field(default=None, repr=False)
    secret: bool = False


class EnvironmentEntryView(EnvironmentEntry):
    configured: bool = True
    overridden: bool = False


class EnvironmentSuggestion(BaseModel):
    name: str
    value: str
    secret: bool
    source: str
    # The folder the example file is in: in an import, the skill or tool.
    folder: str
    # The value came from a tool during this session; it replaces a saved one.
    from_tool: bool = False


class EnvironmentImport(BaseModel):
    name: str
    capabilities: list[CapabilityView]
    variables: list[str]
    active: bool = False
    # Why the folder did not load at startup; it is skipped until removed.
    error: str | None = None


class EnvironmentView(BaseModel):
    revision: str
    editable: bool
    entries: list[EnvironmentEntryView]
    overrides: list[str]
    requires_password: bool
    suggestions: list[EnvironmentSuggestion]
    example_errors: list[str]
    imports: list[EnvironmentImport]


class EnvironmentEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str
    entries: list[EnvironmentEntry]
    password: str | None = Field(
        default=None, max_length=env.MAX_PASSWORD_CHARS, repr=False
    )


class EnvironmentSaveResult(BaseModel):
    status: Literal["saved"] = "saved"


class EnvironmentFileResult(BaseModel):
    status: Literal["replaced"] = "replaced"
    # True when first-start setup loaded the keys at once; otherwise restart.
    loaded: bool


class EnvironmentImportResult(BaseModel):
    imported: EnvironmentImport
    suggestions: list[EnvironmentSuggestion]


class ReplyBody(BaseModel):
    prompt_id: str | None = Field(
        None,
        description="Optional; if omitted, the current active prompt for the run is used.",
    )
    content: str


class RunViewTruncationRule(BaseModel):
    threshold: int
    severity: int


class RunViewMessagePayload(BaseModel):
    role: str
    content: str
    truncation: RunViewTruncationRule | list[RunViewTruncationRule]
    message_kind: MessageKind | None = None
    caller: str | None = None


class RunViewMessageEntry(BaseModel):
    type: Literal["message"]
    sequence: int
    payload: RunViewMessagePayload
    message_id: str | None = None


class RunViewLifecyclePayload(BaseModel):
    kind: str
    agent_name: str
    sequence: int
    parent_agent_name: str | None = None
    status: str | None = None
    api_name: str | None = None
    model_name: str | None = None
    max_context_tokens: int | None = None
    temperature: float | None = None
    output_format: str | None = None


class RunViewLifecycleEntry(BaseModel):
    type: Literal["run_lifecycle"]
    payload: RunViewLifecyclePayload


class RunViewScriptOutputPayload(BaseModel):
    content: str
    caller: str | None = None


class RunViewScriptOutputEntry(BaseModel):
    type: Literal["script_output"]
    sequence: int
    payload: RunViewScriptOutputPayload


class RunViewRuntimeEventPayload(BaseModel):
    category: str
    kind: str
    level: Literal["debug", "info", "warning", "error"]
    message: str
    agent_name: str
    data: dict[str, Any] | None = None


class RunViewRuntimeEventEntry(BaseModel):
    type: Literal["runtime_event"]
    sequence: int
    payload: RunViewRuntimeEventPayload


TraceEntry = Annotated[
    RunViewMessageEntry
    | RunViewLifecycleEntry
    | RunViewScriptOutputEntry
    | RunViewRuntimeEventEntry,
    Field(discriminator="type"),
]


class RunView(BaseModel):
    capabilities: dict[str, bool | SkillLoading]
    project: str
    status: RunStatus
    current_agent_name: str | None
    parent_agent_name: str | None
    message_trace: list[TraceEntry]
    current_prompt_id: str | None
    current_prompt: str | None
    error: str | None


__all__ = [
    "AvailableModelView",
    "CreateBody",
    "CapabilityView",
    "ModelSelectBody",
    "ModelSelectionView",
    "ProjectCreateBody",
    "ProjectRenameBody",
    "ProjectSummary",
    "ReplyBody",
    "RunView",
    "RunViewLifecycleEntry",
    "RunViewLifecyclePayload",
    "RunViewMessageEntry",
    "RunViewMessagePayload",
    "RunViewRuntimeEventEntry",
    "RunViewRuntimeEventPayload",
    "RunViewScriptOutputEntry",
    "RunViewScriptOutputPayload",
    "TraceEntry",
]
