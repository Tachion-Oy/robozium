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
            columns = db.execute("PRAGMA table_info(conversation_metadata)")
            if "project_id" not in {row[1] for row in columns}:
                db.executescript("""
                    ALTER TABLE conversation_metadata
                        ADD COLUMN project_id TEXT REFERENCES dim_project;
                    INSERT INTO dim_project (project_id, name)
                        SELECT DISTINCT 'legacy:' || project, project FROM conversation_metadata;
                    UPDATE conversation_metadata SET project_id = 'legacy:' || project;
                """)
            db.execute("""CREATE INDEX IF NOT EXISTS metadata_by_project
                          ON conversation_metadata (project_id, started_at)""")
            db.commit()
            yield db
