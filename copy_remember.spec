# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building CopyRemember on Windows 11 and Linux."""

import sys
from pathlib import Path

block_cipher = None
project_root = Path(SPECPATH)
ico_path = project_root / "assets" / "icon.ico"
png_path = project_root / "assets" / "icon.png"

icon_file = None
if sys.platform.startswith("win") and ico_path.exists():
    icon_file = str(ico_path)
elif png_path.exists():
    icon_file = str(png_path)

a = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[],
    hiddenimports=[
        "PyQt5.QtNetwork",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pytest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="CopyRemember",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
)
