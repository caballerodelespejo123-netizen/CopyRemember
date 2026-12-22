#!/usr/bin/env python3
"""Entry point for CopyRemember (Windows 11 & Linux clipboard history tool)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Enable HiDPI scaling cleanly across Windows 11 and Linux before QApplication init
os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from copy_remember import APP_DISPLAY_NAME, APP_NAME, APP_ORG, APP_VERSION
from copy_remember.clipboard_monitor import ClipboardMonitor
from copy_remember.config import SettingsManager, get_data_dir
from copy_remember.hotkeys import GlobalHotkeyManager
from copy_remember.ipc import SingleInstanceServer, send_ipc_command
from copy_remember.storage import HistoryStorage
from copy_remember.ui.main_window import MainWindow


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="copy-remember",
        description=f"{APP_DISPLAY_NAME} (v{APP_VERSION})",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="启动时隐藏到系统托盘（如果系统托盘可用）",
    )
    parser.add_argument(
        "--toggle",
        action="store_true",
        help="若已有实例运行，则切换主窗口显示/隐藏；否则启动程序",
    )
    parser.add_argument(
        "--capture",
        action="store_true",
        help="若已有实例运行，通知其立即抓取当前剪贴板",
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default="",
        help="自定义本地数据目录（便携模式或测试用）",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {APP_VERSION}",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.data_dir:
        os.environ["COPY_REMEMBER_DATA_DIR"] = str(Path(args.data_dir).expanduser())

    data_dir = get_data_dir()

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setOrganizationName(APP_ORG)
    app.setApplicationVersion(APP_VERSION)
    app.setQuitOnLastWindowClosed(False)

    # Single-instance check: forward command if already running
    ipc_cmd = "toggle" if args.toggle else ("capture" if args.capture else "show")
    if send_ipc_command(data_dir, ipc_cmd):
        return 0

    settings_manager = SettingsManager(data_dir)
    settings = settings_manager.load()

    storage = HistoryStorage(data_dir)
    storage.cleanup_orphan_images()

    monitor = ClipboardMonitor(storage=storage, settings=settings)
    hotkey_manager = GlobalHotkeyManager()

    window = MainWindow(
        storage=storage,
        monitor=monitor,
        settings_manager=settings_manager,
        settings=settings,
        hotkey_manager=hotkey_manager,
    )

    # Start IPC server for subsequent launches / Linux hotkey `--toggle`
    ipc_server = SingleInstanceServer(data_dir)
    ipc_server.command_received.connect(window.handle_ipc_command)
    ipc_server.start()

    # Register optional native global hotkey on Windows 11
    if hotkey_manager.is_supported and settings.global_hotkey:
        hotkey_manager.triggered.connect(window.toggle_visibility)
        hotkey_manager.register(app, settings.global_hotkey)
        window._update_footer_status()

    # Quit app cleanly when MainWindow accepts closeEvent
    window.app_exiting.connect(app.quit)
    app.aboutToQuit.connect(ipc_server.close)
    app.aboutToQuit.connect(monitor.stop)

    monitor.start(capture_initial=True)

    if args.minimized and window._tray is not None and window._tray.isVisible():
        pass
    else:
        window.show()

    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
