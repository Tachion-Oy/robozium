"""Prepare SQL observations for the HUD or a standalone PNG export."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime, time
from io import BytesIO
from threading import Lock
from typing import TYPE_CHECKING, Final, Literal

from roboz.models import Empty

from .query import Snapshot

if TYPE_CHECKING:
    from matplotlib.axes import Axes

_RENDER: Final = Lock()
CROWDED: Final = "Chart too crowded. Shorten labels or narrow the comparison in SQL."


class Chart(Empty, extra="forbid"):
    chart: Literal["line", "bar"]
    x: str
    y: str
    hue: str | None = None
    title: str
    x_label: str | None = None
    y_label: str | None = None


def _label(value: object, limit: int = 40) -> str:
    if value is None or not str(value).strip():
        raise ValueError("Supply non-empty labels. Use coalesce in SQL for missing categories.")
    text = str(value)
    if len(text) > limit or not text.isprintable():
        raise ValueError(CROWDED)
    return text


def _category(value: object, seen: dict[str, object], limit: int = 40) -> str:
    label = _label(value, limit)
    if seen.setdefault(label, value) != value:
        raise ValueError(f"Ambiguous label {label!r}. Give distinct categories unique labels in SQL.")
    return label


def _time(value: object) -> datetime:
    try:
        if isinstance(value, str) and len(value) >= 10:
            when = datetime.fromisoformat(value)
            return when.astimezone(UTC) if when.tzinfo else when.replace(tzinfo=UTC)
    except (ValueError, OverflowError):
        pass
    raise ValueError("Use ISO dates or timestamps for line charts, e.g. date(created_at).")


@dataclass
class _Observations:
    series: dict[str, dict[str | datetime, float]]
    categories: dict[str, int]
    times: set[datetime]


def _observations(
    spec: Chart, snapshot: Snapshot, *, category_limit: int, hue_limit: int,
) -> _Observations:
    data = json.loads(snapshot.data)
    columns = data["columns"]
    if not data["rows"]:
        raise ValueError("No matching rows. Broaden the query.")
    for name in (spec.x, spec.y, spec.hue):
        if name is not None and columns.count(name) != 1:
            raise ValueError(f"Select a unique result column for {name!r}. Use SQL aliases.")
    x, y = columns.index(spec.x), columns.index(spec.y)
    hue = columns.index(spec.hue) if spec.hue is not None else None
    times: set[datetime] = set()
    series: dict[str, dict[str | datetime, float]] = {}
    categories: dict[str, int] = {}
    group_labels: dict[str, object] = {}
    x_labels: dict[str, object] = {}
    for row in data["rows"]:
        group = _category(row[hue], group_labels, hue_limit) if hue is not None else ""
        points = series.setdefault(group, {})
        key = _time(row[x]) if spec.chart == "line" else _category(row[x], x_labels, category_limit)
        if isinstance(key, datetime):
            times.add(key)
        else:
            categories.setdefault(key, len(categories))
        if key in points:
            raise ValueError("Duplicate X within a series. Aggregate explicitly in SQL.")
        value = row[y]
        if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value)):
            raise ValueError("Use a finite numeric Y column, with NULL for missing values.")
        points[key] = math.nan if value is None else value

    if (
        len(times) > 1000 or len(series) > 8
        or len(categories) > 24 or len(categories) * len(series) > 60
    ):
        raise ValueError(CROWDED)
    if not any(math.isfinite(v) for points in series.values() for v in points.values()):
        raise ValueError("All measurements unavailable. Select a different metric or scope.")

    return _Observations(series, categories, times)


def chart_document(spec: Chart, snapshot: Snapshot) -> bytes:
    """Store only plotted fields. An omitted point differs from an explicit NULL gap."""
    observations = _observations(spec, snapshot, category_limit=256, hue_limit=256)
    keys: list[str | datetime] = list(observations.categories)
    keys.extend(sorted(observations.times))
    document = {
        "version": 1,
        "chart": spec.chart,
        "title": _label(spec.title, 256),
        "x_label": _label(spec.x if spec.x_label is None else spec.x_label, 256),
        "y_label": _label(spec.y if spec.y_label is None else spec.y_label, 256),
        "hue": _label(spec.hue, 256) if spec.hue is not None else None,
        "x": [k.isoformat().replace("+00:00", "Z") if isinstance(k, datetime) else k for k in keys],
        "series": [
            {
                "name": name,
                "points": [
                    (index, None if math.isnan(points[key]) else points[key])
                    for index, key in enumerate(keys) if key in points
                ],
            }
            for name, points in observations.series.items()
        ],
    }
    return json.dumps(document, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()


def _draw(ax: Axes, spec: Chart, snapshot: Snapshot) -> None:
    data = _observations(spec, snapshot, category_limit=40, hue_limit=30)
    _plot(ax, spec, data.series, data.categories, data.times)


def _plot(
    ax: Axes, spec: Chart, series: dict[str, dict[str | datetime, float]],
    categories: dict[str, int], times: set[datetime],
) -> None:
    import seaborn as sns
    from matplotlib.dates import AutoDateLocator, ConciseDateFormatter, date2num

    ax.set_title(_label(spec.title, 80), loc="left", fontsize=18, weight="bold", pad=20)
    ax.set_xlabel(_label(spec.x if spec.x_label is None else spec.x_label), labelpad=10)
    ax.set_ylabel(_label(spec.y if spec.y_label is None else spec.y_label), labelpad=10)
    ax.grid(axis="x", visible=False)
    sns.despine(ax=ax, left=True, bottom=True)
    colors = sns.color_palette("colorblind", len(series))
    handles = []
    for i, points in enumerate(series.values()):
        if spec.chart == "line":
            dates = sorted(t for t in times if t in points)
            line, = ax.plot(date2num(dates), [points[t] for t in dates], color=colors[i],
                            linewidth=2.5, marker="o", markersize=5 if len(dates) < 80 else 2)
            handles.append(line)
        else:
            width = 0.8 / len(series)
            positions = [j - 0.4 + (i + 0.5) * width for j in categories.values()]
            values = [points.get(k, math.nan) for k in categories]
            handles.append(ax.bar(positions, values, width, color=colors[i]))
            for k, position in zip(categories, positions):
                if k in points and math.isnan(points[k]):
                    ax.text(position, 0.01, "N/A", transform=ax.get_xaxis_transform(),
                            ha="center", va="bottom",
                            rotation=90 if len(categories) * len(series) > 12 else 0, size=11)
    if categories:
        rotate = len(categories) * max(map(len, categories)) > 48
        ax.set_xticks(list(categories.values()), list(categories),
                      rotation=90 if rotate else 0)
        ax.set_xlim(-0.5, len(categories) - 0.5)
        ax.axhline(0, color="#8798aa", linewidth=1)
        if ax.dataLim.ymin == ax.dataLim.ymax == 0:
            ax.set_ylim(bottom=0, top=1)
    else:
        if len(times) == 1:
            t = next(iter(times))
            day = float(date2num(t))
            ax.set_xlim(day - 1, day + 1)
            ax.set_xticks([day], [t.isoformat(sep=" ")])
        elif (max(times) - min(times)).days < 7 and all(t.time() == time.min for t in times):
            days = sorted(times)
            ax.set_xticks(date2num(days), [t.date().isoformat() for t in days],
                          rotation=45 if len(days) > 4 else 0)
        else:
            locator = AutoDateLocator(minticks=3, maxticks=8)
            ax.xaxis.set_major_locator(locator)
            ax.xaxis.set_major_formatter(ConciseDateFormatter(locator))
    if spec.hue is not None:
        ax.legend(handles, list(series), title=_label(spec.hue), loc="upper left",
                  bbox_to_anchor=(1, 1), frameon=False)


def render_chart(spec: Chart, snapshot: Snapshot) -> bytes:
    """Serialize lazy imports, style changes and rasterization across runs."""
    with _RENDER:
        import seaborn as sns
        from matplotlib import rc_context
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        with sns.axes_style("whitegrid"), rc_context({
            "text.usetex": False, "text.parse_math": False, "font.size": 12,
            "figure.constrained_layout.w_pad": 0.22, "figure.constrained_layout.h_pad": 0.2,
            "grid.color": "#e1e7ee", "text.color": "#172f40",
        }):
            figure = Figure(figsize=(12, 8), dpi=120, layout="constrained", facecolor="white")
            canvas = FigureCanvasAgg(figure)
            try:
                ax = figure.subplots()
                _draw(ax, spec, snapshot)
                output = BytesIO()
                canvas.print_png(output)
                bounds = ax.get_tightbbox(canvas.get_renderer())
                if (bounds is None or ax.bbox.width < 600 or ax.bbox.height < 400 or
                        bounds.width > figure.bbox.width or bounds.height > figure.bbox.height):
                    raise ValueError(CROWDED)
                return output.getvalue()
            finally:
                figure.clear()
