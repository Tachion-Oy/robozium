"""Robozium's persistent orchestrator and Librarian agent recipe."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from roboz.deployment import (
    Capability,
    DeployableAgent,
    SkillLoading,
)
from roboz.llm import EndpointLike, LLMEndpoint, LLMEndpointRoute
from roboz.runtime import EventPipe
from roboz.shed.agents import librarian, orchestrator, startup_memory
from roboz.shed.capabilities import (
    ArtifactRetention,
    Compactification,
    ContextMaintenance,
    SafeScripts,
    ShellCommands,
    Sleep,
)
from roboz.shed.sandbox import Sandbox
from roboz.skill import Skill

from robozium.analytics.capability import LibrarianAnalytics, ProjectSync
from robozium.analytics.context import AnalyticsSharedState
from robozium.hub.skills import robozium as robozium_skill


class Robozium(Capability):
    """Load Robozium's orientation and HUD output skill into the root agent."""

    def __init__(self) -> None:
        """Name the capability after its skill, which always loads."""
        super().__init__(name="robozium", loading=SkillLoading.AUTOMATIC)

    def build(self, agent: DeployableAgent, pipe: EventPipe) -> tuple[Skill, ...]:
        """Return the skill."""
        return (robozium_skill,)


def _with_analytics(
    preset: DeployableAgent, tool_data_dir: Path, shared: AnalyticsSharedState
) -> DeployableAgent:
    agent = DeployableAgent(
        name=preset.name,
        description=preset.description,
        mode=preset.mode,
        automatic_tool_prompt=preset.automatic_tool_prompt,
        capabilities=(
            ProjectSync(),
            *(
                LibrarianAnalytics(cap) if isinstance(cap, ArtifactRetention) else cap
                for cap in preset.capabilities
            ),
        ),
    )
    agent.set_agent_endpoint(preset.agent_endpoint)
    agent.set_attributes(
        sandbox=preset.sandbox,
        watched_agent_names=preset.watched_agent_names,
        tool_data_dir=tool_data_dir,
        analytics_shared=shared,
    )
    return agent


def robozium(
    sandbox: Sandbox,
    /,
    *,
    endpoint_getter: Callable[[], LLMEndpoint],
    memory_endpoint: EndpointLike,
    specialists: Sequence[DeployableAgent] = (),
    scripts_dir: Path | None = None,
    script_socket: Path | None = None,
    analytics: tuple[Path, AnalyticsSharedState] | None = None,
) -> DeployableAgent:
    """Define the persistent orchestrator and its fixed Librarian maintenance.

    The orchestrator owns its standard capabilities. SafeScripts and
    user-approved shell commands are selectable; callers may attach local
    capabilities and choose a selection before calling ``build``. Scripts use
    the read-only safe-scripts directory unless a directory or socket is supplied.
    """
    sandbox = replace(sandbox)
    project_slug = sandbox.scope
    if project_slug is None:
        raise ValueError("sandbox scope is not configured; call configure_scope()")
    sandbox.project_dir()

    root = orchestrator(
        sandbox,
        agent_endpoint=LLMEndpointRoute(endpoint_getter),
        nested_agents=tuple(specialists),
    )
    if scripts_dir is None and script_socket is None:
        scripts_dir = sandbox.readonly_dir / "safe-scripts"
    root.add_capabilities(
        Robozium(),
        Compactification(threshold_percent=60.0),
        ContextMaintenance(threshold_percent=60.0, loading=SkillLoading.ON_DEMAND),
        Sleep(),
        SafeScripts(
            selectable=True,
            scripts_dir=scripts_dir,
            socket_path=script_socket,
        ),
        ShellCommands(
            selectable=True,
            timeout_s=600.0,
            env_allowlist=("HOME",),
        ),
    )
    watched_agent_names = root.agent_names(include_background=False)
    maintenance = librarian(sandbox, watched_agent_names, agent_endpoint=memory_endpoint)
    if analytics is not None:
        maintenance = _with_analytics(maintenance, *analytics)
    root.add_background_agents(maintenance)
    context = (
        "## Project context\n"
        f"File tool base: {sandbox.resolved_root}\n"
        f"Project: {project_slug}\n"
        f"Writable project directory: {sandbox.project_dir()}\n"
        f"Read-only directory: {sandbox.readonly_dir}\n"
        f"Shared directory: {sandbox.shared_dir}\n"
        f"Conversation logs: {sandbox.project_logs_dir()}\n"
        f"Snapshots: {sandbox.project_snapshots_dir()}\n"
        f"Memory: {sandbox.project_memory_dir()}"
    )
    root.set_initial_messages((*startup_memory(sandbox, root.name), context))
    return root


__all__ = ["robozium"]
