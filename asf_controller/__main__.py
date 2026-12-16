import argparse
from pathlib import Path
import sys


def main():
    frozen = bool(getattr(sys, "frozen", False))
    parser = argparse.ArgumentParser(description="ASFManager · ASF 本地控制端")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="接管本机已选 Bot，时间段外停止游戏")
    mode.add_argument("--demo", action="store_false", dest="live", help="仅使用演示数据")
    parser.set_defaults(live=frozen)
    parser.add_argument("--config", type=Path, help="计划文件路径")
    parser.add_argument("--verify-install", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--terminal", metavar="BOT", help="打开已接管 Bot 的 ASFManager 终端（macOS 真实模式）")
    args = parser.parse_args()
    if args.terminal and (not args.live or sys.platform != 'darwin'):
        parser.error("--terminal 仅适用于 macOS 真实模式")
    from .app_paths import data_dir
    from PySide6.QtWidgets import QApplication, QMessageBox
    from . import mac_ui
    mac_ui.prepare_source()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("ASFManager")
    app.setApplicationDisplayName("ASFManager")
    app.setOrganizationDomain("local.asfmanager")
    try:
        private = data_dir()
    except RuntimeError as error:
        QMessageBox.critical(None, "ASFManager 无法启动", str(error))
        return 1
    if args.config is None:
        args.config = (private / ("schedules-idlebot.json" if args.live else "demo-schedules.json")
                       if frozen else Path("schedules-idlebot.json" if args.live else "schedules.json"))
    from PySide6.QtCore import QLockFile
    from .mock import demo_config
    from .storage import ConfigStore
    from .ui import MainWindow
    from PySide6.QtGui import QIcon
    icon = Path(__file__).parent / "assets/asfmanager.png"
    if icon.exists() and (not frozen or sys.platform != "darwin" or args.verify_install):
        app.setWindowIcon(QIcon(str(icon)))
    from .theme import apply_theme
    native = mac_ui.available()
    app.setProperty("nativeUI", native)
    try:
        from .preferences import read_preferences
        appearance = read_preferences().get("mac_appearance", "system") if native else read_preferences().get("appearance")
    except Exception:
        appearance = "system" if native else None
    apply_theme(app, appearance if isinstance(appearance, str) else None)
    if args.verify_install:
        from .diagnostics import verify_install
        return verify_install(app, args.verify_install)
    store = ConfigStore(args.config)
    lock = QLockFile(str(store.path) + ".lock")
    live_lock = QLockFile(str(private / "idlebot-control.lock"))
    try:
        store.path.parent.mkdir(parents=True, exist_ok=True)
        if args.live:
            private.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not lock.tryLock(0):
            raise RuntimeError("此计划文件已由另一个控制端打开，请关闭另一实例后重试。")
        if args.live and not live_lock.tryLock(0):
            raise RuntimeError("本机 ASF 已由另一个真实控制端接管，请先关闭另一实例。")
        if store.path.exists():
            config = store.load()
        else:
            if args.live:
                from .models import Config
                config = Config(mode="live")
            else:
                config = demo_config()
            store.save(config)
        # 演示与真实配置分开校验，拒绝隐式转换或丢失已有计划。
        from .mock import MockClient
        if args.live:
            from .bot_control import validate_live_config
            validate_live_config(config)
        if not args.live and (config.mode == "live" or set(config.bots) != set(MockClient().bots)):
            raise ValueError("模拟模式配置需要 MainBot、LibraryBot、OfflineBot 三个账号。")
    except Exception as error:
        QMessageBox.critical(None, "无法打开计划文件", f"{store.path}\n\n{error}\n\n已有文件不会被覆盖，请修复配置后重试。")
        return 1
    try:
        if args.live:
            from .live_ui import LiveWindow
            window = LiveWindow(config, store)
        else:
            window = MainWindow(config, store)
    except Exception as error:
        QMessageBox.critical(None, "ASFManager 无法启动", str(error))
        return 1
    if native:
        mac_ui.install(window)
    window.show()
    if args.terminal:
        if args.terminal in window.client.bots:
            window.select_bot(args.terminal)
            window.terminal.open()
        else:
            window.notice.show_message("该 Bot 尚未接入 ASFManager，无法打开终端。")
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
