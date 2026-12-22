"""Unit tests for clipboard extraction, monitoring, self-copy suppression, and hotkeys."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QMimeData, QUrl
from PyQt5.QtGui import QColor, QImage
from PyQt5.QtWidgets import QApplication

from copy_remember.clipboard_monitor import (
    ClipboardMonitor,
    extract_from_mime,
    qimage_to_png_and_fingerprint,
)
from copy_remember.config import AppSettings
from copy_remember.hotkeys import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, parse_hotkey
from copy_remember.storage import HistoryStorage

_APP = QApplication.instance() or QApplication([])


def make_test_image(w: int, h: int, color_hex: str) -> QImage:
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(QColor(color_hex))
    return img


class TestClipboardMonitor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.storage = HistoryStorage(self.data_dir)
        self.settings = AppSettings()

    def tearDown(self) -> None:
        self.storage.close()
        self._tmp.cleanup()

    def test_extract_text_and_whitespace(self) -> None:
        mime = QMimeData()
        mime.setText("   \n\t  ")
        self.assertIsNone(extract_from_mime(mime, ignore_whitespace_only=True))
        res_keep = extract_from_mime(mime, ignore_whitespace_only=False)
        self.assertIsNotNone(res_keep)
        assert res_keep is not None
        self.assertEqual(res_keep.kind, "text")

    def test_extract_image_vs_rich_text(self) -> None:
        img = make_test_image(48, 32, "#3B82F6")

        # Pure image -> image
        m_img = QMimeData()
        m_img.setImageData(img)
        r_img = extract_from_mime(m_img, record_images=True)
        self.assertIsNotNone(r_img)
        assert r_img is not None
        self.assertEqual(r_img.kind, "image")
        self.assertEqual((r_img.width, r_img.height), (48, 32))

        # Browser "Copy Image" (image + URL text) -> image
        m_browser = QMimeData()
        m_browser.setImageData(img)
        m_browser.setUrls([QUrl("https://example.com/pic.png")])
        m_browser.setText("https://example.com/pic.png")
        r_browser = extract_from_mime(m_browser, record_images=True)
        self.assertIsNotNone(r_browser)
        assert r_browser is not None
        self.assertEqual(r_browser.kind, "image")

        # Rich spreadsheet / Word copy (HTML + multi-word text + bitmap preview) -> text
        m_rich = QMimeData()
        m_rich.setImageData(img)
        m_rich.setHtml("<b>Hello Table</b>")
        m_rich.setText("Hello Table")
        r_rich = extract_from_mime(m_rich, record_images=True)
        self.assertIsNotNone(r_rich)
        assert r_rich is not None
        self.assertEqual(r_rich.kind, "text")
        self.assertEqual(r_rich.text, "Hello Table")

        # Disabled image recording -> ignored when no text
        self.assertIsNone(extract_from_mime(m_img, record_images=False))

    def test_monitor_capture_pause_and_self_write_suppression(self) -> None:
        monitor = ClipboardMonitor(self.storage, self.settings)
        captured: list[tuple[int, bool]] = []
        monitor.item_captured.connect(lambda item, is_new: captured.append((item.id, is_new)))

        # Simulate external copy of text
        cb = QApplication.clipboard()
        assert cb is not None
        cb.setText("First copied snippet")
        item1 = monitor.capture_now()
        self.assertIsNotNone(item1)
        assert item1 is not None
        self.assertEqual(item1.text_content, "First copied snippet")
        self.assertEqual(len(captured), 1)

        # Repeated poll with unchanged clipboard does not re-emit
        self.assertIsNone(monitor.capture_now())
        self.assertEqual(len(captured), 1)

        # Paused monitor ignores changes unless force=True
        monitor.set_paused(True)
        cb.setText("Copied while paused")
        self.assertIsNone(monitor.capture_now(force=False))
        forced = monitor.capture_now(force=True)
        self.assertIsNotNone(forced)
        assert forced is not None
        self.assertEqual(forced.text_content, "Copied while paused")

        monitor.set_paused(False)

        # Write item1 back to clipboard -> should suppress self-echo
        ok = monitor.write_item_to_clipboard(item1)
        self.assertTrue(ok)
        self.assertEqual(cb.text(), "First copied snippet")
        self.assertIsNone(monitor.capture_now(force=False))

        # Capture an image via monitor & write back
        img = make_test_image(64, 40, "#10B981")
        converted = qimage_to_png_and_fingerprint(img)
        self.assertIsNotNone(converted)
        cb.setImage(img)
        img_item = monitor.capture_now(force=False)
        self.assertIsNotNone(img_item)
        assert img_item is not None
        self.assertEqual(img_item.kind, "image")
        self.assertEqual((img_item.image_width, img_item.image_height), (64, 40))

        self.assertTrue(monitor.write_item_to_clipboard(img_item))
        monitor.stop()

    def test_parse_hotkey(self) -> None:
        parsed = parse_hotkey("Ctrl+Alt+V")
        self.assertEqual(parsed, (MOD_NOREPEAT | MOD_CONTROL | MOD_ALT, ord("V")))
        self.assertIsNone(parse_hotkey("V"))
        self.assertIsNone(parse_hotkey("Ctrl+UnknownKey"))


if __name__ == "__main__":
    unittest.main()
