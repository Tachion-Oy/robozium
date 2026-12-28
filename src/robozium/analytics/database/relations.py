"""Trusted SQL identifiers shared by the archive schema, loader and transformations."""

from typing import Final

RAW_LOGS: Final = "raw_conversations"
METADATA: Final = "raw_conversation_metadata"
RAW_PROJECTS: Final = "raw_projects"
AGENT: Final = "dim_agent"
CONVERSATION: Final = "dim_conversation"
MODEL: Final = "dim_model"
PROJECT: Final = "dim_project"
TOOL: Final = "dim_tool"
MESSAGES: Final = "fact_messages"
TOOL_CALLS: Final = "fact_tool_calls"
LLM_CALLS: Final = "fact_llm_calls"
OUTPUTS: Final = "view_llm_outputs"
