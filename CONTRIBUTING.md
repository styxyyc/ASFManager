# 贡献指南 / Contributing

## 简体中文

普通问题请在 [Issues](https://github.com/styxyyc/ASFManager/issues) 描述版本、系统、演示或真实模式、复现步骤、预期和实际现象。请用虚构名称替代个人信息，不附账号截图、计划、日志或配置。[安全问题请私下报告](SECURITY.md)。

按 [README](README.md#从源码运行) 建立开发环境。每次改动只解决一个问题。提交前用下方命令验证，在 PR 中说明改动、验证范围及限制。涉及真实账号的行为只用模拟数据和假传输测试。请同步更新中英文用户说明。详细架构与维护规则见 [DEVELOPMENT.md](DEVELOPMENT.md) 和 [AGENTS.md](AGENTS.md)。

## English

For ordinary [issues](https://github.com/styxyyc/ASFManager/issues), include the version, OS, mode, steps, expected result and actual result. Use fictional names. Omit account screenshots, plans, logs and configuration. [Report security problems privately](SECURITY.md).

Follow the [source setup](README.en.md#try-the-demo). Keep each change focused and describe its scope, verification and remaining limitations in the pull request. Update both user guides. Use temporary data and fake transports throughout development.

| Area | Entry points and constraints |
| --- | --- |
| Plans | `models.py`, `scheduler.py`, `storage.py` validate slots, coordinate changes and save atomically. Preserve compatibility and never overwrite a damaged file. |
| Local ASF | `ipc.py`, `bot_control.py`, `accounts.py` limit writes to explicitly managed Bots. Read the latest config, change only required fields and read it back. |
| UI | `live_ui.py`, `account_ui.py`, `mac_ui.py`, `macos/*.swift` share the serial worker and main-thread UI. Never expose credentials or QR challenges to logs. |
| Media and feedback | `game_gallery.py`, `game_media.py`, `steam_status.py` preserve selection by AppID, restrict destinations and discard stale responses on account changes. |
| Builds | `asf_runtime.py`, `tools/build_mac.py` verify the pinned official ASF ZIP. Never package local ASF data. |

## 验证 / Verification

```sh
python -m unittest discover -s tests -p 'test_*.py' -v
for suite in smoke live_smoke multi_bot_smoke accounts_smoke runtime_smoke gallery_smoke; do
  QT_QPA_PLATFORM=offscreen python "tests/gui_${suite}.py" || exit 1
done
git diff --check
git diff --cached --check
git diff --cached --stat
```

原生界面需使用 Apple Silicon Mac 和 Xcode 26+，以下命令会短暂显示测试窗口。The optional native checks open temporary test windows on Apple Silicon with Xcode 26+.

```sh
python tools/build_mac.py --ui-only
python tests/gui_mac_smoke.py
python tests/gui_mac_live_smoke.py
```

发布前逐个核对暂存文件、提交身份、待推送历史和标签。使用 GitHub 隐私邮箱，避免推送私有历史。可用 Gitleaks 辅助检查。Before publishing, review staged content, author and committer email, outgoing history and tags. Use a GitHub noreply address. Run a secret scanner such as Gitleaks alongside manual inspection. Push only the intended public branch and release tag.
