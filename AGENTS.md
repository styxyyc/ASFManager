# ASFManager 开发交接与协作约定

## 开始工作

- 先阅读本文件、`README.md`、`DEVELOPMENT.md`，检查 `git status`，保留用户已有修改。
- 当前产品为“ASFManager”0.4.0，Python 3.12+、PySide6；主要验证平台为 macOS Apple Silicon。
- README 面向安装和使用；DEVELOPMENT 记录架构、行为与验证范围；本文件约束后续开发。行为变更时同步更新对应文档。
- 不把当前机器路径、账号快照或临时联调结果写入仓库。不要默认已有 Git 身份、SSH 路径或虚拟环境能跨平台复用。

## 本地运行与验证

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m asf_controller
```

源码默认演示模式；打包应用默认真实模式。普通开发、截图和自动测试使用演示数据或假传输。不要为检查界面启动真实调度。现有虚拟环境可以复用，但不提交或复制到其他平台。

```sh
python -m unittest discover -s tests -p 'test_*.py' -v
QT_QPA_PLATFORM=offscreen python tests/gui_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_live_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_multi_bot_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_accounts_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_runtime_smoke.py
QT_QPA_PLATFORM=offscreen python tests/gui_gallery_smoke.py
```

根据改动运行相关测试；涉及计划、ASF 请求、关闭流程或公共控件时运行完整测试与对应 GUI 验收。测试应使用临时目录，不覆盖用户计划。文档改动只需检查内容、链接和差异，不必重复功能测试。当前验证基线及未验证项目见 DEVELOPMENT。

## 真实 ASF 的边界

- 当前允许用户明确接入的多个本机 Bot，IPC 固定为 `http://127.0.0.1:1242`；未接管 Bot 不查询游戏库、不参与调度或写入。发现仅只读返回受限名称，不自动接管。不得扩大到远程服务、批量选择器或任意命令。
- 联调先只读：`python -m asf_controller.probe`。避免在输出中暴露账号、完整 BotConfig、SteamID、库清单或凭据。
- 用户已确定产品策略：时间段外停止所设游戏。正常退出也逐个清空已接管 Bot 游戏，保持卡牌挂机暂停；不恢复原有游戏列表或挂卡设置。
- 真实写入会改变 Steam 状态。执行前核对当前用户授权、目标和停止策略；已有明确授权时继续处理，无需重复确认。普通测试不自动执行真实写入。
- 配置更新前读取最新 BotConfig，只修改当前操作需要的字段并保留其余字段。计划仅改 `GamesPlayedWhileIdle` 和 `FarmingPreferences` 的默认暂停位；状态选择仅改 `OnlineStatus`。
- 写入后回读确认。区分目标、ASF 配置反馈、Steam 实际公开反馈，不能以 HTTP 成功代替 Steam 已生效。
- 不停止已有 ASF，不复制其账号配置做测试。`tools/verify_asf_boot.py` 使用独立空配置与本机 1243 端口，结束后仅关闭自己的进程。
- 从 ASFManager 移除前必须确认停止游戏且保持挂卡暂停，然后保存 managed=false；保留原计划和启用状态。停止或保存失败不得解除接管，需继续停止并重试。重新接入须明确告知会恢复原计划。此功能不删除 ASF Bot 或账号文件。
- 允许通过受限创建上下文生成无凭据、停用的独立 Bot，创建前查重，不覆盖已有名称；未知结果先发现，不盲目重试。配置入口仅修改 Enabled、OnlineStatus、UseLoginKeys，并读取最新配置、保留其他字段、回读确认。Start/Stop/Input 仅作用于明确接管的单个 Bot，不能扩展任意生命周期命令。
- 账号操作先原子保存 account_paused=true，保留原 enabled/schedules；恢复必须重新读到已登录。一次性 Input 必须匹配最新 RequiredInput，取消/失败清空且不自动重试。登录名、密码、验证码均不得进入计划、设置、日志、错误详情或截图；扫码登录仅在所选 Bot 的登录窗口内本地生成 Steam 二维码，挑战不得进入日志、持久化数据或外部二维码服务。不读取本地 ASF 账号文件。断开不表示撤销或删除旧令牌，更换账号创建独立 Bot。
- 旧 IdleBot 计划及设置必须保留；新 Bot 默认计划禁用，公开反馈默认关闭（先保存隐私设置再接管）。不自动转换演示计划；新真实计划为空。
- 同时只能有一个控制端接管本机 ASF；沿用 idlebot-control.lock 兼容旧版，保留单实例锁与正常关闭时等待清空确认的流程。

## 计划与界面行为

- 每日区间开始包含、结束不包含，支持跨午夜，同一 Bot 的已启用区间不能重叠；默认时区 `Asia/Shanghai`。
- 每个计划最多 32 款游戏。始终运行全部所选游戏；`display_game` 指定时必须属于 `games`，并排在下发列表首位以优先展示。
- 多开时不能保证 Steam 展示顺序（首位仅为优先），不使用自定义游戏名伪装真实游戏。
- 保持旧计划可读取、原子保存及损坏文件不覆盖；不要把演示计划自动转换成真实计划。
- 游戏库以 AppID 保存选择，搜索、过滤、异步名称更新不得清除选择；取消不提交。
- Steam 反馈只用于当前选中且明确启用反馈的 Bot；切换、移除、身份改变和关闭反馈后丢弃旧回调，不能把其他账号的反馈显示到当前账号。
- 网络与 ASF 操作在后台线程，Qt 主线程更新界面。保留 ASF 串行工作队列、最新计划协调、独立 Steam 反馈线程与封面加载并发限制。
- 设置更新应合并已有字段，保留 ASF 路径及其他偏好。

## 隐私与网络

- 严禁提交真实 Bot 配置、密码、令牌、API 密钥、SteamID、个人计划、设置、缓存、日志、截图或本机报告。不要将这些数据附到 issue、PR、外部服务或模型生成素材中。
- `schedules.json`、`schedules-idlebot.json`、`settings.json` 等本机文件保持忽略；示例只使用 `schedules.example.json` 的合成数据。提交前检查暂存文件和差异，而不只检查 `.gitignore`。
- ASF 只走本机回环；封面/名称只向 Steam 官方商店/CDN 发送公开 AppID，不附加 Bot、SteamID、计划或令牌。
- 可选公开反馈仅向 Steam 官方查询必要的 SteamID；可选环境变量 `ASF_CONTROLLER_STEAM_API_KEY` 仅发往官方 API，不落盘、不出现在日志或错误消息、不传给 ASF 子进程。
- 保持现有地址白名单、禁用代理与重定向、响应大小与图片解码限制。扩展网络访问时先明确实际必要的数据。
- 内置 ASF 仅打包固定版本和摘要的官方原版 ZIP，不收集本机 ASF。更新限用户主动检查或明确开启启动检查后的官方 GitHub 稳定版，安装包只允许一次经校验的 GitHub 官方资源转交，校验 SHA-256 后独立安装，不停止现有 ASF、不导入外部账号。仅当用户明确要求合并安装且原 ASF 已正常退出时，用 `tools/install_mac.py --adopt-asf` 整体移动默认安装的 config，不读取或复制账号文件。用 `tools/verify_asf_boot.py --bundled` 做空配置验收。
- 公开累计时长缺失表示未知，不显示为 0；保留来源、时间与过期/失败标记，不能把其他设备的时长增长归因到本计划。

## 打包、安装与发布

```sh
python -m pip install 'pyinstaller>=6.16,<7'
python tools/build_mac.py
python tools/install_mac.py
```

- 打包入口为 `packaging/macos_entry.py`，输出 `dist/ASFManager.app`，标识 `local.asfmanager`。保留名称和图标，避免显示 Python 版本名。
- 安装至 `~/Applications/ASFManager.app`，数据在 `~/Library/Application Support/ASFManager/`；已有计划和设置不得被覆盖。兼容旧版“游时”的数据路径、安装包迁移和同一把控制锁。
- 替换前确认旧控制端已正常关闭，避免两份调度同时运行。开启菜单栏常驻时隐藏窗口仍在调度，需要完全退出。若用户已经明确确认关闭，可直接继续更新。
- 检查应用包文件清单，不得把源码工作目录、ASF 目录或用户数据整体打包。当前为本机临时签名，不声称已公证或正式分发。
- 推送前审查全部待发布内容及历史范围，不提交运行数据；不强制推送、不覆盖用户远端更改。推送后核对远端分支与内容，报告实际分支和提交。

## 后续开发入口

先按需求阅读模块：计划与持久化看 `models.py`、`scheduler.py`、`storage.py`；ASF 看 `ipc.py`、`bot_control.py`、`accounts.py`、`asf_process.py`；真实 UI 看 `live_ui.py`、`account_ui.py`；封面库看 `game_gallery.py`、`game_media.py`；Steam 反馈看 `steam_status.py`。模块全表、已知限制及后续方向见 DEVELOPMENT。

完成工作后说明改动、验证结果和实际限制；不要把模拟测试通过描述为真实 Steam 展示已验证。没有用户要求时，不扩大功能范围或增加新的后台常驻进程。
