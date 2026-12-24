"""Lifecycle and interaction ownership for one host run."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from collections.abc import Callable
from contextvars import copy_context
from pathlib import Path
from types import MappingProxyType
from uuid import UUID, uuid4

from roboz.agent import Agent
from roboz.deployment import DeployableAgent
from roboz.llm import LLMEndpoint, estimate_conversation_tokens
from roboz.models import Str, StrImage
from roboz.runtime.events import EventSink, MessageEvent, PipeEvent, RunLifecycleEvent
from roboz.runtime.pipe import EventPipe

from robozium.api.attachments import AttachmentInfo, RunAttachments, UploadedFile
from robozium.api.errors import (
    CapabilityChangeRefusedError,
    InvalidCapabilitySelection,
    ModelSwitchRefusedError,
)
from robozium.api.projects import Project
from robozium.api.run_events import RunEvents
from robozium.api.state import CapabilitySelection, ProjectRunItem, RunState, RunStatus
from robozium.api.wait_registry import RunCancelled, WaitRegistry
from robozium.hub.application import AttachmentSettings

logger = logging.getLogger(__name__)


_SWITCH_FILL_LIMIT = 0.85


def _thousands(tokens: int) -> str:
    """Token counts as the context status shows them, such as 245k."""
    return f"{round(tokens / 1000)}k"


class RunControl:
    """Serialize control transitions; collaborators receive operations and snapshots."""

    def __init__(
        self,
        project: Project,
        endpoint: LLMEndpoint,
        *,
        history_limit: int,
        on_logs_closed: Callable[[Project, frozenset[str]], None] | None = None,
        capabilities: CapabilitySelection | None = None,
        run_id: str | None = None,
        attachment_settings: AttachmentSettings = AttachmentSettings(),
    ) -> None:
        self._project = project
        self._on_logs_closed = on_logs_closed
        self._log_ids: set[str] = set()
        self._capabilities: CapabilitySelection = MappingProxyType(
            dict(capabilities or {})
        )
        self._events = RunEvents(message_history_limit=history_limit)
        self._registry = WaitRegistry()
        self._lock = threading.RLock()
        self._endpoint = endpoint
        self._status = RunStatus.QUEUED
        self._created_at = time.time()
        self._completed_at: float | None = None
        self._cancel_requested = False
        self._cancel_background = False
        self._thread: threading.Thread | None = None
        self._pipe: EventPipe | None = None
        self._agent: Agent | None = None
        self._deployable_agent: DeployableAgent | None = None
        self._agents_running = 0
        self._conversation_tokens: int | None = None
        self._background_pipes: tuple[EventPipe, ...] = ()
        self._background_threads: set[threading.Thread] = set()
        self._prompt_id: str | None = None
        self._prompt: str | None = None
        self._error: str | None = None
        self._can_interrupt = False
        self._agent_status: RunStatus | None = None
        self._prompt_accepts_images = False
        self._attachments = RunAttachments(
            project.attachments_dir, project.sandbox.resolved_root, run_id or str(uuid4()),
            attachment_settings,
        )
        self._upload_results: dict[UUID, AttachmentInfo] = {}
        self._cleanup_thread: threading.Thread | None = None

    @property
    def capabilities(self) -> CapabilitySelection:
        return self._capabilities

    @property
    def project(self) -> Project:
        return self._project

    @property
    def downloads_dir(self) -> Path:
        """This run's temporary folder: pasted files land here, and so do downloads."""
        return self._attachments.path

    @property
    def model_id(self) -> str:
        with self._lock:
            return self._endpoint.dependency_id

    def endpoint(self) -> LLMEndpoint:
        with self._lock:
            return self._endpoint

    def replace_endpoint(self, endpoint: LLMEndpoint) -> None:
        """Switch the root agent's model, unless that cannot work now.

        The selector changes the root's model only. While the root has delegated
        to another agent, that agent answers with its own model, so a switch
        would show a model that is not the one working. Otherwise the root's
        conversation has to fit the new model's window; its size is what the
        provider counted for the last model call, unknown before the first.
        """
        with self._lock:
            if self._agents_running > 1:
                raise ModelSwitchRefusedError(
                    "A specialist is working with its own model. Switch the "
                    "model when it has finished."
                )
            tokens = self._conversation_tokens
            window = endpoint.max_context_tokens
            room = int(window * _SWITCH_FILL_LIMIT)
            if tokens is not None and tokens > room:
                raise ModelSwitchRefusedError(
                    f"The conversation is about {_thousands(tokens)} tokens. "
                    f"{endpoint.model_name} has room for {_thousands(room)} "
                    f"(its {_thousands(window)} window less a margin). Choose a "
                    "model with a larger window, or start a new run."
                )
            self._endpoint = endpoint

    def replace_capabilities(self, selection: CapabilitySelection) -> None:
        """Switch the root agent's selectable tools and skills on or off."""
        with self._lock:
            if (
                self._agent is None
                or self._deployable_agent is None
                or self._status.is_terminal
            ):
                raise CapabilityChangeRefusedError(
                    "This run is not running. Launch the project to change its "
                    "tools and skills."
                )
            try:
                self._deployable_agent.queue_capability_selection(self._agent, selection)
            except (TypeError, ValueError) as exc:
                raise InvalidCapabilitySelection(str(exc)) from exc
            self._capabilities = MappingProxyType(
                self._deployable_agent.resolve_capabilities()
            )

    @property
    def status(self) -> RunStatus:
        with self._lock:
            return self._status

    @property
    def cancel_requested(self) -> bool:
        with self._lock:
            return self._cancel_requested

    def expired(self, ttl_s: float) -> bool:
        with self._lock:
            return (
                self._completed_at is not None
                and time.time() - self._completed_at > ttl_s
            )

    def summary(self, run_id: str) -> ProjectRunItem:
        with self._lock:
            return {
                "run_id": run_id,
                "project": self.project.slug,
                "status": self._status,
                "created_at": self._created_at,
            }

    def snapshot(self) -> RunState:
        with self._lock:
            context_tokens = 0
            if self._agent is not None:
                context_tokens = estimate_conversation_tokens(
                    list(self._agent.messages)
                )
            state: RunState = {
                "project": self.project.slug,
                "model_id": self._endpoint.dependency_id,
                "context_tokens": context_tokens,
                "max_context_tokens": self._endpoint.max_context_tokens,
                "capabilities": dict(self.capabilities),
                "status": self._status,
                "created_at": self._created_at,
                "completed_at": self._completed_at,
                "cancel_requested": self._cancel_requested,
                "worker_alive": self._thread is not None and self._thread.is_alive(),
                "background_active": self.is_busy(background_only=True),
                "current_prompt_id": self._prompt_id,
                "current_prompt": self._prompt,
                "error": self._error,
                **self._events.snapshot(),
            }
            return state

    def launch_worker(self, work: Callable[[], None], *, thread_name: str) -> bool:
        """Launch and track the work in a thread with the caller's copied context.

        Return False if this run already launched, was cancelled, or has finished.
        """
        failure = None
        with self._lock:
            if (
                self._thread is not None
                or self._cancel_requested
                or self._status.is_terminal
            ):
                return False
            try:
                context = copy_context()
                thread = threading.Thread(
                    target=context.run, args=(work,), daemon=True, name=thread_name
                )
                self._thread = thread
                self._cleanup_thread = threading.Thread(
                    target=self._cleanup_after_workers,
                    daemon=True,
                    name=f"{thread_name}-attachments",
                )
                self._cleanup_thread.start()
                thread.start()
            except Exception as exc:
                self._thread = None
                if (
                    self._cleanup_thread is not None
                    and self._cleanup_thread.ident is None
                ):
                    self._cleanup_thread = None
                self._finish_locked(RunStatus.FAILED, error=str(exc))
                failure = exc
        if failure is not None:
            self._events.complete()
            raise failure
        return True

    def record_log(self, conversation_id: str) -> None:
        with self._lock:
            self._log_ids.add(conversation_id)

    def _cleanup_after_workers(self) -> None:
        with self._lock:
            foreground = self._thread
        if foreground is not None:
            foreground.join()
        while True:
            with self._lock:
                background = [
                    thread for thread in self._background_threads if thread.is_alive()
                ]
                if not background:
                    self._attachments.cleanup()
                    log_ids = frozenset(self._log_ids)
                    break
            for thread in background:
                thread.join()
        if log_ids and self._on_logs_closed is not None:
            self._on_logs_closed(self.project, log_ids)

    def attach(
        self, deployable_agent: DeployableAgent, agents: tuple[Agent, tuple[Agent, ...]]
    ) -> bool:
        agent, background_agents = agents
        with self._lock:
            self._deployable_agent = deployable_agent
            self._agent = agent
            self._pipe = agent.pipe
            self._background_pipes = tuple(
                background.pipe for background in background_agents
            )
            for pipe in self._background_pipes:
                pipe.add_sink(self._background_observer(pipe))
            if self._cancel_requested:
                return False
            self._status = RunStatus.RUNNING
            return True

    def _background_observer(self, pipe: EventPipe) -> EventSink:
        def observe(event: PipeEvent) -> None:
            if isinstance(event, RunLifecycleEvent) and event.kind == "started":
                with self._lock:
                    self._background_threads.add(threading.current_thread())
                    cancelled = self._cancel_background
                if cancelled:
                    pipe.cancel()

        return observe

    def dispatch(self, event: PipeEvent) -> None:
        with self._lock:
            if isinstance(event, RunLifecycleEvent):
                if event.kind == "started":
                    self._agents_running += 1
                else:
                    self._agents_running -= 1
            elif isinstance(event, MessageEvent) and self._agents_running == 1:
                tokens = event.message.token_input
                if tokens is not None:
                    self._conversation_tokens = tokens
            if isinstance(event, RunLifecycleEvent) and event.parent_agent_name is None:
                if event.kind == "started":
                    if self._cancel_requested and self._pipe is not None:
                        self._pipe.cancel()
                elif event.kind == "stopped":
                    self._can_interrupt = False
                    if event.status is not None:
                        self._agent_status = RunStatus(event.status)
            elif self._pipe is not None and self._agent_status is None:
                self._can_interrupt = True
        self._events.dispatch(event)

    def finish(self, status: RunStatus, *, error: str | None = None) -> None:
        with self._lock:
            changed = self._finish_locked(status, error=error)
        if changed:
            self._events.complete()

    def _finish_locked(self, status: RunStatus, *, error: str | None) -> bool:
        """Record a terminal outcome while holding the lifecycle lock."""
        if self._status.is_terminal:
            return False
        self._status = (
            RunStatus.CANCELLED
            if self._cancel_requested
            else status
            if status == RunStatus.FAILED
            else self._agent_status or status
        )
        self._completed_at = time.time()
        self._error = error if self._status == RunStatus.FAILED else None
        self._pipe = None
        self._can_interrupt = False
        self._upload_results.clear()
        self._attachments.clear_pending(delete_files=True)
        if self._thread is None:
            self._attachments.cleanup()
        return True

    def request_input(
        self, message: str, timeout: float | None = None, *, accepts_images: bool = False
    ) -> Str | StrImage | None:
        prompt_id = str(uuid4())
        with self._lock:
            if self._cancel_requested or self._status.is_terminal:
                raise RunCancelled("run cancelled before user input")
            self._registry.register(prompt_id)
            self._prompt_accepts_images = accepts_images
            self._prompt_id, self._prompt = prompt_id, message
            self._status = RunStatus.AWAITING_USER_INPUT
        try:
            return self._registry.wait(prompt_id, timeout_s=timeout)
        except TimeoutError:
            return None
        finally:
            with self._lock:
                self._registry.discard(prompt_id)
                self._prompt_id = self._prompt = None
                self._prompt_accepts_images = False
                if self._status == RunStatus.AWAITING_USER_INPUT:
                    self._status = RunStatus.RUNNING

    def check_reply(self, prompt_id: str | None, *, images: bool = False) -> None:
        with self._lock:
            if self._status != RunStatus.AWAITING_USER_INPUT or self._prompt_id is None:
                raise ValueError("run is not currently awaiting user input")
            if prompt_id is not None and prompt_id != self._prompt_id:
                raise ValueError(
                    "prompt_id does not match the active prompt for this run"
                )
            if images and not self._prompt_accepts_images:
                raise ValueError("The active prompt does not accept images")

    def check_upload(self, prompt_id: str | None, *, image: bool = False) -> None:
        with self._lock:
            if self._cancel_requested or self._status.is_terminal:
                raise ValueError("run is cancelling or has finished")
            if prompt_id is not None:
                self.check_reply(prompt_id, images=image)

    def stage_attachment(
        self, prompt_id: str | None, file: UploadedFile, upload_id: UUID | None = None
    ) -> AttachmentInfo:
        with self._lock:
            self.check_upload(prompt_id, image=file.is_image)
            if upload_id is not None and upload_id in self._upload_results:
                previous = self._upload_results[upload_id]
                if previous in self._attachments.pending():
                    return previous
                raise ValueError("Upload has already been submitted or removed")

            result = self._attachments.add(file, upload_id)
            if upload_id is not None:
                self._upload_results[upload_id] = result
            return result

    def pending_attachments(self) -> list[AttachmentInfo]:
        with self._lock:
            return self._attachments.pending()

    def delete_attachments(self, attachment_id: str | None = None) -> None:
        with self._lock:
            if attachment_id is None:
                self._attachments.clear_pending(delete_files=True)
            else:
                self._attachments.remove_pending(attachment_id)

    def submit_reply(self, prompt_id: str | None, content: Str | StrImage) -> None:
        with self._lock:
            self.check_reply(
                prompt_id,
                images=self._attachments.has_pending_images or isinstance(content, StrImage),
            )
            assert self._prompt_id is not None
            if not self._registry.resolve(
                self._prompt_id, self._attachments.build_reply(content)
            ):
                raise ValueError(f"unknown or inactive prompt_id: {prompt_id}")
            self._attachments.clear_pending()
            self._prompt_id = self._prompt = None
            self._prompt_accepts_images = False
            self._status = RunStatus.RUNNING

    def cancel(self, *, background: bool = False) -> bool:
        queued = False
        thread = None
        with self._lock:
            pipes = self._background_pipes if background else ()
            if background:
                self._cancel_background = True
            if self._status.is_terminal:
                if pipes:
                    self._cancel_requested = True
                accepted = background
            elif self._status == RunStatus.CANCELLING:
                accepted = True
            else:
                self._cancel_requested = True
                self._status = RunStatus.CANCELLING
                accepted = True
                queued = self._thread is None
                if self._pipe is not None:
                    pipes = (*pipes, self._pipe)
                if self._prompt_id is not None:
                    self._registry.cancel(self._prompt_id)
                elif self._can_interrupt:
                    thread = self._thread
        for pipe in pipes:
            pipe.cancel()
        if queued:
            self.finish(RunStatus.CANCELLED)
        elif thread is not None:
            self._interrupt_thread(thread)
        return accepted

    def interrupt(self) -> bool:
        with self._lock:
            if (
                self._status != RunStatus.RUNNING
                or not self._can_interrupt
                or self._pipe is None
                or self._thread is None
                or self._pipe.interrupted
            ):
                return False
            pipe, thread = self._pipe, self._thread
        pipe.interrupt()
        self._interrupt_thread(thread)
        return True

    @staticmethod
    def _interrupt_thread(thread: threading.Thread) -> None:
        """Asynchronously raise ``KeyboardInterrupt`` inside ``thread``."""
        ident = thread.ident
        if ident is None or not thread.is_alive():
            logger.debug(
                "Skip thread interrupt: not alive (thread=%s ident=%s)",
                thread.name,
                ident,
            )
            return
        logger.debug(
            "Injecting KeyboardInterrupt (thread=%s ident=%s)", thread.name, ident
        )
        affected = ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_ulong(ident), ctypes.py_object(KeyboardInterrupt)
        )
        if affected > 1:
            logger.warning(
                "Thread interrupt affected %d threads; reverting, interrupt lost "
                "(thread=%s ident=%s)",
                affected,
                thread.name,
                ident,
            )
            ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(ident), None)

    def is_busy(self, *, background_only: bool = False) -> bool:
        with self._lock:
            threads = set(self._background_threads)
            if not background_only and self._thread is not None:
                threads.add(self._thread)
            if not background_only and self._cleanup_thread is not None:
                threads.add(self._cleanup_thread)
            return any(thread.is_alive() for thread in threads)

    def is_cancelling(self, *, background_active: bool = False) -> bool:
        with self._lock:
            if not self._cancel_requested:
                return False
            if not self._status.is_terminal or self.is_busy() or background_active:
                return True
            self._cancel_requested = False
            return False

    def join(self, deadline: float) -> bool:
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(max(0.0, deadline - time.monotonic()))
        with self._lock:
            background = tuple(self._background_threads)
        for thread in background:
            thread.join(max(0.0, deadline - time.monotonic()))
        if self._cleanup_thread is not None:
            self._cleanup_thread.join(max(0.0, deadline - time.monotonic()))
        return not self.is_busy()

    def subscribe(
        self, listener: EventSink, on_complete: Callable[[], None] | None = None
    ) -> None:
        self._events.subscribe(listener, on_complete)

    def unsubscribe(self, listener: EventSink) -> None:
        self._events.unsubscribe(listener)
