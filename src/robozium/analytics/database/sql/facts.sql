CREATE TABLE fact_tool_calls (
    conversation_id TEXT NOT NULL REFERENCES dim_conversation,
    event_id TEXT NOT NULL,
    tool_call_id TEXT,
    tool_id INTEGER NOT NULL REFERENCES dim_tool,
    sequence INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    duration_ms INTEGER,
    error_type TEXT,
    PRIMARY KEY (conversation_id, event_id),
    UNIQUE (conversation_id, tool_call_id)
) STRICT;

CREATE TABLE fact_messages (
    conversation_id TEXT NOT NULL REFERENCES dim_conversation,
    message_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    role TEXT NOT NULL,
    message_kind TEXT NOT NULL,
    action TEXT,
    operation TEXT,
    caller TEXT,
    content TEXT NOT NULL,
    tool_call_id TEXT,
    PRIMARY KEY (conversation_id, message_id),
    FOREIGN KEY (conversation_id, tool_call_id)
        REFERENCES fact_tool_calls (conversation_id, tool_call_id)
) STRICT;

CREATE TABLE fact_llm_calls (
    conversation_id TEXT NOT NULL REFERENCES dim_conversation,
    call_id TEXT NOT NULL,
    tool_call_id TEXT,
    model_id INTEGER REFERENCES dim_model,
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
        REFERENCES fact_tool_calls (conversation_id, tool_call_id)
) STRICT;
