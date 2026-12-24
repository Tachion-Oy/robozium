"""Coordinate hub writers while keeping cancellation local to each tool."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox

from .database.connection import archive


@dataclass(frozen=True)
class AnalyticsContext:
    sandbox: Sandbox
    tool_data_dir: Path
    pipe: EventPipe
    writer: Lock

    def check_stop(self) -> None:
        for signal in self.pipe.control_signals:
            signal.raise_if_set()

    @contextmanager
    def database(self, timeout: float = 0.25) -> Iterator[sqlite3.Connection]:
        self.check_stop()
        if not self.writer.acquire(timeout=timeout):
            raise BlockingIOError("Another analytics update is running")
        try:
            self.check_stop()
            with archive(self.tool_data_dir) as db:
                yield db
        finally:
            self.writer.release()
