# 更新日志

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本遵循语义化版本。

## [3.3.1] — 2027-01-02

### Fixed

- **首次同步计划在大库上长时间卡住**：旧实现会为每个已存在的目标元数据文件同时读取源端和目标端并计算 SHA-256；当源在 CloudDrive、目标已有大型 `.strm` 库时，点击「预览并同步」会数分钟不返回，并一直占住同步锁。现在普通元数据使用「大小 + mtime」快速比较：目标大小一致且 mtime 不早于源时视为未变化，否则计划更新；`.strm` 仍逐字节比对。已有目标库不再因首次预览被整库读取或强制重写，源文件更新后仍会正常复制。
- **只读预览阻塞状态接口**：`SyncService.plan()` 扫描期间不再持有写操作锁，`/api/sync/state` 与后台 watcher 可继续响应；真正执行同步时仍重新生成计划并在锁内串行应用。
- **同大小更新漏检**：新增测试验证源元数据文件大小不变但 mtime 更新时会被识别为更新并复制到目标。

### Changed

- **发布版本升至 3.3.1**：重新构建 Windows 桌面 GUI / WebUI / CLI 资源与 `linux/amd64`、`linux/arm64` Docker 镜像，发布 `ghcr.io/naomi032/jav-code-purifier:3.3.1` 与 `:latest`。

### Tests

- 标准库测试增至 **135 项**：新增同大小元数据按更新 mtime 检测的同步测试，以及只读计划扫描期间状态读取不被阻塞的并发测试。
- 视图冒烟保持 **56 种**状态。

## [3.3.0] — 2027-01-02

### Added

- **Windows 发布资源**：构建并发布 v3.3.0 的桌面 GUI 便携版 zip、WebUI / CLI 便携版 zip、两个单文件 exe 与 `SHA256SUMS.txt`；打包脚本写入 `3.3.0` 文件版本资源。
- **Docker 镜像与 Compose**：新增 `Dockerfile`、`docker-compose.yml`、`.env.example`、`docs/DOCKER.md` 与 GHCR 工作流；镜像包含 WebUI、CLI 与后台同步监视器，支持 `linux/amd64` / `linux/arm64`，不含 PyQt5 桌面 GUI。Compose 把源 / 目标根目录挂载到与宿主机相同的绝对路径，使生成的 `.strm` 仍可被 NAS 播放器直接打开；数据库持久化在 `/config`，支持 `PUID` / `PGID` 降权运行。
- **显式远程监听与 Host 白名单**：`serve` 新增 `--host`、`--allow-host`（以及 `JAVPURIFIER_HOST`、`JAVPURIFIER_ALLOWED_HOSTS`）。默认仍只听 `127.0.0.1`；Docker 通过 `--host 0.0.0.0` 显式监听，远程模式下自动接受 IP 字面量形式访问（如 NAS 局域网 IP），自定义域名需精确加入白名单，任意未列出的 Host 仍返回 `403 bad_host`。首页令牌不是用户登录认证，公网部署必须自行加 VPN 或带认证的反向代理。
- **MDCx 源目录 → `.strm` 目标镜像同步**：新增 `sync/` 引擎与 WebUI「同步」页。按源根 → 目标根的相对路径镜像目录结构，NFO、海报、封面、字幕及其他普通文件原样复制；视频不复制，而是生成同名 `.strm` 文件，内容为最新源视频的绝对路径（UTF-8，一行）。
- **手动与自动触发**：支持「预览并同步」、手动执行、`sync notify` 完成信号和后台 `SyncWatcher`。自动模式在源文件树变化后等待每个映射配置的稳定窗口（默认 20 秒，可调），期间任何新写入或改名都会重新计时；首次使用必须先手动成功同步一次建立基线，**仅首次观察到映射时永不自动清理目标**。服务重启后会对比上次成功哈希，自动补偿停机期间已完成的变化。
- **清理与回收站**：目标中不存在于源快照的文件、文件夹、旧 `.strm` 和类型冲突项不会直接删除，而是移动到目标根下的 `.purifier-sync-trash/<UTC时间-随机>/trash/原相对路径`；默认保留 30 天后自动清理旧批次。改名表现为新路径原子写入 + 旧路径进回收站，避免残留与死链。
- **误操作保护**：源 / 目标必须是已存在目录且不能相同或互相包含；目标根缺失时不会自动创建（防止在未挂载路径上写入）；目标中的符号链接 / 联接不跟随，位于期望路径或被期望路径经过时先整体移入回收站；空源且目标非空时自动同步跳过并标记 `blocked`，必须人工带 `--confirm-empty-source` 强制；源视频与同名元数据映射冲突（如 `A.mp4` + `A.mkv`）直接拒绝并报告。
- **MDCx 行为识别策略**：不依赖特定版本的中文日志或进程名，而是以源目录文件树（路径、大小、mtime）的稳定快照判断 MDCx 写入是否结束；忽略 `.tmp/.part/.crdownload` 等未完成文件、隐藏条目与系统文件名。外部调度器也可在 MDCx 退出后调用 `POST /api/sync/notify` 或 `javpurifier sync notify <id>` 精确触发。
- **API / CLI**：新增 `/api/sync/state`、映射 CRUD、`/plan`、`/run`、`/notify`；CLI 新增 `sync list / add / set / preview / run / notify / remove`，支持 `--json` 与稳定窗口配置。
- **WebUI 同步页**：新增路径映射表单、浏览文件夹、映射状态、自动 / 启用开关、稳定等待编辑、只读计划弹窗、写入 / 回收明细、空源强制确认、最近运行记录与后台监视器状态；导航增至 7 项。

### Changed

- **数据库 schema v5**：新增 `sync_mappings` 与 `sync_runs`，保存源 / 目标根、自动与启用开关、稳定窗口、状态、上次成功源哈希、最近检查 / 同步 / 错误和运行历史；旧数据库打开时原地新增表，原有设置、规则、历史与演员归类数据不变。
- **服务器生命周期**：`create_server(..., watch_sync=True)` 默认启动守护式同步监视器，`server_close()` 时停止；可用 `JAVPURIFIER_SYNC_POLL_SECONDS` 调整后台轮询间隔（默认 5 秒）。
- **安全性边界说明**：本功能只在源目录读取、只在目标映射根内写入；不会修改 MDCx 的配置、日志或数据库，也不调用或嵌入 MDCx 代码。

### Tests

- 标准库测试增至 **133 项**：新增 `tests/test_sync.py`（镜像、`.strm` 内容、改名 / 删除 / 类型冲突、空源保护、临时文件忽略、冲突目标、陈旧计划、回收站保留、停用映射、基线、稳定窗口重置、重启补偿、自动空源阻止）与 `tests/test_sync_api.py`（配置 CRUD、预览 / 执行、手动清理、强制空源、完成信号、校验与错误状态）；`test_api.py` 增加默认回环拒绝远程 IP Host、显式远程监听接受 IP 字面量但拒绝任意域名、显式 Host 白名单归一化三类测试。
- 视图冒烟增至 **56 种**状态，新增同步空态、基线、运行中 / 错误、计划弹窗、空源阻止与删除确认。
- 在本地 Chrome + 真实后台服务验证：添加映射、预览计划、手动建立基线、添加源文件后由后台监视器在稳定窗口后自动同步到 `.strm` 目标，页面无应用错误。

## [3.2.0] — 2027-01-02

### Added

- **Windows 发布资源**：构建并发布 v3.2.0 的桌面 GUI 便携版 zip、WebUI / CLI 便携版 zip、两个单文件 exe 与 `SHA256SUMS.txt`；打包脚本会写入 `3.2.0` 文件版本资源。
- **演员归类（原 Navigater / scratch）**：将 v1 的 `Navigater.py` 归类流程重写进 `scratch/` 模块，并新增 WebUI「演员」页。识别不再依赖番号 / 演员 / 标题的固定位置，而是在完整文件夹名中搜索演员别名；支持 NFKC、大小写、片假名 / 平假名、常见异体字、空格 / 长音符号折叠以及有界近似匹配。
- **可维护的演员词典**：从现有 `大类 / 演员` 布局自动学习，支持在 UI / API / CLI 添加与移除别名，内置一组常见别名种子（如 `大槻ひびき ↔ 大槻响`）。别名解析到已有档案时复用其目录名，避免重复演员文件夹。
- **首次归类与新大类**：高置信但未归类的演员提示选择大类；作品难以归类时可直接填写新大类，确认弹窗明确显示目标路径与「将新建大类」。成功后记住演员大类；同一演员被要求归入另一个大类时返回 409，避免分裂。
- **MDCx 两种目录布局**：除 `待归类目录 / 作品 / 视频`，也支持 `待归类目录 / 演员名 / 作品 / 视频`。演员目录名作为结构线索：已有档案时使用档案显示名，命中内置别名但尚无档案时保留源演员目录的字面拼写，未知演员名在作品名没有精确匹配时作为中等置信候选提交确认；若作品名中有另一个精确命中的演员仍会参与并列判断。只扫描两层，不会把同一作品内的子目录重复当作作品。
- **安全移动与逐条撤销**：每次只移动一个完整作品文件夹到 `素材库 / 大类 / 演员 / 原作品文件夹`；只允许待归类目录直属或「演员目录 / 作品」两级的叶子作品文件夹，仅同卷 rename、绝不覆盖、失败回滚日志。`scratch_moves` 的每条记录都可独立撤销，首次归类的撤销会回退隐式学习到的大类与空目录。
- **WebUI 本地预览 / 播放（Pornhub 式悬停）**：海报悬停 420ms 后开始静音预览，从视频约 22%–50% 处选取确定性起点（同一作品 / 视频固定），循环播放约 8 秒片段并显示片段进度条；不足 10 秒的短片直接整段循环。预览浮层展开后可把鼠标移入其中继续观看，移出「海报 + 预览浮层」、打开弹窗或重渲染时取消定时器、暂停并释放所有悬停视频源。点击海报或播放打开弹窗，视频支持 Range 拖动。视频使用 `/media/<签名票据>` 读取，6 小时过期，不暴露任意目录读取。
- **工作时 NSFW 模糊**：`nsfw_blur` 默认开启，海报与播放器默认覆盖模糊层并拦截点击；悬停不会自动揭晓，可逐项显示 / 隐藏、「暂时显示全部」（90 秒自动重新模糊）或在离开页面时清除。播放器在揭晓前不渲染视频 `src`，避免模糊状态下提前下载 / 播放。
- **CLI `scratch` 子命令**：`scan`（可首次传入 `--library` / `--inbox`）、`move`（`--yes`）、`undo --move`、`alias`；同时保留 Web 与 CLI 的 JSON 输出。

### Changed

- **整理历史逐条撤销**：`undo_batch(store, batch_id, entry_ids)`、`POST /api/history/<id>/undo` 的 `entry_ids` 与 CLI `undo --entry` 支持只回退最新未撤销批次里的单条或指定条目；批次显示为 `partially_undone` 并可继续撤销剩余项。整批 LIFO 约束、原名称占用不覆盖与失败报告保持不变。
- **数据库 schema v4**：新增 `scratch_actors`、`scratch_aliases`、`scratch_categories`、`scratch_moves`；旧 MDCx 缓存清理与迁移逻辑保持兼容。原重命名历史表结构未变。
- **历史页**：最新未撤销批次的每个已应用条目新增「仅撤销这一条」按钮与确认弹窗；批次仍保留「撤销此批次」。
- **文档**：新增 `docs/SCRATCH.md`；README、架构说明与测试计数同步更新；此前“Navigater 未合并 / 不提供媒体播放”的说明已更新为当前范围（WebUI 整合，PyQt5 GUI 尚未新增该页）。

### Fixed

- **v1 固定位置演员提取的局限**：新识别器不假设字段顺序，并覆盖 `大槻响` 与 `大槻ひびき` 这类中日文表记差异，显著降低 MDCx 字段颠倒时的漏识。
- **媒体预览的安全边界**：媒体接口不沿用普通 API 的查询参数令牌，而是短时签名绑定确切路径；Range 响应支持单范围读取，非法 / 过期票据返回 403。

### Tests

- 标准库测试增至 **112 项**：新增 `tests/test_scratch.py` 与 `tests/test_scratch_api.py`，并在 `tests/test_history.py` 增加逐条撤销、部分撤销后继续撤销、单条冲突隔离与跨批次阻断用例；`test_scratch.py` 额外覆盖演员目录两级布局、源演员目录字面名保留、未知演员目录提示、深层目录跳过与同级重复扫描防护。
- 视图冒烟增至 **48 种**状态，新增演员归类页、模糊 / 揭晓、确认归类、海报 / 播放器、移动撤销与逐条撤销弹窗。
- 在本地 Chrome 中以真实演示目录验证：目录设置与扫描、混淆顺序与别名识别、两级 `演员名 / 作品 / 视频` 布局、模糊 / 揭晓、海报弹窗、14 秒有效 WebM 的 420ms 延迟悬停、从片中起点播放、8 秒片段循环、进度条更新、移出释放视频源、弹窗播放、确认归类弹窗与浅色主题；控制台无应用错误。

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

[3.3.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.3.0
[3.3.1]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.3.1
[3.2.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.2.0
[3.1.1]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.1.1
[3.1.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.1.0
[3.0.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v3.0.0
[2.0.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v2.0.0
