"""Settings dialog for CopyRemember."""

from __future__ import annotations

import copy
from pathlib import Path

from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from copy_remember.config import (
    AppSettings,
    get_desktop_environment,
    get_platform_name,
    is_gnome_desktop,
    is_wayland_session,
)
from copy_remember.gnome_bridge import get_gnome_bridge_extension_status


class SettingsDialog(QDialog):
    """Allows users to customize retention limits, theme, tray, and platform options."""

    def __init__(
        self,
        settings: AppSettings,
        data_dir: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置 - CopyRemember")
        self.setMinimumWidth(480)
        self._original = copy.deepcopy(settings)
        self._data_dir = data_dir

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        # ---- Storage & Capture Group ----
        storage_group = QGroupBox("记录与本地存储")
        s_form = QFormLayout(storage_group)
        s_form.setSpacing(10)

        self.max_items_spin = QSpinBox()
        self.max_items_spin.setRange(10, 5000)
        self.max_items_spin.setSingleStep(50)
        self.max_items_spin.setValue(settings.max_history_items)
        self.max_items_spin.setSuffix(" 条（置顶条目不受限制）")
        s_form.addRow("最大保留条数：", self.max_items_spin)

        self.record_images_chk = QCheckBox("同时记录复制的图片与截图（PNG 持久化保存）")
        self.record_images_chk.setChecked(settings.record_images)
        s_form.addRow("图片记录：", self.record_images_chk)

        self.max_img_spin = QSpinBox()
        self.max_img_spin.setRange(1, 100)
        self.max_img_spin.setValue(settings.max_image_mb)
        self.max_img_spin.setSuffix(" MB")
        s_form.addRow("单张图片上限：", self.max_img_spin)

        self.ignore_ws_chk = QCheckBox("忽略仅包含空格或换行的空白文本")
        self.ignore_ws_chk.setChecked(settings.ignore_whitespace_only)
        s_form.addRow("过滤规则：", self.ignore_ws_chk)

        self.poll_spin = QSpinBox()
        self.poll_spin.setRange(250, 5000)
        self.poll_spin.setSingleStep(100)
        self.poll_spin.setValue(settings.poll_interval_ms)
        self.poll_spin.setSuffix(" ms")
        s_form.addRow("兜底检测间隔：", self.poll_spin)

        dir_row = QHBoxLayout()
        dir_edit = QLineEdit(str(self._data_dir))
        dir_edit.setReadOnly(True)
        open_dir_btn = QPushButton("打开目录")
        open_dir_btn.clicked.connect(self._open_data_dir)
        dir_row.addWidget(dir_edit, 1)
        dir_row.addWidget(open_dir_btn)
        s_form.addRow("数据存储目录：", dir_row)

        layout.addWidget(storage_group)

        # ---- Appearance & Window Group ----
        ui_group = QGroupBox("界面与窗口行为")
        u_form = QFormLayout(ui_group)
        u_form.setSpacing(10)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("跟随系统", "system")
        self.theme_combo.addItem("浅色主题", "light")
        self.theme_combo.addItem("深色主题", "dark")
        idx = self.theme_combo.findData(settings.theme)
        self.theme_combo.setCurrentIndex(max(0, idx))
        u_form.addRow("外观主题：", self.theme_combo)

        self.always_on_top_chk = QCheckBox("保持窗口置顶（方便对照粘贴）")
        self.always_on_top_chk.setChecked(settings.always_on_top)
        u_form.addRow("窗口置顶：", self.always_on_top_chk)

        self.close_to_tray_chk = QCheckBox("点击关闭按钮时最小化到系统托盘（不退出程序）")
        self.close_to_tray_chk.setChecked(settings.close_to_tray)
        u_form.addRow("托盘驻留：", self.close_to_tray_chk)

        layout.addWidget(ui_group)

        # ---- Platform & Hotkey Group ----
        plat_group = QGroupBox("跨平台与快捷键")
        p_form = QFormLayout(plat_group)
        p_form.setSpacing(8)

        platform_name = get_platform_name()
        env_text = (
            "Windows 11 / Windows"
            if platform_name == "windows"
            else f"{get_desktop_environment()} ({'Wayland' if is_wayland_session() else 'X11'})"
        )
        env_lbl = QLabel(env_text)
        p_form.addRow("当前环境：", env_lbl)

        self.hotkey_edit = QLineEdit(settings.global_hotkey)
        self.hotkey_edit.setPlaceholderText("例如 Ctrl+Alt+V（留空表示禁用）")
        if platform_name == "windows":
            p_form.addRow("全局呼出快捷键：", self.hotkey_edit)
        else:
            self.hotkey_edit.setEnabled(False)
            hint = QLabel(
                "Linux Wayland/X11 下建议在系统设置中将快捷键绑定到：\n"
                "python3 main.py --toggle（或 scripts/run_linux.sh --toggle）"
            )
            hint.setWordWrap(True)
            hint.setObjectName("CardMeta")
            p_form.addRow("全局呼出方式：", hint)

        if is_wayland_session():
            if is_gnome_desktop():
                status = get_gnome_bridge_extension_status()
                status_map = {
                    "enabled": "已启用（GNOME Shell 桥接扩展正在后台实时推送前台复制内容）",
                    "installed": "已安装但未生效（请注销重登或在扩展管理器中启用 CopyRemember Bridge）",
                    "missing": (
                        "未安装（运行 ./scripts/install_gnome_bridge.sh 安装 GNOME 桥接扩展，\n"
                        "注销重登后即可在后台实时捕获前台每一次复制）"
                    ),
                }
                wl_hint = QLabel(status_map[status])
            else:
                wl_hint = QLabel(
                    "KDE / Sway / Hyprland 安装 wl-clipboard 后将自动启用后台实时监听；\n"
                    "未安装时会在切回窗口或按 Ctrl+R 时同步当前剪贴板。"
                )
            wl_hint.setWordWrap(True)
            wl_hint.setObjectName("CardMeta")
            p_form.addRow("Wayland 后台监听：", wl_hint)

        layout.addWidget(plat_group)

        # Buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Ok).setObjectName("PrimaryButton")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _open_data_dir(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._data_dir)))

    def result_settings(self) -> AppSettings:
        updated = copy.deepcopy(self._original)
        updated.max_history_items = self.max_items_spin.value()
        updated.record_images = self.record_images_chk.isChecked()
        updated.max_image_mb = self.max_img_spin.value()
        updated.ignore_whitespace_only = self.ignore_ws_chk.isChecked()
        updated.poll_interval_ms = self.poll_spin.value()
        updated.theme = str(self.theme_combo.currentData() or "system")
        updated.always_on_top = self.always_on_top_chk.isChecked()
        updated.close_to_tray = self.close_to_tray_chk.isChecked()
        updated.global_hotkey = self.hotkey_edit.text().strip()
        return updated.normalized()
