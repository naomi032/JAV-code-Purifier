# 架构说明：从 v1 单文件脚本到 v3.3 双界面整理器（含演员归类与 .strm 同步）

本文档记录重构前的审计结论、v2 重构后的模块边界、数据流与安全不变量，以及 v3 之后的界面改版与 v3.1 的纯重命名收敛。目标是让后来者不必先读完 UI 代码，就能判断“改哪里、为什么这样分层、有哪些不能破坏的约束”。

v3.1 的一条核心原则是：**WebUI、PyQt5 GUI 与 CLI 只是三个入口，它们共用同一套 core / storage / operations 后端。** 三者也共享同一个规则引擎、同一个 SQLite 数据库和同一套安全重命名操作。v3.0 曾试验性地接入外部元数据刮削，该集成已在 v3.1 完整移除；现在的代码里没有刮削、元数据缓存或外部引擎桥接，应用不发起任何出站网络请求。v3.2.0 把 v1 的 `Navigater.py` 演员归类流程整合为 `scratch/` 模块与 WebUI「演员」页（见 [SCRATCH.md](SCRATCH.md)）；v3.3.0 新增 `sync/` 模块与 WebUI「同步」页，将 MDCx 处理后的源目录镜像到 `.strm` 目标目录（见 [SYNC.md](SYNC.md)）。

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

## 2. v3.3 总体结构

```text
┌──────────────────────────────────────────────────────────────────────┐
│ 入口 / 表现层                                                         │
│  web/static SPA (views.js + main.js)   gui/ (PyQt5)   __main__.py     │
└──────────┬─────────────────────────────────────────┬─────────────────┘
│ HTTP/JSON（默认回环 + 令牌；Docker 可显式远程）│ 直接调用
┌──────────▼──────────────────┐          ┌───────────▼─────────────────┐
│ web/server.py               │          │ migrate.py / paths.py       │
│ 本地 HTTP、API、静态资源     │          │ v1 导入、数据目录            │
└──────────┬──────────────────┘          └───────────┬─────────────────┘
           │                                         │
┌──────────▼─────────────────────────────────────────▼─────────────────┐
│ core/（纯领域：models / rules / scanner / planner）                    │
│ scratch/           演员识别（recognition）与归类服务（service）          │
│ sync/              .strm 镜像引擎（engine）与映射/监视器（service）      │
│ storage/store.py    SQLite：设置、历史、演员词典、同步映射（schema v5）  │
│ operations.py       apply_plan / undo_batch / 逐条撤销 / 安全移动       │
└──────────────────────────────────────────────────────────────────────┘
```

依赖方向是单向的：`core` 不导入任何其他层；`storage` 只读写应用数据目录中的 SQLite，不操作用户媒体文件；`operations` 依赖 `core + storage`；`web`、PyQt5 GUI、CLI、`migrate` 只做校验与编排，不复制业务规则。三个入口都直接或间接调用同一个规则引擎、计划器与操作层，因此 WebUI、GUI 与 CLI 看到的重命名结果一致。

| 模块 | 职责 | 明确的“不负责” |
| --- | --- | --- |
| `core/models.py` | 枚举、`Options`、`CustomRule`、`RenameOutcome`、`Entry`、`Row`、`Plan`、`BatchSummary`；规则清洗 | 不访问文件、不访问数据库 |
| `core/rules.py` | 文件名 → 规范名；目标名校验；扩展名 / 附属信息保留；FC2-PPV 优先识别 | 不判断冲突、不操作磁盘 |
| `core/scanner.py` | 读取目录、自然排序、跳过隐藏 / 系统属性 / 系统文件名 / 未完成下载；上限 5000 项 | 不改名、不规划 |
| `core/planner.py` | 计算每行目标、检测目标已存在 / 重复 / 非法；应用手动覆盖 | 不执行重命名 |
| `scratch/recognition.py` | 演员名 / 别名折叠（NFKC、大小写、假名、异体字、分隔符）、完整名称任意位置匹配、有界近似匹配与候选排序；番号提取 | 不读文件、不访问数据库 / 网络 |
| `scratch/service.py` | 配置目录、学习现有大类 / 演员、扫描平铺与 `演员/作品` 两级布局、安全归类的同卷移动、逐条移动撤销、词典与大类维护 | 不改媒体内容、不覆盖、不跨卷复制、不联网 |
| `sync/engine.py` | 源 / 目标文件树快照与哈希；镜像计划；视频转 `.strm`、元数据复制、类型冲突处理、目标旧内容回收站与过期回收站清理；执行前校验源哈希 | 不修改源目录、不直接永久删除目标内容、不跟随符号链接、不发起网络请求 |
| `sync/service.py` | 映射 CRUD / 校验、计划与运行登记、空源保护、后台 `SyncWatcher`（基线、稳定窗口、失败冷却、重启补偿） | 不解析或调用 MDCx、不改 MDCx 配置 / 日志、不把日志当完成信号 |
| `storage/store.py` | 设置与自定义规则；批次与逐条历史；演员、别名、大类与归类移动表；同步映射与运行记录表；`PRAGMA user_version` schema v5；事务；连接生命周期；清理废弃的 v3.0 缓存 | 不操作用户媒体文件、不发起网络请求 |
| `operations.py` | 重新计算计划并执行；不覆盖移动；大小写重命名；整批 / 逐条撤销状态机 | 不做 HTTP、不渲染 |
| `migrate.py` | 解析 v1 配置文件与两种历史格式，导入为存档批次 | 不验证旧文件是否存在 |
| `web/server.py` | 路由、JSON 编解码、令牌 / Host / CSP、目录浏览、静态资源、整理 / 历史 / 规则接口、演员归类接口、同步映射 / 计划 / 运行接口、签名媒体票据与 Range 流式读取；创建与关闭同步监视器 | 不包含规则、计划或文件安全逻辑；媒体只服务已签名的确切路径 |
| `__main__.py` | 参数解析、终端输出、退出码；`serve` / `gui` / `plan` / `apply` / `undo` / `history` / `migrate` / `scratch` / `sync` | 不复制规则 |
| `web/static/js/views.js` | 纯视图：状态 → HTML 字符串 | 不发起请求、不绑定事件 |
| `web/static/js/main.js` | 应用状态、动作、事件委托、API 调用、主题 | 不拼 HTML 模板 |
| `web/static/js/scratch.js` | 演员归类页 / 预览弹窗的纯渲染；状态、候选、模糊层与目标路径 | 不发起请求、不绑定事件 |
| `web/static/js/sync.js` | 同步页 / 计划与删除弹窗的纯渲染；映射状态、写入 / 回收明细、空源确认与运行记录 | 不发起请求、不绑定事件 |
| `web/static/js/api.js` / `util.js` / `icons.js` | fetch 封装、转义 / 差异 / 格式化、内联 SVG 图标 | — |
| `gui/app.py` | PyQt5 主窗口与概览 / 整理 / 历史 / 规则 / 设置五页；表格与批量操作；调用共享后端 | 不重新实现规则或文件安全逻辑 |
| `gui/theme.py` | Crossbow 风格色板（深 / 浅）、QSS、Windows 字体加载 | 不做业务逻辑 |

## 3. 关键数据流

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

扫描是只读的；预览不会写入任何文件。手动改名通过 `overrides: {id: 新名称}` 参与同一次计算，因此冲突、合法性和统计始终由同一个计划器给出。扫描会跳过点号开头的条目、已知系统文件名、未完成的下载，以及 Windows 上带隐藏或系统属性的文件 / 文件夹（包括递归扫描中的隐藏子目录）。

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
undo_batch(store, batch_id=None, entry_ids=None)
  → 默认取最近一个仍处于 applied / partially_undone 的批次
  → 只允许撤销“最新未撤销批次”（否则 409 not_latest，并指明阻塞批次）
  → entry_ids 为空时处理全部 applied 条目；否则只处理选中的条目标识
  → 逆序处理选中的 state == "applied" 条目：
        目标现在必须存在；原路径若已被占用则跳过并记录原因
        _move_no_overwrite(目标 → 原路径)
        成功后条目 state = reverted
  → 全部还原 → batch.status = undone
    部分还原 → batch.status = partially_undone（仍是最新批次，可继续重试剩余项）
    全部失败 → 保持 applied
```

严格后进先出避免了 v1 中“跨文件夹、跨批次撤销把文件放错地方”的问题。旧版导入的批次是 `archived` + `undoable = 0`，永远不会被自动撤销。

撤销 API 会同时返回按磁盘现状重新计算后的计划。WebUI 的 `doUndo()` 在撤销批次属于当前文件夹时，无论用户此刻位于历史页、概览页还是整理页，都会立即替换缓存中的计划；这样从历史页撤销后切回整理页不会再看到撤销前的旧名称。

`entry_ids` 让用户只回退一条改错的项目：其它条目保持 `applied`，批次变为 `partially_undone`，之后仍可继续逐条或整批撤销剩余项。逐条撤销仍受“最新未撤销批次”约束；单条失败只记录在该条，不阻止同批其它条目回退。旧版存档与不可撤销批次仍然拒绝。

### 3.4 演员归类（scratch）

```text
POST /api/scratch/config {library_root, inbox_paths}
  → 校验素材库 / 待归类目录存在，素材库不在待归类目录内部
  → 学习 素材库/大类/演员 现有布局 → scratch_actors（已有档案绝不换大类）

POST /api/scratch/scan
  → 读取每个待归类目录的直属子目录；若目录本身不含视频，再检查其直接子目录
     （兼容 inbox/work/video 与 MDCx inbox/actor/work/video，最多两层）
  → 最内层必须直接含视频才成为作品；作品内部子目录不会重复入列
  → 两级布局把外层演员目录名作为结构线索：已有档案沿用、种子保留字面名、未知名进入需确认
  → 识别：完整名称折叠 → 在任意位置匹配规范名 / 用户别名 / 内置别名
          → 精确 1.0；近似匹配 0.78–0.90 且标记需确认 / 并列
  → 海报、主视频、字幕清单；为海报 / 视频签发短时 /media 票据

POST /api/scratch/organize {source, actor, category}
  → source 必须是已配置待归类目录的直属目录、含视频、非符号链接
  → actor / category 是合法单段名称；别名解析到已有演员档案
  → 已归类到其它大类的演员 → 409；目标存在 → 409
  → 同卷 os.rename → scratch_moves 记录 → 记住演员大类
  → 记录失败时把文件夹移回原位

POST /api/scratch/moves/<id>/undo
  → 目标存在、原位置与原名可用 → 同卷 rename 回去
  → 首次归类且该演员无其它仍生效移动 → 清理空演员目录并回退学习
```

归类与重命名是两个独立安全域：重命名只在同一目录内改名；归类只把完整作品文件夹移动到「素材库 / 大类 / 演员 / 原作品文件夹」。两者共用 SQLite、回环 API 与本机令牌，但各自维护撤销历史。

### 3.5 MDCx → `.strm` 同步

```text
POST /api/sync/mappings {source_path, target_path, settle_seconds, auto_sync, enabled}
  → 两端都必须是现有目录，且不能相同 / 互相包含
  → sync_mappings 初始 last_source_hash=''，status=baseline_required

后台 SyncWatcher（每 poll 秒）
  → 扫描启用且 auto_sync 的源：忽略隐藏 / 系统 / 临时条目，记录 dirs + (file, size, mtime_ns)
  → SHA-256 与上次观察比较；变化则 dirty_since=now；任何后续变化重置 dirty_since
  → last_source_hash 为空：只写 baseline_required，不自动执行
  → 稳定 settle 秒后：service.run(trigger='auto')；失败冷却 60 秒；空源返回 blocked

POST /api/sync/mappings/<id>/plan
  → 源快照 + 目标快照（含 symlink 类型，不跟随）
  → 普通元数据按 size + mtime 快速判断是否已是最新，不读取整个已有目标库
  → 视频 → .strm（内容 = 源绝对路径，逐字节比较）
  → 不覆盖直接删除：冲突项 / 目标多余项都规划进 .purifier-sync-trash
  → 空源且目标非空 → empty_source_blocked=true
  → 只读扫描不持有写操作锁；状态接口与 watcher 可继续响应

POST /api/sync/mappings/<id>/run
  → 重新生成计划（不信任预览）
  → 空源未确认 → 记录 blocked 运行，不动目标
  → 校验当前源哈希 == 计划哈希
  → 冲突项 → 回收站；建目录；暂存后 os.replace 写入文件；目标多余项 → 回收站
  → 记录 run；更新 mapping last_source_hash / last_sync_at / status
```

自动模式与手动模式执行同一个引擎，不因“自动”放宽安全条件。`notify` 是给外部调度器的显式“MDCx 已结束”信号，直接执行但同样经过空源、冲突和路径校验。回收站保留默认 30 天，`_staging` 位于每个回收批次内，临时文件不会出现在业务目录。

### 3.6 Docker 交付

```text
Dockerfile
  → python:3.12-slim-bookworm；安装当前源码包（无第三方运行时依赖）
  → ENTRYPOINT 可选按 PUID:PGID 降权；默认以 1000:1000 运行
  → CMD: javpurifier serve --host 0.0.0.0 --port 8798 --no-browser

docker-compose.yml
  → 源 / 目标根以“相同绝对路径”挂载：${HOST_PATH}:${HOST_PATH}，源 :ro
  → /config 持久化 SQLite；/config 即 JAVPURIFIER_HOME
  → 发布端口到宿主机；后台 watcher 随 Web 服务启动

.github/workflows/docker.yml
  → tag v* 或手动 workflow_dispatch 触发
  → buildx 构建 linux/amd64 + linux/arm64，推送 GHCR
```

Docker 默认把 `Host` 允许范围扩大为：回环、IP 字面量、显式白名单域名；`--host` 非回环必须由部署者显式给出。个人使用没有账户认证，Docker 暴露端口不等于安全边界，详见 [DOCKER.md](DOCKER.md)。

## 4. 必须保持的安全不变量

1. **不覆盖**：`_move_no_overwrite` 是唯一入口；目标存在即拒绝。Windows 上 `os.rename` 本身不覆盖，POSIX 上文件优先硬链接、目录走存在性检查 + rename。
2. **不越界**：只允许同目录内改名；`overrides` 与服务端生成的 id 都只能是单个路径段；`_safe_join` 拒绝绝对路径、`..`、反斜杠与 NUL。
3. **不信任客户端计划**：应用前重新扫描并重算。
4. **不改内容、不删除；重命名不移动目录**：重命名模块的写操作只有同一目录内的重命名（外加临时名）。演员归类模块是单独域：确认后把完整作品文件夹同卷移动到受控目标，目标存在即拒绝，失败可由 `scratch_moves` 逐条撤销。
5. **规则确定且内置部分幂等**：同一文件名重复经过规则得到相同结果；前缀 / 后缀只添加一次；FC2-PPV 规范化幂等。
6. **计划只读**：冲突检测不消耗任何文件句柄以外的资源，不修改状态。
7. **数据库事务**：批次与其条目在同一事务插入；设置更新用 UPSERT；每个连接用完即关（Windows 上未关闭的 WAL 句柄会锁文件）。
8. **本机信任边界**：默认只绑定回环地址；Docker 通过显式 `--host 0.0.0.0` 远程监听，此时 `Host` 允许回环、IP 字面量与显式白名单，其他域名仍被拒绝。所有 `/api/*` 需要随机令牌；没有 CORS；静态资源限定在包内 `static/`；请求体上限 4 MB。
9. **无出站网络**：核心、WebUI、GUI 与 CLI 不访问外部站点，也没有刮削、遥测或自动更新。唯一的联网入口是用户在设置页主动点击仓库链接。
10. **GUI 不监听端口**：桌面 GUI 直接调用共享后端；它与 WebUI 的并发写由 SQLite 短事务串行化。
11. **模型与媒体授权的边界**：演员识别是本地纯文本匹配，不通过外部站点补全译名；`/media/<ticket>` 是 HMAC 签名、6 小时过期并绑定确切路径的只读访问，不能用来列目录或读取任意文件。预览默认模糊，视频在揭晓前不加载 `src`。
12. **同步单向且可恢复**：源目录只读，目标只写映射根；目标旧内容只进根内 `.purifier-sync-trash`，同步本身不永久删除；首次必须建立基线，自动只在源稳定窗口后触发，空源时自动阻止；路径非法 / 不重叠 / 冲突计划全部提前拒绝。

## 5. 规则管线（摘要）

完整语义与边界见 [RULES.md](RULES.md)。实现位于 `core/rules.py`，签名只有：

```python
rename_entry(filename, options=None, rules=(), is_dir=False) -> RenameOutcome
```

步骤：拆扩展名 → 清理下载前缀 → 移除 `hhb` 尾部 → 提取 CD / part 标记 → 识别番号并规范化 → 组装（主视频只留番号 + 分集 + CD；附属文件保留有意义的尾部）→ 按顺序应用自定义规则 → 清理非法字符与首尾空格 / 点 → 长度与空名保护。

番号识别优先匹配 `FC2` / `FC2-PPV` 形式（`FC2-PPV-1234567`、`FC2PPV1234567`、`FC2-1234567`、`FC2 PPV 1234567` 等），统一为 `FC2-PPV-<3–9 位数字>`，数字不补零、不截断；随后才走通用的 2–6 字母 / 数字厂牌模式。没有可识别番号时不清空原标题；任何一步结果为空都会回退为原名。

隐藏 / 系统项目不是规则步骤，而是扫描器的过滤：`_has_hidden_or_system_attribute()` 读取 `os.stat_result.st_file_attributes`，在 Windows 上跳过带 `FILE_ATTRIBUTE_HIDDEN` 或 `FILE_ATTRIBUTE_SYSTEM` 的文件与目录。非 Windows 平台该属性不存在，检查自然返回假。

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

scratch_actors(id INTEGER PK, actor_key TEXT UNIQUE, name TEXT, category TEXT,
               created_at TEXT, updated_at TEXT)
scratch_aliases(id INTEGER PK, actor_id FK → scratch_actors ON DELETE CASCADE,
                alias TEXT, alias_key TEXT, UNIQUE(actor_id, alias_key))
scratch_categories(name TEXT PK, created_at TEXT)
scratch_moves(id INTEGER PK, created_at TEXT, source TEXT, destination TEXT,
              actor TEXT, category TEXT, work_name TEXT, state TEXT, undone_at TEXT,
              previous_category TEXT, actor_was_new INTEGER)
CREATE INDEX idx_scratch_aliases_key ON scratch_aliases(alias_key);
CREATE INDEX idx_scratch_moves_state ON scratch_moves(state, id);

sync_mappings(id INTEGER PK, name TEXT, source_path TEXT, target_path TEXT,
              enabled INTEGER, auto_sync INTEGER, settle_seconds INTEGER, status TEXT,
              last_source_hash TEXT, last_sync_at TEXT, last_check_at TEXT,
              last_error TEXT, last_run_id INTEGER, created_at TEXT, updated_at TEXT,
              UNIQUE(source_path, target_path))
sync_runs(id INTEGER PK, mapping_id FK → sync_mappings ON DELETE CASCADE,
          trigger TEXT, status TEXT, started_at TEXT, finished_at TEXT,
          source_hash TEXT, counts_json TEXT, error TEXT, trashed INTEGER)
CREATE INDEX idx_sync_runs_mapping ON sync_runs(mapping_id, id);
```

- 批次状态：`applied`、`undone`、`partially_undone`、`archived`。
- 条目状态：`applied`、`reverted`。失败与冲突不写入条目；批次上的 `failed` 只是当次统计。
- 时间统一存 UTC ISO-8601，UI 转为本地时间。
- `SCHEMA_VERSION = 5`；`PRAGMA user_version = 5` 标记 schema；`journal_mode=WAL`。v3 → v4 新增 `scratch_*`，v4 → v5 新增 `sync_*`，原表结构不变；`CREATE TABLE IF NOT EXISTS` 使旧库原地升级。
- 打开数据库时执行幂等清理：`DROP TABLE IF EXISTS metadata_cache` 与 `DELETE FROM settings WHERE key = 'mdcx'`，用于移除 v3.0 试验版本遗留的刮削缓存与配置。历史、规则、选项与 `last_folder` 不受影响。对应测试见 `StoreTests.test_legacy_mdcx_cache_is_removed_on_open`。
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
| POST | `/api/history/<id>/undo` | 撤销指定批次或其 `entry_ids` 中的条目（批次必须是最新未撤销批次）；响应含刷新后的计划 |
| GET | `/api/scratch/state` | 演员归类设置、类别、演员词典 / 档案与最近移动 |
| POST | `/api/scratch/config` | 校验并保存素材库 / 待归类目录，学习现有布局 |
| POST | `/api/scratch/scan` | 扫描作品、识别演员并签发海报 / 视频预览 URL |
| POST | `/api/scratch/organize` | 将一个作品文件夹移到 `素材库/大类/演员/原名` |
| POST | `/api/scratch/moves/<id>/undo` | 单独撤销一条归类移动 |
| POST | `/api/scratch/settings` | 更新 `nsfw_blur` / `hover_video` |
| POST | `/api/scratch/aliases` / `/aliases/remove` | 添加 / 移除演员别名 |
| POST | `/api/scratch/categories` | 新建自定义大类 |
| GET | `/api/sync/state` | 同步映射、最近运行、默认值与后台 watcher 状态 |
| POST | `/api/sync/mappings` | 新建源根 → `.strm` 目标根映射 |
| PATCH | `/api/sync/mappings/<id>` | 更新名称 / 稳定窗口 / 自动与启用开关（路径不可变） |
| POST | `/api/sync/mappings/<id>/plan` | 只读镜像计划（写入 / 更新 / 回收） |
| POST | `/api/sync/mappings/<id>/run` | 立即同步；`confirm_empty_source` 为空源强制确认 |
| POST | `/api/sync/notify` | MDCx 退出钩子：`{"mapping_id": ...}` 立即触发 |
| POST | `/api/sync/mappings/<id>/delete` | 删除映射配置（不动源 / 目标文件） |
| GET / HEAD | `/media/<signed-token>` | 读取签名授权的图片 / 视频；支持单 Range，无需 API 令牌但不能伪造 |
| GET | `/api/fs/roots` | 磁盘根、主目录、常用目录 |
| GET | `/api/fs/list?path=` | 浏览子目录（最多 500 个） |
| POST | `/api/open-folder` | 在系统文件管理器中打开目录 |
| POST | `/api/test-name` | 用当前规则试算一个名称 |
| POST | `/api/migrate` | 导入 v1 数据 |

错误统一为 `{"error": {"code": "...", "message": "..."}}`，HTTP 状态区分 400 / 403 / 404 / 409 / 413 / 500。`not_latest` 会附带 `blocking_batch_id`。原 v3.0 的 `/api/mdcx/*`、`/api/scrape*` 与 `/api/metadata` 路由已删除，访问这些路径返回 404；`/api/bootstrap` 不再包含 `mdcx_config`，并有测试锁定这一行为。

媒体元素无法附带 `X-Purifier-Token`，因此归类接口返回的媒体 URL 使用 `media_secret` 签名的短时票据，显式授权单个图片 / 视频路径；`/api/scratch/state` 等其它接口仍必须带令牌。票据 6 小时过期，过期或签名不符返回 403；`/media` 支持 `Range: bytes=a-b` 并返回 206 / Content-Range，非法范围返回 416。

静态资源不经过 API 路由，也不需要令牌；入口 HTML 通过 `<meta name="purifier-token">` 注入令牌，前端读取后放入 `X-Purifier-Token`。令牌不会作为独立脚本 URL 暴露（避免被其他页面用 `<script src>` 窃取）。

## 8. 前端架构与设计系统

### 8.1 WebUI

- **无构建步骤**：ES Modules + 原生 CSS，随 Python 包一起分发；无 Node、无第三方运行时。
- **状态容器**：`main.js` 持有唯一 `state`（计划、筛选、手动覆盖、排除集合、弹窗、主题等）；所有交互通过统一动作修改并 `render()`。
- **纯视图**：`views.js` 只接收 state 并返回 HTML 字符串；`esc()` 统一转义所有文件名与路径，避免把文件名当 HTML 注入。
- **事件委托**：document 级 `click / change / input / keydown / submit`，`data-action`、`data-input`、`data-change` 驱动；重渲染不丢事件。
- **焦点与滚动**：重渲染时保留主区域滚动位置；搜索框与行内编辑通过 `state.focus` 恢复焦点 / 选区；进入动画只在首次加载与路由切换时播放。
- **路由**：`#/overview`、`#/workbench`、`#/scratch`、`#/sync`、`#/history`、`#/rules`、`#/settings`；默认进入概览。应用外壳含顶栏品牌 / 本地模式胶囊 / 主题按钮、圆角画布与底部状态栏。导航中没有刮削入口；`scratch` 是本地演员归类页，`sync` 是 MDCx → `.strm` 同步页。
- **概览页**：纯重命名工作流——原文件 → 番号净化 → 冲突检查 → 安全重命名；右侧是当前文件夹与规则概览，下方是最近整理与安全保护。
- **整理页**：逐字差异高亮、状态胶囊、手动改名与全局重置；表头复选框只选择当前筛选下可重命名的项目；底部固定操作栏显示已选数量与 `Ctrl+Z` 提示。
- **演员页**：配置栏、扫描统计、模糊 / 动态预览开关、作品卡片、最近归类（逐条撤销）与可折叠演员词典 / 自定义大类。`scratch.js` 只渲染 HTML；事件与 API 状态在 `main.js`。卡片海报表单、演员输入、大类选择与「或新建大类」输入会实时保存到前端草稿；归类前经确认弹窗展示完整目标路径。
- **预览 / 播放 / 模糊**：海报悬停时显示浮层并等待约 420ms，已揭晓且开启 `hover_video` 时从视频约 22%–50% 的确定性位置开始，静音循环约 8 秒片段并更新进度条；预览浮层展开后可以把指针移入其中继续观看，移出「海报 + 预览浮层」会清理所有悬停视频的源并重置状态。点击海报 / 播放打开弹窗。`nsfw_blur` 默认开启，遮罩拦截点击且悬停不解除；逐项显示、`hide all`、90 秒定时自动恢复。媒体通过签名 `/media` URL 读取，视频元素在揭晓前不设置 `src`。
- **同步页**：映射表单（名称、源根、目标根、稳定窗口、自动 / 启用开关、目录浏览）、watcher 状态与安全提示、映射卡片（状态、上次同步 / 检查、最近错误、内联稳定窗口、开关、预览 / 删除）、计划弹窗（`.strm` / 元数据写入与回收明细、空源强制确认）和最近运行记录。`sync.js` 只渲染；`main.js` 负责状态、API、草稿与确认弹窗。
- **设计语言（Crossbow 风格）**：参考 Crossbow 桌面客户端的视觉体系（MIT）——chrome 顶栏、圆角内容画布、扁平描边面板、紧凑 13px 文字、等宽番号、长春花蓝（periwinkle）强调色；深色模式使用浅色主按钮。系统字体栈，无外部字体 / CDN / 图片请求。
- **可访问性**：语义化按钮与表单标签、可见的 `:focus-visible`、`aria-hidden` 图标、`prefers-reduced-motion`、移动端网格重排；原生 checkbox / details。
- **主题**：`auto / light / dark`，存于 `localStorage`，`auto` 跟随 `prefers-color-scheme`。
- **启动健壮性**：`assets/guard.js` 在模块加载前显示未捕获错误；`index.html` 的启动占位使用原版图标。

### 8.2 PyQt5 桌面 GUI

- **入口与依赖**：`python run.py gui`（或 `run_gui.cmd` / `run_gui.sh`）；只有 GUI 需要 PyQt5，`pyproject.toml` 把它放在可选依赖 `gui` 中。核心测试不会 import PyQt5。
- **原生组件**：`QMainWindow` + 顶部 chrome 导航栏 + `QStackedWidget` 五个滚动页面 + 自绘状态栏；表格使用 `QTableWidget`，规则 / 历史 / 设置使用原生控件。外观通过 `gui/theme.py` 的 QSS 与 `QPalette` 统一控制。
- **与 Web 一致的设计令牌**：`DARK` / `LIGHT` 色板在 `gui/theme.py` 中镜像 Web 的 CSS 变量；背景 `#1a1c21`、面板 `#23262d`、描边 `#343840`、强调 `#b7b4ed`，浅色主题对应 Crossbow 浅色值。启动时显式加载 Windows 字体（Segoe UI、Microsoft YaHei UI、Consolas、Segoe UI Symbol），使离屏渲染也稳定。
- **复用后端**：整理页调用 `build_plan` / `apply_plan` / `undo_batch`；历史、规则、迁移直接走 `Store` / `migrate`；没有后台 worker 或轮询线程，因为已不存在耗时的刮削任务。GUI 中不复制任何规则。
- **批量操作**：整理页提供「全选可重命名」「取消选择」「重置手动修改（N）」，作用于当前筛选 / 搜索后可见的行，并在统计变化时更新可用状态。
- **主题**：仅 `dark` / `light`，保存在 SQLite 设置键 `gui_theme`；切换时重新 `apply_theme` 并刷新概览、历史与当前预览。
- **图标**：窗口与品牌图标使用从旧版 `FileRenamer.exe` 资源提取的 256×256 原图；`icon.ico` 含 16–256 多尺寸。

## 9. 测试策略

`tests/` 使用标准库 `unittest`，不依赖浏览器或第三方包：

| 文件 | 覆盖 |
| --- | --- |
| `test_rules.py` | 规范格式、前缀 / hhb、附属文件、part / CD、FC2-PPV（多种写法、字幕、幂等、文件夹）、噪声词、非法字符、自定义规则顺序与幂等、Unicode、目标校验 |
| `test_planner.py` | 目标已存在、批内重复、手动覆盖、覆盖冲突、大小写、递归、文件夹模式、跳过规则（含 Windows 隐藏 / 系统属性）、链式改名阻断 |
| `test_history.py` | 应用 / 撤销往返、冲突跳过、手动改名、大小写、LIFO、被占用 / 缺失、存档不可撤销、自定义规则、递归、逐条撤销 / 部分撤销后继续 / 单条冲突隔离 / 跨批次阻断；Store 设置 / 规则 / 排序；旧 MDCx 缓存表与设置的自动清理 |
| `test_api.py` | 令牌、错误令牌、Host 校验、静态资源与穿越、CSP / 安全头、预览 / 应用 / 撤销、409、路径穿越 id、设置、规则、试算、目录浏览；已移除 MDCx 路由返回 404 且 bootstrap 不含 `mdcx_config` |
| `test_scratch.py` | 乱序 / 全半角 / 片假名 / 中文别名 / 错字识别、并列候选、无候选、从素材库学习、首次归类与新大类、别名解析复用演员目录、`演员名/作品/视频` 两级布局（目录线索、字面名保留、未知演员按需确认、extras 不重复、深层不展开）、移动、拒绝非法路径 / 覆盖 / 跨类、逐条归类撤销与学习回退 |
| `test_scratch_api.py` | 归类配置 / 扫描 / 移动 / 撤销接口、设置、别名 / 大类、恶意路径、签名媒体完整与 Range 读取、416、令牌边界、整理历史的逐条撤销接口 |
| `test_sync.py` | 源 / 目标快照与 `.strm` 生成、元数据复制与跳过未变文件、目录 / 文件改名删除、类型冲突回收、空源保护与强制、临时 / 隐藏文件忽略、目标冲突、陈旧计划、回收站保留期；映射 CRUD、基线、稳定窗口重置、离线后补同步、自动空源阻止 |
| `test_sync_api.py` | 同步映射 CRUD、预览 / 执行、手动建立基线、旧 `.strm` / 图片回收、空源阻止与强制、完成信号、错误码和删除 |
| `test_migrate.py` | 两种历史格式、v1 设置映射、规则合并去重、幂等、覆盖开关、异常目录 |
| `test_paths.py` | 路径规范化、CloudDrive / 虚拟卷重试与 `serve --folder` |

Windows 本地运行时测试目录放在仓库下的 `.tmp/`（见 `tests/support.py`），规避 Python 3.12 `tempfile` 在受控令牌下创建的受限 ACL；与产品代码无关。

此外有两个**不进入 unittest 计数**的可选冒烟脚本：

- `node scripts/check_views.mjs`：用真实 `renderShell()` 渲染 56 种状态（在演员归类、模糊 / 揭晓、海报 / 播放器弹窗、移动撤销和逐条撤销确认之外，新增同步页面、基线、计划弹窗、空源阻止与删除确认）；检查模板错误、`app-frame` 壳结构、`undefined` / `[object Object]` / `NaN` 泄漏，并验证 `includedRows` / `filteredRows` 纯函数。只使用 Node 内置能力。
- `python scripts/check_gui.py`（需要 PyQt5）：在离屏 Qt 中创建一次性数据库与演示目录，验证五个页面、主题切换、整理预览、批量选择与手动重置、GUI 重命名应用与历史撤销、设置保存；同时保存 7 张 1440×920 截图，并用 `QTest.qWait` 驱动事件循环。

真实浏览器端到端检查不在仓库 unittest 中。v3.2.0 已用本地 Chrome 验证 WebUI 的整理页与演员页；v3.3.0 以本地 Chrome + 真实后台服务验证「添加映射 → 预览计划 → 手动建立基线 → 源目录新增文件 → watcher 在稳定窗口后自动同步到 `.strm` 目标」，并检查页面无应用错误。

## 10. 有意取舍与已知限制

- **不移植删除 / 提权 / 解压**：它们会破坏“不删除、可撤销”的承诺；保留在 `legacy/v1/` 作为参考。媒体预览 / 播放只作为 WebUI 演员页的本地辅助，不扩展成独立媒体播放器。
- **`Navigater.py` 仅整合本地归类流程**：演员归类、类别学习、词典与移动已重写进 `scratch/`；资料抓取、头像下载、外部站点查询仍不迁移，应用继续不发起出站请求。PyQt5 GUI 尚未增加演员页与视频预览。
- **演员归类的边界**：只支持 `作品/视频` 或 `演员/作品/视频` 两种输入层级，更深层不展开；只做同卷 rename，跨卷拒绝；一个演员当前只属于一个大类，已有演员改类会被 409 拦截；离线别名无法覆盖所有中文译名，需要用户维护词典。
- **MDCx 完成识别采用稳定快照而非日志解析**：外部 MDCx 的版本 / Docker / NAS 部署没有统一可用的退出事件或日志格式；watcher 以源文件树稳定窗口检测写入结束，首次必须手动基线，空源自动阻止，外部脚本可用 `sync notify` 精确触发。该方式不能识别只改内部状态而未落盘的任务；轮询对超大目录有持续 I/O 成本。
- **`.strm` 同步边界**：目标根必须专用，旧目标内容会进根内回收站（30 天）；隐藏 / 临时文件忽略；跨系统路径不转换；`.strm` 内容为原始绝对路径，不支持 `file://` 或 URL 模板；同步失败不做整体事务回滚，依靠回收站与重新同步恢复；PyQt5 GUI 尚未新增同步页。
- **文件夹模式只处理当前目录**：嵌套文件夹同时改名需要自底向上重排路径，风险高、收益低；文件模式可递归。
- **扫描上限 5000**：一次渲染与核对 5000 行仍然可控；更多请选择更具体的目录。上限常量位于 `core/scanner.py`。
- **同名比较始终大小写不敏感**：优先保护 Windows / macOS 默认文件系统；在大小写敏感的 Linux 上会偏保守（可能把仅大小写不同的两个现有文件视为冲突）。
- **硬链接回退**：少数文件系统不支持硬链接时，POSIX 文件走“存在性检查 + rename”；Windows 的 rename 本身不会覆盖。并发外部进程同时创建同名文件属于极小概率竞态。
- **路径规范化是词法的，不解析符号链接或卷的真实路径**：`normalize_path()` = 展开环境变量 / `~` + `abspath` + `normpath`。这是为了兼容 CloudDrive（115 / 百度网盘 / Google Drive 挂载）等虚拟卷——它们能正常 `scandir`，但 `Path.resolve()` 会抛出 `WinError 1005`（此卷不包含可识别的文件系统）。目录枚举仍基于真实句柄；对暂时未就绪的卷（WinError 21 / 53 / 64 / 1005 / 1231）最多重试 3 次，仍失败时返回可操作的中文提示。
- **隐藏 / 系统过滤依赖平台属性**：非 Windows 平台只看点号开头与系统文件名；`st_file_attributes` 不存在时不会误跳过普通文件。
- **FC2 识别范围**：只识别 `FC2` 后跟可选 `PPV` 与 3–9 位数字的形式；其他厂牌继续走通用模式。数字不会被补零或截断。
- **单用户工具**：没有账户体系；安全模型建立在“默认只绑定回环 + 随机会话令牌 + Host 校验 + 不提供 CORS”上。Docker 远程监听必须由用户显式开启；IP 直连或白名单域名并不等于用户认证，不能把端口直接暴露到公网，应只用于可信局域网，或放在带认证的反向代理 / VPN 后。
- **两个前端不保证同时长写**：SQLite 短事务可以串行化，但二者是单用户工具；不建议同一时刻在两个界面里并发修改同一批数据。
- **GUI 是可选依赖**：PyQt5 不随核心安装；`run_gui.cmd` 会探测常见 Python，但仍需要至少一个装有 PyQt5 的解释器。GUI 只支持深 / 浅两档主题，WebUI 额外支持跟随系统。
- **已移除的元数据功能不会回归**：v3.1 不提供刮削、元数据缓存或外部引擎设置；只保留重命名核心。若未来重新引入，应作为独立可选模块并重新评审依赖与网络边界。

## 11. 后续扩展点

- 新内置规则：在 `core/rules.py` 的管线中增加纯函数步骤，并在 UI 的规则说明里补充开关（若需要）。
- 新扫描过滤：在 `core/scanner.py` 中集中实现，并同步更新 `test_planner.py` 的跳过用例。
- 新存储字段：修改 `storage/store.py` 的 `_SCHEMA` 并按 `PRAGMA user_version` 写迁移。
- 新命令：在 `__main__.py` 注册子命令，业务放在 `operations.py` 或新模块；不要在 CLI 层复制规则。
- 新 Web 前端视图：在 `views.js` 增加纯函数，在 `main.js` 的 `routeFromHash` / `handleRouteChange` / 动作表中登记；在 `scripts/check_views.mjs` 增加对应状态。
- 新 GUI 页面 / 动作：在 `gui/app.py` 实现页面并注册到 `NAV_ITEMS` / `page_instances`，在 `scripts/check_gui.py` 增加离屏断言。若引入耗时操作，应使用后台线程，避免阻塞事件循环。
- 批量操作语义：沿用“只作用于当前筛选后可见行”的约定，并在 Web 视图、GUI 与测试中保持一致。
