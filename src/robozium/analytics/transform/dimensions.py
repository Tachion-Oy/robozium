"""Register agent, tool and model identities as they appear."""

import sqlite3

from roboz.models import ToolType

from ..database import relations
from .prepare import PreparedConversation


def conversation(db: sqlite3.Connection, run: PreparedConversation) -> None:
    identity = run.agent
    db.execute(
        f"INSERT OR IGNORE INTO {relations.AGENT} (name, agent_type, agent_family) VALUES (?, ?, ?)",
        identity,
    )
    db.execute(
        f"""INSERT INTO {relations.CONVERSATION}
           SELECT conversation_id, agent_id, project_id, started_at, ended_at, status, interrupted
           FROM {relations.METADATA} JOIN {relations.AGENT} ON name = agent
           WHERE name = ? AND agent_type = ? AND agent_family = ? AND conversation_id = ?""",
        (*identity, run.conversation_id),
    )


def tool(db: sqlite3.Connection, name: str, tool_type: ToolType) -> int:
    identity = (name, tool_type)
    db.execute(f"INSERT OR IGNORE INTO {relations.TOOL} (name, tool_type) VALUES (?, ?)", identity)
    return db.execute(
        f"SELECT tool_id FROM {relations.TOOL} WHERE name = ? AND tool_type = ?", identity
    ).fetchone()[0]


def model(db: sqlite3.Connection, endpoint: str, name: str) -> int:
    db.execute(
        f"INSERT OR IGNORE INTO {relations.MODEL} (endpoint, model_name) VALUES (?, ?)",
        (endpoint, name),
    )
    return db.execute(
        f"SELECT model_id FROM {relations.MODEL} WHERE endpoint = ? AND model_name = ?",
        (endpoint, name),
    ).fetchone()[0]
