DROP TABLE IF EXISTS fact_messages;
DROP TABLE IF EXISTS fact_llm_calls;
DROP TABLE IF EXISTS fact_tool_calls;
DROP TABLE IF EXISTS dim_conversation;
DROP TABLE IF EXISTS dim_agent;
DROP TABLE IF EXISTS dim_model;
DROP TABLE IF EXISTS dim_tool;

CREATE TABLE dim_agent (
    agent_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    agent_type TEXT NOT NULL,
    agent_family TEXT NOT NULL,
    UNIQUE (name, agent_type, agent_family)
) STRICT;

CREATE TABLE dim_conversation (
    conversation_id TEXT PRIMARY KEY REFERENCES conversation_metadata,
    agent_id INTEGER NOT NULL REFERENCES dim_agent,
    project_id TEXT NOT NULL REFERENCES dim_project,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    interrupted INTEGER NOT NULL
) STRICT;

CREATE TABLE dim_model (
    model_id INTEGER PRIMARY KEY,
    endpoint TEXT NOT NULL,
    model_name TEXT NOT NULL,
    UNIQUE (endpoint, model_name)
) STRICT;

CREATE TABLE dim_tool (
    tool_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    tool_type TEXT NOT NULL CHECK (tool_type IN ('active', 'passive', 'default')),
    observed_llm_calls INTEGER NOT NULL DEFAULT 0,
    UNIQUE (name, tool_type)
) STRICT;
