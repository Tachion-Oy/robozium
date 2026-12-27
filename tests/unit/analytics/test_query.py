import json
from threading import Lock

import pytest
from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database.connection import archive
from robozium.analytics.query import EvaluationsContext, Query, query_evaluations


@pytest.fixture
def context(tmp_path):
    sandbox = Sandbox(tmp_path).for_project("review")
    return EvaluationsContext(AnalyticsContext(sandbox, tmp_path, EventPipe(), Lock()))


def test_missing_database_and_view_are_reported_without_rebuilding(context, tmp_path):
    query = query_evaluations(context)
    request = Query(sql="SELECT count(*) FROM view_llm_outputs")
    assert "database is missing" in query(request, []).error
    assert not (tmp_path / "conversation_analytics").exists()
    with archive(tmp_path) as db, db:
        db.execute("DROP VIEW view_llm_outputs")
    assert "view_llm_outputs is missing" in query(request, []).error
    with archive(tmp_path):
        result = query(request, [])
        assert result.preview == [(0,)]
        assert result.row_count == 1
        empty = query(Query(sql="SELECT model_name FROM view_llm_outputs"), [])
        assert empty.columns == ["model_name"]
        assert empty.row_count == 0 and empty.preview == []


@pytest.mark.parametrize("sql", [
    "SELECT content FROM raw_conversations",
    "SELECT count(*) FROM main.fact_messages",
    "WITH calls AS (SELECT content FROM fact_messages) SELECT * FROM calls",
    "SELECT * FROM sqlite_schema",
    "SELECT * FROM pragma_table_info('fact_messages')",
    "SELECT load_extension('example')",
    "PRAGMA user_version",
    "ATTACH ':memory:' AS other",
    "DELETE FROM view_llm_outputs",
    "SELECT 1; SELECT 2",
    "",
])
def test_query_is_limited_to_one_read_of_evaluation_data(context, tmp_path, sql):
    with archive(tmp_path):
        result = query_evaluations(context)(Query(sql=sql), [])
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
        result = query(Query(sql=sql), [])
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
            assert "aggregate" in query(Query(sql=oversized), []).error
            assert context.latest is snapshot
        assert query(Query(sql="SELECT 1"), []).result_id != result.result_id
