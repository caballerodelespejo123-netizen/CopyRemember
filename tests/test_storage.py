"""Unit tests for SQLite persistence, deduplication, pinning, search, and pruning."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from copy_remember.config import AppSettings, SettingsManager
from copy_remember.storage import HistoryStorage


class TestHistoryStorage(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.storage = HistoryStorage(self.data_dir)

    def tearDown(self) -> None:
        self.storage.close()
        self._tmp.cleanup()

    def test_text_persistence_and_deduplication(self) -> None:
        item1, is_new1 = self.storage.add_text("hello world", now=100.0)
        self.assertTrue(is_new1)
        self.assertEqual(item1.copy_count, 1)

        item2, is_new2 = self.storage.add_text("second item", now=110.0)
        self.assertTrue(is_new2)

        # Duplicate text should bump timestamp & copy_count without creating a new row
        item1_again, is_new3 = self.storage.add_text("hello world", now=120.0)
        self.assertFalse(is_new3)
        self.assertEqual(item1_again.id, item1.id)
        self.assertEqual(item1_again.copy_count, 2)
        self.assertEqual(item1_again.updated_at, 120.0)

        items = self.storage.list_items()
        self.assertEqual([i.text_content for i in items], ["hello world", "second item"])

        # Reopen database to confirm persistence across restarts
        self.storage.close()
        self.storage = HistoryStorage(self.data_dir)
        reloaded = self.storage.list_items()
        self.assertEqual(len(reloaded), 2)
        self.assertEqual(reloaded[0].text_content, "hello world")
        self.assertEqual(reloaded[0].copy_count, 2)

    def test_pinning_order_and_pruning_protects_pinned(self) -> None:
        a, _ = self.storage.add_text("item A", max_unpinned=3, now=10.0)
        b, _ = self.storage.add_text("item B", max_unpinned=3, now=20.0)
        c, _ = self.storage.add_text("item C", max_unpinned=3, now=30.0)

        # Pin the oldest item A
        self.storage.set_pinned(a.id, True)
        ordered = self.storage.list_items()
        self.assertEqual(ordered[0].id, a.id)
        self.assertTrue(ordered[0].pinned)

        # Adding D and E with max_unpinned=2 should keep A (pinned) + D + E, pruning B and C
        self.storage.add_text("item D", max_unpinned=2, now=40.0)
        self.storage.add_text("item E", max_unpinned=2, now=50.0)

        remaining = self.storage.list_items()
        texts = [it.text_content for it in remaining]
        self.assertEqual(texts, ["item A", "item E", "item D"])
        self.assertNotIn(b.id, [it.id for it in remaining])
        self.assertNotIn(c.id, [it.id for it in remaining])

    def test_image_storage_dedup_and_cleanup(self) -> None:
        fake_png_1 = b"\x89PNG\r\n\x1a\nFAKEIMAGE1"
        fake_png_2 = b"\x89PNG\r\n\x1a\nFAKEIMAGE2"

        img1, is_new1 = self.storage.add_image(
            fake_png_1, 320, 200, pixel_fingerprint=b"320x200:aaa", now=100.0
        )
        self.assertTrue(is_new1)
        path1 = self.storage.resolve_image_path(img1)
        self.assertIsNotNone(path1)
        assert path1 is not None
        self.assertTrue(path1.exists())

        # Same fingerprint deduplicates cleanly
        img1_dup, is_new2 = self.storage.add_image(
            fake_png_1, 320, 200, pixel_fingerprint=b"320x200:aaa", now=105.0
        )
        self.assertFalse(is_new2)
        self.assertEqual(img1_dup.id, img1.id)
        self.assertEqual(img1_dup.copy_count, 2)

        img2, _ = self.storage.add_image(
            fake_png_2, 640, 480, pixel_fingerprint=b"640x480:bbb", now=110.0
        )
        self.storage.set_pinned(img2.id, True)
        path2 = self.storage.resolve_image_path(img2)
        assert path2 is not None
        self.assertTrue(path2.exists())

        # Clear unpinned removes img1 and its disk file, keeping pinned img2
        deleted = self.storage.clear_history(include_pinned=False)
        self.assertEqual(deleted, 1)
        self.assertFalse(path1.exists())
        self.assertTrue(path2.exists())

        # Create orphan file and verify cleanup removes it
        orphan = self.storage.images_dir / "orphan_test.png"
        orphan.write_bytes(b"orphan")
        removed_orphans = self.storage.cleanup_orphan_images()
        self.assertEqual(removed_orphans, 1)
        self.assertFalse(orphan.exists())
        self.assertTrue(path2.exists())

    def test_search_and_filter_counts(self) -> None:
        t1, _ = self.storage.add_text("Python PyQt5 clipboard tool", now=1.0)
        self.storage.add_text("Linux Ubuntu Wayland", now=2.0)
        self.storage.add_image(b"pngdata", 100, 80, pixel_fingerprint=b"p1", now=3.0)
        self.storage.set_pinned(t1.id, True)

        counts = self.storage.get_counts()
        self.assertEqual(counts, {"all": 3, "text": 2, "image": 1, "pinned": 1})

        self.assertEqual(len(self.storage.list_items(filter_kind="text")), 2)
        self.assertEqual(len(self.storage.list_items(filter_kind="image")), 1)
        self.assertEqual(len(self.storage.list_items(filter_kind="pinned")), 1)

        hits = self.storage.list_items(search="PyQt5")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].id, t1.id)

        img_hits = self.storage.list_items(search="100×80")
        self.assertEqual(len(img_hits), 1)
        self.assertEqual(img_hits[0].kind, "image")

    def test_settings_manager_roundtrip(self) -> None:
        mgr = SettingsManager(self.data_dir)
        s = AppSettings(
            max_history_items=350,
            theme="dark",
            close_to_tray=True,
            always_on_top=True,
            record_images=False,
        )
        mgr.save(s)
        loaded = mgr.load()
        self.assertEqual(loaded.max_history_items, 350)
        self.assertEqual(loaded.theme, "dark")
        self.assertTrue(loaded.close_to_tray)
        self.assertTrue(loaded.always_on_top)
        self.assertFalse(loaded.record_images)


if __name__ == "__main__":
    unittest.main()
