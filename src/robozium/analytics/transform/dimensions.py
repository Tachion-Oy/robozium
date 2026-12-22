"""Register agent, tool and model identities as they appear."""

import sqlite3

from roboz.models import ToolType

from ..models import Conversation, InvalidConversation


def conversation(db: sqlite3.Connection, run: Conversation) -> None:
    labels = run.metadata.custom
    if labels.agent_type is None or labels.agent_family is None:
        raise InvalidConversation("missing agent_type or agent_family")
    identity = (run.agent_name, labels.agent_type, labels.agent_family)
    db.execute(
        "INSERT OR IGNORE INTO dim_agent (name, agent_type, agent_family) VALUES (?, ?, ?)",
        identity,
    )
    db.execute(
        """INSERT INTO dim_conversation
           SELECT conversation_id, agent_id, project_id, started_at, ended_at, status, interrupted
           FROM conversation_metadata JOIN dim_agent ON name = agent
           WHERE name = ? AND agent_type = ? AND agent_family = ? AND conversation_id = ?""",
        (*identity, run.conversation_id),
    )


def tool(db: sqlite3.Connection, name: str, tool_type: ToolType | None) -> int:
    identity = (name, tool_type or "unknown")
    db.execute("INSERT OR IGNORE INTO dim_tool (name, tool_type) VALUES (?, ?)", identity)
    return db.execute(
        "SELECT tool_id FROM dim_tool WHERE name = ? AND tool_type = ?", identity
    ).fetchone()[0]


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
