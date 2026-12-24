"""Scan only the configured project conversation trees."""

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from time import time_ns

from roboz.runtime.persistence import active_marker_paths
from roboz.shed.sandbox import Sandbox

from robozium.api.projects import Project

from ..models import Document, Ingestion, ProjectSource
from .reader import decode, read_document


def projects(
    sandbox: Sandbox, report: Ingestion, check_stop: Callable[[], None],
    *, live: bool = False,
) -> Iterator[ProjectSource]:
    if live and sandbox.scope is None:
        raise ValueError("project synchronization requires a scope")
    identities: dict[str, list[ProjectSource]] = {}
    for project in sorted(sandbox.projects_dir.iterdir()):
        check_stop()
        if project.is_symlink() or not project.is_dir():
            continue
        selected = not live or project.name == sandbox.scope
        if not selected and not (project / ".robozium/project.json").is_file():
            continue
        if selected:
            report.projects += 1
        try:
            scope = Project(sandbox.for_project(project.name), project.name)
            identity = scope.ensure_id()
            archived = scope.archived_file.exists()
        except (OSError, ValueError, RuntimeError):
            if selected:
                report.report(project.name, "cannot read project metadata safely")
            continue
        identities.setdefault(identity, []).append(ProjectSource(identity, project.name, archived))

    for matches in identities.values():
        check_stop()
        if live and not any(m.name == sandbox.scope for m in matches):
            continue
        if len(matches) > 1:
            for match in matches:
                report.report(match.name, "duplicate project ID")
            continue
        yield matches[0]


def discover(
    sandbox: Sandbox, source: ProjectSource, report: Ingestion, check_stop: Callable[[], None],
    *, known: dict[str, bool] | None = None, only: frozenset[str] | None = None,
) -> Iterator[Document]:
    cutoff_ns = time_ns()
    root = sandbox.resolved_root
    project = sandbox.projects_dir / source.name
    logs = project / sandbox.logs
    if not logs.is_dir():
        return
    if logs.resolve() != logs or not logs.is_relative_to(project):
        report.report(project.name, "unsafe log directory")
        return

    def unreadable(error: OSError) -> None:
        report.report(project.name, "cannot scan conversation logs")

    active: set[str] = set()
    for folder, directories, filenames, fd in os.fwalk(logs, onerror=unreadable):
        directories[:] = sorted(name for name in directories if not name.startswith("."))
        path = Path(folder)
        if path == logs:
            active = {marker.stem for marker in active_marker_paths(logs, directories)}
        if len(path.relative_to(logs).parts) != 4:
            continue
        directories.clear()
        for name in sorted(filenames):
            if not name.endswith(".json") or name.startswith("."):
                continue
            check_stop()
            relative = (path / name).relative_to(root)
            if only is not None and relative.stem not in only:
                continue
            running = relative.stem in active
            if running and known is None:
                report.skipped_active += 1
                continue
            try:
                result = read_document(fd, relative, cutoff_ns)
            except (OSError, ValueError):
                report.report(relative.as_posix(), "cannot read log safely")
                continue
            if result is None:
                report.skipped_active += 1
                continue
            content, digest = result
            if known is not None and known.get(digest) == running:
                report.unchanged += 1
                continue
            header = decode(content, incremental=known is not None)
            if running and (header is None or header.conversation_id != relative.stem
                            or header.status != "running"):
                report.skipped_active += 1
                continue
            yield Document(source, relative.as_posix(), content, digest, header, running)
