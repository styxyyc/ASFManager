# 版本记录 / Changelog

## 0.4.0 · 2026-12-16

### 简体中文

这是 ASFManager 首个公开源码版本。软件界面为简体中文。请在发行页下载 Source code (zip)，解压后按[安装说明](README.md#从源码运行)启动演示。此版本不提供预编译安装包。

- 每个本机 Bot 独立管理每日时段、跨午夜计划和优先展示游戏。封面库支持搜索和多选。
- 新增账号维护暂停、按需提交验证信息和本地生成登录二维码。Steam 公开反馈按 Bot 单独开启。
- Apple Silicon Mac 可构建原生窗口，支持菜单栏常驻和内置 ASF 版本检查。
- 保留旧版游时和 IdleBot 的计划兼容路径。升级前请私下备份计划和设置。重新接入可能立即恢复保留的计划。

接管会清空计划外的空闲游戏并保持卡牌挂机暂停。正常退出不恢复旧设置。本版在 macOS 上通过 91 项单元测试和 6 组 Qt 离屏测试，使用模拟数据。未在本次发布中验证真实 Steam 登录、多开展示、原生窗口或安装包。

### English

This is the first public source release of ASFManager. The UI is in Simplified Chinese. Download Source code (zip), extract it and follow the [demo instructions](README.en.md#try-the-demo). No prebuilt installer is included.

- Manage each local Bot separately, schedule overnight slots and prioritize one game for display. Search and select multiple titles in the cover gallery.
- Pause schedules during account maintenance, submit credentials only on request and generate login QR codes locally. Public Steam feedback is opt-in for new Bots.
- Build the native Apple Silicon interface with an optional menu bar mode and bundled ASF update checks.
- Existing 游时 and IdleBot data paths remain supported. Back up settings and schedules privately. Reconnecting a Bot may immediately resume its saved plan.

Managed Bots have idle games cleared outside scheduled slots. Card farming remains paused after normal exit. The release passed 91 unit tests and six offscreen Qt suites on macOS with synthetic data. Real Steam authentication, multi-game display, the native window and packaged builds were outside this release check.
