"""Validated Hub inputs and runtime bindings for the application host."""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from threading import Lock
from types import MappingProxyType
from typing import TypedDict

from roboz.dependencies import ExternalDependency
from roboz.deployment import Capability, DeployableAgent
from roboz.llm import (
    EndpointLike,
    LLMEndpoint,
    ModelSelector,
    TranscriptionEndpointLike,
)
from roboz.shed.sandbox import Sandbox

from robozium.analytics.capability import ConversationAnalytics, Evaluations
from robozium.api.projects import Project
from robozium.hub import environment as env
from robozium.hub.deployment import robozium
from robozium.hub.local import LocalPackages, load_local_packages
from robozium.hub.logging import HubLoggingConfig
from robozium.hub.utils import slugify_project_name


def model_prices(endpoint: LLMEndpoint) -> tuple[float, float]:
    """Return a model's input and output USD per 1M tokens; the picker shows both."""
    prices = endpoint.prices
    if prices is None:
        raise ValueError(f"model {endpoint.dependency_id} needs input and output prices")
    input_price = prices.input_price_per_million_tokens
    output_price = prices.output_price_per_million_tokens
    if input_price is None or output_price is None:
        raise ValueError(f"model {endpoint.dependency_id} needs input and output prices")
    return input_price, output_price


@dataclass(frozen=True)
class DependencyHealthSettings:
    """Explicit timing policy for dependency polling and bounded checks."""

    interval_s: float
    timeout_s: float

    def __post_init__(self) -> None:
        self._validate_timings(self.interval_s, self.timeout_s)

    @staticmethod
    def _validate_timings(interval_s: float, timeout_s: float) -> None:
        for value in (interval_s, timeout_s):
            if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise ValueError("dependency health timings must be finite and positive")


@dataclass(frozen=True)
class AttachmentSettings:
    """Limits for files attached to one reply and kept during one run."""

    max_files: int = 4
    max_file_bytes: int = 10 * 1024 * 1024
    max_pixels: int = 25_000_000
    max_run_bytes: int = 100 * 1024 * 1024

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            if type(value) is not int or value < 1:
                raise ValueError(f"attachment {name} must be a positive integer")


class HubValues(TypedDict):
    """Required configuration exports; helper constants may coexist in the module."""

    NAME: str
    SANDBOX: Sandbox
    LOGGING: HubLoggingConfig
    DEPENDENCY_HEALTH: DependencyHealthSettings
    ATTACHMENTS: AttachmentSettings
    MODELS: Mapping[str, LLMEndpoint]
    DEFAULT_MODEL: LLMEndpoint
    MEMORY_ENDPOINT: EndpointLike
    SUBAGENTS: tuple[DeployableAgent, ...]
    TRANSCRIPTION_ENDPOINT: TranscriptionEndpointLike | None
    ADDITIONAL_DEPENDENCIES: tuple[ExternalDependency, ...] | None


@dataclass(frozen=True)
class HubSettings:
    """Configuration inputs, separate from mutable application runtime state."""

    config_file: Path
    name: str
    sandbox: Sandbox
    logging: HubLoggingConfig
    dependency_health: DependencyHealthSettings
    attachments: AttachmentSettings
    models: Mapping[str, LLMEndpoint]
    default_model: LLMEndpoint
    memory_endpoint: EndpointLike
    subagents: tuple[DeployableAgent, ...]
    transcription_endpoint: TranscriptionEndpointLike | None
    additional_dependencies: tuple[ExternalDependency, ...] | None


class Hub:
    """Own model selection and deployment definitions for one application."""

    def __init__(
        self,
        settings: HubSettings,
        *,
        additional_capabilities: tuple[Capability, ...] | None = None,
        deployment: Callable[..., DeployableAgent] | None = None,
    ) -> None:
        self.settings = replace(
            settings,
            models=MappingProxyType(dict(settings.models)),
            additional_dependencies=(
                tuple(settings.additional_dependencies)
                if settings.additional_dependencies is not None else None
            ),
        )
        self.analytics_lock = Lock()
        self._validate_labels(settings)
        self.model_selector = ModelSelector(
            self.settings.models, default=settings.default_model
        )
        if deployment is not None and not callable(deployment):
            raise TypeError("deployment override must be callable")
        self.deployment = deployment
        self._validate_storage_paths(self.settings.sandbox, self.settings.logging)
        self.local_packages = LocalPackages({}, {})
        self.additional_capabilities = tuple(additional_capabilities or ())
        self.inspected_dependencies: list[ExternalDependency] | None = None
        if additional_capabilities is None:
            self._load_packages(settings.config_file.parent)

    def project(self, name: str) -> Project:
        """Derive a shared project without creating directories."""
        slug = slugify_project_name(name)
        return Project(sandbox=self.settings.sandbox.for_project(slug), slug=slug)

    def capabilities(self) -> list[Capability]:
        """Return the capabilities declared for this Hub's orchestrator."""
        return list(self.definition.capabilities)

    @cached_property
    def definition(self) -> DeployableAgent:
        """Keep one definition for dependency and capability inspection."""
        return self._inspection_definition()

    def _inspection_definition(self) -> DeployableAgent:
        project = self.project(self.settings.name)
        return self.configure_deployment(
            project.sandbox,
            project.slug,
            endpoint_getter=lambda: self.model_selector.selected_endpoint,
            downloads_dir=project.attachments_dir,
        )

    def configure_deployment(
        self,
        sandbox: Sandbox,
        project_slug: str,
        /,
        *,
        endpoint_getter: Callable[[], LLMEndpoint],
        downloads_dir: Path,
    ) -> DeployableAgent:
        """Describe fresh agents with this Hub's choices and run inputs.

        ``downloads_dir`` is the agent attribute capabilities declare through
        RoboZ's ``required_attributes`` when they save files for the run.
        ``tool_data_dir`` is the one they declare when they keep something of
        their own between runs; each uses a subfolder named after itself.
        """
        if sandbox.scope is not None and sandbox.scope != project_slug:
            raise ValueError("deployment project must match the sandbox scope")
        sandbox = sandbox.for_project(project_slug)
        tool_data_dir = self.tool_data_dir(sandbox)
        root = self._root(sandbox, project_slug, endpoint_getter, tool_data_dir)
        self._validate_local_capability_names(
            root.capabilities, self.additional_capabilities
        )
        root.add_capabilities(*self.additional_capabilities)
        root.set_attributes(
            downloads_dir=downloads_dir,
            tool_data_dir=tool_data_dir,
        )
        return root

    def _root(
        self, sandbox: Sandbox, project_slug: str, endpoint_getter: Callable[[], LLMEndpoint],
        tool_data_dir: Path | None = None,
    ) -> DeployableAgent:
        """The orchestrator with its built-in capabilities, before local ones are added."""
        if self.deployment is not None:
            return self.deployment(sandbox, project_slug, endpoint_getter=endpoint_getter)
        script_socket = os.environ.get(env.HOST_SCRIPT_SOCKET)
        root = robozium(
            sandbox,
            endpoint_getter=endpoint_getter,
            memory_endpoint=self.settings.memory_endpoint,
            tool_data_dir=tool_data_dir,
            analytics_lock=self.analytics_lock,
            specialists=self.settings.subagents,
            script_socket=Path(script_socket) if script_socket else None,
        )
        root.set_attributes(analytics_lock=self.analytics_lock)
        root.add_capabilities(ConversationAnalytics(), Evaluations())
        return root

    def _load_packages(self, directory: Path) -> None:
        """Inspect each imported folder as a unit before exposing it to the API."""
        imports = (directory / "local/imports").resolve()
        marker = self.settings.logging.path.with_name("loading-imports")
        loading = os.environ.get(env.SKIP_IMPORTS) == "0" and imports.is_dir()
        if loading:
            marker.touch(exist_ok=False)
        loaded = load_local_packages(directory)
        packages = self.local_packages.capabilities
        broken = self.local_packages.broken
        broken.update(loaded.broken)
        folders: dict[str, dict[Path, tuple[Capability, ...]]] = {}
        for path, values in loaded.capabilities.items():
            if path.is_relative_to(imports):
                folders.setdefault(path.relative_to(imports).parts[0], {})[path] = values
            else:
                packages[path] = values
                self.additional_capabilities += values
        if folders:
            self.inspected_dependencies = list(self._inspection_definition().external_dependencies())
            for name, folder in folders.items():
                root = self._inspection_definition()
                values = tuple(cap for group in folder.values() for cap in group)
                try:
                    self._validate_local_capability_names(root.capabilities, values)
                except ValueError as exc:
                    broken[name] = str(exc)
                    continue
                try:
                    root.add_capabilities(*values)
                    self.inspected_dependencies.extend(root.external_dependencies())
                except Exception as exc:
                    reason = type(exc).__name__
                    if isinstance(exc, AttributeError) and exc.name and exc.name.isidentifier():
                        reason = f"missing attribute {exc.name}"
                    broken[name] = f"{name} failed to load ({reason}). Import a compatible version."
                    continue
                packages.update(folder)
            self.additional_capabilities = tuple(cap for values in packages.values() for cap in values)
        if loading:
            marker.unlink(missing_ok=True)

    @staticmethod
    def _validate_labels(settings: HubSettings) -> None:
        if not isinstance(settings.name, str) or not settings.name.strip():
            raise ValueError("hub name must be nonempty")
        if not settings.models or any(not name.strip() for name in settings.models):
            raise ValueError("model labels must be nonempty")
        for endpoint in settings.models.values():
            model_prices(endpoint)

    @staticmethod
    def _validate_storage_paths(sandbox: Sandbox, logging: HubLoggingConfig) -> None:
        for folder in (sandbox.readonly, sandbox.shared, sandbox.projects):
            if folder.parent != sandbox.root:
                raise ValueError("sandbox area names must be single folder names")
        Project(
            sandbox=sandbox.for_project("configuration-check"),
            slug="configuration-check",
        )
        if logging.path.resolve().is_relative_to(sandbox.projects):
            raise ValueError("logging path must be outside projects")

    @staticmethod
    def tool_data_dir(sandbox: Sandbox) -> Path:
        """The folder the backend layout names; file tools may read it but not write it.

        Read when an agent is configured, not when the hub loads, so tools that only
        read the hub's settings run without it.
        """
        configured = os.environ.get(env.TOOL_DATA_DIR)
        if not configured:
            raise ValueError(f"{env.TOOL_DATA_DIR} must name the folder tools and skills save in")
        path = Path(configured).absolute()
        if any(part.is_symlink() for part in (path, *path.parents)):
            raise ValueError(f"{env.TOOL_DATA_DIR} must not traverse symlinks")
        folder = path.resolve()
        if folder.is_relative_to(sandbox.projects) or folder.is_relative_to(sandbox.shared):
            raise ValueError(f"{env.TOOL_DATA_DIR} must be outside the folders file tools write")
        return folder

    @staticmethod
    def _validate_local_capability_names(
        builtins: Iterable[Capability], additional: Iterable[Capability]
    ) -> None:
        builtin_names = {capability.name for capability in builtins}
        for capability in additional:
            if capability.name in builtin_names:
                raise ValueError(
                    f"Local capability {capability.name!r} conflicts with a built-in; "
                    "rename its label in the capability package"
                )
