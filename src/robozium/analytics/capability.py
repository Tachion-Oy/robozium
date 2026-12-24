"""Bind conversation analytics to the live orchestrator's hub and run."""

from pathlib import Path
from threading import Lock
from typing import cast

from roboz.deployment import Capability, DeployableAgent, RequiredAttributes
from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox
from roboz.tooling import Tool

from .context import AnalyticsContext
from .tool import update_conversation_analytics


class ConversationAnalytics(Capability):
    def __init__(self) -> None:
        super().__init__(name="conversation_analytics", selectable=True)

    @property
    def required_attributes(self) -> RequiredAttributes:
        return {"sandbox": Sandbox, "tool_data_dir": Path, "analytics_writer": Lock}

    def build(self, agent: DeployableAgent, pipe: EventPipe) -> tuple[Tool, ...]:
        ctx = AnalyticsContext(
            cast(Sandbox, agent.sandbox), cast(Path, agent.tool_data_dir), pipe,
            cast(Lock, agent.analytics_writer),
        )
        return (update_conversation_analytics(ctx),)
