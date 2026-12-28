"""Bind Librarian maintenance, explicit updates and project evaluations."""

from pathlib import Path
from threading import Lock
from typing import cast

from roboz.deployment import (
    Capability,
    DeployableAgent,
    RequiredAttributes,
    SkillLoading,
)
from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox
from roboz.skill import Skill
from roboz.tooling import Tool

from . import CONVERSATION_ANALYTICS, CONVERSATION_MAINTENANCE, EVALUATIONS
from .context import AnalyticsContext
from .query import EvaluationsContext
from .skill import evaluations
from .tool import sync_project_analytics, update_conversation_analytics


class _AnalyticsCapability(Capability):
    @property
    def required_attributes(self) -> RequiredAttributes:
        return {"sandbox": Sandbox, "tool_data_dir": Path, "analytics_lock": Lock}

    def context(self, agent: DeployableAgent, pipe: EventPipe) -> AnalyticsContext:
        return AnalyticsContext(
            cast(Sandbox, agent.sandbox),
            cast(Path, agent.tool_data_dir),
            pipe,
            cast(Lock, agent.analytics_lock),
        )


class ConversationAnalytics(_AnalyticsCapability):
    def __init__(self) -> None:
        super().__init__(name=CONVERSATION_ANALYTICS, selectable=True)

    def build(self, agent: DeployableAgent, pipe: EventPipe) -> tuple[Tool, ...]:
        return (update_conversation_analytics(self.context(agent, pipe)),)


class Evaluations(_AnalyticsCapability):
    def __init__(self) -> None:
        super().__init__(name=EVALUATIONS, loading=SkillLoading.ON_DEMAND)

    def build(self, agent: DeployableAgent, pipe: EventPipe) -> tuple[Skill, ...]:
        return (evaluations(EvaluationsContext(self.context(agent, pipe))),)


class ConversationMaintenance(_AnalyticsCapability):
    def __init__(self) -> None:
        super().__init__(name=CONVERSATION_MAINTENANCE)

    def build(self, agent: DeployableAgent, pipe: EventPipe) -> tuple[Tool, ...]:
        return (sync_project_analytics(self.context(agent, pipe)),)
