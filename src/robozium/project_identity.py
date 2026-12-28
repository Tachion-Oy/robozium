"""Persist one project identifier independently of the mutable folder name."""

import json
import os
import stat
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

METADATA_DIRECTORY: Final = ".robozium"
PROJECT_ID_FILE: Final = Path(METADATA_DIRECTORY) / "project.json"


def _create(directory: int) -> None:
    identifier = str(uuid4())
    temporary = f".{identifier}.tmp"
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump({"project_id": identifier}, file)
        try:
            os.link(temporary, PROJECT_ID_FILE.name, src_dir_fd=directory, dst_dir_fd=directory)
        except FileExistsError:
            pass
    finally:
        os.unlink(temporary, dir_fd=directory)


def _identity(directory: int) -> str:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        fd = os.open(PROJECT_ID_FILE.name, flags, dir_fd=directory)
    except FileNotFoundError:
        _create(directory)
        fd = os.open(PROJECT_ID_FILE.name, flags, dir_fd=directory)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1024:
            raise ValueError("Invalid project metadata")
        data = json.load(file)
    if not isinstance(data, dict) or not isinstance(data.get("project_id"), str):
        raise ValueError("Invalid project identity")
    return str(UUID(data["project_id"]))


def ensure_project_id(root: Path) -> str:
    """Assign a UUID once, even when discovery and launch race with a rename."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    project = os.open(root, flags)
    try:
        try:
            os.mkdir(METADATA_DIRECTORY, mode=0o700, dir_fd=project)
        except FileExistsError:
            pass
        directory = os.open(METADATA_DIRECTORY, flags, dir_fd=project)
        try:
            return _identity(directory)
        finally:
            os.close(directory)
    finally:
        os.close(project)
