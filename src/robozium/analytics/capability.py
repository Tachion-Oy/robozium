"""Bind conversation analytics to individual tools in a shared hub."""

from pathlib import Path
from typing import cast

from roboz.deployment import Capability, DeployableAgent, RequiredAttributes
from roboz.runtime import EventPipe
from roboz.shed.capabilities import ArtifactRetention
from roboz.shed.identifiers import PURGE_LOGS_TOOL_NAME
from roboz.shed.sandbox import Sandbox
from roboz.tooling import Tool

from .automatic import purge_logs, sync_project_analytics
from .context import AnalyticsContext, AnalyticsSharedState
from .tool import update_conversation_analytics


class _AnalyticsCapability(Capability):
    @property
    def required_attributes(self) -> RequiredAttributes:
        return {
            "sandbox": Sandbox,
            "tool_data_dir": Path,
            "analytics_shared": AnalyticsSharedState,
        }

    def context(self, agent: DeployableAgent, pipe: EventPipe) -> AnalyticsContext:
        return AnalyticsContext(
            cast(Sandbox, agent.sandbox),
            cast(Path, agent.tool_data_dir),
            pipe,
            cast(AnalyticsSharedState, agent.analytics_shared),
        )


class ConversationAnalytics(_AnalyticsCapability):
    def __init__(self) -> None:
        super().__init__(name="conversation_analytics", selectable=True)

    def build(self, agent: DeployableAgent, pipe: EventPipe) -> tuple[Tool, ...]:
        return (update_conversation_analytics(self.context(agent, pipe)),)


class ProjectSync(_AnalyticsCapability):
    """Refresh active conversations before model-backed maintenance starts."""

    def __init__(self) -> None:
        super().__init__(name="project_sync")

    def build(self, agent: DeployableAgent, pipe: EventPipe) -> tuple[Tool, ...]:
        return (sync_project_analytics(self.context(agent, pipe)),)


class LibrarianAnalytics(_AnalyticsCapability):
    """Replace only the preset's JSON purge, leaving snapshot and memory limits intact."""

    def __init__(self, retention: ArtifactRetention) -> None:
        super().__init__(name="librarian_analytics")
        self.retention = retention

    def build(self, agent: DeployableAgent, pipe: EventPipe) -> tuple[Tool, ...]:
        ctx = self.context(agent, pipe)
        retained = self.retention.build(agent, pipe)
        return (
            purge_logs(ctx),
            *(tool for tool in retained if tool.name != PURGE_LOGS_TOOL_NAME),
        )
