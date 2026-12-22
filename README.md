# CopyRemember — 跨平台剪贴板记录小工具（Windows 11 & Linux）

CopyRemember 是一款轻量级、跨平台的桌面剪贴板历史记录助手，支持 **Windows 11** 与 **Linux（Ubuntu / GNOME / KDE / X11 & Wayland）**，可自动记录最近复制的 **纯文本** 与 **图片（截图）**，并支持一键写回系统剪贴板。

---

## 核心功能

- **文本 + 图片双支持**：自动捕获复制的文字、代码片段、链接以及截图/图片（PNG 无损本地存储与缩略图预览）。
- **本地持久化（重启保留）**：使用 SQLite 存储历史记录与图片索引，关闭或重启电脑后最近记录依然保留。
- **自动去重 & 次数统计**：重复复制相同文本或图片不会产生冗余条目，会自动置顶更新时间戳并累计复制次数。
- **置顶收藏 & 保护机制**：重要片段可一键置顶；置顶条目始终排在最前，不受历史上限自动清理和“清空未置顶”影响。
- **实时搜索与分类筛选**：支持按关键词秒搜文本内容与图片分辨率，支持 `全部 / 文本 / 图片 / 已置顶` 快速筛选。
- **多种快捷写回方式**：
  - 双击条目 / 点击卡片上的 **复制** / 选中后按 `Enter`
  - 列表前 9 条支持 **`Ctrl+1` ~ `Ctrl+9`** 一键写回剪贴板
  - 支持导出为 `.txt` 或另存为 `.png`
- **浅色 / 深色 / 跟随系统主题**：自动适配 Windows 11 与 Linux 桌面深浅色外观。
- **后台常驻 & 隐私控制**：默认点击关闭按钮最小化到系统托盘持续后台监听（`Ctrl+Q` 或托盘右键彻底退出）；支持随时 **暂停/恢复监听**、单条删除、清空未置顶/清空全部、窗口置顶。

---

## 快速运行

### Linux（Ubuntu / Debian / Arch / Fedora）

1. 确保已安装 Python 3.10+ 与 PyQt5（Ubuntu 24.04 可直接用系统包安装）：
   ```bash
   sudo apt install python3-pyqt5
   ```
2. 直接启动：
   ```bash
   ./scripts/run_linux.sh
   # 或
   python3 main.py
   ```
3. **开启 Ubuntu GNOME Wayland 后台实时监听（强烈推荐）**：
   GNOME Wayland 默认不允许后台应用直接读取剪贴板。项目内置了轻量级 GNOME Shell 45–48 剪贴板桥接扩展，安装一次即可在后台实时捕获前台每一次文字与截图复制：
   ```bash
   ./scripts/install_gnome_bridge.sh
   ```
   安装完成后 **注销并重新登录一次 Ubuntu 桌面** 生效（卸载可用 `./scripts/install_gnome_bridge.sh --uninstall`）。
4. （可选）安装到系统应用菜单（`.desktop` 快捷方式）：
   ```bash
   ./scripts/install_linux_desktop.sh
   ```

> **Linux Wayland 环境说明**：
> - **Ubuntu GNOME Wayland**：安装上面的 `install_gnome_bridge.sh` 扩展并重新登录后，CopyRemember 在后台或托盘状态下也会实时记录你在任何前台软件中复制的文字和截图；未安装扩展时，会在切回窗口或按 `Ctrl+R` 时同步当前剪贴板。
> - **KDE Plasma / Sway / Hyprland** 等支持 `wlr-data-control` 的桌面环境：安装 `wl-clipboard` 后（`sudo apt install wl-clipboard`），CopyRemember 会自动启用无阻塞 `wl-paste --watch` 后台监听。
> - **在 GNOME 中绑定全局呼出快捷键**：打开「设置 → 键盘 → 查看及自定义快捷键 → 自定义快捷键」，命令填写：
>   ```text
>   /你的项目路径/scripts/run_linux.sh --toggle
>   ```

---

### Windows 11

#### 方式一：源码直接运行
1. 安装 Python 3.10+，安装依赖：
   ```bat
   pip install -r requirements.txt
   ```
2. 双击 `scripts\run_win11.bat` 或在终端执行：
   ```bat
   python main.py
   ```
   Windows 11 版本原生内置全局快捷键支持（默认 `Ctrl+Alt+V` 切换显示/隐藏窗口，可在「设置」中修改或关闭）。

#### 方式二：一键打包为独立 `.exe`
在 Windows 11 下双击或运行：
```bat
scripts\build_win11.bat
```
脚本会自动创建虚拟环境、安装 PyQt5 与 PyInstaller，并在 `dist\CopyRemember.exe` 生成绿色单文件可执行程序（无需安装 Python 即可运行）。

#### 方式三：GitHub Actions 自动双端构建
仓库已内置 `.github/workflows/build.yml`，推送 `v*` 标签或在 GitHub Actions 手动触发后，可同时自动产出 `CopyRemember-Win11`（`.exe`）和 `CopyRemember-Linux` 构建产物。

---

## 常用快捷键

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl+F` | 聚焦搜索框 |
| `Ctrl+1` ~ `Ctrl+9` | 快速将当前列表前 9 条写回系统剪贴板 |
| `Enter` / 双击 | 将当前选中条目写回系统剪贴板 |
| `P` | 置顶 / 取消置顶当前选中条目 |
| `Delete` | 删除当前选中条目 |
| `Ctrl+R` | 立即手动抓取当前系统剪贴板 |
| `Ctrl+Q` | 彻底退出 CopyRemember |
| `Esc` | 清空搜索词（若开启托盘驻留则隐藏到托盘） |
| `Ctrl+Alt+V` | Windows 11 默认全局呼出/隐藏窗口（可在设置中修改） |

---

## 命令行参数

```bash
python3 main.py --minimized        # 启动时隐藏到系统托盘（若托盘可用）
python3 main.py --toggle           # 单实例切换显示/隐藏（适合绑定 Linux 系统快捷键）
python3 main.py --capture          # 通知已运行实例立即抓取剪贴板
python3 main.py --data-dir ./data  # 指定自定义数据目录（便携模式）
python3 main.py --version          # 查看版本号
```

---

## 数据存储位置

- **Windows 11**：`%APPDATA%\CopyRemember\`
- **Linux**：`~/.local/share/copy_remember/`（或 `$XDG_DATA_HOME/copy_remember/`）

目录包含：`history.db`（SQLite 历史库）、`images/`（PNG 图片缓存）、`settings.json`（用户设置）。在程序「设置」中点击 **打开目录** 即可直达。

---

## 运行自动化测试

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
```
