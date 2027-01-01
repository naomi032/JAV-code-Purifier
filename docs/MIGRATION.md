# 从 v1 迁移到 v2

v3 继续沿用本文的 v1 迁移语义，并在 WebUI 与 PyQt5 桌面 GUI 的「设置 → 从旧版迁移」中提供同一功能。下文提到的 v2 数据库即当前仍在使用的本地 SQLite 数据库（后续版本只是在同一数据库上继续维护规则与历史）。

v2 不修改也不删除 v1 的任何文件；旧版脚本与默认规则已归档在 `legacy/v1/`，方便对照。迁移只读取旧数据文件，把它们导入 v2 的本地 SQLite 数据库。

## 1. 导入什么

在「设置 → 从旧版迁移」里填写旧版数据目录（通常就是旧脚本所在目录，里面有 `config.ini` / `state.json` / `custom_rules.json` / `history.json` 中的任意几个），或者执行：

```bash
python run.py migrate "D:\old\JAV-code-Purifier"
python run.py migrate "D:\old\JAV-code-Purifier" --overwrite-settings
```

| 旧文件 / 字段 | v2 处理 |
| --- | --- |
| `config.ini` → `[Settings] last_path` | 导入为「上次文件夹」（v2 尚未设置上次文件夹时；`--overwrite-settings` 时总是覆盖） |
| `state.json` → `remove_prefix` | 映射为 `options.clean_prefix` |
| `state.json` → `remove_hhb` | 映射为 `options.remove_hhb` |
| `state.json` → `retain_digits` | 映射为 `options.pad_digits`（开启 = 补零；不再截断超过三位的数字） |
| `state.json` → `rename_mode` | `folders` → `scope = folders`，其余 → `files` |
| 存在 `rename_mode`（beta 状态） | `recursive = true`（beta 原本递归遍历子目录）；主版本状态保持 `recursive = false` |
| `state.json` → `custom_prefix` / `custom_suffix` | 变成自定义规则 `prefix` / `suffix` |
| `custom_rules.json` | 旧格式 `[old, new]`、`["PREFIX", value]`、`["SUFFIX", value]` 均被转换为新规则并去重 |
| `history.json`（主版本：`[[旧名, 新名], ...]`） | 导入为一个 `archived` 批次，文件夹取 `last_path` |
| `history.json`（beta：`{原始绝对路径: [[时间, 新路径], ...]}`） | 按父目录分组导入为多个 `archived` 批次 |
| `state.json` → `replace_00` / `retain_format` | 没有单独开关：v2 的番号标准化始终完成等价规范化，不再暴露这两个旧语义 |

说明：

- **已有设置默认不被覆盖**：只填补缺失项；**自定义规则会合并**（已有在前，新导入的去重追加）；`--overwrite-settings` 会用旧值覆盖选项与规则。
- **重复导入防护**：同一目录（按解析后的绝对路径）记录在设置 `legacy_imports` 中，第二次导入会提示已导入并跳过，避免历史重复。若你之后在旧版本里新增了历史，需要先清空该记录（或换一个目录副本）再导入。
- **旧历史只读**：旧文件无法确认现在是否还在，也不知道中间是否被其他程序改过，因此导入批次 `undoable = false`、状态 `archived`，在历史页标注「旧版存档 / 仅存档，无法撤销」。它们不会被一键撤销。
- 不支持或无法解析的文件（例如损坏的 JSON）不会让程序崩溃：会在导入结果里给出提示；`state.json` / `history.json` 的结构无法识别时忽略该项。

## 2. 行为变化对照

| 场景 | v1 | v2 |
| --- | --- | --- |
| 主程序与规则文件 | 主程序内置一套简化规则，`rename_rules.py` 只被 beta 动态加载 | 只有一个 `core/rules.py`，所有入口共用 |
| 无番号的文件名 | 可能继续套用替换 `00` 等规则；不同版本行为不同 | 清理括号 / 画质标签后保留剩余名称，不强行制造番号 |
| `retain_digits` / 三位数字 | 主程序 `digits[0][:3]` 不补零；规则文件 `zfill(3)[:3]` 截断 | 补零到三位，4–5 位数字完整保留 |
| 分集标记 | `SSIS00123.part2` 变成 `SSIS-123.part2`；原规则中 CD 标记追加为 `.part2cd1` | 规范为 `SSIS-123.part2.mp4`、`-cd1`；两者同时存在为 `SSIS-123.part2-cd1.mp4` |
| `_NNN_NNN` CD 标记 | 追加为 `…cd1`（没有分隔符） | 追加为 `…-cd1` |
| `hhb` | 主程序区分大小写、从 `hhb` 到结尾；beta 模板要求分隔符 | 不区分大小写；从 `hhb` 开始（可带前置分隔符）到结尾 |
| 字幕 / 图片等附属文件 | 通常把整个名称压成番号，丢失 `.chs` 等信息 | 保留有意义的尾部：`SSIS00123.chs.srt` → `SSIS-123.chs.srt` |
| 下载前缀 | 正则 `^.*?@` 或两个固定前缀 | 支持多个 `xxx@` 前缀；关闭开关时仍跳过域名式假番号 |
| 主视频标题 | 识别到番号后丢弃其余文字 | 相同（这是“净化”的核心行为），标题是否保留可在预览中逐行确认 |
| 冲突与覆盖 | 基本不检测；POSIX 的 `os.rename` 可能覆盖已有目标 | 目标已存在 / 批内重名 / 非法名称都被拦住；绝不覆盖 |
| 历史 | 一维 `[旧名, 新名]`，无目录 / 时间 / 批次 | 批次 + 逐条记录，含目录、时间、源 / 目标相对路径、状态 |
| 撤销 | 弹出最后一条，依赖“当前文件夹”；可能还原错目录 | 整批撤销，严格后进先出；被占用 / 缺失项会被报告并跳过；旧版存档不可撤销 |
| 数据文件位置 | 当前工作目录 | 系统用户数据目录（可用 `JAVPURIFIER_HOME` 覆盖），不再污染工作目录 |
| 整理对象 | 主程序对目录里所有条目一视同仁；beta 有 files / folders 模式并总是递归 | 明确选择「文件 / 文件夹」；文件模式可选「包含子文件夹」，文件夹模式仅当前目录 |
| 删除 / 解压 / 视频预览 / 提权 | beta 中部分已实现、部分只是提示 | 全部不移植。请在文件管理器里完成删除或预览 |
| 依赖 | tkinter + PIL / cv2 / pyperclip / psutil / pywin32 等（README 却未列出） | 仅 Python 3.9+ 标准库 |

## 3. 迁移后的检查清单

1. 打开「规则」页，确认四个开关是否符合你的旧习惯（特别是 `clean_prefix` 与 `remove_hhb`）。
2. 「规则」页顶部的「规则试算」输入一两个你库里的典型文件名，核对结果。
3. 在「整理」页选择一个**小文件夹**先预览，确认冲突数量和名称格式。
4. 查看「历史」页是否出现了标注「旧版存档」的批次；它们在 `archived` 状态下不会提供撤销按钮。
5. 旧版的 `config.ini` / `state.json` 等文件原封不动地留在旧目录；确认 v2 使用正常后再自行备份或清理。

## 4. 回退

v2 使用独立的数据库，不写入旧目录，因此回退很简单：

- 运行时删除或改名数据目录（Windows 默认 `%LOCALAPPDATA%\JAVCodePurifier\purifier.db`）即可回到初始状态；请先关闭正在运行的 v2 进程。
- 旧版脚本仍在 `legacy/v1/`，旧版的数据文件未改动。
- 已经应用的重命名可以通过 v2「历史」页按批次撤销后再回到旧工具；但严格后进先出，所以只能从最近一批开始。

## 5. 常见问题

**导入后没有看到历史？** 确认旧目录里确实有 `history.json`，且格式是上述两种之一；导入结果的提示里会显示新增条数。旧历史只作存档，不参与撤销。

**导入提示“已经导入过”但我想重新导入设置？** 设置可在「规则 / 整理」页手动调整；若只需覆盖设置与规则，可用另一个目录副本迁移，或通过 API / 手工更新设置。`legacy_imports` 记录在 SQLite 的 `settings` 表中（键 `legacy_imports`）。

**为什么旧版里能删除文件，新版没有这个按钮？** 这是有意的产品取舍：重命名器的核心承诺是可预览、可撤销、不覆盖。删除不可撤销，且与整理文件名无关；旧代码仍可从 `legacy/v1/` 取用。
