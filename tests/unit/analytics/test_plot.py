import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Lock

import pytest
from pydantic import ValidationError
from roboz.runtime import EventPipe
from roboz.shed.sandbox import PermissionPolicy, Sandbox

from robozium.analytics import EVALUATIONS
from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database.connection import archive
from robozium.analytics.plot import Plot, plot_evaluations, revise_evaluation_chart
from robozium.analytics.query import EvaluationsContext, Query, query_evaluations
from robozium.analytics.revision import Revision


@pytest.fixture
def context(tmp_path):
    sandbox = Sandbox(tmp_path, projects="workspaces").for_project("review")
    sandbox.project.mkdir(parents=True)
    with archive(tmp_path):
        pass
    return EvaluationsContext(AnalyticsContext(sandbox, tmp_path, EventPipe(), Lock()))


def chart(context, sql="SELECT 'A' AS model, 1 AS count"):
    result = query_evaluations(context)(Query(value=sql), [])
    return Plot(filename="summary.chart.json", result_id=result.result_id, title="Corrections",
                chart="bar", x="model", y="count")


def test_complete_snapshot_survives_database_change_and_concurrent_saves(context, tmp_path, outputs):
    request = chart(context, """
        WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i < 21)
        SELECT i AS model, CASE WHEN i = 21 THEN 100 END AS count FROM n
    """)
    with archive(tmp_path) as db, db:
        db.execute(f"DROP VIEW {outputs}")
    save = plot_evaluations(context)
    with ThreadPoolExecutor(max_workers=2) as pool:
        paths = {result.path for result in pool.map(lambda _: save(request, []), range(2))}
    assert paths == {
        f"workspaces/review/{EVALUATIONS}/summary.chart.json",
        f"workspaces/review/{EVALUATIONS}/summary-2.chart.json",
    }
    for path in paths:
        doc = json.loads((tmp_path / path).read_bytes())
        assert doc["x"] == [str(i) for i in range(1, 22)]
        assert doc["series"][0]["points"][-1] == [20, 100]


def test_hud_chart_keeps_plotted_fields_and_suffix_on_collision(context, tmp_path):
    request = chart(context, """
        SELECT 'Zulu' AS model, 0 AS count, 'unplotted' AS other
        UNION ALL SELECT 'Alpha', NULL, 'unplotted'
    """)
    request.caption = "Rejected outputs per model."
    save = plot_evaluations(context)
    for name in ("summary", "summary-2"):
        path = save(request, []).path
        assert path == f"workspaces/review/{EVALUATIONS}/{name}.chart.json"
        assert json.loads((tmp_path / path).read_bytes()) == {
            "version": 3, "orientation": "horizontal", "bar_mode": "grouped", "segment": None,
            "caption": request.caption, "queried_at": json.loads(context.latest.data)["queried_at"],
            "chart": "bar", "title": "Corrections", "hue": None,
            "x_label": "model", "y_label": "count", "x": ["Zulu", "Alpha"],
            "series": [{"name": "", "points": [[0, 0], [1, None]]}],
        }


def test_stale_and_cross_run_ids(context):
    request = chart(context)
    other = EvaluationsContext(context.analytics)
    chart(other)
    assert "latest" in plot_evaluations(other)(request, []).error
    chart(context)
    assert "latest" in plot_evaluations(context)(request, []).error
    assert not context.analytics.sandbox.artifact(EVALUATIONS).exists()


@pytest.mark.parametrize("filename", [
    "summary.png", "other.json", ".chart.json", "../escape.chart.json", "/absolute.chart.json",
    "a\\b.chart.json", ".hidden.chart.json", "a\x00.chart.json", "x" * 210 + ".chart.json",
])
def test_invalid_filenames_leave_no_files(context, filename):
    request = chart(context).model_copy(update={"filename": filename})
    assert "filename" in plot_evaluations(context)(request, []).error
    assert not context.analytics.sandbox.artifact(EVALUATIONS).exists()


def test_invalid_plot_leaves_no_files(context):
    request = chart(context)
    with pytest.raises(ValidationError):
        Plot(**request.model_dump(), python="print(1)")
    request.y = "absent"
    assert "absent" in plot_evaluations(context)(request, []).error
    assert not context.analytics.sandbox.artifact(EVALUATIONS).exists()


def test_project_create_policy(context, tmp_path):
    class ReadOnly(Sandbox):
        def permissions(self):
            return PermissionPolicy(base=self.root)

    sandbox = ReadOnly(tmp_path, scope="review")
    context.analytics = replace(context.analytics, sandbox=sandbox)
    assert "Denied" in plot_evaluations(context)(chart(context), []).error
    assert not sandbox.artifact(EVALUATIONS).exists()


def test_plots_do_not_follow_links(context, tmp_path):
    folder = context.analytics.sandbox.project / EVALUATIONS
    folder.symlink_to(tmp_path)
    save = plot_evaluations(context)
    request = chart(context)
    assert save(request, []).error
    folder.unlink()
    folder.mkdir()
    target = tmp_path / "outside.chart.json"
    (folder / request.filename).symlink_to(target)
    assert save(request, []).path.endswith("/summary-2.chart.json")
    assert not target.exists()


def test_bar_and_line_reuse_saved_values_after_archive_changes(context, tmp_path, outputs):
    request = chart(context, f"SELECT '2026-12-28' AS model, count(*) AS count FROM {outputs}")
    save = plot_evaluations(context)
    bar = save(request, [])
    with archive(tmp_path) as db, db:
        db.execute(f"DROP VIEW {outputs}")
        db.execute(f"CREATE VIEW {outputs} AS SELECT 1")
    line = save(request.model_copy(update={"chart": "line"}), [])
    for result in (bar, line):
        assert json.loads((tmp_path / result.path).read_bytes())["series"][0]["points"] == [[0, 0]]


def test_revise_in_another_run_without_database(context, tmp_path):
    request = chart(context, """
        SELECT 'A' AS model, 'yes' AS part, 1 AS count, 3 AS count_n
        UNION ALL SELECT 'B', 'no', NULL, 0
    """)
    request.segment = "part"
    path = plot_evaluations(context)(request, []).path
    original = (tmp_path / path).read_bytes()
    later = EvaluationsContext(replace(context.analytics, tool_data_dir=tmp_path / "missing"))
    revise = revise_evaluation_chart(later)
    changes = dict(title="Share", caption="Share by model.", x_label="Model", y_label="Calls",
                   orientation="vertical", bar_mode="percent")
    for suffix in ("-2", "-3"):
        result = revise(Revision(path=path, **changes), [])
        assert result.path == path.replace("summary", "summary" + suffix)
        assert json.loads((tmp_path / result.path).read_bytes()) == json.loads(original) | changes
        assert revise(Revision(path=result.path, **changes), []).path == result.path
    assert (tmp_path / path).read_bytes() == original
    assert not later.analytics.tool_data_dir.exists()


def test_line_revision_preserves_ticks_and_refuses_bar_options(context, tmp_path):
    request = chart(context, "SELECT '2026-03-01' AS model, 2 AS count")
    request.chart = "line"
    path = plot_evaluations(context)(request, []).path
    revise = revise_evaluation_chart(context)
    assert revise(Revision(path=path, orientation="horizontal"), []).error
    result = revise(Revision(path=path, x_label="Day"), [])
    original = json.loads((tmp_path / path).read_bytes())
    assert json.loads((tmp_path / result.path).read_bytes()) == original | {"x_label": "Day"}


def test_revision_rejects_bad_snapshots(context, tmp_path):
    path = plot_evaluations(context)(chart(context), []).path
    file = tmp_path / path
    original = json.loads(file.read_bytes())
    revise = revise_evaluation_chart(context)
    assert revise(Revision(path=path, bar_mode="stacked"), []).error
    for change in ({"version": 1}, {"version": 2}, {"version": 4}, {"sql": "SELECT 1"},
                   {"queried_at": "bad"}, {"x": ["A", "A"]},
                   {"series": [{"name": "", "points": [[1, 1]]}]}, {"bar_mode": "stacked"}):
        file.write_text(json.dumps(original | change))
        assert revise(Revision(path=path, bar_mode="grouped", title="New"), []).error
    file.write_text("{")
    assert revise(Revision(path=path, title="New"), []).error
    assert list(file.parent.iterdir()) == [file]


def test_revision_rejects_unsafe_paths(context, tmp_path):
    path = plot_evaluations(context)(chart(context), []).path
    file = tmp_path / path
    revise = revise_evaluation_chart(context)
    for source in (str(file), path.replace("review", "other"), "../" + path, "summary.chart.json"):
        assert revise(Revision(path=source, title="New"), []).error
    target = tmp_path / "outside.chart.json"
    file.rename(target)
    file.symlink_to(target)
    assert revise(Revision(path=path, title="New"), []).error
    assert list(file.parent.iterdir()) == [file]
