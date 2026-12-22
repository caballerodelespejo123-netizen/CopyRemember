"""Unit and integration tests for GNOME Shell clipboard bridge and background tray default."""

from __future__ import annotations

import base64
import json
import os
import socket
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QEventLoop, QTimer
from PyQt5.QtGui import QColor, QImage
from PyQt5.QtWidgets import QApplication

from copy_remember.clipboard_monitor import ClipboardMonitor, qimage_to_png_and_fingerprint
from copy_remember.config import AppSettings
from copy_remember.gnome_bridge import GnomeBridgeServer
from copy_remember.storage import HistoryStorage

_APP = QApplication.instance() or QApplication([])


def send_raw_unix(sock_path: Path, payload: bytes) -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(str(sock_path))
        s.sendall(payload)


def pump_until(predicate, timeout_ms: int = 1500) -> bool:
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(15)

    def check() -> None:
        if predicate():
            loop.quit()

    timer.timeout.connect(check)
    timer.start()
    QTimer.singleShot(timeout_ms, loop.quit)
    if not predicate():
        loop.exec_()
    timer.stop()
    return bool(predicate())


class TestGnomeBridge(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.sock_path = self.data_dir / "test_bridge.sock"
        self.storage = HistoryStorage(self.data_dir)
        self.settings = AppSettings()
        self.monitor = ClipboardMonitor(self.storage, self.settings)
        self.server = GnomeBridgeServer(self.sock_path)
        self.assertTrue(self.server.start())
        self.server.text_received.connect(self.monitor.ingest_external_text)
        self.server.image_received.connect(self.monitor.ingest_external_image)

    def tearDown(self) -> None:
        self.server.stop()
        self.monitor.stop()
        self.storage.close()
        self._tmp.cleanup()

    def test_default_close_to_tray_enabled(self) -> None:
        self.assertTrue(AppSettings().close_to_tray)

    def test_bridge_text_image_and_self_copy_suppression(self) -> None:
        captured: list[tuple[str, int, bool]] = []
        self.monitor.item_captured.connect(
            lambda item, is_new: captured.append((item.kind, item.id, is_new))
        )

        # 1. Text event pushed from GNOME Shell
        msg_text = json.dumps({"type": "text", "text": "后台静默捕获文本"}).encode("utf-8") + b"\n"
        send_raw_unix(self.sock_path, msg_text)
        self.assertTrue(pump_until(lambda: len(captured) == 1))
        self.assertEqual(captured[0][0], "text")

        items = self.storage.list_items()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].text_content, "后台静默捕获文本")

        # 2. PNG image event pushed from GNOME Shell
        img = QImage(40, 28, QImage.Format_RGBA8888)
        img.fill(QColor("#2563EB"))
        converted = qimage_to_png_and_fingerprint(img)
        assert converted is not None
        png_bytes, _, _, _ = converted
        msg_img = (
            json.dumps(
                {
                    "type": "image",
                    "mime": "image/png",
                    "data_b64": base64.b64encode(png_bytes).decode("ascii"),
                }
            ).encode("utf-8")
            + b"\n"
        )
        send_raw_unix(self.sock_path, msg_img)
        self.assertTrue(pump_until(lambda: len(captured) == 2))
        self.assertEqual(captured[1][0], "image")
        self.assertEqual(self.storage.get_counts()["image"], 1)

        # 3. Write text item back to clipboard -> echoed bridge push must be suppressed
        text_item = items[0]
        self.assertTrue(self.monitor.write_item_to_clipboard(text_item))
        send_raw_unix(self.sock_path, msg_text)
        pump_until(lambda: False, timeout_ms=120)
        self.assertEqual(len(captured), 2)

        # 4. Paused monitor ignores pushed events
        self.monitor.set_paused(True)
        msg_paused = json.dumps({"type": "text", "text": "暂停期间不记录"}).encode("utf-8") + b"\n"
        send_raw_unix(self.sock_path, msg_paused)
        pump_until(lambda: False, timeout_ms=120)
        self.assertEqual(len(captured), 2)

    def test_bridge_handles_malformed_and_hello(self) -> None:
        active_hits: list[bool] = []
        self.server.bridge_active.connect(lambda: active_hits.append(True))

        send_raw_unix(self.sock_path, b"not-json\n{\"type\":\"hello\"}\n")
        self.assertTrue(pump_until(lambda: len(active_hits) == 1))
        self.assertEqual(self.storage.get_counts()["all"], 0)


if __name__ == "__main__":
    unittest.main()
