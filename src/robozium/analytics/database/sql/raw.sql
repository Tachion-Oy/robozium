CREATE TABLE IF NOT EXISTS raw_conversations (
    raw_id INTEGER PRIMARY KEY,
    content BLOB NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    source_path TEXT NOT NULL,
    ingested_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE IF NOT EXISTS raw_projects (
    project_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    archived INTEGER CHECK (archived IN (0, 1))
) STRICT;

CREATE TABLE IF NOT EXISTS raw_conversation_metadata (
    project_id TEXT NOT NULL REFERENCES raw_projects,
    conversation_id TEXT PRIMARY KEY,
    raw_id INTEGER NOT NULL UNIQUE REFERENCES raw_conversations,
    schema_version INTEGER NOT NULL CHECK (schema_version = 6),
    project TEXT NOT NULL,
    agent TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    interrupted INTEGER NOT NULL CHECK (interrupted IN (0, 1))
) STRICT;

CREATE INDEX IF NOT EXISTS metadata_by_project ON raw_conversation_metadata (project_id, started_at);
