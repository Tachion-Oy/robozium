import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
from threading import Lock

import pytest
from PIL import Image, ImageChops
from pydantic import ValidationError
from roboz.runtime import EventPipe
from roboz.shed.sandbox import PermissionPolicy, Sandbox

from robozium.analytics import EVALUATIONS
from robozium.analytics.chart import render_chart
from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database.connection import archive
from robozium.analytics.plot import Plot, plot_evaluations
from robozium.analytics.query import EvaluationsContext, Query, query_evaluations


@pytest.fixture
def context(tmp_path):
    sandbox = Sandbox(tmp_path, projects="workspaces").for_project("review")
    sandbox.project.mkdir(parents=True)
    with archive(tmp_path):
        pass
    return EvaluationsContext(AnalyticsContext(sandbox, tmp_path, EventPipe(), Lock()))


def chart(context, sql="SELECT 'A' AS model, 1 AS count"):
    result = query_evaluations(context)(Query(sql=sql), [])
    return Plot(filename="summary.png", result_id=result.result_id, title="Corrections",
                chart="bar", x="model", y="count")


def test_complete_snapshot_survives_database_change_and_concurrent_saves(context, tmp_path, outputs):
    request = chart(context, """
        WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i < 21)
        SELECT i AS model, CASE WHEN i = 21 THEN 100 END AS count FROM n
    """)
    expected = render_chart(request, context.latest)
    with archive(tmp_path) as db, db:
        db.execute(f"DROP VIEW {outputs}")
    save = plot_evaluations(context)
    with ThreadPoolExecutor(max_workers=2) as pool:
        paths = {result.path for result in pool.map(lambda _: save(request, []), range(2))}
    assert paths == {
        f"workspaces/review/{EVALUATIONS}/summary.png",
        f"workspaces/review/{EVALUATIONS}/summary-2.png",
    }
    for path in paths:
        with Image.open(tmp_path / path) as image, Image.open(BytesIO(expected)) as reference:
            assert image.format == "PNG"
            assert not ImageChops.difference(image.convert("RGB"), reference.convert("RGB")).getbbox()


def test_hud_chart_keeps_plotted_fields_and_suffix_on_collision(context, tmp_path):
    request = chart(context, """
        SELECT 'Zulu' AS model, 0 AS count, 'unplotted' AS other
        UNION ALL SELECT 'Alpha', NULL, 'unplotted'
    """)
    request.filename = "summary.chart.json"
    save = plot_evaluations(context)
    for name in ("summary", "summary-2"):
        path = save(request, []).path
        assert path == f"workspaces/review/{EVALUATIONS}/{name}.chart.json"
        assert json.loads((tmp_path / path).read_bytes()) == {
            "version": 1, "chart": "bar", "title": "Corrections", "hue": None,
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
    "../escape.chart.json", "other.json", ".chart.json",
    "../escape.png", "/absolute.png", "other.txt", "a\\b.png", ".hidden.png", "a.png\x00.png",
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
    target = tmp_path / "outside.png"
    (folder / request.filename).symlink_to(target)
    assert save(request, []).path.endswith("/summary-2.png")
    assert not target.exists()
