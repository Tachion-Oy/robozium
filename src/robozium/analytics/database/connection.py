"""Open the hub archive for read-only access or an exclusive update."""

import fcntl
import hashlib
import os
import sqlite3
import stat
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Final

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


def _definitions(db: sqlite3.Connection) -> set[tuple[str, str, str]]:
    rows = db.execute(
        "SELECT name, type, sql FROM main.sqlite_schema "
        "WHERE type IN ('table', 'view') AND name NOT GLOB 'sqlite_*'"
    )
    return set(rows)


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


def _upgrade_stream_timing(db: sqlite3.Connection) -> None:
    """Match the exact SQLite definitions shipped before content timing."""
    def fingerprint(name: str) -> str | None:
        row = db.execute(
            "SELECT sql FROM sqlite_schema WHERE name = ? AND type IN ('table', 'view')",
            (name,),
        ).fetchone()
        return hashlib.sha256(row[0].encode()).hexdigest() if row else None

    previous_table = "729d407f7913c35f21d322f9a0d1afecc60d04c9fc41f4c653729cdc51c7aaea"
    previous_view = "e3d33bb79c275cfcb8a44c2bd14d74527dfeeadf6ca88cb3159c2fa1288e5fe1"
    if fingerprint(relations.LLM_CALLS) != previous_table:
        return
    if fingerprint(relations.OUTPUTS) == previous_view:
        db.execute(f"DROP VIEW {relations.OUTPUTS}")
    db.execute(f"ALTER TABLE {relations.LLM_CALLS} ADD COLUMN first_content_ms INTEGER")
    db.execute(f"ALTER TABLE {relations.LLM_CALLS} ADD COLUMN last_content_ms INTEGER")


def create_indexes_and_views(db: sqlite3.Connection) -> None:
    db.executescript(schema(INDEXES_SCHEMA))
    db.executescript(schema(EVALUATION_SCHEMA))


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
            db.executescript(schema(RAW_SCHEMA))
            create_tables(db)
            _upgrade_stream_timing(db)
            create_indexes_and_views(db)
            db.commit()
            yield db
