"""Native Mac UI smoke test. Uses only a temporary, offline demo plan."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QTime, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from asf_controller import mac_ui, theme
from asf_controller.mock import demo_config
from asf_controller.preferences import read_preferences, update_preferences
from asf_controller.storage import ConfigStore
from asf_controller.ui import MainWindow, ScheduleDialog

mac_ui.prepare_source()
app = QApplication([])
app.setApplicationName("ASFManager")
assert mac_ui.available(), "Build with tools/build_mac.py --ui-only and run on macOS with Cocoa"
app.setProperty("nativeUI", True)
theme.apply_theme(app, "system")

with TemporaryDirectory() as directory:
    os.environ["ASFMANAGER_DATA_DIR"] = directory
    store = ConfigStore(Path(directory) / "demo.json")
    config = demo_config()
    store.save(config)
    update_preferences({"appearance": "dark", "asf_path": "/synthetic/ASF"})
    window = MainWindow(config, store)
    window.simulate.setChecked(True)
    window.sim_time.setTime(QTime(9, 30))
    mac_ui.install(window)
    window.show()
    QTest.qWait(250)
    assert theme.mode == "system"
    data = mac_ui.snapshot(window)
    assert data["target"] == "Dota 2" and data["remaining"] == "01:30:00"
    for page in (1, 2, 0, 3, 3):
        window.native.lib.asfmanager_navigate(page)
        QTest.qWait(300)
    opened = []

    def cancel_editor():
        editor = app.activeModalWidget()
        if isinstance(editor, ScheduleDialog):
            editor.end.setTime(editor.start.time())
            assert not editor.save_button.isEnabled()
            editor.end.setTime(QTime(1, 0))
            assert "次日" in editor.duration.text()
            opened.append(True)
            editor.reject()

    QTimer.singleShot(250, cancel_editor)
    window.native.create.trigger()
    QTest.qWait(500)
    assert opened and store.load() == config

    def send(action, value, bot="MainBot", enabled=False):
        mac_ui.perform(window, dict(action=action, value=value, bot=bot, enabled=enabled))
        window.native.refresh()

    for mode in ("dark", "light", "system"):
        send("appearance", mode)
        QTest.qWait(100)
        assert theme.mode == mode
    assert read_preferences() == {"appearance": "dark", "asf_path": "/synthetic/ASF", "mac_appearance": "system"}
    assert not window.notice.isVisible() and mac_ui.snapshot(window)["notice"]
    slot = data["slots"][0]["id"]
    send("select", "LibraryBot")
    send("slot", slot)
    assert store.load() == config  # A stale action cannot edit a different Bot.
    send("select", "MainBot", bot="LibraryBot")
    send("select", "LibraryBot")
    send("select", "MainBot")
    assert window.selected_name() == "MainBot"
    duplicates = []

    def accept_copy():
        editor = app.activeModalWidget()
        if isinstance(editor, ScheduleDialog):
            duplicates.append(editor.value())
            editor.save_button.click()

    QTimer.singleShot(200, accept_copy)
    send("duplicate", slot)
    copy = store.load().bots["MainBot"].schedules[-1]
    assert duplicates and copy.id != slot and copy.games == duplicates[0].games == [570]
    assert (copy.start, copy.end) == ("11:00", "13:00")
    send("slot", slot)
    assert not store.load().bots["MainBot"].schedules[0].enabled
    assert not window.native.lib.asfmanager_menu_available()
    send("keepInMenuBar", "1")
    assert window.native.lib.asfmanager_menu_available()
    dock_visible = window.native.lib.asfmanager_dock_visible
    assert dock_visible()
    window.showMinimized()
    QTest.qWait(350)
    assert dock_visible() and not window.in_menu_bar
    window.showNormal()
    QTest.qWait(350)
    assert read_preferences()["demo_keep_in_menu_bar"] and "keep_in_menu_bar" not in read_preferences()
    window.close()
    QTest.qWait(120)
    assert window.in_menu_bar and not window.isVisible() and window.timer.isActive()
    assert not window.native.quitting and not dock_visible()
    for page in ("plans", "settings", "overview"):
        send("reveal", page)
        QTest.qWait(80)
        assert window.isVisible() and not window.in_menu_bar and dock_visible()
        window.close()
        QTest.qWait(100)
        assert not dock_visible() and window.native.lib.asfmanager_menu_available()
    send("reveal", "overview")
    send("keepInMenuBar", "0")
    assert not window.native.lib.asfmanager_menu_available()
    assert dock_visible() and not read_preferences()["demo_keep_in_menu_bar"]
    assert read_preferences()["asf_path"] == "/synthetic/ASF"
    send("keepInMenuBar", "1")
    window.close()
    send("reveal", "quit")
    assert window.native.quitting and not window.isVisible()
    QTest.qWait(300)
    assert window.native.finished and not dock_visible()
print("macOS native smoke passed")
