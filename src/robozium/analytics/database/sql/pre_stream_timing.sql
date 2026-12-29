CREATE TABLE IF NOT EXISTS {relations.LLM_CALLS} (
    conversation_id TEXT NOT NULL REFERENCES {relations.CONVERSATION},
    call_id TEXT NOT NULL,
    tool_call_id TEXT NOT NULL,
    model_id INTEGER NOT NULL REFERENCES {relations.MODEL},
    sequence INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    retries INTEGER NOT NULL,
    token_input INTEGER,
    token_output INTEGER,
    reasoning_tokens INTEGER,
    duration_ms INTEGER,
    finish_reason TEXT,
    error_type TEXT,
    PRIMARY KEY (conversation_id, call_id),
    FOREIGN KEY (conversation_id, tool_call_id)
        REFERENCES {relations.TOOL_CALLS} (conversation_id, tool_call_id)
) STRICT;

CREATE VIEW IF NOT EXISTS {relations.OUTPUTS} AS
WITH calls AS (
    SELECT llm.*, tool.name AS tool_name, tool.tool_type,
           tool.name = 'prompt_llm' AND tool.tool_type = 'default' AS is_prompt,
           lead(llm.sequence) OVER (
               PARTITION BY llm.conversation_id, llm.tool_call_id ORDER BY llm.sequence
           ) AS next_sequence
    FROM {relations.LLM_CALLS} AS llm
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
       model.endpoint,
       model.model_name,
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
       CAST(message.role = 'error' AS INTEGER) AS output_rejected
FROM calls AS c
JOIN {relations.CONVERSATION} AS conversation USING (conversation_id)
JOIN {relations.PROJECT} AS project USING (project_id)
JOIN {relations.AGENT} AS agent USING (agent_id)
JOIN {relations.MODEL} AS model USING (model_id)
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
