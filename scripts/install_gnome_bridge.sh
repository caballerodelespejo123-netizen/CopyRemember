#!/usr/bin/env bash
set -euo pipefail

UUID="copy-remember-bridge@copyremember.local"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SRC_DIR="${PROJECT_DIR}/gnome_extension/${UUID}"
DEST_BASE="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions"
DEST_DIR="${DEST_BASE}/${UUID}"

if [ "${1:-}" = "--uninstall" ]; then
    if command -v gnome-extensions >/dev/null 2>&1; then
        gnome-extensions disable "${UUID}" >/dev/null 2>&1 || true
    fi
    rm -rf "${DEST_DIR}"
    echo "已卸载 GNOME Shell 剪贴板桥接扩展：${UUID}"
    exit 0
fi

if [ ! -d "${SRC_DIR}" ]; then
    echo "[ERROR] 未找到扩展源码目录：${SRC_DIR}"
    exit 1
fi

mkdir -p "${DEST_BASE}"
rm -rf "${DEST_DIR}"
cp -r "${SRC_DIR}" "${DEST_DIR}"
echo "已安装扩展文件到：${DEST_DIR}"

ENABLED_NOW=0
if command -v gnome-extensions >/dev/null 2>&1; then
    if gnome-extensions enable "${UUID}" >/dev/null 2>&1; then
        ENABLED_NOW=1
        echo "已启用扩展：${UUID}"
    fi
fi

# Ensure UUID is also registered in gsettings enabled-extensions for next Wayland login
if [ "${ENABLED_NOW}" -eq 0 ] && command -v gsettings >/dev/null 2>&1; then
    CURRENT="$(gsettings get org.gnome.shell enabled-extensions 2>/dev/null || echo '[]')"
    if [[ "${CURRENT}" != *"${UUID}"* ]]; then
        UPDATED="$(python3 - "${CURRENT}" "${UUID}" <<'PY'
import ast, sys
raw, uuid = sys.argv[1], sys.argv[2]
cleaned = raw.replace("@as ", "").strip()
try:
    arr = list(ast.literal_eval(cleaned))
except Exception:
    arr = []
if uuid not in arr:
    arr.append(uuid)
print("[" + ", ".join(f"'{x}'" for x in arr) + "]")
PY
)"
        gsettings set org.gnome.shell enabled-extensions "${UPDATED}" >/dev/null 2>&1 || true
    fi
    echo "已将 ${UUID} 加入 GNOME 自动启用列表。"
fi

echo ""
echo "重要提示（GNOME Wayland）："
echo "  1. 首次安装 GNOME Shell 扩展后，请【注销并重新登录】一次 Ubuntu 桌面使扩展加载生效。"
echo "  2. 重新登录后，可通过以下命令确认扩展状态为 ACTIVE/ENABLED："
echo "       gnome-extensions info ${UUID}"
echo "  3. 之后启动 CopyRemember 即可在后台实时捕获前台每一次文字与截图复制！"
echo ""
echo "如需卸载扩展，请运行："
echo "  ./scripts/install_gnome_bridge.sh --uninstall"
