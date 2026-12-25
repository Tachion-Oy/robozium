"""Discover private capability packages in the application's local directory."""

import json
import subprocess
import sys
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from functools import cache
from hashlib import file_digest, sha256
from importlib import import_module, invalidate_caches
from importlib.machinery import ModuleSpec
from importlib.metadata import distributions, version
from keyword import iskeyword
from pathlib import Path, PurePosixPath
from shutil import which
from sysconfig import get_platform
from tempfile import TemporaryDirectory
from threading import RLock
from types import ModuleType
from typing import Literal, cast
from uuid import uuid4

from packaging.specifiers import SpecifierSet
from packaging.version import Version
from roboz.deployment import Capability

_IMPORT_LOCK = RLock()
_LOCAL_PACKAGE_PREFIX = "_robozium_local_"
CATALOG_FILE = "robozium.json"

type Kind = Literal["tool", "skill"]
_PACKAGE_LISTS: dict[str, Kind] = {"tools": "tool", "skills": "skill"}
_ENV_EXAMPLE_NAMES = ("env.example", ".env.example")
_ROBOZIFY_021 = (
    "f15ee10e4a415f79eea8b611ddcd429d86d7389ba837de0d9850b7bdd58b1534",
    "5e30eba20bb53bd1e04e3b27c99999cc5e2418e8b5a283f83b1421e8e1c5986f",
)


@dataclass(frozen=True)
class Catalog:
    """What an imported folder declares: packages by kind and example settings files."""

    packages: dict[PurePosixPath, Kind]
    env: tuple[PurePosixPath, ...]
    release: str | None
    requires_roboz: str | None


def read_catalog(folder: Path) -> Catalog:
    """Read and check the folder's robozium.json and its example files.

    Listed packages are checked only when loaded, so a broken package never
    hides the folder's example settings. Nothing in the folder is executed.
    """
    try:
        lists, release, requires = _read_lists(folder / CATALOG_FILE)
        packages: dict[PurePosixPath, Kind] = {
            path: kind for key, kind in _PACKAGE_LISTS.items() for path in lists[key]
        }
        _check_packages(packages)
        _check_examples(folder, lists["env"])
    except ValueError as exc:
        raise ValueError(f"{folder.name}: {exc}") from None
    return Catalog(packages, tuple(lists["env"]), release, requires)


def _legacy_robozify(folder: Path) -> bool:
    """Recognize the exact unversioned RoboZify 0.2.1 upload, regardless of folder name."""
    manifest, upload = _ROBOZIFY_021
    if sha256((folder / CATALOG_FILE).read_bytes()).hexdigest() != manifest:
        return False
    digest = sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            return False
        if path.is_file():
            with path.open("rb") as source:
                digest.update(path.relative_to(folder).as_posix().encode() + b"\0" + file_digest(source, "sha256").digest())
    return digest.hexdigest() == upload


def _read_lists(file: Path) -> tuple[dict[str, list[PurePosixPath]], str | None, str | None]:
    """robozium.json as its "tools", "skills" and "env" lists, each path listed once."""
    if file.is_symlink() or not file.is_file():
        raise ValueError(f"{CATALOG_FILE} is missing at the folder root")
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (UnicodeError, ValueError):
        raise ValueError(f"{CATALOG_FILE} is not valid JSON") from None
    keys = (*_PACKAGE_LISTS, "env")
    if not isinstance(data, dict) or not set(data) <= {*keys, "version", "requires_roboz"}:
        raise ValueError(f"{CATALOG_FILE} accepts only version, requires_roboz, tools, skills and env")
    lists: dict[str, list[PurePosixPath]] = {}
    for key in keys:
        values = data.get(key, [])
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise ValueError(f'"{key}" in {CATALOG_FILE} must be a list of paths')
        lists[key] = [_relative_path(value) for value in values]
    every = [path for paths in lists.values() for path in paths]
    for path in every:
        if every.count(path) > 1:
            raise ValueError(f"{path} is listed twice in {CATALOG_FILE}")
    for key in ("version", "requires_roboz"):
        if key in data and not isinstance(data[key], str):
            raise ValueError(f"{key} must be a string")
    return lists, data.get("version"), data.get("requires_roboz")


def _relative_path(value: str) -> PurePosixPath:
    """A catalog entry as a path; "./a", "a/" and "a//b" are refused, not normalized."""
    path = PurePosixPath(value)
    normalized = str(path) == value and "\\" not in value
    inside = path.parts and not path.is_absolute() and ".." not in path.parts
    if not (normalized and inside):
        raise ValueError(f"{value!r} in {CATALOG_FILE} must be a relative path inside the folder")
    return path


def _check_packages(packages: dict[PurePosixPath, Kind]) -> None:
    if not packages:
        raise ValueError(f"{CATALOG_FILE} lists no tools or skills")
    for path in packages:
        if not all(part.isidentifier() and not iskeyword(part) for part in path.parts):
            raise ValueError(f"{path} is not a valid Python package path")
        if any(parent in packages for parent in path.parents):
            raise ValueError(f"{path} is inside another listed package")


def _check_examples(folder: Path, env: list[PurePosixPath]) -> None:
    for path in env:
        if path.name not in _ENV_EXAMPLE_NAMES:
            raise ValueError(f"{path} in {CATALOG_FILE} must be named env.example or .env.example")
    missing = [path for path in env if not _inside_file(folder.resolve(), Path(path))]
    if missing:
        raise ValueError(_not_in_folder(missing))


def _not_in_folder(paths: list[PurePosixPath]) -> str:
    return f"listed in {CATALOG_FILE} but not in the folder: {', '.join(map(str, paths))}"


@dataclass(frozen=True)
class LocalPackages:
    """Loaded packages by path, and imported folders that could not load, with why.

    An imported folder is a plugin: one that fails is skipped and reported, so
    the application still starts and the folder can be removed in the HUD.
    """

    capabilities: dict[Path, tuple[Capability, ...]]
    broken: dict[str, str]


type _Packages = dict[Path, Kind | None]


def load_local_packages(config_dir: Path) -> LocalPackages:
    """Load packages from local/, retaining their paths.

    Parent registration files are never executed. Successful loads are cached
    per configuration; restart the API to discover private changes. A failure
    in local/skills or local/tools stops the load and discards the isolated
    namespace so corrected packages can be retried; an imported folder that
    fails is reported in ``broken`` instead.
    """
    config_dir = config_dir.resolve()
    with _IMPORT_LOCK:
        try:
            return _load_local_packages(config_dir)
        except Exception as exc:
            raise RuntimeError(f"Invalid local capabilities for {config_dir}: {exc}") from exc


@cache
def _load_local_packages(config_dir: Path) -> LocalPackages:
    root = (config_dir / "local").resolve()
    own, folders, broken = _discover_packages(root)
    dependencies = _install_folders(
        config_dir, _requirements(root, own), _folder_requirements(root, folders, broken), broken
    )
    namespace = _LOCAL_PACKAGE_PREFIX + sha256(str(config_dir).encode()).hexdigest()
    with ExitStack() as rollback:
        rollback.callback(_discard_namespace, namespace)
        if dependencies is not None:
            sys.path.append(str(dependencies))
            rollback.callback(sys.path.remove, str(dependencies))
        _register_namespace(namespace, config_dir)
        source = f"{namespace}.source_0"
        _register_roots(source, root)
        labels: dict[str, Path] = {}
        capabilities = _import_packages(root, own, source, labels)
        for name, packages in folders.items():
            if name in broken:
                continue
            attempt = dict(labels)
            try:
                capabilities.update(_import_packages(root, packages, source, attempt))
            except Exception as exc:
                broken[name] = str(exc)
                _discard_namespace(f"{source}.imports.{name}")
            else:
                labels = attempt
        rollback.pop_all()
    return LocalPackages(capabilities, broken)


def _discover_packages(root: Path) -> tuple[_Packages, dict[str, _Packages], dict[str, str]]:
    """Find packages under skills/ and tools/, and those each imported folder's catalog lists.

    Returns the skills/ and tools/ packages, each readable imported folder's
    packages, and why each unreadable imported folder was skipped.
    """
    own: _Packages = {}
    folders: dict[str, _Packages] = {}
    broken: dict[str, str] = {}
    for kind in ("skills", "tools", "imports"):
        directory = root / kind
        if not directory.exists():
            continue
        if not directory.resolve().is_relative_to(root) or not directory.is_dir():
            raise ValueError(f"invalid local capability directory {directory}")
        for child in sorted(directory.iterdir()):
            if kind == "imports":
                if child.is_dir() and not child.name.startswith("."):
                    try:
                        folders[child.name] = _catalog_packages(root, child, read_catalog(child))
                    except (OSError, ValueError) as exc:
                        broken[child.name] = str(exc)
                continue
            entrypoint = child / "__init__.py"
            if not child.is_dir() or not (entrypoint.exists() or entrypoint.is_symlink()):
                continue
            if not child.name.isidentifier() or iskeyword(child.name):
                raise ValueError(f"invalid Python package name: {child}")
            package = child.relative_to(root)
            _local_file(root, package / "__init__.py", "package entrypoint")
            own[package] = None
    return own, folders, broken


def _catalog_packages(root: Path, folder: Path, catalog: Catalog) -> _Packages:
    if not folder.name.isidentifier() or iskeyword(folder.name):
        raise ValueError(f"invalid imported folder name: {folder}")
    if folder.is_symlink() or not folder.resolve().is_relative_to(root):
        raise ValueError(f"imported folder must stay inside {root}: {folder}")
    release, requires = catalog.release, catalog.requires_roboz
    if release is None and requires is None and _legacy_robozify(folder):
        release, requires = "0.2.1", "==0.37.1"
    if not release or not requires or not (spec := SpecifierSet(requires)):
        raise ValueError(f"{folder.name}: Missing version or requires_roboz range. Import an updated package.")
    release = Version(release)
    installed = version("roboz")
    if installed not in spec:
        raise ValueError(
            f"{folder.name} version {release} requires RoboZ {requires}. This app has {installed}. "
            "Import a compatible version."
        )
    base = folder.relative_to(root)
    missing = [path / "__init__.py" for path in catalog.packages if not _inside_file(root, base / path / "__init__.py")]
    if missing:
        raise ValueError(f"{folder.name}: {_not_in_folder(missing)}")
    return {base / path: kind for path, kind in catalog.packages.items()}


def _register_namespace(name: str, directory: Path) -> None:
    module = ModuleType(name)
    module.__path__ = [str(directory)]
    module.__package__ = name
    module.__spec__ = ModuleSpec(name, loader=None, is_package=True)
    module.__spec__.submodule_search_locations = module.__path__
    sys.modules[name] = module


def _discard_namespace(name: str) -> None:
    for key in tuple(sys.modules):
        if key == name or key.startswith(name + "."):
            del sys.modules[key]


def _register_roots(namespace: str, root: Path) -> None:
    invalidate_caches()
    _register_namespace(namespace, root)
    for kind in ("skills", "tools", "imports"):
        _register_namespace(f"{namespace}.{kind}", root / kind)


def _import_packages(
    root: Path, packages: _Packages, namespace: str, labels: dict[str, Path]
) -> dict[Path, tuple[Capability, ...]]:
    capabilities: dict[Path, tuple[Capability, ...]] = {}
    for package, expected in packages.items():
        for depth in range(2, len(package.parts)):
            parent = f"{namespace}.{'.'.join(package.parts[:depth])}"
            if parent not in sys.modules:
                _register_namespace(parent, root.joinpath(*package.parts[:depth]))
        entrypoint = root / package / "__init__.py"
        values = _import_capabilities(f"{namespace}.{'.'.join(package.parts)}", entrypoint)
        for capability in values:
            kind = "tool" if capability.loading is None else "skill"
            if expected is not None and kind != expected:
                raise ValueError(
                    f"{entrypoint}: listed under {expected}s in {CATALOG_FILE} but exports "
                    f"{kind} {capability.name!r}"
                )
            label = capability.name
            if label in labels:
                raise ValueError(
                    f"duplicate capability name {label!r} in {entrypoint}; also exported by "
                    f"{labels[label]}. Give each capability a unique label name"
                )
            labels[label] = entrypoint
        capabilities[root / package] = values
    return capabilities


def _import_capabilities(module_name: str, entrypoint: Path) -> tuple[Capability, ...]:
    try:
        module = import_module(module_name)
        names = getattr(module, "__all__", [name for name in vars(module) if not name.startswith("_")])
        exports = [getattr(module, name) for name in names]
        values: list[Capability] = []
        for value in exports:
            if isinstance(value, Capability) and all(value is not prior for prior in values):
                values.append(value)
        for value in exports:
            if (isinstance(value, type) and issubclass(value, Capability) and value is not Capability
                    and not any(type(instance) is value for instance in values)):
                values.append(cast(Callable[[], Capability], value)())
        if not values:
            raise TypeError("export a RoboZ Capability instance or a Capability subclass with a no-argument constructor")
        return tuple(values)
    except Exception as exc:
        raise RuntimeError(f"{entrypoint}: {exc}") from exc


def _inside_file(root: Path, relative: Path | PurePosixPath) -> bool:
    file = (root / relative).resolve()
    return not relative.is_absolute() and file.is_relative_to(root) and file.is_file()


def _local_file(root: Path, relative: Path, label: str) -> Path:
    if not _inside_file(root, relative):
        raise ValueError(f"{label}: missing or invalid local file {relative}")
    return (root / relative).resolve()


def _requirements(root: Path, packages: _Packages) -> list[Path]:
    """Each package's requirements file; required under skills/ and tools/, optional in imports."""
    return [
        _local_file(root, package / "requirements.txt", "requirements file")
        for package in packages
        if package.parts[0] != "imports" or (root / package / "requirements.txt").exists()
    ]


def _folder_requirements(
    root: Path, folders: dict[str, _Packages], broken: dict[str, str]
) -> dict[str, list[Path]]:
    requirements: dict[str, list[Path]] = {}
    for name, packages in folders.items():
        try:
            requirements[name] = _requirements(root, packages)
        except (OSError, ValueError) as exc:
            broken[name] = str(exc)
    return requirements


def _install(config_dir: Path, requirements: list[Path]) -> Path | None:
    if not any(file.read_text(encoding="utf-8").strip() for file in requirements):
        return None
    return _install_requirements(config_dir, requirements)


def _install_folders(
    config_dir: Path, own: list[Path], folders: dict[str, list[Path]], broken: dict[str, str]
) -> Path | None:
    """Install everything together; if that fails, skip the folders that cannot join.

    Requirements in skills/ and tools/ must always install. Each imported folder
    is then added in order, and one whose requirements conflict is marked broken.
    """
    usable = {name: files for name, files in folders.items() if name not in broken}
    try:
        return _install(config_dir, own + [file for files in usable.values() for file in files])
    except (RuntimeError, ValueError):
        if not usable:
            raise
    accepted = list(own)
    result = _install(config_dir, accepted)
    for name, files in usable.items():
        try:
            result = _install(config_dir, accepted + files)
        except (RuntimeError, ValueError) as exc:
            broken[name] = str(exc)
        else:
            accepted += files
    return result


def inspect_import(
    config_dir: Path, folder: Path, catalog: Catalog
) -> tuple[Capability, ...]:
    """Validate a staged folder's listed packages with the startup loader, without activating them.

    Its requirements must install together with those of every working import.
    """
    with _IMPORT_LOCK, ExitStack() as cleanup:
        local_root = (config_dir / "local").resolve()
        own, folders, broken = _discover_packages(local_root)
        root = folder.parent.parent
        packages = _catalog_packages(root, folder, catalog)
        requirements = _folder_requirements(local_root, folders, broken)
        requirements[folder.name] = _requirements(root, packages)
        dependencies = _install_folders(config_dir, _requirements(local_root, own), requirements, broken)
        if folder.name in broken:
            raise RuntimeError(broken[folder.name])
        if dependencies is not None:
            sys.path.append(str(dependencies))
            cleanup.callback(sys.path.remove, str(dependencies))
        namespace = _LOCAL_PACKAGE_PREFIX + uuid4().hex
        cleanup.callback(_discard_namespace, namespace)
        _register_roots(namespace, root)
        imported = _import_packages(root, packages, namespace, {})
        return tuple(value for values in imported.values() for value in values)


def _install_requirements(config_dir: Path, requirements: list[Path]) -> Path:
    uv = which("uv")
    if uv is None:
        raise RuntimeError("Local capability dependencies require uv in the API environment")
    target = _dependency_cache(config_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temporary:
        constraints = Path(temporary) / "base-constraints.txt"
        _write_installed_constraints(constraints)
        command = [
            uv, "pip", "install", "--python", sys.executable,
            "--target", str(target), "--constraint", str(constraints),
        ]
        for requirements_file in requirements:
            command.extend(("-r", str(requirements_file)))
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=180, check=False
        )
        if result.returncode:
            detail = (result.stderr or result.stdout).strip()
            files = ", ".join(str(file) for file in requirements)
            raise RuntimeError(
                f"Could not install local requirements ({files}). "
                "Dependencies must be compatible with each other and the pinned "
                f"application environment: {detail}"
            )
    return target


def _dependency_cache(config_dir: Path) -> Path:
    environment = sha256(str(Path(sys.prefix).resolve()).encode()).hexdigest()[:8]
    key = f"{sys.implementation.cache_tag}-{get_platform()}-{environment}"
    return config_dir / ".runtime" / "local-deps" / key


def _write_installed_constraints(path: Path) -> None:
    installed = {
        distribution.metadata["Name"]: distribution.version
        for distribution in distributions()
        if distribution.metadata["Name"]
    }
    path.write_text(
        "".join(f"{name}=={version}\n" for name, version in sorted(installed.items()))
    )
