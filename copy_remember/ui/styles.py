"""Modern Light & Dark QSS stylesheets tailored for Windows 11 and Linux GNOME/KDE."""

from __future__ import annotations

import sys
from typing import Literal

from PyQt5.QtGui import QPalette
from PyQt5.QtWidgets import QApplication


def detect_system_theme(app: QApplication) -> Literal["light", "dark"]:
    """Detect OS dark/light preference on Windows 11 and Linux."""
    if sys.platform.startswith("win"):
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if int(val) == 1 else "dark"
        except Exception:
            pass

    window_color = app.palette().color(QPalette.Window)
    return "dark" if window_color.lightness() < 128 else "light"


def resolve_theme(pref: str, app: QApplication) -> Literal["light", "dark"]:
    if pref == "light":
        return "light"
    if pref == "dark":
        return "dark"
    return detect_system_theme(app)


_LIGHT_TOKENS = {
    "bg_app": "#F4F6F9",
    "bg_surface": "#FFFFFF",
    "bg_surface_alt": "#F8FAFC",
    "bg_hover": "#EFF6FF",
    "bg_selected": "#DBEAFE",
    "bg_input": "#FFFFFF",
    "border": "#E2E8F0",
    "border_strong": "#CBD5E1",
    "text_primary": "#0F172A",
    "text_secondary": "#475569",
    "text_muted": "#64748B",
    "accent": "#2563EB",
    "accent_hover": "#1D4ED8",
    "accent_soft": "#EFF6FF",
    "accent_text": "#1D4ED8",
    "pin_bg": "#FEF3C7",
    "pin_text": "#B45309",
    "img_bg": "#F3E8FF",
    "img_text": "#7E22CE",
    "txt_bg": "#E0F2FE",
    "txt_text": "#0369A1",
    "ok_bg": "#DCFCE7",
    "ok_text": "#15803D",
    "warn_bg": "#FEF3C7",
    "warn_text": "#B45309",
    "danger": "#DC2626",
    "danger_hover": "#FEE2E2",
    "scroll_track": "#F1F5F9",
    "scroll_thumb": "#CBD5E1",
}

_DARK_TOKENS = {
    "bg_app": "#16181F",
    "bg_surface": "#1E212B",
    "bg_surface_alt": "#242834",
    "bg_hover": "#2A3042",
    "bg_selected": "#1E3A5F",
    "bg_input": "#181B24",
    "border": "#2E3342",
    "border_strong": "#3F4659",
    "text_primary": "#F1F5F9",
    "text_secondary": "#CBD5E1",
    "text_muted": "#94A3B8",
    "accent": "#3B82F6",
    "accent_hover": "#60A5FA",
    "accent_soft": "#1E3A5F",
    "accent_text": "#93C5FD",
    "pin_bg": "#422006",
    "pin_text": "#FBBF24",
    "img_bg": "#3B1D5E",
    "img_text": "#D8B4FE",
    "txt_bg": "#0C3B5E",
    "txt_text": "#7DD3FC",
    "ok_bg": "#143A24",
    "ok_text": "#4ADE80",
    "warn_bg": "#422006",
    "warn_text": "#FBBF24",
    "danger": "#F87171",
    "danger_hover": "#451A1A",
    "scroll_track": "#1A1D26",
    "scroll_thumb": "#3B4154",
}


def get_theme_tokens(theme: Literal["light", "dark"]) -> dict[str, str]:
    return dict(_DARK_TOKENS if theme == "dark" else _LIGHT_TOKENS)


def build_stylesheet(theme: Literal["light", "dark"]) -> str:
    t = get_theme_tokens(theme)
    font_family = (
        '"Microsoft YaHei UI", "Segoe UI", sans-serif'
        if sys.platform.startswith("win")
        else '"Noto Sans CJK SC", "Ubuntu", "Inter", sans-serif'
    )
    mono_family = (
        '"Cascadia Mono", "Consolas", "Microsoft YaHei UI", monospace'
        if sys.platform.startswith("win")
        else '"JetBrains Mono", "Ubuntu Mono", "Noto Sans Mono CJK SC", monospace'
    )

    return f"""
    QWidget {{
        font-family: {font_family};
        font-size: 13px;
        color: {t["text_primary"]};
    }}

    QMainWindow, QDialog {{
        background-color: {t["bg_app"]};
    }}

    QFrame#HeaderBar {{
        background-color: {t["bg_surface"]};
        border-bottom: 1px solid {t["border"]};
    }}

    QLabel#AppTitle {{
        font-size: 16px;
        font-weight: 700;
        color: {t["text_primary"]};
    }}

    QLabel#StatusPillActive {{
        background-color: {t["ok_bg"]};
        color: {t["ok_text"]};
        border-radius: 10px;
        padding: 3px 10px;
        font-size: 12px;
        font-weight: 600;
    }}

    QLabel#StatusPillPaused {{
        background-color: {t["warn_bg"]};
        color: {t["warn_text"]};
        border-radius: 10px;
        padding: 3px 10px;
        font-size: 12px;
        font-weight: 600;
    }}

    QPushButton {{
        background-color: {t["bg_surface"]};
        color: {t["text_primary"]};
        border: 1px solid {t["border_strong"]};
        border-radius: 7px;
        padding: 5px 12px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {t["bg_hover"]};
        border-color: {t["accent"]};
    }}
    QPushButton:pressed {{
        background-color: {t["bg_selected"]};
    }}
    QPushButton:checked {{
        background-color: {t["accent_soft"]};
        border-color: {t["accent"]};
        color: {t["accent_text"]};
    }}
    QPushButton:disabled {{
        color: {t["text_muted"]};
        border-color: {t["border"]};
    }}

    QPushButton#PrimaryButton {{
        background-color: {t["accent"]};
        color: #FFFFFF;
        border: 1px solid {t["accent"]};
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {t["accent_hover"]};
        border-color: {t["accent_hover"]};
    }}

    QPushButton#DangerButton {{
        color: {t["danger"]};
        border-color: {t["border_strong"]};
    }}
    QPushButton#DangerButton:hover {{
        background-color: {t["danger_hover"]};
        border-color: {t["danger"]};
    }}
    QPushButton::menu-indicator {{
        subcontrol-position: right center;
        subcontrol-origin: padding;
        left: -4px;
    }}

    QPushButton#FilterTab {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 14px;
        padding: 4px 12px;
        color: {t["text_secondary"]};
        font-weight: 500;
    }}
    QPushButton#FilterTab:hover {{
        background-color: {t["bg_hover"]};
        color: {t["text_primary"]};
    }}
    QPushButton#FilterTab:checked {{
        background-color: {t["accent"]};
        color: #FFFFFF;
        border-color: {t["accent"]};
        font-weight: 600;
    }}

    QLineEdit, QSpinBox, QComboBox {{
        background-color: {t["bg_input"]};
        color: {t["text_primary"]};
        border: 1px solid {t["border_strong"]};
        border-radius: 8px;
        padding: 6px 10px;
        selection-background-color: {t["accent"]};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
        border: 1.5px solid {t["accent"]};
    }}

    QComboBox QAbstractItemView {{
        background-color: {t["bg_surface"]};
        color: {t["text_primary"]};
        border: 1px solid {t["border_strong"]};
        selection-background-color: {t["bg_selected"]};
        selection-color: {t["text_primary"]};
    }}

    QListWidget#HistoryList {{
        background-color: {t["bg_app"]};
        border: 1px solid {t["border"]};
        border-radius: 10px;
        padding: 6px;
        outline: 0;
    }}
    QListWidget#HistoryList::item {{
        background: transparent;
        border: none;
        margin: 3px 0px;
    }}
    QListWidget#HistoryList::item:selected {{
        background: transparent;
    }}

    QFrame#HistoryCard {{
        background-color: {t["bg_surface"]};
        border: 1px solid {t["border"]};
        border-radius: 9px;
    }}
    QFrame#HistoryCard:hover {{
        border-color: {t["accent"]};
        background-color: {t["bg_surface_alt"]};
    }}
    QFrame#HistoryCard[selected="true"] {{
        background-color: {t["bg_selected"]};
        border: 1.5px solid {t["accent"]};
    }}
    QFrame#HistoryCard[pinned="true"] {{
        border-left: 3px solid {t["pin_text"]};
    }}

    QLabel#BadgeText {{
        background-color: {t["txt_bg"]};
        color: {t["txt_text"]};
        border-radius: 4px;
        padding: 1px 6px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#BadgeImage {{
        background-color: {t["img_bg"]};
        color: {t["img_text"]};
        border-radius: 4px;
        padding: 1px 6px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#BadgePinned {{
        background-color: {t["pin_bg"]};
        color: {t["pin_text"]};
        border-radius: 4px;
        padding: 1px 6px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#BadgeCount {{
        background-color: {t["bg_surface_alt"]};
        color: {t["text_muted"]};
        border: 1px solid {t["border"]};
        border-radius: 4px;
        padding: 1px 5px;
        font-size: 11px;
    }}

    QLabel#CardMeta {{
        color: {t["text_muted"]};
        font-size: 11px;
    }}
    QLabel#CardSnippet {{
        color: {t["text_primary"]};
        font-size: 13px;
    }}
    QLabel#CardThumb {{
        background-color: {t["bg_surface_alt"]};
        border: 1px solid {t["border"]};
        border-radius: 6px;
    }}

    QPushButton#CardActionBtn {{
        background-color: {t["bg_surface_alt"]};
        color: {t["text_secondary"]};
        border: 1px solid {t["border"]};
        border-radius: 5px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 500;
    }}
    QPushButton#CardActionBtn:hover {{
        background-color: {t["accent"]};
        color: #FFFFFF;
        border-color: {t["accent"]};
    }}
    QPushButton#CardPinActiveBtn {{
        background-color: {t["pin_bg"]};
        color: {t["pin_text"]};
        border: 1px solid {t["pin_text"]};
        border-radius: 5px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QPushButton#CardDeleteBtn {{
        background-color: {t["bg_surface_alt"]};
        color: {t["text_muted"]};
        border: 1px solid {t["border"]};
        border-radius: 5px;
        padding: 2px 7px;
        font-size: 11px;
    }}
    QPushButton#CardDeleteBtn:hover {{
        background-color: {t["danger_hover"]};
        color: {t["danger"]};
        border-color: {t["danger"]};
    }}

    QFrame#PreviewPanel {{
        background-color: {t["bg_surface"]};
        border: 1px solid {t["border"]};
        border-radius: 10px;
    }}
    QPlainTextEdit#PreviewText {{
        background-color: {t["bg_surface_alt"]};
        color: {t["text_primary"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
        padding: 10px;
        font-family: {mono_family};
        font-size: 13px;
        selection-background-color: {t["accent"]};
        selection-color: #FFFFFF;
    }}
    QLabel#PreviewImageBox {{
        background-color: {t["bg_surface_alt"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
        padding: 8px;
    }}
    QLabel#EmptyHint {{
        color: {t["text_muted"]};
        font-size: 13px;
    }}

    QFrame#FooterBar {{
        background-color: {t["bg_surface"]};
        border-top: 1px solid {t["border"]};
    }}
    QLabel#FooterStatus {{
        color: {t["text_muted"]};
        font-size: 12px;
    }}
    QLabel#ToastLabel {{
        background-color: {t["accent"]};
        color: #FFFFFF;
        border-radius: 10px;
        padding: 3px 12px;
        font-size: 12px;
        font-weight: 600;
    }}

    QGroupBox {{
        font-weight: 600;
        border: 1px solid {t["border"]};
        border-radius: 8px;
        margin-top: 10px;
        padding: 12px 10px 10px 10px;
        background-color: {t["bg_surface"]};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
        color: {t["text_primary"]};
    }}

    QMenu {{
        background-color: {t["bg_surface"]};
        color: {t["text_primary"]};
        border: 1px solid {t["border_strong"]};
        border-radius: 8px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 18px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background-color: {t["bg_selected"]};
        color: {t["text_primary"]};
    }}

    QSplitter::handle {{
        background-color: transparent;
        width: 6px;
    }}

    QScrollBar:vertical {{
        background: {t["scroll_track"]};
        width: 8px;
        border-radius: 4px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {t["scroll_thumb"]};
        min-height: 28px;
        border-radius: 4px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: {t["scroll_track"]};
        height: 8px;
        border-radius: 4px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {t["scroll_thumb"]};
        min-width: 28px;
        border-radius: 4px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    """
