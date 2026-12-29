CREATE TABLE IF NOT EXISTS {relations.TOOL_CALLS} (
    conversation_id TEXT NOT NULL REFERENCES {relations.CONVERSATION},
    event_id TEXT NOT NULL,
    tool_call_id TEXT NOT NULL,
    tool_id INTEGER NOT NULL REFERENCES {relations.TOOL},
    sequence INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    duration_ms INTEGER,
    error_type TEXT,
    PRIMARY KEY (conversation_id, tool_call_id)
) STRICT;

CREATE TABLE IF NOT EXISTS {relations.MESSAGES} (
    conversation_id TEXT NOT NULL REFERENCES {relations.CONVERSATION},
    message_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    role TEXT NOT NULL,
    message_kind TEXT NOT NULL,
    action TEXT,
    caller TEXT,
    content TEXT NOT NULL,
    tool_call_id TEXT,
    PRIMARY KEY (conversation_id, message_id),
    CONSTRAINT message_requires_tool_call CHECK (
        tool_call_id IS NOT NULL
        OR role IN ('system', 'error')
        OR (role = 'user' AND message_kind IN ('startup_context', 'auto_load_banner'))
    ),
    FOREIGN KEY (conversation_id, tool_call_id)
        REFERENCES {relations.TOOL_CALLS} (conversation_id, tool_call_id)
) STRICT;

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
    error_type TEXT, first_content_ms INTEGER, last_content_ms INTEGER,
    PRIMARY KEY (conversation_id, call_id),
    FOREIGN KEY (conversation_id, tool_call_id)
        REFERENCES {relations.TOOL_CALLS} (conversation_id, tool_call_id)
) STRICT;
