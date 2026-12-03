"""Application-wide constants and persistent paths.

The database is deliberately stored outside the application bundle so that
replacing / updating the executable never touches user data.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "MockTest Tracker"
APP_ID = "MockTestTracker"
APP_VERSION = "1.0.0"
ORG_NAME = "MockTestTracker"

# Default marking schemes are NOT assumed: every test stores its own totals.

DB_FILENAME = "mocktest_tracker.db"


def data_dir() -> Path:
    """Return the persistent user-data directory.

    Windows: %LOCALAPPDATA%\\MockTestTracker
    macOS:   ~/Library/Application Support/MockTestTracker
    Linux:   $XDG_DATA_HOME/mocktest-tracker (fallback ~/.local/share/...)

    The directory is created on demand.
    """
    override = os.environ.get("MOCKTEST_TRACKER_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    elif sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(base) / APP_ID
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_ID
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        path = Path(base) / "mocktest-tracker"

    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_dir() / DB_FILENAME


def backup_dir() -> Path:
    path = data_dir() / "backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(relative: str) -> Path:
    """Resolve a bundled asset both in development and inside PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative


def icon_path() -> Path:
    return resource_path(os.path.join("assets", "app_icon.png"))
