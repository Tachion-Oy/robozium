"""Serialize the plotted fields of an evaluation query for the HUD."""

import json
import math
from datetime import UTC, datetime
from typing import Annotated, Final, Literal

from pydantic import AfterValidator
from roboz.models import Empty

from .query import Snapshot

CROWDED: Final = "Chart too crowded. Shorten labels or narrow the comparison in SQL."


def _caption(text: str) -> str:
    if not text.strip() or len(text) > 1024 or not text.isprintable():
        raise ValueError("Use a nonempty caption of up to 1024 printable characters.")
    return text


Caption = Annotated[str, AfterValidator(_caption)]


class Chart(Empty, extra="forbid"):
    chart: Literal["line", "bar"]
    x: str
    y: str
    hue: str | None = None
    orientation: Literal["horizontal", "vertical"] | None = None
    bar_mode: Literal["grouped", "stacked", "percent"] | None = None
    segment: str | None = None
    title: str
    caption: Caption | None = None
    x_label: str | None = None
    y_label: str | None = None


def _label(value: object) -> str:
    if value is None or not str(value).strip():
        raise ValueError("Supply non-empty labels. Use coalesce in SQL for missing categories.")
    text = str(value)
    if len(text) > 256 or not text.isprintable():
        raise ValueError(CROWDED)
    return text


def _category(value: object, seen: dict[str, object]) -> str:
    label = _label(value)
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


def chart_document(spec: Chart, snapshot: Snapshot) -> bytes:
    """An omitted point differs from an explicit NULL gap."""
    data = json.loads(snapshot.data)
    columns = data["columns"]
    if not data["rows"]:
        raise ValueError("No matching rows. Broaden the query.")
    bars = spec.chart == "bar"
    if not bars and any(v is not None for v in (spec.orientation, spec.bar_mode, spec.segment)):
        raise ValueError("Only bars support orientation, bar_mode and segment.")
    if spec.bar_mode in ("stacked", "percent") and spec.segment is None:
        raise ValueError("Select an additive segment column for stacks.")
    sample = f"{spec.y}_n" if f"{spec.y}_n" in columns else None
    for name in (spec.x, spec.y, spec.hue, spec.segment, sample):
        if name is not None and columns.count(name) != 1:
            raise ValueError(f"Select a unique result column for {name!r}. Use SQL aliases.")
    x, y = columns.index(spec.x), columns.index(spec.y)
    hue = columns.index(spec.hue) if spec.hue is not None else None
    segment = columns.index(spec.segment) if spec.segment is not None else None
    count = columns.index(sample) if sample is not None else None
    times: set[datetime] = set()
    series: dict[tuple[str, str | None], dict[str | datetime, list[float | None]]] = {}
    parts: dict[str, object] = {}
    group_labels: dict[str, object] = {}
    x_labels: dict[str, object] = {}
    for row in data["rows"]:
        group = _category(row[hue], group_labels) if hue is not None else ""
        part = _category(row[segment], parts) if segment is not None else None
        points = series.setdefault((group, part), {})
        key = _time(row[x]) if spec.chart == "line" else _category(row[x], x_labels)
        if isinstance(key, datetime):
            times.add(key)
        if key in points:
            raise ValueError("Duplicate X within a series. Aggregate explicitly in SQL.")
        value = row[y]
        if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value)):
            raise ValueError("Use a finite numeric Y column, with NULL for missing values.")
        if segment is not None and value is not None and value < 0:
            raise ValueError("Use nonnegative additive measurements for segments.")
        points[key] = [value]
        if count is not None:
            n = row[count]
            if n is not None and (type(n) is not int or not 0 <= n < 2**53):
                raise ValueError("Use a nonnegative integer sample count.")
            points[key].append(n)

    if (
        len(times) > 1000 or len(group_labels) > 8 or len(parts) > 8
        or len(x_labels) > 24 or (bars and len(data["rows"]) > 120)
    ):
        raise ValueError(CROWDED)
    if not any(v[0] is not None for points in series.values() for v in points.values()):
        raise ValueError("All measurements unavailable. Select a different metric or scope.")

    keys: list[str | datetime] = sorted(times) if times else list(x_labels)
    document = {
        "version": 3,
        **({"caption": spec.caption} if spec.caption is not None else {}),
        **({"queried_at": data["queried_at"]} if "queried_at" in data else {}),
        "orientation": (spec.orientation or "horizontal") if bars else None,
        "bar_mode": (spec.bar_mode or "grouped") if bars else None,
        "segment": _label(spec.segment) if segment is not None else None,
        "chart": spec.chart,
        "title": _label(spec.title),
        "x_label": _label(spec.x if spec.x_label is None else spec.x_label),
        "y_label": _label(spec.y if spec.y_label is None else spec.y_label),
        "hue": _label(spec.hue) if spec.hue is not None else None,
        "x": [k.isoformat().replace("+00:00", "Z") if isinstance(k, datetime) else k for k in keys],
        "series": [
            {
                "name": name,
                **({"segment": part} if part is not None else {}),
                "points": [(i, *points[key]) for i, key in enumerate(keys) if key in points],
            }
            for (name, part), points in series.items()
        ],
    }
    return json.dumps(document, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()
