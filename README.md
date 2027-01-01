# JAV Code Purifier × MDCx · 番号净化与元数据工作台

> 本地优先的番号文件名整理器，加上可选的 MDCx 元数据刮削。一套后端，两个界面：**WebUI** 与 **原生 PyQt5 桌面 GUI**。

**v3.0.0** 在 v2「零依赖、可撤销的番号整理器」之上，接入持续维护的 [longyudev/mdcx-new](https://github.com/longyudev/mdcx-new)（`sqzw-x/mdcx` 的维护分支）命令行抓取器，用来按番号取回标题、演员、发行与简介并缓存到本地；视觉语言整体改为参考 [Crossbow](https://github.com/richard-zhang1019/crossbow) 的 Crossbow 风格。默认仍不上传文件名、不删除文件、不修改媒体内容；重命名始终先预览，每一批都可整批撤销。

![WebUI 概览（深色）](docs/screenshots/web-overview-dark.png)

![桌面 GUI 概览（深色）](docs/screenshots/gui-overview-dark.png)

## v3 的关键变化

| 目标 | 做法 |
| --- | --- |
| 同时提供 WebUI 与原生桌面 GUI | WebUI 是零构建 SPA（`web/static/`）；桌面端是原生 PyQt5 应用（`gui/`）。两者共用 `core / storage / operations / services`，读写同一个 SQLite 数据库 |
| 接入 MDCx 元数据能力 | 通过 MDCx 自己的 `python -m mdcx.cmd.crawl` 子进程抓取，解析它写出的 JSON；提供引擎探测、任务队列、取消、元数据缓存和“启动 MDCx 桌面版” |
| 两个界面统一风格 | 共用一套由 Crossbow 启发的色板与尺度：chrome 顶栏、圆角画布、扁平描边面板、紧凑 13px 文字、等宽番号、克制的长春花蓝强调色，支持深色 / 浅色 |
| 使用用户原版图标 | 图标从旧版 `FileRenamer.exe` 的 PE 资源中原样提取（256×256 的「AV · purifier」标识），用于 Web 顶栏、启动页、favicon，以及 PyQt 窗口 / 任务栏图标；另生成多尺寸 `.ico` |
| 保持许可证边界 | 本项目仍是 MIT；MDCx 是 GPLv3 的独立项目，源码**不进入**本仓库、不被 vendoring 或链接，只调用用户自己安装的外部程序 |

## 功能一览

- **先预览，再动手**：原名称与新名称逐字高亮；实时统计「将重命名 / 需处理 / 保持不变」；冲突、批内重名、非法 / 系统保留名在应用前拦住。
- **可撤销历史**：每一批重命名写入本地 SQLite，记录目录、时间与逐条路径；只允许撤销最新未撤销批次，部分失败可重试；旧版导入的历史仅存档。
- **规则可控**：4 个内置开关（清理下载前缀、移除 hhb、数字补零、清理括号与装饰）+ 有序自定义规则（前缀 / 后缀 / 替换）+ 规则试算。
- **番号元数据**：在 WebUI「刮削」页或桌面 GUI「刮削」页输入番号（每行一个或用逗号分隔），最多 30 个一批；后台任务逐个查询，完成后按番号写入本地 `metadata_cache`，离线也能查看。
- **MDCx 引擎设置**：源码目录、Python 解释器（可留空自动探测）、站点、代理、单站超时、重试次数；保存后立即检测，并显示可操作的诊断信息。支持 `airav_cc`、`javbus`、`jav321`、`javdb` 等 MDCx 站点，`mdcx-new` 还提供 `jable`、`javfree`、`madou`（每个任务最多使用 8 个站点）。
- **Crossbow 风格界面**：WebUI 含概览、整理、刮削、历史、规则、设置；GUI 含同样的六个页面。WebUI 支持浅色 / 深色 / 跟随系统；GUI 支持深色 / 浅色并记住选择。
- **零依赖核心**：WebUI、CLI、整理与刮削桥接只需要 Python 3.9+ 标准库。桌面 GUI 是可选依赖，需要 PyQt5。
- **隐私与安全边界**：本地服务只监听回环地址，`/api/*` 需要会话令牌并校验 Host，静态资源限定在包内；只有你主动发起刮削时，外部 MDCx 子进程才会访问所配置的站点。

## 界面预览

### WebUI

| 深色 · 整理 | 浅色 · 整理 |
| --- | --- |
| ![WebUI 整理（深色）](docs/screenshots/web-workbench-dark.png) | ![WebUI 整理（浅色）](docs/screenshots/web-workbench-light.png) |

| 刮削任务与本地元数据库 | MDCx 设置 |
| --- | --- |
| ![WebUI 刮削](docs/screenshots/web-scrape-dark.png) | ![WebUI 设置](docs/screenshots/web-settings-dark.png) |

### 原生 PyQt5 桌面 GUI

| 整理预览（可应用 / 撤销） | 刮削与本地缓存 |
| --- | --- |
| ![GUI 整理](docs/screenshots/gui-workbench-dark.png) | ![GUI 刮削](docs/screenshots/gui-scrape-dark.png) |

| MDCx 设置 | 浅色主题 |
| --- | --- |
| ![GUI 设置](docs/screenshots/gui-settings-dark.png) | ![GUI 浅色整理](docs/screenshots/gui-workbench-light.png) |

更多截图：[WebUI 概览（浅色）](docs/screenshots/web-overview-light.png) · [WebUI 历史](docs/screenshots/web-history-dark.png) · [WebUI 规则](docs/screenshots/web-rules-dark.png) · [GUI 概览（浅色）](docs/screenshots/gui-overview-light.png) · [GUI 历史](docs/screenshots/gui-history-dark.png) · [GUI 规则](docs/screenshots/gui-rules-dark.png)

## 快速开始

核心（WebUI、CLI、整理、刮削桥接）要求 **Python 3.9+**，无第三方运行时依赖。桌面 GUI 额外需要 **PyQt5**。

### 方式 A：直接运行（无需安装）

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
- 两种界面共用同一个本地数据库。关闭桌面窗口不会丢失设置、历史或元数据缓存。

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

### 方式 B：pip 安装

```bash
python -m pip install -e .              # WebUI + CLI
python -m pip install -e ".[gui]"       # 同时安装 PyQt5 桌面依赖
javpurifier                             # WebUI
javpurifier gui                         # 原生桌面 GUI
```

`pyproject.toml` 的运行时依赖为空；`gui` 是唯一可选依赖组。

## MDCx 引擎接入

MDCx 是**可选**的外部元数据引擎。本项目不包含它的源码，也不需要把它的依赖装进本项目的 Python 环境；只需要本机有一个可用的 **MDCx 源码版**，并在「设置 → MDCx 集成」中告诉本应用它在哪里。

### 1. 安装 MDCx（在它自己的目录中）

> **重要：本应用的自动刮削需要源码版，不是 Release 的 exe。**
> `mdcx-new` 的 Release 安装包（`MDCx-*.exe`）是用 PyInstaller `-w main.py` 构建的纯图形界面程序，里面没有 `mdcx.cmd.crawl` 命令行入口，也没有 `mdcx/cmd/crawl.py` 源码文件。把 exe 所在目录填到「MDCx 源码目录」会被本应用识别为“exe 发行版”并提示无法用于自动刮削；这个 exe 仍可以单独运行，使用 MDCx 自己的完整界面。

维护分支要求见其仓库；当前源码的 `pyproject.toml` 要求 **Python >= 3.13.4**。一种典型的源码安装方式是：

```bash
git clone https://github.com/longyudev/mdcx-new.git D:\tools\mdcx-new
cd /d D:\tools\mdcx-new
uv sync
```

具体步骤、浏览器依赖与站点配置请以 [MDCx-New README](https://github.com/longyudev/mdcx-new) 为准。旧的 `sqzw-x/mdcx` 仓库已标注即将归档并指向 Amane；这里对接的是继续维护的 `longyudev/mdcx-new` 分支，两者都使用 GPLv3 及额外使用约束。

### 2. 在本应用中配置并检测

1. 打开 WebUI 或桌面 GUI 的「设置」→「MDCx 集成」。
2. 填写 **MDCx 源码根目录**（例如 `D:\tools\mdcx-new`）。该目录应直接包含 `mdcx\cmd\crawl.py` 与 `main.py`，不是 `mdcx\cmd\crawl.py` 本身，也不是 exe 所在目录。
3. Python 解释器可留空：应用会优先尝试该目录下的 `.venv`，再尝试当前 Python / 系统 Python。也可以直接指定 `D:\tools\mdcx-new\.venv\Scripts\python.exe`。
4. 填写站点（逗号分隔，例如 `airav_cc, javbus`）、可选代理、单站超时和重试次数。
5. 点击 **保存并检测**；看到「已就绪」后即可到「刮削」页使用。

PowerShell 下可以先确认目录填法是否正确：

```powershell
Test-Path "D:\tools\mdcx-new\mdcx\cmd\crawl.py"       # 应为 True
Test-Path "D:\tools\mdcx-new\.venv\Scripts\python.exe" # 执行 uv sync 后应为 True
```

MDCx 的抓取流程会通过 Patchright 启动本机 **Google Chrome**，因此还需要已安装 Chrome。应用会把 MDCx 子进程的临时目录固定到 `<应用数据目录>\mdcx-tmp`，也可以用环境变量 `JAVPURIFIER_MDCX_TMPDIR` 指定另一个可写目录；如果曾在任务中看到 `BrowserType.launch: EPERM ... mkdtemp`，更新到当前版本并在重启应用后重试即可。

命令行也可以检测：

```bash
python run.py mdcx-status
python run.py mdcx-status --json
```

### 3. 刮削并查看

- WebUI / GUI 的「刮削」页支持从当前整理预览中提取番号，也支持手动输入。
- 每批最多 30 个番号；任务在后台执行，界面显示进度、逐番号结果、失败原因，并可以取消。
- 每个番号最多使用 8 个站点；同一站点的结果会合并；失败的站点记录在 `failed_sites` 中，最终以成功站点的合并结果为准。
- 成功后写入本机 SQLite 的 `metadata_cache`，在「本地元数据库」和概览页可以直接查看；不会把这些元数据自动写成媒体目录里的 NFO / 海报，也不会根据元数据自动改名。
- NSFW 站点由 MDCx 按其配置访问；本应用不直接访问这些站点。

命令行刮削与缓存：

```bash
python run.py scrape SSIS-123 ABP-001 --site airav_cc --site javbus
python run.py scrape SSIS-123 --json
```

MDCx 的调用契约（子进程参数、JSON 字段、合并规则、错误与限制）见 [docs/MDCX.md](docs/MDCX.md)。

## 使用流程（文件名整理）

1. 点击 **选择文件夹**，在应用内目录浏览器里进入目标文件夹（也可以直接粘贴绝对路径）。
2. 等待预览生成。默认整理**当前目录下的文件**，可切换为「文件夹」或勾选「包含子文件夹」。
3. 检查每一行：
   - 高亮是新增 / 变化 / 被替换的部分；
   - 状态为「名称冲突 / 名称无效」的行不会被应用，需要修改冲突或手动改名；
   - 点击右侧铅笔可以手动修改目标名称，点击撤销箭头恢复推荐名称；
   - 用复选框取消不想处理的行。
4. 点击 **应用重命名（N）**，在确认弹窗里核对数量与提示后执行。
5. 结果弹窗会列出成功 / 失败 / 跳过的数量；需要时可以立即撤销本次重命名。
6. 所有批次都在「历史」页；只有最近一个仍生效的批次可以撤销，部分失败时在历史详情里列出。

WebUI 的键盘快捷键：`Ctrl/⌘+O` 选择文件夹、`Enter` 保存行内编辑、`Esc` 关闭弹窗、`Ctrl/⌘+Z` 撤销最近一批。

## 内置规则（摘要）

主视频文件（`.mp4 / .mkv / .avi / .wmv / .mov / .ts …`）会尽量规范成「番号 + 可选分集 + 可选 CD」；字幕、图片等附属文件会保留番号后的信息。

| 输入 | 输出 | 说明 |
| --- | --- | --- |
| `hhd800.com@SSIS00123 中文字幕.mp4` | `SSIS-123.mp4` | 去下载前缀、提取番号、主视频丢弃标题 |
| `ABP-00001 女优名 1080p.mp4` | `ABP-001.mp4` | 去多余前导零、数字补足三位 |
| `SSIS00123.chs.srt` | `SSIS-123.chs.srt` | 字幕保留语言后缀 |
| `SSIS00123.part2_001_002.mp4` | `SSIS-123.part2-cd1.mp4` | 保留分集与 CD 标记 |
| `T28-123 标题.mp4` | `T28-123.mp4` | 识别带数字的厂牌前缀 |
| `SSIS00123hhb.mp4` | `SSIS-123.mp4` | 移除 hhb 及之后的内容 |
| `My Video (2024) 1080p.mp4` | `My Video.mp4` | 无番号时清理括号与画质标签 |
| `FHD1080p.mp4` / `x264.mp4` | 保持不变 | 技术词不会被误认成番号 |

- **始终启用**：番号标准化、分集 / CD 标记保留、附属文件保护。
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
python run.py mdcx-status [--json]                     # 检测 MDCx 引擎
python run.py scrape SSIS-123 ABP-001 [--site SITE] [--json]   # 刮削并缓存元数据
python run.py --version
```

常用参数：`--scope files|folders`、`--recursive / --no-recursive`、`--json`；`scrape` 的 `--site` 可重复，默认读取设置中的站点。`apply` 只处理状态为可安全重命名的项目；冲突项会被跳过并报告，非交互模式必须加 `--yes`。

## 数据、隐私与安全边界

- **数据位置**：Windows 为 `%LOCALAPPDATA%\JAVCodePurifier\purifier.db`；macOS 为 `~/Library/Application Support/JAVCodePurifier/`；Linux 为 `$XDG_DATA_HOME/javpurifier/` 或 `~/.local/share/javpurifier/`。可用环境变量 `JAVPURIFIER_HOME` 覆盖。设置、规则、批次历史与元数据缓存都在这个 SQLite 文件里。
- **只读扫描 + 仅重命名**：不读取媒体内容、不删除文件、不主动改扩展名、不把文件移动到其他目录。
- **安全重命名**：拒绝覆盖已存在的目标；仅大小写差异的重命名经临时名完成；应用前按磁盘现状重新计算计划，不信任过期的预览。
- **本机服务**：只绑定回环地址；`/api/*` 需要随机会话令牌；校验 `Host` 防 DNS 重绑定；带 CSP、`X-Frame-Options: DENY`、`nosniff`、`no-referrer`；不提供 CORS。
- **出站网络**：WebUI / CLI 本身不访问外部站点；只有你主动发起刮削时，由外部 MDCx 子进程访问所配置的站点。代理设置会传给 MDCx，而不是由本应用发起请求。
- **明确不做**：自动写 NFO / 下载海报到媒体目录、按刮削结果自动重命名、删除 / 提权 / 解压、媒体播放。需要完整的 MDCx 媒体库工作流时，可以使用设置页的「启动 MDCx 桌面版」。

## 项目结构

```text
src/javpurifier/
├─ core/                 纯领域逻辑（无 I/O 副作用）
│  ├─ models.py          选项、自定义规则、计划行、批次模型
│  ├─ rules.py           文件名规则引擎与校验
│  ├─ scanner.py         文件 / 文件夹扫描、自然排序、跳过规则
│  └─ planner.py         计划生成、冲突检测、手动覆盖
├─ storage/store.py      SQLite：设置、规则、批次历史、metadata_cache（schema v2）
├─ operations.py         安全重命名、应用计划、撤销
├─ integrations/mdcx.py  MDCx 外部引擎桥接：探测、配置、搜索、启动
├─ services/scrape.py    后台刮削任务、状态、取消与缓存
├─ migrate.py            v1 数据导入
├─ paths.py              数据目录解析
├─ web/
│  ├─ server.py          本地 HTTP 服务与 JSON API
│  └─ static/            index.html、app.css、JS 模块、原版图标资产
├─ gui/
│  ├─ app.py             PyQt5 主窗口与六个页面
│  └─ theme.py           Crossbow 风格色板 / QSS / 字体加载
├─ __main__.py           CLI（serve / gui / plan / apply / undo / history / migrate / mdcx-status / scrape）
tests/                   单元、API、迁移、MDCx 桥接与假 MDCx 端到端测试（100 项）
tests/fixtures/fake_mdcx/ 测试与 GUI 冒烟使用的确定性假 MDCx 包
scripts/                 check_views.mjs（视图冒烟）与 check_gui.py（PyQt5 离屏冒烟 / 截图）
docs/                    架构、规则、迁移、MDCx、发布说明与截图
legacy/v1/               原始 v1 脚本（归档，不参与运行）
```

架构细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，MDCx 接口契约见 [docs/MDCX.md](docs/MDCX.md)。

## 开发与测试

标准库测试（不需要 PyQt5）：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

当前包含 **100 项**测试，覆盖规则幂等性与边界、冲突 / 重复 / 手动覆盖、大小写重命名、历史与后进先出撤销、HTTP 令牌 / Host / 路径穿越 / CSP、两种旧版历史导入，以及 MDCx 配置校验、假 MDCx 子进程、刮削任务、取消、元数据缓存和 API 流程。测试使用仓库中的确定性假 MDCx 包，不会访问真实站点。

前端纯视图冒烟（需要 Node.js 18+）：

```bash
node scripts/check_views.mjs
# 或（等价）：
npm run check:views
```

它会把 38 种视图状态渲染到 `.tmp/rendered/`，检查模板错误、转义与关键结构；`package.json` 只用于声明这些脚本的 ESM 类型，不含依赖，也不需要构建。这不是运行应用的前置条件。

可选的 PyQt5 离屏冒烟（需要 PyQt5；推荐使用系统 Python 3.12 等已安装 PyQt5 的环境）：

```bash
python scripts/check_gui.py
# 或指定一个临时工作目录，生成截图到该目录：
python scripts/check_gui.py --work .tmp/gui-smoke
```

脚本会创建一次性演示数据，使用假 MDCx 驱动真实刮削，并依次检查六个页面、深色 / 浅色主题、整理预览、应用重命名、历史撤销和设置保存；退出码非 0 表示失败。它不能替代真实站点刮削测试——MDCx 的实时结果取决于其自身、站点可达性、代理与登录状态。

## English

JAV Code Purifier × MDCx v3 is a local-first Japanese video product-code file organizer with optional MDCx metadata scraping. It ships two front ends over one backend: a zero-build web UI (`python run.py`) and an optional native PyQt5 desktop client (`python run.py gui`, requires PyQt5). The web/CLI core uses only the Python 3.9+ standard library. Renaming is preview-first, conflict-checked, recorded in SQLite and undoable in strict LIFO order.

MDCx is an optional external GPLv3 project ([longyudev/mdcx-new](https://github.com/longyudev/mdcx-new), a maintained fork of `sqzw-x/mdcx`) and is **not** bundled or linked: the app invokes its own command-line crawler as a subprocess, normalizes the returned JSON, and caches metadata locally by code. The Release `.exe` is a GUI-only PyInstaller build and cannot be used as the CLI bridge; configure a source checkout with a Python 3.13.4+ environment containing `mdcx/cmd/crawl.py`, and keep Google Chrome installed (MDCx starts it through Patchright when crawling). If you need the full MDCx media-library workflow, run MDCx itself; the app can also launch its desktop workbench from a source checkout. See [docs/MDCX.md](docs/MDCX.md) for the contract and licensing notes, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for design details, and [docs/RULES.md](docs/RULES.md) for renaming rules. Test suite: 100 standard-library tests plus an optional PyQt5 offscreen smoke script.

## License

本项目 [MIT](LICENSE) © 2024–2026 naomi032。

MDCx 是独立的 GPLv3 项目，并附有额外使用条款（仅学习 / 技术交流、禁止商业用途、请勿在公共社交平台宣传等，以其仓库为准）。本仓库不包含、不修改、不分发 MDCx 源码或二进制；MDCx 需要用户自行安装，并由其自身许可证约束使用。
