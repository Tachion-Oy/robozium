"""Project-list state composition for the API."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, TypedDict

from roboz.shed.sandbox import Sandbox

from robozium.api.state import ProjectRunItem, RunStatus
from robozium.project_identity import METADATA_DIRECTORY, ensure_project_id

ATTACHMENTS_DIRECTORY: Final = ".robozium-attachments"
ARCHIVED_FILE: Final = Path(METADATA_DIRECTORY) / "archived"
CAPABILITIES_FILE: Final = Path(METADATA_DIRECTORY) / "capabilities.json"


@dataclass(frozen=True)
class Project:
    """API-owned project identity with paths derived by the configured sandbox."""

    sandbox: Sandbox
    slug: str

    def __post_init__(self) -> None:
        if self.sandbox.scope != self.slug:
            raise ValueError("project slug must match the sandbox scope")
        root = self.root
        for folder in (self.logs, self.snapshots, self.memory):
            if folder == root or not folder.is_relative_to(root):
                raise ValueError("persistence folders must stay within their project")

    @property
    def root(self) -> Path:
        return self.sandbox.project

    def ensure_id(self) -> str:
        """Read or assign the project's persistent UUID."""
        return ensure_project_id(self.root)

    @property
    def attachments_dir(self) -> Path:
        """Where this project's runs keep their temporary files, one folder per run."""
        return self.root / ATTACHMENTS_DIRECTORY

    @property
    def logs(self) -> Path:
        return self.sandbox.logs

    @property
    def snapshots(self) -> Path:
        return self.sandbox.snapshots

    @property
    def memory(self) -> Path:
        return self.sandbox.memory

    def _metadata_file(self, relative: Path) -> Path:
        path = self.root / relative
        if (
            path.parent.is_symlink()
            or path.is_symlink()
            or path.parent.resolve() != path.parent
        ):
            raise ValueError("project settings must not use symbolic links")
        return path

    @property
    def capabilities_file(self) -> Path:
        return self._metadata_file(CAPABILITIES_FILE)

    @property
    def archived_file(self) -> Path:
        return self._metadata_file(ARCHIVED_FILE)

    def artifact_dir(self, name: str) -> Path:
        return self.sandbox.artifact(name)


class ProjectStatus(StrEnum):
    RUNNING = "running"
    AWAITING_USER_INPUT = "awaiting_user_input"
    CANCELLING = "cancelling"
    SYNCING = "syncing"
    DORMANT = "dormant"
    ARCHIVED = "archived"


class ProjectListItem(TypedDict):
    slug: str
    status: ProjectStatus
    run_id: str | None
    created_at: float | None


def _is_live(run: ProjectRunItem) -> bool:
    return run["status"] in {
        RunStatus.QUEUED,
        RunStatus.RUNNING,
        RunStatus.AWAITING_USER_INPUT,
        RunStatus.CANCELLING,
    }


def _live_status(run: ProjectRunItem) -> ProjectStatus:
    if run["status"] == RunStatus.QUEUED:
        return ProjectStatus.RUNNING
    return ProjectStatus(run["status"])


def compose_project_list(
    *,
    projects: Iterable[Project],
    runs: Iterable[ProjectRunItem],
    cancelling_projects: Collection[str] = (),
    active_background_sync_projects: Collection[str] = (),
    archived_projects: Collection[str] = (),
) -> list[ProjectListItem]:
    live_by_project = {run["project"]: run for run in runs if _is_live(run)}

    slugs = (
        {project.slug for project in projects}
        | set(live_by_project)
        | set(cancelling_projects)
    )

    rows: list[ProjectListItem] = []
    for slug in slugs:
        run = live_by_project.get(slug)
        if run is not None:
            rows.append(
                {
                    "slug": slug,
                    "status": (
                        ProjectStatus.CANCELLING
                        if slug in cancelling_projects
                        else _live_status(run)
                    ),
                    "run_id": run["run_id"],
                    "created_at": run["created_at"],
                }
            )
            continue
        if slug in cancelling_projects:
            status = ProjectStatus.CANCELLING
        elif slug in active_background_sync_projects:
            status = ProjectStatus.SYNCING
        elif slug in archived_projects:
            status = ProjectStatus.ARCHIVED
        else:
            status = ProjectStatus.DORMANT
        rows.append(
            {
                "slug": slug,
                "status": status,
                "run_id": None,
                "created_at": None,
            }
        )

    return sorted(rows, key=lambda row: row["slug"])


__all__ = ["Project", "ProjectListItem", "ProjectStatus", "compose_project_list"]
