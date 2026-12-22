"""Optional native global hotkey helper (Windows 11 RegisterHotKey, no extra deps)."""

from __future__ import annotations

import ctypes
import sys
from typing import Callable

from PyQt5.QtCore import QAbstractNativeEventFilter, QObject, pyqtSignal

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_VK_MAP: dict[str, int] = {
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{chr(c): c for c in range(ord("0"), ord("9") + 1)},
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
    "SPACE": 0x20,
    "TAB": 0x09,
    "INSERT": 0x2D,
}


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """Parse hotkey string like 'Ctrl+Alt+V' into (win32_modifiers, virtual_key)."""
    parts = [p.strip().upper() for p in spec.split("+") if p.strip()]
    if len(parts) < 2:
        return None

    mods = MOD_NOREPEAT
    vk: int | None = None
    for part in parts:
        if part in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif part == "ALT":
            mods |= MOD_ALT
        elif part == "SHIFT":
            mods |= MOD_SHIFT
        elif part in ("WIN", "SUPER", "META"):
            mods |= MOD_WIN
        elif part in _VK_MAP and vk is None:
            vk = _VK_MAP[part]
        else:
            return None

    if vk is None or mods == MOD_NOREPEAT:
        return None
    return mods, vk


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, callback: Callable[[], None]) -> None:
        super().__init__()
        self._hotkey_id = hotkey_id
        self._callback = callback

    def nativeEventFilter(self, event_type: bytes, message: object) -> tuple[bool, int]:
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                from ctypes import wintypes

                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                    self._callback()
                    return True, 0
            except Exception:
                pass
        return False, 0


class GlobalHotkeyManager(QObject):
    """Registers an optional system-wide toggle hotkey on Windows 11.

    On Linux Wayland/X11, global hotkeys are best bound at the desktop level to
    `copy-remember --toggle` (single-instance IPC), which is also documented and
    automated via `scripts/install_linux_desktop.sh`.
    """

    triggered = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hotkey_id = 0xC091
        self._registered = False
        self._filter: _WinHotkeyEventFilter | None = None
        self._spec = ""

    @property
    def is_supported(self) -> bool:
        return sys.platform.startswith("win")

    @property
    def is_registered(self) -> bool:
        return self._registered

    @property
    def active_spec(self) -> str:
        return self._spec if self._registered else ""

    def register(self, app: object, spec: str) -> bool:
        self.unregister(app)
        if not self.is_supported or not spec.strip():
            return False

        parsed = parse_hotkey(spec)
        if parsed is None:
            return False
        mods, vk = parsed

        try:
            user32 = ctypes.windll.user32
            ok = bool(user32.RegisterHotKey(None, self._hotkey_id, mods, vk))
            if not ok:
                return False
            self._filter = _WinHotkeyEventFilter(self._hotkey_id, self.triggered.emit)
            app.installNativeEventFilter(self._filter)  # type: ignore[attr-defined]
            self._registered = True
            self._spec = spec.strip()
            return True
        except Exception:
            return False

    def unregister(self, app: object | None = None) -> None:
        if not self._registered:
            return
        try:
            if app is not None and self._filter is not None:
                app.removeNativeEventFilter(self._filter)  # type: ignore[attr-defined]
            if self.is_supported:
                ctypes.windll.user32.UnregisterHotKey(None, self._hotkey_id)
        except Exception:
            pass
        self._filter = None
        self._registered = False
        self._spec = ""
