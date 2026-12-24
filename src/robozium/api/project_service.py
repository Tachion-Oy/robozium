"""Project operations and activity coordination, independent of HTTP routing."""

import shutil
from collections.abc import Generator
from contextlib import contextmanager
from threading import RLock

from roboz.runtime.persistence import active_marker_paths, clear_active_markers

from robozium.analytics.lifecycle import recover_analytics
from robozium.api.attachments import remove_attachments
from robozium.api.credentials import LoadedCredentials
from robozium.api.errors import ProjectBusyError, RestartRequiredError
from robozium.api.projects import Project, ProjectListItem, compose_project_list
from robozium.api.run_manager import RunManager
from robozium.api.state import CapabilitySelection
from robozium.hub.application import Hub


class ProjectService:
    def __init__(self, hub: Hub, manager: RunManager, credentials: LoadedCredentials) -> None:
        self._hub = hub
        self._manager = manager
        self._credentials = credentials
        self._lock = RLock()

    def _projects(self) -> list[Project]:
        directory = self._hub.settings.sandbox.projects_dir
        if not directory.is_dir():
            return []
        return [
            self._hub.project(child.name)
            for child in directory.iterdir()
            if child.is_dir()
        ]

    def recover(self) -> None:
        """Discard activity markers left by a previous process before accepting work."""
        sandbox = self._hub.settings.sandbox
        root = sandbox.resolved_root
        allowed = {sandbox.readonly, sandbox.shared, sandbox.projects}
        tool_data = self._hub.tool_data_dir(sandbox)
        if tool_data.parent == root:
            allowed.add(tool_data.name)
        if root.exists():
            unexpected = sorted(
                child.name
                for child in root.iterdir()
                if child.is_dir()
                and child.name not in allowed
                and not child.name.startswith(".")
            )
            if unexpected:
                raise ValueError(
                    f"Unexpected folders in sandbox root {root}: {', '.join(unexpected)}"
                )
        interrupted: list[tuple[Project, set[str]]] = []
        with self._lock:
            for project in self._projects():
                remove_attachments(project.attachments_dir)
                if self._hub.deployment is None and project.logs.is_dir():
                    agents = {path.name for path in project.logs.iterdir() if path.is_dir()}
                    ids = {p.stem for p in active_marker_paths(project.logs, agents)}
                    interrupted.append((project, ids))
                clear_active_markers(project.logs)
        if interrupted:
            recover_analytics(tool_data, self._hub.analytics_shared, interrupted)

    def _existing(self, name: str) -> Project:
        project = self._hub.project(name)
        root = project.root.resolve()
        if root.parent != self._hub.settings.sandbox.projects_dir.resolve():
            raise RuntimeError("invalid project path")
        if not root.is_dir():
            raise FileNotFoundError("unknown project")
        return project

    def _active(self, project: Project) -> bool:
        if self._manager.project_is_busy(project.slug, background_only=True):
            return True
        if not project.logs.is_dir():
            return False
        names = {path.name for path in project.logs.iterdir() if path.is_dir()}
        return bool(active_marker_paths(project.logs, names))

    @contextmanager
    def stopped_runs(self) -> Generator[None]:
        """Serialize configuration writes with run creation while all work is stopped."""
        with self._lock:
            if any(
                not run["status"].is_terminal
                for run in self._manager.list_project_runs()
            ) or any(
                self._manager.project_is_busy(project.slug) or self._active(project)
                for project in self._projects()
            ):
                raise ProjectBusyError(
                    "Cancel all runs and background work before editing"
                )
            yield

    def create(self, name: str) -> str:
        with self._lock:
            project = self._hub.project(name)
            project.root.mkdir(parents=True, exist_ok=False)
            project.ensure_id()
            return project.slug

    @contextmanager
    def access(self, name: str) -> Generator[Project]:
        """Keep an existing project available until the caller finishes its operation."""
        with self._lock:
            yield self._existing(name)

    def prepare_run(
        self, name: str, *, capabilities: CapabilitySelection | None = None
    ) -> str:
        """Check the project and ask the manager to register or reuse a run."""
        with self._lock:
            if self._credentials.restart_required:
                raise RestartRequiredError()
            project = self._existing(name)
            for directory in (
                project.sandbox.readonly_dir,
                project.sandbox.shared_dir,
                project.sandbox.projects_dir,
            ):
                directory.mkdir(parents=True, exist_ok=True)
            return self._manager.create(
                project,
                capabilities=capabilities,
                background_sync_active=self._active(project),
            )

    def list(self) -> list[ProjectListItem]:
        with self._lock:
            projects = self._projects()
            active = {project.slug for project in projects if self._active(project)}
            cancelling = {
                project.slug
                for project in projects
                if self._manager.project_is_cancelling(
                    project.slug, background_sync_active=project.slug in active
                )
            }
            return compose_project_list(
                projects=projects,
                runs=self._manager.list_project_runs(
                    active_background_sync_projects=active
                ),
                cancelling_projects=cancelling,
                active_background_sync_projects=active,
                archived_projects={
                    project.slug
                    for project in projects
                    if project.archived_file.exists()
                },
            )

    def set_archived(self, name: str, archived: bool) -> None:
        with self._lock:
            marker = self._existing(name).archived_file
            if archived:
                marker.parent.mkdir(exist_ok=True)
                marker.touch()
            else:
                marker.unlink(missing_ok=True)

    def delete(self, name: str) -> None:
        with self._lock:
            project = self._existing(name)

            def remove() -> None:
                if self._active(project):
                    raise ProjectBusyError("project has an active run; cancel it first")
                shutil.rmtree(project.root)

            self._manager.retire_project(project.slug, remove)

    def rename(self, name: str, new_name: str) -> str:
        """Move an idle project's folder to the new name's slug and return that slug."""
        with self._lock:
            project = self._existing(name)
            renamed = self._hub.project(new_name)
            if renamed.slug == project.slug:
                return project.slug
            if renamed.root.exists():
                raise FileExistsError(renamed.slug)

            def move() -> None:
                if self._active(project):
                    raise ProjectBusyError("project has an active run; cancel it first")
                project.ensure_id()
                project.root.rename(renamed.root)

            self._manager.retire_project(project.slug, move)
            return renamed.slug

    def cancel(self, name: str) -> bool:
        with self._lock:
            return self._manager.cancel_runs_for_project(self._existing(name).slug)
