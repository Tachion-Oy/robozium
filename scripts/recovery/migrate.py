"""Stage a one-time migration with Robozium stopped. Never install from this command."""

import argparse
import fcntl
import json
import runpy
import sqlite3
from collections import Counter
from dataclasses import replace
from hashlib import file_digest, sha256
from pathlib import Path
from shutil import copy2
from threading import Lock
from typing import Final

from roboz.runtime import EventPipe
from roboz.runtime.persistence import active_marker_paths
from roboz.shed.sandbox import Sandbox

from robozium.analytics.context import AnalyticsContext
from robozium.analytics.database import relations as r
from robozium.analytics.database.connection import (
    archive,
    archive_path,
    evaluation_sources,
    read_archive,
)
from robozium.analytics.extract.reader import LOG_DIRECTORY_DEPTH
from robozium.analytics.models import Header, Ingestion, ProjectSource
from robozium.analytics.pipeline import sync_project, update_analytics
from robozium.api.projects import ARCHIVED_FILE
from robozium.project_identity import PROJECT_ID_FILE

from .__main__ import MANIFEST, save, tool_folder
from .sources import Source

INVENTORY: Final = "backup.json"
ORIGINAL: Final = "original"
CANDIDATE: Final = "candidate"


def digest(path: Path) -> str:
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Unsafe source file")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def output_rows(db: sqlite3.Connection) -> Counter:
    """Compare by project ID because display names can change between snapshots."""
    rows = db.execute(
        f"""SELECT c.conversation_id, c.project_id, v.* FROM {r.OUTPUTS} v
            JOIN {r.CONVERSATION} c USING(conversation_id)"""
    )
    name = [field[0] for field in rows.description].index("project_name")
    return Counter(row[:name] + row[name + 1:] for row in rows)


def verify(folder: Path) -> Counter:
    with read_archive(folder) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Failed SQLite integrity check")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Broken foreign keys")
        evaluation_sources(db)
        return output_rows(db)


def historical(db: sqlite3.Connection, ids: dict) -> tuple[Counter, Counter]:
    calls = db.execute(
        f"""SELECT conversation_id, call_id, tool_call_id, endpoint, model_name, sequence,
                   created_at, status, retries, token_input, token_output, reasoning_tokens,
                   duration_ms, finish_reason, error_type
            FROM {r.LLM_CALLS} JOIN {r.MODEL} USING(model_id)"""
    )
    outputs = {row: count for row, count in output_rows(db).items() if row[0] in ids}
    return Counter(row for row in calls if row[0] in ids), Counter(outputs)


def merge(db: sqlite3.Connection, source: sqlite3.Connection, audit: dict) -> str:
    cid = audit["conversation_id"]
    row = source.execute(
        f"SELECT content, source_path FROM {r.RAW_LOGS} WHERE sha256 = ?",
        (audit["original_sha256"],),
    ).fetchone()
    indexed = source.execute(
        f"""SELECT content, project_id FROM {r.METADATA} JOIN {r.RAW_LOGS} USING(raw_id)
            WHERE conversation_id = ? AND sha256 = ?""",
        (cid, audit["converted_sha256"]),
    ).fetchone()
    if not row or not indexed:
        raise ValueError("Missing recovery document")
    original, path = row
    converted, pid = indexed
    header = Header.model_validate_json(converted)
    raw = json.loads(original)
    if (
        sha256(original).hexdigest() != audit["original_sha256"]
        or sha256(converted).hexdigest() != audit["converted_sha256"]
        or header.conversation_id != cid or raw["conversation_id"] != cid
        or raw["schema_version"] != audit["version"]
        or str(header.metadata.custom.project_id) != pid
    ):
        raise ValueError("Recovery document mismatch")
    project = db.execute(
        f"SELECT project_id, name, archived FROM {r.RAW_PROJECTS} WHERE project_id = ?", (pid,)
    ).fetchone()
    if not project:
        raise ValueError("Unknown project")
    log = Source(original, path, ProjectSource(*project), audit["original_sha256"])
    save(db, log, converted, audit["version"])
    return pid


def mirror(hub: Sandbox, stage: Path, conflicts: dict) -> dict:
    """Copy just the project inputs needed to rehearse both sync paths."""
    moves = {}
    seen = set()
    for project in hub.projects.iterdir():
        if project.is_symlink() or not project.is_dir():
            raise ValueError("Unexpected project entry")
        identity = project / PROJECT_ID_FILE
        archived = project / ARCHIVED_FILE
        logs = hub.for_project(project.name).logs
        if not logs.is_relative_to(project):
            raise ValueError("Unexpected log folder")
        paths = [identity]
        if archived.exists():
            paths.append(archived)
        if logs.is_dir():
            if active_marker_paths(logs, [p.name for p in logs.iterdir()]):
                raise ValueError("Active conversations")
            paths.extend(logs.glob("*/" * LOG_DIRECTORY_DEPTH + "*.json"))
        for path in paths:
            relative = path.relative_to(hub.root)
            checksum = digest(path)
            if path not in (identity, archived) and path.stem in conflicts:
                pid = json.loads(identity.read_bytes())["project_id"]
                if path.stem in seen or conflicts[path.stem] != (pid, checksum):
                    raise ValueError("Conflicting log does not match recovery")
                seen.add(path.stem)
                moves[str(relative)] = checksum
            else:
                target = stage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                copy2(path, target)
    return moves


def check(report: Ingestion) -> None:
    if report.errors or report.skipped_active:
        raise ValueError("Incomplete ingestion", report.issues)


def prepare(hub: Sandbox, recovery: Path, work: Path) -> dict:
    if any(work.resolve().is_relative_to(root.resolve()) for root in (hub.root, recovery)):
        raise ValueError("Use a new folder outside both Hubs")
    work.mkdir(mode=0o700)
    folder = tool_folder()
    live = archive_path(hub.root / folder)
    backup = work / ORIGINAL / folder
    candidate = work / CANDIDATE
    target = candidate / folder
    if live.resolve() != live or not live.is_file() or live.stat().st_nlink != 1:
        raise ValueError("Unsafe live database")
    with live.open("rb") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any(live.parent.glob(live.name + "-*")):
            raise ValueError("Check SQLite sidecars before copying")
        checksum = digest(live)
        snapshot = archive_path(backup, create=True)
        copy2(live, snapshot)
        if digest(snapshot) != checksum:
            raise ValueError("Backup mismatch")
        previous = verify(backup)
        copy2(snapshot, archive_path(target, create=True))

        conflicts = {}
        with read_archive(recovery / folder) as source, archive(target) as db, db:
            for line in (recovery / folder / MANIFEST).read_text().splitlines():
                audit = json.loads(line)
                if audit["conversation_id"] in conflicts:
                    raise ValueError("Duplicate manifest entry")
                pid = merge(db, source, audit)
                conflicts[audit["conversation_id"]] = (pid, audit["original_sha256"])
            if not conflicts:
                raise ValueError("Empty manifest")
            recovered = historical(source, conflicts)

        moves = mirror(hub, candidate, conflicts)
        ctx = AnalyticsContext(hub.copy(root=candidate), target, EventPipe(), Lock())
        report, totals = update_analytics(ctx)
        check(report)
        outputs = verify(target)
        with read_archive(target) as db:
            if not previous <= outputs or recovered != historical(db, conflicts):
                raise ValueError("Unexpected model calls or evaluation outputs")
        for project in ctx.sandbox.projects.iterdir():
            check(sync_project(replace(ctx, sandbox=ctx.sandbox.for_project(project.name))))
        repeated, rebuilt = update_analytics(ctx)
        check(repeated)
        if totals != rebuilt or outputs != verify(target) or digest(live) != checksum:
            raise ValueError("Unstable rebuild or source")
        inventory = dict(database=checksum, logs=moves, candidate=digest(archive_path(target)))
        (work / INVENTORY).write_text(json.dumps(inventory, indent=2))
        return dict(recovered=len(conflicts), moves=len(moves), conversations=totals.conversations,
                    calls=totals.llm_calls, outputs=outputs.total())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", type=Path, required=True)
    parser.add_argument("--recovery", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    config = Path(__file__).resolve().parents[2] / "hub.config.py"
    sandbox = runpy.run_path(str(config))["SANDBOX"].copy(root=args.hub.resolve())
    print(prepare(sandbox, args.recovery.resolve(), args.work.absolute()))
