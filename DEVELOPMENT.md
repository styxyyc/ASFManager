# ASFManager 开发说明

[English development guide](CONTRIBUTING.md#english) · [版本记录](CHANGELOG.md)

后续开发先阅读 [AGENTS.md](AGENTS.md) 中的协作、隐私与真实 ASF 联调约定；安装和使用说明见 [README.md](README.md)。

## 当前版本与范围

当前版本为 **0.4.0**。目标平台为 macOS Apple Silicon，使用 Python 3.12+、PySide6-Essentials 和 tzdata。Windows 保留演示开发路径，真实 ASF 联调和 `.app` 打包在 Mac 上进行。

真实模式管理显式接入的多个本机 Bot，IPC 固定 `http://127.0.0.1:1242`。支持发现、接入及停止确认后的移除；支持创建停用 Bot、受限配置和一次性账号认证；不删除 ASF Bot、不持久化 ASFManager 凭据、不开放远程连接或任意命令。

本文件记录当前设计和可重复的验证方式，不保存本机身份、账号快照、游戏库数量、真实计划、凭据或私有路径。

## 本地开发

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m asf_controller
```

源码默认演示模式，`--live` 启用真实模式，`--config` 指定计划文件。Mac 应用默认真实模式，`--demo` 可切换演示模式。迁移平台时重新创建虚拟环境。

真实联调前先运行只读诊断，确认 ASF 版本、本机 IPC 和账号状态，不要求粘贴密码，也不输出完整 BotConfig。真实写入验收应明确目标与停止策略；常规自动测试使用假传输。

## 模块职责

| 模块 | 职责 |
| --- | --- |
| `models.py` | 配置、时间段、AppID、展示游戏和重叠校验 |
| `scheduler.py` | 不依赖 Qt 的每日决策、协调、失败重试 |
| `storage.py` | JSON 读取、校验、原子保存 |
| `mock.py` | 演示账号、游戏库及内存客户端 |
| `ipc.py` | 本机 Bot 名称发现、显式目标白名单、配置更新与独立游戏库 |
| `bot_control.py` | 工作线程内逐 Bot 协调、状态更新和故障隔离 |
| `accounts.py` | 最小配置创建、受限账号操作及一次性敏感输入 |
| `account_ui.py` | Bot 创建/配置/验证对话框、账号维护暂停与恢复 |
| `asf_runtime.py` / `runtime_ui.py` | 离线发行包、官方更新、安装和两套设置界面共用的操作 |
| `asf_process.py` | 复用/启动 ASF、启动路径和监听地址检查 |
| `steam_status.py` | Steam 公开状态、累计时长、可选分钟 API |
| `game_media.py` | 官方公共资料白名单、下载限制、磁盘缓存 |
| `game_gallery.py` | 封面多选、异步资料服务、卡片绘制 |
| `ui.py` | 通用总览、计划编辑器、演示时钟 |
| `macos/*.swift` | AppKit 工具栏、分栏控制器、SwiftUI 总览、计划和设置 |
| `mac_ui.py` | 同进程原生窗口桥接、显示快照、按 Bot 和计划 ID 校验操作 |
| `live_ui.py` | 真实界面、后台任务、在线状态选择、退出清理 |
| `visuals.py` / `theme.py` | Qt 原生绘制、动效和统一样式 |
| `preferences.py` / `app_paths.py` | 本机偏好原子更新、数据路径 |
| `probe.py` / `diagnostics.py` | 只读诊断和安装验收 |
| `__main__.py` | 启动参数、图标、配置和单实例锁 |

## 调度约定

配置版本仍为 1；增加可选 `mode`（`demo` / `live`）和每个 Bot 的 `managed`、`account_paused`（默认 false）。旧计划缺少 `managed` 时默认为 true；移除保存 false，并保留 schedules 和 enabled。新真实计划为空并标记 live；演示计划标记 demo。拒绝把标记为 demo 的文件用于真实模式，对未标记且包含三个旧演示 Bot 的文件也拒绝自动接管；接入保存后标记 live，真实 Bot 可使用与演示相同的名称。新字段不保证能由旧版读取。开始包含、结束不包含，结束早于开始表示跨午夜；起止相同无效。每日时间按 IANA 时区解释，默认 `Asia/Shanghai`。同一 Bot 的已启用时间段不可重叠，跨午夜也参与校验。

`Schedule.games` 保存已选游戏，最多 32 个 AppID。新增可选字段 `display_game`：

- 缺失或为 `null`：继续运行全部所选游戏。
- 为有效 AppID：必须属于 `games`，调度仍运行全部所选游戏，并把它排在 `GamesPlayedWhileIdle` 首位（其余按 AppID 升序）。

旧计划可直接读取，默认行为不变。保存后的新字段不保证能被早期版本读取；回退前应备份计划。Steam 通常展示列表首位游戏，但多开展示顺序不受保证，界面称为“优先展示”，不包装为强制展示能力，也不使用自定义游戏名称冒充 Steam 反馈。写入时按顺序比较，仅顺序变化也会写入；回读以集合确认，`Bot.games` 保留 ASF 返回顺序。反馈区会区分“展示了指定游戏”和“展示了计划中的其他游戏”。

每分钟协调，启动和保存后立即检查；Qt 倒计时每秒刷新。保存采用临时文件与原子替换，损坏文件不覆盖。真实模式使用全局锁，另有计划文件锁；不支持运行期间外部热更新。

## ASF 接入规则

`LocalASF` 仅允许显式接管目标的查询/配置接口、暂停挂卡接口和精确的只读游戏库命令，以及只读 Bot 名称发现；不接受任意命令或外部 URL。HTTP 响应上限为 8 MiB，禁用代理和重定向。

1. 更新前 GET 新鲜 BotConfig，保留其他返回字段和插件字段。
2. 计划协调仅改 `GamesPlayedWhileIdle` 和 `FarmingPreferences` 的默认暂停位（1）。
3. 在线状态选择仅改 `OnlineStatus`，允许在线、忙碌、离开、隐身；初始化不提交状态修改。
4. 敏感字段由 ASF API 在服务端保留，不读取本地 Bot 密码文件。
5. HTTP 保存成功后继续 GET 确认；不能把“已提交”当作“已生效”或“已累计时长”。

ASF 重载配置可能重新初始化 Bot 并短暂重连。时间段外、禁用或正常退出时清空游戏列表，卡牌挂机保持暂停，不恢复原有列表或挂卡设置。运行时挂卡被手动恢复时，会重新暂停对应的已接管 Bot。

游戏库命令为 `owns <已接管的名称> regex/.*`，按 `app/ID | 名称` 解析、去重；解析失败或未确认拥有的 AppID 不作为有效运行目标。游戏库获取失败不应阻止清空游戏列表。

ASFLauncher 已运行时复用本机 IPC，否则启动选定的本机可执行文件。只使用参数数组，不经过 shell；不向子进程传递应用 API 密钥。启动前拒绝非回环 IPC 地址。当前支持创建停用 Bot、受限配置及 Input 认证；不实现删除 ASF Bot、IPC 密码输入或钥匙串。

## 内置 ASF

完整构建将 `asf_runtime.PINNED` 指定的官方 [Apple Silicon 发行包](https://github.com/JustArchiNET/ArchiSteamFarm/releases/tag/7.0.0.12) 原样放入 `Contents/Resources/asf/`，含原许可。固定版本、字节数与 SHA-256 一起维护。构建缓存、包内资源、安装暂存副本和首次展开均校验。禁止从本机已安装 ASF 收集文件。`--ui-only` 跳过此流程。

`ASFLauncher` 先复用回环 IPC。已保存的外部路径和旧默认文件优先，新安装缺少外部文件时可用内置版。显式选择用 `asf_internal` 合并保存，切换内置版保留 `asf_executable`。内置版按 [ASF 的 --path 参数](https://github.com/JustArchiNET/ArchiSteamFarm/wiki/Command-line-arguments) 分离程序与工作目录。首次新建 `asf-runtime/data/` 时初始化仅回环 IPC、Headless 和禁用自动更新的全局配置。后续不重建此目录，不读写 Bot 文件。发现与创建在原串行队列等待冷启动，取消后不重试账号操作。

原生界面通过应用菜单手动检查，或用户明确开启启动检查后每次启动检查一次。检查仅 GET `api.github.com/repos/JustArchiNET/ArchiSteamFarm/releases/latest`，限制 1 MiB。只接受非草稿、非预发布、四段版本、精确文件名和仓库 URL、完整 [GitHub SHA-256 摘要](https://docs.github.com/en/rest/releases/assets)。独立 HTTPS 客户端禁用代理和自动重定向，只允许固定 `github.com` 下载路径的一次 302 转交至 `release-assets.githubusercontent.com/github-production-release-asset/`。不传送本机版本、Bot、SteamID、设置或密钥，不显示原始错误或签名 URL。更新下载使用独立单线程，Qt 定时器在主线程处理进度和结果，关闭时取消，不占用 ASF 停止队列。

限制下载 100 MiB、解压 400 MiB 和 5000 个条目，拒绝路径穿越、链接、特殊文件和错误的程序架构，跳过 config 与 logs。校验通过后同卷重命名到 `asf-runtime/versions/<版本>/`，保留旧版本，按数字选择最高已安装版本。内置包仅用于尚无安装的首次启动。更新不结束已有实例、不自动迁移外部 Bot、不替换签名应用，下一次内置 ASF 冷启动才生效。旧版本暂不自动清理。

`tests/test_asf_runtime.py` 使用合成归档和假 HTTPS，`tests/gui_runtime_smoke.py` 覆盖设置操作、下载重试与退出取消。`python tools/verify_asf_boot.py --bundled` 仅使用构建产物、独立空目录和 1243 端口。空配置启动仅验证 IPC 就绪和空 Bot 列表，未验证新版的真实账号登录或 Steam 展示。

原生更新入口使用 Qt 的 ApplicationSpecificRole，插入左上角应用菜单。Swift 工具栏只在有新版本时插入更新按钮；进度、取消和错误共用 RuntimePanel。检查与安装不调用计划刷新。菜单栏常驻隐藏与完全退出分开处理，退出完成时停止界面定时器、释放状态项并撤销程序坞显示。源码原生窗口和原生冒烟测试在创建 QApplication 前设置进程名称和图标。

## 线程与界面

- ASF 请求和 Bot 发现均在单工作线程串行执行；繁忙期间保存的新配置、接入、移除和退出会排队协调，保留最新目标。逐 Bot 隔离故障；状态修改失败不阻断计划协调。
- 移除请求先在工作快照中禁用该 Bot，停止并回读确认后才原子保存 managed=false；停止或保存失败时保留接管并重试，不恢复运行中的计划。退出时逐个停止所有已接管 Bot，失败保持窗口，可修改连接设置或手动重试。
- 新增 Bot 的公开反馈关闭状态先保存，再保存接管计划，隐私设置保存失败时拒绝接入。旧 IdleBot 继承已有全局偏好；独立开关使用 steam_feedback_by_bot，保留原全局字段。Steam 快照和观察基准在切换、身份变化与关闭反馈时清空；回调校验 Bot、身份及请求代次，丢弃过期结果。
- Steam 公开反馈使用独立线程，超时不阻塞计划协调或停止请求。
- 封面资料最多两个下载线程、四个待完成任务，按可见卡片加载。
- Qt 主线程更新控件、缩略图和反馈快照，不执行网络调用。
- 原生关闭显示安全退出动画，协调线程仅在停止回读成功后发出逐账号进度，由主线程展示。最终结果仍以完整回读为准，失败保持窗口并重试；睡眠、崩溃和强制退出没有调度保障。

封面库以 AppID 保存勾选。搜索、名称更新和过滤不改变选择；取消不提交，确认后同步到编辑器。按原名称和新名称均可搜索。键盘可切换勾选，超出 32 款时禁止确认。

### macOS 原生窗口

在 Apple Silicon 和 macOS 14 以上（含 14）使用 Cocoa 平台插件和 `ASFManagerUI.dylib`。开发时先执行 `python tools/build_mac.py --ui-only`，在源码目录运行 `python tests/gui_mac_smoke.py` 验证。该测试使用临时演示计划，会打开并关闭原生窗口。原生模块未构建、架构或系统不支持、离屏测试时沿用 Qt 界面。原生窗口默认跟随系统，手动选择写入独立的 `mac_appearance`，保留旧版 `appearance` 和其他偏好。

启动时保留 Qt 的主窗口、关闭委托与后台工作队列，在同一窗口挂载 AppKit 分栏和原生工具栏。SwiftUI 只接收当前视图用的字段，沿用每秒心跳并在操作后刷新。Swift 操作通过 Qt 排队信号返回主线程，按当前 Bot 和计划 ID 再次定位，复用既有输入校验、确认弹窗和写入流程。账号验证、计划编辑器与封面库仍使用 Qt 对话框和系统样式。凭据、登录挑战、SteamID、完整配置和原始网络响应不传给 Swift。计划编辑器显示单段时长和跨午夜提示，起止相同不能保存。

- `BotPlan.suggested_times()` 在按起点排序的每日循环时段间寻找空档，仅考虑启用时段。`conflict()` 按半开区间检查重叠，编辑时排除原 ID，最终仍通过 `Config.validate()` 校验。原生菜单复制时仅传递源 ID，编辑器用原游戏和展示偏好填充新草稿，保存时另建 ID。
- 编辑器按 AppID 维护选择，媒体回调更新名称和图标时阻止勾选信号。列表和封面库共用 `GameSearch`，搜索时按回车不会接受对话框。
- 总览和 Steam 对照使用 `LiveWindow.display_decision()` 从当前本地计划计算目标，不覆盖工作线程返回的决策。目标变化时等待 ASF 确认，账号尚未回读时不显示空列表。原生时间轴只绘制启用时段，合计为计划时长。
- 关闭期间原生桥仅放行 `retryStop`，只在未确认且空闲时重试停止。失败名单由逐个回读结果生成，手动重试取消单次计时器，全部确认之前仍保留窗口和单实例锁。

菜单栏由 `macos/MenuBar.swift` 使用 NSStatusItem 和 AppKit 绘制。外环和独立连杆适应菜单栏自身的明暗，关节保留黄点。`keep_in_menu_bar` 与 `demo_keep_in_menu_bar` 分开保存，默认关闭。原生窗口只在图标可用、已开启常驻且未请求退出时拦截关闭。主窗口关闭到菜单栏时，AppKit 切换到 `.accessory` 隐藏程序坞图标。重新显示主窗口或等待退出确认时恢复 `.regular`，最小化和 ⌘H 不切换。隐藏期间保留计时器、单实例锁与串行工作队列，允许系统休眠。菜单退出和应用退出都先显示窗口并走已有的逐个停止确认。菜单只显示登录数量，不展示身份。

`python tests/gui_mac_live_smoke.py` 使用内存传输和临时目录验证隐藏时跨越时段边界、恢复窗口、应用退出和失败重试。测试不会连接已有 ASF。

### Qt 兼容界面视觉与动效

- 视觉方向「夜航」：深靛蓝底色，另有浅色主题。两套色板在 `theme.py` 的 `PALETTES` 中，QSS 由 `theme.stylesheet()` 按当前色板生成；自绘组件绘制时读取 `theme.XXX`，新增颜色须同时加入两套色板。勾选框与下拉箭头使用 `assets/ui-*.svg`。
- 外观在设置页切换「深色 / 浅色 / 跟随系统」，即时生效，以 `appearance` 字段合并保存到 `settings.json`，启动时读取。切换后 `theme.refresh_windows` 调用各窗口的 `apply_theme_styles` 刷新样式、图标与缓存；跟随系统时监听系统外观变化。主视觉与操作提示在两种主题下都保持深色。
- `visuals.py` 提供：磁吸按钮（光标吸附、内部光斑、液滴波纹）、`TiltCard` 3D 视差账号卡、液态导航指示器 `LiquidIndicator`、流动波面进度条 `LiquidProgress`（保留 `QProgressBar` 接口）、液态极光主视觉 `HeroCard`、缓存背景 `Backdrop`。封面库卡片悬停时随光标透视倾斜。
- 所有动效响应「启用界面动效」开关（`set_motion_enabled`）；弹簧动画共用一个 60fps 节拍，无订阅者时停止，组件隐藏即退订。主视觉仅在页面可见时运行，光标不在其上时降为 30fps，首次出现时极光淡入。
- 性能约束：主视觉背板按 1 倍像素离屏合成（极光层 1/4 分辨率），静态层按尺寸缓存，透视绘制用快速采样；新增自绘线条优先使用整数线宽，避免慢速描边路径。改动后用 `gui_live_smoke.py` 连续多次运行确认首帧不阻塞事件循环。

## Steam 数据与网络边界

总览将当前状态卡前置，显示维护暂停、验证、Bot 停用、登录连接、计划开关及区间等待原因，提供连接与账号设置入口。真实模式隐藏演示输入和体验按钮。公开反馈关闭时保留卡片说明、隐藏时长表，不发起读取；缺少账号身份时说明登录前置条件，刷新按钮在请求期间禁用并显示进度。渲染缓存包含当前 Bot、反馈开关、维护状态、身份及读取状态。公开读取失败使用固定的 DNS、TLS/证书、超时、HTTP 或格式说明，不回显原始异常、URL 或身份，也不改变代理和重定向限制。

本次回归：64 项单元测试、五组 GUI 冒烟通过，使用临时合成数据与假传输；补充网络错误分类与脱敏、断线/验证/停用/维护原因、身份缺失、关闭反馈后的空状态及刷新进度检查。真实诊断结果不写入仓库；模拟通过不代表 Steam 登录或游戏展示恢复。

优先展示与游戏详情兜底：单元测试覆盖首位顺序写入、仅顺序变化重写、http/查询参数/图片路径 AppID、stateMessage 名称、GetPlayerSummaries 同账号校验；五组 GUI 冒烟及临时界面检查（指定游戏/其他游戏/仅名称匹配/无详情提示）使用假传输通过。Steam 是否实际展示首位游戏尚未真实验收。

公开资料读取校验 SteamID64，只解析目标账号；当前游戏依次来自 `inGameInfo`（gameLink 兼容 http/https、尾斜杠与查询参数，缺失时从 gameIcon/gameLogo 路径取 AppID）、`stateMessage` 的 “In-Game<br/>名称”（仅名称时在当前 Bot 游戏库中唯一精确匹配 AppID）；配置 API 密钥且仍缺 AppID 时再请求 GetPlayerSummaries，仅接受同一 SteamID 的 `gameid`。总时长来自 `mostPlayedGames.hoursOnRecord`，不是 `hoursPlayed`。公开时长按约数显示；缺失是未知，真实 0 分钟才显示为 0。

可选环境变量 `ASF_CONTROLLER_STEAM_API_KEY` 使用 GetOwnedGames 的 `playtime_forever`，通常五分钟缓存，手动可强制刷新。密钥只发往 Steam 官方 API，不保存到偏好或计划，不输出到错误信息。

快照保留来源、更新时间及读取错误；过期状态不用于确认计划。观察基准按账号、来源和精度区分，仅保留本次会话。单款公开展示不能证明完整多开列表；时长增长也不能归因于某一计划。

资料下载只接受 HTTPS Steam 官方商店/CDN，禁止代理与重定向，限制 AppID、响应大小、图片像素与解码尺寸。只按 AppID 获取公共名称、封面与缩略图；不发送 Bot、SteamID、令牌、计划或整个游戏库。缺失资料负缓存一小时，可手动重取。

`settings.json` 的偏好更新应合并已有字段，不能覆盖 ASF 启动路径。只有偏好而没有启动路径时仍使用默认路径。真实计划、设置、缓存、截图、报告和 ASF 账号文件不入库。

## 验证

截至 2026-10-21，版本 0.3 在 macOS 15.6.1 ARM64、Python 3.12.14、PySide6-Essentials 6.12.0 上验证；真实 ASF 联调版本为 6.3.10.6。

```sh
python -m unittest discover -s tests -p 'test_*.py' -v
QT_QPA_PLATFORM=offscreen python tests/gui_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_live_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_multi_bot_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_accounts_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_runtime_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_gallery_smoke.py
```

第一批扩展前基线为 38 项单元测试及三组 GUI 冒烟通过，覆盖时间边界、跨午夜、重叠、保存失败、故障恢复、外部配置漂移、退出清理、状态更新字段保留、单款展示、旧计划读取、缓存和封面选择交互。GUI 测试使用假传输与临时数据，不访问真实 ASF。

真实验证范围：

| 项目 | 范围 |
| --- | --- |
| 本机连接、账号、游戏库 | 只读验收通过，未公开账号快照 |
| 游戏列表配置与清空 | 已做有限真实写入/回读验收，保留其他字段 |
| ASF 冷启动 | 空配置隔离实例、本机 1243、无 Bot；未重启现有实例 |
| Steam 公开反馈 | 状态和部分累计时长真实读取通过 |
| 官方游戏资料 | 名称、缩略图、封面真实下载与渲染通过 |
| 在线状态修改 | 字段更新、回读、排队及失败分支自动测试；不同 Steam 客户端最终展示仍需核对 |
| 可选分钟 API | 使用模拟响应验证，本次未用真实密钥做线上验收 |
| Mac 应用包 | 12 项安装验收、ARM64、签名、名称、图标及启动台登记通过 |

只读诊断为 `python -m asf_controller.probe`。`tools/verify_asf_boot.py` 用隔离空配置测试冷启动，结束后只关闭测试进程。隐藏参数 `--verify-install <本机报告路径>` 使用临时演示计划检查打包界面，随后按真实计划只读查询已接管账号，仅为在线账号读取游戏库，不启动 ASF 或主动查询公开资料。报告只含应用名、检查结果和数量。

macOS 终端由当前 ASFManager 进程通过临时私有 Unix socket 接入，复用窗口的串行账号操作和脱敏状态。仅在用户打开终端时建立通道；每次绑定一个已接管 Bot，断开后回收。单字母操作固定，账号验证由 ASFManager 窗口完成。终端不启动第二个 ASF。计划等待库内 AppID 确认时，总览与终端显示缺失项，当前 Bot 的游戏库可通过“立即检查计划”重新加载。

## 打包与安装

```sh
python -m pip install 'pyinstaller>=6.16,<7'
python tools/build_mac.py
python tools/install_mac.py
```

打包入口 `packaging/macos_entry.py`，输出 `dist/ASFManager.app`。使用完整的 Xcode 26+，由 `xcrun swiftc` 编译原生窗口，`actool` 把 `packaging/ASFManager.icon` 分层资源编译为 Assets.car。浅色使用白底蓝环和独立的 `Depth.png` 柔影层。深色使用 `DialDark.svg`、`TicksDark.svg` 及蓝色渐变，深色和单色外观都隐藏柔影。用 Icon Composer 导出 Default、Dark、ClearLight、ClearDark 核对四种外观。修改图标时同步维护 `asf_controller/assets/asfmanager.svg`，构建时生成浅色兼容 PNG 和多尺寸 ICNS。冻结后将启动器的 SDK 标记与 Swift 界面使用的 SDK 对齐，最后重新临时签名。名称与可执行文件均为“ASFManager”，标识 `local.asfmanager`。

若当前 Python 发行版在 `ssl.py` 旁提供公开的证书拒绝列表，构建时一并收集，保留运行时的安全策略，避免冻结后的 HTTPS 上下文因资源缺失而无法初始化。不关闭证书校验，不把开发机器的私有证书、环境变量或凭据打包。打包后需实际启动真实界面核对初始化，源码 GUI 验收不能替代此项。

安装位置为 `~/Applications/ASFManager.app`，数据位于 `~/Library/Application Support/ASFManager/`。安装器验证签名，拒绝覆盖其他同名应用；更新自己的旧版时保留本机备份，并保留已有计划和设置。安装前必须完全退出控制端，不强制结束 ASF。升级时核验旧版“游时”的标识和可执行文件。持有旧控制锁期间迁移数据目录，原路径以相对符号链接兼容旧版。两套目录并存且不指向同一位置时拒绝自动合并。应用注册失败会还原旧包。环境变量 ASFMANAGER_DATA_DIR 优先，旧版 YOUSHI_DATA_DIR 仍可使用。

显式 `--adopt-asf` 仅支持已停止的默认独立安装。控制锁内检查运行状态、来源和目标冲突，校验程序后将 config 同卷重命名至私有工作目录，保留旧程序备份。只补齐缺失的全局配置，不解析账号文件。设置写入异常时还原目录，安装器同步恢复旧包。普通安装不触发迁移。测试见 `tests/test_adopt_asf.py`。

打包目录只能包含运行环境、源码与公共资源，不能收集工作目录或用户数据目录。检查最终文件清单，排除 ASF 配置、计划、设置、数据库、认证文件、缓存与日志。当前仅临时签名；公开二进制发布还需单独处理 Developer ID、公证和分发流程。

## 后续工作

- 登录启动、睡眠/唤醒协调和退出异常恢复。
- IPC 密码及钥匙串、ASF Bot 删除、旧认证材料撤销与更多认证方式。
- 更完整的 Steam 实际多开反馈、公开 XML 格式变化与缓存失效处理。
- 更多 ASF 版本及原生窗口行为测试、安装升级和计划备份策略。
- Developer ID 签名、公证及正式发布流程。

## 历史开发记录

以下是早期各阶段的实现范围和测试结果。当前功能以上方设计和 README 为准，公开版本的验证范围见 CHANGELOG。

### 多 Bot 第一批实施索引

本批范围为发现、接入和从 ASFManager 移除本机已有 Bot；不创建或删除 ASF Bot，不处理登录凭据，不扩大到远程服务。开发及验收只使用合成数据、假传输和临时目录。

| 步骤 | 主要文件 | 验证入口 |
| --- | --- | --- |
| 1. 接管状态、旧计划兼容、数据边界 | `models.py`、`storage.py`、`scheduler.py` | `tests/test_core.py`、`tests/test_multi_bot.py` |
| 2. 指定 Bot 的 IPC 与隔离 | `ipc.py` | `tests/test_ipc.py`、`tests/test_multi_bot.py` |
| 3. 发现、接入、停止确认后移除 | `live_ui.py`、`ui.py` | `tests/gui_multi_bot_smoke.py` |
| 4. 启动与退出、反馈隔离 | `__main__.py`、`live_ui.py`、`preferences.py` | 旧计划、空列表、关闭失败与延迟回调验收 |
| 5. 文档与完整回归 | `README.md`、`DEVELOPMENT.md`、`AGENTS.md` | 单元测试及 GUI 冒烟 |

后续批次按需读取：创建与账号认证涉及 `ipc.py`、`asf_process.py`、`preferences.py` 和新的账号服务；图标涉及 `assets/asfmanager.svg`、`tools/build_mac.py` 与启动图标入口。本批不修改这些后续功能。

数据设计：旧计划默认仍接管；移除以计划内的可选 `managed: false` 标记保留原时间段、启用状态及 AppID，重新接入恢复原计划。新接入默认禁用计划、默认不读取 Steam 公开反馈。现有设置合并更新，保留 ASF 路径和其他偏好。Bot 名称只用于本机 IPC 与本机计划，不发送给 Steam 公共资料服务；不持久化账号身份或完整 BotConfig。

进度：已完成全局文件定位及底层实现（接管标记、保留旧计划、按 Bot 限定 IPC、独立协调与失败隔离）；界面已接入只读发现、接入确认、停止确认后移除、空列表和按 Bot 状态。第一批实现、文档及完整回归已完成。

最终验证：50 项单元测试、四组 GUI 冒烟（演示、单 Bot、多个 Bot、封面库）均通过，`git diff --check` 通过。多 Bot 设置页使用合成数据在 1000×700 窗口检查，无真实账号截图。新增 12 项单元测试覆盖旧计划保留、只读发现、名称/命令限制、配置/游戏库/状态隔离、停止失败、账号身份改变、偏好合并、演示模式保护和响应大小限制；GUI 补充接入保存失败、隐私设置保存失败、忙碌期间移除、空列表、重新接入、旧反馈丢弃及部分关闭失败。新增 `bot_control.py` 负责串行工作线程内的逐 Bot 协调，避免单个查询失败阻断其余 Bot 停止。`tests/fake_asf.py` 以合成数据实现内存 HTTP 传输；不连接真实 ASF。

IPC 发现使用只读 `GET /Api/Bot/ASF`，仅向界面返回经过校验的 Bot 名称；不传递完整响应。接口依据 [ASF 6.3.10.6 BotController](https://github.com/JustArchiNET/ArchiSteamFarm/blob/6.3.10.6/ArchiSteamFarm/IPC/Controllers/Api/BotController.cs) 核对，实际多 Bot 连接仍需后续用户授权的真实验收。目标名称限制为 1—64 位英文字母、数字、下划线和连字符，首字符不能为连字符；排除保留选择器 ASF，避免批量选择器或命令注入。

第一批限制：多 Bot 真实连接、Steam 展示与安装升级尚未做真实验收；本批不启动本机真实调度、不修改个人计划或设置、不构建安装包。原真实验收表仅代表扩展前的有限 IdleBot 验证，不能外推为多 Bot 已验证。

### 第二批实施索引与隐私设计

| 步骤 | 文件 | 验证 |
| --- | --- | --- |
| 1. 最小 Bot 配置生成、创建与配置回读 | `ipc.py`、新增 `accounts.py` | 假 HTTP、重名/未知结果/字段保留 |
| 2. 一次性登录输入、启动和断开 | `accounts.py`、`ipc.py` | RequiredInput 校验、敏感数据清理、目标隔离 |
| 3. 账号维护暂停与界面 | `models.py`、`scheduler.py`、新增 `account_ui.py`、`live_ui.py` | 假传输 GUI、切换/取消/关闭/失败 |
| 4. 回归与文档 | 测试及三个 Markdown | 完整单元与 GUI 测试 |

设计已核对 ASF 6.3.10.6 的 BotController、EUserInputType、Bot.SetUserInput：创建配置不含凭据，默认 Enabled=false、FarmingPreferences=1、空游戏列表、UseLoginKeys=false、RemoteCommunication=0。登录名/密码/验证码仅经本机 Input，ASF 对 Login/Password 的输入不标记为可保存；ASFManager 不持久化、不展示完整账号、不记录请求或服务器错误内容。不得把 HTTP 成功描述为登录完成。

账号维护用可选 account_paused 标记暂停调度，保留原 enabled 与 schedules。新 Bot 不自动接入；创建后先确认接入再登录。既有 ASF 可能已有持久令牌/验证器，断开仅停止登录和禁用自动启动，不声称撤销或删除认证材料。更换账号使用独立新 Bot；不删除原认证数据、不导入 maFile、不读取 ASF 数据库、不开放任意配置或命令。

第二批进度：创建、配置、一次性认证与账号维护界面已完成，账号专用 GUI 及完整回归通过。

第二批阶段 1—2：最小配置生成、临时创建目标白名单、创建前查重、配置字段合并与回读、受限 Start/Stop/Input 已实现。创建未知结果不自动重试，先重新发现；创建不自动接管。服务返回固定错误及脱敏状态，不把服务器异常/完整响应放入 Future 结果。一次性输入容器隐藏 repr，消费后清空；取消、失败均清理，不保证 Python/Qt 内存副本可被物理擦除。

第二批阶段 3：账号面板、维护暂停和恢复入口已接入。新字段 account_paused 默认 false，暂停不修改原 enabled/schedules；恢复须重新读取并确认已登录。默认拒绝不匹配当前 RequiredInput 的输入；QrCodeLogin 可提交 Y 选择扫码、N 选择账号密码。账号密码按钮立即打开表单，登录名与密码仅按 ASF 的最新请求分别提交。Bot 已因等待输入而停止时，一次性输入确认后仅在启用且没有后续待输入项时启动一次。仅操作明确接管的 Bot，所有账号操作复用原 ASF 串行线程。

账号管理更新：总览和连接页共用所选 Bot 的登录、待验证、维护暂停与上次确认时间。手动刷新和登录窗口的轮询只在原串行线程查询指定 Bot；刷新期间可打开登录窗口，读取失败时把状态标为待确认。手动登录窗口绑定当前 Bot，根据 RequiredInput 切换遮挡输入、手机确认或重试；发送前重新校验步骤，切换或关闭窗口清空输入。重新登录经用户确认，仅对目标 Bot 执行停止、回读、启动；退出或停止失败时不继续启动。恢复计划再次读取登录状态。

阶段验证：60 项单元测试、原单 Bot 与多 Bot GUI 冒烟通过；账号专用 GUI 已通过，覆盖一次性输入、取消清理、持久暂停、其他 Bot 隔离、保存失败和关闭取消排队输入；最终回归：60 项单元测试及五组 GUI 冒烟全部通过；未使用真实账号或连接真实 ASF。

密码表单将提交与取消按钮加入可见布局，回车提交当前字段。扫码子窗口在发出请求前打开，显示等待、扫码和重试状态，返回后丢弃本次请求的迟到结果。扫码界面只接收当前登录窗口主动请求的挑战。校验本机 Bot 的运行、登录与验证步骤及 HTTPS s.team/q/ 路径后，使用 Segno 在内存生成二维码；挑战不进入账号快照、文件或日志。窗口关闭、模式改变、状态失效或超过十秒未收到更新时移除旧图。

账号密码与扫码登录回归使用合成挑战及假传输，覆盖按钮立即弹窗、按需提交、二维码轮换、过期清除、关闭后丢弃回调和扫码成功后维持计划暂停。70 项单元测试及五组 GUI 冒烟通过，另从已安装应用包加载账号界面和二维码编码器重复验收。真实 Steam 授权需在用户手机或账号上完成。

连接恢复：区分本机 IPC 拒绝连接、超时和 HTTP 访问失败。账号操作失败单独显示。登录窗口提供“启动或重连 ASF”，仅在用户点击后清除已退出的子进程记录，并在串行队列等待 IPC 就绪、读取所选 Bot；等待可以取消。扫码与账号密码选择、等待及重新连接此 Bot 均在窗口内处理。

认证接口来源：[ASF 6.3.10.6 Bot.SetUserInput 与 RequiredInput](https://github.com/JustArchiNET/ArchiSteamFarm/blob/6.3.10.6/ArchiSteamFarm/Steam/Bot.cs)、[输入类型枚举](https://github.com/JustArchiNET/ArchiSteamFarm/blob/6.3.10.6/ArchiSteamFarm/Core/ASF.cs)。不承诺撤销既有令牌，也不把模拟认证通过描述为真实 Steam 登录已验证。

### 第三批图标与最终验收

文件索引：矢量图标 `assets/asfmanager.svg`；多尺寸 PNG/ICNS 生成及应用构建 `tools/build_mac.py`；安装迁移 `tools/install_mac.py`；版本入口 `__init__.py` 与 `pyproject.toml`。设计保留时钟与手柄，使用玻璃层叠、边缘折射和高光，继续保持可编辑 SVG，不引入外部素材或账号数据。后续将检查小尺寸与明暗背景，构建并审查应用包；不替换正在使用的安装，不触碰个人计划或设置。

进度：第三批 SVG 玻璃图标、多尺寸 PNG/ICNS 已生成并检查；应用版本更新为 0.4.0。多尺寸资源使用 macOS 原生 iconutil 转换，保持标准 ICNS。安装器的首次迁移改为复用真实计划校验，支持多 Bot 与维护暂停，目标计划存在时不写入。构建及包审查已完成：ARM64、版本 0.4.0、local.asfmanager、临时签名深度验证通过；包内包含账号服务与界面模块，文件清单未发现计划、设置、账号数据库、认证文件、缓存、截图或日志。打包程序仅以 --demo 和临时合成计划验证启动，未执行真实模式、旧只读诊断或账号登录。未替换现有安装。

最终验证（0.4.0）：63 项单元测试与五组 GUI 冒烟通过；账号面板在 1000×700 窗口使用合成数据检查；新图标在 16/32/64/128/256 像素及明暗背景检查。新增安装迁移测试只用临时目录，覆盖多 Bot/归档/维护暂停保留、已有目标不覆盖、演示或损坏源拒绝迁移。SVG、PNG、ICNS 为公共品牌资源；本轮没有真实 ASF/Steam 联调、没有读取或复制真实账号配置、没有安装替换或推送发布。
