"""Scan only the configured project conversation trees."""

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from time import time_ns

from roboz.runtime.persistence import active_marker_paths
from roboz.shed.sandbox import Sandbox

from ..models import Document, Ingestion
from .reader import read_document


def discover(
    sandbox: Sandbox, report: Ingestion, check_stop: Callable[[], None]
) -> Iterator[Document]:
    cutoff_ns = time_ns()
    root = sandbox.resolved_root
    for project in sorted(sandbox.projects_dir.iterdir()):
        check_stop()
        if project.is_symlink() or not project.is_dir():
            continue
        report.projects += 1
        logs = project / sandbox.logs
        if not logs.is_dir():
            continue
        if logs.resolve() != logs or not logs.is_relative_to(project):
            report.report(project.name, "unsafe log directory")
            continue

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
                if relative.stem in active:
                    report.skipped_active += 1
                    continue
                try:
                    document = read_document(fd, relative, project.name, cutoff_ns)
                except (OSError, ValueError):
                    report.report(relative.as_posix(), "cannot read log safely")
                    continue
                if document is None:
                    report.skipped_active += 1
                else:
                    yield document
