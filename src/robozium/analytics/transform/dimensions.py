"""Register tool names and endpoint-specific model identities as they appear."""

import sqlite3


def conversation(db: sqlite3.Connection, conversation_id: str, agent: str) -> None:
    db.execute("INSERT OR IGNORE INTO dim_agent (name) VALUES (?)", (agent,))
    db.execute(
        """INSERT INTO dim_conversation
           SELECT conversation_id, agent_id, project, started_at, ended_at, status, interrupted
           FROM conversation_metadata JOIN dim_agent ON name = agent
           WHERE conversation_id = ?""",
        (conversation_id,),
    )


def tool(db: sqlite3.Connection, name: str) -> int:
    db.execute("INSERT OR IGNORE INTO dim_tool (name) VALUES (?)", (name,))
    return db.execute("SELECT tool_id FROM dim_tool WHERE name = ?", (name,)).fetchone()[0]


def model(db: sqlite3.Connection, endpoint: str | None, name: str | None) -> int | None:
    if endpoint is None or name is None:
        return None
    db.execute(
        "INSERT OR IGNORE INTO dim_model (endpoint, model_name) VALUES (?, ?)",
        (endpoint, name),
    )
    return db.execute(
        "SELECT model_id FROM dim_model WHERE endpoint = ? AND model_name = ?",
        (endpoint, name),
    ).fetchone()[0]
