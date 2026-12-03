"""Validated Hub inputs and runtime bindings for the application host."""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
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
        self._validate_labels(settings)
        self.model_selector = ModelSelector(
            self.settings.models, default=settings.default_model
        )
        if deployment is not None and not callable(deployment):
            raise TypeError("deployment override must be callable")
        self.deployment = deployment
        self._validate_storage_paths(self.settings.sandbox, self.settings.logging)
        self.local_packages = (
            self._skip_builtin_clashes(load_local_packages(settings.config_file.parent))
            if additional_capabilities is None else LocalPackages({}, {})
        )
        self.additional_capabilities = (
            tuple(value for values in self.local_packages.capabilities.values() for value in values)
            if additional_capabilities is None else tuple(additional_capabilities)
        )
        self.offered_settings: dict[str, str] = {}
        self.offer_counts: dict[str, int] = {}

    def offer_setting(self, name: str, value: str) -> None:
        """Hold a setting a tool obtained until the user saves it in Environment."""
        self.offered_settings[name] = value
        self.offer_counts[name] = self.offer_counts.get(name, 0) + 1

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
        project = self.project(self.settings.name)
        # Inspection builds every capability without a run; downloads would land
        # under the project's attachments folder, as each run's own folder does.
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
        ``offer_setting`` takes the name and value of a setting they obtained,
        such as a login token; it stays unsaved until the user saves it in
        Environment.
        """
        if sandbox.scope is not None and sandbox.scope != project_slug:
            raise ValueError("deployment project must match the sandbox scope")
        sandbox = sandbox.for_project(project_slug)
        root = self._root(sandbox, project_slug, endpoint_getter)
        self._validate_local_capability_names(
            root.capabilities, self.additional_capabilities
        )
        root.add_capabilities(*self.additional_capabilities)
        root.set_attributes(
            downloads_dir=downloads_dir,
            tool_data_dir=self.tool_data_dir(sandbox),
            offer_setting=self.offer_setting,
        )
        return root

    def _root(
        self, sandbox: Sandbox, project_slug: str, endpoint_getter: Callable[[], LLMEndpoint]
    ) -> DeployableAgent:
        """The orchestrator with its built-in capabilities, before local ones are added."""
        if self.deployment is not None:
            return self.deployment(sandbox, project_slug, endpoint_getter=endpoint_getter)
        script_socket = os.environ.get(env.HOST_SCRIPT_SOCKET)
        return robozium(
            sandbox,
            endpoint_getter=endpoint_getter,
            memory_endpoint=self.settings.memory_endpoint,
            specialists=self.settings.subagents,
            script_socket=Path(script_socket) if script_socket else None,
        )

    def _skip_builtin_clashes(self, loaded: LocalPackages) -> LocalPackages:
        """Report an imported folder whose capability names a built-in, and leave it out.

        Imports are plugins, so a clash skips the folder instead of stopping
        startup; one can appear when an update adds a built-in.
        """
        imports = (self.settings.config_file.parent / "local" / "imports").resolve()
        if not any(package.is_relative_to(imports) for package in loaded.capabilities):
            return loaded
        project = self.project(self.settings.name)
        builtins = {
            capability.name
            for capability in self._root(
                project.sandbox.for_project(project.slug),
                project.slug,
                lambda: self.model_selector.selected_endpoint,
            ).capabilities
        }
        clashes: dict[str, str] = {}
        for package, values in loaded.capabilities.items():
            if not package.is_relative_to(imports):
                continue
            for capability in values:
                if capability.name in builtins:
                    clashes.setdefault(
                        package.relative_to(imports).parts[0],
                        f"Capability {capability.name!r} in {package} conflicts with a "
                        "built-in; rename its label in the capability package",
                    )
        if not clashes:
            return loaded
        return LocalPackages(
            {
                package: values
                for package, values in loaded.capabilities.items()
                if not package.is_relative_to(imports)
                or package.relative_to(imports).parts[0] not in clashes
            },
            loaded.broken | clashes,
        )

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
            if len(Path(folder).parts) != 1 or folder in {".", ".."}:
                raise ValueError("sandbox area names must be single folder names")
        for folder in (sandbox.logs, sandbox.snapshots, sandbox.memory):
            if folder.is_absolute() or ".." in folder.parts:
                raise ValueError("persistence folders must stay within their project")
        Project(
            sandbox=sandbox.for_project("configuration-check"),
            slug="configuration-check",
        )
        if logging.path.resolve().is_relative_to(sandbox.projects_dir):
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
        folder = Path(configured).resolve()
        if folder.is_relative_to(sandbox.projects_dir) or folder.is_relative_to(sandbox.shared_dir):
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
