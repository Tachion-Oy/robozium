"""Validate HUD chart snapshots and change only their presentation."""

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, FiniteFloat
from roboz.models import Empty

from .chart import Caption, _label
from .query import MAX_ROWS

Label = Annotated[str, AfterValidator(_label)]
Orientation = Literal["horizontal", "vertical"]
BarMode = Literal["grouped", "stacked", "percent"]
Sample = Annotated[int, Field(ge=0, lt=2**53)]
Value = int | FiniteFloat | None
Point = tuple[int, Value] | tuple[int, Value, Sample | None]


class Revision(Empty, extra="forbid"):
    path: str
    title: Label | None = None
    caption: Caption | None = None
    x_label: Label | None = None
    y_label: Label | None = None
    orientation: Orientation | None = None
    bar_mode: BarMode | None = None


class Series(BaseModel, strict=True, extra="forbid"):
    name: Literal[""] | Label
    segment: Label | None = None
    points: list[Point] = Field(min_length=1, max_length=1000)


class SavedChart(BaseModel, strict=True, extra="forbid"):
    version: Literal[3]
    chart: Literal["line", "bar"]
    title: Label
    x_label: Label
    y_label: Label
    hue: Label | None
    orientation: Orientation | None
    bar_mode: BarMode | None
    segment: Label | None
    caption: Caption | None = None
    queried_at: str | None = Field(
        default=None, pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$",
    )
    x: list[Label] = Field(min_length=1, max_length=1000)
    series: list[Series] = Field(min_length=1, max_length=64)

    def validate_snapshot(self) -> None:
        for key in ("caption", "queried_at"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError
        if self.queried_at is not None:
            datetime.fromisoformat(self.queried_at)
        self.check_layout()
        self._validate_axis()
        self._validate_series()

    def _validate_axis(self) -> None:
        if self.chart == "line":
            times = [datetime.fromisoformat(t) for t in self.x
                     if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", t)]
            if len(times) != len(self.x) or times != sorted(set(times)) or self.segment:
                raise ValueError
        elif len(self.x) > 24 or len(set(self.x)) != len(self.x):
            raise ValueError

    def _validate_series(self) -> None:
        names = {s.name for s in self.series}
        parts = {s.segment for s in self.series}
        keys = {(s.name, s.segment) for s in self.series}
        if len(names) > 8 or len(parts) > 8 or len(keys) != len(self.series):
            raise ValueError
        observed: set[int] = set()
        measured = False
        if sum(len(s.points) for s in self.series) > (120 if self.chart == "bar" else MAX_ROWS):
            raise ValueError
        for item in self.series:
            if bool(item.name) != bool(self.hue) or bool(item.segment) != bool(self.segment):
                raise ValueError
            if "segment" in item.model_fields_set and item.segment is None:
                raise ValueError
            previous = -1
            for index, value, *_ in item.points:
                if index <= previous:
                    raise ValueError
                previous = index
                observed.add(index)
                if value is not None:
                    if self.segment and value < 0:
                        raise ValueError
                    measured = True
        if not measured or observed != set(range(len(self.x))):
            raise ValueError

    def check_layout(self) -> None:
        if self.chart == "line":
            if self.orientation or self.bar_mode:
                raise ValueError("Only bars support orientation and bar_mode.")
        elif not self.orientation or not self.bar_mode or (self.bar_mode != "grouped" and not self.segment):
            raise ValueError("Stacked and percent layouts require saved segments.")


def revise_document(data: bytes, request: Revision) -> bytes | None:
    try:
        chart = SavedChart.model_validate_json(data)
        chart.validate_snapshot()
    except (ValueError, OverflowError):
        raise ValueError("Invalid or unsupported evaluation chart.") from None
    changes = request.model_dump(exclude={"path"}, exclude_none=True)
    revised = chart.model_copy(update=changes)
    if revised == chart:
        return None
    revised.check_layout()
    return revised.model_dump_json(exclude_unset=True).encode()
