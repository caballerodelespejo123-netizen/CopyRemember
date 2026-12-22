"""Data models for clipboard history items."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

ItemKind = Literal["text", "image"]


@dataclass
class ClipboardItem:
    id: int
    kind: ItemKind
    content_hash: str
    text_content: str | None
    preview_text: str
    image_relpath: str | None
    image_width: int
    image_height: int
    byte_size: int
    pinned: bool
    copy_count: int
    created_at: float
    updated_at: float

    @property
    def char_count(self) -> int:
        if self.kind == "text" and self.text_content is not None:
            return len(self.text_content)
        return 0

    @property
    def line_count(self) -> int:
        if self.kind == "text" and self.text_content:
            return self.text_content.count("\n") + 1
        return 0

    def formatted_size(self) -> str:
        size = max(0, int(self.byte_size))
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.2f} MB"

    def formatted_relative_time(self, now_ts: float | None = None) -> str:
        now = datetime.now().timestamp() if now_ts is None else now_ts
        delta = max(0.0, now - self.updated_at)
        if delta < 15:
            return "刚刚"
        if delta < 60:
            return f"{int(delta)}秒前"
        if delta < 3600:
            return f"{int(delta // 60)}分钟前"
        dt = datetime.fromtimestamp(self.updated_at)
        now_dt = datetime.fromtimestamp(now)
        if dt.date() == now_dt.date():
            return dt.strftime("今天 %H:%M")
        if (now_dt.date() - dt.date()).days == 1:
            return dt.strftime("昨天 %H:%M")
        if dt.year == now_dt.year:
            return dt.strftime("%m-%d %H:%M")
        return dt.strftime("%Y-%m-%d %H:%M")

    def formatted_full_time(self) -> str:
        return datetime.fromtimestamp(self.updated_at).strftime("%Y-%m-%d %H:%M:%S")
