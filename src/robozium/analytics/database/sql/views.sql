CREATE VIEW IF NOT EXISTS {relations.OUTPUTS} AS
WITH calls AS (
    SELECT llm.*, tool.name AS tool_name, tool.tool_type,
           model.endpoint, model.model_name,
           CASE WHEN llm.last_content_ms >= llm.first_content_ms AND llm.first_content_ms >= 0
                THEN llm.last_content_ms - llm.first_content_ms END AS stream_duration_ms,
           CASE WHEN model.endpoint = 'openrouter'
                     AND llm.reasoning_tokens BETWEEN 0 AND llm.token_output
                THEN llm.token_output - llm.reasoning_tokens END AS visible_tokens,
           tool.name = 'prompt_llm' AND tool.tool_type = 'default' AS is_prompt,
           lead(llm.sequence) OVER (
               PARTITION BY llm.conversation_id, llm.tool_call_id ORDER BY llm.sequence
           ) AS next_sequence
    FROM {relations.LLM_CALLS} AS llm
    JOIN {relations.MODEL} AS model USING (model_id)
    JOIN {relations.TOOL_CALLS} USING (conversation_id, tool_call_id)
    JOIN {relations.TOOL} AS tool USING (tool_id)
)
SELECT c.conversation_id,
       project.name AS project_name,
       agent.name AS agent_name,
       agent.agent_type,
       agent.agent_family,
       conversation.started_at AS conversation_started_at,
       c.created_at,
       c.endpoint,
       c.model_name,
       c.tool_name,
       c.tool_type,
       message.action,
       c.token_input,
       c.token_output,
       c.reasoning_tokens,
       c.duration_ms,
       CAST(1000.0 * c.token_output / nullif(c.duration_ms, 0) AS REAL) AS tokens_per_second,
       c.finish_reason,
       c.retries AS provider_retries,
       CAST(CASE WHEN c.is_prompt THEN
           count(*) FILTER (WHERE message.role = 'error') OVER (
               PARTITION BY c.conversation_id, c.tool_call_id ORDER BY c.sequence
               ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
           )
       END AS INTEGER) AS reprompts,
       CAST(message.role = 'error' AS INTEGER) AS output_rejected,
       c.first_content_ms,
       c.last_content_ms,
       c.stream_duration_ms,
       c.visible_tokens,
       CASE WHEN c.visible_tokens > 1 AND c.stream_duration_ms > 0
            THEN (c.visible_tokens - 1) * 1000.0 / c.stream_duration_ms
       END AS stream_tokens_per_second,
       CASE WHEN c.visible_tokens > 1 AND c.stream_duration_ms > 0
            THEN c.stream_duration_ms * 1.0 / (c.visible_tokens - 1)
       END AS stream_ms_per_token
FROM calls AS c
JOIN {relations.CONVERSATION} AS conversation USING (conversation_id)
JOIN {relations.PROJECT} AS project USING (project_id)
JOIN {relations.AGENT} AS agent USING (agent_id)
LEFT JOIN {relations.MESSAGES} AS message
    ON message.conversation_id = c.conversation_id
   AND message.message_id = (
       SELECT message_id
       FROM {relations.MESSAGES}
       WHERE c.is_prompt
         AND conversation_id = c.conversation_id
         AND tool_call_id = c.tool_call_id
         AND sequence > c.sequence
         AND (c.next_sequence IS NULL OR sequence < c.next_sequence)
         AND (role = 'error' OR (role = 'assistant' AND action IS NOT NULL))
       ORDER BY sequence
       LIMIT 1
   )
WHERE c.status = 'succeeded';
