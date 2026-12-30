import json

import pytest

from robozium.analytics.chart import Chart, chart_document
from robozium.analytics.query import Snapshot

BAR = Chart(chart="bar", x="model", y="pct", title="Rejections", y_label="Rate (%)")
LINE = Chart(chart="line", x="day", y="pct", hue="model", title="Daily rates")


def snapshot(*rows, columns=("day", "model", "pct")):
    return Snapshot("test", json.dumps(dict(columns=columns, rows=rows, queried_at="2026-03-04T10:12:34Z")))


@pytest.mark.parametrize("caption", ["  ", "two\nlines", "a" * 1025])
def test_invalid_caption(caption):
    with pytest.raises(ValueError, match="caption"):
        Chart(**{**BAR.model_dump(), "caption": caption})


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


def test_grouped_bars_keep_query_order_and_sparse_values():
    spec = BAR.model_copy(update={"hue": "day"})
    data = snapshot(("d1", "Y", 7), ("d2", "X", 0), ("d2", "Y", None))
    doc = json.loads(chart_document(spec, data))
    assert doc["x"] == ["Y", "X"]
    assert doc["y_label"] == "Rate (%)"
    assert doc["series"] == [
        {"name": "d1", "points": [[0, 7]]},
        {"name": "d2", "points": [[0, None], [1, 0]]},
    ]


@pytest.mark.parametrize("spec,data,error", [
    (BAR, snapshot(), "No matching"),
    (BAR, snapshot((1, "X" * 257, 1)), "crowded"),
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
        chart_document(spec, data)


def test_twenty_week_grouped_stacks_preserve_counts_and_segment_identity():
    spec = Chart(chart="bar", x="week", hue="model", segment="outcome", y="calls",
                 orientation="vertical", bar_mode="percent", title="Weekly outcomes")
    data = snapshot(*[(week, model, outcome, value, 10)
                      for week in range(20) for model in ("A", "B")
                      for outcome, value in (("accepted", 10), ("rejected", 0))],
                    columns=["week", "model", "outcome", "calls", "calls_n"])
    doc = json.loads(chart_document(spec, data))
    assert doc["orientation"] == "vertical" and doc["bar_mode"] == "percent"
    assert doc["segment"] == "outcome" and len(doc["series"]) == 4
    assert doc["series"][1] == {
        "name": "A", "segment": "rejected", "points": [[i, 0, 10] for i in range(20)],
    }


@pytest.mark.parametrize("spec,error", [
    (LINE.model_copy(update={"orientation": "horizontal"}), "Only bars"),
    (BAR.model_copy(update={"bar_mode": "stacked"}), "segment"),
    (BAR.model_copy(update={"segment": "day"}), "nonnegative"),
])
def test_incompatible_presentations(spec, error):
    with pytest.raises(ValueError, match=error):
        chart_document(spec, snapshot(("2026-01-01", "A", -1)))


def test_capacity_counts_observations_and_limits_samples():
    spec = BAR.model_copy(update={"hue": "day"})
    sparse = [(i % 8, i % 23, 1) for i in range(121)]
    chart_document(spec, snapshot(*sparse[:-1]))
    with pytest.raises(ValueError, match="crowded"):
        chart_document(spec, snapshot(*sparse))
    with pytest.raises(ValueError, match="sample"):
        chart_document(BAR, snapshot(("A", 5, -1), columns=["model", "pct", "pct_n"]))
