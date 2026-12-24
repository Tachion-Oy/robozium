"""Retire old JSON files only after the same bytes are durably archived."""

import os
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path

from roboz.runtime.persistence import active_marker_paths

from ..context import AnalyticsContext
from ..database.connection import archive

MAX_LOG_FILES = 2_000


@dataclass(frozen=True)
class Candidate:
    path: Path
    info: os.stat_result

    def matches(self, current: os.stat_result) -> bool:
        return (
            os.path.samestat(self.info, current)
            and current.st_mtime_ns == self.info.st_mtime_ns
            and current.st_ctime_ns == self.info.st_ctime_ns
            and current.st_size == self.info.st_size
            and current.st_nlink == 1
        )


def _candidates(logs: Path, limit: int) -> list[Candidate]:
    files: list[Candidate] = []
    for folder, directories, filenames, fd in os.fwalk(logs):
        directories[:] = [name for name in directories if not name.startswith(".")]
        path = Path(folder).relative_to(logs)
        if len(path.parts) != 4:
            continue
        directories.clear()
        for name in filenames:
            if not name.endswith(".json") or name.startswith("."):
                continue
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                files.append(Candidate(path / name, info))
    files.sort(key=lambda file: (file.info.st_mtime_ns, file.path))
    return files[:max(0, len(files) - limit)]


def _retire(ctx: AnalyticsContext, logs: Path, candidate: Candidate) -> bool:
    path = candidate.path
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        directory = os.open(logs, flags)
        stack.callback(os.close, directory)
        for part in path.parent.parts:
            directory = os.open(part, flags, dir_fd=directory)
            stack.callback(os.close, directory)
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            if not candidate.matches(os.fstat(fd)):
                return False
            digest = file_digest(stream, "sha256").hexdigest()
        ctx.check_stop()
        with ctx.shared.writer(timeout=0.25), archive(ctx.tool_data_dir) as db:
            stored = db.execute(
                """SELECT 1 FROM raw_conversations
                   JOIN conversation_metadata USING (raw_id)
                   JOIN dim_conversation USING (conversation_id)
                   WHERE sha256 = ? AND (dim_conversation.status <> 'running'
                                          OR dim_conversation.interrupted = 1)""",
                (digest,),
            ).fetchone()
        if not stored:
            return False
        markers = active_marker_paths(logs, {path.parts[0]})
        if any(marker.stem == path.stem for marker in markers):
            return False
        ctx.check_stop()
        if not candidate.matches(os.stat(path.name, dir_fd=directory, follow_symlinks=False)):
            return False
        os.unlink(path.name, dir_fd=directory)
        return True


def prune_logs(ctx: AnalyticsContext, limit: int = MAX_LOG_FILES) -> int:
    """Let the project exceed its limit while older logs still need archiving."""
    ctx.check_stop()
    logs = ctx.sandbox.project_logs_dir()
    if not logs.is_dir() or logs.resolve() != logs:
        return 0
    deleted = 0
    for candidate in _candidates(logs, limit):
        ctx.check_stop()
        if _retire(ctx, logs, candidate):
            deleted += 1
    return deleted
