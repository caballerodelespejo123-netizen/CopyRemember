"""Cross-platform paths and JSON settings management for Windows 11 and Linux."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


def get_platform_name() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "darwin":
        return "macos"
    return sys.platform


def is_wayland_session() -> bool:
    if get_platform_name() != "linux":
        return False
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    return session_type == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def get_desktop_environment() -> str:
    if get_platform_name() == "windows":
        return "Windows"
    return (
        os.environ.get("XDG_CURRENT_DESKTOP")
        or os.environ.get("DESKTOP_SESSION")
        or "Linux"
    )


def get_data_dir() -> Path:
    """Return persistent data directory (SQLite DB, cached images, settings).

    Can be overridden via the COPY_REMEMBER_DATA_DIR environment variable
    (useful for portable mode or automated tests).
    """
    override = os.environ.get("COPY_REMEMBER_DATA_DIR", "").strip()
    if override:
        base = Path(override).expanduser()
    elif sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        base = Path(appdata) / "CopyRemember"
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        base = Path(xdg_data) / "copy_remember"

    base.mkdir(parents=True, exist_ok=True)
    return base


def get_images_dir(data_dir: Path | None = None) -> Path:
    root = data_dir if data_dir is not None else get_data_dir()
    img_dir = root / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    return img_dir


def get_db_path(data_dir: Path | None = None) -> Path:
    root = data_dir if data_dir is not None else get_data_dir()
    return root / "history.db"


def get_settings_path(data_dir: Path | None = None) -> Path:
    root = data_dir if data_dir is not None else get_data_dir()
    return root / "settings.json"


def get_gnome_bridge_socket_path() -> Path:
    """Return the local Unix socket path shared with the GNOME Shell bridge extension."""
    override = os.environ.get("COPY_REMEMBER_BRIDGE_SOCK", "").strip()
    if override:
        return Path(override).expanduser()

    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if runtime_dir and os.path.isdir(runtime_dir):
        return Path(runtime_dir) / "copy_remember_bridge.sock"

    if hasattr(os, "getuid"):
        candidate = Path(f"/run/user/{os.getuid()}")
        if candidate.is_dir() and os.access(candidate, os.W_OK):
            return candidate / "copy_remember_bridge.sock"

    user = os.environ.get("USER") or (str(os.getuid()) if hasattr(os, "getuid") else "user")
    return Path("/tmp") / f"copy_remember_bridge_{user}.sock"


def is_gnome_desktop() -> bool:
    return get_platform_name() == "linux" and "gnome" in get_desktop_environment().lower()


@dataclass
class AppSettings:
    max_history_items: int = 200
    theme: str = "system"  # "system" | "light" | "dark"
    close_to_tray: bool = True
    always_on_top: bool = False
    record_images: bool = True
    ignore_whitespace_only: bool = True
    poll_interval_ms: int = 700
    max_image_mb: int = 15
    window_width: int = 960
    window_height: int = 640
    splitter_sizes: list[int] | None = None
    global_hotkey: str = "Ctrl+Alt+V"  # Used natively on Windows 11

    def normalized(self) -> "AppSettings":
        self.max_history_items = max(10, min(5000, int(self.max_history_items)))
        if self.theme not in ("system", "light", "dark"):
            self.theme = "system"
        self.poll_interval_ms = max(250, min(5000, int(self.poll_interval_ms)))
        self.max_image_mb = max(1, min(100, int(self.max_image_mb)))
        self.window_width = max(560, min(3840, int(self.window_width)))
        self.window_height = max(400, min(2160, int(self.window_height)))
        self.close_to_tray = bool(self.close_to_tray)
        self.always_on_top = bool(self.always_on_top)
        self.record_images = bool(self.record_images)
        self.ignore_whitespace_only = bool(self.ignore_whitespace_only)
        if not isinstance(self.global_hotkey, str):
            self.global_hotkey = "Ctrl+Alt+V"
        if self.splitter_sizes is not None:
            if (
                not isinstance(self.splitter_sizes, list)
                or len(self.splitter_sizes) != 2
                or not all(isinstance(v, int) and v > 0 for v in self.splitter_sizes)
            ):
                self.splitter_sizes = None
        return self


class SettingsManager:
    """Loads and saves AppSettings to JSON safely."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir if data_dir is not None else get_data_dir()
        self.path = get_settings_path(self.data_dir)

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings().normalized()
        try:
            raw: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return AppSettings().normalized()

        defaults = asdict(AppSettings())
        filtered = {k: v for k, v in raw.items() if k in defaults}
        try:
            return AppSettings(**filtered).normalized()
        except Exception:
            return AppSettings().normalized()

    def save(self, settings: AppSettings) -> None:
        settings.normalized()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(asdict(settings), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self.path)
