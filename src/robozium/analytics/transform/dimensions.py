"""Register agent, tool and model identities as they appear."""

import re
import sqlite3

from roboz.models import ToolType

from ..models import Conversation


def _identity(run: Conversation) -> tuple[str, str, str]:
    name = run.agent_name
    custom = run.metadata.custom
    if custom.agent_type and custom.agent_family:
        return name, custom.agent_type, custom.agent_family
    if re.fullmatch(r"web_searcher_[1-9][0-9]*", name):
        return name, "subagent", "web_searcher"
    known = {"orchestrator": "root", "librarian": "background"}
    return name, known.get(name, "unknown"), name


def conversation(db: sqlite3.Connection, run: Conversation) -> None:
    identity = _identity(run)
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
