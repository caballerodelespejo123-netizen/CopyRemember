"""Cross-platform clipboard monitoring for Windows 11 and Linux (X11 & Wayland)."""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from typing import Literal

from PyQt5.QtCore import (
    QBuffer,
    QIODevice,
    QMimeData,
    QObject,
    QProcess,
    QTimer,
    pyqtSignal,
)
from PyQt5.QtGui import QClipboard, QImage
from PyQt5.QtWidgets import QApplication

from copy_remember.config import (
    AppSettings,
    get_platform_name,
    is_gnome_desktop,
    is_wayland_session,
)
from copy_remember.gnome_bridge import (
    GnomeBridgeServer,
    get_gnome_bridge_extension_status,
)
from copy_remember.models import ClipboardItem
from copy_remember.storage import (
    HistoryStorage,
    compute_image_hash,
    compute_text_hash,
)


@dataclass
class ExtractedClipboard:
    kind: Literal["text", "image"]
    content_hash: str
    text: str | None = None
    png_bytes: bytes | None = None
    pixel_fingerprint: bytes | None = None
    width: int = 0
    height: int = 0


def qimage_to_png_and_fingerprint(image: QImage) -> tuple[bytes, bytes, int, int] | None:
    """Convert a QImage into deterministic PNG bytes and an RGBA pixel fingerprint."""
    if image.isNull() or image.width() <= 0 or image.height() <= 0:
        return None

    rgba = image.convertToFormat(QImage.Format_RGBA8888)
    width = rgba.width()
    height = rgba.height()

    ptr = rgba.constBits()
    nbytes = rgba.sizeInBytes() if hasattr(rgba, "sizeInBytes") else rgba.byteCount()
    ptr.setsize(nbytes)
    raw_pixels = bytes(ptr)
    fingerprint = f"{width}x{height}:".encode("ascii") + raw_pixels

    buf = QBuffer()
    if not buf.open(QIODevice.WriteOnly):
        return None
    ok = image.save(buf, "PNG")
    buf.close()
    if not ok:
        return None
    png_bytes = bytes(buf.data())
    if not png_bytes:
        return None
    return png_bytes, fingerprint, width, height


def extract_from_mime(
    mime: QMimeData | None,
    *,
    fallback_image: QImage | None = None,
    record_images: bool = True,
    ignore_whitespace_only: bool = True,
    max_image_mb: int = 15,
) -> ExtractedClipboard | None:
    """Classify and extract text or image content from QMimeData."""
    if mime is None:
        return None

    text = mime.text() if mime.hasText() else ""
    has_nonempty_text = bool(text.strip()) if ignore_whitespace_only else bool(text)
    has_image = mime.hasImage()

    prefer_image = False
    if record_images and has_image:
        if not has_nonempty_text:
            prefer_image = True
        elif mime.hasUrls() and len(text.splitlines()) == 1:
            stripped = text.strip().lower()
            if stripped.startswith(("http://", "https://", "file://")):
                prefer_image = True

    if prefer_image:
        img = _image_from_mime(mime, fallback_image)
        if img is not None:
            converted = qimage_to_png_and_fingerprint(img)
            if converted is not None:
                png_bytes, fingerprint, w, h = converted
                if len(png_bytes) <= max_image_mb * 1024 * 1024:
                    digest = compute_image_hash(png_bytes, fingerprint)
                    return ExtractedClipboard(
                        kind="image",
                        content_hash=digest,
                        png_bytes=png_bytes,
                        pixel_fingerprint=fingerprint,
                        width=w,
                        height=h,
                    )
        # If image failed or exceeded limit, fall back to text if available

    if has_nonempty_text:
        digest = compute_text_hash(text)
        return ExtractedClipboard(kind="text", content_hash=digest, text=text)

    # Secondary attempt: if record_images is enabled and text was empty/ignored, try fallback image
    if record_images and fallback_image is not None and not fallback_image.isNull():
        converted = qimage_to_png_and_fingerprint(fallback_image)
        if converted is not None:
            png_bytes, fingerprint, w, h = converted
            if len(png_bytes) <= max_image_mb * 1024 * 1024:
                digest = compute_image_hash(png_bytes, fingerprint)
                return ExtractedClipboard(
                    kind="image",
                    content_hash=digest,
                    png_bytes=png_bytes,
                    pixel_fingerprint=fingerprint,
                    width=w,
                    height=h,
                )

    return None


def _image_from_mime(mime: QMimeData, fallback_image: QImage | None) -> QImage | None:
    try:
        data = mime.imageData()
        if isinstance(data, QImage) and not data.isNull():
            return data
        if data is not None and hasattr(data, "toImage"):
            img = data.toImage()
            if isinstance(img, QImage) and not img.isNull():
                return img
    except Exception:
        pass
    if fallback_image is not None and not fallback_image.isNull():
        return fallback_image
    return None


class ClipboardMonitor(QObject):
    """Monitors the system clipboard and persists items via HistoryStorage."""

    item_captured = pyqtSignal(object, bool)  # (ClipboardItem, is_new)
    monitoring_changed = pyqtSignal(bool)  # paused state (True = active, False = paused)
    backend_note_changed = pyqtSignal(str)

    def __init__(
        self,
        storage: HistoryStorage,
        settings: AppSettings,
        clipboard: QClipboard | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.storage = storage
        self.settings = settings
        self.clipboard: QClipboard | None = (
            clipboard if clipboard is not None else QApplication.clipboard()
        )

        self._paused: bool = False
        self._last_seen_sig: tuple[str, str] | None = None
        self._suppress_sig: tuple[str, str] | None = None
        self._suppress_until: float = 0.0
        self._pending_retry: bool = False
        self._platform = get_platform_name()
        self._wayland = is_wayland_session()
        self._gnome = is_gnome_desktop()
        self._wl_watch_proc: QProcess | None = None
        self._gnome_bridge: GnomeBridgeServer | None = None
        self._wayland_bg_active: bool = False
        self._backend_note: str = ""

        # Debounce timer so multi-format clipboard writes settle before reading
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.timeout.connect(self._on_debounced_capture)

        # Lightweight fallback polling timer (handles edge cases where dataChanged is missed)
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._on_poll_tick)

        if self.clipboard is not None:
            self.clipboard.dataChanged.connect(self._on_clipboard_signal)

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def backend_note(self) -> str:
        return self._backend_note

    @property
    def is_wayland_limited(self) -> bool:
        return self._wayland and not self._wayland_bg_active

    def start(self, *, capture_initial: bool = True) -> None:
        self._poll_timer.start(self.settings.poll_interval_ms)
        if self._wayland:
            self._try_start_wayland_watcher()
        else:
            self._set_backend_note("")
        if capture_initial:
            self.capture_now(force=False, allow_retry=False)

    def stop(self) -> None:
        self._poll_timer.stop()
        self._debounce_timer.stop()
        if self._wl_watch_proc is not None:
            try:
                self._wl_watch_proc.kill()
                self._wl_watch_proc.waitForFinished(500)
            except Exception:
                pass
            self._wl_watch_proc = None
        if self._gnome_bridge is not None:
            self._gnome_bridge.stop()
            self._gnome_bridge = None

    def update_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        if self._poll_timer.isActive():
            self._poll_timer.setInterval(self.settings.poll_interval_ms)

    def set_paused(self, paused: bool) -> None:
        if self._paused == paused:
            return
        self._paused = paused
        self.monitoring_changed.emit(not self._paused)

    def toggle_paused(self) -> bool:
        self.set_paused(not self._paused)
        return self._paused

    def write_item_to_clipboard(self, item: ClipboardItem) -> bool:
        """Copy a stored item back to the system clipboard without re-triggering capture."""
        if self.clipboard is None:
            return False

        sig = (item.kind, item.content_hash)
        self._suppress_sig = sig
        self._suppress_until = time.monotonic() + 2.5
        self._last_seen_sig = sig

        if item.kind == "text":
            if item.text_content is None:
                return False
            self.clipboard.setText(item.text_content, QClipboard.Clipboard)
            return True

        if item.kind == "image":
            img_path = self.storage.resolve_image_path(item)
            if img_path is None or not img_path.exists():
                return False
            img = QImage(str(img_path))
            if img.isNull():
                return False
            self.clipboard.setImage(img, QClipboard.Clipboard)
            return True

        return False

    def capture_now(
        self,
        *,
        force: bool = False,
        allow_retry: bool = False,
    ) -> ClipboardItem | None:
        """Read current clipboard immediately and persist if new/changed."""
        if self._paused and not force:
            return None
        if self.clipboard is None:
            return None

        extracted = self._read_qt_clipboard()
        if extracted is None:
            if allow_retry and not self._pending_retry and self._platform == "windows":
                self._pending_retry = True
                QTimer.singleShot(180, self._retry_capture)
            return None

        self._pending_retry = False
        return self._handle_extracted(extracted, force=force)

    def _retry_capture(self) -> None:
        self._pending_retry = False
        self.capture_now(force=False, allow_retry=False)

    def _on_clipboard_signal(self) -> None:
        if self._paused:
            return
        delay = 75 if self._platform == "windows" else 40
        self._debounce_timer.start(delay)

    def _on_debounced_capture(self) -> None:
        self.capture_now(force=False, allow_retry=True)

    def _on_poll_tick(self) -> None:
        if self._paused:
            return
        self.capture_now(force=False, allow_retry=False)

    def _read_qt_clipboard(self) -> ExtractedClipboard | None:
        if self.clipboard is None:
            return None
        try:
            mime = self.clipboard.mimeData(QClipboard.Clipboard)
        except Exception:
            return None
        if mime is None:
            return None

        fallback_image = None
        if self.settings.record_images and mime.hasImage():
            try:
                img = self.clipboard.image(QClipboard.Clipboard)
                if not img.isNull():
                    fallback_image = img
            except Exception:
                fallback_image = None

        return extract_from_mime(
            mime,
            fallback_image=fallback_image,
            record_images=self.settings.record_images,
            ignore_whitespace_only=self.settings.ignore_whitespace_only,
            max_image_mb=self.settings.max_image_mb,
        )

    def _handle_extracted(
        self,
        extracted: ExtractedClipboard,
        *,
        force: bool = False,
    ) -> ClipboardItem | None:
        sig = (extracted.kind, extracted.content_hash)
        now_mono = time.monotonic()

        # Ignore our own write-back echo
        if not force and self._suppress_sig == sig and now_mono <= self._suppress_until:
            self._last_seen_sig = sig
            return None
        if now_mono > self._suppress_until:
            self._suppress_sig = None

        # Skip if clipboard hasn't changed since last check
        if not force and self._last_seen_sig == sig:
            return None

        self._last_seen_sig = sig

        if extracted.kind == "text" and extracted.text is not None:
            item, is_new = self.storage.add_text(
                extracted.text,
                max_unpinned=self.settings.max_history_items,
            )
            self.item_captured.emit(item, is_new)
            return item

        if extracted.kind == "image" and extracted.png_bytes is not None:
            item, is_new = self.storage.add_image(
                extracted.png_bytes,
                extracted.width,
                extracted.height,
                pixel_fingerprint=extracted.pixel_fingerprint,
                max_unpinned=self.settings.max_history_items,
            )
            self.item_captured.emit(item, is_new)
            return item

        return None

    def ingest_external_text(self, text: str) -> ClipboardItem | None:
        """Accept text pushed by an external background watcher (e.g., GNOME bridge)."""
        if self._paused:
            return None
        if self.settings.ignore_whitespace_only:
            if not text.strip():
                return None
        elif not text:
            return None

        extracted = ExtractedClipboard(
            kind="text",
            content_hash=compute_text_hash(text),
            text=text,
        )
        return self._handle_extracted(extracted, force=False)

    def ingest_external_image(
        self, raw_bytes: bytes, mime_type: str = "image/png"
    ) -> ClipboardItem | None:
        """Accept encoded image bytes pushed by an external background watcher."""
        if self._paused or not self.settings.record_images or not raw_bytes:
            return None
        if len(raw_bytes) > self.settings.max_image_mb * 1024 * 1024:
            return None

        img = QImage.fromData(raw_bytes)
        if img.isNull():
            fmt = mime_type.split("/")[-1].upper() if "/" in mime_type else "PNG"
            img = QImage.fromData(raw_bytes, fmt)
        if img.isNull():
            return None

        converted = qimage_to_png_and_fingerprint(img)
        if converted is None:
            return None
        png_bytes, fingerprint, w, h = converted
        if len(png_bytes) > self.settings.max_image_mb * 1024 * 1024:
            return None

        extracted = ExtractedClipboard(
            kind="image",
            content_hash=compute_image_hash(png_bytes, fingerprint),
            png_bytes=png_bytes,
            pixel_fingerprint=fingerprint,
            width=w,
            height=h,
        )
        return self._handle_extracted(extracted, force=False)

    # ---- Optional Wayland background watcher (GNOME bridge / wl-paste --watch) ----

    def _set_backend_note(self, note: str) -> None:
        if note != self._backend_note:
            self._backend_note = note
            self.backend_note_changed.emit(note)

    def _try_start_wayland_watcher(self) -> None:
        """Start GNOME Shell bridge (on GNOME Wayland) or wl-paste --watch (KDE/wlroots)."""
        if self._gnome:
            self._start_gnome_bridge()
            return

        wl_paste = shutil.which("wl-paste")
        if not wl_paste:
            self._wayland_bg_active = False
            self._set_backend_note(
                "Wayland 模式：切回本窗口时自动同步剪贴板（安装 wl-clipboard 可开启后台监听）"
            )
            return

        # Non-blocking background watch: prints a line whenever clipboard updates
        proc = QProcess(self)
        proc.setProgram(wl_paste)
        proc.setArguments(["--watch", "echo", "CHANGED"])
        proc.readyReadStandardOutput.connect(self._on_wayland_watch_event)
        proc.finished.connect(self._on_wayland_watch_finished)
        proc.start()
        self._wl_watch_proc = proc
        self._wayland_bg_active = True
        self._set_backend_note("Wayland 后台监听已启用 (wl-paste)")

    def _start_gnome_bridge(self) -> None:
        bridge = GnomeBridgeServer(parent=self)
        bridge.text_received.connect(self.ingest_external_text)
        bridge.image_received.connect(self.ingest_external_image)
        bridge.bridge_active.connect(self._on_gnome_bridge_active)
        started = bridge.start()
        if not started:
            self._wayland_bg_active = False
            self._set_backend_note("GNOME Wayland 桥接服务启动失败（按 Ctrl+R 可手动抓取）")
            return

        self._gnome_bridge = bridge
        status = get_gnome_bridge_extension_status()
        if status == "enabled":
            self._wayland_bg_active = True
            self._set_backend_note("GNOME Wayland 后台实时监听已启用")
        elif status == "installed":
            self._wayland_bg_active = False
            self._set_backend_note(
                "GNOME 桥接扩展已安装待生效（请注销重登或在扩展管理器启用）"
            )
        else:
            self._wayland_bg_active = False
            self._set_backend_note(
                "GNOME Wayland 未启用后台桥接（运行 scripts/install_gnome_bridge.sh 开启）"
            )

    def _on_gnome_bridge_active(self) -> None:
        self._wayland_bg_active = True
        self._set_backend_note("GNOME Wayland 后台实时监听运行中")

    def _on_wayland_watch_event(self) -> None:
        if self._wl_watch_proc is None:
            return
        _ = bytes(self._wl_watch_proc.readAllStandardOutput())
        if self._paused:
            return
        # Prefer reading via wl-paste asynchronously when unfocused on Wayland
        self._capture_via_wl_paste()

    def _on_wayland_watch_finished(self, exit_code: int, _exit_status: object) -> None:
        # Compositor (such as stock GNOME Wayland) doesn't implement wlr-data-control
        self._wayland_bg_active = False
        self._wl_watch_proc = None
        if exit_code != 0:
            self._set_backend_note(
                "GNOME Wayland 模式：切回本窗口时自动同步剪贴板（或按 Ctrl+R 立即抓取）"
            )

    def _capture_via_wl_paste(self) -> None:
        wl_paste = shutil.which("wl-paste")
        if not wl_paste:
            return
        # List types first without blocking the event loop
        list_proc = QProcess(self)
        list_proc.finished.connect(
            lambda code, _st, p=list_proc: self._on_wl_types_ready(p, code)
        )
        list_proc.start(wl_paste, ["--list-types"])

    def _on_wl_types_ready(self, proc: QProcess, exit_code: int) -> None:
        try:
            if exit_code != 0 or self._paused:
                return
            types_raw = bytes(proc.readAllStandardOutput()).decode("utf-8", errors="ignore")
            mime_types = [t.strip() for t in types_raw.splitlines() if t.strip()]
            if not mime_types:
                return

            wl_paste = shutil.which("wl-paste")
            if not wl_paste:
                return

            has_png = "image/png" in mime_types
            has_text = any(t.startswith("text/plain") for t in mime_types)

            if self.settings.record_images and has_png and not has_text:
                read_proc = QProcess(self)
                read_proc.finished.connect(
                    lambda c, _s, p=read_proc: self._on_wl_data_ready(p, c, "image")
                )
                read_proc.start(wl_paste, ["--type", "image/png"])
            elif has_text:
                read_proc = QProcess(self)
                read_proc.finished.connect(
                    lambda c, _s, p=read_proc: self._on_wl_data_ready(p, c, "text")
                )
                read_proc.start(wl_paste, ["--no-newline", "--type", "text/plain;charset=utf-8"])
        finally:
            proc.deleteLater()

    def _on_wl_data_ready(
        self, proc: QProcess, exit_code: int, kind: Literal["text", "image"]
    ) -> None:
        try:
            if exit_code != 0 or self._paused:
                return
            raw = bytes(proc.readAllStandardOutput())
            if not raw:
                return

            if kind == "text":
                text = raw.decode("utf-8", errors="replace")
                if self.settings.ignore_whitespace_only and not text.strip():
                    return
                extracted = ExtractedClipboard(
                    kind="text",
                    content_hash=compute_text_hash(text),
                    text=text,
                )
                self._handle_extracted(extracted, force=False)
            elif kind == "image":
                if len(raw) > self.settings.max_image_mb * 1024 * 1024:
                    return
                img = QImage.fromData(raw, "PNG")
                if img.isNull():
                    return
                converted = qimage_to_png_and_fingerprint(img)
                if converted is None:
                    return
                png_bytes, fingerprint, w, h = converted
                extracted = ExtractedClipboard(
                    kind="image",
                    content_hash=compute_image_hash(png_bytes, fingerprint),
                    png_bytes=png_bytes,
                    pixel_fingerprint=fingerprint,
                    width=w,
                    height=h,
                )
                self._handle_extracted(extracted, force=False)
        finally:
            proc.deleteLater()
