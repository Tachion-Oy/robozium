"""Keep cancellation run-local and serialize archive writers across the hub."""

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
    lock: Lock

    def check_stop(self) -> None:
        for signal in self.pipe.control_signals:
            signal.raise_if_set()

    @contextmanager
    def writer(self) -> Iterator[sqlite3.Connection]:
        """Commit on success. Closing the archive rolls back any unfinished transaction."""
        self.check_stop()
        while not self.lock.acquire(timeout=0.1):
            self.check_stop()
        try:
            self.check_stop()
            with archive(self.tool_data_dir) as db:
                yield db
                db.commit()
        finally:
            self.lock.release()
