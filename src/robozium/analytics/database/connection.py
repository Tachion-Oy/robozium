"""Own one writer for the duration of a hub's update."""

import fcntl
import os
import sqlite3
import stat
from collections.abc import Generator
from contextlib import closing, contextmanager
from importlib.resources import files
from pathlib import Path


def schema(name: str) -> str:
    return files("robozium.analytics.database").joinpath("sql", name).read_text(encoding="utf-8")


def identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def evaluation_sources() -> list[tuple[str, str, str]]:
    """Let SQLite identify the tables and views published by the evaluation schema."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(schema("views.sql"))
        return db.execute(
            "SELECT name, type, sql FROM sqlite_schema "
            "WHERE type IN ('table', 'view') AND name NOT GLOB 'sqlite_*'"
        ).fetchall()


def create_tables(db: sqlite3.Connection) -> None:
    db.executescript(schema("dimensions.sql"))
    db.executescript(schema("facts.sql"))


def create_indexes_and_views(db: sqlite3.Connection) -> None:
    db.executescript(schema("indexes.sql"))
    db.executescript(schema("views.sql"))


@contextmanager
def archive(tool_data_dir: Path) -> Generator[sqlite3.Connection]:
    directory = tool_data_dir / "conversation_analytics"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink():
        raise ValueError("Invalid analytics folder")
    path = directory / "conversations.sqlite3"
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, 0o600), "rb+") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Invalid analytics database")
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.autocommit = False
            db.executescript(schema("raw.sql"))
            create_tables(db)
            create_indexes_and_views(db)
            db.commit()
            yield db
