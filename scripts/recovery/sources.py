"""Read the legacy exports and the original locations of individually trashed months."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Final
from urllib.parse import unquote

from robozium.analytics.database import relations
from robozium.analytics.models import ProjectSource

LEGACY_LOGS: Final = "projects/*/conversation_logs/*/*/*"
LEGACY_METADATA: Final = "conversation_metadata"


@dataclass(frozen=True)
class Source:
    content: bytes
    path: str
    project: ProjectSource
    digest: str


def months(hub: Path, trash: Path) -> Iterator[tuple[Path, Path]]:
    """Use the original Hub path, since Trash renames duplicate month folders."""
    for info in sorted((trash / "info").glob("*.trashinfo")):
        if info.is_symlink() or not info.is_file():
            continue
        for line in info.read_text(errors="replace").splitlines():
            if line.startswith("Path="):
                original = Path(unquote(line.removeprefix("Path=")))
                if original.is_relative_to(hub):
                    relative = original.relative_to(hub)
                    if relative.full_match(LEGACY_LOGS) and ".." not in relative.parts:
                        yield trash / "files" / info.stem, relative
                break


def files(folder: Path, original: Path) -> Iterator[tuple[Path, bytes]]:
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError(f"Missing or redirected month: {folder}")
    for path in sorted(folder.glob("*/*.json")):
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"Unsafe log: {path}")
        yield original / path.relative_to(folder), path.read_bytes()


def exported(dump: Path) -> Iterator[tuple[str, bytes, str, str]]:
    """Use the old metadata's project UUID. Raw row numbers are local to each DB."""
    if dump.is_symlink() or not dump.is_file():
        raise ValueError("Expected a SQLite export")
    with closing(sqlite3.connect(dump.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        yield from db.execute(
            f"""SELECT project_id, content, source_path, sha256
                FROM {LEGACY_METADATA} JOIN {relations.RAW_LOGS} USING(raw_id)
                WHERE schema_version = 5"""
        )


def collect(
    db: sqlite3.Connection, hub: Path, trash: Path, copies: list[Path], dumps: list[Path]
) -> dict[str, Source]:
    projects = {
        pid: ProjectSource(pid, name, bool(archived))
        for pid, name, archived in db.execute(
            f"SELECT project_id, name, archived FROM {relations.RAW_PROJECTS}"
        )
    }
    names = {p.name: p for p in projects.values()}
    if len(names) != len(projects):
        raise ValueError("Ambiguous project names")
    found: dict[str, Source] = {}

    def add(content: bytes, path: str, project: ProjectSource | None) -> None:
        record = json.loads(content)
        cid = record["conversation_id"]
        digest = sha256(content).hexdigest()
        if cid != Path(path).stem or record["schema_version"] not in (3, 4, 5, 6):
            raise ValueError(f"Unexpected conversation header: {path}")
        recorded = record.get("metadata", {}).get("custom", {}).get("project_id")
        if recorded:
            if project and recorded != project.project_id:
                raise ValueError(f"Conflicting project: {cid}")
            project = projects[recorded]
        if cid in found:
            prior = found[cid]
            if prior.digest != digest or (project and prior.project != project):
                raise ValueError(f"Conflicting conversation: {cid}")
            return
        if not project:
            raise ValueError(f"No matching project: {path}")
        found[cid] = Source(content, path, project, digest)

    for folder, original in months(hub, trash):
        for path, content in files(folder, original):
            add(content, str(path), names.get(path.parts[1]))

    for copy in copies:
        for folder in sorted(copy.glob(LEGACY_LOGS)):
            for path, content in files(folder, folder.relative_to(copy)):
                add(content, str(path), names.get(path.parts[1]))

    for dump in dumps:
        for pid, content, source_path, digest in exported(dump):
            if sha256(content).hexdigest() != digest:
                raise ValueError("Damaged export")
            add(content, source_path, projects[pid])

    for cid, pid, content, path, digest, ready in db.execute(
        f"""SELECT m.conversation_id, m.project_id, content, source_path, sha256,
                   c.conversation_id IS NOT NULL
            FROM {relations.METADATA} m JOIN {relations.RAW_LOGS} USING(raw_id)
            LEFT JOIN {relations.CONVERSATION} c USING(conversation_id)"""
    ):
        if ready:
            if cid in found:
                raise ValueError(f"Already present in analytics: {cid}")
        else:
            if sha256(content).hexdigest() != digest or Path(path).stem != cid:
                raise ValueError("Damaged archive")
            add(content, path, projects[pid])
    return found
