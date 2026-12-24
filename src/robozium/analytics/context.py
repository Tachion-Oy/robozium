"""Share writer coordination across tools while keeping control signals run-local."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock

from roboz.runtime import EventPipe
from roboz.shed.sandbox import Sandbox


@dataclass(frozen=True)
class AnalyticsSharedState:
    write_lock: Lock = field(default_factory=Lock)

    @contextmanager
    def writer(self, *, timeout: float = 0) -> Iterator[None]:
        if not self.write_lock.acquire(timeout=timeout):
            raise BlockingIOError("Another analytics update is running")
        try:
            yield
        finally:
            self.write_lock.release()


@dataclass(frozen=True)
class AnalyticsContext:
    sandbox: Sandbox
    tool_data_dir: Path
    pipe: EventPipe
    shared: AnalyticsSharedState
    writer_timeout: float = 0.25

    def check_stop(self) -> None:
        for signal in self.pipe.control_signals:
            signal.raise_if_set()
