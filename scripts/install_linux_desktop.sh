#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/256x256/apps"
mkdir -p "${APPS_DIR}" "${ICON_DIR}"

if [ ! -f "${PROJECT_DIR}/assets/icon.png" ]; then
    python3 "${PROJECT_DIR}/scripts/generate_icons.py"
fi

cp "${PROJECT_DIR}/assets/icon.png" "${ICON_DIR}/copy-remember.png"
chmod +x "${PROJECT_DIR}/scripts/run_linux.sh" "${PROJECT_DIR}/main.py"

DESKTOP_FILE="${APPS_DIR}/copy-remember.desktop"
cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=CopyRemember
Name[zh_CN]=CopyRemember 剪贴板记录助手
Comment=Record and manage recent clipboard text and image history
Comment[zh_CN]=辅助记录最近的复制内容（文本与图片）并一键写回剪贴板
Exec="${PROJECT_DIR}/scripts/run_linux.sh"
Icon=copy-remember
Terminal=false
Categories=Utility;
StartupWMClass=CopyRemember
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
fi

echo "已安装桌面快捷方式：${DESKTOP_FILE}"
echo "你可以在系统应用菜单中搜索「CopyRemember」启动。"
echo ""
echo "如需在 Ubuntu GNOME 中绑定全局呼出快捷键（例如 Ctrl+Alt+V）："
echo "  设置 -> 键盘 -> 查看及自定义快捷键 -> 自定义快捷键 -> 添加："
echo "  名称：CopyRemember"
echo "  命令：\"${PROJECT_DIR}/scripts/run_linux.sh\" --toggle"
