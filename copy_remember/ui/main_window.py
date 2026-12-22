"""Main application window for CopyRemember."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from PyQt5.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QCloseEvent, QKeySequence, QPixmap
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QShortcut,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from copy_remember import APP_DISPLAY_NAME, APP_NAME, APP_VERSION
from copy_remember.clipboard_monitor import ClipboardMonitor
from copy_remember.config import AppSettings, SettingsManager
from copy_remember.hotkeys import GlobalHotkeyManager
from copy_remember.models import ClipboardItem
from copy_remember.storage import FilterKind, HistoryStorage
from copy_remember.ui.icons import build_app_icon, render_app_pixmap
from copy_remember.ui.item_widget import HistoryItemWidget
from copy_remember.ui.settings_dialog import SettingsDialog
from copy_remember.ui.styles import build_stylesheet, resolve_theme


class ImagePreviewWidget(QLabel):
    """Aspect-ratio preserving image preview that rescales cleanly on resize."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source_pixmap: QPixmap | None = None
        self.setObjectName("PreviewImageBox")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(180, 160)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_image_path(self, path: Path | None) -> None:
        if path is None or not path.exists():
            self._source_pixmap = None
            self.setPixmap(QPixmap())
            self.setText("图片文件不存在或已被移除")
            return
        pix = QPixmap(str(path))
        if pix.isNull():
            self._source_pixmap = None
            self.setPixmap(QPixmap())
            self.setText("无法加载图片")
            return
        self._source_pixmap = pix
        self.setText("")
        self._update_scaled()

    def clear_image(self) -> None:
        self._source_pixmap = None
        self.setPixmap(QPixmap())
        self.setText("")

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)  # type: ignore[arg-type]
        self._update_scaled()

    def _update_scaled(self) -> None:
        if self._source_pixmap is None or self._source_pixmap.isNull():
            return
        avail_w = max(40, self.width() - 20)
        avail_h = max(40, self.height() - 20)
        if (
            self._source_pixmap.width() <= avail_w
            and self._source_pixmap.height() <= avail_h
        ):
            self.setPixmap(self._source_pixmap)
        else:
            scaled = self._source_pixmap.scaled(
                avail_w, avail_h, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self.setPixmap(scaled)


class MainWindow(QMainWindow):
    """Primary desktop window with search, filter tabs, history list, and detail preview."""

    app_exiting = pyqtSignal()

    def __init__(
        self,
        storage: HistoryStorage,
        monitor: ClipboardMonitor,
        settings_manager: SettingsManager,
        settings: AppSettings,
        hotkey_manager: GlobalHotkeyManager | None = None,
        *,
        enable_tray: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.storage = storage
        self.monitor = monitor
        self.settings_manager = settings_manager
        self.settings = settings
        self.hotkey_manager = hotkey_manager

        self._filter_kind: FilterKind = "all"
        self._items_by_id: dict[int, ClipboardItem] = {}
        self._visible_item_ids: list[int] = []
        self._selected_item_id: int | None = None
        self._force_quit: bool = False
        self._is_closed: bool = False
        self._shown_tray_hint: bool = False
        self._tray: QSystemTrayIcon | None = None
        self._tray_recent_menu: QMenu | None = None
        self._tray_pause_action: QAction | None = None

        self.setWindowTitle(f"{APP_DISPLAY_NAME} v{APP_VERSION}")
        self.setMinimumSize(620, 440)
        self.resize(self.settings.window_width, self.settings.window_height)

        self._icon_active = build_app_icon(paused=False)
        self._icon_paused = build_app_icon(paused=True)
        self.setWindowIcon(self._icon_active)

        # Debounce search typing
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(130)
        self._search_timer.timeout.connect(self.refresh_list)

        # Toast auto-hide timer
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(2600)
        self._toast_timer.timeout.connect(self._hide_toast)

        self._build_ui()
        self._bind_shortcuts()
        self._connect_signals()

        if enable_tray:
            self._setup_tray()

        self.apply_theme()
        self._apply_always_on_top(self.settings.always_on_top, recreate_visible=False)
        self._update_monitoring_ui(not self.monitor.is_paused)
        self._update_footer_status()
        self.refresh_list()

    # ---- UI Construction ----

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 1. Header bar
        header = QFrame()
        header.setObjectName("HeaderBar")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(14, 10, 14, 10)
        h_layout.setSpacing(10)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(render_app_pixmap(28, paused=False))
        logo_lbl.setFixedSize(28, 28)
        h_layout.addWidget(logo_lbl)

        title_lbl = QLabel(APP_NAME)
        title_lbl.setObjectName("AppTitle")
        h_layout.addWidget(title_lbl)

        self.status_pill = QLabel("● 监听中")
        self.status_pill.setObjectName("StatusPillActive")
        h_layout.addWidget(self.status_pill)

        h_layout.addStretch(1)

        self.pause_btn = QPushButton("暂停监听")
        self.pause_btn.setCursor(Qt.PointingHandCursor)
        self.pause_btn.setToolTip("暂停或恢复自动记录剪贴板")
        self.pause_btn.clicked.connect(self._on_toggle_pause)
        h_layout.addWidget(self.pause_btn)

        self.capture_btn = QPushButton("抓取当前")
        self.capture_btn.setCursor(Qt.PointingHandCursor)
        self.capture_btn.setToolTip("立即读取当前系统剪贴板并记录 (Ctrl+R)")
        self.capture_btn.clicked.connect(self._on_manual_capture)
        h_layout.addWidget(self.capture_btn)

        self.ontop_btn = QPushButton("窗口置顶")
        self.ontop_btn.setCheckable(True)
        self.ontop_btn.setChecked(self.settings.always_on_top)
        self.ontop_btn.setCursor(Qt.PointingHandCursor)
        self.ontop_btn.setToolTip("使窗口始终显示在最前，方便连续复制粘贴")
        self.ontop_btn.clicked.connect(self._on_toggle_always_on_top)
        h_layout.addWidget(self.ontop_btn)

        self.clear_btn = QPushButton("清空  ")
        self.clear_btn.setObjectName("DangerButton")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        clear_menu = QMenu(self)
        act_clear_unpinned = clear_menu.addAction("清空未置顶记录（保留已置顶）")
        act_clear_unpinned.triggered.connect(lambda: self._confirm_clear(include_pinned=False))
        act_clear_all = clear_menu.addAction("清空全部记录（含已置顶）")
        act_clear_all.triggered.connect(lambda: self._confirm_clear(include_pinned=True))
        self.clear_btn.setMenu(clear_menu)
        h_layout.addWidget(self.clear_btn)

        self.settings_btn = QPushButton("设置")
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.clicked.connect(self._open_settings)
        h_layout.addWidget(self.settings_btn)

        outer.addWidget(header)

        # 2. Body container (search/filters + splitter)
        body = QWidget()
        b_layout = QVBoxLayout(body)
        b_layout.setContentsMargins(14, 12, 14, 10)
        b_layout.setSpacing(10)

        # Search + Filter row
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索复制历史… (Ctrl+F)")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_search_changed)
        ctrl_row.addWidget(self.search_edit, 1)

        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_buttons: dict[FilterKind, QPushButton] = {}

        filter_defs: list[tuple[FilterKind, str]] = [
            ("all", "全部"),
            ("text", "文本"),
            ("image", "图片"),
            ("pinned", "已置顶"),
        ]
        for fkind, label in filter_defs:
            btn = QPushButton(label)
            btn.setObjectName("FilterTab")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if fkind == "all":
                btn.setChecked(True)
            btn.clicked.connect(lambda _checked=False, k=fkind: self._set_filter(k))
            self.filter_group.addButton(btn)
            self.filter_buttons[fkind] = btn
            ctrl_row.addWidget(btn)

        b_layout.addLayout(ctrl_row)

        # Splitter: Left history list | Right detail preview
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        # Left list
        self.history_list = QListWidget()
        self.history_list.setObjectName("HistoryList")
        self.history_list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.history_list.customContextMenuRequested.connect(self._on_list_context_menu)
        self.history_list.currentItemChanged.connect(self._on_current_item_changed)
        self.history_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.history_list.setMinimumWidth(320)
        self.splitter.addWidget(self.history_list)

        # Right preview panel
        preview_panel = QFrame()
        preview_panel.setObjectName("PreviewPanel")
        preview_panel.setMinimumWidth(260)
        p_layout = QVBoxLayout(preview_panel)
        p_layout.setContentsMargins(12, 12, 12, 12)
        p_layout.setSpacing(8)

        self.preview_stack = QStackedWidget()
        p_layout.addWidget(self.preview_stack, 1)

        # Page 0: Empty state
        empty_page = QWidget()
        ep_layout = QVBoxLayout(empty_page)
        ep_layout.addStretch(1)
        empty_lbl = QLabel(
            "选择左侧条目可查看完整内容\n\n"
            "• 复制文字或截图后将自动记录\n"
            "• 双击条目 / 按 Enter / 按 Ctrl+1~9 可一键写回剪贴板\n"
            "• 置顶条目会始终排在顶部，且不会被自动清理"
        )
        empty_lbl.setObjectName("EmptyHint")
        empty_lbl.setAlignment(Qt.AlignCenter)
        empty_lbl.setWordWrap(True)
        ep_layout.addWidget(empty_lbl)
        ep_layout.addStretch(1)
        self.preview_stack.addWidget(empty_page)

        # Page 1: Text preview
        text_page = QWidget()
        tp_layout = QVBoxLayout(text_page)
        tp_layout.setContentsMargins(0, 0, 0, 0)
        tp_layout.setSpacing(8)

        self.text_meta_lbl = QLabel()
        self.text_meta_lbl.setObjectName("CardMeta")
        self.text_meta_lbl.setWordWrap(True)
        tp_layout.addWidget(self.text_meta_lbl)

        self.preview_text = QPlainTextEdit()
        self.preview_text.setObjectName("PreviewText")
        self.preview_text.setReadOnly(True)
        tp_layout.addWidget(self.preview_text, 1)

        tp_actions = QHBoxLayout()
        tp_actions.setSpacing(8)
        self.detail_copy_text_btn = QPushButton("写回剪贴板")
        self.detail_copy_text_btn.setObjectName("PrimaryButton")
        self.detail_copy_text_btn.setCursor(Qt.PointingHandCursor)
        self.detail_copy_text_btn.clicked.connect(self._copy_selected_item)
        tp_actions.addWidget(self.detail_copy_text_btn)

        self.detail_pin_text_btn = QPushButton("置顶")
        self.detail_pin_text_btn.setCursor(Qt.PointingHandCursor)
        self.detail_pin_text_btn.clicked.connect(self._pin_selected_item)
        tp_actions.addWidget(self.detail_pin_text_btn)

        self.detail_save_text_btn = QPushButton("导出文本…")
        self.detail_save_text_btn.setCursor(Qt.PointingHandCursor)
        self.detail_save_text_btn.clicked.connect(self._export_selected_item)
        tp_actions.addWidget(self.detail_save_text_btn)

        tp_actions.addStretch(1)

        self.detail_del_text_btn = QPushButton("删除")
        self.detail_del_text_btn.setObjectName("DangerButton")
        self.detail_del_text_btn.setCursor(Qt.PointingHandCursor)
        self.detail_del_text_btn.clicked.connect(self._delete_selected_item)
        tp_actions.addWidget(self.detail_del_text_btn)

        tp_layout.addLayout(tp_actions)
        self.preview_stack.addWidget(text_page)

        # Page 2: Image preview
        img_page = QWidget()
        ip_layout = QVBoxLayout(img_page)
        ip_layout.setContentsMargins(0, 0, 0, 0)
        ip_layout.setSpacing(8)

        self.img_meta_lbl = QLabel()
        self.img_meta_lbl.setObjectName("CardMeta")
        self.img_meta_lbl.setWordWrap(True)
        ip_layout.addWidget(self.img_meta_lbl)

        self.preview_image = ImagePreviewWidget()
        ip_layout.addWidget(self.preview_image, 1)

        ip_actions = QHBoxLayout()
        ip_actions.setSpacing(8)
        self.detail_copy_img_btn = QPushButton("写回剪贴板")
        self.detail_copy_img_btn.setObjectName("PrimaryButton")
        self.detail_copy_img_btn.setCursor(Qt.PointingHandCursor)
        self.detail_copy_img_btn.clicked.connect(self._copy_selected_item)
        ip_actions.addWidget(self.detail_copy_img_btn)

        self.detail_pin_img_btn = QPushButton("置顶")
        self.detail_pin_img_btn.setCursor(Qt.PointingHandCursor)
        self.detail_pin_img_btn.clicked.connect(self._pin_selected_item)
        ip_actions.addWidget(self.detail_pin_img_btn)

        self.detail_save_img_btn = QPushButton("另存为 PNG…")
        self.detail_save_img_btn.setCursor(Qt.PointingHandCursor)
        self.detail_save_img_btn.clicked.connect(self._export_selected_item)
        ip_actions.addWidget(self.detail_save_img_btn)

        ip_actions.addStretch(1)

        self.detail_del_img_btn = QPushButton("删除")
        self.detail_del_img_btn.setObjectName("DangerButton")
        self.detail_del_img_btn.setCursor(Qt.PointingHandCursor)
        self.detail_del_img_btn.clicked.connect(self._delete_selected_item)
        ip_actions.addWidget(self.detail_del_img_btn)

        ip_layout.addLayout(ip_actions)
        self.preview_stack.addWidget(img_page)

        self.splitter.addWidget(preview_panel)
        if self.settings.splitter_sizes:
            self.splitter.setSizes(self.settings.splitter_sizes)
        else:
            self.splitter.setSizes([500, 420])

        b_layout.addWidget(self.splitter, 1)
        outer.addWidget(body, 1)

        # 3. Footer bar
        footer = QFrame()
        footer.setObjectName("FooterBar")
        f_layout = QHBoxLayout(footer)
        f_layout.setContentsMargins(14, 6, 14, 6)
        f_layout.setSpacing(10)

        self.footer_status_lbl = QLabel()
        self.footer_status_lbl.setObjectName("FooterStatus")
        f_layout.addWidget(self.footer_status_lbl, 1)

        self.toast_lbl = QLabel()
        self.toast_lbl.setObjectName("ToastLabel")
        self.toast_lbl.hide()
        f_layout.addWidget(self.toast_lbl)

        outer.addWidget(footer)

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self._on_manual_capture)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.quit_application)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self._on_escape)

        # List-focused shortcuts
        enter_sc = QShortcut(QKeySequence(Qt.Key_Return), self.history_list)
        enter_sc.setContext(Qt.WidgetShortcut)
        enter_sc.activated.connect(self._copy_selected_item)

        enter_num_sc = QShortcut(QKeySequence(Qt.Key_Enter), self.history_list)
        enter_num_sc.setContext(Qt.WidgetShortcut)
        enter_num_sc.activated.connect(self._copy_selected_item)

        del_sc = QShortcut(QKeySequence(Qt.Key_Delete), self.history_list)
        del_sc.setContext(Qt.WidgetShortcut)
        del_sc.activated.connect(self._delete_selected_item)

        pin_sc = QShortcut(QKeySequence("P"), self.history_list)
        pin_sc.setContext(Qt.WidgetShortcut)
        pin_sc.activated.connect(self._pin_selected_item)

        # Ctrl+1 .. Ctrl+9 quick copy
        for n in range(1, 10):
            QShortcut(
                QKeySequence(f"Ctrl+{n}"),
                self,
                activated=lambda idx=n - 1: self._copy_visible_index(idx),
            )

    def _connect_signals(self) -> None:
        self.monitor.item_captured.connect(self._on_item_captured)
        self.monitor.monitoring_changed.connect(self._update_monitoring_ui)
        self.monitor.backend_note_changed.connect(lambda _note: self._update_footer_status())

    # ---- System Tray ----

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self._icon_active, self)
        tray.setToolTip(APP_DISPLAY_NAME)

        menu = QMenu(self)
        act_toggle = menu.addAction("显示 / 隐藏主窗口")
        act_toggle.triggered.connect(self.toggle_visibility)

        self._tray_recent_menu = menu.addMenu("最近复制（点击写回）")

        act_capture = menu.addAction("立即抓取当前剪贴板")
        act_capture.triggered.connect(self._on_manual_capture)

        self._tray_pause_action = menu.addAction("暂停监听")
        self._tray_pause_action.triggered.connect(self._on_toggle_pause)

        menu.addSeparator()
        act_quit = menu.addAction("退出 CopyRemember")
        act_quit.triggered.connect(self.quit_application)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray

    def _refresh_tray_recent_menu(self) -> None:
        if self._tray_recent_menu is None:
            return
        self._tray_recent_menu.clear()
        recent = self.storage.list_items(limit=6)
        if not recent:
            empty_act = self._tray_recent_menu.addAction("（暂无记录）")
            empty_act.setEnabled(False)
            return
        for item in recent:
            prefix = "📌 " if item.pinned else ""
            raw = item.preview_text.replace("\n", " ").strip()
            if len(raw) > 36:
                raw = raw[:35] + "…"
            act = self._tray_recent_menu.addAction(f"{prefix}{raw}")
            act.triggered.connect(lambda _c=False, iid=item.id: self.copy_item_by_id(iid))

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.toggle_visibility()

    # ---- Theme & Window State ----

    def apply_theme(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            resolved: Literal["light", "dark"] = resolve_theme(self.settings.theme, app)
            app.setStyleSheet(build_stylesheet(resolved))

    def _apply_always_on_top(self, enabled: bool, *, recreate_visible: bool = True) -> None:
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, enabled)
        if recreate_visible and was_visible:
            self.show()
            self.raise_()
            self.activateWindow()

    def show_and_raise(self) -> None:
        self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        # Capture immediately when summoned (essential on GNOME Wayland)
        self.monitor.capture_now(force=False, allow_retry=False)

    def toggle_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
            if self._tray is not None:
                self.hide()
            else:
                self.showMinimized()
        else:
            self.show_and_raise()

    def handle_ipc_command(self, cmd: str) -> None:
        if cmd == "toggle":
            self.toggle_visibility()
        elif cmd == "capture":
            self._on_manual_capture()
        else:
            self.show_and_raise()

    def quit_application(self) -> None:
        self._force_quit = True
        self.close()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.WindowActivate:
            # Helpful on Wayland where clipboard becomes readable upon window focus
            QTimer.singleShot(50, lambda: self.monitor.capture_now(force=False, allow_retry=False))

    def closeEvent(self, event: QCloseEvent) -> None:
        self._save_window_state()
        if (
            not self._force_quit
            and self.settings.close_to_tray
            and self._tray is not None
            and self._tray.isVisible()
        ):
            event.ignore()
            self.hide()
            if not self._shown_tray_hint:
                self._shown_tray_hint = True
                self._tray.showMessage(
                    "CopyRemember 已转入后台运行",
                    "正在后台持续监听剪贴板；点击托盘图标恢复窗口，右键或按 Ctrl+Q 退出。",
                    QSystemTrayIcon.Information,
                    3000,
                )
            return

        self._is_closed = True
        self._search_timer.stop()
        self._toast_timer.stop()
        self.monitor.stop()
        if self._tray is not None:
            self._tray.hide()
        app = QApplication.instance()
        if self.hotkey_manager is not None:
            self.hotkey_manager.unregister(app)
        self.storage.close()
        event.accept()
        self.app_exiting.emit()

    def _save_window_state(self) -> None:
        if not self.isMaximized() and not self.isMinimized():
            self.settings.window_width = self.width()
            self.settings.window_height = self.height()
            sizes = self.splitter.sizes()
            if len(sizes) == 2 and all(s > 0 for s in sizes):
                self.settings.splitter_sizes = sizes
        try:
            self.settings_manager.save(self.settings)
        except Exception:
            pass

    # ---- Data Refresh & Preview ----

    def refresh_list(self, *, keep_item_id: int | None = None) -> None:
        if self._is_closed:
            return
        target_id = keep_item_id if keep_item_id is not None else self._selected_item_id
        search = self.search_edit.text().strip()
        items = self.storage.list_items(search=search, filter_kind=self._filter_kind)
        counts = self.storage.get_counts()

        # Update filter button counts
        labels = {
            "all": f"全部 ({counts['all']})",
            "text": f"文本 ({counts['text']})",
            "image": f"图片 ({counts['image']})",
            "pinned": f"已置顶 ({counts['pinned']})",
        }
        for key, btn in self.filter_buttons.items():
            btn.setText(labels[key])

        self._items_by_id = {it.id: it for it in items}
        self._visible_item_ids = [it.id for it in items]

        self.history_list.blockSignals(True)
        self.history_list.clear()

        target_row = -1
        for idx, item in enumerate(items):
            list_item = QListWidgetItem(self.history_list)
            list_item.setData(Qt.UserRole, item.id)

            img_path = self.storage.resolve_image_path(item) if item.kind == "image" else None
            card = HistoryItemWidget(
                item,
                image_path=img_path,
                shortcut_index=(idx + 1 if idx < 9 else None),
            )
            card.copy_requested.connect(self.copy_item_by_id)
            card.pin_requested.connect(self.toggle_pin_by_id)
            card.delete_requested.connect(self.delete_item_by_id)

            hint = card.sizeHint()
            list_item.setSizeHint(QSize(hint.width(), max(hint.height(), 86)))
            self.history_list.addItem(list_item)
            self.history_list.setItemWidget(list_item, card)

            if item.id == target_id:
                target_row = idx

        self.history_list.blockSignals(False)

        if target_row >= 0:
            self.history_list.setCurrentRow(target_row)
            self._sync_selected_card_styles()
            self._show_preview(items[target_row])
        elif items:
            self.history_list.setCurrentRow(0)
            self._sync_selected_card_styles()
            self._show_preview(items[0])
        else:
            self._selected_item_id = None
            self._show_preview(None)

        self._refresh_tray_recent_menu()
        self._update_footer_status(counts)

    def _sync_selected_card_styles(self) -> None:
        current_row = self.history_list.currentRow()
        for row in range(self.history_list.count()):
            li = self.history_list.item(row)
            widget = self.history_list.itemWidget(li)
            if isinstance(widget, HistoryItemWidget):
                widget.set_selected(row == current_row)

    def _show_preview(self, item: ClipboardItem | None) -> None:
        if item is None:
            self._selected_item_id = None
            self.preview_stack.setCurrentIndex(0)
            return

        self._selected_item_id = item.id
        pin_label = "取消置顶" if item.pinned else "置顶"

        if item.kind == "text":
            self.text_meta_lbl.setText(
                f"文本  ·  {item.char_count} 字符  ·  {item.line_count} 行  ·  "
                f"{item.formatted_size()}  ·  复制 {item.copy_count} 次  ·  {item.formatted_full_time()}"
            )
            self.preview_text.setPlainText(item.text_content or "")
            self.detail_pin_text_btn.setText(pin_label)
            self.preview_stack.setCurrentIndex(1)
        else:
            self.img_meta_lbl.setText(
                f"PNG 图片  ·  {item.image_width} × {item.image_height}  ·  "
                f"{item.formatted_size()}  ·  复制 {item.copy_count} 次  ·  {item.formatted_full_time()}"
            )
            self.preview_image.set_image_path(self.storage.resolve_image_path(item))
            self.detail_pin_img_btn.setText(pin_label)
            self.preview_stack.setCurrentIndex(2)

    def _update_footer_status(self, counts: dict[str, int] | None = None) -> None:
        c = counts if counts is not None else self.storage.get_counts()
        parts = [
            f"共 {c['all']} 条记录（文本 {c['text']} / 图片 {c['image']} / 置顶 {c['pinned']}）",
            f"未置顶上限 {self.settings.max_history_items} 条",
        ]
        if self.hotkey_manager and self.hotkey_manager.is_registered:
            parts.append(f"快捷键 {self.hotkey_manager.active_spec}")
        if self.monitor.backend_note:
            parts.append(self.monitor.backend_note)
        self.footer_status_lbl.setText("  |  ".join(parts))

    def _update_monitoring_ui(self, active: bool) -> None:
        if active:
            self.status_pill.setText("● 监听中")
            self.status_pill.setObjectName("StatusPillActive")
            self.pause_btn.setText("暂停监听")
            self.setWindowIcon(self._icon_active)
            if self._tray is not None:
                self._tray.setIcon(self._icon_active)
            if self._tray_pause_action is not None:
                self._tray_pause_action.setText("暂停监听")
        else:
            self.status_pill.setText("⏸ 已暂停")
            self.status_pill.setObjectName("StatusPillPaused")
            self.pause_btn.setText("恢复监听")
            self.setWindowIcon(self._icon_paused)
            if self._tray is not None:
                self._tray.setIcon(self._icon_paused)
            if self._tray_pause_action is not None:
                self._tray_pause_action.setText("恢复监听")
        self.status_pill.style().unpolish(self.status_pill)
        self.status_pill.style().polish(self.status_pill)

    def show_toast(self, message: str) -> None:
        self.toast_lbl.setText(message)
        self.toast_lbl.show()
        self._toast_timer.start()

    def _hide_toast(self) -> None:
        self.toast_lbl.hide()

    # ---- Actions ----

    def _on_item_captured(self, item: ClipboardItem, is_new: bool) -> None:
        self.refresh_list(keep_item_id=item.id)
        kind_cn = "文本" if item.kind == "text" else "图片"
        if is_new:
            self.show_toast(f"已记录新{kind_cn}")
        else:
            self.show_toast(f"已去重并置顶最新{kind_cn}")

    def _on_search_changed(self, _text: str) -> None:
        self._search_timer.start()

    def _set_filter(self, kind: FilterKind) -> None:
        self._filter_kind = kind
        self.refresh_list()

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _on_escape(self) -> None:
        if self.search_edit.text():
            self.search_edit.clear()
        elif self.settings.close_to_tray and self._tray is not None and self._tray.isVisible():
            self.hide()

    def _on_toggle_pause(self) -> None:
        paused = self.monitor.toggle_paused()
        self.show_toast("已暂停剪贴板监听" if paused else "已恢复剪贴板监听")

    def _on_manual_capture(self) -> None:
        item = self.monitor.capture_now(force=True, allow_retry=True)
        if item is None:
            self.show_toast("当前剪贴板为空或不可读取")

    def _on_toggle_always_on_top(self, checked: bool) -> None:
        self.settings.always_on_top = checked
        self._apply_always_on_top(checked)
        self.settings_manager.save(self.settings)
        self.show_toast("已开启窗口置顶" if checked else "已取消窗口置顶")

    def _on_current_item_changed(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        self._sync_selected_card_styles()
        if current is None:
            self._show_preview(None)
            return
        item_id = current.data(Qt.UserRole)
        item = self._items_by_id.get(item_id)
        self._show_preview(item)

    def _on_item_double_clicked(self, list_item: QListWidgetItem) -> None:
        item_id = list_item.data(Qt.UserRole)
        if isinstance(item_id, int):
            self.copy_item_by_id(item_id)

    def _on_list_context_menu(self, pos: object) -> None:
        list_item = self.history_list.itemAt(pos)  # type: ignore[arg-type]
        if list_item is None:
            return
        item_id = list_item.data(Qt.UserRole)
        item = self._items_by_id.get(item_id)
        if item is None:
            return

        menu = QMenu(self)
        act_copy = menu.addAction("写回系统剪贴板 (Enter)")
        act_copy.triggered.connect(lambda: self.copy_item_by_id(item.id))

        act_pin = menu.addAction("取消置顶 (P)" if item.pinned else "置顶收藏 (P)")
        act_pin.triggered.connect(lambda: self.toggle_pin_by_id(item.id))

        act_export = menu.addAction(
            "导出为文本文件…" if item.kind == "text" else "另存为 PNG 图片…"
        )
        act_export.triggered.connect(lambda: self._export_item(item))

        menu.addSeparator()
        act_del = menu.addAction("删除此条记录 (Delete)")
        act_del.triggered.connect(lambda: self.delete_item_by_id(item.id))

        menu.exec_(self.history_list.viewport().mapToGlobal(pos))  # type: ignore[arg-type]

    def copy_item_by_id(self, item_id: int) -> bool:
        item = self.storage.get_item(item_id)
        if item is None:
            return False
        ok = self.monitor.write_item_to_clipboard(item)
        if not ok:
            self.show_toast("写回剪贴板失败（文件可能已丢失）")
            return False
        self.storage.touch_item(item_id)
        self.refresh_list(keep_item_id=item_id)
        self.show_toast("已写回剪贴板 ✓")
        return True

    def _copy_visible_index(self, index: int) -> None:
        if 0 <= index < len(self._visible_item_ids):
            self.copy_item_by_id(self._visible_item_ids[index])

    def _copy_selected_item(self) -> None:
        if self._selected_item_id is not None:
            self.copy_item_by_id(self._selected_item_id)

    def toggle_pin_by_id(self, item_id: int) -> None:
        updated = self.storage.toggle_pinned(item_id)
        if updated is None:
            return
        self.refresh_list(keep_item_id=item_id)
        self.show_toast("已置顶该条目" if updated.pinned else "已取消置顶")

    def _pin_selected_item(self) -> None:
        if self._selected_item_id is not None:
            self.toggle_pin_by_id(self._selected_item_id)

    def delete_item_by_id(self, item_id: int) -> None:
        if self.storage.delete_item(item_id):
            if self._selected_item_id == item_id:
                self._selected_item_id = None
            self.refresh_list()
            self.show_toast("已删除记录")

    def _delete_selected_item(self) -> None:
        if self._selected_item_id is not None:
            self.delete_item_by_id(self._selected_item_id)

    def _export_selected_item(self) -> None:
        if self._selected_item_id is None:
            return
        item = self.storage.get_item(self._selected_item_id)
        if item is not None:
            self._export_item(item)

    def _export_item(self, item: ClipboardItem) -> None:
        if item.kind == "text":
            default_name = f"clipboard_{item.id}.txt"
            path_str, _ = QFileDialog.getSaveFileName(
                self, "导出文本", default_name, "文本文件 (*.txt);;所有文件 (*)"
            )
            if path_str:
                Path(path_str).write_text(item.text_content or "", encoding="utf-8")
                self.show_toast("文本已导出")
        else:
            src = self.storage.resolve_image_path(item)
            if src is None or not src.exists():
                self.show_toast("原图片文件不存在")
                return
            default_name = f"clipboard_{item.id}.png"
            path_str, _ = QFileDialog.getSaveFileName(
                self, "另存为 PNG", default_name, "PNG 图片 (*.png)"
            )
            if path_str:
                Path(path_str).write_bytes(src.read_bytes())
                self.show_toast("图片已保存")

    def _confirm_clear(self, *, include_pinned: bool) -> None:
        msg = (
            "确定要清空全部剪贴板历史（包含已置顶条目）吗？此操作不可撤销。"
            if include_pinned
            else "确定要清空所有未置顶的剪贴板历史吗？已置顶条目将被保留。"
        )
        ans = QMessageBox.question(
            self,
            "确认清空",
            msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        removed = self.storage.clear_history(include_pinned=include_pinned)
        self._selected_item_id = None
        self.refresh_list()
        self.show_toast(f"已清空 {removed} 条记录")

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self.storage.data_dir, self)
        if dlg.exec_() != SettingsDialog.Accepted:
            return

        new_settings = dlg.result_settings()
        old_ontop = self.settings.always_on_top
        old_hotkey = self.settings.global_hotkey
        self.settings = new_settings
        self.settings_manager.save(self.settings)

        self.monitor.update_settings(self.settings)
        self.storage.prune_history(self.settings.max_history_items)
        self.apply_theme()

        if self.settings.always_on_top != old_ontop:
            self.ontop_btn.setChecked(self.settings.always_on_top)
            self._apply_always_on_top(self.settings.always_on_top)

        if self.hotkey_manager is not None and self.settings.global_hotkey != old_hotkey:
            app = QApplication.instance()
            if self.settings.global_hotkey:
                ok = self.hotkey_manager.register(app, self.settings.global_hotkey)
                if not ok and self.hotkey_manager.is_supported:
                    self.show_toast(f"快捷键 {self.settings.global_hotkey} 注册失败（可能被占用）")
            else:
                self.hotkey_manager.unregister(app)

        self.refresh_list()
        self.show_toast("设置已保存")
