"""Custom card widget for each clipboard history entry."""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from copy_remember.models import ClipboardItem


class HistoryItemWidget(QFrame):
    """Displays a single text or image clipboard history item with quick actions."""

    copy_requested = pyqtSignal(int)
    pin_requested = pyqtSignal(int)
    delete_requested = pyqtSignal(int)

    def __init__(
        self,
        item: ClipboardItem,
        *,
        image_path: Path | None = None,
        shortcut_index: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.item_id = item.id
        self.setObjectName("HistoryCard")
        self.setProperty("selected", False)
        self.setProperty("pinned", item.pinned)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        # Top bar: badges + time + quick actions
        top = QHBoxLayout()
        top.setSpacing(6)

        if shortcut_index is not None and 1 <= shortcut_index <= 9:
            idx_lbl = QLabel(f"Ctrl+{shortcut_index}")
            idx_lbl.setObjectName("BadgeCount")
            idx_lbl.setToolTip(f"按 Ctrl+{shortcut_index} 快速写回剪贴板")
            top.addWidget(idx_lbl)

        kind_lbl = QLabel("文本" if item.kind == "text" else "图片")
        kind_lbl.setObjectName("BadgeText" if item.kind == "text" else "BadgeImage")
        top.addWidget(kind_lbl)

        if item.pinned:
            pin_lbl = QLabel("已置顶")
            pin_lbl.setObjectName("BadgePinned")
            top.addWidget(pin_lbl)

        if item.copy_count > 1:
            cnt_lbl = QLabel(f"×{item.copy_count}")
            cnt_lbl.setObjectName("BadgeCount")
            cnt_lbl.setToolTip(f"已累计复制 {item.copy_count} 次")
            top.addWidget(cnt_lbl)

        time_lbl = QLabel(item.formatted_relative_time())
        time_lbl.setObjectName("CardMeta")
        time_lbl.setToolTip(item.formatted_full_time())
        top.addWidget(time_lbl)

        top.addStretch(1)

        copy_btn = QPushButton("复制")
        copy_btn.setObjectName("CardActionBtn")
        copy_btn.setCursor(Qt.PointingHandCursor)
        copy_btn.setToolTip("写回系统剪贴板 (双击条目或按 Enter)")
        copy_btn.clicked.connect(lambda: self.copy_requested.emit(self.item_id))
        top.addWidget(copy_btn)

        pin_btn = QPushButton("取消置顶" if item.pinned else "置顶")
        pin_btn.setObjectName("CardPinActiveBtn" if item.pinned else "CardActionBtn")
        pin_btn.setCursor(Qt.PointingHandCursor)
        pin_btn.setToolTip("置顶/取消置顶 (按 P)")
        pin_btn.clicked.connect(lambda: self.pin_requested.emit(self.item_id))
        top.addWidget(pin_btn)

        del_btn = QPushButton("删除")
        del_btn.setObjectName("CardDeleteBtn")
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.setToolTip("删除此条记录 (按 Delete)")
        del_btn.clicked.connect(lambda: self.delete_requested.emit(self.item_id))
        top.addWidget(del_btn)

        root.addLayout(top)

        # Body: text snippet or image thumbnail
        if item.kind == "text":
            snippet_lines = item.preview_text.splitlines()[:3]
            snippet = "\n".join(snippet_lines)
            if len(snippet) > 180:
                snippet = snippet[:179] + "…"
            body_lbl = QLabel(snippet)
            body_lbl.setObjectName("CardSnippet")
            body_lbl.setWordWrap(True)
            body_lbl.setTextFormat(Qt.PlainText)
            body_lbl.setMaximumHeight(58)
            root.addWidget(body_lbl)

            meta_lbl = QLabel(
                f"{item.char_count} 字符 · {item.line_count} 行 · {item.formatted_size()}"
            )
            meta_lbl.setObjectName("CardMeta")
            root.addWidget(meta_lbl)
        else:
            img_row = QHBoxLayout()
            img_row.setSpacing(10)

            thumb = QLabel()
            thumb.setObjectName("CardThumb")
            thumb.setFixedSize(116, 62)
            thumb.setAlignment(Qt.AlignCenter)
            if image_path is not None and image_path.exists():
                pix = QPixmap(str(image_path))
                if not pix.isNull():
                    scaled = pix.scaled(
                        112, 58, Qt.KeepAspectRatio, Qt.SmoothTransformation
                    )
                    thumb.setPixmap(scaled)
                else:
                    thumb.setText("图片损坏")
            else:
                thumb.setText("图片缺失")
            img_row.addWidget(thumb)

            info_col = QVBoxLayout()
            info_col.setSpacing(2)
            title_lbl = QLabel(f"PNG 图片  {item.image_width} × {item.image_height}")
            title_lbl.setObjectName("CardSnippet")
            info_col.addWidget(title_lbl)

            sub_lbl = QLabel(f"大小：{item.formatted_size()}  ·  记录时间：{item.formatted_full_time()}")
            sub_lbl.setObjectName("CardMeta")
            info_col.addWidget(sub_lbl)
            info_col.addStretch(1)

            img_row.addLayout(info_col, 1)
            root.addLayout(img_row)

    def set_selected(self, selected: bool) -> None:
        if bool(self.property("selected")) == selected:
            return
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
