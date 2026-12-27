import sqlite3

import pytest

from robozium.analytics.database.connection import archive
from robozium.analytics.models import Ingestion
from robozium.analytics.transform import rebuild
from robozium.analytics.transform.aggregates import (
    apply_tool_deltas,
    refresh_project,
    tool_counts,
)


@pytest.fixture
def database(tmp_path):
    with archive(tmp_path) as db:
        rebuild(db, Ingestion(), lambda: None)
        db.executescript("""
            INSERT INTO raw_projects (project_id, name) VALUES ('project', 'Review');
            INSERT INTO dim_project (project_id, name) VALUES ('project', 'Review');
            INSERT INTO raw_conversations (content, sha256, source_path)
                VALUES (X'01', 'first', 'a.json'), (X'02', 'second', 'b.json');
            INSERT INTO raw_conversation_metadata
                VALUES ('project', 'a', 1, 6, 'Review', 'agent', 'now', NULL, 'running', 1),
                       ('project', 'b', 2, 6, 'Review', 'agent', 'now', NULL, 'running', 1);
            INSERT INTO dim_agent VALUES (1, 'agent', 'root', 'agent');
            INSERT INTO dim_conversation
                VALUES ('a', 1, 'project', 'now', NULL, 'running', 1),
                       ('b', 1, 'project', 'now', NULL, 'running', 1);
            INSERT INTO dim_tool VALUES (1, 'generate', 'active', 0);
            INSERT INTO dim_model VALUES (1, 'endpoint', 'model');
            INSERT INTO fact_tool_calls
                VALUES ('a', 'event', 'invocation', 1, 1, 'now', 'incomplete', NULL, NULL);
        """)
        yield db
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(("table", "column", "absent"), [
    ("raw_conversation_metadata", "project_id", "missing"),
    ("raw_conversation_metadata", "raw_id", 99),
    ("dim_conversation", "conversation_id", "missing"),
    ("dim_conversation", "agent_id", 99),
    ("dim_conversation", "project_id", "missing"),
    ("fact_tool_calls", "conversation_id", "missing"),
    ("fact_tool_calls", "tool_id", 99),
    ("fact_messages", "conversation_id", "missing"),
    ("fact_messages", "tool_call_id", "missing"),
    ("fact_llm_calls", "conversation_id", "missing"),
    ("fact_llm_calls", "tool_call_id", "missing"),
    ("fact_llm_calls", "model_id", 99),
])
def test_required_references_reject_null_and_nonexistent_parents(database, table, column, absent):
    if table == "fact_messages":
        database.execute("""
            INSERT INTO fact_messages
            VALUES ('a', 'msg', 2, 'now', 'user', 'tool_result', NULL, 'generate', '', 'invocation')
        """)
    if table == "fact_llm_calls":
        database.execute("""
            INSERT INTO fact_llm_calls
                (conversation_id, call_id, tool_call_id, model_id, sequence, created_at, status, retries)
            VALUES ('a', 'call', 'invocation', 1, 2, 'now', 'incomplete', 0)
        """)
    conversation = "b" if table == "dim_conversation" else "a"
    update = f"UPDATE {table} SET {column} = ? WHERE conversation_id = ?"
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL|message_requires_tool_call"):
        database.execute(update, (None, conversation))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute(update, (absent, conversation))


@pytest.mark.parametrize("tool_type", [None, "", "unknown"])
def test_tool_dimension_requires_a_recorded_graph_role(database, tool_type):
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL|CHECK"):
        database.execute("INSERT INTO dim_tool (name, tool_type) VALUES ('generate', ?)", (tool_type,))


def test_invocation_is_the_key_within_each_conversation(database):
    insert = "INSERT INTO fact_tool_calls VALUES (?, ?, ?, 1, 2, 'now', 'failed', NULL, NULL)"
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL"):
        database.execute(insert, ("a", "other", None))
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        database.execute(insert, ("a", "other", "invocation"))
    database.execute(insert, ("a", "event", "second"))
    database.execute(insert, ("b", "event", "invocation"))
    assert [row[1] for row in database.execute("PRAGMA table_info(fact_tool_calls)") if row[5]] == [
        "conversation_id", "tool_call_id"
    ]


def test_message_and_model_cannot_use_another_conversations_invocation(database):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute("""
            INSERT INTO fact_messages
            VALUES ('b', 'msg', 2, 'now', 'error', 'error', NULL, NULL, '', 'invocation')
        """)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute("""
            INSERT INTO fact_llm_calls
                (conversation_id, call_id, tool_call_id, model_id, sequence, created_at, status, retries)
            VALUES ('b', 'call', 'invocation', 1, 2, 'now', 'incomplete', 0)
        """)


def test_opening_archive_creates_schema_and_preserves_existing_dimensions(tmp_path):
    with archive(tmp_path) as db, db:
        db.execute("DROP VIEW view_llm_outputs")
        db.execute("INSERT INTO dim_tool VALUES (44, 'generate', 'active', 12)")
        db.execute("INSERT INTO raw_projects VALUES ('p', 'Demo', 0)")
        db.execute("INSERT INTO dim_project VALUES ('p', 'Demo', 0, 'start')")
    with archive(tmp_path) as db:
        assert db.execute("SELECT * FROM dim_tool").fetchall() == [(44, "generate", "active", 12)]
        assert db.execute("SELECT * FROM dim_project").fetchall() == [("p", "Demo", 0, "start")]
        assert db.execute("PRAGMA index_info(messages_in_order)").fetchall()
        assert db.execute("SELECT * FROM view_llm_outputs").fetchall() == []


def test_only_rebuild_replaces_existing_view_definition(tmp_path):
    with archive(tmp_path) as db, db:
        db.execute("DROP VIEW view_llm_outputs")
        db.execute("CREATE VIEW view_llm_outputs AS SELECT 1 AS old_column")
    with archive(tmp_path) as db:
        assert db.execute("SELECT old_column FROM view_llm_outputs").fetchone() == (1,)
        rebuild(db, Ingestion(), lambda: None)
        assert db.execute("SELECT output_rejected FROM view_llm_outputs").fetchall() == []


def test_output_view_matches_only_the_first_outcome_within_each_call(database):
    database.executescript("""
        UPDATE dim_tool SET name = 'prompt_llm', tool_type = 'default';
        INSERT INTO fact_tool_calls VALUES
            ('b', 'event', 'invocation', 1, 1, 'now', 'succeeded', NULL, NULL);
        INSERT INTO fact_llm_calls
            (conversation_id, call_id, tool_call_id, model_id, sequence, created_at,
             status, retries, token_input, token_output, reasoning_tokens, duration_ms, finish_reason)
        VALUES
            ('a', 'one', 'invocation', 1, 2, 'start', 'succeeded', 1, 20, 7, 2, 400, 'stop'),
            ('a', 'two', 'invocation', 1, 5, 'later', 'succeeded', 0, 40, 4, NULL, 0, NULL),
            ('b', 'one', 'invocation', 1, 2, 'other', 'succeeded', 0, NULL, NULL, NULL, NULL, NULL);
        INSERT INTO fact_messages
            (conversation_id, message_id, sequence, created_at, role, message_kind,
             action, content, tool_call_id)
        VALUES
            ('a', 'unrelated', 3, 'now', 'error', 'error', NULL, '', NULL),
            ('a', 'reply', 6, 'now', 'assistant', 'assistant_action', 'stop', '', 'invocation'),
            ('a', 'late', 7, 'now', 'error', 'error', NULL, '', 'invocation'),
            ('b', 'reply', 4, 'now', 'error', 'error', NULL, '', 'invocation');
    """)
    assert database.execute(
        """SELECT conversation_id, created_at, action, provider_retries, reprompts,
                  output_rejected, tokens_per_second
           FROM view_llm_outputs ORDER BY conversation_id, created_at"""
    ).fetchall() == [
        ("a", "later", "stop", 0, 0, 0, None),
        ("a", "start", None, 1, 0, None, 17.5),
        ("b", "other", None, 0, 0, 1, None),
    ]
    database.execute("""
        INSERT INTO fact_messages
        VALUES ('a', 'correction', 4, 'now', 'error', 'error', NULL, NULL, '', 'invocation')
    """)
    assert database.execute(
        "SELECT * FROM view_llm_outputs WHERE created_at = 'start'"
    ).fetchone() == (
        "a", "Review", "agent", "root", "agent", "now", "start", "endpoint", "model",
        "prompt_llm", "default", None, 20, 7, 2, 400, 17.5, "stop", 1, 0, 1,
    )
    assert database.execute(
        """SELECT reprompts, typeof(output_rejected), typeof(reprompts)
           FROM view_llm_outputs WHERE action = 'stop'"""
    ).fetchone() == (1, "integer", "integer")


def test_targeted_maintenance_preserves_unrelated_totals(database):
    database.execute("INSERT INTO dim_tool VALUES (2, 'other', 'active', 4)")
    database.execute("INSERT INTO raw_projects VALUES ('other', 'Other', 1)")
    database.execute("INSERT INTO dim_project VALUES ('other', 'Other', 1, 'earlier')")
    database.execute("UPDATE dim_tool SET observed_llm_calls = 5 WHERE tool_id = 1")
    assert tool_counts(database, "a") == {1: 0}
    assert tool_counts(database, "b") == {}
    apply_tool_deltas(database, {1: -2})
    refresh_project(database, "project")
    assert database.execute(
        "SELECT observed_llm_calls FROM dim_tool ORDER BY tool_id"
    ).fetchall() == [(3,), (4,)]
    assert database.execute(
        "SELECT first_conversation_at FROM dim_project ORDER BY project_id"
    ).fetchall() == [("earlier",), ("now",)]
