"""Same-process AppKit presentation. Only display values cross the Swift boundary."""
import ctypes
import json
import os
import platform
from pathlib import Path
import sys

from PySide6.QtCore import QEvent, QTimer, QObject, Qt, Signal, QDateTime
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from . import theme
from .models import minute
from .preferences import read_preferences, update_preferences


def account_controls(w):
    return {
        **w.runtime_panel.controls,
        "login": w.overview_login, "refresh": w.overview_refresh, "resume": w.overview_resume,
        "terminal": getattr(w, "terminal_button", None), "options": w.bot_options_button,
        "disconnect": w.account_stop_button, "create": w.create_bot_button,
        "discover": w.discover_button, "detach": w.detach_button, "steam": w.steam_refresh_button,
    }


def snapshot(w):
    name = w.selected_name()
    plan = w.config.bots.get(name)
    live = hasattr(w, "backend")
    now = w.now()
    slots = []
    if plan:
        names = {g.app_id: g.name for g in w.client.bots[name].library}
        for s in sorted(plan.schedules, key=lambda s: s.start):
            slots.append(dict(id=s.id, start=minute(s.start), end=minute(s.end), enabled=s.enabled,
                              games="、".join(names.get(i, str(i)) for i in s.games),
                              priority=names.get(s.display_game, str(s.display_game)) if s.display_game else ""))
    decision = w.display_decision(name) if name else None
    current = decision.schedule if decision else None
    data = dict(
        keepInMenuBar=getattr(w, "keep_in_menu_bar", False), background=getattr(w, "in_menu_bar", False),
        live=live, selected=name, zone=w.config.timezone, appearance=theme.mode,
        accounts=[dict(name=n, online=b.online, status=w.status_text(n)) for n, b in w.client.bots.items()],
        slots=slots, active=current.id if current else "", enabled=bool(plan and plan.enabled),
        maintenance=bool(plan and plan.account_paused), removing=live and name in w.pending_removals,
        editable=w.plan_panel.isEnabled(), minute=now.hour * 60 + now.minute,
        time=now.strftime("%m月%d日  %H:%M:%S"), status=w.current_status.text(),
        target=w.game_names(name, decision.games) if decision and decision.games else "",
        detail=w.account_detail.text(), timing=w.timing.text(),
        remaining=w.remaining.text(), progress=max(0, w.progress.value()) / 1000,
        error="" if w.error.isHidden() else w.error.text(), saved=w.save_summary.text(),
        notice="" if w.notice.isHidden() else w.notice.text(), motion=w.motion_toggle.isChecked(),
        simulated=w.simulate.isChecked(), online=w.online.isChecked(), failure=w.failure.isChecked(),
        demoTime=w.sim_time.dateTime().toString("yyyy-MM-dd HH:mm:ss"),
    )
    if live:
        table = w.playtime_table
        controls = dict(account_controls(w), attach=w.attach_button, persona=w.persona_combo, feedback=w.steam_toggle)
        data["asf"] = dict(
            allowed=[k for k, control in controls.items() if control and control.isEnabled() and not control.isHidden()],
            account=w.overview_account.text(), meta=w.overview_meta.text(), note=w.overview_note.text(),
            diagnosis=w.diagnosis.text(), login=w.overview_login.text(), refresh=w.overview_refresh.text(),
            configured=w.configured_text(name), waiting=w.stop_waiting, checking=w.busy or w.account_busy,
            steamRefresh=w.steam_refresh_button.text(),
            closing=w.closing, persona=w.persona_combo.currentIndex(), personaLabel=w.persona_label.text(),
            media=w.assets_toggle.isChecked(), feedback=w.steam_enabled, presence=w.steam_presence.text(),
            evidence=w.steam_evidence.text(), updated=w.steam_updated.text(), playtimeNote=w.playtime_note.text(),
            playtimes=[[table.item(r, c).text() for c in range(3)] for r in range(table.rowCount())] if w.steam_enabled else [],
            discovery=w.discovery_note.text(), choices=[w.discovery_selector.itemText(i) for i in range(w.discovery_selector.count())],
            internalASF=w.launcher.internal, autoCheck=getattr(w, "auto_check_asf", False),
            updateVersion=w.runtime_panel.release.version if w.runtime_panel.release else "",
            updatePercent=w.runtime_panel.percent if w.runtime_panel.job and w.runtime_panel.release else -1,
            confirmed=w.stop_confirmed, executable=w.asf_path.text(), runtimeTitle=w.runtime_panel.title.text(),
            runtimeStatus=w.runtime_panel.status.text(),
        )
    return data


def perform(w, event):
    """Route only known actions through their existing checks and confirmation dialogs."""
    cmd, value = event["action"], event["value"]
    name = w.selected_name()
    if cmd == "reveal" and hasattr(w, "native"):
        w.native.reveal(value)
        return
    if (cmd != "select" and event["bot"] != name) or getattr(w, "closed_cleanly", False) or QApplication.activeModalWidget():
        return
    if getattr(w, "closing", False):
        if cmd == "retryStop":
            w.manual_check()
        return
    if cmd == "keepInMenuBar" and hasattr(w, "native"):
        w.native.set_background_preference(value == "1")
    elif cmd == "autoCheck" and hasattr(w, "native") and hasattr(w, "backend"):
        try:
            update_preferences({"check_asf_on_launch": value == "1"})
            w.auto_check_asf = value == "1"
        except (OSError, ValueError):
            w.notice.show_message("无法保存启动检查设置")
    elif cmd == "select" and value in w.client.bots and value != name:
        w.select_bot(value)
    elif cmd == "help":
        w.show_help()
    elif cmd == "check":
        w.manual_check()
    elif cmd == "appearance" and value in dict(theme.APPEARANCES):
        w.change_appearance(value)
    elif cmd == "motion":
        w.motion_toggle.setChecked(value == "1")
    elif cmd == "zone":
        w.timezone.setText(value)
        w.save_timezone()
    elif cmd in ("new", "edit", "duplicate", "delete", "slot", "enable"):
        if not name or not w.plan_panel.isEnabled():
            return
        if cmd == "new":
            w.edit_schedule(new=True)
        elif cmd == "enable":
            if w.plan_enabled.isChecked() != (value == "1"):
                w.plan_enabled.click()
        else:
            for i, s in enumerate(w.config.bots[name].schedules):
                if s.id == value:
                    if cmd == "edit":
                        w.edit_schedule(index=i)
                    elif cmd == "duplicate":
                        w.edit_schedule(index=i, duplicate=True)
                    elif cmd == "delete":
                        w.delete_schedule(i)
                    elif s.enabled != event["enabled"]:
                        w.toggle_schedule(i, event["enabled"])
                    break
    elif not hasattr(w, "backend"):
        if cmd == "try":
            w.try_demo()
        elif cmd == "time":
            dt = QDateTime.fromString(value, "yyyy-MM-dd HH:mm:ss")
            if dt.isValid():
                w.sim_time.setDateTime(dt)
        elif cmd in ("simulate", "online", "failure"):
            box = {"simulate": w.simulate, "online": w.online, "failure": w.failure}[cmd]
            if box.isChecked() != (value == "1"):
                box.click()
    else:
        actions = account_controls(w)
        if cmd in actions:
            control = actions[cmd]
            if control and control.isEnabled() and not control.isHidden():
                control.click()
        elif cmd == "attach" and w.discovery_selector.findText(value) >= 0:
            w.discovery_selector.setCurrentText(value)
            w.attach_button.click()
        elif cmd == "persona" and w.persona_combo.isEnabled() and value in ("0", "1", "2", "3", "4"):
            w.persona_combo.setCurrentIndex(int(value))
            w.choose_persona(int(value))
        elif cmd in ("feedback", "media"):
            box = w.steam_toggle if cmd == "feedback" else w.assets_toggle
            if box.isChecked() != (value == "1"):
                box.click()
        elif cmd == "browse":
            w.choose_asf()
        elif cmd == "path":
            w.asf_path.setText(value)
            w.save_asf_path()


Callback = ctypes.CFUNCTYPE(None, ctypes.c_char_p)


class NativeWindow(QObject):
    received = Signal(bytes)

    def __init__(self, window, path):
        super().__init__(window)
        self.window = window
        self.quitting = False
        self.finished = False
        self.preference = "keep_in_menu_bar" if hasattr(window, "backend") else "demo_keep_in_menu_bar"
        try:
            prefs = read_preferences()
            window.keep_in_menu_bar = prefs.get(self.preference) is True
            window.auto_check_asf = prefs.get("check_asf_on_launch") is True
        except (OSError, ValueError):
            window.keep_in_menu_bar = window.auto_check_asf = False
        window.in_menu_bar = False
        lib = self.lib = ctypes.CDLL(str(path))
        lib.asfmanager_finish.argtypes = []
        lib.asfmanager_finish.restype = None
        lib.asfmanager_mount.argtypes = [ctypes.c_void_p, Callback, ctypes.c_char_p]
        lib.asfmanager_mount.restype = ctypes.c_bool
        lib.asfmanager_update.argtypes = [ctypes.c_char_p]
        lib.asfmanager_update.restype = None
        lib.asfmanager_navigate.argtypes = [ctypes.c_int]
        lib.asfmanager_navigate.restype = None
        lib.asfmanager_menu_available.argtypes = []
        lib.asfmanager_menu_available.restype = ctypes.c_bool
        lib.asfmanager_dock_visible.argtypes = []
        lib.asfmanager_dock_visible.restype = ctypes.c_bool
        self.callback = Callback(self.received.emit)
        self.received.connect(self.dispatch, Qt.ConnectionType.QueuedConnection)
        initial = self.encode()
        self.controls = window.takeCentralWidget()
        self.controls.setParent(window)
        self.controls.hide()
        host = QWidget()
        window.setCentralWidget(host)
        if not lib.asfmanager_mount(int(host.winId()), self.callback, initial):
            window.setCentralWidget(self.controls)
            self.controls.show()
            raise RuntimeError("无法加载原生窗口")
        # Keep the Qt notice timer and text, but let SwiftUI present it just once.
        window.notice.setParent(self.controls)
        window.timer.timeout.connect(self.refresh)
        menu = window.menuBar().addMenu("显示")
        for page, (title, key) in enumerate((("总览", "Ctrl+1"), ("每日计划", "Ctrl+2"),
                                             ("设置…", "Ctrl+,"), ("切换侧栏", "Ctrl+Meta+S"))):
            action = QAction(title, window)
            if page == 2:
                action.setMenuRole(QAction.MenuRole.PreferencesRole)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(lambda _, page=page: lib.asfmanager_navigate(page))
            menu.addAction(action)
        plans = window.menuBar().addMenu("计划")
        self.create = plans.addAction("新建计划…")
        self.create.setShortcut(QKeySequence.StandardKey.New)
        self.create.triggered.connect(lambda: lib.asfmanager_navigate(4))
        if hasattr(window, "runtime_panel"):
            self.update_action = QAction("检查更新…", window)
            self.update_action.setMenuRole(QAction.MenuRole.ApplicationSpecificRole)
            self.update_action.triggered.connect(self.check_updates)
            menu.addAction(self.update_action)
            if window.auto_check_asf:
                QTimer.singleShot(0, lambda: window.runtime_panel.check(silent=True))
        self.quit_action = QAction("退出 ASFManager", window)
        self.quit_action.setMenuRole(QAction.MenuRole.QuitRole)
        self.quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.quit_action.triggered.connect(self.request_quit)
        menu.addAction(self.quit_action)
        QApplication.instance().installEventFilter(self)
        QApplication.instance().aboutToQuit.connect(self.finish)
        window.resize(1140, 790)
        self.refresh()

    def finish(self):
        if self.finished:
            return
        self.finished = True
        self.window.timer.stop()
        self.lib.asfmanager_finish()

    def check_updates(self):
        self.reveal("current")
        self.window.runtime_panel.check()
        self.refresh()

    def set_background_preference(self, checked):
        w = self.window
        previous = w.keep_in_menu_bar
        w.keep_in_menu_bar = checked
        self.refresh()
        try:
            if checked and not self.lib.asfmanager_menu_available():
                raise RuntimeError("菜单栏图标不可用")
            update_preferences({self.preference: checked})
        except (OSError, ValueError, RuntimeError):
            w.keep_in_menu_bar = previous
            self.refresh()
            QMessageBox.warning(w, "设置未保存", "无法更新菜单栏设置，已恢复原来的选项。")

    def eventFilter(self, obj, event):
        w = self.window
        if event.type() == QEvent.Type.Quit and obj is QApplication.instance():
            if not self.quitting or (hasattr(w, "backend") and not w.closed_cleanly):
                event.ignore()
                QTimer.singleShot(0, self.request_quit)
                return True
        if obj is w and event.type() == QEvent.Type.Hide and self.quitting and getattr(w, "closed_cleanly", True):
            self.finish()
        if obj is w and event.type() == QEvent.Type.Show and w.in_menu_bar:
            w.in_menu_bar = False
            self.refresh()
        if obj is w and event.type() == QEvent.Type.Close:
            if (not self.quitting and not getattr(w, "closing", False)
                    and w.keep_in_menu_bar and self.lib.asfmanager_menu_available()):
                event.ignore()
                if QApplication.activeModalWidget() is None:
                    w.in_menu_bar = True
                    w.hide()
                    self.refresh()
                return True
            self.quitting = True
        return False

    def request_quit(self):
        w = self.window
        if self.quitting or getattr(w, "closed_cleanly", False):
            return
        self.reveal("current")
        if QApplication.activeModalWidget() is not None:
            return
        self.quitting = True
        w.close()

    def reveal(self, page):
        w = self.window
        if page == "quit":
            self.request_quit()
            return
        if w.in_menu_bar:
            # Restore the regular app policy before asking Cocoa to focus a window.
            w.in_menu_bar = False
            self.refresh()
        if w.isMinimized():
            w.showNormal()
        else:
            w.show()
        target = QApplication.activeModalWidget() or w
        target.raise_()
        target.activateWindow()
        pages = {"overview": 0, "plans": 1, "settings": 2}
        if page in pages and target is w and not getattr(w, "closing", False):
            self.lib.asfmanager_navigate(pages[page])
        self.refresh()

    def encode(self):
        return json.dumps(snapshot(self.window), ensure_ascii=False).encode()

    def refresh(self):
        if self.finished:
            return
        if hasattr(self, "update_action"):
            self.update_action.setEnabled(self.window.runtime_panel.controls["checkASF"].isEnabled())
        self.create.setEnabled(self.window.plan_panel.isEnabled())
        self.lib.asfmanager_update(self.encode())

    def dispatch(self, payload):
        perform(self.window, json.loads(payload))
        self.refresh()


def library_path():
    root = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1] / "build"
    return root / "ASFManagerUI.dylib"


def prepare_source():
    if (sys.platform != "darwin" or getattr(sys, "frozen", False) or not library_path().is_file()
            or os.environ.get("QT_QPA_PLATFORM", "cocoa") != "cocoa"):
        return
    try:
        lib = ctypes.CDLL(str(library_path()))
        lib.asfmanager_prepare_source.argtypes = [ctypes.c_char_p]
        lib.asfmanager_prepare_source.restype = None
        lib.asfmanager_prepare_source(bytes(Path(__file__).parent / "assets/asfmanager.png"))
    except (OSError, AttributeError):
        pass


def available():
    return (sys.platform == "darwin" and QApplication.platformName() == "cocoa"
            and platform.machine() == "arm64" and int(platform.mac_ver()[0].split(".")[0]) >= 14
            and library_path().is_file())


def install(window):
    try:
        window.native = NativeWindow(window, library_path())
    except (OSError, AttributeError, RuntimeError):
        # A missing or incompatible library must not abort an active controller.
        app = QApplication.instance()
        app.setProperty("nativeUI", False)
        theme.apply_theme(app, "system")
        window.apply_theme_styles()
        window.notice.show_message("原生界面加载失败，已使用兼容界面")
