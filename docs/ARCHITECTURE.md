# 架构说明：从 v1 单文件脚本到 v2 分层应用

本文档记录重构前的审计结论、重构后的模块边界、数据流与安全不变量。目标是让后来者不必先读完几千行 UI 代码，就能判断“改哪里、为什么这样分层、有哪些不能破坏的约束”。

## 1. 重构前审计（v1，`legacy/v1/`）

仓库最后一次提交在 2025-04，实际代码由五个文件组成：

| 文件 | 规模 | 实际职责 |
| --- | --- | --- |
| `JAV-code-Purifier.py` | 394 行 / 16 KB | 完整的 tkinter 单文件应用：UI、规则、配置、历史、撤销全部在一个类里 |
| `JAV-code-Purifier_beta.py` | 2798 行 / 171 KB | 另一套 tkinter 原型：自绘暗黑主题与动画、线程化重命名、冲突弹窗、文件删除、图片 / 视频预览、自定义规则等 |
| `Navigater.py` | 4002 行 / 233 KB | 与重命名无关的另一个原型：按演员整理图库、抓取多个网站资料 |
| `rename_rules.py` | 78 行 / 2.7 KB | 依赖 UI 对象 `self.*_var` 的规则函数；仅被 beta 通过 `importlib` 动态加载 |
| `README.md` | 111 行 | 中英文说明，却引用了不存在的 `requirements.txt` 与 `LICENSE` |

具体问题：

1. **两套规则互相矛盾**。主程序没有导入 `rename_rules.py`，而是在类里复制了一份简化逻辑。例如数字处理一处 `digits[0][:3]`、另一处 `zfill(3)[:3]`；`replace_00` 的语义也完全不同。用户无法说清“当前到底按哪套规则运行”。
2. **规则依赖界面状态**。`rename_rules.process_filename(base_name, self)` 直接读取 `IntVar`、`custom_rules`，因此规则无法在无 UI 环境下测试或复用，也解释了为什么规则只能“动态 reload 文件”。
3. **隐式副作用与数据风险**：
   - 预览阶段把目录里所有条目都当作候选（包括目录），没有冲突检测；
   - `os.rename` 前只检查状态文字，主程序在 POSIX 上可能覆盖同名目标；
   - 撤销总是针对“当前选中的文件夹”，历史却不记录目录；
   - 历史是无时间戳、无目录、无批次的一维 `[旧名, 新名]` 列表；
   - `config.ini` / `state.json` / `history.json` 写在当前工作目录而非应用数据目录；
   - beta 含未实现的按钮（解压、删除小视频等）和提权删除逻辑，依赖 `cv2`、`PIL`、`pyperclip`、`psutil`、`pywin32` 等一批未声明的第三方包；
   - 主线程 / 子线程通过大量 `master.after` 更新 UI，状态散落在几十个 `self.*` 属性上。
4. **不可维护的结构**。主题、加载动画、按钮都硬编码在同一个 2798 行文件里；没有类型约束、没有测试、没有 CI、没有依赖声明；`Navigater.py` 把完全不同的产品需求混进了同一个仓库。

这些结论直接决定了重构原则：**先固定领域规则和文件安全边界，再谈界面。**

## 2. 重构后的总体结构

```text
┌──────────────────────────────────────────────────────────────────┐
│  表现层                                                          │
│  web/static (SPA: views.js + main.js)   __main__.py (CLI)        │
└───────────────┬──────────────────────────────────┬───────────────┘
                │ HTTP/JSON (回环 + 会话令牌)       │ 直接调用
┌───────────────▼──────────────────────────────────▼───────────────┐
│  web/server.py 本地 HTTP 服务        migrate.py 旧版导入          │
└───────────────┬──────────────────────────────────┬───────────────┘
                │                                  │
┌───────────────▼──────────────────────────────────▼───────────────┐
│  operations.py：apply_plan / undo_batch / 安全移动                │
└───────────────┬──────────────────────────────────┬───────────────┘
                │                                  │
┌───────────────▼────────────────────────┐  ┌──────▼───────────────┐
│  core/（纯领域，无 I/O 副作用）          │  │  storage/store.py    │
│  rules.py → planner.py → scanner.py     │  │  SQLite：设置/规则/  │
│  models.py                              │  │  批次历史            │
└────────────────────────────────────────┘  └──────────────────────┘
```

依赖方向是单向的：`core` 不导入任何其他层；`operations` 依赖 `core + storage`；`web`、CLI、`migrate` 只做校验与编排，不复制业务规则。

| 模块 | 职责 | 明确的“不负责” |
| --- | --- | --- |
| `core/models.py` | 枚举、`Options`、`CustomRule`、`RenameOutcome`、`Entry`、`Row`、`Plan`、`BatchSummary`；规则清洗 | 不访问文件、不访问数据库 |
| `core/rules.py` | 文件名 → 规范名；目标名校验；扩展名 / 旁路信息保留 | 不判断冲突、不操作磁盘 |
| `core/scanner.py` | 读取目录、自然排序、跳过隐藏 / 系统 / 未完成下载；上限 5000 项 | 不改名、不规划 |
| `core/planner.py` | 计算每行目标、检测目标已存在 / 重复 / 非法；应用手动覆盖 | 不执行重命名 |
| `storage/store.py` | 设置与自定义规则；批次与逐条历史；事务；连接生命周期 | 不做文件系统操作 |
| `operations.py` | 重新计算计划并执行；不覆盖移动；大小写重命名；撤销状态机 | 不做 HTTP、不渲染 |
| `migrate.py` | 解析 v1 配置文件与两种历史格式，导入为存档批次 | 不验证旧文件是否存在 |
| `web/server.py` | 路由、JSON 编解码、令牌 / Host / CSP、目录浏览、静态资源 | 不包含规则与计划逻辑 |
| `__main__.py` | 参数解析、终端输出、退出码 | 不复制规则 |
| `web/static/js/views.js` | 纯视图：状态 → HTML 字符串 | 不发起请求、不绑定事件 |
| `web/static/js/main.js` | 应用状态、动作、事件委托、API 调用、主题 | 不拼 HTML 模板 |
| `web/static/js/api.js` / `util.js` / `icons.js` | fetch 封装、转义 / 差异 / 格式化、内联 SVG 图标 | — |

## 3. 三个关键数据流

### 3.1 预览

```text
POST /api/preview {folder, scope, recursive, overrides}
  → 校验参数（路径、枚举、overrides 结构）
  → Store 读取 Options 与 CustomRule
  → planner.build_plan()
      → scanner.scan_folder()               读取目录、过滤、排序、截断
      → rules.rename_entry() 每项            生成建议名称
      → 应用 overrides → validate_target_name
      → 目标占用检测（磁盘真实目录 + 批内声明）
  → Plan.rows / counts / truncated → JSON
  → 持久化 last_folder / scope / recursive（仅设置）
```

扫描是只读的；预览不会写入任何文件。手动改名通过 `overrides: {id: 新名称}` 参与同一次计算，因此冲突、合法性和统计始终由同一个计划器给出。

### 3.2 应用

```text
POST /api/apply {folder, scope, recursive, included[], overrides{}}
  → operations.apply_plan()
      → 根据当前磁盘状态重新 build_plan（不信任客户端过期预览）
      → 仅执行 included 且 status == "ok" 的行
      → _move_no_overwrite() 逐项移动
          · 拒绝覆盖已存在目标
          · 仅大小写差异：经唯一临时名两步完成
          · POSIX 文件优先硬链接 + 删除源，原子且不覆盖；不支持时退回检查 + rename
      → 成功的项连同目录、相对源 / 目标、大小、时间写入一个批次
  → 重新扫描生成新 Plan → 与结果一起返回 UI
```

客户端只提交“要处理哪些行的 id”和手动改名，不提交最终计划；服务端始终重算。若预览之后磁盘发生变化（文件被占用、被删除、出现同名文件），该行会被跳过或失败并在结果里报告，而不是覆盖。

### 3.3 撤销

```text
undo_batch(store, batch_id=None)
  → 默认取最近一个仍处于 applied / partially_undone 的批次
  → 只允许撤销“最新未撤销批次”（否则 409 not_latest，并指明阻塞批次）
  → 逆序处理 state == "applied" 的条目：
        目标现在必须存在；原路径若已被占用则跳过并记录原因
        _move_no_overwrite(目标 → 原路径)
        成功后条目 state = reverted
  → 全部还原 → batch.status = undone
    部分还原 → batch.status = partially_undone（仍是最新批次，可继续重试剩余项）
    全部失败 → 保持 applied
```

严格后进先出避免了 v1 中“跨文件夹、跨批次撤销把文件放错地方”的问题。旧版导入的批次是 `archived` + `undoable = 0`，永远不会被自动撤销。

## 4. 必须保持的安全不变量

1. **不覆盖**：`_move_no_overwrite` 是唯一入口；目标存在即拒绝。Windows 上 `os.rename` 本身不覆盖，POSIX 上文件优先硬链接、目录走存在性检查 + rename。
2. **不越界**：只允许同目录内改名；`overrides` 与服务端生成的 id 都只能是单个路径段；`_safe_join` 拒绝绝对路径、`..`、反斜杠与 NUL。
3. **不信任客户端计划**：应用前重新扫描并重算。
4. **不改内容、不删除、不移动目录**：唯一写操作是同一目录内的重命名（外加临时名）。
5. **规则确定且内置部分幂等**：同一文件名重复经过规则得到相同结果；前缀 / 后缀只添加一次。
6. **计划只读**：冲突检测不消耗任何文件句柄以外的资源，不修改状态。
7. **数据库事务**：批次与其条目在同一事务插入；设置更新用 UPSERT；每个连接用完即关（Windows 上未关闭的 WAL 句柄会锁文件）。
8. **本机信任边界**：只绑定回环地址；校验 `Host`；所有 `/api/*` 需要随机令牌；没有 CORS；静态资源限定在包内 `static/`；请求体上限 4 MB。

## 5. 规则管线（摘要）

完整语义与边界见 [RULES.md](RULES.md)。实现位于 `core/rules.py`，签名只有：

```python
rename_entry(filename, options=None, rules=(), is_dir=False) -> RenameOutcome
```

步骤：拆扩展名 → 清理下载前缀 → 移除 `hhb` 尾部 → 提取 CD / part 标记 → 识别番号并规范化 → 组装（主视频只留番号 + 分集 + CD；附属文件保留有意义的尾部）→ 按顺序应用自定义规则 → 清理非法字符与首尾空格 / 点 → 长度与空名保护。

没有可识别番号时不清空原标题；任何一步结果为空都会回退为原名。

## 6. 存储

```sql
settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)            -- JSON 值
custom_rules(id INTEGER PK, position INTEGER, kind TEXT, find TEXT, replace TEXT)
batches(id INTEGER PK, created_at TEXT, folder TEXT, scope TEXT, recursive INTEGER,
        status TEXT, undoable INTEGER, total INTEGER, failed INTEGER, note TEXT, undone_at TEXT)
batch_entries(id INTEGER PK, batch_id INTEGER REFERENCES batches(id) ON DELETE CASCADE,
              seq INTEGER, source_rel TEXT, target_rel TEXT, state TEXT,
              size INTEGER, mtime REAL, error TEXT)
CREATE INDEX idx_entries_batch ON batch_entries(batch_id, seq);
CREATE INDEX idx_batches_status ON batches(status, id);
```

- 批次状态：`applied`、`undone`、`partially_undone`、`archived`。
- 条目状态：`applied`、`reverted`。失败与冲突不写入条目；批次上的 `failed` 只是当次统计。
- 时间统一存 UTC ISO-8601，UI 转为本地时间。
- PRAGMA `user_version` 预留升级；`journal_mode=WAL`。
- 数据目录由 `paths.data_dir()` 决定，支持 `JAVPURIFIER_HOME` 覆盖；不再使用当前工作目录。

## 7. HTTP 接口

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/` | 注入会话令牌的 SPA 入口 |
| GET | `/api/bootstrap` | 版本、数据目录、完整设置与默认值 |
| GET / PATCH | `/api/settings` | 读取 / 修改 options、scope、recursive、last_folder |
| PUT | `/api/rules` | 整体替换自定义规则（清洗、去重、上限 500；存储上限 200） |
| POST | `/api/preview` | 生成计划（接受 overrides） |
| POST | `/api/apply` | 重新计算并应用 included 中的安全行 |
| GET | `/api/history` | 最近 100 个批次（含条目与 `can_undo`） |
| GET | `/api/history/<id>` | 单个批次 |
| POST | `/api/history/<id>/undo` | 撤销指定批次（必须是最新未撤销批次） |
| GET | `/api/fs/roots` | 磁盘根、主目录、常用目录 |
| GET | `/api/fs/list?path=` | 浏览子目录（最多 500 个） |
| POST | `/api/open-folder` | 在系统文件管理器中打开目录 |
| POST | `/api/test-name` | 用当前规则试算一个名称 |
| POST | `/api/migrate` | 导入 v1 数据 |

错误统一为 `{"error": {"code": "...", "message": "..."}}`，HTTP 状态区分 400 / 403 / 404 / 409 / 413 / 500。`not_latest` 会附带 `blocking_batch_id`。

静态资源不经过 API 路由，也不需要令牌；入口 HTML 通过 `<meta name="purifier-token">` 注入令牌，前端读取后放入 `X-Purifier-Token`。令牌不会作为独立脚本 URL 暴露（避免被其他页面用 `<script src>` 窃取）。

## 8. 前端架构与设计系统

- **无构建步骤**：ES Modules + 原生 CSS，随 Python 包一起分发；无 Node、无第三方运行时。
- **状态容器**：`main.js` 持有唯一 `state`（计划、筛选、手动覆盖、排除集合、弹窗、主题等）；所有交互通过统一动作修改并 `render()`。
- **纯视图**：`views.js` 只接收 state 并返回 HTML 字符串；`esc()` 统一转义所有文件名与路径，避免把文件名当 HTML 注入。
- **事件委托**：document 级 `click / change / input / keydown / submit`，`data-action`、`data-input`、`data-change` 驱动；重渲染不丢事件。
- **焦点与滚动**：重渲染时保留主区域滚动位置；搜索框与行内编辑通过 `state.focus` 恢复焦点 / 选区；进入动画只在首次加载与路由切换时播放。
- **设计语言**：暖纸色浅色主题 / 墨色深色主题，柿子橙强调色；层叠卡片、细边线、等宽文件名、逐字差异高亮、结果弹窗与轻量 Toast；系统字体栈，不请求外部字体或图片。
- **可访问性**：语义化按钮与表单标签、可见的 `:focus-visible`、`aria-hidden` 图标、`prefers-reduced-motion`、移动端网格重排；原生 checkbox / details。
- **主题**：`auto / light / dark`，存于 `localStorage`，`auto` 跟随 `prefers-color-scheme`。

## 9. 测试策略

`tests/` 使用标准库 `unittest`，不依赖浏览器或第三方包：

| 文件 | 覆盖 |
| --- | --- |
| `test_rules.py` | 规范格式、前缀 / hhb、附属文件、part / CD、噪声词、非法字符、自定义规则顺序与幂等、Unicode、目标校验 |
| `test_planner.py` | 目标已存在、批内重复、手动覆盖、覆盖冲突、大小写、递归、文件夹模式、跳过规则、链式改名阻断 |
| `test_history.py` | 应用 / 撤销往返、冲突跳过、手动改名、大小写、LIFO、被占用 / 缺失、存档不可撤销、自定义规则、递归；Store 设置 / 规则 / 排序 |
| `test_api.py` | 令牌、错误令牌、Host 校验、静态资源与穿越、CSP / 安全头、预览 / 应用 / 撤销、409、路径穿越 id、设置、规则、试算、目录浏览 |
| `test_migrate.py` | 两种历史格式、v1 设置映射、规则合并去重、幂等、覆盖开关、异常目录 |

Windows 本地运行时测试目录放在仓库下的 `.tmp/`（见 `tests/support.py`），规避 Python 3.12 `tempfile` 在受控令牌下创建的受限 ACL；与产品代码无关。

## 10. 有意取舍与已知限制

- **不移植删除 / 提权 / 解压 / 视频预览**：它们要么破坏“可撤销”的承诺，要么把工具变成媒体播放器；保留在 `legacy/v1/` 作为参考。
- **`Navigater.py` 未合并**：演员资料抓取与图库整理是独立产品，依赖外部站点与网络，这次不进入重命名核心。
- **文件夹模式只处理当前目录**：嵌套文件夹同时改名需要自底向上重排路径，风险高、收益低；文件模式可递归。
- **扫描上限 5000**：一次渲染与核对 5000 行仍然可控；更多请选择更具体的目录。上限常量位于 `core/scanner.py`。
- **同名比较始终大小写不敏感**：优先保护 Windows / macOS 默认文件系统；在大小写敏感的 Linux 上会偏保守（可能把仅大小写不同的两个现有文件视为冲突）。
- **硬链接回退**：少数文件系统不支持硬链接时，POSIX 文件走“存在性检查 + rename”；Windows 的 rename 本身不会覆盖。并发外部进程同时创建同名文件属于极小概率竞态。
- **路径规范化是词法的，不解析符号链接或卷的真实路径**：`normalize_path()` = 展开环境变量 / `~` + `abspath` + `normpath`。这是为了兼容 CloudDrive（115 / 百度网盘 / Google Drive 挂载）等虚拟卷——它们能正常 `scandir`，但 `Path.resolve()` 会抛出 `WinError 1005`（此卷不包含可识别的文件系统）。目录枚举仍基于真实句柄；对暂时未就绪的卷（WinError 21 / 53 / 64 / 1005 / 1231）最多重试 3 次，仍失败时返回可操作的中文提示。
- **单用户本地工具**：没有账户体系；安全模型建立在“只绑定回环 + 随机会话令牌 + Host 校验 + 不提供 CORS”上。
- **没有网络请求**：不提供在线番号识别 / 海报刮削，也不会把文件名发送到任何地方。

## 11. 后续扩展点

- 新内置规则：在 `core/rules.py` 的管线中增加纯函数步骤，并在 UI 的规则说明里补充开关（若需要）。
- 新存储字段：修改 `storage/store.py` 的 `_SCHEMA` 并按 `PRAGMA user_version` 写迁移。
- 新命令：在 `__main__.py` 注册子命令，业务放在 `operations.py` 或新模块；不要在 CLI 层复制规则。
- 新前端视图：在 `views.js` 增加纯函数，在 `main.js` 的 `routeFromHash` / `handleRouteChange` / 动作表中登记。
