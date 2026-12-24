"""Registry and public control facade for host runs."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Collection, Mapping
from functools import partial
from pathlib import Path
from uuid import UUID, uuid4

from roboz.agent import Agent
from roboz.deployment import DeployableAgent
from roboz.llm import LLMEndpoint
from roboz.models import Str, StrImage
from roboz.runtime import (
    MessageEvent,
    PersistenceSink,
    RuntimeEvent,
    bind_api_user_io,
    reset_api_user_io,
)
from roboz.runtime.events import EventSink, PipeEvent, RunLifecycleEvent
from roboz.shed.identifiers import LIBRARIAN_AGENT_NAME

from robozium.api.attachments import AttachmentInfo, UploadedFile
from robozium.api.errors import (
    InvalidCapabilitySelection,
    ProjectBusyError,
    ProjectCancellationInProgressError,
)
from robozium.api.projects import Project
from robozium.api.run_control import RunControl
from robozium.api.state import (
    CapabilitySelection,
    ProjectRunItem,
    RunState,
    RunStatus,
    RunView,
)
from robozium.api.user_io import ApiUserIO
from robozium.hub.application import AttachmentSettings

logger = logging.getLogger(__name__)
MESSAGE_HISTORY_LIMIT = 5_000
COMPLETED_TTL_S = 300.0


def _kept_in_chat_log(agent_name: str, detail: MessageEvent | RuntimeEvent) -> bool:
    """Keep every runtime event and omit the Librarian's chat content."""
    return isinstance(detail, RuntimeEvent) or agent_name != LIBRARIAN_AGENT_NAME


def chat_log_sinks(
    logs: Path, agent_name: str, *, project_labels: Mapping[str, str] | None = None,
    on_log: Callable[[str], None] | None = None,
) -> tuple[EventSink, ...]:
    """Return the sink that writes one agent's chat log under the project's logs."""
    persistence = PersistenceSink(
        data_path=logs / agent_name,
        detail_predicate=partial(_kept_in_chat_log, agent_name),
        custom_metadata=project_labels,
    )
    if on_log is None:
        return (persistence,)

    def record(event: PipeEvent) -> None:
        if isinstance(event, RunLifecycleEvent) and event.kind == "started":
            path = persistence.conversations_location
            if path is not None:
                on_log(path.stem)

    return persistence, record


class RunManager:
    def __init__(
        self,
        configure_deployment: Callable[..., DeployableAgent],
        *,
        definition: DeployableAgent,
        hub_name: str,
        default_orchestrator_endpoint: Callable[[], LLMEndpoint],
        on_logs_closed: Callable[[Project, frozenset[str]], None] | None = None,
        message_history_limit: int | None = None,
        completed_ttl_s: float | None = None,
        attachment_settings: AttachmentSettings = AttachmentSettings(),
    ) -> None:
        if not hub_name.strip():
            raise ValueError("hub_name must be non-empty")
        self._on_logs_closed = on_logs_closed
        self._history_limit = (
            MESSAGE_HISTORY_LIMIT
            if message_history_limit is None
            else message_history_limit
        )
        self._ttl = COMPLETED_TTL_S if completed_ttl_s is None else completed_ttl_s
        if self._history_limit < 1:
            raise ValueError("message_history_limit must be >= 1")
        if self._ttl < 0:
            raise ValueError("completed_ttl_s must be >= 0")
        self._default_endpoint = default_orchestrator_endpoint
        self._hub_name = hub_name
        self._lock = threading.RLock()
        self._runs: dict[str, RunControl] = {}
        self._closed = False
        self._configure_deployment = configure_deployment
        self._definition = definition
        self._attachment_settings = attachment_settings

    def _control(self, run_id: str) -> RunControl:
        with self._lock:
            try:
                return self._runs[run_id]
            except KeyError:
                raise KeyError(f"unknown run_id: {run_id}") from None

    def create(
        self,
        project: Project,
        *,
        capabilities: CapabilitySelection | None = None,
        background_sync_active: bool = False,
    ) -> str:
        """Register a run with the supplied choices, or reuse a compatible active run."""
        if not project.slug.strip():
            raise ValueError("project slug must be non-empty")
        with self._lock:
            if self._closed:
                raise ProjectBusyError("application is shutting down")
            if self.project_is_cancelling(
                project.slug, background_sync_active=background_sync_active
            ):
                raise ProjectCancellationInProgressError(
                    f"cancellation is still in progress for project '{project.slug}'"
                )
            selected = self._validate_capabilities(capabilities)
            existing = self._reusable_run(
                project.slug, selected if capabilities is not None else None
            )
            if existing is not None:
                return existing
            if background_sync_active or self.project_is_busy(project.slug):
                raise ProjectBusyError(
                    f"background synchronization is still running for project '{project.slug}'"
                )
            run_id = str(uuid4())
            self._runs[run_id] = RunControl(
                project,
                self._default_endpoint(),
                history_limit=self._history_limit,
                on_logs_closed=self._on_logs_closed,
                capabilities=selected,
                run_id=run_id,
                attachment_settings=self._attachment_settings,
            )
            return run_id

    def _validate_capabilities(
        self, capabilities: CapabilitySelection | None
    ) -> CapabilitySelection:
        try:
            self._definition.set_capability_selection(capabilities)
            return self._definition.resolve_capabilities()
        except (TypeError, ValueError) as exc:
            raise InvalidCapabilitySelection(str(exc)) from exc

    def _reusable_run(
        self, slug: str, capabilities: CapabilitySelection | None
    ) -> str | None:
        """Check active-run compatibility while the caller holds the registry lock."""
        for run_id, control in self._runs.items():
            if control.project.slug != slug or control.status.is_terminal:
                continue
            if capabilities is not None and capabilities != control.capabilities:
                raise ProjectBusyError("The active run has different capabilities")
            return run_id
        return None

    def start_run(self, run_id: str) -> bool:
        """Resolve a run and coordinate its launch with deletion and shutdown.

        Return True only for a new worker launch; repeated starts are no-ops.
        """
        with self._lock:
            if self._closed:
                return False
            control = self._control(run_id)
            return control.launch_worker(
                partial(
                    self._run_agent,
                    run_id,
                    control,
                    configure=self._configure_deployment,
                ),
                thread_name=f"{self._hub_name}-run-{run_id[:8]}",
            )

    @staticmethod
    def _build_agents(
        control: RunControl, configure: Callable[..., DeployableAgent]
    ) -> tuple[DeployableAgent, tuple[Agent, tuple[Agent, ...]]]:
        """Build the run's agents with its capabilities, model route, and event sinks."""
        definition = configure(
            control.project.sandbox,
            control.project.slug,
            endpoint_getter=control.endpoint,
            downloads_dir=control.downloads_dir,
        )
        definition.set_capability_selection(control.capabilities)
        project = control.project
        labels = {"project_name": project.slug}
        if project.root.is_dir():
            labels["project_id"] = project.ensure_id()
        return definition, definition.build(
            event_sinks=(control.dispatch,),
            event_sink_factory=partial(
                chat_log_sinks, project.logs, project_labels=labels, on_log=control.record_log
            ),
        )

    @staticmethod
    def _run_agent(
        run_id: str,
        control: RunControl,
        *,
        configure: Callable[..., DeployableAgent],
    ) -> None:
        """Worker body: bind API context, construct and invoke the agent.

        Report outcomes through the control without accessing manager state.
        """
        token = bind_api_user_io(ApiUserIO(control))
        try:
            if control.cancel_requested:
                control.finish(RunStatus.CANCELLED)
                return
            deployable_agent, agents = RunManager._build_agents(control, configure)
            if control.attach(deployable_agent, agents):
                agents[0].invoke()
            control.finish(RunStatus.COMPLETED)
        except KeyboardInterrupt:
            control.finish(RunStatus.CANCELLED)
        except Exception as exc:
            if not control.cancel_requested:
                logger.exception("Hub run failed: run=%s", run_id)
            control.finish(RunStatus.FAILED, error=str(exc))
        finally:
            reset_api_user_io(token)

    def get_run(self, run_id: str) -> RunState | None:
        with self._lock:
            control = self._runs.get(run_id)
        return control.snapshot() if control is not None else None

    def get_orchestrator_model_id(self, run_id: str) -> str:
        return self._control(run_id).model_id

    def replace_orchestrator_endpoint(self, run_id: str, endpoint: LLMEndpoint) -> None:
        self._control(run_id).replace_endpoint(endpoint)

    def replace_capabilities(self, run_id: str, selection: CapabilitySelection) -> None:
        self._control(run_id).replace_capabilities(selection)

    def run_view(self, run_id: str) -> RunView | None:
        raw = self.get_run(run_id)
        if raw is None:
            return None
        return {
            "project": raw["project"],
            "capabilities": raw["capabilities"],
            "context_tokens": raw["context_tokens"],
            "max_context_tokens": raw["max_context_tokens"],
            "status": raw["status"],
            "current_agent_name": raw["current_agent_name"],
            "parent_agent_name": raw["parent_agent_name"],
            "message_trace": raw["message_trace"],
            "current_prompt_id": raw["current_prompt_id"],
            "current_prompt": raw["current_prompt"],
            "error": raw["error"],
        }

    def list_project_runs(
        self, *, active_background_sync_projects: Collection[str] = ()
    ) -> list[ProjectRunItem]:
        with self._lock:
            out: list[ProjectRunItem] = []
            for run_id, control in list(self._runs.items()):
                if (
                    control.expired(self._ttl)
                    and control.project.slug not in active_background_sync_projects
                    and not control.is_busy()
                ):
                    del self._runs[run_id]
                    continue
                out.append(control.summary(run_id))
            return out

    def project_is_cancelling(
        self, slug: str, *, background_sync_active: bool = False
    ) -> bool:
        with self._lock:
            return any(
                control.is_cancelling(background_active=background_sync_active)
                for control in self._runs.values()
                if control.project.slug == slug
            )

    def cancel_runs_for_project(self, slug: str) -> bool:
        """Ask each registered run for this project to cancel all its work."""
        with self._lock:
            controls = [
                control
                for control in self._runs.values()
                if control.project.slug == slug
            ]
        for control in controls:
            control.cancel(background=True)
        return True

    def subscribe_event_listener(
        self,
        run_id: str,
        event_listener: EventSink,
        on_complete: Callable[[], None] | None = None,
    ) -> None:
        self._control(run_id).subscribe(event_listener, on_complete)

    def unsubscribe_event_listener(
        self, run_id: str, event_listener: EventSink
    ) -> None:
        with self._lock:
            control = self._runs.get(run_id)
        if control is not None:
            control.unsubscribe(event_listener)

    def submit_reply(
        self, run_id: str, prompt_id: str | None, content: Str | StrImage
    ) -> None:
        self._control(run_id).submit_reply(prompt_id, content)

    def stage_attachment(
        self, run_id: str, prompt_id: str | None, name: str, data: bytes,
        upload_id: UUID | None = None,
    ) -> AttachmentInfo:
        control = self._control(run_id)
        control.check_upload(prompt_id)
        file = UploadedFile.validate(name, data, self._attachment_settings)
        return control.stage_attachment(prompt_id, file, upload_id)

    def pending_attachments(self, run_id: str) -> list[AttachmentInfo]:
        return self._control(run_id).pending_attachments()

    def delete_attachments(self, run_id: str, attachment_id: str | None = None) -> None:
        self._control(run_id).delete_attachments(attachment_id)

    def cancel(self, run_id: str) -> bool:
        return self._control(run_id).cancel()

    def interrupt(self, run_id: str) -> bool:
        return self._control(run_id).interrupt()

    def project_is_busy(self, slug: str, *, background_only: bool = False) -> bool:
        with self._lock:
            return any(
                control.is_busy(background_only=background_only)
                for control in self._runs.values()
                if control.project.slug == slug
            )

    def forget_project_runs(self, slug: str) -> None:
        with self._lock:
            if self.project_is_busy(slug):
                raise ProjectBusyError("project still has active work")
            for run_id in [
                rid
                for rid, control in self._runs.items()
                if control.project.slug == slug
            ]:
                del self._runs[run_id]

    def retire_project(self, slug: str, action: Callable[[], None]) -> None:
        """Delete or move an idle project's folder, then forget the runs that used it.

        Registry start/create operations stay outside the transaction.
        """
        with self._lock:
            if self.project_is_busy(slug):
                raise ProjectBusyError("project has an active run; cancel it first")
            action()
            self.forget_project_runs(slug)

    def shutdown(self, timeout_s: float = 10.0) -> bool:
        with self._lock:
            self._closed = True
            controls = tuple(self._runs.values())
        deadline = time.monotonic() + timeout_s
        for control in controls:
            control.cancel(background=True)
        drained = [control.join(deadline) for control in controls]
        if not all(drained):
            logger.error("Run shutdown timed out; some workers are still active")
        return all(drained)
