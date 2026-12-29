import json
import math
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import pytest
from PIL import Image

from robozium.analytics.chart import Chart, _draw, chart_document, render_chart
from robozium.analytics.query import Snapshot

BAR = Chart(chart="bar", x="model", y="pct", title=r"First $\invalid$ & <all>", y_label="Rate (%)")
LINE = Chart(chart="line", x="day", y="pct", hue="model", title="Daily rates")


def snapshot(*rows, columns=("day", "model", "pct")):
    return Snapshot("test", json.dumps(dict(columns=columns, rows=rows)))


def draw(spec, *rows):
    from matplotlib.figure import Figure

    ax = Figure().subplots()
    _draw(ax, spec, snapshot(*rows))
    return ax


def test_lines_sort_utc_dates_and_break_at_missing_measurements():
    from matplotlib.dates import date2num

    ax = draw(LINE, ("2026-03-03", "_A", 3), ("2026-03-02", "_A", None),
              ("2026-03-02T01:00+02:00", "_A", 1), ("2026-03-01", "B", 8))
    a, b = ax.lines
    assert a.get_xdata().tolist() == pytest.approx(date2num([
        "2026-03-01T23:00", "2026-03-02", "2026-03-03",
    ]), rel=0, abs=1e-8)
    first, gap, last = a.get_ydata()
    assert (first, last) == (1, 3) and math.isnan(gap)
    assert b.get_ydata().tolist() == [8] and a.get_color() != b.get_color()
    assert [t.get_text() for t in ax.legend_.texts] == ["_A", "B"]


def test_hud_series_keep_long_names_utc_order_and_explicit_gaps():
    model = "deepseek/deepseek-v4.1-flash-1214"
    data = snapshot(("2026-03-03", model, 3), ("2026-03-02", model, None),
                    ("2026-03-02T01:00+02:00", model, 1), ("2026-03-01", "B", 8))
    doc = json.loads(chart_document(LINE, data))
    assert doc["x"] == ["2026-03-01T00:00:00Z", "2026-03-01T23:00:00Z",
                        "2026-03-02T00:00:00Z", "2026-03-03T00:00:00Z"]
    assert doc["series"] == [
        {"name": model, "points": [[1, 1], [2, None], [3, 3]]},
        {"name": "B", "points": [[0, 8]]},
    ]


def test_bars_keep_query_order_and_unavailable_values():
    ax = draw(BAR, (1, "Zulu", 4), (1, "Alpha", None), (1, "Beta", 0))
    assert ax.get_ylim()[0] == 0 and ax.legend_ is None
    assert (ax.get_xlabel(), ax.get_ylabel()) == ("model", "Rate (%)")
    assert [t.get_text() for t in ax.get_xticklabels()] == ["Zulu", "Alpha", "Beta"]
    a, b, c = ax.patches
    assert a.get_height() == 4 and math.isnan(b.get_height()) and c.get_height() == 0
    assert ax.texts[0].get_text() == "N/A"


def test_missing_outer_bars_keep_their_full_category_width():
    ax = draw(BAR, (1, "A", None), (1, "B", 3), (1, "C", None))
    assert ax.get_xlim() == (-0.5, 2.5)
    assert [t.get_text() for t in ax.texts] == ["N/A", "N/A"]


def test_daily_observations_label_days_without_inventing_hourly_intervals():
    ax = draw(LINE, ("2026-03-02", "A", 2), ("2026-03-01", "A", 1))
    assert [t.get_text() for t in ax.get_xticklabels()] == ["2026-03-01", "2026-03-02"]


def test_grouped_bars_align_sparse_series():
    ax = draw(BAR.model_copy(update={"hue": "day"}), ("d1", "Y", 7),
              ("d2", "X", 3), ("d2", "Y", 5))
    assert [t.get_text() for t in ax.legend_.texts] == ["d1", "d2"]
    a, b, c, d = ax.patches
    assert [a.get_height(), c.get_height(), d.get_height()] == [7, 5, 3]
    assert math.isnan(b.get_height())
    assert a.get_facecolor() != c.get_facecolor() == d.get_facecolor()


@pytest.mark.parametrize("spec,data,error", [
    (BAR, snapshot(), "No matching"),
    (LINE, snapshot(("2026-01-01", 1, 2), ("2026-01-02", "1", 3)), "Ambiguous"),
    (BAR.model_copy(update={"hue": "day"}), snapshot(("a", 1, 2), ("b", "1", 3)), "Ambiguous"),
    (BAR, snapshot((1, "A", None)), "unavailable"),
    (BAR, snapshot((1, "A", "12")), "numeric"),
    (BAR, snapshot((1, "A", 1), (2, "A", 2)), "Aggregate"),
    (LINE, snapshot(("2026-01-01", "A", 1), ("2025-12-31T23:00-01:00", "A", 3)), "Aggregate"),
    (LINE, snapshot(("2026-02-31", "A", 1)), "ISO"),
    (LINE, snapshot((None, "A", 1)), "ISO"),
    (LINE, snapshot((1, 2), columns=["day", "pct"]), "model"),
    (BAR, snapshot((1, 2, 3), columns=["model", "pct", "pct"]), "aliases"),
    (BAR, snapshot(*[(1, i, 1) for i in range(25)]), "crowded"),
    (LINE, snapshot(*[("2026-01-01", i, 1) for i in range(9)]), "crowded"),
])
def test_actionable_errors(spec, data, error):
    with pytest.raises(ValueError, match=error):
        render_chart(spec, data)
    with pytest.raises(ValueError, match=error):
        chart_document(spec, data)


def test_concurrent_literal_png_charts_leave_no_open_figures():
    from matplotlib import pyplot as plt
    from matplotlib import rcParams

    before = plt.get_fignums(), rcParams["text.parse_math"]
    data = snapshot(("2026-02-01", r"$\unknown$ <&>", 2))
    specs = [BAR, LINE, LINE.model_copy(update={"hue": None}), BAR.model_copy(update={"hue": "day"})]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for png in pool.map(lambda spec: render_chart(spec, data), specs):
            with Image.open(BytesIO(png)) as image:
                assert image.format == "PNG" and image.size == (1440, 960)
                image.verify()
    assert (plt.get_fignums(), rcParams["text.parse_math"]) == before
