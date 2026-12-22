"""Headless Qt UI and IPC integration tests for CopyRemember."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtGui import QColor, QImage
from PyQt5.QtWidgets import QApplication

from copy_remember.clipboard_monitor import ClipboardMonitor, qimage_to_png_and_fingerprint
from copy_remember.config import AppSettings, SettingsManager
from copy_remember.ipc import SingleInstanceServer, send_ipc_command
from copy_remember.storage import HistoryStorage
from copy_remember.ui.main_window import MainWindow
from copy_remember.ui.settings_dialog import SettingsDialog

_APP = QApplication.instance() or QApplication([])


class TestMainWindowAndIPC(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.settings_mgr = SettingsManager(self.data_dir)
        self.settings = AppSettings(theme="light")
        self.storage = HistoryStorage(self.data_dir)
        self.monitor = ClipboardMonitor(self.storage, self.settings)
        self.window = MainWindow(
            storage=self.storage,
            monitor=self.monitor,
            settings_manager=self.settings_mgr,
            settings=self.settings,
            enable_tray=False,
        )

    def tearDown(self) -> None:
        self.window.quit_application()
        self.window.deleteLater()
        _APP.processEvents()
        self._tmp.cleanup()

    def test_list_filter_search_pin_copy_and_delete(self) -> None:
        t1, _ = self.storage.add_text("Alpha snippet", now=100.0)
        t2, _ = self.storage.add_text("Beta code snippet", now=110.0)

        img = QImage(32, 24, QImage.Format_RGBA8888)
        img.fill(QColor("#EF4444"))
        converted = qimage_to_png_and_fingerprint(img)
        assert converted is not None
        png_bytes, fp, w, h = converted
        im1, _ = self.storage.add_image(png_bytes, w, h, pixel_fingerprint=fp, now=120.0)

        self.window.refresh_list()
        self.assertEqual(self.window.history_list.count(), 3)
        # Image is newest so preview stack shows page 2 (image preview)
        self.assertEqual(self.window.preview_stack.currentIndex(), 2)

        # Pin t1 -> moves to row 0
        self.window.toggle_pin_by_id(t1.id)
        self.assertEqual(self.window._visible_item_ids[0], t1.id)
        self.assertEqual(self.window.preview_stack.currentIndex(), 1)
        self.assertEqual(self.window.preview_text.toPlainText(), "Alpha snippet")

        # Filter pinned
        self.window._set_filter("pinned")
        self.assertEqual(self.window.history_list.count(), 1)

        # Filter image
        self.window._set_filter("image")
        self.assertEqual(self.window.history_list.count(), 1)
        self.assertEqual(self.window._visible_item_ids, [im1.id])

        # Filter all + search
        self.window._set_filter("all")
        self.window.search_edit.setText("Beta")
        self.window.refresh_list()
        self.assertEqual(self.window._visible_item_ids, [t2.id])

        # Copy back to clipboard
        self.assertTrue(self.window.copy_item_by_id(t2.id))
        cb = QApplication.clipboard()
        assert cb is not None
        self.assertEqual(cb.text(), "Beta code snippet")

        # Delete item
        self.window.search_edit.clear()
        self.window.delete_item_by_id(t2.id)
        self.assertNotIn(t2.id, self.window._visible_item_ids)
        self.assertEqual(self.window.history_list.count(), 2)

    def test_settings_dialog_roundtrip(self) -> None:
        dlg = SettingsDialog(self.settings, self.data_dir, self.window)
        dlg.max_items_spin.setValue(400)
        dlg.theme_combo.setCurrentIndex(dlg.theme_combo.findData("dark"))
        dlg.always_on_top_chk.setChecked(True)
        res = dlg.result_settings()
        self.assertEqual(res.max_history_items, 400)
        self.assertEqual(res.theme, "dark")
        self.assertTrue(res.always_on_top)
        dlg.deleteLater()

    def test_single_instance_ipc(self) -> None:
        received: list[str] = []
        server = SingleInstanceServer(self.data_dir)
        self.assertTrue(server.start())
        server.command_received.connect(received.append)

        ok = send_ipc_command(self.data_dir, "toggle")
        self.assertTrue(ok)
        for _ in range(20):
            _APP.processEvents()
            if received:
                break
        self.assertEqual(received, ["toggle"])
        server.close()


if __name__ == "__main__":
    unittest.main()
