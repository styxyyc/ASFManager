# 版本记录 / Changelog

## 0.4.0 · 2026-12-16

### 简体中文

这是 ASFManager 首个公开源码版本。软件界面为简体中文。请在发行页下载 Source code (zip)，解压后按[安装说明](README.md#从源码运行)启动演示。Apple Silicon 且 macOS 26+ 可直接下载 [Mac 应用 ZIP](https://github.com/styxyyc/ASFManager/releases/download/v0.4.0/ASFManager-0.4.0-macOS-arm64.zip)，解压后拖到“应用程序”。本版为临时签名，未经 Apple 公证。

- 每个本机 Bot 独立管理每日时段、跨午夜计划和优先展示游戏。封面库支持搜索和多选。
- 新增账号维护暂停、按需提交验证信息和本地生成登录二维码。Steam 公开反馈按 Bot 单独开启。
- Apple Silicon Mac 可构建原生窗口，支持菜单栏常驻和内置 ASF 版本检查。
- 保留旧版游时和 IdleBot 的计划兼容路径。升级前请私下备份计划和设置。重新接入可能立即恢复保留的计划。

接管会清空计划外的空闲游戏并保持卡牌挂机暂停。正常退出不恢复旧设置。本版在 macOS 上通过 91 项单元测试和 6 组 Qt 离屏测试，使用模拟数据。另已验证预编译包的解压签名、演示启动和内置 ASF 空配置启动。未验证真实 Steam 登录、多开展示和其他设备的首次打开。

### English

This is the first public source release of ASFManager. The UI is in Simplified Chinese. Download Source code (zip), extract it and follow the [demo instructions](README.en.md#try-the-demo). On Apple Silicon and macOS 26+, download the [Mac app ZIP](https://github.com/styxyyc/ASFManager/releases/download/v0.4.0/ASFManager-0.4.0-macOS-arm64.zip), extract it and drag the app into Applications. This build uses ad hoc signing without Apple notarization.

- Manage each local Bot separately, schedule overnight slots and prioritize one game for display. Search and select multiple titles in the cover gallery.
- Pause schedules during account maintenance, submit credentials only on request and generate login QR codes locally. Public Steam feedback is opt-in for new Bots.
- Build the native Apple Silicon interface with an optional menu bar mode and bundled ASF update checks.
- Existing 游时 and IdleBot data paths remain supported. Back up settings and schedules privately. Reconnecting a Bot may immediately resume its saved plan.

Managed Bots have idle games cleared outside scheduled slots. Card farming remains paused after normal exit. The release passed 91 unit tests and six offscreen Qt suites on macOS with synthetic data. The extracted app passed signature, demo launch and bundled zero-Bot startup checks. Real Steam sign-in, multi-game display and first launch on other devices remain unverified.
