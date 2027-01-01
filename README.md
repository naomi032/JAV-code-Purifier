# JAV Code Purifier · 番号净化器

> 本地优先的媒体文件名整理器。先把杂乱的文件名变成统一的番号格式，看到结果后再决定是否应用。

一次彻底的重构（v2）：从两个互相矛盾的 tkinter 单文件脚本，演进为 **零第三方依赖的 Python 包 + 本地 Web 界面 + 可脚本化的 CLI**。默认不上传、不联网、不修改文件内容，只做重命名；冲突提前拦住，每一批操作都可以整批撤销。

![浅色模式首屏](docs/screenshots/hero-light.png)

![深色模式下的整理工作台](docs/screenshots/workbench-dark.png)

## 这个版本解决了什么

| v1 的问题 | v2 的做法 |
| --- | --- |
| `JAV-code-Purifier.py` 与 `rename_rules.py` 两套规则不一致，后者甚至没被主程序引用 | 唯一的纯函数规则引擎 `core/rules.py`，Web、CLI、测试共用 |
| 规则、状态、UI 全部耦合在一个 394 行的 tkinter 类里 | 领域规则 / 扫描计划 / 存储 / 操作 / Web / UI 分层 |
| beta 单文件 2798 行，缺依赖清单，含未实现按钮和提权删除 | 只保留可验证的核心能力，去掉破坏性功能，其余归档到 `legacy/v1/` |
| 历史只有 `[旧名, 新名]`，撤销依赖“当前选中的文件夹” | SQLite 批次历史记录目录、时间、每条路径；严格后进先出撤销 |
| 没有冲突检测，可能重名、失败或互相覆盖 | 计划阶段检测目标已存在、多个项目同名、非法/保留名 |
| README 引用了不存在的 `requirements.txt` 与 `LICENSE` | 真的没有第三方依赖；MIT `LICENSE` 已补齐；79 项自动化测试 |

## 特性

- **先预览，再动手**：原名称与新名称逐字高亮对比，实时统计「将重命名 / 需处理 / 保持不变」。
- **冲突拦截**：目标已存在、多个项目会得到同一名称、系统保留名、超长名称都会在应用前被标记。
- **手动改名**：对任意一行点击铅笔即可改目标名称；恢复推荐名称只需一键。
- **整批撤销**：每批重命名写入本地历史（含目录、时间、逐条路径），最近一批可整批还原；严格按批次后进先出。
- **规则可控**：4 个内置开关（清理下载前缀、移除 hhb、数字补零、清理装饰）+ 有序的自定义规则（前缀 / 后缀 / 替换），并附带规则试算。
- **本地优先**：只监听 `127.0.0.1`，无外部字体 / CDN / 分析 / 遥测；规则与历史保存在本机 SQLite。
- **现代界面**：浅色 / 深色 / 跟随系统，响应式布局，键盘可用（`Ctrl/⌘+O` 选文件夹、`Enter` 保存行内编辑、`Esc` 关闭、`Ctrl/⌘+Z` 撤销最近一批）。
- **零第三方依赖**：只需要 Python 3.9+ 标准库，无需 tkinter、Node 或 npm 构建。
- **CLI 与迁移**：`plan / apply / undo / history / migrate` 可用于脚本；`migrate` 可导入 v1 的 `config.ini`、`state.json`、`custom_rules.json`、`history.json`。

![浅色模式下的整理工作台](docs/screenshots/workbench-light.png)

## 快速开始

要求：**Python 3.9 或更高版本**。不需要安装任何第三方包。

### 方式 A：直接运行（零安装）

```text
Windows：双击 run.cmd，或在终端运行
    run.cmd

macOS / Linux：
    python3 run.py

任何平台也可以：
    python run.py
```

程序会启动本机服务并自动打开浏览器（默认随机端口）。终端里会打印实际地址，例如 `http://127.0.0.1:54321/`；按 `Ctrl+C` 停止。

想换端口或不自动打开浏览器：

```text
python run.py serve --port 8765 --no-browser
```

设置并记住默认整理的文件夹（下次启动自动打开；之后在界面里选择文件夹也会自动记住）：

```text
python run.py serve --folder "L:\115\集散"
```

> **CloudDrive / 115 网盘 / 网络磁盘**：这类虚拟卷可以正常列出目录，但 `Path.resolve()` 可能报
> `[WinError 1005] 此卷不包含可识别的文件系统`。v2 已不再对用户路径调用 `resolve()`（改用词法规范化），
> 并在首次读取时对“卷暂时未就绪”自动重试最多 3 次。如果仍提示该错误，请先在文件资源管理器中打开一次
> 对应盘符、确认挂载完成，然后重试。`--folder` 指定的目录必须当前可读才会写入默认值。

> Windows 若提示找不到 `python`，请直接用 `py -3 run.py`；`run.cmd` 也会在找不到 `python` 时自动尝试 `py -3`。也可以在安装 Python 时勾选 “Add python.exe to PATH”。`run.cmd` 支持通过环境变量 `PYTHON` 指定解释器。

### 方式 B：pip 安装

```bash
python -m pip install -e .
javpurifier
```

`pyproject.toml` 不声明任何运行时依赖。

## 使用流程

1. 点击 **选择文件夹**，在应用内的目录浏览器里进入目标文件夹（也可以直接粘贴绝对路径）。
2. 等待预览生成。默认整理**当前目录下的文件**，可切换为「文件夹」或勾选「包含子文件夹」。
3. 检查每一行：
   - 绿色高亮是新增/变化的部分，红色高亮是被替换掉的部分；
   - 状态为「名称冲突 / 名称无效」的行不会被应用，需要修改冲突或手动改名；
   - 点击右侧铅笔可以手动修改目标名称，点击撤销箭头恢复推荐名称；
   - 用复选框取消不想处理的行。
4. 点击底部 **应用重命名（N）**，在确认弹窗里核对数量与提示后执行。
5. 结果弹窗会列出成功 / 失败 / 跳过的数量；如需要，点击 **撤销本次重命名** 可立即还原。
6. 所有批次都在「历史」页；只有最近一个仍生效的批次可以撤销，部分失败时会在历史详情里列出。

### 界面预览

| 选择文件夹 | 确认应用 | 历史记录 |
| --- | --- | --- |
| ![文件夹选择器](docs/screenshots/folder-picker-dark.png) | ![确认应用重命名](docs/screenshots/apply-confirm-dark.png) | ![历史记录](docs/screenshots/history-dark.png) |

| 规则与试算 | 设置与旧版迁移 |
| --- | --- |
| ![规则页面](docs/screenshots/rules-dark.png) | ![设置页面](docs/screenshots/settings-dark.png) |

## 内置规则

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
- **可开关**：清理下载前缀、移除 `hhb`、数字补零、清理装饰（见「规则」页或工作台顶部的规则条）。
- **自定义规则**：按从上到下的顺序追加；前缀 / 后缀只会出现一次（重复应用结果不变）；替换为字面量查找替换。若「替换为」包含「查找内容」，重复应用可能继续变化，页面里也有提示。

完整算法、边界情况与空白字符处理见 [docs/RULES.md](docs/RULES.md)。

## 命令行

```text
python run.py plan  "D:\Media\Library"                 # 只预览，不修改
python run.py apply "D:\Media\Library"                 # 预览 + 确认后执行
python run.py apply "D:\Media\Library" --yes           # 脚本中免确认
python run.py undo                                     # 撤销最近一批
python run.py history --limit 10                       # 查看历史
python run.py migrate "D:\old\JAV-code-Purifier"       # 导入 v1 数据
python run.py --version
```

常用参数：`--scope files|folders`、`--recursive / --no-recursive`、`--json`（便于脚本读取）。`apply` 只会处理状态为可安全重命名的项目；冲突项会被跳过并报告，非交互模式必须加 `--yes`。

## 从 v1 迁移

旧版脚本旁边的 `config.ini` / `state.json` / `custom_rules.json` / `history.json` 可以在「设置 → 从旧版迁移」里选择目录导入，或运行：

```text
python run.py migrate "旧版数据所在目录"
python run.py migrate "旧版数据所在目录" --overwrite-settings
```

- 规则开关、上次文件夹、自定义规则会被合并/导入；已有规则会保留。
- 旧版历史会导入为 **仅存档、不可撤销** 的批次（我们无法确认旧文件现在是否还在）。
- 同一目录重复导入会被跳过，避免重复历史。
- 行为差异、字段映射与已知取舍见 [docs/MIGRATION.md](docs/MIGRATION.md)。

## 数据、隐私与安全边界

- **数据位置**：Windows 为 `%LOCALAPPDATA%\JAVCodePurifier\purifier.db`；macOS 为 `~/Library/Application Support/JAVCodePurifier/`；Linux 为 `$XDG_DATA_HOME/javpurifier/` 或 `~/.local/share/javpurifier/`。可用环境变量 `JAVPURIFIER_HOME` 覆盖。
- **只读扫描 + 仅重命名**：不读取文件内容、不删除文件、不改扩展名（手动编辑时可以改，但程序不会主动改）、不移动文件到其他目录。
- **安全重命名**：拒绝覆盖已存在的目标；大小写只有差异的重命名通过临时名完成；应用前根据磁盘现状重新计算计划，不信任过期的预览。
- **本机服务**：仅绑定回环地址；所有 `/api/*` 请求需要会话令牌；校验 `Host` 防 DNS 重绑定；带 CSP、`X-Frame-Options: DENY`、`nosniff`；不提供 CORS。
- **明确不做**：删除文件 / 文件夹、提权操作、解压、视频预览、联网刮削。这些功能要么有风险，要么不属于“整理文件名”的职责，原有原型保留在 `legacy/v1/` 供参考。

## 项目结构

```text
src/javpurifier/
├─ core/                 纯领域逻辑（无 I/O 副作用）
│  ├─ models.py          选项、自定义规则、计划行、批次模型
│  ├─ rules.py           文件名规则引擎与校验
│  ├─ scanner.py         文件 / 文件夹扫描、自然排序、跳过规则
│  └─ planner.py         计划生成、冲突检测、手动覆盖
├─ storage/store.py      SQLite：设置、自定义规则、批次历史
├─ operations.py         安全重命名、应用计划、撤销
├─ migrate.py            v1 数据导入
├─ paths.py              数据目录解析
├─ web/server.py         本地 HTTP 服务与 JSON API
└─ web/static/           index.html、app.css、JS 模块（无构建步骤）
tests/                   规则 / 计划 / 历史 / API / 迁移 / 路径与盘符测试（79 项）
docs/                    架构、规则、迁移、截图
legacy/v1/               原始四个 Python 文件与 README（归档，不参与运行）
```

接口与设计细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 开发与测试

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

测试只使用标准库，覆盖规则幂等性与边界、冲突 / 重复 / 手动覆盖、大小写重命名、历史与后进先出撤销、HTTP 令牌 / Host / 路径穿越防护、旧版两种历史格式的导入。

前端视图（纯函数）可以在装有 Node.js 18+ 的机器上做渲染冒烟：

```bash
node scripts/check_views.mjs
```

它会渲染首屏、工作台、历史、规则、设置、弹窗、目录选择器等 29 种状态到 `.tmp/rendered/`，并检查是否出现 `undefined` 等模板错误。这不是运行应用的前置条件。

## English

JAV Code Purifier v2 is a local-first media filename organizer for Japanese video product codes. Pick a folder, preview the normalized names, fix conflicts or edit rows manually, then apply. Every batch is recorded in a local SQLite database and can be undone; nothing is uploaded, deleted or sent over the network. It requires only Python 3.9+ (standard library), runs a loopback-only web UI (`python run.py`), and ships a CLI (`plan / apply / undo / history / migrate`). See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/RULES.md](docs/RULES.md) for details.

## License

[MIT](LICENSE) © 2024–2026 naomi032
