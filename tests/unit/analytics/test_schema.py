import sqlite3

import pytest

from robozium.analytics.database import relations
from robozium.analytics.database.connection import (
    PRE_STREAM_TIMING_SCHEMA,
    STREAM_TIMING_VERSION,
    archive,
    archive_path,
    evaluation_sources,
    schema,
)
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
        db.executescript(f"""
            INSERT INTO {relations.RAW_PROJECTS} (project_id, name) VALUES ('project', 'Review');
            INSERT INTO {relations.PROJECT} (project_id, name) VALUES ('project', 'Review');
            INSERT INTO {relations.RAW_LOGS} (content, sha256, source_path)
                VALUES (X'01', 'first', 'a.json'), (X'02', 'second', 'b.json');
            INSERT INTO {relations.METADATA}
                VALUES ('project', 'a', 1, 6, 'Review', 'agent', 'now', NULL, 'running', 1),
                       ('project', 'b', 2, 6, 'Review', 'agent', 'now', NULL, 'running', 1);
            INSERT INTO {relations.AGENT} VALUES (1, 'agent', 'root', 'agent');
            INSERT INTO {relations.CONVERSATION}
                VALUES ('a', 1, 'project', 'now', NULL, 'running', 1),
                       ('b', 1, 'project', 'now', NULL, 'running', 1);
            INSERT INTO {relations.TOOL} VALUES (1, 'generate', 'active', 0);
            INSERT INTO {relations.MODEL} VALUES (1, 'endpoint', 'model');
            INSERT INTO {relations.TOOL_CALLS}
                VALUES ('a', 'event', 'invocation', 1, 1, 'now', 'incomplete', NULL, NULL);
        """)
        yield db
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(("table", "column", "absent"), [
    (relations.METADATA, "project_id", "missing"),
    (relations.METADATA, "raw_id", 99),
    (relations.CONVERSATION, "conversation_id", "missing"),
    (relations.CONVERSATION, "agent_id", 99),
    (relations.CONVERSATION, "project_id", "missing"),
    (relations.TOOL_CALLS, "conversation_id", "missing"),
    (relations.TOOL_CALLS, "tool_id", 99),
    (relations.MESSAGES, "conversation_id", "missing"),
    (relations.MESSAGES, "tool_call_id", "missing"),
    (relations.LLM_CALLS, "conversation_id", "missing"),
    (relations.LLM_CALLS, "tool_call_id", "missing"),
    (relations.LLM_CALLS, "model_id", 99),
])
def test_required_references_reject_null_and_nonexistent_parents(database, table, column, absent):
    if table == relations.MESSAGES:
        database.execute(f"""
            INSERT INTO {relations.MESSAGES}
            VALUES ('a', 'msg', 2, 'now', 'user', 'tool_result', NULL, 'generate', '', 'invocation')
        """)
    if table == relations.LLM_CALLS:
        database.execute(f"""
            INSERT INTO {relations.LLM_CALLS}
                (conversation_id, call_id, tool_call_id, model_id, sequence, created_at, status, retries)
            VALUES ('a', 'call', 'invocation', 1, 2, 'now', 'incomplete', 0)
        """)
    conversation = "b" if table == relations.CONVERSATION else "a"
    update = f"UPDATE {table} SET {column} = ? WHERE conversation_id = ?"
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL|message_requires_tool_call"):
        database.execute(update, (None, conversation))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute(update, (absent, conversation))


@pytest.mark.parametrize("tool_type", [None, "", "unknown"])
def test_tool_dimension_requires_a_recorded_graph_role(database, tool_type):
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL|CHECK"):
        database.execute(f"INSERT INTO {relations.TOOL} (name, tool_type) VALUES ('generate', ?)", (tool_type,))


def test_invocation_is_the_key_within_each_conversation(database):
    insert = f"INSERT INTO {relations.TOOL_CALLS} VALUES (?, ?, ?, 1, 2, 'now', 'failed', NULL, NULL)"
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL"):
        database.execute(insert, ("a", "other", None))
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        database.execute(insert, ("a", "other", "invocation"))
    database.execute(insert, ("a", "event", "second"))
    database.execute(insert, ("b", "event", "invocation"))
    assert [row[1] for row in database.execute(f"PRAGMA table_info({relations.TOOL_CALLS})") if row[5]] == [
        "conversation_id", "tool_call_id"
    ]


def test_message_and_model_cannot_use_another_conversations_invocation(database):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute(f"""
            INSERT INTO {relations.MESSAGES}
            VALUES ('b', 'msg', 2, 'now', 'error', 'error', NULL, NULL, '', 'invocation')
        """)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        database.execute(f"""
            INSERT INTO {relations.LLM_CALLS}
                (conversation_id, call_id, tool_call_id, model_id, sequence, created_at, status, retries)
            VALUES ('b', 'call', 'invocation', 1, 2, 'now', 'incomplete', 0)
        """)


def test_opening_archive_creates_schema_and_preserves_existing_dimensions(tmp_path, outputs):
    with archive(tmp_path) as db, db:
        db.execute(f"DROP VIEW {outputs}")
        db.execute(f"INSERT INTO {relations.TOOL} VALUES (44, 'generate', 'active', 12)")
        db.execute(f"INSERT INTO {relations.RAW_PROJECTS} VALUES ('p', 'Demo', 0)")
        db.execute(f"INSERT INTO {relations.PROJECT} VALUES ('p', 'Demo', 0, 'start')")
    with archive(tmp_path) as db:
        assert db.execute(f"SELECT * FROM {relations.TOOL}").fetchall() == [(44, "generate", "active", 12)]
        assert db.execute(f"SELECT * FROM {relations.PROJECT}").fetchall() == [("p", "Demo", 0, "start")]
        assert db.execute("PRAGMA index_info(messages_in_order)").fetchall()
        assert db.execute(f"SELECT * FROM {outputs}").fetchall() == []


def test_only_rebuild_replaces_existing_view_definition(tmp_path, outputs):
    with archive(tmp_path) as db, db:
        db.execute(f"DROP VIEW {outputs}")
        db.execute(f"CREATE VIEW {outputs} AS SELECT 1 AS old_column")
    with archive(tmp_path) as db:
        assert db.execute(f"SELECT old_column FROM {outputs}").fetchone() == (1,)
        rebuild(db, Ingestion(), lambda: None)
        assert db.execute(f"SELECT output_rejected FROM {outputs}").fetchall() == []


def test_output_view_matches_only_the_first_outcome_within_each_call(database, outputs):
    database.executescript(f"""
        UPDATE {relations.TOOL} SET name = 'prompt_llm', tool_type = 'default';
        INSERT INTO {relations.TOOL_CALLS} VALUES
            ('b', 'event', 'invocation', 1, 1, 'now', 'succeeded', NULL, NULL);
        INSERT INTO {relations.LLM_CALLS}
            (conversation_id, call_id, tool_call_id, model_id, sequence, created_at,
             status, retries, token_input, token_output, reasoning_tokens, duration_ms, finish_reason)
        VALUES
            ('a', 'one', 'invocation', 1, 2, 'start', 'succeeded', 1, 20, 7, 2, 400, 'stop'),
            ('a', 'two', 'invocation', 1, 5, 'later', 'succeeded', 0, 40, 4, NULL, 0, NULL),
            ('b', 'one', 'invocation', 1, 2, 'other', 'succeeded', 0, NULL, NULL, NULL, NULL, NULL);
        INSERT INTO {relations.MESSAGES}
            (conversation_id, message_id, sequence, created_at, role, message_kind,
             action, content, tool_call_id)
        VALUES
            ('a', 'unrelated', 3, 'now', 'error', 'error', NULL, '', NULL),
            ('a', 'reply', 6, 'now', 'assistant', 'assistant_action', 'stop', '', 'invocation'),
            ('a', 'late', 7, 'now', 'error', 'error', NULL, '', 'invocation'),
            ('b', 'reply', 4, 'now', 'error', 'error', NULL, '', 'invocation');
    """)
    assert database.execute(
        f"""SELECT conversation_id, created_at, action, provider_retries, reprompts,
                  output_rejected, tokens_per_second
           FROM {outputs} ORDER BY conversation_id, created_at"""
    ).fetchall() == [
        ("a", "later", "stop", 0, 0, 0, None),
        ("a", "start", None, 1, 0, None, 17.5),
        ("b", "other", None, 0, 0, 1, None),
    ]
    database.execute(f"""
        INSERT INTO {relations.MESSAGES}
        VALUES ('a', 'correction', 4, 'now', 'error', 'error', NULL, NULL, '', 'invocation')
    """)
    assert database.execute(
        f"SELECT * FROM {outputs} WHERE created_at = 'start'"
    ).fetchone() == (
        "a", "Review", "agent", "root", "agent", "now", "start", "endpoint", "model",
        "prompt_llm", "default", None, 20, 7, 2, 400, 17.5, "stop", 1, 0, 1,
        None, None, None, None, None, None,
    )
    assert database.execute(
        f"""SELECT reprompts, typeof(output_rejected), typeof(reprompts)
           FROM {outputs} WHERE action = 'stop'"""
    ).fetchone() == (1, "integer", "integer")


def test_targeted_maintenance_preserves_unrelated_totals(database):
    database.execute(f"INSERT INTO {relations.TOOL} VALUES (2, 'other', 'active', 4)")
    database.execute(f"INSERT INTO {relations.RAW_PROJECTS} VALUES ('other', 'Other', 1)")
    database.execute(f"INSERT INTO {relations.PROJECT} VALUES ('other', 'Other', 1, 'earlier')")
    database.execute(f"UPDATE {relations.TOOL} SET observed_llm_calls = 5 WHERE tool_id = 1")
    assert tool_counts(database, "a") == {1: 0}
    assert tool_counts(database, "b") == {}
    apply_tool_deltas(database, {1: -2})
    refresh_project(database, "project")
    assert database.execute(
        f"SELECT observed_llm_calls FROM {relations.TOOL} ORDER BY tool_id"
    ).fetchall() == [(3,), (4,)]
    assert database.execute(
        f"SELECT first_conversation_at FROM {relations.PROJECT} ORDER BY project_id"
    ).fetchall() == [("earlier",), ("now",)]


@pytest.mark.parametrize("endpoint,output,reasoning,last,visible,speed,ms", [
    ("openrouter", 8, 3, 300, 5, 20, 50),
    ("openrouter", 8, 0, 300, 8, 35, 200 / 7),
    ("openrouter", 8, 7, 300, 1, None, None),
    ("openrouter", 8, 3, 100, 5, None, None),
    ("openrouter", 8, None, 300, None, None, None),
    ("openrouter", 8, 9, 300, None, None, None),
    ("openrouter", None, None, 300, None, None, None),
    ("unknown", 8, 3, 300, None, None, None),
])
def test_stream_estimates(database, outputs, endpoint, output, reasoning, last, visible, speed, ms):
    database.execute(f"UPDATE {relations.MODEL} SET endpoint = ?", (endpoint,))
    database.execute(f"""
        INSERT INTO {relations.LLM_CALLS}
            (conversation_id, call_id, tool_call_id, model_id, sequence, created_at, status,
             retries, token_output, reasoning_tokens, first_content_ms, last_content_ms)
        VALUES ('a', 'one', 'invocation', 1, 2, 'start', 'succeeded', 0, ?, ?, 100, ?)
    """, (output, reasoning, last))
    assert database.execute(f"""
        SELECT first_content_ms, last_content_ms, stream_duration_ms, visible_tokens,
               stream_tokens_per_second, stream_ms_per_token FROM {outputs}
    """).fetchone() == (100, last, last - 100, visible, speed, ms)


def _install_legacy_outputs(db):
    db.execute(f"DROP VIEW {relations.OUTPUTS}")
    db.execute(f"DROP TABLE {relations.LLM_CALLS}")
    db.executescript(schema(PRE_STREAM_TIMING_SCHEMA))
    db.execute("PRAGMA user_version = 0")


def test_timing_upgrade_is_atomic_and_preserves_history(tmp_path, outputs):
    with archive(tmp_path) as db, db:
        _install_legacy_outputs(db)
        db.executescript(f"""
            INSERT INTO {relations.RAW_PROJECTS} VALUES ('p', 'Demo', 0);
            INSERT INTO {relations.PROJECT} VALUES ('p', 'Demo', 0, NULL);
            INSERT INTO {relations.RAW_LOGS} (content, sha256, source_path) VALUES (X'AB', 'a', 'x');
            INSERT INTO {relations.METADATA}
                VALUES ('p', 'c', 1, 6, 'Demo', 'agent', 'now', NULL, 'running', 0);
            INSERT INTO {relations.AGENT} VALUES (1, 'agent', 'root', 'agent');
            INSERT INTO {relations.CONVERSATION} VALUES ('c', 1, 'p', 'now', NULL, 'running', 0);
            INSERT INTO {relations.TOOL} VALUES (1, 'generate', 'active', 1);
            INSERT INTO {relations.MODEL} VALUES (1, 'openrouter', 'model');
            INSERT INTO {relations.TOOL_CALLS}
                VALUES ('c','e','a',1,1,'now','succeeded',NULL,NULL);
            INSERT INTO {relations.LLM_CALLS}
                VALUES ('c','call','a',1,2,'now','succeeded',1,10,8,2,400,'stop',NULL);
            CREATE TABLE calls_by_model (blocked INTEGER);
        """)
    with pytest.raises(sqlite3.OperationalError, match="calls_by_model"), archive(tmp_path):
        pytest.fail("Conflicting index name must abort the upgrade")
    with sqlite3.connect(archive_path(tmp_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert len(db.execute(f"SELECT * FROM {outputs}").fetchone()) == 21
        assert len(db.execute(f"SELECT * FROM {relations.LLM_CALLS}").fetchone()) == 14
        db.execute("DROP TABLE calls_by_model")
    db.close()
    with archive(tmp_path) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (STREAM_TIMING_VERSION,)
        assert evaluation_sources(db)
        assert db.execute(f"SELECT content FROM {relations.RAW_LOGS}").fetchone() == (b"\xab",)
        assert db.execute(f"""
            SELECT duration_ms, tokens_per_second, first_content_ms, last_content_ms,
                   stream_tokens_per_second FROM {outputs}
        """).fetchone() == (400, 20.0, None, None, None)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_unversioned_archive_with_timing_columns_is_adopted_once(tmp_path):
    with archive(tmp_path) as db, db:
        assert db.execute("PRAGMA user_version").fetchone() == (STREAM_TIMING_VERSION,)
        db.execute("PRAGMA user_version = 0")
    for _ in range(2):
        with archive(tmp_path) as db:
            assert db.execute("PRAGMA user_version").fetchone() == (STREAM_TIMING_VERSION,)
            assert evaluation_sources(db)


def test_migration_preserves_a_custom_view(tmp_path, outputs):
    with archive(tmp_path) as db, db:
        _install_legacy_outputs(db)
        db.execute(f"DROP VIEW {outputs}")
        db.execute(f"CREATE VIEW {outputs} AS SELECT 42 AS custom")
    with archive(tmp_path) as db:
        assert db.execute(f"SELECT custom FROM {outputs}").fetchone() == (42,)
        assert db.execute(f"SELECT first_content_ms FROM {relations.LLM_CALLS}").fetchall() == []
        with pytest.raises(ValueError, match="Rebuild"):
            evaluation_sources(db)


def test_migration_leaves_a_modified_legacy_table_unversioned(tmp_path):
    with archive(tmp_path) as db, db:
        _install_legacy_outputs(db)
        db.execute(f"ALTER TABLE {relations.LLM_CALLS} ADD COLUMN custom TEXT")
    with archive(tmp_path) as db:
        columns = [row[1] for row in db.execute(f"PRAGMA table_info({relations.LLM_CALLS})")]
        assert "custom" in columns
        assert "first_content_ms" not in columns
        assert db.execute("PRAGMA user_version").fetchone() == (0,)


def test_writer_rejects_an_unknown_schema_version(tmp_path):
    with archive(tmp_path) as db, db:
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(ValueError, match="archive version 99"), archive(tmp_path):
        pytest.fail("Opened an unsupported archive for writing")
