# MDCx 集成说明

本文说明 Code Purifier × MDCx 如何接入外部 MDCx 引擎、调用了什么、返回什么、数据存在哪里，以及哪些事情**不在**这个集成的范围内。

## 1. 定位与许可证边界

- 本项目（JAV Code Purifier）使用 **MIT** 许可。
- [MDCx-New](https://github.com/longyudev/mdcx-new) 是独立项目，采用 **GPLv3 以及额外条款**（它基于 `sqzw-x/mdcx`，当前持续维护）。其 README 列出的额外条款包括仅供学习与技术交流、禁止商业用途、请勿在公共社交平台宣传、遵守当地法律法规、使用后果由使用者承担等；具体以其仓库的最新 `README.md` / `LICENSE` 为准。
- 因此本项目**不复制、不修改、不 vendoring、不 import、不链接** MDCx 源码，也不分发它的二进制或依赖。所有 MDCx 功能都通过用户自行安装的外部程序完成：本应用以子进程方式调用它的命令行，读取它写出的 JSON。两者在进程、依赖环境与许可证上相互独立。
- 旧上游 `sqzw-x/mdcx` 的 README 已标注即将归档并指向 Amane；这里对接的是继续维护的 `longyudev/mdcx-new` 分支。其命令行接口若有变化，或站点不可用，仍可能影响实时刮削。**不要**把本项目当作 MDCx 的替代品或再分发渠道。
- 只有用户明确发起刮削时，MDCx 子进程才会访问其配置的来源站点。Web/CLI 核心自身不发起这些网络请求。

> 测试/CI 中使用的 `tests/fixtures/fake_mdcx/` 是仅供测试的确定性假包，不是 MDCx 的源码或可用的刮削引擎。它不访问网络、不包含任何真实抓取逻辑。

## 2. 安装与配置 MDCx

### 2.1 外部安装

**本应用的自动刮削需要源码版，不是 Release 的 exe。** MDCx 需要自己的 Python 环境；当前 `longyudev/mdcx-new` 的 `pyproject.toml` 要求 **Python >= 3.13.4**。请先阅读其仓库中的安装说明。典型的源码方式：

```bash
git clone https://github.com/longyudev/mdcx-new.git D:\tools\mdcx-new
cd /d D:\tools\mdcx-new
uv sync
```

- 本应用需要**源码根目录**中存在 `mdcx/cmd/crawl.py` 与 `main.py`，并且可用环境能 `import mdcx.cmd.crawl` 且暴露 `app`。设置里应填写包含 `main.py` 和 `mdcx/` 子目录的那个根目录（例如 `D:\tools\mdcx-new`），不是 `mdcx/cmd/crawl.py` 文件本身，也不是它的父目录。
- “启动 MDCx 桌面版”使用源码根目录中的 `main.py` 与该 Python 环境。
- MDCx 的 crawl 流程会通过 Patchright 启动本机 Google Chrome（`channel="chrome"`）。因此需要安装 Chrome；本应用会把 MDCx 子进程的 `TEMP` / `TMP` / `TMPDIR` 指到应用数据目录下的 `mdcx-tmp`，避免 Windows 用户临时目录受控、ACL 或沙箱限制导致的 `BrowserType.launch: EPERM: operation not permitted, mkdtemp`。如果运行环境连应用数据目录也限制创建临时目录，可设置环境变量 `JAVPURIFIER_MDCX_TMPDIR` 指向一个普通可写目录（例如工作区的 `.tools\mdcx-tmp`）；该变量优先于默认目录，MDCx 的 `scrape-tmp/job-*` 结果工作目录也会落在这个覆盖目录下。
- MDCx 自己的配置、站点凭据、下载目录与浏览器缓存保留在 MDCx 的目录 / 用户配置中；本应用不读取也不修改这些文件，只保存“MDCx 目录、Python、站点列表、代理、超时、重试”这些桥接设置。

#### 为什么 Release 的 exe 不行

`mdcx-new` 的 Windows Release 是 PyInstaller 以 `-w main.py` 打包的窗口程序，入口只有 `main.py` 的 Qt 界面。它不包含可直接执行的 `mdcx.cmd.crawl` 命令行入口，也不带可供本应用使用的 `mdcx/cmd/crawl.py` 源码树。因此：

- **不要把 exe 所在目录填成「MDCx 源码目录」**。例如一个典型的 Release 下载目录只有：

  ```text
  MDCx-<版本>-windows-x86_64.exe
  MDCx.config
  config.json
  userdata/
  Log/
  ```

  它没有 `mdcx/cmd/crawl.py`，不能作为自动刮削引擎。
- 填写该目录时，本应用会返回 `available: false`、`exe_only: true`，并在 `error` 中明确提示“检测到 MDCx 的 exe 发行版……不包含源码入口”，同时给出源码版安装提示；这不是路径层级问题，而是该发行方式没有 CLI。
- 这个 exe 仍可单独双击运行，使用 MDCx 自己的完整图形界面（刮削、NFO、图片、重命名等）。本应用不会把它复制、解包或改造为命令行工具。
- 如果希望在本应用里自动刮削：按上面的源码方式安装，并在设置中填写源码根目录。`uv sync` 会创建 `.venv`，Python 字段留空时应用会自动尝试它。

### 2.2 本应用中的配置项（`MdcxConfig`）

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `home` | 空 | MDCx **源码根目录**（必须能通过 `mdcx/cmd/crawl.py` 检测；exe 发行目录会被单独标记）；留空时按探测候选查找 |
| `python` | 空 | Python 解释器路径或命令；留空时自动尝试 MDCx 的 `.venv`、当前解释器、`python`、`python3`、`py -3.13`、`py -3` |
| `sites` | `["airav_cc", "javbus"]` | 站点 id 列表；支持逗号 / 中文逗号 / 空白 / 分号分隔的文本输入，去重并保留顺序，最多 8 个 |
| `proxy` | 空 | 可选，原样作为 MDCx 的 `--proxy` 参数传入 |
| `timeout` | 20 | 单站请求超时（秒），范围 5–120 |
| `retries` | 1 | 重试次数，范围 0–3 |

站点 id 必须匹配 `^[a-z0-9_]{2,24}$`。内置提示列表覆盖 `longyudev/mdcx-new` 当前的 `Website` 枚举，并保留旧 `sqzw-x/mdcx` 的一些站点：`airav_cc`、`avsex`、`avsox`、`cableav`、`cnmdb`、`dmm`、`fantastica`、`fc2`、`fc2hub`、`fc2ppvdb`、`freejavbt`、`getchu`、`giga`、`hdouban`、`hscangku`、`iqqtv`、`jable`、`jav321`、`javbus`、`javday`、`javdb`、`javfree`、`javlibrary`、`kin8`、`lulubar`、`madou`、`madouqu`、`mdtv`、`mgstage`、`7mmtv`、`mywife`、`theporndb`、`xcity`、`dahlia`、`getchu_dmm`、`official`，以及旧版的 `airav`、`faleno`、`fc2club`、`love6`、`prestige`。实际能访问哪些站点取决于所用 MDCx 版本、站点状态和网络；例如 `mdcx-new` 新增了 `jable`、`javfree`、`madou`，同时移除了部分旧站点。

### 2.3 自动探测顺序

**目录**（第一个包含 `mdcx/cmd/crawl.py` 的目录生效）：

1. 设置中的 `mdcx.home`
2. 环境变量 `JAVPURIFIER_MDCX_HOME`
3. 环境变量 `MDCX_HOME`
4. `<项目根>/mdcx-new` 与 `<项目根>/mdcx`
5. `<项目根>/third_party/mdcx-new` 与 `<项目根>/third_party/mdcx`
6. `<项目根>/../mdcx-new` 与 `<项目根>/../mdcx`
7. `<项目根>/../references/mdcx-new` 与 `<项目根>/../references/mdcx`
8. `<当前工作目录>/mdcx-new` 与 `<当前工作目录>/mdcx`
9. `~/mdcx-new` 与 `~/mdcx`

**Python**（依次尝试；第一个能通过探测的生效）：

1. 设置中的 `mdcx.python`（环境变量 `JAVPURIFIER_MDCX_PYTHON` / `MDCX_PYTHON` 的优先级在其后）
2. `<home>/.venv/Scripts/python.exe`（Windows）或 `<home>/.venv/bin/python`（POSIX）
3. 当前应用进程的 Python（`sys.executable`）
4. `python`、`python3`、`py -3.13`、`py -3`

探测通过 `-c` 运行一段小脚本，尝试导入 `mdcx.cmd.crawl` 并检查 `app` 属性；成功时输出解释器版本。探测结果缓存 **20 秒**；在设置页点击“保存并检测”或“重新检测”会强制刷新，并重建刮削服务使用的 bridge。低于 3.13.4 的可用 Python 会保留“低于官方要求”的诊断提示，但不会被自动判定为不可用。若设置 / 环境明确指向一个含 `MDCx*.exe` 但不含 `mdcx/cmd/crawl.py` 的目录，应用会在自动探测其他源码目录**之前**先返回 `available: false`、`exe_only: true`，并解释需要源码版。

## 3. 命令行契约

对每个（番号，站点）组合，桥接执行一次：

```text
<python> -m mdcx.cmd.crawl \
  --site <site> \
  --number <CODE> \
  --output <result.json> \
  --timeout <seconds> \
  --retry <retries> \
  [--proxy <proxy>]
```

约定：

- 工作目录为 MDCx 的 `home`；`PYTHONPATH` 前置 MDCx 目录，使 `mdcx` 包可从该目录导入。
- `--output` 指向本应用数据目录下的临时文件（`<data-dir>/scrape-tmp/job-<id>/<site>.json`），任务结束后清理该临时目录。
- 每个站点进程的墙钟超时为 `timeout × (retries + 1) + 25` 秒；超时和异常都会记录为该站点的失败，不影响其他站点。
- 只有结果文件存在且内容是**非空 JSON 对象**时，该站点才被视为成功；否则优先从 MDCx 的终端输出中提取中文“失败 / 错误 / 异常”等信息，作为诊断信息。
- 一个番号会按配置的站点顺序依次请求；一个刮削任务内的番号依次执行，番号之间会短暂停顿（0.4 秒），避免对来源站点造成突发压力。
- `--proxy` 只在配置了非空代理时附加。

### 3.1 番号规范化

- 首尾空白会被去除，然后转为大写。
- 允许的字符：字母、数字、点 `.`、横线 `-`、下划线 `_`；长度 2–32，且必须以字母或数字开头。
- 例如 `ssis-123` → `SSIS-123`；非法输入在创建任务 / 调用桥接前就被拒绝。

### 3.2 MDCx JSON 字段到本地缓存的映射

桥接读取 MDCx 写出的 JSON（兼容其 `ScraperResult` 字段命名），并规范化成一个稳定结构：

| 本地字段 | 来源 |
| --- | --- |
| `code` | 结果中的 `number`；否则为请求的番号 |
| `requested_code` | 用户请求的规范化番号 |
| `title` / `original_title` | `title` / `originaltitle` |
| `outline` / `original_outline` | `outline` / `originalplot` |
| `actors` / `directors` | `actors` / `directors`（列表） |
| `studio` / `publisher` / `series` | `studio` / `publisher` / `series` |
| `release` / `year` / `runtime` / `score` | 同名字段（转为文本） |
| `tags` | 各成功站点 `tags` 的并集（保序去重） |
| `poster` / `thumb` / `trailer` / `mosaic` | 同名图片 / 预告 / 有码无码字段 |
| `source` / `sites` | 成功站点的 id（逗号拼接 / 列表） |
| `failed_sites` | `[{"site": id, "error": 文本}, …]` |
| `site_results` | 每个站点的 `{"site", "ok", "error"}` 摘要 |
| `fetched_at` | 抓取完成时的 UTC ISO-8601 时间 |

- 文本字段按站点顺序取第一个非空值；字符串列表取第一个非空列表；标签取并集。
- 若所有站点都失败，返回 `{"ok": false, "code", "metadata": null, "sites": [...], "error": "所有来源均未返回结果：…"}`，不写缓存。
- 部分站点成功时整体视为成功，失败站点保留在诊断字段中。

## 4. 任务、缓存与界面

### 4.1 任务模型

- `ScrapeService` 位于 `src/javpurifier/services/scrape.py`；它读取 `Store` 中的 MDCx 配置，并维护一个进程内的任务表。
- 任务状态：`queued` → `running` → `done` / `partial` / `failed` / `cancelled`。
- 每个番号条目状态：`pending` / `running` / `done` / `failed` / `cancelled`。
- Web / GUI 一次最多提交 **30 个番号**；重复番号会被去重；每个番号最多使用配置中的 8 个站点。
- 任务在后台守护线程中执行；`ScrapeService.get(job_id)` 返回可 JSON 序列化的快照。
- 取消是协作式的：在当前站点请求返回后生效，不会强行终止已经启动的 MDCx 子进程；尚未开始的番号会标记为 `cancelled`。
- 任务表本身只保存在内存（按顺序保留最近 50 个任务；列表端点返回最近 20 条摘要）；**进程重启后不会恢复任务进度**，但已成功缓存到 SQLite 的元数据会保留。

### 4.2 本地元数据库（SQLite schema v2）

```sql
CREATE TABLE metadata_cache (
    code       TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
```

- `payload` 是上述规范化 JSON；`updated_at` 为 UTC ISO-8601。
- 读取时，`Store.list_metadata()` 按 `updated_at DESC, code ASC` 返回，并把 `updated_at` 以 `cached_at` 填入结果；`get_metadata(code)` 同样会附带 `cached_at`（若 payload 中没有该字段）。
- 成功结果按规范化后的番号 UPSERT；同一番号重复刮削会覆盖旧缓存。
- 存储升级通过 `PRAGMA user_version` 管理；旧 v1/v2 数据库打开时会自动执行新增表的迁移。数据库中的缓存只属于本应用数据目录，**不会**写回媒体目录。

### 4.3 HTTP API（本地回环，需会话令牌）

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/api/mdcx/status?refresh=1` | 检测引擎；`refresh=1` 强制刷新。返回 `{status, config}` |
| PATCH | `/api/mdcx/config` | 保存 MDCx 配置；保存后重建 bridge 并立即检测。返回 `{config, status}` |
| POST | `/api/mdcx/launch` | 启动 MDCx 自己的桌面程序；返回 `{result: {launched, pid, home}}` |
| POST | `/api/scrape` | 创建任务；请求体 `{codes: [...], sites?: [...]}`，返回 `{job}` |
| GET | `/api/scrape/jobs` | 当前进程的任务列表（最近的项目） |
| GET | `/api/scrape/jobs/<id>` | 单个任务；不存在返回 404 |
| POST | `/api/scrape/jobs/<id>/cancel` | 请求取消任务；返回 `{job}` |
| GET | `/api/metadata?limit=200` | 已缓存元数据（`limit` 限制在 1–1000）；返回 `{items, count}` |

MDCx 不可用 / 引擎错误时，`POST /api/scrape` 返回 409 与结构化错误（`mdcx_unavailable` 或 `mdcx_error`），并附带最新检测状态，便于 UI 展示诊断信息。设置接口只接受 `home/python/sites/proxy/timeout/retries` 六个键，其他值会被忽略，随后由 `MdcxConfig.from_dict` 统一裁剪、去重和校验。

### 4.4 两个前端

- **WebUI**：顶部导航「刮削」页；设置页有 MDCx 集成卡片；输入区可一键从当前整理预览填入识别到的番号；任务卡展示进度、逐番号状态和错误；本地元数据库卡片展示缓存。
- **PyQt5 GUI**：同样的「刮削」页与设置页；使用原生表格、进度条与 QThread 后台探测；可通过「启动 MDCx 桌面版」打开外部 MDCx 工作台。
- 两端页面读取同一个 `ScrapeService` / `Store` 接口，因此 Web 端刮削的结果也会出现在桌面 GUI 的缓存中，反之亦然。Web 与 GUI **不应**同时把同一个数据库当作长期并发写入目标；SQLite 会串行化短事务，但二者是单用户桌面工具。

## 5. 启动 MDCx 桌面版

`launch_gui()` 在引擎可用且 `home/main.py` 存在时，以 MDCx 的 Python、工作目录 `home` 启动：

```text
<python> <home>/main.py
```

- 使用独立进程组启动，不等待退出，返回 `{launched: true, pid, home}`。
- 本应用不附带 MDCx 的启动参数；它打开的就是 MDCx 自身的界面，其行为与许可证完全由 MDCx 决定。

## 6. 验证范围与已知限制

已验证（本仓库的自动化测试）：

- `MdcxConfig` 的默认值、裁剪、站点分隔、去重、范围、代码 / 站点正则。
- 源码目录自动探测（`mdcx-new` 优先）、exe-only 发行目录识别与专门的诊断信息；站点提示包含 `mdcx-new` 新增的 `jable`、`javfree`、`madou`。
- MDCx 子进程使用 `<data-dir>/mdcx-tmp` 或 `JAVPURIFIER_MDCX_TMPDIR` 作为临时 / 工作目录（避免浏览器启动的 `EPERM mkdtemp` 和结果文件的 `PermissionError`）。
- 使用确定性假 MDCx 包的真实子进程路径：成功、单站失败、所有站失败、`--proxy` / `--timeout` / `--retry` 传递、任务创建 / 轮询 / 取消、缓存写入与覆盖。
- Web API：配置保存、引擎检测、刮削任务全流程、缓存读取、离线 / 不可用状态与参数校验。
- GUI（离屏冒烟，需要 PyQt5）：引擎探测、页面渲染、从预览填入番号、真实假 MDCx 刮削、缓存刷新、设置保存与重新检测、主题切换、应用重命名与撤销。

**未验证 / 取决于环境：**

- 真实站点的实时抓取。已对照 `longyudev/mdcx-new` 当前（2026-07-27，`4bea3e3`）的 `mdcx/cmd/crawl.py` 确认 `--site / --number / --output / --timeout / --retry / --proxy` 参数仍匹配；但当前开发环境没有安装 MDCx 所需的完整 Python 3.13.4+ 依赖，也没有对真实来源站点做抓取验证，因此不能保证某个站点在某个时间点可用。
- MDCx 上游接口的向后兼容性。桥接按 `mdcx.cmd.crawl` 的参数和 JSON 字段约定调用；若 `mdcx-new` 以后改动参数或输出格式，需要同步调整 `integrations/mdcx.py` 与假包测试夹具。
- 站点访问可能受地区、代理、登录 / Cookie、Cloudflare、成人内容站点政策等影响；这类失败会在任务中按番号 / 站点报告，不会崩溃或阻塞其他番号。
- CLI `scrape` 同步逐番号执行，未使用 Web/GUI 的 30 条任务上限与后台任务表；大量番号建议使用 Web/GUI 或自行分批。
- 元数据只缓存标题 / 演员 / 发行等文本和图片 URL；不下载图片，不生成 NFO，不改写媒体文件，不根据元数据自动重命名。需要完整 MDCx 工作流时请使用 MDCx 自身。

## 7. 相关代码

| 位置 | 作用 |
| --- | --- |
| `src/javpurifier/integrations/mdcx.py` | 配置、探测、子进程调用、JSON 解析与字段合并、启动 MDCx |
| `src/javpurifier/services/scrape.py` | 后台任务队列、取消、缓存读写、bridge 缓存 |
| `src/javpurifier/storage/store.py` | `metadata_cache` 表与设置 / 规则 / 历史存储 |
| `src/javpurifier/web/server.py` | MDCx / 刮削 / 元数据 HTTP 端点 |
| `src/javpurifier/web/static/js/{main.js,views.js}` | Web 刮削页、MDCx 设置、缓存卡片 |
| `src/javpurifier/gui/app.py`、`gui/theme.py` | PyQt5 刮削页、设置页与主题 |
| `tests/test_mdcx.py`、`tests/test_api.py`、`tests/fixtures/fake_mdcx/` | 桥接、任务、API 与确定性端到端测试 |
