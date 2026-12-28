CREATE TABLE IF NOT EXISTS {relations.PROJECT} (
    project_id TEXT PRIMARY KEY REFERENCES {relations.RAW_PROJECTS},
    name TEXT NOT NULL,
    archived INTEGER CHECK (archived IN (0, 1)),
    first_conversation_at TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS {relations.AGENT} (
    agent_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    agent_type TEXT NOT NULL,
    agent_family TEXT NOT NULL,
    UNIQUE (name, agent_type, agent_family)
) STRICT;

CREATE TABLE IF NOT EXISTS {relations.CONVERSATION} (
    conversation_id TEXT PRIMARY KEY REFERENCES {relations.METADATA},
    agent_id INTEGER NOT NULL REFERENCES {relations.AGENT},
    project_id TEXT NOT NULL REFERENCES {relations.PROJECT},
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    interrupted INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS {relations.MODEL} (
    model_id INTEGER PRIMARY KEY,
    endpoint TEXT NOT NULL,
    model_name TEXT NOT NULL,
    UNIQUE (endpoint, model_name)
) STRICT;

CREATE TABLE IF NOT EXISTS {relations.TOOL} (
    tool_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    tool_type TEXT NOT NULL CHECK (tool_type IN ('active', 'passive', 'default')),
    observed_llm_calls INTEGER NOT NULL DEFAULT 0,
    UNIQUE (name, tool_type)
) STRICT;
