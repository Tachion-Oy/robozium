"""Build a standalone evaluation Hub from a read-only snapshot and historical logs."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Final

from robozium.analytics.database import relations as r
from robozium.analytics.database.connection import (
    archive,
    archive_path,
    evaluation_sources,
    read_archive,
)
from robozium.analytics.load.metadata import insert_metadata
from robozium.analytics.models import Header, Ingestion
from robozium.analytics.transform import rebuild
from robozium.hub import environment

from .models import convert
from .sources import Source, collect

MANIFEST: Final = "recovery.jsonl"
LAYOUT: Final = Path(__file__).resolve().parents[2] / "desktop/src/backend-layout.json"


def tool_folder() -> Path:
    config = json.loads(LAYOUT.read_text())["backend"]["environment"]
    folder = Path(config[environment.TOOL_DATA_DIR]).relative_to(config[environment.HUB_ROOT])
    if not folder.parts or ".." in folder.parts:
        raise ValueError("Invalid Hub layout")
    return folder


def store(db: sqlite3.Connection, content: bytes, digest: str, path: str) -> int:
    db.execute(
        f"""INSERT INTO {r.RAW_LOGS} (content, sha256, source_path)
            VALUES (?, ?, ?) ON CONFLICT(sha256) DO NOTHING""",
        (content, digest, path),
    )
    row = db.execute(
        f"SELECT raw_id FROM {r.RAW_LOGS} WHERE sha256 = ? AND content = ?", (digest, content)
    ).fetchone()
    if not row:
        raise ValueError("Conflicting archived content")
    return row[0]


def index(db: sqlite3.Connection, source: Source) -> dict:
    content, audit = convert(source)
    audit["converted_sha256"] = save(db, source, content, audit["version"])
    return audit


def save(db: sqlite3.Connection, source: Source, content: bytes, version: int) -> str:
    header = Header.model_validate_json(content)
    cid = header.conversation_id
    original = store(db, source.content, source.digest, source.path)
    digest = sha256(content).hexdigest()
    converted = store(db, content, digest, f"recovered/{cid}.json")
    existing = db.execute(
        f"SELECT raw_id, project_id FROM {r.METADATA} WHERE conversation_id = ?", (cid,)
    ).fetchone()
    if existing is None:
        insert_metadata(db, converted, source.project, header, header.status == "running")
    elif version == 6 and existing == (original, source.project.project_id):
        db.execute(
            f"""UPDATE {r.METADATA} SET raw_id = ?, interrupted = ?
                WHERE conversation_id = ? AND raw_id = ?""",
            (converted, header.status == "running", cid, original),
        )
    else:
        raise ValueError("Conflicting indexed conversation")
    return digest


def recover(
    hub: Path, output: Path, trash: Path, copies: list[Path], dumps: list[Path]
) -> dict:
    sources = [hub, trash, *copies, *dumps]
    if any(output.resolve().is_relative_to(root.resolve()) for root in sources):
        raise ValueError("Choose a destination outside all sources")
    if not all(path.is_dir() for path in [hub, trash / "info", trash / "files", *copies]):
        raise ValueError("Missing source folder")
    output.mkdir(mode=0o700)
    folder = tool_folder()
    with TemporaryDirectory(dir=output) as temp:
        stage = Path(temp) / folder
        target = archive_path(stage, create=True)
        target.touch(mode=0o600, exist_ok=False)
        with read_archive(hub / folder) as live, closing(sqlite3.connect(target)) as backup:
            live.backup(backup)

        with archive(stage) as db:
            originals = Counter(db.execute(f"SELECT * FROM {r.OUTPUTS}"))
            logs = collect(db, hub, trash, copies, dumps)
            if not logs:
                raise ValueError("No historical logs")
            with (stage / MANIFEST).open("x") as manifest:
                for cid in sorted(logs):
                    audit = index(db, logs[cid])
                    manifest.write(json.dumps(audit) + "\n")

            report = Ingestion()
            totals = rebuild(db, report, lambda: None)
            if report.errors:
                raise ValueError(report.issues)
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Unresolved foreign keys")
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Failed SQLite integrity check")
            evaluation_sources(db)
            cursor = db.execute(f"SELECT * FROM {r.OUTPUTS}")
            key = [field[0] for field in cursor.description].index("conversation_id")
            outputs = Counter(cursor)
            if originals != Counter({row: n for row, n in outputs.items() if row[key] not in logs}):
                raise ValueError("Snapshot outputs changed")
            summary = dict(recovered=len(logs), conversations=totals.conversations,
                           calls=totals.llm_calls, outputs=outputs.total())

        stage.rename(output / folder)
        return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trash", type=Path, required=True)
    parser.add_argument("--copy", type=Path, action="append", required=True)
    parser.add_argument("--dump", type=Path, action="append", required=True)
    args = parser.parse_args()
    print(recover(args.hub.resolve(), args.output.absolute(), args.trash.resolve(),
                  [p.resolve() for p in args.copy], [p.absolute() for p in args.dump]))
