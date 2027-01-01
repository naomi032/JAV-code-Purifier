# JAV Code Purifier · 番号整理器

> 本地优先的媒体文件名整理器。先把杂乱的文件名变成统一的番号格式，看到结果后再决定是否应用。

**v3.1.1** 是一款专注文件重命名的工具：一个共享后端，三个入口——**零构建 WebUI**、**原生 PyQt5 桌面 GUI** 与 **可脚本化的 CLI**。只读扫描、先预览再应用、冲突提前拦截、每一批重命名都可以整批撤销。应用本身不联网、不上传文件名、不删除文件、不修改媒体内容。

![WebUI 概览（深色）](docs/screenshots/web-overview-dark.png)

![桌面 GUI 概览（深色）](docs/screenshots/gui-overview-dark.png)

## 功能一览

- **先预览，再动手**：原名称与新名称逐字高亮；实时统计「将重命名 / 需处理 / 保持不变」；目标已存在、批内重名、非法与系统保留名都在应用前拦住。
- **手动改名与批量控制**：WebUI 对任意一行点击铅笔即可改目标名称，并可一键「重置手动修改（N）」；GUI 提供「全选可重命名」「取消选择」「重置手动修改（N）」，只作用于当前可见的筛选结果。
- **FC2-PPV 番号支持**：`FC2-PPV-1234567`、`FC2PPV1234567`、`FC2-1234567`、`FC2 PPV 1234567` 等写法统一规范为 `FC2-PPV-1234567`，数字部分保留 3–9 位、不截断。
- **跳过隐藏与系统项目**：Windows 上带隐藏或系统属性的文件与文件夹不会进入计划；`.part` 等未完成下载与已知系统文件名继续跳过。
- **可撤销历史**：每批重命名写入本地 SQLite，记录目录、时间与逐条路径；只允许撤销最新未撤销批次，部分失败可重试；旧版导入的历史仅存档。
- **规则可控**：4 个内置开关（清理下载前缀、移除 hhb、数字补零、清理括号与装饰）+ 有序自定义规则（前缀 / 后缀 / 替换）+ 规则试算。
- **两个原生前端**：WebUI 与桌面 GUI 都提供概览、整理、历史、规则、设置五个页面，共用同一套规则、计划器、SQLite 存储与安全操作层；WebUI 支持浅色 / 深色 / 跟随系统，GUI 支持深色 / 浅色并记住选择。
- **本地优先**：只监听回环地址，无外部字体 / CDN / 分析 / 遥测；规则与历史保存在本机 SQLite。
- **零依赖核心**：WebUI、CLI、整理核心只需要 Python 3.9+ 标准库；只有桌面 GUI 需要可选的 PyQt5。

## 界面预览

### WebUI

| 整理（深色） | 整理（浅色） |
| --- | --- |
| ![WebUI 整理（深色）](docs/screenshots/web-workbench-dark.png) | ![WebUI 整理（浅色）](docs/screenshots/web-workbench-light.png) |

| 历史 | 规则 |
| --- | --- |
| ![WebUI 历史](docs/screenshots/web-history-dark.png) | ![WebUI 规则](docs/screenshots/web-rules-dark.png) |

| 设置 | 概览（浅色） |
| --- | --- |
| ![WebUI 设置](docs/screenshots/web-settings-dark.png) | ![WebUI 概览（浅色）](docs/screenshots/web-overview-light.png) |

### 原生 PyQt5 桌面 GUI

| 整理预览 | 设置 |
| --- | --- |
| ![GUI 整理](docs/screenshots/gui-workbench-dark.png) | ![GUI 设置](docs/screenshots/gui-settings-dark.png) |

| 历史 | 浅色主题 |
| --- | --- |
| ![GUI 历史](docs/screenshots/gui-history-dark.png) | ![GUI 浅色整理](docs/screenshots/gui-workbench-light.png) |

更多截图：[GUI 概览（浅色）](docs/screenshots/gui-overview-light.png) · [GUI 规则](docs/screenshots/gui-rules-dark.png) · [GUI 概览（深色）](docs/screenshots/gui-overview-dark.png)

## 快速开始

核心（WebUI、CLI、整理）要求 **Python 3.9+**，无第三方运行时依赖。桌面 GUI 额外需要 **PyQt5**。

### 方式 A：Windows 可执行文件（无需 Python）

从 [GitHub Releases](https://github.com/naomi032/JAV-code-Purifier/releases/latest) 下载自包含的 Windows x64 可执行文件：

| 文件 | 用途 |
| --- | --- |
| `JAV-Code-Purifier-3.1.1-win64-portable.zip` | **推荐**：便携版桌面 GUI（PyQt5）；解压整个压缩包后运行文件夹里的 exe，不解包到临时目录 |
| `JAV-Code-Purifier-Web-3.1.1-win64-portable.zip` | **推荐**：便携版本地 WebUI + CLI；解压后运行文件夹里的 exe |
| `JAV-Code-Purifier-3.1.1-win64.exe` | 单文件桌面 GUI；不显示控制台。启动时会在系统临时目录解包 |
| `JAV-Code-Purifier-Web-3.1.1-win64.exe` | 单文件 WebUI + CLI；不带参数运行会启动服务并打开浏览器 |
| `SHA256SUMS.txt` | 所有发布文件的 SHA-256 校验值 |

可执行文件已经内置 Python 与所需依赖，不需要另外安装 Python 或 PyQt5。单文件版首次启动时会先在系统临时目录解包，可能需要几秒；如果机器限制临时目录，请使用便携版（不依赖临时目录）。设置、规则与历史仍保存在本机数据库（默认 `%LOCALAPPDATA%\JAVCodePurifier\purifier.db`）。WebUI / CLI 版也可以在终端中运行 `JAV-Code-Purifier-Web-3.1.1-win64.exe plan "D:\Media"` 等子命令。

> 当前只发布 Windows x64 版本。其他平台请使用下面的源码运行方式。

### 方式 B：从源码直接运行（无需安装）

```text
Windows WebUI：          双击 run.cmd，或运行  run.cmd
Windows 桌面 GUI：       双击 run_gui.cmd，或运行  run_gui.cmd
macOS / Linux WebUI：     python3 run.py
macOS / Linux 桌面 GUI：  ./run_gui.sh
或（任意平台，使用当前 Python）： python run.py gui
```

- `run.cmd` 启动本地 Web 服务并打开浏览器；默认随机端口，终端会打印实际地址（例如 `http://127.0.0.1:54321/`），按 `Ctrl+C` 停止。
- `run_gui.cmd` 会在 `py -3.12`、`py -3.13`、`py -3.11`、`python`、`py -3` 中寻找第一个装有 PyQt5 的解释器；也可以用环境变量 `PYTHON` 指定 Python。
- 如果提示找不到 PyQt5，请为准备使用的 Python 安装：

  ```text
  py -3.12 -m pip install PyQt5
  ```

  然后用该 Python 启动：`py -3.12 run.py gui`。WebUI 不依赖 PyQt5，可以继续用。
- 两种界面共用同一个本地数据库。关闭桌面窗口不会丢失设置、规则或历史。

常用 Web 启动参数：

```text
python run.py serve --port 8765 --no-browser
python run.py serve --folder "L:\115\集散"
```

`serve --folder` 会验证目录可读并记住默认整理文件夹；在界面中选择过的文件夹也会自动记住。

> **CloudDrive / 115 网盘 / 网络磁盘**：虚拟卷可以正常列出目录，但 `Path.resolve()` 可能报
> `[WinError 1005] 此卷不包含可识别的文件系统`。本项目不对用户路径调用 `resolve()`（改用词法规范化），
> 并在首次读取时对“卷暂时未就绪”自动重试最多 3 次。如果仍提示该错误，请先在文件资源管理器中打开一次
> 对应盘符、确认挂载完成，然后重试。

### 方式 C：pip 安装

```bash
python -m pip install -e .              # WebUI + CLI
python -m pip install -e ".[gui]"       # 同时安装 PyQt5 桌面依赖
javpurifier                             # WebUI
javpurifier gui                         # 原生桌面 GUI
```

`pyproject.toml` 的运行时依赖为空；`gui` 是唯一可选依赖组。

### 构建 Windows 可执行文件

打包脚本使用 PyInstaller（只在 Windows 上运行），默认生成便携版 zip、单文件 exe 以及 `dist/SHA256SUMS.txt`：

```powershell
py -3.12 -m pip install PyQt5 "pyinstaller>=6.0"
py -3.12 scripts\build_exe.py                    # 两个应用、两种格式（默认）
py -3.12 scripts\build_exe.py --format portable  # 只生成便携版 zip
py -3.12 scripts\build_exe.py --format onefile   # 只生成单文件 exe
py -3.12 scripts\build_exe.py --target gui       # 只构建桌面 GUI
py -3.12 scripts\build_exe.py --target web       # 只构建 WebUI / CLI
```

入口脚本位于 `packaging/windows/`；输出在 `dist/`（不进入版本控制）。便携版 zip 内含 `README.txt`、exe 与 `_internal` 运行时目录。构建脚本会写入版本资源（文件属性中显示 `3.1.1`）并计算 SHA-256。

## 使用流程（文件名整理）

1. 点击 **选择文件夹**，在应用内目录浏览器里进入目标文件夹（也可以直接粘贴绝对路径）。
2. 等待预览生成。默认整理**当前目录下的文件**，可切换为「文件夹」或勾选「包含子文件夹」。
3. 检查每一行：
   - 高亮是新增 / 变化 / 被替换的部分；
   - 状态为「名称冲突 / 名称无效」的行不会被应用，需要修改冲突或手动改名；
   - 点击右侧铅笔可以手动修改目标名称，点击撤销箭头恢复推荐名称，或用工具栏「重置手动修改（N）」一次清除全部手动修改；
   - 用复选框取消不想处理的行；表头的复选框只影响当前筛选下可重命名的项目，GUI 也提供「全选可重命名」「取消选择」。
4. 点击 **应用重命名（N）**，在确认弹窗里核对数量与提示后执行。
5. 结果弹窗会列出成功 / 失败 / 跳过的数量；需要时可以立即撤销本次重命名。
6. 所有批次都在「历史」页；只有最近一个仍生效的批次可以撤销，部分失败时在历史详情里列出。从历史页撤销后，回到整理页会看到基于磁盘现状重新计算后的预览。

WebUI 的键盘快捷键：`Ctrl/⌘+O` 选择文件夹、`Enter` 保存行内编辑、`Esc` 关闭弹窗、`Ctrl/⌘+Z` 撤销最近一批。

## 内置规则（摘要）

主视频文件（`.mp4 / .mkv / .avi / .wmv / .mov / .ts …`）会尽量规范成「番号 + 可选分集 + 可选 CD」；字幕、图片等附属文件会保留番号后的信息。

| 输入 | 输出 | 说明 |
| --- | --- | --- |
| `hhd800.com@SSIS00123 中文字幕.mp4` | `SSIS-123.mp4` | 去下载前缀、提取番号、主视频丢弃标题 |
| `ABP-00001 女优名 1080p.mp4` | `ABP-001.mp4` | 去多余前导零、数字补足三位 |
| `FC2-PPV-1234567 无码.mp4` | `FC2-PPV-1234567.mp4` | FC2-PPV 番号 |
| `fc2ppv1234567.mp4` | `FC2-PPV-1234567.mp4` | FC2 写法规范化，数字不截断 |
| `SSIS00123.chs.srt` | `SSIS-123.chs.srt` | 字幕保留语言后缀 |
| `SSIS00123.part2_001_002.mp4` | `SSIS-123.part2-cd1.mp4` | 保留分集与 CD 标记 |
| `T28-123 女优名.mp4` | `T28-123.mp4` | 识别带数字的厂牌前缀 |
| `SSIS00123hhb.mp4` | `SSIS-123.mp4` | 移除 hhb 及之后的内容 |
| `My Video (2024) 1080p.mp4` | `My Video.mp4` | 无番号时清理括号与画质标签 |
| `FHD1080p.mp4` / `x264.mp4` | 保持不变 | 技术词不会被误认成番号 |

- **始终启用**：番号标准化（含 FC2-PPV）、分集 / CD 标记保留、附属文件保护、隐藏 / 系统项目跳过。
- **可开关**：清理下载前缀、移除 `hhb`、数字补零、清理装饰（在「规则」页或整理页切换）。
- **自定义规则**：按从上到下的顺序追加；前缀 / 后缀只会出现一次（重复应用结果不变）；替换为字面量查找替换。如果「替换为」包含「查找内容」，重复应用可能继续变化，页面里也有提示。

完整算法、边界情况与空白字符处理见 [docs/RULES.md](docs/RULES.md)。

## 命令行

```text
python run.py gui                                      # 启动 PyQt5 桌面 GUI（需要 PyQt5）
python run.py serve --port 8765 --no-browser          # 启动本地 WebUI
python run.py plan  "D:\Media\Library"                 # 只预览，不修改
python run.py apply "D:\Media\Library" --yes           # 脚本中免确认执行
python run.py undo                                     # 撤销最近一批
python run.py history --limit 10                       # 查看历史
python run.py migrate "D:\old\JAV-code-Purifier"       # 导入 v1 数据
python run.py --version
```

常用参数：`--scope files|folders`、`--recursive / --no-recursive`、`--json`。`apply` 只处理状态为可安全重命名的项目；冲突项会被跳过并报告，非交互模式必须加 `--yes`。

## 数据、隐私与安全边界

- **数据位置**：Windows 为 `%LOCALAPPDATA%\JAVCodePurifier\purifier.db`；macOS 为 `~/Library/Application Support/JAVCodePurifier/`；Linux 为 `$XDG_DATA_HOME/javpurifier/` 或 `~/.local/share/javpurifier/`。可用环境变量 `JAVPURIFIER_HOME` 覆盖。设置、规则与批次历史都在这个 SQLite 文件里。
- **只读扫描 + 仅重命名**：不读取媒体内容、不删除文件、不主动改扩展名、不把文件移动到其他目录。
- **安全重命名**：拒绝覆盖已存在的目标；仅大小写差异的重命名经临时名完成；应用前按磁盘现状重新计算计划，不信任过期的预览。
- **不联网**：WebUI、GUI 与 CLI 都不会发起出站网络请求；没有元数据刮削、遥测或更新检查。只有主动点击「本项目仓库」链接时才会用系统浏览器打开 GitHub。
- **本机服务**：只绑定回环地址；`/api/*` 需要随机会话令牌；校验 `Host` 防 DNS 重绑定；带 CSP、`X-Frame-Options: DENY`、`nosniff`、`no-referrer`；不提供 CORS。
- **旧版数据兼容**：v3.1 升级数据库 schema 到 v3；若检测到已废弃的 v3.0 MDCx 缓存表与设置项，会在打开数据库时自动清理，历史、规则与文件夹偏好保持不变。
- **明确不做**：删除 / 提权 / 解压、媒体播放、下载海报、自动写 NFO，或任何元数据刮削。

## 项目结构

```text
src/javpurifier/
├─ core/                 纯领域逻辑（无 I/O 副作用）
│  ├─ models.py          选项、自定义规则、计划行、批次模型
│  ├─ rules.py           文件名规则引擎与校验（含 FC2-PPV）
│  ├─ scanner.py         文件 / 文件夹扫描、自然排序、跳过规则
│  └─ planner.py         计划生成、冲突检测、手动覆盖
├─ storage/store.py      SQLite：设置、规则、批次历史（schema v3）
├─ operations.py         安全重命名、应用计划、撤销
├─ migrate.py            v1 数据导入
├─ paths.py              数据目录解析
├─ web/
│  ├─ server.py          本地 HTTP 服务与 JSON API
│  └─ static/            index.html、app.css、JS 模块、原版图标资产
├─ gui/
│  ├─ app.py             PyQt5 主窗口与五个页面
│  └─ theme.py           Crossbow 风格色板 / QSS / 字体加载
├─ __main__.py           CLI（serve / gui / plan / apply / undo / history / migrate）
tests/                   单元、API、迁移与旧数据库清理测试（84 项）
scripts/                 check_views.mjs（视图冒烟）与 check_gui.py（PyQt5 离屏冒烟 / 截图）
docs/                    架构、规则、迁移、更新日志与截图
legacy/v1/               原始 v1 脚本（归档，不参与运行）
```

架构细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，更新记录见 [CHANGELOG.md](CHANGELOG.md)。

## 开发与测试

标准库测试（不需要 PyQt5）：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

当前包含 **84 项**测试，覆盖规则幂等性与边界（含 FC2-PPV）、冲突 / 重复 / 手动覆盖、大小写重命名、历史与后进先出撤销、旧数据库中的 MDCx 残留清理、隐藏 / 系统属性跳过（含递归目录中的系统文件名）、HTTP 令牌 / Host / 路径穿越 / CSP、以及两种旧版历史导入。

前端纯视图冒烟（需要 Node.js 18+）：

```bash
node scripts/check_views.mjs
# 或（等价）：
npm run check:views
```

它会把 **33 种**视图状态渲染到 `.tmp/rendered/`，检查模板错误、转义与关键结构；`package.json` 只用于声明这些脚本的 ESM 类型，不含依赖，也不需要构建。这不是运行应用的前置条件。

可选的 PyQt5 离屏冒烟（需要 PyQt5；推荐使用系统 Python 3.12 等已安装 PyQt5 的环境）：

```bash
python scripts/check_gui.py
# 或指定一个临时工作目录，生成截图到该目录：
python scripts/check_gui.py --work .tmp/gui-smoke
```

脚本会创建一次性演示数据，依次检查五个页面、深色 / 浅色主题、整理预览、批量选择与手动修改重置、应用重命名、历史撤销和设置保存；退出码非 0 表示失败。它使用离屏 Qt，不需要显示器。

## English

JAV Code Purifier v3.1.1 is a local-first media filename organizer for Japanese video product codes. It ships a zero-build web UI (`python run.py`), an optional native PyQt5 desktop client (`python run.py gui`, requires PyQt5) and a scriptable CLI over one shared backend. The web/CLI core uses only the Python 3.9+ standard library. Renaming is preview-first, conflict-checked, recorded in SQLite and undoable in strict LIFO order. Highlights in this release: FC2-PPV code normalization, skipping Windows hidden/system files and folders, a global "reset manual edits" action in both front ends, and desktop bulk-selection controls. The optional metadata-scraping experiment was removed completely; the app makes no outbound requests and ships no scraping UI or Python modules. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for design details and [docs/RULES.md](docs/RULES.md) for renaming rules. Test suite: 84 standard-library tests plus optional Node view smoke and PyQt5 offscreen smoke scripts.

## License

本项目 [MIT](LICENSE) © 2024–2026 naomi032。
