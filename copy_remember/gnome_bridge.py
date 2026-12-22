"""Local Unix socket server receiving real-time clipboard updates from GNOME Shell."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Literal

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtNetwork import QLocalServer, QLocalSocket

from copy_remember.config import get_gnome_bridge_socket_path

GNOME_EXTENSION_UUID = "copy-remember-bridge@copyremember.local"
BridgeInstallStatus = Literal["enabled", "installed", "missing"]


def get_gnome_extension_dir() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(xdg_data) / "gnome-shell" / "extensions" / GNOME_EXTENSION_UUID


def get_gnome_bridge_extension_status() -> BridgeInstallStatus:
    """Inspect whether the GNOME Shell clipboard bridge extension is installed/enabled."""
    ext_dir = get_gnome_extension_dir()
    if not (ext_dir / "metadata.json").exists():
        return "missing"

    gnome_ext = shutil.which("gnome-extensions")
    if gnome_ext:
        try:
            proc = subprocess.run(
                [gnome_ext, "info", GNOME_EXTENSION_UUID],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            out = proc.stdout or ""
            for line in out.splitlines():
                lower = line.strip().lower()
                if lower.startswith("state:") and ("active" in lower or "enabled" in lower):
                    return "enabled"
                if lower.startswith("enabled:") and "yes" in lower:
                    return "enabled"
        except Exception:
            pass

    gsettings = shutil.which("gsettings")
    if gsettings:
        try:
            proc = subprocess.run(
                [gsettings, "get", "org.gnome.shell", "enabled-extensions"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if GNOME_EXTENSION_UUID in (proc.stdout or ""):
                return "enabled"
        except Exception:
            pass

    return "installed"


class GnomeBridgeServer(QObject):
    """Receives newline-delimited JSON clipboard events over a private Unix socket."""

    text_received = pyqtSignal(str)
    image_received = pyqtSignal(bytes, str)  # (raw_image_bytes, mime_type)
    bridge_active = pyqtSignal()

    MAX_BUFFER_BYTES = 32 * 1024 * 1024  # 32 MB safety limit per connection

    def __init__(
        self,
        socket_path: Path | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.socket_path = (
            socket_path if socket_path is not None else get_gnome_bridge_socket_path()
        )
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.UserAccessOption)
        self._server.newConnection.connect(self._on_new_connection)
        self._buffers: dict[int, bytearray] = {}
        self._listening = False

    @property
    def is_listening(self) -> bool:
        return self._listening

    def start(self) -> bool:
        self.stop()
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if self.socket_path.exists():
                self.socket_path.unlink()
        except OSError:
            pass

        QLocalServer.removeServer(str(self.socket_path))
        ok = self._server.listen(str(self.socket_path))
        self._listening = ok
        if ok:
            try:
                os.chmod(self.socket_path, 0o600)
            except OSError:
                pass
        return ok

    def stop(self) -> None:
        self._listening = False
        self._buffers.clear()
        try:
            self._server.close()
        except Exception:
            pass
        try:
            if self.socket_path.exists():
                self.socket_path.unlink()
        except OSError:
            pass

    def _on_new_connection(self) -> None:
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                continue
            key = id(conn)
            self._buffers[key] = bytearray()
            conn.readyRead.connect(lambda c=conn: self._on_ready_read(c))
            conn.disconnected.connect(lambda c=conn: self._on_disconnected(c))
            if conn.bytesAvailable() > 0:
                self._on_ready_read(conn)

    def _on_ready_read(self, conn: QLocalSocket) -> None:
        key = id(conn)
        buf = self._buffers.get(key)
        if buf is None:
            buf = bytearray()
            self._buffers[key] = buf

        chunk = bytes(conn.readAll())
        if not chunk:
            return
        if len(buf) + len(chunk) > self.MAX_BUFFER_BYTES:
            # Drop oversized payload to protect memory
            self._buffers.pop(key, None)
            conn.abort()
            return
        buf.extend(chunk)
        self._drain_complete_lines(buf)

    def _on_disconnected(self, conn: QLocalSocket) -> None:
        key = id(conn)
        buf = self._buffers.pop(key, None)
        if conn.bytesAvailable() > 0:
            extra = bytes(conn.readAll())
            if buf is not None and len(buf) + len(extra) <= self.MAX_BUFFER_BYTES:
                buf.extend(extra)
        if buf:
            self._drain_complete_lines(buf, flush_trailing=True)
        conn.deleteLater()

    def _drain_complete_lines(self, buf: bytearray, *, flush_trailing: bool = False) -> None:
        while True:
            nl = buf.find(b"\n")
            if nl == -1:
                break
            line = bytes(buf[:nl]).strip()
            del buf[: nl + 1]
            if line:
                self._process_json_line(line)

        if flush_trailing and buf:
            line = bytes(buf).strip()
            buf.clear()
            if line:
                self._process_json_line(line)

    def _process_json_line(self, raw_line: bytes) -> None:
        try:
            payload = json.loads(raw_line.decode("utf-8"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return

        kind = payload.get("type")
        if kind == "hello":
            self.bridge_active.emit()
            return

        if kind == "text":
            text = payload.get("text")
            if isinstance(text, str):
                self.bridge_active.emit()
                self.text_received.emit(text)
            return

        if kind == "image":
            b64 = payload.get("data_b64")
            mime = payload.get("mime") or "image/png"
            if isinstance(b64, str) and b64:
                try:
                    raw_img = base64.b64decode(b64, validate=False)
                except Exception:
                    return
                if raw_img:
                    self.bridge_active.emit()
                    self.image_received.emit(raw_img, str(mime))
