"""Read the same bytes for identity, header inspection and storage."""

import os
import stat
from hashlib import sha256
from pathlib import Path
from typing import Final

from pydantic import ValidationError
from roboz.runtime.persistence import active_marker_paths

from ..models import Document, Header, InvalidConversation, ProjectSource

LOG_DIRECTORY_DEPTH: Final = 4


def agent_directory(log: Path) -> Path:
    return log.parents[LOG_DIRECTORY_DEPTH - 1]


def read_document(
    directory_fd: int, relative: Path, project: ProjectSource, cutoff_ns: int, active: bool
) -> Document | None:
    """Defer logs written during this scan, including runs starting before marker creation."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(relative.name, flags, dir_fd=directory_fd), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Expected a regular log file with a single link")
        if not active and info.st_mtime_ns >= cutoff_ns:
            return None
        content = stream.read()
    try:
        header = Header.model_validate_json(content)
    except ValidationError:
        header = None

    current = os.stat(relative.name, dir_fd=directory_fd, follow_symlinks=False)
    if not os.path.samestat(info, current) or current.st_mtime_ns != info.st_mtime_ns:
        return None
    return Document(
        project, relative.as_posix(), content, sha256(content).hexdigest(), header, active, info
    )


def verify_document(root: Path, doc: Document) -> None:
    """Reject file or marker changes before releasing the conversation savepoint."""
    path = root / doc.source_path
    if doc.header and doc.header.status == "running":
        agent = agent_directory(path)
        markers = active_marker_paths(agent.parent, [agent.name])
        if doc.active != any(marker.stem == path.stem for marker in markers):
            raise InvalidConversation("activity changed during synchronization")
    current = path.lstat()
    if not os.path.samestat(doc.info, current) or current.st_ctime_ns != doc.info.st_ctime_ns:
        raise InvalidConversation("log changed during synchronization")
