"""Register agent, tool and model identities as they appear."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from roboz.models import ToolType

if TYPE_CHECKING:
    from ..transform.prepare import PreparedConversation


def conversation(db: sqlite3.Connection, run: PreparedConversation) -> None:
    identity = run.agent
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


def tool(db: sqlite3.Connection, name: str, tool_type: ToolType) -> int:
    identity = (name, tool_type)
    db.execute("INSERT OR IGNORE INTO dim_tool (name, tool_type) VALUES (?, ?)", identity)
    return db.execute(
        "SELECT tool_id FROM dim_tool WHERE name = ? AND tool_type = ?", identity
    ).fetchone()[0]


def model(db: sqlite3.Connection, endpoint: str, name: str) -> int:
    db.execute(
        "INSERT OR IGNORE INTO dim_model (endpoint, model_name) VALUES (?, ?)",
        (endpoint, name),
    )
    return db.execute(
        "SELECT model_id FROM dim_model WHERE endpoint = ? AND model_name = ?",
        (endpoint, name),
    ).fetchone()[0]
