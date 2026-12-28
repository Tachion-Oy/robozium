"""Scan only the configured project conversation trees."""

import os
from collections.abc import Iterator
from pathlib import Path
from time import time_ns

from roboz.runtime.persistence import active_marker_paths

from robozium.api.projects import Project
from robozium.project_identity import PROJECT_ID_FILE

from ..context import AnalyticsContext
from ..models import Document, Ingestion, ProjectSource, Version
from .reader import LOG_DIRECTORY_DEPTH, read_document


def projects(
    ctx: AnalyticsContext, report: Ingestion, project_only: bool
) -> Iterator[ProjectSource]:
    sandbox = ctx.sandbox
    if project_only and sandbox.scope is None:
        raise ValueError("project synchronization requires a scope")
    identities: dict[str, list[ProjectSource]] = {}
    for project in sorted(sandbox.projects.iterdir()):
        ctx.check_stop()
        if project.is_symlink() or not project.is_dir():
            continue
        selected = not project_only or project.name == sandbox.scope
        if not selected and not (project / PROJECT_ID_FILE).is_file():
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
        if project_only and not any(m.name == sandbox.scope for m in matches):
            continue
        if len(matches) > 1:
            for match in matches:
                report.report(match.name, "duplicate project ID")
            continue
        yield matches[0]


def discover(
    ctx: AnalyticsContext, source: ProjectSource, report: Ingestion,
    versions: dict[str, Version], project_only: bool,
) -> Iterator[tuple[Document, Version | None]]:
    cutoff_ns = time_ns()
    sandbox = ctx.sandbox
    root = sandbox.root
    try:
        scope = sandbox.for_project(source.name)
        project = scope.project
        logs = scope.logs
    except (OSError, ValueError, RuntimeError):
        report.report(source.name, "unsafe log directory")
        return
    missing = {cid for cid, (_, live) in versions.items() if live}

    def unreadable(error: OSError) -> None:
        report.report(project.name, "cannot scan conversation logs")

    if logs.resolve() != logs or not logs.is_relative_to(project):
        report.report(project.name, "unsafe log directory")
        return
    active: set[str] = set()
    folders = os.fwalk(logs, onerror=unreadable) if logs.is_dir() else ()
    for folder, directories, filenames, fd in folders:
        directories[:] = sorted(name for name in directories if not name.startswith("."))
        path = Path(folder)
        if path == logs:
            active = {marker.stem for marker in active_marker_paths(logs, directories)}
        if len(path.relative_to(logs).parts) != LOG_DIRECTORY_DEPTH:
            continue
        directories.clear()
        for name in sorted(filenames):
            if not name.endswith(".json") or name.startswith("."):
                continue
            ctx.check_stop()
            cid = Path(name).stem
            missing.discard(cid)
            version = versions.get(cid)
            if project_only and version and not version.provisional:
                report.unchanged += 1
                continue
            marked = cid in active
            if marked and not project_only:
                report.skipped_active += 1
                continue
            relative = (path / name).relative_to(root)
            try:
                document = read_document(fd, relative, source, cutoff_ns, marked)
            except (OSError, ValueError):
                report.report(relative.as_posix(), "cannot read log safely")
                continue
            if document is None:
                report.skipped_active += 1
                if version:
                    report.report(relative.as_posix(), "unstable replacement")
                continue
            if version and version == Version(document.sha256, marked):
                report.unchanged += 1
                continue
            if version and not version.provisional:
                report.report(document.source_path, "content changed for an archived conversation ID")
                continue
            yield document, version
    for cid in missing:
        report.report(cid, "missing provisional conversation log")
