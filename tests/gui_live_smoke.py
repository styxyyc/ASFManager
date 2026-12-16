"""离线验证真实模式 UI；使用假的 ASF 传输，不访问网络。"""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
from threading import Event
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from asf_controller.ipc import LocalASF
from asf_controller.mock import Game
from asf_controller.models import Config, BotPlan, Schedule
from asf_controller.storage import ConfigStore
from asf_controller.theme import apply_theme
from asf_controller import live_ui, mac_ui
from asf_controller.steam_status import SteamSnapshot, Playtime


class FakeASF(LocalASF):
    def __init__(self):
        super().__init__()
        self.read_started = Event()
        self.finish_read = Event()
        self.config = {"GamesPlayedWhileIdle": [], "FarmingPreferences": 1}
        self.library_loaded = True
        self.bots["IdleBot"].library = [Game(10, "测试游戏 A"), Game(20, "测试游戏 B")]
        self.calls = []

    def state(self, name="IdleBot"):
        return {"IsConnectedAndLoggedOn": True, "BotConfig": deepcopy(self.config)}

    def refresh(self, name="IdleBot"):
        if not self.read_started.is_set():
            self.read_started.set()
            if not self.finish_read.wait(8):
                raise TimeoutError("UI did not release the simulated IPC read")
        else:
            time.sleep(0.15)
        self.bots["IdleBot"].online = True
        self.bots["IdleBot"].games = tuple(self.config["GamesPlayedWhileIdle"])
        self.bots["IdleBot"].steam_id = "76561198000000000"
        return self.state()

    def request(self, path, payload=None):
        self.calls.append(deepcopy(payload))
        self.config = deepcopy(payload["BotConfig"])
        return {"IdleBot": True}


class FakeSteamMonitor:
    def __init__(self):
        self.calls = 0
        self.fail = False

    def refresh(self, steam_id, force=False):
        time.sleep(0.2)
        if self.fail:
            raise TimeoutError("fake Steam timeout")
        self.calls += 1
        now = datetime.now(timezone.utc)
        return SteamSnapshot(steam_id=steam_id, profile_at=now, visibility="public", online_state="in-game",
            game_id=10, game_name="测试游戏 A", playtimes={10: Playtime(10, "测试游戏 A", 100 + self.calls * 2)},
            playtime_at=now, playtime_source="Steam Web API · playtime_forever（分钟）")


class FakeLauncher:
    internal = False
    runtime = SimpleNamespace(available="")
    executable = Path("/tmp/ArchiSteamFarm")

    def reconnect(self, cancelled, timeout=15):
        pass

    def ensure_running(self):
        pass

    def retry(self):
        pass


def wait_idle(window):
    deadline = time.monotonic() + 4
    while window.busy or window.pending or window.steam_busy:
        assert time.monotonic() < deadline, "Background worker did not settle"
        QTest.qWait(20)


app = QApplication([])
apply_theme(app)
fixed = datetime(2026, 10, 21, 10, tzinfo=ZoneInfo("Asia/Shanghai"))
with tempfile.TemporaryDirectory() as directory, patch.object(live_ui, "LocalASF", FakeASF), patch.object(live_ui, "ASFLauncher", FakeLauncher), patch.object(live_ui, "SteamMonitor", FakeSteamMonitor), patch.object(live_ui, "read_preferences", return_value={}), patch.object(live_ui, "update_preferences"), patch.object(live_ui, "local_now", return_value=fixed):
    config = Config(bots={"IdleBot": BotPlan(schedules=[Schedule("09:00", "11:00", [10])])})
    store = ConfigStore(Path(directory) / "live.json")
    store.save(config)
    window = live_ui.LiveWindow(config, store)
    window.show()
    # Confirm a Qt timer fires during a pending request, independently of window paint time.
    fired = []
    try:
        assert window.backend.read_started.wait(4)
        QTimer.singleShot(10, lambda: fired.append(window.busy))
        deadline = time.monotonic() + 4
        while not fired and time.monotonic() < deadline:
            QTest.qWait(10)
        assert fired == [True] and window.busy, "IPC blocked Qt event processing"
    finally:
        window.backend.finish_read.set()
    wait_idle(window)
    assert window.backend.config["GamesPlayedWhileIdle"] == [10]
    assert not window.simulate.isEnabled() and not window.online.isEnabled()
    assert all(not w.isVisible() for w in window.findChildren(QPushButton) if "体验一次挂机" in w.text())
    assert window.page_layouts[0].indexOf(window.status_card) == 0
    assert "Steam 当前展示：测试游戏 A" in window.current_game.text()
    assert "已观察到一个目标游戏" in window.steam_evidence.text()
    assert window.playtime_table.item(0, 1).text() == "1 小时 42 分钟"
    assert window.playtime_table.item(0, 2).text() == "+0 分钟"
    # Explain independent blockers without changing plans or performing account actions.
    bot = window.client.bots['IdleBot']
    bot.online, bot.keep_running = False, True
    window.refresh_bots()
    assert '尚未登录 Steam' in window.diagnosis.text()
    assert '正在连接' in window.current_status.text()
    bot.required_input = 5
    window.refresh_bots()
    assert '继续验证' in window.diagnosis.text()
    bot.required_input = 0
    bot.keep_running = False
    window.refresh_bots()
    assert '已停止' in window.diagnosis.text()
    bot.online, bot.keep_running = True, True
    window.config.bots['IdleBot'].account_paused = True
    window.refresh_bots()
    assert '账号维护暂停' in window.diagnosis.text()
    window.config.bots['IdleBot'].account_paused = False
    saved_snapshot = window.steam_snapshot
    saved_identity = bot.steam_id
    bot.steam_id = ''
    window.steam_snapshot = SteamSnapshot()
    window.refresh_bots()
    assert '尚未获得账号身份' in window.steam_presence.text()
    bot.steam_id = saved_identity
    window.steam_snapshot = saved_snapshot
    window.refresh_bots()
    window.refresh_steam(force=True)
    assert not window.steam_refresh_button.isEnabled()
    wait_idle(window)
    assert window.playtime_table.item(0, 2).text() == "+2 分钟"
    window.steam_snapshot.profile_at -= timedelta(minutes=4)
    window.refresh_bots()
    assert "已过期" in window.steam_presence.text()
    assert "暂不能" in window.steam_evidence.text()
    window.steam_monitor.fail = True
    window.refresh_steam(force=True)
    wait_idle(window)
    assert "读取失败" in window.steam_presence.text()
    assert "暂不能" in window.steam_evidence.text()
    window.steam_monitor.fail = False
    window.persona_combo.setCurrentIndex(window.persona_combo.findData(7))
    window.choose_persona(window.persona_combo.currentIndex())
    wait_idle(window)
    assert window.backend.config['OnlineStatus'] == 7
    assert window.backend.config['GamesPlayedWhileIdle'] == [10]
    assert window.desired_persona is None and '隐身' in window.persona_label.text()
    window.steam_toggle.setChecked(False)
    calls = window.steam_monitor.calls
    window.refresh_steam(force=True)
    assert window.steam_monitor.calls == calls
    assert '已关闭' in window.steam_summary()
    assert window.steam_panel.isVisible() and not window.playtime_table.isVisible()
    assert not window.steam_refresh_button.isEnabled()
    window.steam_toggle.setChecked(True)
    wait_idle(window)
    window.assets_toggle.setChecked(False)
    assert window.media_service is None
    window.assets_toggle.setChecked(True)
    assert window.media_service is not None
    # External drift must be reconciled even when the schedule has not changed.
    window.backend.config["GamesPlayedWhileIdle"] = [20]
    window.check()
    wait_idle(window)
    assert window.backend.config["GamesPlayedWhileIdle"] == [10]
    # Rapid edits during a request must queue the newest config, not lose it.
    window.check()
    disabled = deepcopy(config)
    disabled.bots["IdleBot"].enabled = False
    assert window.commit(disabled)
    waiting = mac_ui.snapshot(window)
    assert not waiting["target"] and not waiting["active"] and not waiting["remaining"]
    assert waiting["asf"]["configured"] == "测试游戏 A" and "等待 ASF" in waiting["status"]
    assert "已观察到一个目标游戏" not in window.steam_evidence.text()
    wait_idle(window)
    assert mac_ui.snapshot(window)["asf"]["configured"] == "空游戏列表"
    assert window.backend.config["GamesPlayedWhileIdle"] == []
    for index in (0, 1, 2):
        window.show_page(index)
        QTest.qWait(240)
    window.show_page(0)
    window.resize(1000, 700)
    QTest.qWait(260)
    window.scroll.verticalScrollBar().setValue(window.scroll.verticalScrollBar().maximum())
    QTest.qWait(100)
    window.grab().save("preview-live.png")
    # Closing while an active request is running queues a stop before exit.
    assert window.commit(config)
    window.close()
    wait_idle(window)
    QTest.qWait(30)
    assert window.closed_cleanly and not window.isVisible()
    assert window.backend.config["GamesPlayedWhileIdle"] == []
print("Live GUI smoke passed: asynchronous IPC, drift, deferred edits, disabled demo clock, close cleanup")
