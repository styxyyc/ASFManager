# ASFManager

**简体中文** · [English](README.en.md) · [版本下载](https://github.com/styxyyc/ASFManager/releases) · [更新记录](CHANGELOG.md) · [报告安全问题](SECURITY.md)

<img src="asf_controller/assets/asfmanager.png" width="96" alt="ASFManager 图标">

ASFManager 让你在 Apple Silicon Mac 上为 [ArchiSteamFarm（ASF）](https://github.com/JustArchiNET/ArchiSteamFarm) 设置每日游戏计划。例如，为一个 Bot 安排每天 23:00 到次日 01:00 运行两款游戏，另一个 Bot 使用自己的时间表。Bot 是 ASF 中单独管理的账号配置。ASFManager 是独立社区项目，与 Valve、Steam 和 ASF 官方无隶属关系。

## [下载 Mac 应用 v0.4.0](https://github.com/styxyyc/ASFManager/releases/download/v0.4.0/ASFManager-0.4.0-macOS-arm64.zip)

**适用 Apple Silicon（M 系列）和 macOS 26 或更高版本，约 53 MiB。** 软件界面为简体中文。无需安装 Chrome 扩展、Python、Xcode 或单独的 ASF。

1. 下载 `ASFManager-0.4.0-macOS-arm64.zip`。发行页的 Source code 是给开发者的源码。
2. 双击 ZIP 解压，将 `ASFManager.app` 拖到“应用程序”。升级前请备份计划和设置，用 ⌘Q 完全退出旧控制端，等待停止确认。不要同时打开两份应用。
3. 双击打开。**应用默认进入真实模式**，已有接管计划可能立即运行。新用户请从“管理账号”开始。想先试用可按下方说明从源码启动演示，或在终端运行 `/Applications/ASFManager.app/Contents/MacOS/ASFManager --demo`。

本版使用本机临时签名，未使用 Developer ID 签名或经 Apple 公证。请在[发行页](https://github.com/styxyyc/ASFManager/releases/tag/v0.4.0)核对 ZIP 的 SHA-256。若 macOS 无法验证开发者，请参阅 [Apple 安全打开指南](https://support.apple.com/zh-cn/102445)。来源不明、校验不符或系统报告损坏、有害时请勿运行。

| 想做什么 | 从这里开始 |
| --- | --- |
| 试用计划、游戏库和模拟时钟 | [从源码运行](#从源码运行) |
| 连接本机 ASF | [真实模式](#真实模式) · [接入与移除](#接入与移除已有-bot) · [账号登录](#创建-bot-与管理-steam-账号) |
| 安装本地 Mac 应用 | [构建与安装](#构建与安装-mac-应用) |
| 检查游戏是否实际展示 | [设置每日计划](#设置每日计划) · [Steam 反馈](#steam-状态反馈与累计时长) |

> [!WARNING]
> 确认接入前，请记下原来的空闲游戏和挂卡设置。即使计划为空或关闭，接管后也会清空该 Bot 的空闲游戏列表，并保持卡牌挂机暂停。正常退出会再次清空，原设置不会自动恢复。开启菜单栏常驻后，关闭窗口仍会执行计划，请用 ⌘Q 完全退出。

**真实模式支持明确接入的多个本机 Bot，IPC 固定为 `http://127.0.0.1:1242`。** 未接入的 Bot 不参与调度；已有 IdleBot 计划继续读取，不更换计划文件。源码启动默认演示模式；打包后的 Mac 应用默认真实模式。

## 功能

- 发现并接入本机已有 Bot；移除前确认停止游戏，保留计划供重新接入。
- 为每个已接入 Bot 设置每日多段时间，支持跨午夜、编辑、删除、禁用、重叠校验和自动保存。
- 从封面游戏库搜索、多选游戏，支持原名称、AppID、只看已选与键盘操作。
- 按需获取 Steam 官方游戏名称、缩略图与封面，并缓存在本机。
- 选择在线、离开、忙碌、隐身；默认保持 ASF 现有状态。
- 每个计划运行全部所选游戏，可指定其中一款优先在 Steam 展示。
- 区分计划目标、ASF 配置反馈与 Steam 公开展示状态，显示累计时长、来源及更新时间。
- 复用已运行的 ASF，或启动内置版、外部版 ASF。通过应用菜单检查内置 ASF 更新，在主窗口下载并安装官方稳定版。正常退出时清空计划游戏列表。

## Mac 原生界面

原生窗口的源码目标为 macOS 14 及以上版本，实际系统要求还取决于 Python 和 Qt 版本。本次预编译包需 macOS 26+。Apple Silicon Mac 可使用 SwiftUI 与 AppKit 主窗口。首次打开跟随系统外观，可在“设置”中切换浅色、深色或跟随系统。应用图标外观由系统单独控制。浅色图标为白底蓝环，深色图标为黑底蓝环，支持透明外观的系统还可显示两种透明图标。

- 侧栏整行可点击。账号列表可单独滚动，当前账号有勾选标记。切换账号时保留总览、每日计划或 Steam 账号页。从通用或接入管理中选择账号会回到总览。点击工具栏侧栏按钮可收起或展开列表。
- 总览优先显示当前和下一时段。时间轴只画已启用的时段，合计时长按每天的计划计算。点击“查看全部”管理暂停的时段。账号暂停自动执行或处于维护状态时，保留时段开关。
- 点击时间轴或游戏行即可编辑。行尾菜单可暂停、删除或“复制到新时段…”。复制会沿用游戏和优先展示设置，确认保存才会新增计划。
- 工具栏的刷新按钮会立即检查计划，真实模式下会执行调度。保存后总览会先显示新目标，ASF 上次回读的配置和 Steam 公开反馈分别显示。
- 使用 `⌘1` 打开总览、`⌘2` 打开每日计划、`⌘,` 打开设置、`⌃⌘S` 切换侧栏、`⌘N` 新建计划。编辑器和封面库支持 `⌘F` 搜索，编辑器支持 `⌘S` 保存和 Esc 取消。
- “设置”分为“通用”“Steam 账号”“接入管理”。左侧“管理账号”直达接入管理。下文的“连接与设置”为 Qt 窗口名称。“打开终端”在总览账号行的更多菜单中。

### 菜单栏常驻

在原生窗口的“设置”中打开“关闭窗口后在菜单栏继续运行”。右上角会出现带黄色圆点的连杆图标。点红色关闭按钮后，程序坞中的运行图标会隐藏，计划继续执行。左键点菜单栏图标恢复主界面和程序坞图标。右键或按住 Control 点按可查看已登录数量、打开每日计划或设置、退出 ASFManager。最小化窗口不会隐藏程序坞图标。演示模式与真实模式分别保存此开关。

要完全退出，请用菜单栏的“退出 ASFManager”或 ⌘Q。真实模式会逐个确认游戏已停止，并保持卡牌挂机暂停。若确认失败，主窗口会显示等待中的账号。未开启常驻时，关闭主窗口仍按正常退出流程处理。常驻不会阻止 Mac 休眠。

## 从源码运行

需要 Python 3.12 或更新版本。Mac 使用原生 ARM64 Python。若已下载 ZIP，在终端进入解压后的项目目录，从第三行开始执行。

```sh
git clone https://github.com/styxyyc/ASFManager.git
cd ASFManager
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m asf_controller
```

要从源码启用原生窗口，先在安装了 Xcode 26 或更高版本的 Mac 上执行 `python tools/build_mac.py --ui-only`，再运行 `python -m asf_controller`。未构建原生界面时沿用 Qt 窗口。

上面的命令进入演示模式，不连接 ASF。首次启动会在当前目录生成 `schedules.json`；仓库中的 `schedules.example.json` 是不含真实账号信息的演示示例。

Windows PowerShell 可使用：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m asf_controller
```

Windows 目前用于演示开发与测试；真实 ASF 连接和应用打包在 Mac 上验证。

### 真实模式

从源码打开真实模式后，可在设置中安装 ASF，或连接已有的本机 ASF。

```sh
python -m asf_controller --live
```

真实模式继续使用独立的 `schedules-idlebot.json` 保存所有 Bot 的计划，不转换或覆盖演示计划。文件名保留以兼容已有安装；新建真实计划为空，不自动接管任何 Bot。也可指定计划文件：

```sh
python -m asf_controller --live --config "/path/to/schedules-idlebot.json"
```

### 内置 ASF 与更新

Apple Silicon 版应用自带 [ArchiSteamFarm 7.0.0.12 官方发行包](https://github.com/JustArchiNET/ArchiSteamFarm/releases/tag/7.0.0.12)。没有外部路径设置且旧默认位置 `~/ASF-osx-arm64/ArchiSteamFarm` 不存在时，应用默认使用内置版。首次需要启动时在本机校验并解压，无需另外下载 ASF。已有启动路径继续有效。

1. 真实模式下，在屏幕左上角选择 **ASFManager → 检查更新…**，查询 [官方 GitHub Releases](https://github.com/JustArchiNET/ArchiSteamFarm/releases/latest)。也可以在“设置 → 通用”开启“启动时检查 ASF 更新”，默认关闭。
2. 有新版时，主窗口工具栏显示带向上箭头的“更新 ASF”按钮。点击后下载并安装，下载时点击进度按钮可取消。大小和 SHA-256 必须匹配。Qt 界面仍在“连接与设置”操作。
3. “设置 → 通用”显示内置版本和检查结果。使用旧路径的用户可在“原有 ASF 路径”中切换到独立的内置目录。此操作不会搬迁账号，已有计划仍按 Bot 名称匹配。需要连同已有账号迁入时请使用下文的合并安装。
4. 初次使用请点击“管理账号”，选择“创建 Bot”或“发现本机 Bot”。程序会等待本机 ASF 就绪，仍需明确接入新 Bot。已运行的本机 ASF 会优先复用。

更新只安装内置 ASF，保留旧程序版本和内置账号目录，不改动外部 ASF、不更新 ASFManager 本身。**新版在下一次启动内置 ASF 时生效**。如果旧实例仍在运行，请先正常退出 ASFManager，待其清空计划游戏，再正常退出旧 ASF 并重新打开 ASFManager。仅关闭 ASFManager 不会退出 ASF。

当前不支持 IPC 密码输入、钥匙串或远程 ASF。原单 Bot 版本已联调 ASF **6.3.10.6**；新增多 Bot 创建与认证目前通过假传输验证，尚未做真实 Steam 登录验收。其他版本需要验证接口和返回格式。

## 接入与移除已有 Bot

1. 在“管理账号”点击“发现本机 Bot”（Qt 界面为“连接与设置 → 发现已有 Bot”）。发现只读，不自动接管。
2. 选择 Bot 并点击“接入所选 Bot”，核对目标及停止策略。新 Bot 默认禁用计划，并关闭 Steam 公开反馈；接管后即使没有计划，也会清空其游戏列表并保持卡牌挂机暂停。
3. 通过工具栏或侧栏切换 Bot（Qt 界面也能点击总览卡片），分别配置计划与 Steam 状态。
4. “从 ASFManager 移除当前 Bot”会先清空该 Bot 游戏并回读确认，之后才解除接管。停止或本机保存失败时继续接管、停止并重试；其他 Bot 继续独立协调。

移除保留原时间段、所选游戏及启用状态，不删除 ASF Bot、账号或认证配置。重新发现并接入会恢复保留的计划，启用状态为开启时可能立即运行。可以移除全部 Bot，之后再发现接入。

当前支持 1—64 位英文字母、数字、下划线和连字符的 Bot 名称，首字符不能为连字符，不支持保留选择器 `ASF`、批量名称或正则目标。支持创建停用 Bot、配置及一次性账号验证；不删除 ASF Bot 或导入验证器密钥。

已有 IdleBot 的计划、ASF 路径及其他设置保持兼容；原公开反馈偏好继续适用于它。新增 Bot（包括全新接入的 IdleBot）默认关闭公开反馈，可在选中该 Bot 后单独启用。账号昵称不展示在卡片中；登录凭据不写入 ASFManager 计划或设置，发现响应的完整 BotConfig 不传入界面。

### 打开 ASFManager 终端（macOS）

在总览选中 Bot，点击“打开终端”。macOS 终端会显示该 Bot 的登录状态、当前计划目标数量和 ASF 上次回读的游戏数量。计划中有游戏未在该账号库中确认时，窗口会列出需要核对的 AppID。核对游戏后可在 ASFManager 点击“立即检查计划”重新读取游戏库。Steam 累计时长以 Steam 反馈为准。

输入字母并按回车：R 刷新账号状态，L 打开登录窗口。当前 Bot 等待选择登录方式时，Y 打开扫码，N 打开账号密码表单。密码、验证码与二维码均在 ASFManager 登录窗口处理。Q 结束终端会话，ASFManager 继续调度。切换或移除 Bot、退出 ASFManager 也会断开相应终端。

## 创建 Bot 与管理 Steam 账号

总览顶部显示所选 Bot 的 Steam 登录状态、本机 ASF 读取结果、最近确认时间和计划状态。“刷新账号状态”只读取这个 Bot。“立即检查计划”会执行正常调度。账号操作也可从“设置 → Steam 账号”进入。

1. 点击“创建 Bot”，填写独立名称。生成的配置初始停用、游戏列表为空、挂卡默认暂停、远程通信关闭且不记住会话，不含账号或密码。已有名称（含大小写变体）不覆盖。创建后通过发现列表明确接入。
2. 选中已接入 Bot，点击“手动登录”或“重新登录”。在弹窗中确认开始后，ASFManager 先保存账号维护暂停，再清空游戏。重新登录会停止并重新启动当前运行的 Bot。原时间段、所选游戏和计划开关保留。
3. ASF 提示选择登录方式时，可点“使用账号密码”立即打开输入窗口，或点“扫码登录”打开该 Bot 的扫码窗口。窗口先显示等待状态，收到二维码后，用 Steam 手机应用的 Steam 令牌扫描并确认。若二维码失效，可在同一窗口重新获取。账号密码窗口可先填写两个字段，待 ASF 请求登录名或密码后，点击“提交登录名”或“提交密码”，也可按回车确认当前字段。登录方式只需在 ASFManager 选择，等待时也可在窗口内重新连接当前 Bot。后续邮箱验证码、手机验证器代码或家庭监护 PIN 在手动登录窗口输入。ASFManager 仅向本机 ASF 提交当前步骤，取消或关闭会清空输入。二维码由本机根据 ASF 返回的 Steam 挑战生成，随挑战更新。若 ASF 直接要求其他验证，请跟随当前步骤。
4. 如果总览提示本机 ASF 未连接，点击“处理 ASF 连接”，再点击“启动或重连 ASF”。ASFManager 会复用正在运行的服务，或启动设置中的 ASF，等到接口就绪后自动读取当前账号。平时“刷新账号状态”只读取 ASF 的实际连接和待验证步骤；请求成功不代表已登录。确认已登录后点击“恢复计划”，按原计划继续；维护暂停保存在本地，重启 ASFManager 不会自动解除。
5. “配置当前 Bot”可修改在线状态和“允许 ASF 在本机保存会话令牌”。配置前先清空游戏并暂停计划，更新时保留其他 ASF 字段；新 Bot 的会话保存默认为关闭。先刷新账号状态才能打开配置。
6. “断开登录”会清空游戏、断开该 Bot 并禁用 ASF 自动启动，原计划继续处于维护暂停；不结束整个 ASF、不影响其他 Bot。

ASFManager 不读取 ASF 的账号配置文件或数据库，不提供密码导出、任意 JSON 导入或验证器密钥入口。Steam 认证仍由 ASF 与 Steam 官方完成；ASFManager 不直接把登录名、密码或验证码发送到公网服务。已有 ASF 可能保存了密码、令牌或验证器；断开和关闭会话保存不会删除或撤销这些材料。更换 Steam 账号请创建独立 Bot，避免旧会话与验证器混用。Python/Qt 无法保证所有内存副本可被物理擦除。

如果创建结果未确认，先重新发现 Bot 再处理，避免重复创建。账号操作或本地暂停保存失败时显示固定错误，不展示服务器响应内容；登录输入需要按最新验证步骤重新填写。

## 构建与安装 Mac 应用

预编译应用作为发行附件提供，Git 源码不含应用包或 ASF 本体。首次完整构建会下载并校验固定版本的官方 Apple Silicon 压缩包，之后可复用 `build/asf/ASF-osx-arm64.zip`。仅构建原生界面无需下载。请先安装完整的 Xcode 26 或更高版本并选作当前开发工具，再在 Mac 的虚拟环境中执行：

```sh
python -m pip install 'pyinstaller>=6.16,<7'
python tools/build_mac.py
python tools/install_mac.py
```

构建输出为 `dist/ASFManager.app`；安装工具将它复制到 `~/Applications/ASFManager.app` 并注册到启动台。之后可搜索“ASFManager”打开，无需运行 Codex、终端或单独安装 Python。

- 应用名称和可执行文件均为“ASFManager”，标识为 `local.asfmanager`；图标采用分层表环、三枚短刻度和连杆，提供 Icon Composer 工程、SVG、PNG 和多尺寸 ICNS。
- 应用默认真实模式，可用 `--demo` 启动演示模式。
- 更新前请完全退出控制端。安装器会校验旧版“游时”或 ASFManager 的应用标识并备份应用。旧数据目录会迁移至 `~/Library/Application Support/ASFManager/`，旧路径保留兼容链接，确保仅一份计划和控制锁。
- 首次安装可迁移源码目录的真实计划；已有应用计划和设置不会被覆盖。
- 构建脚本使用本机临时签名。GitHub 上的预编译应用也使用本机临时签名，未进行 Apple 公证。

### 合并安装已有 ASF

如需将默认目录 `~/ASF-osx-arm64/` 的独立 ASF 与控制端合并，请先正常退出控制端和 ASF。构建后用 `python tools/install_mac.py --adopt-asf` 代替普通安装命令。此选项仅用于明确决定迁入且尚未创建内置数据目录的用户。安装器整体移动原 config 目录，保留账号、计划和设置，把旧程序移至应用数据目录的 backups 下。已存在的内置数据不会自动合并。后续更新只需正常安装。

## 设置每日计划

1. 打开“每日计划”，新增或编辑时间段。新建时优先从 09:00 起找两小时空档。空档都不足两小时时，推荐最长的一段。全天排满时，默认先保存为暂停时段。
2. 在列表或封面游戏库中按名称或 AppID 搜索，用“只看已选”核对游戏。清除筛选保留勾选，取消不提交，最多选择 32 款。搜索框内按回车不会提交。
3. 选择 Steam 展示方式并保存。同一 Bot 的已启用时段不能重叠，编辑器会指出冲突时段。可调整时间或取消勾选“启用此时间段”。保存时段不会打开账号的自动执行开关或解除维护暂停。

开始时间包含，结束时间不包含。例如 `23:00—01:00` 表示每天 23 点到次日 1 点；起止相同无效。时间按配置的 IANA 时区计算，默认 `Asia/Shanghai`。

### 展示哪款游戏

- **运行全部所选游戏**：保持多开，Steam 展示哪款不固定。
- **运行全部，优先展示指定游戏**：所有已勾选游戏照常运行，指定游戏排在下发给 ASF 列表的首位。Steam 通常展示首位游戏，但不作保证，可在“Steam 实际反馈”中核对是否展示了指定游戏。

优先展示也不能绕过 Steam 隐私、隐身状态或服务器更新延迟。控制端不使用自定义非 Steam 游戏名来冒充真实游戏。旧计划没有 `display_game` 字段时继续原来的多开行为。

### 调度和退出行为

真实模式启动、保存后立即检查，正常运行时每分钟协调一次。它分别更新已接管 Bot 的 `GamesPlayedWhileIdle`，并设置 `FarmingPreferences` 的“默认暂停卡牌挂机”标志；保留其余配置字段。

**空计划、离开时间段、禁用计划或正常退出都会清空已接管 Bot 的游戏列表。** 启动空计划也会清空原有空闲游戏列表。自动卡牌挂机保持暂停，退出时不恢复之前的游戏列表或挂卡设置。ASF 重载配置可能短暂重新登录。

正常退出时，“正在安全退出”会显示已确认的账号数，全部确认后窗口自动关闭。部分失败不阻止其他 Bot 清空。需要重试时，窗口会列出尚未确认停止的账号，每 5 秒自动重试，也可以点“立即重试”。退出 ASFManager 不结束整个 ASF。Mac 睡眠、强制退出或崩溃期间无法调度，ASF 可能继续最后配置的游戏。此时应重新打开 ASFManager 或在 ASF 中处理。

若 Steam 登录后很快再次断开，且 ASF 本机日志出现 `LogonSessionReplaced`，请检查是否有另一份 ASF 或其他程序使用同一账号登录。保留 ASFManager 连接的本机 1242 实例，正常退出重复实例，避免多个进程反复替换登录会话。网络恢复后，账号维护暂停仍须在确认已登录后通过“恢复计划”解除；原时间段与启用状态会保留。

## Steam 状态、反馈与累计时长

在“设置 → Steam 账号”选择在线、离开、忙碌或隐身。状态更新在后台执行，只修改当前所选 Bot 的 `OnlineStatus`；回读 ASF 配置后确认。“保持 ASF 现有状态”不提交修改。

总览中的“Steam 公开反馈”（Qt 界面为“Steam 实际反馈”）显示公开资料中的当前游戏和部分近期游戏的累计时长，并标注来源、更新时间和本次打开后观察到的变化。只读取当前所选且已启用反馈的 Bot，可单独刷新，也可在设置中按 Bot 关闭读取。切换 Bot、账号身份改变或关闭反馈后，旧请求结果不会填入新视图。

总览优先显示当前 Bot 的状态与停止原因，区分账号维护、待验证、Bot 停用、尚未登录、计划关闭和时间段外，并提供“处理连接 / 账号”入口。公开反馈关闭时保留说明和设置入口；读取失败会提示网络连接、DNS、证书、超时或资料格式问题，刷新期间显示进度。公开反馈失败不会暂停计划调度；ASF 已登录与 Steam 公开展示仍需分别核对。

- 公开状态只展示单款游戏，不能枚举全部 ASF 多开游戏；未展示不代表所有游戏都已停止。
- 显示“游戏中但未公开具体游戏”时，通常是 Steam 隐私里的“游戏详情”不是公开。ASFManager 会依次尝试公开资料的 `inGameInfo`、状态文字中的游戏名（按游戏库唯一匹配 AppID），配置 `ASF_CONTROLLER_STEAM_API_KEY` 时再用 GetPlayerSummaries 补充。
- 无密钥模式使用公开资料中的 `hoursOnRecord`，按约数显示，不把近期时长或本地运行计时当作累计时长。
- 未返回的数据是未知，不当作 0；读取失败保留旧记录和旧时间戳并标注失败。
- 观察到的增长也可能来自其他设备，不能归因于某个计划。

可选的 `ASF_CONTROLLER_STEAM_API_KEY` 启动进程环境变量支持读取 [Steam GetOwnedGames](https://partner.steamgames.com/doc/webapi/IPlayerService) 的 `playtime_forever` 分钟数据，通常每 5 分钟刷新，手动刷新可立即查询。密钥只发送至 Steam 官方 API，不写入计划或日志；仍受账号隐私限制。启动台通常不继承终端环境，当前没有界面保存密钥的入口。

## 封面资料与隐私

封面库只向 Steam 官方商店/CDN 发送公开 AppID，按可见卡片加载，最多两个下载线程。本机缓存包含游戏名称、图片和获取时间，不包含 Bot、SteamID、令牌或计划；资料失败时保留名称和占位图，可继续选择游戏。可以更新可见资料，或关闭自动获取。

网络用途分开处理：

| 用途 | 地址及数据 |
| --- | --- |
| 内置 ASF 更新 | GitHub 官方仓库的公开版本与 Apple Silicon 安装包，不发送账号、计划或 Steam API 密钥 |
| ASF 控制 | 固定 `127.0.0.1:1242`，仅管理明确接入的 Bot |
| Steam 公开反馈 | 直接向 Steam 官方查询该账号的公开资料，需要 SteamID |
| 可选时长 API | 向 Steam 官方 API 发送 SteamID 与用户提供的 API 密钥 |
| 名称、图标、封面 | Steam 官方商店/CDN，仅发送 AppID |

请求不使用代理。仅安装包下载允许从 GitHub 转交一次到指定的官方资源主机，其他请求不跟随重定向。应用不提供公网控制服务或任意命令入口。应用包和源码仓库不包含真实 Bot 配置、密码、令牌、个人计划、缓存或联调报告。

Mac 应用数据存放于 `~/Library/Application Support/ASFManager/`：

| 文件或目录 | 内容 |
| --- | --- |
| `schedules-idlebot.json` | 所有 Bot 的真实每日计划及接管标记（含保留计划） |
| `settings.json` | ASF 启动路径、本机界面偏好（含深色 / 浅色 / 跟随系统外观）及每个 Bot 的公开反馈开关 |
| `asf-runtime/versions/` | 按版本独立安装的 ASF 程序 |
| `asf-runtime/data/` | 内置 ASF 的工作目录，包含 ASF 管理的账号、配置及日志，请勿公开 |
| `game-media/` | Steam 公共游戏资料缓存 |
| `idlebot-control.lock` | 防止多个控制端同时接管本机 ASF；沿用旧锁名以兼容旧版 |
| `backups/` | 安装工具保留的旧应用 |

新字段写入后的计划不保证能被旧版读取，回退前请备份计划。安装工具将数据目录设为仅当前用户可访问，计划与设置也仅当前用户可读写。计划保存使用原子替换，但不内置计划历史备份，重要计划请自行备份。

## 测试与诊断

以下常规测试不访问真实 ASF，也不改变账号：

```sh
python -m unittest discover -s tests -p 'test_*.py' -v
QT_QPA_PLATFORM=offscreen python tests/gui_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_live_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_multi_bot_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_accounts_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_runtime_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_gallery_smoke.py
```

构建原生窗口后，可在 Mac 上运行以下两组测试。它们使用临时数据与内存传输，短暂显示测试窗口和菜单栏图标，不控制现有 ASF。

```sh
python tests/gui_mac_smoke.py
python tests/gui_mac_live_smoke.py
```

GUI 预览图已被 Git 忽略。请勿上传真实账号截图、日志、配置或诊断报告。只读本机 ASF 诊断：

```sh
python -m asf_controller.probe
```

隔离验证真实 ASF 冷启动：

```sh
python tools/verify_asf_boot.py
```

加上 `--bundled` 可验证刚构建的应用包内的 ASF。两种方式都使用空配置和本机 1243 端口，不复制账号，不停止现有 ASF，测试后关闭自己的进程。

开发结构、验证范围和后续工作见 [DEVELOPMENT.md](DEVELOPMENT.md)。使用编程代理继续开发前，请先阅读 [AGENTS.md](AGENTS.md)。


## 参与和许可

普通问题请参考[贡献指南](CONTRIBUTING.md)，安全问题请按[安全政策](SECURITY.md)私下报告。请用合成数据复现问题。只管理自己有权使用的账号，并自行核对适用的平台规则。

本项目原创代码按 [MIT 许可证](LICENSE) 开源，允许使用、修改和商用，分发时须保留版权及许可声明。ASF、Qt for Python、Segno、tzdata 等组件各自使用原许可，详见[第三方说明](THIRD_PARTY.md)。
