"""Read the same bytes for identity, header inspection and storage."""

import os
import stat
from hashlib import sha256
from pathlib import Path

from pydantic import ValidationError

from ..models import Header
from ..transform import prepare


def read_document(
    directory_fd: int, relative: Path, cutoff_ns: int
) -> tuple[bytes, str] | None:
    """Defer logs written during this scan, including runs starting before marker creation."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(relative.name, flags, dir_fd=directory_fd), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Expected a regular log file with a single link")
        if info.st_mtime_ns >= cutoff_ns:
            return None
        content = stream.read()
    current = os.stat(relative.name, dir_fd=directory_fd, follow_symlinks=False)
    if not os.path.samestat(info, current) or current.st_ctime_ns != info.st_ctime_ns:
        return None
    return content, sha256(content).hexdigest()


def decode(content: bytes, *, incremental: bool) -> Header | None:
    if incremental:
        run = prepare(content)
        if not isinstance(run, str):
            return run
    try:
        return Header.model_validate_json(content)
    except ValidationError:
        return None
