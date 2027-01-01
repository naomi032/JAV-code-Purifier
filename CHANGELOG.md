# 更新日志

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本遵循语义化版本。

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

[2.0.0]: https://github.com/naomi032/JAV-code-Purifier/releases/tag/v2.0.0
