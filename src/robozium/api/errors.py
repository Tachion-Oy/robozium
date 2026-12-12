"""Typed exceptions raised by the robozium API layer."""

from __future__ import annotations


class ProjectCancellationInProgressError(RuntimeError):
    """Raised when a new run is requested before cancellation has settled."""


class ProjectBusyError(RuntimeError):
    """Raised when active project work prevents the requested run creation."""


class RestartRequiredError(RuntimeError):
    """An environment change applies after a restart; until then no run starts."""

    def __init__(self) -> None:
        super().__init__("Restart the app to apply your environment changes")


class InvalidCapabilitySelection(ValueError):
    """The requested capability selection cannot be applied."""


class ModelSwitchRefusedError(ValueError):
    """The run's model cannot be switched now; the message says why."""


class CapabilityChangeRefusedError(ValueError):
    """The run's tools and skills cannot be changed now; the message says why."""


class EnvironmentConflictError(RuntimeError):
    """Saved settings changed or an imported package already occupies its destination."""


class EnvironmentImportNotFoundError(LookupError):
    """No imported package with the requested name exists."""


__all__ = [
    "CapabilityChangeRefusedError",
    "EnvironmentConflictError",
    "EnvironmentImportNotFoundError",
    "ModelSwitchRefusedError",
    "ProjectBusyError",
    "ProjectCancellationInProgressError",
    "RestartRequiredError",
    "InvalidCapabilitySelection",
]
