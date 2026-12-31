import json
import sqlite3
from threading import Lock

import pytest
from pydantic import ValidationError
from roboz.agent import Agent, AgentMode
from roboz.llm import MockLLMEndpoint
from roboz.models import Role
from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox
from roboz.tools import stop

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database import relations
from robozium.analytics.database.connection import archive, archive_path, read_archive
from robozium.analytics.pipeline import ingest, update_analytics
from robozium.analytics.query import EvaluationsContext, Query, query_evaluations
from robozium.analytics.skill import evaluations
from robozium.api.run_manager import chat_log_sinks


@pytest.fixture
def context(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("review")
    return EvaluationsContext(AnalyticsContext(sandbox, tmp_path, EventPipe(), Lock()))


def test_agent_corrects_query_argument_before_execution(context, tmp_path, outputs):
    sql = f"SELECT count(stream_tokens_per_second) AS samples FROM {outputs}"
    agent = Agent(
        name="reviewer",
        mode=AgentMode.AUTONOMOUS,
        tools=[stop],
        skills=[evaluations(context)],
        system_prompt="Count responses with streaming speed measurements.",
        agent_endpoint=MockLLMEndpoint([
            {"action": "evaluations", "rationale": "Load evaluations"},
            {"action": "query_evaluations", "rationale": "Count samples", "sql": sql},
            {"action": "query_evaluations", "rationale": "Correct the argument", "value": sql},
            {"action": "stop", "rationale": "Done", "value": "ok"},
        ]),
    )
    with archive(tmp_path):
        _, messages = agent.invoke()
    error, = [m.content for m in messages if m.role == Role.ERROR]
    assert "sql" in error and "extra_forbidden" in error
    result, = [json.loads(m.content) for m in messages if m.caller == "query_evaluations"]
    assert result["columns"] == ["samples"]
    assert result["preview"] == [[0]]
    assert result["result_id"] == context.latest.result_id


def test_query_rejects_unknown_arguments_even_with_a_valid_statement():
    with pytest.raises(ValidationError, match="unexpected"):
        Query(value="SELECT 1", unexpected=True)


@pytest.mark.parametrize("blank", ["", "  \n"])
def test_blank_query_explains_how_to_discover_sources(context, tmp_path, blank):
    with archive(tmp_path):
        result = query_evaluations(context)(Query(value=blank), [])
    assert "omit value" in result.error
    assert result.sources is None and result.result_id is None


def test_preview_and_snapshot_include_archived_corrections(context, outputs):
    agent = Agent(
        name="reviewer",
        mode=AgentMode.AUTONOMOUS,
        event_sinks=chat_log_sinks(context.analytics.sandbox.logs, "reviewer"),
        tools=[stop],
        system_prompt="Review the draft.",
        agent_endpoint=MockLLMEndpoint(
            ["invalid JSON", {"action": "stop", "rationale": "done", "value": "ok"}],
            model_name="editor",
        ),
    )
    agent.invoke()
    assert ingest(context.analytics).imported == 1
    sql = f"""SELECT model_name, action, reprompts, output_rejected
             FROM {outputs} ORDER BY reprompts"""
    result = query_evaluations(context)(Query(value=sql), [])
    expected = [("editor", None, 0, 1), ("editor", "stop", 1, 0)]
    assert result.preview == expected
    assert result.row_count == 2
    assert result.result_id == context.latest.result_id
    snapshot = json.loads(context.latest.data)
    assert snapshot["sql"] == sql
    assert snapshot["rows"] == [list(row) for row in expected]


def test_rebuild_and_discovery_follow_renamed_relations(context, monkeypatch):
    from robozium.analytics.database.connection import identifier
    from tests.unit.analytics.test_transform import _write_run

    for key in vars(relations):
        if key.isupper():
            monkeypatch.setattr(relations, key, identifier(f'new "{key}"'))
    _write_run(context.analytics.sandbox, "first")
    report, totals = update_analytics(context.analytics)
    assert report.imported == totals.conversations == 1
    assert not report.errors
    query = query_evaluations(context)
    assert relations.OUTPUTS in {identifier(name) for name in query(Query(), []).sources}
    result = query(Query(value=f"SELECT count(*) FROM {relations.OUTPUTS}"), [])
    assert result.preview == [(totals.llm_calls,)]


def test_reader_follows_the_writer_without_creating_or_modifying_storage(tmp_path):
    data = tmp_path / "relocated #1?data"
    with pytest.raises(FileNotFoundError), read_archive(data):
        pytest.fail("Opened a missing archive")
    assert not data.exists()
    with archive(data) as writer, read_archive(data) as reader:
        assert reader.execute("PRAGMA database_list").fetchall() == writer.execute(
            "PRAGMA database_list"
        ).fetchall()
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader.execute("CREATE TABLE forbidden (x)")


@pytest.mark.parametrize("link", ["folder", "symlink", "hardlink"])
def test_reader_rejects_linked_archives(tmp_path, link):
    path = archive_path(tmp_path)
    if link == "folder":
        path.parent.symlink_to(tmp_path)
    else:
        path.parent.mkdir()
        target = tmp_path / "other"
        target.touch()
        if link == "symlink":
            path.symlink_to(target)
        else:
            path.hardlink_to(target)
    with pytest.raises(ValueError, match="Invalid analytics"), read_archive(tmp_path):
        pytest.fail("Opened a linked archive")


def test_missing_database_and_view_are_reported_without_rebuilding(context, tmp_path, outputs):
    query = query_evaluations(context)
    request = Query(value=f"SELECT count(*) FROM {outputs}")
    assert "database is missing" in query(request, []).error
    assert not archive_path(tmp_path).parent.exists()
    with archive(tmp_path) as db, db:
        db.execute(f"DROP VIEW {outputs}")
    assert query(request, []).error
    with archive(tmp_path):
        result = query(request, [])
        assert result.preview == [(0,)]
        assert result.row_count == 1
        empty = query(Query(value=f"SELECT model_name FROM {outputs}"), [])
        assert empty.columns == ["model_name"]
        assert empty.row_count == 0 and empty.preview == []


@pytest.mark.parametrize("sql", [
    f"SELECT content FROM {relations.RAW_LOGS}",
    f"SELECT count(*) FROM main.{relations.MESSAGES}",
    f"WITH calls AS (SELECT content FROM {relations.MESSAGES}) SELECT * FROM calls",
    "SELECT * FROM sqlite_schema",
    f"SELECT * FROM pragma_table_info('{relations.MESSAGES}')",
    "SELECT load_extension('example')",
    "PRAGMA user_version",
    "ATTACH ':memory:' AS other",
    "DELETE FROM {outputs}",
    "SELECT 1; SELECT 2",
    "SELECT FROM",
])
def test_query_is_limited_to_one_read_of_evaluation_data(context, tmp_path, sql, outputs):
    with archive(tmp_path):
        result = query_evaluations(context)(Query(value=sql.format(outputs=outputs)), [])
    assert result.error and context.latest is None


def test_only_success_replaces_the_bounded_snapshot(context, tmp_path):
    with archive(tmp_path):
        query = query_evaluations(context)
        sql = """
            WITH RECURSIVE numbers(n) AS (
                VALUES(1) UNION ALL SELECT n+1 FROM numbers WHERE n < 5000
            )
            SELECT n, sum(n) OVER (ORDER BY n) AS running FROM numbers ORDER BY n
        """
        result = query(Query(value=sql), [])
        assert result.row_count == 5000
        assert result.columns == ["n", "running"]
        assert len(result.preview) == 20 and result.preview[-1] == (20, 210)
        snapshot = context.latest
        assert snapshot.result_id == result.result_id
        assert json.loads(snapshot.data)["rows"][-1] == [5000, 12502500]
        for oversized in [
            sql.replace("5000", "5001"),
            "SELECT printf('%1100000s', 'a'), printf('%1100000s', 'b')",
        ]:
            assert "aggregate" in query(Query(value=oversized), []).error
            assert context.latest is snapshot
        assert query(Query(value="SELECT 1"), []).result_id != result.result_id


@pytest.fixture
def published(tmp_path, monkeypatch):
    from robozium.analytics.database import connection

    schema = connection.schema

    def published_schema(name):
        if name != connection.EVALUATION_SCHEMA:
            return schema(name)
        return """
            CREATE TABLE IF NOT EXISTS "daily totals" (day TEXT, n INTEGER);
            CREATE VIEW IF NOT EXISTS "new""name" AS SELECT day, n * 2 AS doubled FROM "daily totals";
        """

    monkeypatch.setattr(connection, "schema", published_schema)
    with archive(tmp_path) as db, db:
        db.execute("""INSERT INTO "daily totals" VALUES ('Monday', 3)""")
        db.execute(f"CREATE VIEW private AS SELECT content FROM {relations.RAW_LOGS}")


def test_published_tables_and_views_are_discoverable_and_joinable(context, tmp_path, published):
    query = query_evaluations(context)
    sql = 'SELECT n, doubled FROM "daily totals" JOIN "new""name" USING(day)'
    assert query(Query(value=sql), []).preview == [(3, 6)]
    saved = context.latest
    assert query(Query(value=None), []).sources == {
        "daily totals": ["day", "n"], 'new"name': ["day", "doubled"],
    }
    assert query(Query(value="SELECT * FROM private"), []).error
    with archive(tmp_path) as db, db:
        db.execute('DROP VIEW "new""name"')
        db.execute('CREATE VIEW "new""name" AS SELECT * FROM private')
    assert query(Query(), []).error
    assert query(Query(value='SELECT * FROM "new""name"'), []).error
    assert context.latest is saved


def test_replaced_dependency_blocks_an_unchanged_view(context, tmp_path, published):
    with archive(tmp_path) as db, db:
        db.execute(f"""INSERT INTO {relations.RAW_LOGS} (content, sha256, source_path)
                      VALUES (X'01', 'a', 'a')""")
        db.execute('DROP TABLE "daily totals"')
        db.execute(f'''CREATE VIEW "daily totals" AS
                      SELECT CAST(content AS TEXT) AS day, 1 AS n FROM {relations.RAW_LOGS}''')
    query = query_evaluations(context)
    assert query(Query(value='SELECT day FROM "new""name"'), []).error
    assert query(Query(), []).error
    assert context.latest is None


@pytest.mark.parametrize("statistic,deepseek,glm", [
    ("median", (25, 5), (500, 60)),
    ("mean", (40, 6), (600, 60)),
    ("p95", (100, 11), (900, 80)),
])
def test_weekly_dashboard_uses_monday_utc_and_independent_samples(
    context, tmp_path, statistic, deepseek, glm,
):
    from robozium.analytics.skill import MEAN, MEDIAN, P95, WEEKLY

    sql = WEEKLY.format(metrics={"median": MEDIAN, "mean": MEAN, "p95": P95}[statistic], outputs="""(
        SELECT '2026-12-28' AS created_at, 'deepseek/flash' AS model_name, 1 AS output_rejected,
               100 AS first_content_ms, 2 AS stream_tokens_per_second
        UNION ALL SELECT '2026-12-29', 'deepseek/flash', 1, 10, NULL
        UNION ALL SELECT '2026-12-30', 'deepseek/flash', 1, 30, 11
        UNION ALL SELECT '2027-01-01', 'deepseek/flash', 1, NULL, 5
        UNION ALL SELECT '2027-01-03T23:59:59Z', 'DeepSeek/Pro', 0, NULL, NULL
        UNION ALL SELECT '2027-01-04T01:00+02:00', 'DeepSeek/Pro', NULL, 20, NULL
        UNION ALL SELECT '2026-12-28', 'z-ai/glm-5.4', 0, 400, NULL
        UNION ALL SELECT '2026-12-29', 'z-ai/glm-5.4', 0, 500, 40
        UNION ALL SELECT '2027-01-03', 'z-ai/glm-5.4', 0, 900, 80
        UNION ALL SELECT '2027-01-03', 'other', 0, 1000, 12
        UNION ALL SELECT '2027-01-04', 'z-ai/glm-5.4', NULL, NULL, NULL
    )""")
    with archive(tmp_path):
        result = query_evaluations(context)(Query(value=sql), [])
        assert result.error is None
        assert result.preview == [
            ("2026-12-28", "DeepSeek", 5, 80.0, 4, 3, *deepseek),
            ("2026-12-28", "GLM", 3, 0.0, 3, 2, *glm),
            ("2027-01-04", "GLM", 0, None, 0, 0, None, None),
        ]


def test_p95_excludes_the_highest_of_twenty_observations(context, tmp_path):
    from robozium.analytics.skill import P95, WEEKLY

    sql = WEEKLY.format(metrics=P95, outputs="""(
        WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i < 20)
        SELECT '2026-12-28' AS created_at, 'GLM' AS model_name, 0 AS output_rejected,
               i AS first_content_ms, 21-i AS stream_tokens_per_second FROM n
    )""")
    with archive(tmp_path):
        assert query_evaluations(context)(Query(value=sql), []).preview == [
            ("2026-12-28", "GLM", 20, 0.0, 20, 20, 19, 19),
        ]
