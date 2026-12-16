"""Exercise the native menu-bar window lifecycle with an in-memory Bot and no network."""
from datetime import datetime, timedelta
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PySide6.QtCore import QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from asf_controller import live_ui, mac_ui, theme
from asf_controller.asf_runtime import PINNED
from asf_controller.models import Config, BotPlan, Schedule
from asf_controller.preferences import update_preferences, read_preferences
from asf_controller.storage import ConfigStore
from fake_asf import MemoryASF


def wait_until(condition):
    deadline = monotonic() + 6
    while not condition():
        assert monotonic() < deadline, "Window lifecycle did not settle"
        QTest.qWait(20)


mac_ui.prepare_source()
app = QApplication([])
app.setApplicationName("ASFManager")
app.setProperty("nativeUI", True)
theme.apply_theme(app, "system")
assert mac_ui.available()
fixed = datetime(2026, 10, 21, 10, tzinfo=ZoneInfo("Asia/Shanghai"))
with TemporaryDirectory() as directory, patch.dict(os.environ, ASFMANAGER_DATA_DIR=directory), \
        patch.object(live_ui, "LocalASF", MemoryASF), patch.object(live_ui, "ASFLauncher") as launcher, \
        patch.object(live_ui, "local_now", return_value=fixed) as clock, \
        patch("socket.socket.connect", side_effect=AssertionError("No network in tests")):
    launcher.return_value.runtime.available = ""
    launcher.return_value.internal = False
    launcher.return_value.executable = Path(directory) / "ArchiSteamFarm"
    update_preferences({"keep_in_menu_bar": True, "game_media_enabled": False, "steam_feedback_enabled": False})
    store = ConfigStore(Path(directory) / "live.json")
    config = Config(mode="live", bots={"IdleBot": BotPlan(schedules=[Schedule("09:00", "11:00", [10])])})
    store.save(config)
    window = live_ui.LiveWindow(config, store)
    mac_ui.install(window)
    window.show()
    wait_until(lambda: not window.busy)
    native = window.native
    assert native.lib.asfmanager_menu_available()
    games = lambda: window.backend.configs["IdleBot"]["GamesPlayedWhileIdle"]
    assert games() == [10]
    window.close()
    QTest.qWait(150)
    assert window.in_menu_bar and not window.isVisible() and not window.closing
    assert not native.lib.asfmanager_dock_visible() and native.lib.asfmanager_menu_available()
    assert games() == [10] and window.timer.isActive()
    clock.return_value = fixed + timedelta(hours=1)
    window.last_check_real = None
    wait_until(lambda: not window.busy and games() == [])
    assert not window.isVisible()
    native.reveal("settings")
    assert window.isVisible() and not window.in_menu_bar and native.lib.asfmanager_dock_visible()
    native.dispatch(b'{"action":"autoCheck","value":"1","bot":"IdleBot"}')
    assert read_preferences()["check_asf_on_launch"] is True
    with patch("asf_controller.runtime_ui.check_latest", return_value=PINNED) as check:
        native.update_action.trigger()
        wait_until(lambda: not window.runtime_panel.job)
        check.assert_called_once()
        state = mac_ui.snapshot(window)["asf"]
        assert state["updateVersion"] == PINNED.version and state["updatePercent"] == -1
        assert "installASF" in state["allowed"] and PINNED.version in state["runtimeStatus"]
    clock.return_value = fixed
    window.check()
    wait_until(lambda: not window.busy and games() == [10])
    window.close()
    window.backend.fail_queries.add("IdleBot")
    app.postEvent(app, QEvent(QEvent.Type.Quit))
    wait_until(lambda: window.stop_retry.isActive())
    assert window.isVisible() and not window.closed_cleanly and native.lib.asfmanager_dock_visible()
    state = mac_ui.snapshot(window)["asf"]
    assert state["closing"] and state["confirmed"] == 0 and state["waiting"] == ["IdleBot"]
    window.backend.fail_queries.clear()
    window.manual_check()
    wait_until(lambda: window.closed_cleanly)
    assert games() == [] and not window.isVisible()
    assert store.load() == config and read_preferences()["keep_in_menu_bar"]
    QTest.qWait(300)
    assert native.finished and not native.lib.asfmanager_dock_visible()
print("Native background smoke passed: hide, schedule boundary, show, quit, stop retry")
