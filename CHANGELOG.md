# 更新日志

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本遵循语义化版本。

## [Unreleased]

### Changed

- MDCx 对接说明与安装提示切换到持续维护的 [longyudev/mdcx-new](https://github.com/longyudev/mdcx-new)（`sqzw-x/mdcx` 的维护分支）；源码自动探测优先寻找 `mdcx-new` / `references/mdcx-new`，同时保留对旧 `mdcx` 目录的兼容。
- 站点提示列表更新为 `mdcx-new` 的站点集合，并保留旧版站点；新增 `jable`、`javfree`、`madou`。
- Python 最低版本提示从 3.13 精确到 MDCx 要求的 3.13.4；设置占位提示改为源码根目录示例 `D:\tools\mdcx-new`。

### Fixed

- **浏览器启动失败 `BrowserType.launch: EPERM: operation not permitted, mkdtemp`**：MDCx 子进程默认使用应用数据目录下的 `mdcx-tmp` 作为 `TEMP` / `TMP` / `TMPDIR`，不再依赖可能受控制的 Windows 用户临时目录；如运行环境仍限制该目录，可用 `JAVPURIFIER_MDCX_TMPDIR` 指定一个可写目录，MDCx 的临时目录、浏览器临时文件与站点结果工作目录都会使用它（本次本机服务使用工作区 `.tools\mdcx-tmp`）。Patchright 启动本机 Chrome 的流程恢复正常。新增对应测试，测试数量增至 100 项。
- **Release exe 被当作源码目录时无法诊断**：`C:\Users\ADMIN\Downloads\mdcx` 这类只包含 `MDCx-*.exe` / `MDCx.config` / `config.json` / `userdata` 的目录，现在会返回 `available: false`、`exe_only: true`，并明确提示“exe 版不含 `mdcx/cmd/crawl.py`，不能用于自动刮削”，同时给出源码版安装步骤。之前只显示泛泛的“未找到 MDCx 目录”。
- 测试新增 exe-only 诊断、`mdcx-new` 自动探测与 MDCx 子进程临时目录用例。

详细说明见 [docs/MDCX.md](docs/MDCX.md)。

## [3.0.0] — 2027-01-01

把 JAV Code Purifier 从 Web/CLI 文件名整理器扩展为「整理 + 可选 MDCx 元数据刮削」的双界面工作台；WebUI 全面改为 Crossbow 风格，新增原生 PyQt5 桌面 GUI。版本号升至 `3.0.0`。

### Added

- **MDCx 外部引擎桥接** `integrations/mdcx.py`：`MdcxConfig` 校验；MDCx 目录与 Python 解释器自动探测；以 `python -m mdcx.cmd.crawl` 子进程逐站抓取；读取结果文件 JSON 并规范化为标题、原标题、简介、演员、导演、制作 / 发行、系列、发行日期、年份、时长、评分、标签、海报 / 缩略图 / 预告 URL、来源站点、失败站点与抓取时间等字段；多站合并（首个非空字段、tags 并集）；可启动 MDCx 自身桌面程序。
- **后台刮削服务** `services/scrape.py`：内存任务队列与进度；每批最多 30 个番号、每番号最多 8 个站点；协作式取消；每个成功结果按规范化番号写入本地 SQLite 元数据缓存；bridge 缓存与重置。
- **元数据缓存**：`Store` schema 升级到 v2，新增 `metadata_cache(code, payload, updated_at)`；读取时按更新时间倒序并附带 `cached_at`。
- **HTTP API**：`/api/mdcx/status`、`PATCH /api/mdcx/config`、`POST /api/mdcx/launch`、`POST /api/scrape`、`/api/scrape/jobs`、`/api/scrape/jobs/<id>`、取消端点、`/api/metadata`。`/api/bootstrap` 增加 `mdcx_config`。
- **CLI**：新增 `gui`、`mdcx-status [--json]` 与 `scrape CODES... [--site SITE]... [--json]`；`scrape` 将成功结果缓存到本地。
- **WebUI Crossbow 风格改版**：新的 `views.js` / `main.js` / `app.css`；顶部导航（概览 / 整理 / 刮削 / 历史 / 规则 / 设置）、引擎状态胶囊、圆角内容画布、底部状态栏；新增概览页（工作流、当前文件夹、MDCx 引擎、最近整理 / 刮削）、刮削页（引擎卡片、番号输入、从当前预览填入、任务进度、元数据缓存卡片）与设置页的 MDCx 集成卡片；保留整理、历史、规则、迁移与弹窗能力；支持深色 / 浅色 / 跟随系统。
- **原生 PyQt5 桌面 GUI** `gui/app.py` + `gui/theme.py`：与 Web 共用同一后端；六个页面（概览 / 整理 / 刮削 / 历史 / 规则 / 设置）；原生表格 / 进度条 / 复选框；MDCx 设置、启动 MDCx 桌面版、从预览填入番号、任务轮询、缓存查看、应用重命名、历史撤销与迁移；深 / 浅主题；Crossbow 风格 QSS 与色板。
- **原版图标**：从旧版 `FileRenamer.exe` 的 PE 资源中提取 256×256「AV · purifier」图标，放入 `web/static/assets/`，提供多尺寸 PNG、`icon.ico` 与 `original.ico`；用于 Web 顶栏 / 启动页 / favicon 与 PyQt 窗口图标。
- **启动保护**：新增 `assets/guard.js`，在模块加载前捕获并显示 JS / 资源错误；`index.html` 启动占位使用原版图标。
- **测试与冒烟**：新增 `tests/test_mdcx.py`、假 MDCx 包 `tests/fixtures/fake_mdcx/`、API 的 MDCx 流程测试；视图冒烟扩展到 38 种状态；新增 `scripts/check_gui.py`（可选 PyQt5 离屏端到端冒烟与截图）。
- **CI**：新增 Node 22 / 24 的视图冒烟任务，并在 wheel 冒烟中确认原版图标与 `guard.js` 已随包分发。
- **文档**：重写 `README.md`；新增 `docs/MDCX.md`；更新 `docs/ARCHITECTURE.md`、截图与版本说明。

### Changed

- 版本从 `2.0.0` 升至 `3.0.0`；`pyproject.toml` 描述更新，新增可选依赖组 `gui = ["PyQt5>=5.15"]`；核心运行时依赖仍为空。
- Web 视觉语言由暖纸色 / 柿子橙改为 Crossbow 启发的 chrome + 圆角画布 + 扁平描边面板 + 长春花蓝强调色；默认路由改为概览。
- Web 设置页的 MDCx 表单改为稳定的 6 列网格布局；刮削页标题区只保留「引擎设置」入口，避免操作重复。
- 测试数量由 v2 的 79 项增至 **96 项标准库测试**（另加可选视图与 GUI 冒烟）。

### Fixed

- Windows 下 `tempfile.mkdtemp` 创建的目录带有限制性 ACL，导致 MDCx 子进程无法写入结果 JSON；桥接改用受控父目录下的普通 `mkdir`，并清理 `scrape-tmp` 结构。
- CLI `scrape` 将结果缓存到输入番号的规范化形式（例如 `ssis-123` → `SSIS-123`），避免同一番号产生大小写不同的缓存键。
- GUI 在关闭窗口时可能销毁仍在运行的后台 `QThread`；现在 worker 同时由模块级活动集合持有，`main()` 在事件循环退出后等待其结束。
- GUI 的 `MainWindow` 初始化中不存在的 `plan.counts` 属性访问、错误的规则标签导入、状态胶囊被拉满顶栏、设置网格列错位与非通用装饰符号等问题。
- 视图模板中无用的旧侧栏 / hero 样式与状态类已清理；MDCx 状态标签与刮削任务行拥有明确的加载 / 成功 / 失败样式。

### Security / License

- 本项目的 Web / CLI 核心仍不直接访问外部站点；只有用户主动发起刮削时，外部 MDCx 子进程才会访问所配置站点。刮削结果只进入本应用 SQLite 缓存，不写媒体目录、不改名、不自动生成 NFO / 下载图片。
- MDCx 是 GPLv3（并有额外条款）的独立项目，不随本仓库分发、不被 vendoring / import / 链接；仅由用户自行安装后通过命令行子进程调用。详见 [docs/MDCX.md](docs/MDCX.md)。
- 新增 GUI 时保持本机信任边界：GUI 不打开监听端口；Web 服务仍只绑定回环地址、校验 Host、`/api/*` 需要会话令牌。

### Compatibility

- 核心仍要求 Python 3.9+（仅标准库）；桌面 GUI 需要 PyQt5 与一个装有它的 Python 解释器，安装在可选依赖组 `[gui]`。
- SQLite schema v2 自动为旧数据库添加 `metadata_cache` 表；不修改既有 v1/v2 历史或规则数据。
- 真实站点刮削取决于 MDCx 上游（当前 `pyproject.toml` 要求 Python >= 3.13.4）、站点可达性与代理；实时站点抓取未在本仓库的自动化测试中验证，测试使用确定性假 MDCx 包。MDCx 上游 README 已标注仓库即将归档并指向 Amane。
- API 与 CLI 的旧有命令保持兼容；新增 `gui`、`mdcx-status`、`scrape` 三个命令。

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

[3.0.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.0.0
[2.0.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v2.0.0
