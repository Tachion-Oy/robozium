CREATE INDEX IF NOT EXISTS conversations_by_project ON dim_conversation (project_id, started_at);
CREATE INDEX IF NOT EXISTS messages_in_order ON fact_messages (conversation_id, sequence);
CREATE INDEX IF NOT EXISTS messages_by_tool_call ON fact_messages (conversation_id, tool_call_id);
CREATE INDEX IF NOT EXISTS calls_by_tool ON fact_tool_calls (tool_id);
CREATE INDEX IF NOT EXISTS calls_by_model ON fact_llm_calls (model_id);
CREATE INDEX IF NOT EXISTS llms_by_tool_call ON fact_llm_calls (conversation_id, tool_call_id);
