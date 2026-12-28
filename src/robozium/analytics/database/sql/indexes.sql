CREATE INDEX IF NOT EXISTS conversations_by_project ON {relations.CONVERSATION} (project_id, started_at);
CREATE INDEX IF NOT EXISTS messages_in_order ON {relations.MESSAGES} (conversation_id, sequence);
CREATE INDEX IF NOT EXISTS messages_by_tool_call ON {relations.MESSAGES} (conversation_id, tool_call_id);
CREATE INDEX IF NOT EXISTS calls_by_tool ON {relations.TOOL_CALLS} (tool_id);
CREATE INDEX IF NOT EXISTS calls_by_model ON {relations.LLM_CALLS} (model_id);
CREATE INDEX IF NOT EXISTS llms_by_tool_call ON {relations.LLM_CALLS} (conversation_id, tool_call_id);
