"""Publish evaluation charts without replacing existing snapshots."""

import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from uuid import uuid4

from roboz.models import Empty, Message
from roboz.shed.models import GuardFileSingle, GuardStatus, Operation
from roboz.shed.tools.contexts import GuardContext
from roboz.shed.tools.guard import guard_items
from roboz.tooling.decorators import factory

from . import EVALUATIONS
from .chart import Chart, chart_document
from .context import AnalyticsContext
from .query import MAX_BYTES, EvaluationsContext
from .revision import Revision, revise_document


class Plot(Chart):
    filename: str
    result_id: str


class PlotResult(Empty):
    path: str | None = None
    error: str | None = None


@contextmanager
def _directory(folder: Path, *, create: bool) -> Iterator[int]:
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    root = os.open(folder.parent, flags)
    try:
        if create:
            try:
                os.mkdir(folder.name, mode=0o700, dir_fd=root)
            except FileExistsError:
                pass
        directory = os.open(folder.name, flags, dir_fd=root)
    finally:
        os.close(root)
    try:
        yield directory
    finally:
        os.close(directory)


def _chart_stem(name: str) -> str:
    match = re.fullmatch(r"([\w-][\w.-]*)\.chart\.json", name)
    if not match:
        raise ValueError("Use a plain filename such as comparison.chart.json.")
    return match[1]


def _read(directory: int, name: str) -> bytes:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Expected a regular chart file without links.")
        data = file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Chart exceeds 2 MiB.")
        return data


class _ChartFiles:
    def __init__(self, ctx: AnalyticsContext, request: Plot | Revision) -> None:
        self.ctx = ctx
        self.request = request
        self.folder = ctx.sandbox.artifact(EVALUATIONS)
        if self.folder != ctx.sandbox.project / EVALUATIONS:
            raise ValueError("Invalid evaluations folder.")
        policy = ctx.sandbox.permissions()
        self.guard = GuardContext(
            base=policy.base, allow=list(policy.allow), deny=list(policy.deny), ask=list(policy.ask),
            takes_precedence=policy.takes_precedence, default_verdict=policy.default_verdict,
            pipe=ctx.pipe,
        )

    def check(self, path: Path, operation: Operation) -> None:
        decision = guard_items(
            items_to_guard=[GuardFileSingle(operation=operation, location=path, value=Empty())],
            original_input=self.request, ctx=self.guard,
        )
        if decision.status != GuardStatus.ALLOWED:
            raise ValueError(decision.message or "Chart access denied.")

    def publish(self, directory: int, stem: str, content: bytes) -> str:
        temporary = f".{uuid4().hex}.tmp"
        self.check(self.folder / temporary, Operation.CREATE)
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(content)
            return self._link_unique(directory, temporary, stem)
        finally:
            os.unlink(temporary, dir_fd=directory)

    def _link_unique(self, directory: int, temporary: str, stem: str) -> str:
        index = 1
        while True:
            self.ctx.check_stop()
            suffix = "" if index == 1 else f"-{index}"
            target = self.folder / f"{stem}{suffix}.chart.json"
            self.check(target, Operation.CREATE)
            try:
                os.link(temporary, target.name, src_dir_fd=directory, dst_dir_fd=directory)
            except FileExistsError:
                index += 1
            else:
                return target.relative_to(self.ctx.sandbox.root).as_posix()


@factory
def plot_evaluations(
    input: Plot, messages: list[Message], ctx: EvaluationsContext,
) -> PlotResult:
    """Plot the latest successful query_evaluations result in this run.
    Save a .chart.json file for the interactive HUD.
    Select one numeric y per x, optional hue and optional segment. Include a column
    named <y>_n for sample counts. Lines need ISO dates or timestamps. Bars keep SQL
    order in either orientation. Supply segment only for nonnegative additive parts
    to enable stacked or percent mode per x and hue. Use a short title and labels.
    Define the metric, aggregation and any gaps in caption. Embed each ![description](path)
    on its own line.
    """
    try:
        ctx.analytics.check_stop()
        snapshot = ctx.latest
        if snapshot is None or snapshot.result_id != input.result_id:
            raise ValueError("Use the latest successful query_evaluations result_id.")
        if len(input.filename.encode()) > 220:
            raise ValueError("Use a chart filename of at most 220 bytes.")
        stem = _chart_stem(input.filename)
        files = _ChartFiles(ctx.analytics, input)
        files.check(files.folder, Operation.CREATE)
        content = chart_document(input, snapshot)
        ctx.analytics.check_stop()
        with _directory(files.folder, create=True) as directory:
            return PlotResult(path=files.publish(directory, stem, content))
    except (OSError, ValueError, OverflowError) as error:
        return PlotResult(error=f"Cannot plot evaluations: {error}")


@factory
def revise_evaluation_chart(
    input: Revision, messages: list[Message], ctx: EvaluationsContext,
) -> PlotResult:
    """Change presentation using a saved chart's hub-relative path, even in a later run.
    Keep the measurements and query time. Embed the returned path. Stacked and
    percent bars require existing segments. For new data or aggregation query again.
    """
    try:
        ctx.analytics.check_stop()
        name = Path(input.path).name
        stem = _chart_stem(name)
        files = _ChartFiles(ctx.analytics, input)
        source = files.folder / name
        if input.path != source.relative_to(ctx.analytics.sandbox.root).as_posix():
            raise ValueError("Use a chart path in this project's evaluations folder.")
        files.check(source, Operation.READ)
        with _directory(files.folder, create=False) as directory:
            content = revise_document(_read(directory, name), input)
            if content is None:
                return PlotResult(path=input.path)
            ctx.analytics.check_stop()
            return PlotResult(path=files.publish(directory, stem, content))
    except (OSError, ValueError, OverflowError) as error:
        return PlotResult(error=f"Cannot revise chart: {error}")
