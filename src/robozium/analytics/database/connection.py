"""Open the hub archive for read-only access or an exclusive update."""

import fcntl
import os
import sqlite3
import stat
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Final, NamedTuple

from .. import CONVERSATION_ANALYTICS
from ..models import LOG_VERSION
from . import relations

ARCHIVE_FILENAME: Final = "conversations.sqlite3"
RAW_SCHEMA: Final = "raw.sql"
DIMENSIONS_SCHEMA: Final = "dimensions.sql"
FACTS_SCHEMA: Final = "facts.sql"
INDEXES_SCHEMA: Final = "indexes.sql"
EVALUATION_SCHEMA: Final = "views.sql"
RESET_SCHEMA: Final = "reset.sql"
PRE_STREAM_TIMING_SCHEMA: Final = "pre_stream_timing.sql"
STREAM_TIMING_VERSION: Final = 1


def schema(name: str) -> str:
    template = files(__package__).joinpath("sql", name).read_text(encoding="utf-8")
    return template.format(relations=relations, log_version=LOG_VERSION)


def identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


@dataclass(frozen=True)
class EvaluationSource:
    name: str
    kind: str
    columns: tuple[str, ...]


class _Definition(NamedTuple):
    name: str
    kind: str
    sql: str


def _definitions(db: sqlite3.Connection) -> set[_Definition]:
    rows = db.execute(
        "SELECT name, type, sql FROM main.sqlite_schema "
        "WHERE type IN ('table', 'view') AND name NOT GLOB 'sqlite_*'"
    )
    return {_Definition(*row) for row in rows}


def evaluation_sources(archive_db: sqlite3.Connection | None = None) -> list[EvaluationSource]:
    """Validate the entire declared schema before exposing any dependent view."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(schema(RAW_SCHEMA))
        create_tables(db)
        private = _definitions(db)
        db.executescript(schema(EVALUATION_SCHEMA))
        expected = _definitions(db)
        if archive_db is not None and not expected <= _definitions(archive_db):
            raise ValueError("Analytics schema missing or changed. Rebuild the archive.")
        sources = []
        for name, kind, _ in sorted(expected - private):
            cursor = db.execute(f"SELECT * FROM {identifier(name)} LIMIT 0")
            columns = tuple(field[0] for field in cursor.description)
            sources.append(EvaluationSource(name, kind, columns))
        return sources


def create_tables(db: sqlite3.Connection) -> None:
    db.executescript(schema(DIMENSIONS_SCHEMA))
    db.executescript(schema(FACTS_SCHEMA))


def _shipped_definitions(filename: str) -> set[_Definition]:
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.executescript(schema(filename))
        return _definitions(reference)


def _add_stream_timing(db: sqlite3.Connection) -> None:
    """Only alter the shipped legacy table. Keep any custom view until a rebuild."""
    existing = _definitions(db)
    legacy = {entry.kind: entry for entry in _shipped_definitions(PRE_STREAM_TIMING_SCHEMA)}
    if legacy["table"] not in existing:
        return
    if legacy["view"] in existing:
        db.execute(f"DROP VIEW {relations.OUTPUTS}")
    db.execute(f"ALTER TABLE {relations.LLM_CALLS} ADD COLUMN first_content_ms INTEGER")
    db.execute(f"ALTER TABLE {relations.LLM_CALLS} ADD COLUMN last_content_ms INTEGER")


def _migrate_unversioned_archive(db: sqlite3.Connection) -> None:
    current_facts = _shipped_definitions(FACTS_SCHEMA)
    if not current_facts.issubset(_definitions(db)):
        _add_stream_timing(db)
        if not current_facts.issubset(_definitions(db)):
            return
    db.execute(f"PRAGMA user_version = {STREAM_TIMING_VERSION}")


def create_indexes_and_views(db: sqlite3.Connection) -> None:
    db.executescript(schema(INDEXES_SCHEMA))
    db.executescript(schema(EVALUATION_SCHEMA))


def _initialize_schema(db: sqlite3.Connection) -> None:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, STREAM_TIMING_VERSION):
        raise ValueError(f"Unsupported analytics archive version {version}.")
    db.executescript(schema(RAW_SCHEMA))
    create_tables(db)
    if version == 0:
        _migrate_unversioned_archive(db)
    create_indexes_and_views(db)


def archive_path(tool_data_dir: Path, *, create: bool = False) -> Path:
    directory = tool_data_dir / CONVERSATION_ANALYTICS
    if create:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink():
        raise ValueError("Invalid analytics folder")
    return directory / ARCHIVE_FILENAME


def _validate_archive(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Invalid analytics database")


@contextmanager
def read_archive(tool_data_dir: Path) -> Generator[sqlite3.Connection]:
    path = archive_path(tool_data_dir)
    _validate_archive(path.lstat())
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        yield db


@contextmanager
def archive(tool_data_dir: Path) -> Generator[sqlite3.Connection]:
    path = archive_path(tool_data_dir, create=True)
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, 0o600), "rb+") as handle:
        _validate_archive(os.fstat(handle.fileno()))
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.autocommit = False
            _initialize_schema(db)
            db.commit()
            yield db
