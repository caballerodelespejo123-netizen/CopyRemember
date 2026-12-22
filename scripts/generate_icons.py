#!/usr/bin/env python3
"""Generate assets/icon.png and assets/icon.ico programmatically."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt5.QtWidgets import QApplication

from copy_remember.ui.icons import render_app_pixmap


def main() -> int:
    app = QApplication([])
    assets_dir = ROOT / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    png_path = assets_dir / "icon.png"
    pm256 = render_app_pixmap(256, paused=False)
    pm256.save(str(png_path), "PNG")
    print(f"Generated: {png_path}")

    # Generate multi-resolution Windows .ico if Pillow is installed
    try:
        from PIL import Image

        ico_path = assets_dir / "icon.ico"
        img = Image.open(png_path)
        img.save(
            ico_path,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
        print(f"Generated: {ico_path}")
    except ImportError:
        print("Pillow not installed; skipped .ico generation.")

    app.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
