# MDCx 源目录 → `.strm` 目录同步

本功能把 MDCx 处理后的源目录当作唯一真源，将目录结构和元数据单向镜像到一个 `.strm` 媒体库；源视频在目标中只以 `.strm` 文件存在，内容是源文件的绝对路径。

示例：

```text
源（CloudDrive）
/vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified/妻之味/水户香奈/JUL-731 作品

目标（.strm 根）
/vol1/1000/tools/SA/adult/verified/妻之味/水户香奈/JUL-731 作品
```

配置两个**根目录**后，下列相对路径一一对应。不会逐作品配置路径。

## 1. 镜像规则

### 1.1 普通文件

源目录中除视频外的一切普通文件按相同相对路径原样复制到目标，包括：

- `.nfo` 元数据；
- `poster / cover / fanart / thumb` 等图片；
- 字幕；
- 其他附加文件。

复制前先做快速比较：目标文件存在、大小一致且目标 mtime **不早于**源 mtime 时视为未变化；否则计划为更新。这样已有的大型目标库在首次预览时不必把整个库从 CloudDrive / NAS 读一遍；写入采用“目标根回收站内的暂存文件 → `os.replace`”，避免半写文件，`copy2` 会保留源 mtime，之后的计划可直接命中快速判断。若目标文件被外部工具改成“更新”的 mtime，则会按已是最新处理，这是快速比较的有意取舍。

### 1.2 视频 → `.strm`

扩展名命中 `core/rules.py` 的 `PRIMARY_EXTENSIONS`（mp4 / mkv / avi / wmv / mov / ts / m2ts / rmvb / webm / iso 等）的文件被视为视频：

- 目标文件名为**同路径、同文件名主干、扩展名改为 `.strm`**；
- 内容为源视频绝对路径加一个换行，UTF-8 无 BOM；
- 例如源 `.../JUL-731.mp4` → 目标 `.../JUL-731.strm`，内容：

  ```text
  /vol1/.../JUL-731.mp4
  ```

- 目标不复制视频本体。源视频改名 / 移动后，新 `.strm` 指向新路径，旧 `.strm` 进回收站；
- 两个源文件映射到同一个 `.strm`（如 `JUL-731.mp4` 和 `JUL-731.mkv`）时，**整个计划报错拒绝**，不会随意选择一个。

Windows 上写出的路径使用本机绝对路径字符串；POSIX 上为 POSIX 路径。若播放器需要 `file://` 或自定义 URL 前缀，应在后续版本中用显式模板配置扩展，当前不隐式改写。

### 1.3 目录与空目录

源中的目录（包括空目录）都会在目标创建。作品文件夹、演员文件夹、大类文件夹的整体改名，在目标中表现为：

1. 按新相对路径写入 `.strm` 与元数据；
2. 旧的整个目标子树移入回收站；
3. 目标根只保留与新源一致的路径。

### 1.4 删除、改名与旧内容

- 目标中存在、但源快照中不存在的文件 / 文件夹 → 移入回收站；
- 目标中应放文件的路径当前是目录（或相反）→ 先整体移入回收站，再写正确类型；
- 目标符号链接 / 目录联接不会被跟随，若占用期望路径或位于期望路径上，会先把链接自身移入回收站；
- 目标根不应放非镜像内容。映射前请确认它是专用 `.strm` 根；第一次预览会列出将进入回收站的目标旧内容。

## 2. 回收站

```text
目标根/
└─ .purifier-sync-trash/
   └─ 20270102T022000-<10位随机>/
      ├─ _staging/                 # 同步期间临时文件，成功或空时清理
      └─ trash/
         └─ 原相对路径/…             # 被替换 / 删除的旧目标文件或目录
```

- 回收站位于目标根内部，因此移动同卷、快速且不会跨挂载点复制；
- 默认保留 **30 天**，每次实际执行同步时清理更早的批次目录（UTC 时间前缀）；
- 同步过程本身**不永久删除**目标旧内容；
- 回收站和隐藏文件默认不参与镜像快照；
- UI 暂不提供“一键还原”按钮。需要恢复时，手动把 `trash/` 下的内容移回目标对应位置，并先删除或重命名新版本；也可直接用文件管理器操作。

## 3. 触发方式与 MDCx 完成识别

### 3.1 手动

WebUI「同步」页的「预览并同步」先调用只读 `/plan`，弹窗列出将写入 / 更新的 `.strm`、元数据和将进入回收站的路径；确认后调用 `/run`。

CLI：

```bash
javpurifier sync preview 1
javpurifier sync run 1 --yes
```

`run` 会重新生成最新计划，不信任 CLI / API 预览时缓存的旧计划。

### 3.2 自动（后台文件树稳定检测）

MDCx 的实际外部行为是：读取源目录 → 写 NFO / 图片 → 重命名、移动文件 → 清理空目录，期间还可能写临时文件。不同版本 / Docker / NAS 部署没有稳定的进程退出事件或统一日志格式。因此自动触发**不依赖中文日志或进程名**，而依据源目录的可见文件树：

1. 后台 `SyncWatcher` 每 `JAVPURIFIER_SYNC_POLL_SECONDS` 秒（默认 5 秒）扫描每个启用且 `auto_sync=true` 的映射源目录，记录规整后的相对路径、类型、文件大小与 mtime_ns，计算 SHA-256 快照；
2. 快照与上次观察不同 → 进入 `pending`，记录 `dirty_since`；
3. 继续观察：任何再次变化都重置 `dirty_since`，即**稳定窗口重新计时**；
4. 在 `settle_seconds`（默认 20 秒）内没有任何变化，且映射已有成功基线 → 调用与手动相同的 `run(trigger="auto")`；
5. 同步完成 → 保存新快照哈希为基线；若源又变化，watcher 会看到新哈希与已应用哈希不同并再次计时。

快照忽略：

- 隐藏条目（`.` 开头）；
- `.DS_Store`、`Thumbs.db`、`desktop.ini`、`@eaDir`、`#recycle`、系统卷目录等；
- 未完成 / 临时后缀：`.tmp / .temp / .part / .partial / .crdownload / .download / .filepart / .aria2 / .downloading / .lock`，以及 `~` 结尾的文件；
- 符号链接与目录联接。

因此 MDCx 写 `poster.jpg.tmp`、`X.nfo.part` 或逐步改名不会误触发；连续的改名 / 写入会不断重置计时。

### 3.3 首次基线保护

每个映射的 `last_source_hash` 初始为空。watcher 在空基线时只记录 `baseline_required`，**不会自动同步**，更不会仅凭第一次观察自动清空目标。必须先完成一次成功的手动同步（或显式 `notify`）建立基线，之后自动模式才生效。

这避免：

- 刚配置错源根 / 目标根时把错误目录当成“删除”；
- 应用首次启动看到不完整目录就清理目标；
- 目标根误指到无关 `.strm` 库。

服务重启后，watcher 会把当前源快照与数据库中上次成功哈希比较；若停机期间 MDCx 已完成变化，会在稳定窗口后自动补同步。若从未成功同步过，仍保持 `baseline_required`。

### 3.4 完成信号钩子（精确触发）

如果外部脚本 / Docker 调度器能够精确获知 MDCx 进程退出，可在退出后调用：

```bash
javpurifier sync notify 1
```

或本机 API：

```http
POST /api/sync/notify
X-Purifier-Token: <当前页面注入的会话令牌>
Content-Type: application/json

{"mapping_id": 1}
```

`notify` 会立即执行一次同步（`trigger="notify"`），不经过稳定窗口；它仍受空源保护、路径校验和冲突拒绝约束。适合用户自己写 `MDCx && javpurifier sync notify 1` 的包装脚本，而不是假设所有 MDCx 部署都有相同结束日志。

## 4. 防误操作与边界

| 保护 | 行为 |
| --- | --- |
| 源 / 目标根必须已存在且是目录 | 缺失不自动创建，防止目标挂载未就绪时写到错误位置 |
| 源 / 目标不能相同或互相包含 | `path_overlap` 拒绝 |
| 自动首次空基线 | 只记录 `baseline_required`，不执行 |
| 源目录没有文件而目标非空 | `empty_source_blocked`；自动返回 `blocked`，手动需 `--confirm-empty-source` / UI「仍强制同步」 |
| 映射路径唯一 | 同一源 / 目标根不重复添加 |
| 目标根缺失（运行中） | 状态 `error`，不自动创建，不清理 |
| 两个源视频映射同一 `.strm` | 计划整体 `target_collision`，不做部分操作 |
| 目标类型冲突（文件挡目录 / 目录挡文件） | 先整体移入回收站，再写入期望类型 |
| 目标符号链接 / 联接 | 不跟随；占用期望路径时链接本身进回收站 |
| 源目录符号链接 / 联接 | 跳过，不递归出源根 |
| 计划后源快照变化 | `apply_sync` 比对源哈希，报 `source_changed`，不执行 |
| 回收站清理 | 只删除目标根 `.purifier-sync-trash` 下超过保留期的时间前缀目录 |

## 5. 存储

数据库 schema 升至 **v5**：

```sql
sync_mappings(
  id PK, name, source_path, target_path, enabled, auto_sync, settle_seconds,
  status, last_source_hash, last_sync_at, last_check_at, last_error, last_run_id,
  created_at, updated_at, UNIQUE(source_path, target_path)
)

sync_runs(
  id PK, mapping_id REFERENCES sync_mappings ON DELETE CASCADE, trigger, status,
  started_at, finished_at, source_hash, counts_json, error, trashed
)
CREATE INDEX idx_sync_runs_mapping ON sync_runs(mapping_id, id);
```

`trigger` 为 `manual / auto / notify`；运行状态：`running / succeeded / failed / blocked`；映射状态：`baseline_required / idle / pending / syncing / error / blocked / manual`。删除映射会删除其运行记录，但**不会删除源 / 目标文件或回收站**。

`create_server(..., watch_sync=True)` 默认启动后台 watcher；`server_close()` 停止它。`JAVPURIFIER_SYNC_POLL_SECONDS` 调整轮询间隔。API 测试与离线脚本可使用 `watch_sync=False`。

## 6. HTTP API

所有 `/api/*` 需要 `X-Purifier-Token`。

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/api/sync/state` | 映射、最近运行、默认值、watcher 运行状态与轮询间隔 |
| POST | `/api/sync/mappings` | 新建 `{name, source_path, target_path, settle_seconds, auto_sync, enabled}` |
| PATCH | `/api/sync/mappings/<id>` | 修改 `name / settle_seconds / auto_sync / enabled`（路径不可变） |
| POST | `/api/sync/mappings/<id>/plan` | 只读预览计划 |
| POST | `/api/sync/mappings/<id>/run` | 立即同步；body `{"confirm_empty_source":true}` 才强制空源 |
| POST | `/api/sync/notify` | MDCx 完成钩子：`{"mapping_id":1}` |
| POST | `/api/sync/mappings/<id>/delete` | 删除映射配置（不动文件） |

归类 / 同步错误会以 `{"error":{"code","message",...}}` 返回。`target_missing` / `source_missing` 为 404；`empty_source`（底层强制应用）、`source_changed` 为 409；`path_overlap` / `not_a_directory` / `target_collision` 为 400；映射不存在 404。

## 7. WebUI 与 CLI

- WebUI 顶部导航新增「同步」；表单确认源 / 目标根、稳定窗口、自动 / 启用开关；卡片展示状态、上次同步、最近检查、最近错误；「预览并同步」弹窗区分 `.strm` / 元数据、写入 / 更新与回收，空源时只提供明确的「仍强制同步」。
- CLI：

  ```bash
  javpurifier sync list
  javpurifier sync add --name "主库 → adult" --source ... --target ... --settle 20 --auto
  javpurifier sync set 1 --settle 30 --auto       # 或 --no-auto / --no-enabled
  javpurifier sync preview 1
  javpurifier sync run 1 --yes [--confirm-empty-source]
  javpurifier sync notify 1
  javpurifier sync remove 1
  ```

  `sync` 不带子命令等价于 `sync list`。非交互 `run` 必须 `--yes`。`notify` 不需要 `--yes`（它本来就是给 MDCx 完成钩子使用的显式触发）。

## 8. 测试与验证

- `tests/test_sync.py`：初始 `.strm` 与元数据、内容一致时跳过、目录 / 视频改名、元数据改名 / 删除 / 更新、类型冲突回收、空源阻止及人工强制、临时 / 隐藏文件忽略、同主干视频冲突、陈旧计划拒绝、回收站保留期、映射 CRUD、基线、稳定窗口重置、MDCx 连续写入计时、完成后自动、空源自动阻止、缺失 / 重叠根拒绝。
- `tests/test_sync_api.py`：API 映射 CRUD、预览、手动运行、自动清理旧 `.strm` / 图片、空源计划与强制、完成信号、校验错误和删除。
- 视图冒烟新增 8 种同步状态（加载、空态、已配置、待基线、错误、计划、空源阻止、删除确认）。
- 本地 Chrome + 真实后台服务验证：页面 -> 预览计划 -> 手动建立基线 -> 源目录新增文件 -> watcher 在稳定窗口后自动同步到目标；页面无错误。

真实运行时源 / 目标在 PowerShell 测试里是本地目录；NAS 上同样的相对路径逻辑适用于 `/vol1/...` POSIX 根。`.strm` 绝对路径跟随运行同步的操作系统 / 挂载视图。

## 9. 已知边界

- **不解析 MDCx 内部数据库 / 日志**：只观察源文件树；如果 MDCx 尚未落盘（只更新内部状态），不会触发。若 MDCx 长时间在写某个文件但不改变大小 / mtime，稳定窗口仍可能误判；默认 20 秒可按环境调大。
- **轮询而非 inotify**：每隔 poll 秒扫描整个源树，文件数量很大时会有持续 I/O；可为不需要自动的映射关闭自动同步。watcher 上限 100000 个条目。
- **路径不可热修改**：修改路径需删除映射后重新添加（目标数据不受影响）。
- **没有同步撤销事务**：同步中失败可能已经替换部分新文件；旧文件仍在回收站，重新同步可修正。回收站自动清理超过保留期的批次。
- **元数据采用快速比较而非逐字节校验**：大小一致且目标 mtime 不早于源时视为未变化。若目标被外部工具改写并带上了更新的 mtime，或源内容变化但 mtime 没有前进，这种变化不会被发现；需要强制重传时，可删除目标对应文件（会按新增重新复制），或让目标 mtime 早于源后重新预览。`.strm` 仍始终逐字节比较。
- **忽略隐藏 / 临时文件**：源中的 `.nomedia` 等点号文件不会镜像；这是为避免系统垃圾参与同步的有意取舍。若需要保留某个隐藏标记，请改为非隐藏名称或关闭相关保护。
- **`.strm` 内容为原始路径**：不做 URL 编码、不转 `file://`，也不做前缀重写；播放器若需要 URI 形式需后续增加模板选项。
- **目标根必须专用**：任何不在源快照中的目标内容都会被当作旧内容移入回收站（忽略系统 / 隐藏文件除外）。不要把家庭照片等无关目录作为目标根。
- **PyQt5 GUI 尚未新增同步页**：WebUI、CLI、HTTP API 与后台 watcher 已覆盖；GUI 仍是五个页面。
- **跨系统路径差异**：在 Linux 上同步时 `.strm` 写 POSIX 源路径；把目标同步到另一台 Windows 播放器并不能自动转换盘符 / 挂载点。这需要自定义 `.strm` 路径前缀模板，当前不做。
