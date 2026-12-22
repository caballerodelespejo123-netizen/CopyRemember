#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_DIR}"

if ! command -v pyinstaller >/dev/null 2>&1; then
    echo "未检测到 pyinstaller，请先安装：pip install pyinstaller"
    exit 1
fi

if [ ! -f "assets/icon.png" ]; then
    python3 scripts/generate_icons.py
fi

pyinstaller --clean --noconfirm copy_remember.spec
echo "打包完成：${PROJECT_DIR}/dist/CopyRemember"
