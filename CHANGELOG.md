# 更新日志

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本遵循语义化版本。

## [3.1.1] — 2027-01-01

### Added

- **Windows 可执行文件**：发布 Windows x64 便携版 zip（`JAV-Code-Purifier-3.1.1-win64-portable.zip`、`JAV-Code-Purifier-Web-3.1.1-win64-portable.zip`）与单文件 exe（`JAV-Code-Purifier-3.1.1-win64.exe`、`JAV-Code-Purifier-Web-3.1.1-win64.exe`），并附 `SHA256SUMS.txt`。使用者无需安装 Python 或 PyQt5；临时目录受限的机器可直接使用便携版。
- 新增可复现的打包脚本 `scripts/build_exe.py`（支持 `--target` 与 `--format portable|onefile`）与 PyInstaller 入口 `packaging/windows/gui_entry.py`、`packaging/windows/web_entry.py`；可执行文件内置原版图标、版本资源与 Web 静态资源。

### Fixed

- **递归扫描没有过滤系统文件名**：`Thumbs.db`、`desktop.ini` 等已知系统文件只在非递归扫描中被跳过，递归扫描会把它们当作普通项目加入预览（在没有 Windows 隐藏 / 系统属性的平台或属性被移除时尤其明显）。现在递归扫描同样跳过这些文件名，并新增对应测试。
- **CI 在 Ubuntu 26.04 上缺少 Python 3.9**：GitHub 的 `ubuntu-latest` 已切到 26.04，而 `actions/python-versions` 没有该系统的 3.9 构建。Linux 任务固定到 `ubuntu-24.04`，保留完整的 Python 3.9 / 3.12 / 3.13 测试矩阵。
- CI 的 Actions 升级到 Node 24 版本：`actions/checkout@v5`、`actions/setup-python@v6`、`actions/setup-node@v5`，消除 Node 20 弃用警告。
- 标准库测试增至 **84 项**；其余行为与 3.1.0 相同。

## [3.1.0] — 2027-01-01

回归专注：**完整移除 MDCx 集成，把重命名模块打磨到可以发布**。WebUI 与 PyQt5 桌面 GUI 都保留，并共用同一个 SQLite 数据库和规则引擎；版本号升至 `3.1.0`。

### Added

- **FC2-PPV 番号识别**：`FC2-PPV-1234567`、`fc2ppv1234567`、`FC2-1234567`、`FC2 PPV 1234567` 等写法统一为 `FC2-PPV-1234567`；数字保留 3–9 位、不补零不截断，优先于通用番号模式。补充了字幕、文件夹、幂等与规则文档。
- **Windows 隐藏 / 系统项目跳过**：扫描器读取 `st_file_attributes`，忽略带隐藏或系统属性的文件与文件夹（含递归子目录），避免把系统缩略图缓存等误当成整理对象。
- **重置手动修改**：WebUI 整理工具栏在存在覆盖时显示「重置手动修改（N）」；PyQt5 GUI 新增同名按钮，并补齐「全选可重命名」「取消选择」两个只作用于当前可见行的批量操作。
- **纯重命名界面**：WebUI 与 GUI 的导航回归五个页面（概览 / 整理 / 历史 / 规则 / 设置）；概览页改为「原文件 → 番号净化 → 冲突检查 → 安全重命名」工作流，顶部显示「本地模式」，设置页只保留外观、数据与迁移、关于。
- **撤销后的预览同步**：从历史页或概览页撤销当前文件夹的批次后，整理页预览会立即更新，不再显示撤销前的旧名称（真实浏览器端到端验证）。
- **真实浏览器端到端验证**：使用本机 Chrome 验证 WebUI 的导航、预览、FC2 目标、手动修改与全局重置、应用重命名、历史撤销、撤销后预览刷新、规则 / 设置页与浅色主题；截图已按纯重命名界面重拍。

### Changed

- **WebUI**：删除刮削页、MDCx 配置卡片、引擎状态、元数据列表与任务轮询；概览、顶部栏、页脚与设置文案都改为本地重命名工具；底部版本显示 `3.1.0`。
- **PyQt5 GUI**：删除刮削页、MDCx 设置卡片、后台探测 worker / QThread 与相关导入；启动更简单，设置页只保留主题、数据、迁移与关于。
- **版本与打包**：`3.1.0` 同步到 `__init__.py`、`pyproject.toml`、`package.json` 与前端冒烟；描述与启动器注释不再提及 MDCx。
- **文档与截图**：重写 `README.md` 与 `docs/ARCHITECTURE.md`，更新 `docs/RULES.md`、`docs/MIGRATION.md`；删除 `docs/MDCX.md` 与过时的刮削截图，替换为当前 WebUI / GUI 截图。
- **测试**：标准库测试由 v3.0 的 96 项增至 **83 项**（移除 MDCx 相关测试并新增 FC2、隐藏 / 系统属性、旧库清理与接口移除用例）；视图冒烟为 33 种状态；PyQt5 离屏冒烟覆盖五个页面、批量选择 / 重置、主题、应用与撤销。

### Removed

- `src/javpurifier/integrations/`（MDCx 桥接）、`src/javpurifier/services/`（刮削任务队列）及其测试、假 MDCx fixture 与 `docs/MDCX.md`。
- CLI 子命令 `mdcx-status`、`scrape` 及 `MdcxError` 处理。
- HTTP 路由 `/api/mdcx/status`、`PATCH /api/mdcx/config`、`POST /api/mdcx/launch`、`/api/scrape*`、`/api/metadata`；`/api/bootstrap` 不再返回 `mdcx_config`。
- SQLite 的 `metadata_cache` 表与 `Store` 元数据读写方法；设置键 `mdcx`。
- WebUI 与 GUI 的刮削页、MDCx 设置、引擎检测、元数据缓存展示与外部引擎启动。
- 所有出站网络用途；应用不再是“默认不联网、刮削时例外”，而是**完全不发起出站请求**。

### Fixed

- 从历史页撤销批次后切回整理页显示过期预览的问题（`doUndo()` 现在无论当前路由都会用撤销响应中的新计划更新缓存）。
- WebUI/GUI 中文案、版本号与页面标题仍残留 v3.0 产品名的问题。
- 旧数据库升级：打开 v3.0 数据库时自动删除 `metadata_cache` 表与 `mdcx` 设置键，历史、规则、开关与上次文件夹保持不变。

### Compatibility

- 核心仍要求 **Python 3.9+**（仅标准库）；桌面 GUI 需要可选依赖 `[gui]`（PyQt5）。
- 仓库中不再保留 MDCx 的代码、资源或测试；v3.0 的历史数据库会被安全清理，无需手动操作。
- 保留 v3.0 引入的 Crossbow 风格 WebUI、原生 PyQt5 GUI、原版图标、启动保护与 CI 视图 / 打包检查；许可证仍为 MIT。

## [3.0.0] — 2027-01-01

一次扩展尝试：引入 Crossbow 风格 WebUI、原生 PyQt5 桌面 GUI、原版图标与可选的 MDCx 元数据刮削，版本号升至 `3.0.0`。其中外部引擎集成已在 v3.1.0 中**完整移除**，相关代码、文档与测试不再随仓库发布；Crossbow 界面、桌面 GUI 与安全重命名核心保留并继续演进。v3.0 的历史细节可由 Git 历史查看。

## [2.0.0] — 2027-01-01

彻底重构版本：领域逻辑、存储、操作、Web/CLI、界面全部重写，v1 源码归档到 `legacy/v1/`。

### Added

- 纯函数规则引擎 `core/rules.py`：统一的番号规范化；主视频只留「番号 + 分集 + CD」；附属文件保留 `.chs` 等尾部；支持 `T28` 类型前缀；4–5 位数字不再被截断；文件名幂等（规范名重复应用不变）。
- 只读扫描器 `core/scanner.py`：自然排序、跳过隐藏 / 系统 / 未完成下载文件；文件模式可选递归（上限 5000 项）；文件夹模式只处理当前目录。
- 计划器 `core/planner.py`：检测目标已存在、批内重名、非法 / 系统保留名；大小写不敏感比较；仅大小写改名标记；支持逐行手动覆盖与恢复推荐名称。
- SQLite 存储 `storage/store.py`：设置、自定义规则、批次历史与逐条条目；事务与连接生命周期管理。
- 安全操作层 `operations.py`：应用前按磁盘现状重算计划；不覆盖目标的移动；大小写改名经临时名；严格后进先出的整批撤销；部分撤销状态。
- 本地 Web 应用：零构建 SPA（整理 / 历史 / 规则与试算 / 设置）、应用内目录浏览器、浅色 / 深色 / 跟随系统主题、响应式布局、键盘快捷键、逐字差异高亮、结果弹窗。
- CLI：`serve`（默认）、`plan`、`apply`（`--yes` 支持非交互）、`undo`、`history`、`migrate`，均支持 `--json`。
- 旧版数据迁移：导入 `config.ini`、`state.json`、`custom_rules.json` 和两种格式的 `history.json`；旧历史作为不可撤销的存档批次；重复导入防护。
- 工程化：`pyproject.toml`、`run.py` / `run.cmd` / `run.sh` 零安装启动器、MIT `LICENSE`、`.gitignore`、`.gitattributes`、GitHub Actions CI（Ubuntu / Windows × Python 3.9 / 3.12 / 3.13，以及 wheel 构建冒烟代理）。
- 文档：重写 `README.md`；新增 `docs/ARCHITECTURE.md`、`docs/RULES.md`、`docs/MIGRATION.md` 与界面截图。
- 测试：79 项标准库 `unittest`，覆盖规则、计划、历史 / 撤销、HTTP API 安全、迁移，以及路径规范化、虚拟卷重试与 `serve --folder` 默认目录。

### Changed

- `remove_hhb`：不区分大小写，从 `hhb` 起到结尾移除；紧贴番号也能生效。
- `retain_digits` 语义映射为 `pad_digits`：补零到三位而不截断；关闭时不补零。
- CD 标记规范为 `-cdN`（旧规则前为无分隔符的 `…cdN`）；分集规范为 `.partN`。
- 主视频有番号时保留分集与 CD，附属文件额外保留语言等尾部信息。
- 无番号名称不再强行套用“替换 00”等旧规则，只做括号与画质标签清理。
- 设置、历史、规则写入系统用户数据目录；可用 `JAVPURIFIER_HOME` 覆盖；不再读写当前工作目录的 `config.ini` 等文件。
- 下载前缀清理支持多个 `xxx@` 前缀；即使关闭清理，域名式假番号也会被跳过以找到真正的番号。
- 自定义规则统一为有序列表（`prefix` / `suffix` / `replace`）；前缀 / 后缀具备幂等保护；自动去重。

### Removed

- 主程序与 beta 两套互相矛盾的规则实现。
- beta 中未实现的按钮（解压、删除小视频、删除非视频文件）与提权删除逻辑。
- 永久删除文件 / 文件夹、Windows 提权操作、媒体预览、外部网站抓取等非重命名核心功能。
- 当前工作目录下的 `config.ini` / `state.json` / `history.json` / `custom_rules.json` 自动读写。
- `requirements.txt` 引用（实际不存在）与 README 中失效的图片链接。

### Fixed

- 名称冲突、批内重名与非法名称在应用前即可见；不再静默失败或互相覆盖。
- 撤销不再依赖“当前选中文件夹”，历史记录目录、时间与批次；跨批次严格后进先出。
- 大小写只有差异的重命名在 Windows / macOS 上可靠完成。
- **CloudDrive / 115 网盘等虚拟卷报 `WinError 1005`**：不再对用户路径调用 `Path.resolve()`（CloudDrive 可正常列目录，但 `resolve()` 会报“此卷不包含可识别的文件系统”）；目录浏览、扫描计划、文件夹选择器与“打开文件夹”均改用词法规范化 `normalize_path()`，并对暂时未就绪的卷自动重试最多 3 次；仍不可用时返回包含处理建议的中文提示，而不是原始异常或 500。
- 新增 `serve --folder "L:\115\集散"`：设置并记住默认整理的文件夹（下次启动自动打开），无效目录不会覆盖已有默认值。
- `FHD1080p`、`x264`、`MP4`、`S01E01` 等技术词不会被误识别成番号。
- 旧规则的 `\d{1,4}` 截断导致 4 位数字丢失、多个番号被合并为同一个目标的问题。
- Windows 上 SQLite 连接未关闭导致 WAL 文件占用与临时目录清理失败的问题（连接现在用完即关）。
- 启动时根元素停留在 `.boot` 居中网格导致主界面被压缩居中的问题（浏览器实测发现并修复）。

### Security

- 本地服务仅绑定回环地址；校验 `Host` 防 DNS 重绑定；`/api/*` 需要随机会话令牌（从注入的 HTML `<meta>` 读取，不通过独立可被跨站引用的脚本 URL 暴露）。
- 响应带 CSP、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`；不提供 CORS。
- 静态文件严格限制在包内 `static/`；请求体上限 4 MB；路径只允许单个路径段并拒绝 `..`、绝对路径、反斜杠与 NUL。
- UI 对所有文件名 / 路径统一做 HTML 转义；不加载任何外部资源。

### Deprecated / Archived

- `legacy/v1/JAV-code-Purifier.py`、`JAV-code-Purifier_beta.py`、`Navigater.py`、`rename_rules.py` 与旧 README 仅作历史参考，不再参与运行与测试。

### Compatibility

- 运行要求：Python 3.9+，仅标准库（无需 tkinter / 第三方包 / Node 构建）。
- 数据格式：v2 使用独立 SQLite 数据库；v1 的 JSON 文件只在显式迁移时被读取，不会被修改。
- 旧版历史不可撤销；行为差异见 [docs/MIGRATION.md](docs/MIGRATION.md)。

[3.1.1]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.1.1
[3.1.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.1.0
[3.0.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.0.0
[2.0.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v2.0.0
