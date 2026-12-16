# ASFManager

[简体中文](README.md) · **English** · [Releases](https://github.com/styxyyc/ASFManager/releases) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)

<img src="asf_controller/assets/asfmanager.png" width="96" alt="ASFManager icon">

ASFManager is a desktop scheduler for [ArchiSteamFarm (ASF)](https://github.com/JustArchiNET/ArchiSteamFarm) on Apple Silicon Macs. A Bot is an account configuration in ASF. Give one Bot a daily slot from 23:00 to 01:00, select two games, and set a different schedule for another Bot. The dashboard shows what you scheduled, what ASF confirmed, and what Steam shows publicly.

**The interface is in Simplified Chinese.** The instructions below include the Chinese labels you will see. This independent project is unaffiliated with Valve, Steam or the ASF maintainers.

## [Download ASFManager v0.4.0 for Mac](https://github.com/styxyyc/ASFManager/releases/download/v0.4.0/ASFManager-0.4.0-macOS-arm64.zip)

**Apple Silicon (M series) · macOS 26 or later · 53 MiB**. No Chrome extension, Python, Xcode or separate ASF installation is required.

1. Download `ASFManager-0.4.0-macOS-arm64.zip`. The Source code archives are for development.
2. Back up plans and settings before upgrading. Quit the previous controller with Command-Q and wait for stop confirmation. Extract the ZIP and drag `ASFManager.app` into Applications.
3. Open the app. **It defaults to live mode.** Existing plans may resume immediately. For a demo, run `/Applications/ASFManager.app/Contents/MacOS/ASFManager --demo` in Terminal.

This build is ad hoc signed without a Developer ID signature or Apple notarization. Check the SHA-256 on the [release page](https://github.com/styxyyc/ASFManager/releases/tag/v0.4.0). See [Apple Support](https://support.apple.com/en-us/102445) for first-launch warnings. Do not run a damaged, untrusted or mismatched download.

> [!WARNING]
> Record your current idle games and card farming preferences before connecting a Bot. ASFManager clears its idle game list outside scheduled hours, when a schedule is disabled or empty, and on normal exit. Card farming stays paused. Previous game and farming settings are not restored. With menu bar mode enabled, closing the window keeps schedules running. Use ⌘Q to quit.

## Try the demo

Use native ARM64 Python 3.12 or later. The Qt demo requires no Steam account, API key, ASF installation or Xcode. With a release ZIP, extract it and open a terminal in the folder containing `pyproject.toml`. Skip the first two commands.

```sh
git clone https://github.com/styxyyc/ASFManager.git
cd ASFManager
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m asf_controller
```

The demo creates `schedules.json` in the working directory. Try editing a slot and moving the simulated clock across midnight. [schedules.example.json](schedules.example.json) contains only made-up schedules. Cover art and names can come from Steam when enabled.

For a Windows demo, use PowerShell in the project directory. Live operation and application builds target macOS.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m asf_controller
```

## Connect to local ASF

From the activated environment, run `python -m asf_controller --live`. This mode can change Steam activity. A fresh live file starts empty. Existing managed plans in `schedules-idlebot.json` can run immediately. Use `--config /path/to/plan.json` for a separate file. Demo plans are never converted automatically.

1. Start ASF locally or choose its executable in settings. IPC must be available at `http://127.0.0.1:1242`. Remote servers, password-protected IPC and arbitrary commands are unsupported. Run only one controller at a time.
2. Open **管理账号** (Manage accounts) → **发现本机 Bot** (Discover local Bots). In Qt, use **连接与设置** → **发现已有 Bot**. Discovery is read-only. Select one Bot, review the stop policy and choose **接入所选 Bot**. A newly connected Bot starts with scheduling and public feedback off. Clearing idle games still applies.
3. Use **每日计划** (Daily schedule) to add a time slot. Choose games, save, and enable automatic scheduling for the Bot. Saving a slot alone does not enable the Bot or end maintenance.
4. Use **总览** (Overview) to compare the target with ASF’s last confirmed configuration. **立即检查计划** checks and applies schedules immediately. **刷新账号状态** only refreshes account status.

**Removing a Bot** clears its games and waits for confirmation before releasing control. Failed stops or saves are retried. Local schedules and switches are retained. Reconnecting can immediately resume an enabled schedule. Removing a Bot leaves its ASF account and files intact.

### Create and sign in to a Bot

- **创建 Bot** creates a disabled Bot without credentials. Choose 1–64 English letters, digits, underscores or hyphens. Avoid a leading hyphen and the reserved name ASF. If creation is uncertain, rediscover before trying again.
- Connect the new Bot explicitly. Choose **手动登录** (Manual login) or **重新登录** (Sign in again). Account maintenance pauses scheduling and clears games. Signing in again restarts only the selected Bot.
- Follow the current prompt. Use **扫码登录** for a locally generated QR code and confirm in the Steam mobile app, or use **使用账号密码** for account and password prompts. Enter verification codes only in the app. Canceling clears the input. Failed submissions require fresh input.
- If disconnected, choose **处理 ASF 连接** → **启动或重连 ASF**. Once ASF confirms sign-in, choose **恢复计划** (Resume). Maintenance remains in effect across restarts until you resume.
- **配置当前 Bot** controls status and ASF session storage. New Bots have session storage off. **断开登录** stops the Bot and disables automatic startup. Existing tokens or authenticators in ASF may still be valid. Use a separate Bot to switch accounts.

The optional macOS terminal opens from the selected Bot’s menu. R refreshes status, L opens login, Y/N select QR/password when prompted and Q ends the terminal session. All credentials stay in the app’s login window.

## Schedule rules and Steam feedback

- Slots include the start and exclude the end. A slot from 23:00 to 01:00 crosses midnight. Equal endpoints and overlapping enabled slots for a Bot are invalid. The default time zone is `Asia/Shanghai`.
- Search the library by name or AppID. Filtering keeps selections. Cancel discards edits. Each slot runs all selected games, up to 32. Choosing a preferred game puts it first in the list sent to ASF. Steam controls the single game shown publicly.
- Schedules are checked on startup, after saving and every minute. ASFManager updates the idle list and the default farming pause flag, then reads the configuration back. ASF may briefly reconnect. Status changes in **设置** → **Steam 账号** update only the selected Bot’s online status.
- Public feedback is optional per Bot. Only the selected account is queried. Steam privacy and delays may hide games or playtime. Missing values are unknown. Cached values show when they were read. Playtime increases can come from other devices.
- On normal exit the app waits for each Bot to stop and retries failures every five seconds. ASF itself stays running. Sleep, a crash or a forced quit can leave ASF using the last list. Reopen ASFManager and verify the state. If you see `LogonSessionReplaced`, check for duplicate sessions.

## Native Mac window and local builds

The native SwiftUI/AppKit source targets Apple Silicon and macOS 14+, with full Xcode 26+ for builds. Python and Qt may require a newer system. The prebuilt ZIP requires macOS 26+. Run `python tools/build_mac.py --ui-only` and start from source for the native window without bundling ASF. The Qt window is the fallback.

Use ⌘1 for Overview, ⌘2 for Daily schedule, ⌘N for a new slot, ⌘, for Settings and ⌃⌘S for the sidebar. In the editor use ⌘F to search, ⌘S to save or Esc to cancel. Settings include appearance and an optional menu bar mode. Click the menu bar icon to reopen the window or right-click to quit.

To build a standalone application, activate the environment above, select full Xcode and run the following. Fully quit any older controller before installation.

```sh
python -m pip install 'pyinstaller>=6.16,<7'
python tools/build_mac.py
python tools/install_mac.py
```

The build verifies the pinned [ASF 7.0.0.12 archive](https://github.com/JustArchiNET/ArchiSteamFarm/releases/tag/7.0.0.12) and produces `dist/ASFManager.app`. The installer places it in `~/Applications/`, preserves existing plans and settings, and supports migration from 游时. On first install it can import an existing live plan from the source directory. Builds use local ad hoc signing. This release includes no notarized installer.

**The packaged app defaults to live mode.** Run `~/Applications/ASFManager.app/Contents/MacOS/ASFManager --demo` to try it safely. A running local ASF instance takes priority. Existing executable preferences and the legacy `~/ASF-osx-arm64/ArchiSteamFarm` path remain supported.

Use **ASFManager → 检查更新…** to check official stable ASF releases. Startup checks are opt-in. Version, size and SHA-256 are checked. Updates apply at the next bundled ASF start. They leave external accounts and ASFManager itself unchanged. Quit the controller normally before stopping an older ASF instance.

Only use `python tools/install_mac.py --adopt-asf` if you intend to **move** the default external ASF configuration into a fresh bundled data directory. Back up first and quit both tools. Existing bundled data is never merged automatically.

## Data and privacy

| Feature | Destination and data |
| --- | --- |
| Control and login | Local ASF via loopback. ASF handles Steam authentication. |
| Art and names | Steam store and CDN receive public AppIDs. Automatic downloads can be disabled. |
| Public feedback | Steam Community receives the selected SteamID when enabled. |
| Optional minute totals | Steam Web API receives SteamID and the process environment variable `ASF_CONTROLLER_STEAM_API_KEY`. No key is required for scheduling. |
| ASF updates | GitHub supplies public release metadata and the official archive. |

The app does not load a project `.env` file. Never put keys in source files or issues. The key is excluded from ASF child processes. ASFManager does not save login inputs in plans or settings. ASF may keep its own credentials. Memory copies cannot be guaranteed to disappear immediately.

Packaged data lives in `~/Library/Application Support/ASFManager/`. Back up `schedules-idlebot.json` and `settings.json` privately before upgrading or reverting. The `asf-runtime/data/` folder may contain account files and logs. Other folders include `asf-runtime/versions/`, `game-media/` and `backups/`. Never share the data directory. The controller uses `idlebot-control.lock` for compatibility with older versions.

## Verification and support

See [the development and contribution guide](CONTRIBUTING.md#english) for tests and [release notes](CHANGELOG.md) for coverage. Run `python -m asf_controller.probe` only if you intend to query your real local ASF instance in read-only mode. Never post its output. Multi-Bot login and Steam display behavior still need real-world verification.

Use only accounts you are authorized to manage and check applicable platform rules. Report ordinary bugs with synthetic examples. [Report security concerns privately](SECURITY.md). The project uses the [MIT license](LICENSE). [Third-party components](THIRD_PARTY.md) retain their own licenses.
