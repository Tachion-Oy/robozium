"""Environment-variable names, editor limits, and controlled settings."""

from os import environ
from pathlib import Path
from typing import Final, Literal

MODE: Final = "ROBOZIUM_MODE"
SKIP_IMPORTS: Final = "ROBOZIUM_SKIP_IMPORTS"
CONFIG: Final = "ROBOZIUM_CONFIG"
HUB_ROOT: Final = "ROBOZIUM_HUB_ROOT"
TOOL_DATA_DIR: Final = "ROBOZIUM_TOOL_DATA_DIR"
ENCRYPTED_ENV_PATH: Final = "ROBOZIUM_ENCRYPTED_ENV_PATH"
HOST_SCRIPT_SOCKET: Final = "ROBOZIUM_HOST_SCRIPT_SOCKET"
LOG_DIR: Final = "ROBOZIUM_LOG_DIR"
ENV_PASSWORD: Final = "ROBOZ_ENV_PASSWORD"
STREAM_MOCK_DELAY_S: Final = "ROBOZIUM_STREAM_MOCK_DELAY_S"
STREAM_MOCK_START_DELAY_S: Final = "ROBOZIUM_STREAM_MOCK_START_DELAY_S"

MAX_ENV_BYTES: Final = 256 * 1024
MAX_PACKAGE_BYTES: Final = 32 * 1024 * 1024
MAX_UNLOCK_BODY_BYTES: Final = 4096
MAX_PASSWORD_CHARS: Final = 1024

CONTROLLED_NAMES: Final = frozenset(
    {
        MODE,
        SKIP_IMPORTS,
        CONFIG,
        HUB_ROOT,
        TOOL_DATA_DIR,
        ENCRYPTED_ENV_PATH,
        HOST_SCRIPT_SOCKET,
        LOG_DIR,
        ENV_PASSWORD,
    }
)


def tool_storage(root: Path) -> dict[Literal["tool_data_dir"], str]:
    """Translate the desktop path to a sandbox-relative name before project copies.

    Settings inspection can run without the desktop layout. A configured host
    path must never redirect tool data through a symlink, even within the hub.
    """
    configured = environ.get(TOOL_DATA_DIR)
    if not configured:
        return {}
    path = Path(configured).absolute()
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f"{TOOL_DATA_DIR} must not traverse symlinks")
    return {"tool_data_dir": str(path.relative_to(root.resolve()))}
