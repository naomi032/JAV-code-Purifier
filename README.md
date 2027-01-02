# JAV Code Purifier · 番号整理器

> 本地优先的媒体文件名整理器。先把杂乱的文件名变成统一的番号格式，看到结果后再决定是否应用。

**v3.3.1** 是一款专注文件重命名的工具：一个共享后端，三个入口——**零构建 WebUI**、**原生 PyQt5 桌面 GUI** 与 **可脚本化的 CLI**。只读扫描、先预览再应用、冲突提前拦截、每一批重命名都可以整批撤销；v3.3.1 还在 WebUI 中整合了原 `Navigater` 的演员归类流程。应用本身不联网、不上传文件名、不删除文件、不修改媒体内容。

![WebUI 概览（深色）](docs/screenshots/web-overview-dark.png)

![桌面 GUI 概览（深色）](docs/screenshots/gui-overview-dark.png)

## 功能一览

- **先预览，再动手**：原名称与新名称逐字高亮；实时统计「将重命名 / 需处理 / 保持不变」；目标已存在、批内重名、非法与系统保留名都在应用前拦住。
- **手动改名与批量控制**：WebUI 对任意一行点击铅笔即可改目标名称，并可一键「重置手动修改（N）」；GUI 提供「全选可重命名」「取消选择」「重置手动修改（N）」，只作用于当前可见的筛选结果。
- **FC2-PPV 番号支持**：`FC2-PPV-1234567`、`FC2PPV1234567`、`FC2-1234567`、`FC2 PPV 1234567` 等写法统一规范为 `FC2-PPV-1234567`，数字部分保留 3–9 位、不截断。
- **跳过隐藏与系统项目**：Windows 上带隐藏或系统属性的文件与文件夹不会进入计划；`.part` 等未完成下载与已知系统文件名继续跳过。
- **可撤销历史**：每批重命名写入本地 SQLite，记录目录、时间与逐条路径；只允许撤销最新未撤销批次，部分失败可重试；旧版导入的历史仅存档。
- **逐条撤销**：历史页内最新未撤销批次的每一条改名都能单独回退，其余条目保持不变；批次随后显示为「部分撤销」，仍可继续逐条或整批撤销。一条出错不会把整批一起回退。
- **演员归类（原 Navigater / scratch）**：同时兼容 `待归类目录 / 作品 / 视频` 与 `待归类目录 / 演员名 / 作品 / 视频` 两种 MDCx 输出结构。识别演员后整体移入「大类 / 演员 / 原作品文件夹」；演员目录名会作为强提示，作品名只有番号或标题时也能识别。不依赖字段顺序，支持片假名 / 平假名、全半角、常见异体字与自定义别名；首次出现的演员会要求选择大类，作品难以归类时可直接新建大类。每次移动可单独撤销。
- **本地预览与播放**：WebUI 的演员页模仿 Pornhub 式悬停预览——在已揭晓的前提下停留约 0.4 秒后，从视频中段（约 22%–50%）开始静音循环播放约 8 秒片段，并显示片段进度条；预览浮层展开后可直接把鼠标移入其中继续观看，移出「海报 + 预览浮层」才停止并释放视频源。点击播放视频、查看海报；媒体只通过短时签名地址读取，支持 Range 拖动。工作时默认模糊海报与视频，悬停不会自动揭晓，「暂时显示全部」90 秒后自动恢复模糊。
- **MDCx → `.strm` 同步**：把一个 MDCx 输出目录映射到 `.strm` 目标根目录，镜像文件夹改名 / 新增 / 删除；NFO、海报等元数据原样复制，视频在目标中生成 `.strm` 文件并写入最新源路径。自动模式只在源文件树稳定后触发，首次必须先手动建立基线；目标旧内容移动到 `.purifier-sync-trash` 回收站，空源默认阻止自动清理。
- **规则可控**：4 个内置开关（清理下载前缀、移除 hhb、数字补零、清理括号与装饰）+ 有序自定义规则（前缀 / 后缀 / 替换）+ 规则试算。
- **两个原生前端**：WebUI 提供概览、整理、演员、同步、历史、规则、设置七个页面；桌面 GUI 提供概览、整理、历史、规则、设置五个页面，共用同一套规则、计划器、SQLite 存储与安全操作层；WebUI 支持浅色 / 深色 / 跟随系统，GUI 支持深色 / 浅色并记住选择。
- **本地优先**：默认只监听回环地址（Docker 部署可显式监听局域网），无外部字体 / CDN / 分析 / 遥测；规则与历史保存在本机 SQLite。
- **零依赖核心**：WebUI、CLI、整理核心只需要 Python 3.9+ 标准库；只有桌面 GUI 需要可选的 PyQt5。

## 界面预览

### WebUI

| 整理（深色） | 整理（浅色） |
| --- | --- |
| ![WebUI 整理（深色）](docs/screenshots/web-workbench-dark.png) | ![WebUI 整理（浅色）](docs/screenshots/web-workbench-light.png) |

| 历史 | 规则 |
| --- | --- |
| ![WebUI 历史](docs/screenshots/web-history-dark.png) | ![WebUI 规则](docs/screenshots/web-rules-dark.png) |

| 设置 | 概览（浅色） |
| --- | --- |
| ![WebUI 设置](docs/screenshots/web-settings-dark.png) | ![WebUI 概览（浅色）](docs/screenshots/web-overview-light.png) |

### 原生 PyQt5 桌面 GUI

| 整理预览 | 设置 |
| --- | --- |
| ![GUI 整理](docs/screenshots/gui-workbench-dark.png) | ![GUI 设置](docs/screenshots/gui-settings-dark.png) |

| 历史 | 浅色主题 |
| --- | --- |
| ![GUI 历史](docs/screenshots/gui-history-dark.png) | ![GUI 浅色整理](docs/screenshots/gui-workbench-light.png) |

更多截图：[GUI 概览（浅色）](docs/screenshots/gui-overview-light.png) · [GUI 规则](docs/screenshots/gui-rules-dark.png) · [GUI 概览（深色）](docs/screenshots/gui-overview-dark.png)

## 快速开始

核心（WebUI、CLI、整理）要求 **Python 3.9+**，无第三方运行时依赖。桌面 GUI 额外需要 **PyQt5**。

### 方式 A：Windows 可执行文件（无需 Python）

从 [GitHub Releases](https://github.com/naomi032/JAV-code-Purifier/releases/latest) 下载自包含的 Windows x64 可执行文件：

| 文件 | 用途 |
| --- | --- |
| `JAV-Code-Purifier-3.3.1-win64-portable.zip` | **推荐**：便携版桌面 GUI（PyQt5）；解压整个压缩包后运行文件夹里的 exe，不解包到临时目录 |
| `JAV-Code-Purifier-Web-3.3.1-win64-portable.zip` | **推荐**：便携版本地 WebUI + CLI；解压后运行文件夹里的 exe |
| `JAV-Code-Purifier-3.3.1-win64.exe` | 单文件桌面 GUI；不显示控制台。启动时会在系统临时目录解包 |
| `JAV-Code-Purifier-Web-3.3.1-win64.exe` | 单文件 WebUI + CLI；不带参数运行会启动服务并打开浏览器 |
| `SHA256SUMS.txt` | 所有发布文件的 SHA-256 校验值 |

可执行文件已经内置 Python 与所需依赖，不需要另外安装 Python 或 PyQt5。单文件版首次启动时会先在系统临时目录解包，可能需要几秒；如果机器限制临时目录，请使用便携版（不依赖临时目录）。设置、规则与历史仍保存在本机数据库（默认 `%LOCALAPPDATA%\JAVCodePurifier\purifier.db`）。WebUI / CLI 版也可以在终端中运行 `JAV-Code-Purifier-Web-3.3.1-win64.exe plan "D:\Media"` 等子命令。

> 同一版本也提供 Docker 镜像（`linux/amd64`、`linux/arm64`），见下面的「方式 B」。

### 方式 B：Docker（NAS / Linux，WebUI + CLI + 后台同步）

镜像位于 `ghcr.io/naomi032/jav-code-purifier:3.3.1`，包含 WebUI、CLI 与后台 `.strm` 同步监视器，不含 PyQt5 桌面 GUI。

```bash
docker pull ghcr.io/naomi032/jav-code-purifier:3.3.1
```

推荐使用仓库内的 [docker-compose.yml](docker-compose.yml)：复制 [.env.example](.env.example) 为 `.env`，填写 NAS 上真实的源 / 目标根路径，然后执行 `docker compose pull && docker compose up -d`，打开 `http://<NAS-IP>:8798/`。

**关键规则**：源目录与目标目录在容器内必须保持与宿主机**相同的绝对路径**（例如都叫 `/vol1/1000/tools/...`）。`.strm` 写的是容器内源视频的绝对路径，只有这样 NAS 上的播放器才能直接打开。Compose 已按相同路径挂载；源默认只读，目标可写，数据库在 `./data`。

- 默认发布 `0.0.0.0:8798`，只应放在可信局域网；应用没有登录页，**不要直接暴露公网**。需要域名 / 反向代理时设置 `JAVPURIFIER_ALLOWED_HOSTS`，远程访问建议加 VPN 或带认证的反代。
- 按 IP 访问（如 `http://192.168.6.137:8798/`）可直接使用；默认 `PUID` / `PGID` 为 `1000`，应改为 NAS 上拥有媒体目录的用户，权限不允许时可设 `PUID=0`。
- 容器内 CLI：`docker exec jav-code-purifier javpurifier sync list` 等；后台 watcher 随 Web 服务自动运行。

完整部署、权限、网络与更新说明见 [docs/DOCKER.md](docs/DOCKER.md)。

### 方式 C：从源码直接运行（无需安装）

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
- 两种界面共用同一个本地数据库。关闭桌面窗口不会丢失设置、规则或历史。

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

### 方式 D：pip 安装

```bash
python -m pip install -e .              # WebUI + CLI
python -m pip install -e ".[gui]"       # 同时安装 PyQt5 桌面依赖
javpurifier                             # WebUI
javpurifier gui                         # 原生桌面 GUI
```

`pyproject.toml` 的运行时依赖为空；`gui` 是唯一可选依赖组。

### 构建 Windows 可执行文件

打包脚本使用 PyInstaller（只在 Windows 上运行），默认生成便携版 zip、单文件 exe 以及 `dist/SHA256SUMS.txt`：

```powershell
py -3.12 -m pip install PyQt5 "pyinstaller>=6.0"
py -3.12 scripts\build_exe.py                    # 两个应用、两种格式（默认）
py -3.12 scripts\build_exe.py --format portable  # 只生成便携版 zip
py -3.12 scripts\build_exe.py --format onefile   # 只生成单文件 exe
py -3.12 scripts\build_exe.py --target gui       # 只构建桌面 GUI
py -3.12 scripts\build_exe.py --target web       # 只构建 WebUI / CLI
```

入口脚本位于 `packaging/windows/`；输出在 `dist/`（不进入版本控制）。便携版 zip 内含 `README.txt`、exe 与 `_internal` 运行时目录。构建脚本会写入版本资源（文件属性中显示 `3.3.1`）并计算 SHA-256。

## 使用流程（文件名整理）

1. 点击 **选择文件夹**，在应用内目录浏览器里进入目标文件夹（也可以直接粘贴绝对路径）。
2. 等待预览生成。默认整理**当前目录下的文件**，可切换为「文件夹」或勾选「包含子文件夹」。
3. 检查每一行：
   - 高亮是新增 / 变化 / 被替换的部分；
   - 状态为「名称冲突 / 名称无效」的行不会被应用，需要修改冲突或手动改名；
   - 点击右侧铅笔可以手动修改目标名称，点击撤销箭头恢复推荐名称，或用工具栏「重置手动修改（N）」一次清除全部手动修改；
   - 用复选框取消不想处理的行；表头的复选框只影响当前筛选下可重命名的项目，GUI 也提供「全选可重命名」「取消选择」。
4. 点击 **应用重命名（N）**，在确认弹窗里核对数量与提示后执行。
5. 结果弹窗会列出成功 / 失败 / 跳过的数量；需要时可以立即撤销本次重命名。
6. 所有批次都在「历史」页；只有最近一个仍生效的批次可以撤销，部分失败时在历史详情里列出。从历史页撤销后，回到整理页会看到基于磁盘现状重新计算后的预览。

WebUI 的键盘快捷键：`Ctrl/⌘+O` 选择文件夹、`Enter` 保存行内编辑、`Esc` 关闭弹窗、`Ctrl/⌘+Z` 撤销最近一批。

## 内置规则（摘要）

主视频文件（`.mp4 / .mkv / .avi / .wmv / .mov / .ts …`）会尽量规范成「番号 + 可选分集 + 可选 CD」；字幕、图片等附属文件会保留番号后的信息。

| 输入 | 输出 | 说明 |
| --- | --- | --- |
| `hhd800.com@SSIS00123 中文字幕.mp4` | `SSIS-123.mp4` | 去下载前缀、提取番号、主视频丢弃标题 |
| `ABP-00001 女优名 1080p.mp4` | `ABP-001.mp4` | 去多余前导零、数字补足三位 |
| `FC2-PPV-1234567 无码.mp4` | `FC2-PPV-1234567.mp4` | FC2-PPV 番号 |
| `fc2ppv1234567.mp4` | `FC2-PPV-1234567.mp4` | FC2 写法规范化，数字不截断 |
| `SSIS00123.chs.srt` | `SSIS-123.chs.srt` | 字幕保留语言后缀 |
| `SSIS00123.part2_001_002.mp4` | `SSIS-123.part2-cd1.mp4` | 保留分集与 CD 标记 |
| `T28-123 女优名.mp4` | `T28-123.mp4` | 识别带数字的厂牌前缀 |
| `SSIS00123hhb.mp4` | `SSIS-123.mp4` | 移除 hhb 及之后的内容 |
| `My Video (2024) 1080p.mp4` | `My Video.mp4` | 无番号时清理括号与画质标签 |
| `FHD1080p.mp4` / `x264.mp4` | 保持不变 | 技术词不会被误认成番号 |

- **始终启用**：番号标准化（含 FC2-PPV）、分集 / CD 标记保留、附属文件保护、隐藏 / 系统项目跳过。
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
python run.py --version
```

常用参数：`--scope files|folders`、`--recursive / --no-recursive`、`--json`。`apply` 只处理状态为可安全重命名的项目；冲突项会被跳过并报告，非交互模式必须加 `--yes`。

## 演员归类（原 Navigater / scratch）

在 WebUI 的 **演员** 页中，把 MDCx 刚生成的「序列号 + 演员 + 标题」作品文件夹按演员归入各类文件夹：

1. 设置 **素材库根目录**（大类文件夹的父目录，例如 `L:\115\cloud\verified`）与 **待归类目录**（作品文件夹所在目录）。两者应在同一个磁盘卷；素材库可以包含现有 `妻之味 / 熟之韵 / 青柑 / 形之美` 等大类，现有 `大类 / 演员` 目录会被自动学习。
2. 点击「重新扫描」。支持两种结构：`待归类目录 / 作品文件夹 / 视频`，以及 MDCx 常见的 `待归类目录 / 演员名称 / 作品文件夹 / 视频`。只有直接含顶层视频的文件夹才会成为作品；演员目录名会作为识别线索。视频、海报、字幕等文件都保留在原作品文件夹里。
3. 每一行给出演员候选、置信状态、番号和海报。**识别是在完整文件夹名里搜索别名，不假设番号、演员、标题的先后顺序**；空格、全半角、片假名 / 平假名、长音符号、常见异体字和少量错字会被折叠或近似匹配。素材库已有的演员目录、用户添加的别名优先于内置种子别名。
4. 高置信度且演员已有大类的作品显示「已识别」；未归类的演员显示「首次归类」，请选择大类或直接填写新大类；名称有出入 / 候选并列显示「需确认」；没有可靠候选显示「难以归类」，需要手动填写演员并选择 / 新建大类。
5. 点击「归类…」后先看到完整目标路径，确认才会整体移动文件夹。目标已存在时绝不覆盖；若演员第一次被归类，移动成功后会记住该演员的大类。每条移动在「最近归类」里都有独立的「撤销此条」。
6. 在「演员词典与自定义大类」中可以为同一演员添加中日文 / 罗马字别名、移除已保存别名或新增大类。自动变体不需要手动重复添加；离线环境无法自动推断所有中文译名与日文假名之间的对应关系，因此别名是可扩展的显式词典。

CLI 对应命令：

```bash
python run.py scratch scan --library "L:\115\cloud\verified" --inbox "L:\115\cloud\inbox"
python run.py scratch move "L:\115\cloud\inbox\BKD-353 ..." --actor "大槻响" --category "妻之味"
python run.py scratch undo --move 1
python run.py scratch alias "大槻ひびき" "大槻响" --category "妻之味"
```

完整设计、识别评分和接口见 [docs/SCRATCH.md](docs/SCRATCH.md)。这条流程不依赖联网刮削；演员资料页、头像抓取与外部站点查询没有迁移过来。

## MDCx → `.strm` 目录同步

在 WebUI 的 **同步** 页中，可以把 MDCx 处理后的目录与现有 `.strm` 媒体库一一映射：

```text
源（CloudDrive）：/vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified/妻之味/水户香奈/JUL-731 作品
目标（.strm）：   /vol1/1000/tools/SA/adult/verified/妻之味/水户香奈/JUL-731 作品
```

- **映射方式**：填写「源根目录」与「目标 .strm 根目录」，相对路径完全一致。源中的视频文件在目标中改名成 `.strm`，内容为源视频的绝对路径（UTF-8，单行）；NFO、海报、封面、字幕及其他普通元数据文件原样复制。目录改名时，目标新路径按源写入，旧目录整体进入回收站；删除和改名不会留下旧 `.strm` 或死链。
- **手动 / 自动**：点击「预览并同步」查看计划后执行；首次成功的手动同步会写入源快照哈希作为基线。之后后台监视器发现源文件树变化，会等待该映射的稳定窗口（默认 20 秒，可在卡片内修改）后才自动同步。文件仍在写入、MDCx 连续改名或新增临时文件都会让稳定计时重新开始。服务重启后若源目录已变化，会与上次成功哈希比较并在稳定后补同步。
- **大库首次预览**：普通元数据按「大小 + 修改时间」快速比较，不再为了预览而逐个完整读取已有目标库；目标文件大小一致且 mtime 不早于源时视为未变化。`.strm` 仍逐字节比较。这样已有的大型 `.strm` 媒体库可以快速建立基线，源文件变化后再按需更新。
- **准确识别 MDCx 结束**：不依赖某个 MDCx 版本的中文日志、窗口标题或进程名——这些在 Docker / NAS / 不同版本间不可靠。以源目录文件树（路径、大小、mtime）的稳定快照判断写入是否结束。若外部脚本能精确感知 MDCx 退出，也可调用完成信号立即触发：

  ```bash
  python run.py sync notify 1
  # 或带本机会话令牌调用 POST /api/sync/notify {"mapping_id":1}
  ```

- **清理与回收站**：目标多出的文件、文件夹、旧 `.strm` 与类型冲突项会移入 `目标根/.purifier-sync-trash/<UTC批次>/trash/原相对路径`，不会在同步时永久删除；默认保留 30 天。源 / 目标中的隐藏文件、系统文件与未完成临时文件（`.tmp`、`.part`、`.crdownload` 等）被忽略。
- **防误操作**：源与目标必须已存在、不能相同或互相包含；空源而目标非空时自动同步返回 `blocked`，只有人工确认「仍强制同步」或 `--confirm-empty-source` 才会清空对应旧内容；同一源文件的多个视频映射到同一 `.strm`（例如 `A.mp4` 与 `A.mkv`）时直接拒绝整个计划；目标根缺失时不会自动创建，避免写进未挂载路径。
- **不改源目录**：同步只读取源目录；不调用、不嵌入 MDCx 代码，不修改 MDCx 配置、日志或数据库。

CLI：

```bash
python run.py sync add --name "主库 → adult" \
  --source "/vol1/1000/tools/cd2/media/CloudDrive/115/cloud/verified" \
  --target "/vol1/1000/tools/SA/adult/verified" --settle 20 --auto
python run.py sync preview 1
python run.py sync run 1 --yes             # 建立基线 / 手动同步
python run.py sync notify 1                # MDCx 完成钩子
python run.py sync list
python run.py sync remove 1                # 只删除映射配置，不删目标内容
```

详细规则、识别策略、回收站布局和已知边界见 [docs/SYNC.md](docs/SYNC.md)。

## 数据、隐私与安全边界

- **数据位置**：Windows 为 `%LOCALAPPDATA%\JAVCodePurifier\purifier.db`；macOS 为 `~/Library/Application Support/JAVCodePurifier/`；Linux 为 `$XDG_DATA_HOME/javpurifier/` 或 `~/.local/share/javpurifier/`。可用环境变量 `JAVPURIFIER_HOME` 覆盖。设置、规则与批次历史都在这个 SQLite 文件里。
- **只读扫描 + 仅重命名**：重命名模块不读取媒体内容、不删除文件、不主动改扩展名、不移动文件夹；演员归类模块只在确认后整体移动作品文件夹，不修改其内部文件。
- **安全重命名**：拒绝覆盖已存在的目标；仅大小写差异的重命名经临时名完成；应用前按磁盘现状重新计算计划，不信任过期的预览。
- **安全归类**：只接受已配置待归类目录的直属作品文件夹，或「演员目录 / 作品文件夹」两级的叶子作品文件夹；演员名和大类名必须是单个合法路径段；不覆盖任何已存在目标；跨卷移动直接拒绝而不是退化为部分复制；每次移动都能单独撤销。
- **安全同步**：只读取源目录，只在目标映射根目录内写入；旧目标内容进回收站而非直接删除；空源自动保护、首次基线、稳定窗口与冲突计划拒绝共同避免 MDCx 写入中途或源盘未挂载时误操作。
- **不联网**：WebUI、GUI 与 CLI 都不会发起出站网络请求；没有元数据刮削、遥测或更新检查。只有主动点击「本项目仓库」链接时才会用系统浏览器打开 GitHub。
- **本机服务**：默认只绑定回环地址；Docker / NAS 可显式远程监听，IP 直连自动允许、其他域名需白名单；`/api/*` 需要随机会话令牌；校验 `Host` 防 DNS 重绑定；带 CSP、`X-Frame-Options: DENY`、`nosniff`、`no-referrer`；不提供 CORS。
- **旧版数据兼容**：当前 schema 为 v5（新增同步映射与运行记录表，以及此前的演员、别名、大类与归类移动表）；若检测到已废弃的 v3.0 MDCx 缓存表与设置项，会在打开数据库时自动清理，历史、规则与文件夹偏好保持不变。
- **明确不做**：删除 / 提权 / 解压、下载或抓取海报、联网元数据刮削、自动写 NFO。WebUI 的预览与播放只针对本地已有媒体，且默认模糊。

## 项目结构

```text
src/javpurifier/
├─ core/                 纯领域逻辑（无 I/O 副作用）
│  ├─ models.py          选项、自定义规则、计划行、批次模型
│  ├─ rules.py           文件名规则引擎与校验（含 FC2-PPV）
│  ├─ scanner.py         文件 / 文件夹扫描、自然排序、跳过规则
│  └─ planner.py         计划生成、冲突检测、手动覆盖
├─ storage/store.py      SQLite：设置、规则、批次历史、演员词典、归类与同步记录（schema v5）
├─ operations.py         安全重命名、应用计划、整批 / 逐条撤销
├─ scratch/
│  ├─ recognition.py     演员别名、假名 / 异体字 / 乱序名称识别
│  └─ service.py         作品扫描、演员归类移动、撤销、词典与大类
├─ sync/
│  ├─ engine.py          源 / 目标快照、计划、.strm 生成、镜像写入与回收站
│  └─ service.py         映射存储代理、手动运行与 MDCx 变化监视器
├─ migrate.py            v1 数据导入
├─ paths.py              数据目录解析
├─ web/
│  ├─ server.py          本地 HTTP 服务与 JSON API
│  └─ static/            index.html、app.css、scratch.css、sync.css、JS 模块、原版图标资产
├─ gui/
│  ├─ app.py             PyQt5 主窗口与五个页面
│  └─ theme.py           Crossbow 风格色板 / QSS / 字体加载
├─ __main__.py           CLI（serve / gui / plan / apply / undo / history / migrate / scratch / sync）
tests/                   单元、API、迁移、演员识别、归类与同步测试（135 项）
scripts/                 check_views.mjs（视图冒烟）与 check_gui.py（PyQt5 离屏冒烟 / 截图）
docs/                    架构、规则、迁移、更新日志与截图
legacy/v1/               原始 v1 脚本（归档，不参与运行）
```

架构细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，演员归类说明见 [docs/SCRATCH.md](docs/SCRATCH.md)，更新记录见 [CHANGELOG.md](CHANGELOG.md)。

## 开发与测试

标准库测试（不需要 PyQt5）：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

当前包含 **135 项**测试，覆盖规则幂等性与边界（含 FC2-PPV）、冲突 / 重复 / 手动覆盖、大小写重命名、历史与后进先出撤销、逐条撤销、旧数据库中的 MDCx 残留清理、隐藏 / 系统属性跳过（含递归目录中的系统文件名）、HTTP 令牌 / Host / 路径穿越 / CSP、两种旧版历史导入、乱序 / 别名 / 假名演员识别、演员目录优先的两级布局、归类移动与撤销、签名媒体地址与 Range 播放，以及 `.strm` 镜像、元数据复制、改名 / 删除 / 冲突清理、回收站、空源保护、基线、稳定窗口与自动监视器，还有显式远程监听下的 Host 白名单与预览期间的锁隔离。

前端纯视图冒烟（需要 Node.js 18+）：

```bash
node scripts/check_views.mjs
# 或（等价）：
npm run check:views
```

它会把 **56 种**视图状态渲染到 `.tmp/rendered/`，检查模板错误、转义与关键结构；`package.json` 只用于声明这些脚本的 ESM 类型，不含依赖，也不需要构建。这不是运行应用的前置条件。

可选的 PyQt5 离屏冒烟（需要 PyQt5；推荐使用系统 Python 3.12 等已安装 PyQt5 的环境）：

```bash
python scripts/check_gui.py
# 或指定一个临时工作目录，生成截图到该目录：
python scripts/check_gui.py --work .tmp/gui-smoke
```

脚本会创建一次性演示数据，依次检查五个页面、深色 / 浅色主题、整理预览、批量选择与手动修改重置、应用重命名、历史撤销和设置保存；退出码非 0 表示失败。它使用离屏 Qt，不需要显示器。

## English

JAV Code Purifier v3.3.1 is a local-first media filename organizer for Japanese video product codes. It ships a zero-build web UI (`python run.py`), an optional native PyQt5 desktop client (`python run.py gui`, requires PyQt5) and a scriptable CLI over one shared backend. The web/CLI core uses only the Python 3.9+ standard library. Renaming is preview-first, conflict-checked, recorded in SQLite and undoable as a batch or entry by entry. The Web UI includes the old Navigater actor-filing concept: work folders are classified by actor and category, with alias-aware order-independent name matching, safe folder moves, per-move undo, local hover previews / playback and default NSFW blur. The scanner handles both flat `inbox/work/video` and MDCx actor-first `inbox/actor/work/video` layouts; an actor folder name is used as recognition evidence. Hover previews behave like a short muted highlight reel: after a delay, playback starts mid-clip, loops a short segment and tracks progress. v3.3.1 adds an MDCx → `.strm` mirror sync flow: nested directory/structure changes are mirrored, metadata is copied verbatim, videos become `.strm` files pointing at the latest source paths, old target paths go to a retention trash directory, and automatic sync waits for a stable source snapshot after a successful manual baseline. Metadata previews use a size + mtime quick check instead of reading the whole existing library. A multi-arch Docker image (`linux/amd64`, `linux/arm64`) with the web UI, CLI and background sync watcher is published at `ghcr.io/naomi032/jav-code-purifier:3.3.1`; the source and target roots can be bind-mounted at the same absolute path so generated `.strm` files stay valid on the NAS. The optional metadata-scraping experiment was removed completely; the app makes no outbound requests and ships no scraping UI or Python modules. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SCRATCH.md](docs/SCRATCH.md), [docs/SYNC.md](docs/SYNC.md), [docs/DOCKER.md](docs/DOCKER.md) and [docs/RULES.md](docs/RULES.md). Test suite: 135 standard-library tests plus optional Node view smoke and PyQt5 offscreen smoke scripts.

## License

本项目 [MIT](LICENSE) © 2024–2026 naomi032。
