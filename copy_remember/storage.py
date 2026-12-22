"""SQLite persistence, deduplication, pinning, search, and image file storage."""

from __future__ import annotations

import hashlib
import sqlite3
import time
from pathlib import Path
from typing import Literal

from copy_remember.config import get_data_dir, get_db_path, get_images_dir
from copy_remember.models import ClipboardItem

FilterKind = Literal["all", "text", "image", "pinned"]


def compute_text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()


def compute_image_hash(png_bytes: bytes, pixel_fingerprint: bytes | None = None) -> str:
    payload = pixel_fingerprint if pixel_fingerprint is not None else png_bytes
    return hashlib.sha256(payload).hexdigest()


def make_text_preview(text: str, max_chars: int = 240) -> str:
    """Create a compact display preview preserving readable spacing."""
    lines = [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    non_empty = [ln for ln in lines if ln]
    joined = "\n".join(non_empty[:4]) if non_empty else text.strip()
    if len(joined) > max_chars:
        return joined[: max_chars - 1] + "…"
    if len(non_empty) > 4:
        return joined + " …"
    return joined


def format_bytes_short(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


class HistoryStorage:
    """Thread-safe-enough single-process SQLite storage for clipboard history."""

    SCHEMA_SQL = """
    CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL CHECK(kind IN ('text', 'image')),
        content_hash TEXT NOT NULL,
        text_content TEXT,
        preview_text TEXT NOT NULL,
        image_relpath TEXT,
        image_width INTEGER NOT NULL DEFAULT 0,
        image_height INTEGER NOT NULL DEFAULT 0,
        byte_size INTEGER NOT NULL DEFAULT 0,
        pinned INTEGER NOT NULL DEFAULT 0,
        copy_count INTEGER NOT NULL DEFAULT 1,
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL,
        UNIQUE(kind, content_hash)
    );
    CREATE INDEX IF NOT EXISTS idx_items_order
        ON items(pinned DESC, updated_at DESC);
    CREATE INDEX IF NOT EXISTS idx_items_kind_order
        ON items(kind, pinned DESC, updated_at DESC);
    """

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir if data_dir is not None else get_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir = get_images_dir(self.data_dir)
        self.db_path = get_db_path(self.data_dir)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._conn.executescript(self.SCHEMA_SQL)
        self._conn.commit()

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass

    def _row_to_item(self, row: sqlite3.Row) -> ClipboardItem:
        return ClipboardItem(
            id=int(row["id"]),
            kind=row["kind"],
            content_hash=row["content_hash"],
            text_content=row["text_content"],
            preview_text=row["preview_text"],
            image_relpath=row["image_relpath"],
            image_width=int(row["image_width"]),
            image_height=int(row["image_height"]),
            byte_size=int(row["byte_size"]),
            pinned=bool(row["pinned"]),
            copy_count=int(row["copy_count"]),
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
        )

    def resolve_image_path(self, item: ClipboardItem) -> Path | None:
        if not item.image_relpath:
            return None
        return self.images_dir / item.image_relpath

    def add_text(
        self,
        text: str,
        *,
        max_unpinned: int = 200,
        now: float | None = None,
    ) -> tuple[ClipboardItem, bool]:
        """Insert or deduplicate a text clipboard entry.

        Returns (item, is_new). If an identical entry exists, its updated_at
        and copy_count are updated (preserving its pinned status).
        """
        ts = time.time() if now is None else now
        content_hash = compute_text_hash(text)
        byte_size = len(text.encode("utf-8", errors="surrogatepass"))
        preview = make_text_preview(text)

        cur = self._conn.cursor()
        existing = cur.execute(
            "SELECT * FROM items WHERE kind = 'text' AND content_hash = ?",
            (content_hash,),
        ).fetchone()

        if existing is not None:
            cur.execute(
                """
                UPDATE items
                SET updated_at = ?, copy_count = copy_count + 1, preview_text = ?
                WHERE id = ?
                """,
                (ts, preview, existing["id"]),
            )
            self._conn.commit()
            row = cur.execute("SELECT * FROM items WHERE id = ?", (existing["id"],)).fetchone()
            return self._row_to_item(row), False

        cur.execute(
            """
            INSERT INTO items (
                kind, content_hash, text_content, preview_text,
                image_relpath, image_width, image_height, byte_size,
                pinned, copy_count, created_at, updated_at
            ) VALUES ('text', ?, ?, ?, NULL, 0, 0, ?, 0, 1, ?, ?)
            """,
            (content_hash, text, preview, byte_size, ts, ts),
        )
        new_id = cur.lastrowid
        self._conn.commit()
        self.prune_history(max_unpinned)
        row = cur.execute("SELECT * FROM items WHERE id = ?", (new_id,)).fetchone()
        return self._row_to_item(row), True

    def add_image(
        self,
        png_bytes: bytes,
        width: int,
        height: int,
        *,
        pixel_fingerprint: bytes | None = None,
        max_unpinned: int = 200,
        now: float | None = None,
    ) -> tuple[ClipboardItem, bool]:
        """Insert or deduplicate an image clipboard entry (stored as PNG on disk)."""
        ts = time.time() if now is None else now
        content_hash = compute_image_hash(png_bytes, pixel_fingerprint)
        byte_size = len(png_bytes)
        relpath = f"{content_hash[:24]}.png"
        abs_path = self.images_dir / relpath
        preview = f"图片 {width}×{height} · PNG ({format_bytes_short(byte_size)})"

        cur = self._conn.cursor()
        existing = cur.execute(
            "SELECT * FROM items WHERE kind = 'image' AND content_hash = ?",
            (content_hash,),
        ).fetchone()

        if existing is not None:
            # Ensure the image file still exists on disk
            if not abs_path.exists():
                self._write_bytes_atomic(abs_path, png_bytes)
            cur.execute(
                """
                UPDATE items
                SET updated_at = ?, copy_count = copy_count + 1,
                    preview_text = ?, image_relpath = ?,
                    image_width = ?, image_height = ?, byte_size = ?
                WHERE id = ?
                """,
                (ts, preview, relpath, width, height, byte_size, existing["id"]),
            )
            self._conn.commit()
            row = cur.execute("SELECT * FROM items WHERE id = ?", (existing["id"],)).fetchone()
            return self._row_to_item(row), False

        self._write_bytes_atomic(abs_path, png_bytes)
        cur.execute(
            """
            INSERT INTO items (
                kind, content_hash, text_content, preview_text,
                image_relpath, image_width, image_height, byte_size,
                pinned, copy_count, created_at, updated_at
            ) VALUES ('image', ?, NULL, ?, ?, ?, ?, ?, 0, 1, ?, ?)
            """,
            (content_hash, preview, relpath, width, height, byte_size, ts, ts),
        )
        new_id = cur.lastrowid
        self._conn.commit()
        self.prune_history(max_unpinned)
        row = cur.execute("SELECT * FROM items WHERE id = ?", (new_id,)).fetchone()
        return self._row_to_item(row), True

    @staticmethod
    def _write_bytes_atomic(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def get_item(self, item_id: int) -> ClipboardItem | None:
        row = self._conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return self._row_to_item(row) if row is not None else None

    def list_items(
        self,
        *,
        search: str = "",
        filter_kind: FilterKind = "all",
        limit: int | None = None,
    ) -> list[ClipboardItem]:
        clauses: list[str] = []
        params: list[object] = []

        if filter_kind == "text":
            clauses.append("kind = 'text'")
        elif filter_kind == "image":
            clauses.append("kind = 'image'")
        elif filter_kind == "pinned":
            clauses.append("pinned = 1")

        query = search.strip()
        if query:
            like = f"%{query}%"
            clauses.append("(COALESCE(text_content, '') LIKE ? OR preview_text LIKE ?)")
            params.extend([like, like])

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        limit_sql = "LIMIT ?" if limit is not None else ""
        if limit is not None:
            params.append(int(limit))

        sql = f"""
            SELECT * FROM items
            {where_sql}
            ORDER BY pinned DESC, updated_at DESC, id DESC
            {limit_sql}
        """
        rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_item(r) for r in rows]

    def get_counts(self) -> dict[str, int]:
        row = self._conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN kind = 'text' THEN 1 ELSE 0 END) AS text_count,
                SUM(CASE WHEN kind = 'image' THEN 1 ELSE 0 END) AS image_count,
                SUM(CASE WHEN pinned = 1 THEN 1 ELSE 0 END) AS pinned_count
            FROM items
            """
        ).fetchone()
        return {
            "all": int(row["total"] or 0),
            "text": int(row["text_count"] or 0),
            "image": int(row["image_count"] or 0),
            "pinned": int(row["pinned_count"] or 0),
        }

    def set_pinned(self, item_id: int, pinned: bool) -> ClipboardItem | None:
        self._conn.execute(
            "UPDATE items SET pinned = ? WHERE id = ?",
            (1 if pinned else 0, item_id),
        )
        self._conn.commit()
        return self.get_item(item_id)

    def toggle_pinned(self, item_id: int) -> ClipboardItem | None:
        item = self.get_item(item_id)
        if item is None:
            return None
        return self.set_pinned(item_id, not item.pinned)

    def touch_item(self, item_id: int, now: float | None = None) -> ClipboardItem | None:
        """Bump item timestamp & copy_count when re-copied from history."""
        ts = time.time() if now is None else now
        self._conn.execute(
            "UPDATE items SET updated_at = ?, copy_count = copy_count + 1 WHERE id = ?",
            (ts, item_id),
        )
        self._conn.commit()
        return self.get_item(item_id)

    def delete_item(self, item_id: int) -> bool:
        row = self._conn.execute(
            "SELECT image_relpath FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None:
            return False
        relpath = row["image_relpath"]
        self._conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        self._conn.commit()
        if relpath:
            self._remove_image_if_unreferenced(relpath)
        return True

    def clear_history(self, *, include_pinned: bool = False) -> int:
        if include_pinned:
            rows = self._conn.execute(
                "SELECT image_relpath FROM items WHERE image_relpath IS NOT NULL"
            ).fetchall()
            cur = self._conn.execute("DELETE FROM items")
        else:
            rows = self._conn.execute(
                "SELECT image_relpath FROM items WHERE pinned = 0 AND image_relpath IS NOT NULL"
            ).fetchall()
            cur = self._conn.execute("DELETE FROM items WHERE pinned = 0")

        deleted = cur.rowcount
        self._conn.commit()
        for r in rows:
            self._remove_image_if_unreferenced(r["image_relpath"])
        return deleted

    def prune_history(self, max_unpinned: int) -> int:
        """Remove oldest unpinned entries exceeding max_unpinned. Pinned items are kept."""
        cap = max(1, int(max_unpinned))
        rows = self._conn.execute(
            """
            SELECT id, image_relpath FROM items
            WHERE pinned = 0
            ORDER BY updated_at DESC, id DESC
            LIMIT -1 OFFSET ?
            """,
            (cap,),
        ).fetchall()
        if not rows:
            return 0
        ids = [r["id"] for r in rows]
        relpaths = [r["image_relpath"] for r in rows if r["image_relpath"]]
        placeholders = ",".join("?" for _ in ids)
        self._conn.execute(f"DELETE FROM items WHERE id IN ({placeholders})", ids)
        self._conn.commit()
        for rel in relpaths:
            self._remove_image_if_unreferenced(rel)
        return len(ids)

    def _remove_image_if_unreferenced(self, relpath: str) -> None:
        still_used = self._conn.execute(
            "SELECT 1 FROM items WHERE image_relpath = ? LIMIT 1", (relpath,)
        ).fetchone()
        if still_used is not None:
            return
        path = self.images_dir / relpath
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass

    def cleanup_orphan_images(self) -> int:
        """Remove any PNG files in images_dir not referenced by the database."""
        rows = self._conn.execute(
            "SELECT image_relpath FROM items WHERE image_relpath IS NOT NULL"
        ).fetchall()
        referenced = {r["image_relpath"] for r in rows}
        removed = 0
        for p in self.images_dir.glob("*.png"):
            if p.name not in referenced:
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    pass
        return removed
