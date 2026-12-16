"""多 Bot 接入、移除和隐私回调验收；全程假传输、临时文件且禁网。"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from fake_asf import MemoryASF
from asf_controller import live_ui, mac_ui
from asf_controller.models import Config, BotPlan, Schedule
from asf_controller.storage import ConfigStore
from asf_controller.steam_status import SteamSnapshot
from asf_controller.theme import apply_theme


class FakeLauncher:
    internal = False
    runtime = SimpleNamespace(available="")
    executable = Path('/synthetic/ArchiSteamFarm')

    def reconnect(self, cancelled, timeout=15):
        pass

    def ensure_running(self):
        pass

    def retry(self):
        pass


class SlowASF(MemoryASF):
    def refresh(self, name='IdleBot'):
        time.sleep(0.04)
        return super().refresh(name)


class FakeSteam:
    def __init__(self):
        self.calls = []

    def refresh(self, steam_id, force=False):
        self.calls.append(steam_id)
        time.sleep(0.1)
        return SteamSnapshot(steam_id=steam_id, game_name='Synthetic private feedback',
                             game_id=10, visibility='public', profile_at=datetime.now(timezone.utc))


def wait_idle(window):
    deadline = time.monotonic() + 6
    while window.busy or window.pending or window.steam_busy or window.discover_busy or window.account_busy:
        assert time.monotonic() < deadline, 'Background work did not settle'
        QTest.qWait(10)
    QTest.qWait(10)


def discover(window):
    window.discover_bots()
    wait_idle(window)
    assert 'SecondBot' in window.discovered_names


app = QApplication([])
apply_theme(app)
fixed = datetime(2026, 10, 21, 10, tzinfo=ZoneInfo('Asia/Shanghai'))
with tempfile.TemporaryDirectory() as directory, \
        patch.object(live_ui, 'LocalASF', SlowASF), \
        patch.object(live_ui, 'ASFLauncher', FakeLauncher), \
        patch.object(live_ui, 'SteamMonitor', FakeSteam), \
        patch.object(live_ui, 'read_preferences', return_value={'game_media_enabled': False}), \
        patch.object(live_ui, 'update_preferences'), \
        patch.object(live_ui, 'local_now', return_value=fixed), \
        patch('socket.socket.connect', side_effect=AssertionError('Network forbidden in GUI test')):
    store = ConfigStore(Path(directory) / 'live.json')
    config = Config(bots={'IdleBot': BotPlan(schedules=[Schedule('09:00', '11:00', [10], id='keep-idle')])})
    store.save(config)
    original_idle = deepcopy(config.bots['IdleBot'])
    window = live_ui.LiveWindow(config, store)
    window.show()
    wait_idle(window)
    window.timer.stop()
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == [10]
    assert window.steam_enabled
    summary = mac_ui.snapshot(window)
    assert summary["target"] == "Synthetic A" and summary["asf"]["configured"] == "Synthetic A"
    assert window.backend.identities["IdleBot"] not in repr(summary)
    assert "SYNTHETIC_PRIVATE_NICKNAME" not in repr(summary)
    discover(window)
    before = deepcopy(window.backend.configs['SecondBot'])
    assert window.backend.configs['SecondBot'] == before
    assert window.attach_bot('SecondBot')
    wait_idle(window)
    assert not window.steam_enabled and not window.steam_toggle.isChecked()
    assert not window.config.bots['SecondBot'].enabled
    assert window.config.bots['IdleBot'] == original_idle
    assert window.account_selector.count() == 2 and len(window.bot_cards) == 2
    assert window.steam_snapshot.game_name == ''
    assert set(window.steam_monitor.calls) == {window.backend.identities['IdleBot']}

    # The selected Bot can change while persona work is in flight.
    window.persona_combo.setCurrentIndex(window.persona_combo.findData(7))
    window.choose_persona(window.persona_combo.currentIndex())
    window.select_bot('IdleBot')
    wait_idle(window)
    assert window.backend.configs['SecondBot']['OnlineStatus'] == 7
    assert window.backend.configs['IdleBot']['OnlineStatus'] == 1
    assert not window.persona_targets

    # Old Steam result must not appear after selection changes or feedback is disabled.
    window.refresh_steam(force=True)
    window.select_bot('SecondBot')
    wait_idle(window)
    assert window.steam_snapshot.game_name == ''
    assert not window.steam_enabled
    summary = mac_ui.snapshot(window)
    assert not summary["asf"]["playtimes"] and "Synthetic private feedback" not in repr(summary)
    mac_ui.perform(window, {"bot": "IdleBot", "action": "enable", "value": "1"})
    assert not window.config.bots["SecondBot"].enabled
    window.select_bot('IdleBot')
    window.refresh_steam(force=True)
    window.steam_toggle.setChecked(False)
    wait_idle(window)
    assert not window.steam_enabled and window.steam_snapshot.game_name == ''
    assert window.steam_panel.isVisible()
    assert not window.playtime_table.isVisible()
    assert '已关闭' in window.steam_presence.text()

    # Failed stop cannot remove a Bot; other Bot schedules continue.
    window.select_bot('SecondBot')
    window.backend.configs['SecondBot']['GamesPlayedWhileIdle'] = [30]
    window.backend.fail_saves.add('SecondBot')
    assert window.request_detach('SecondBot')
    wait_idle(window)
    assert window.config.bots['SecondBot'].managed and 'SecondBot' in window.client.bots
    assert 'SecondBot' in window.pending_removals
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == [10]
    assert window.backend.configs['SecondBot']['GamesPlayedWhileIdle'] == [30]
    window.backend.fail_saves.clear()

    # A failed local save must also keep ownership, with games already stopped.
    with patch.object(store, 'save', side_effect=OSError('Synthetic save failure')):
        window.check()
        wait_idle(window)
    assert window.config.bots['SecondBot'].managed
    assert 'SecondBot' in window.pending_removals
    assert window.backend.configs['SecondBot']['GamesPlayedWhileIdle'] == []
    window.check()
    wait_idle(window)
    assert not window.config.bots['SecondBot'].managed
    assert 'SecondBot' not in window.client.bots and 'SecondBot' not in window.pending_removals
    assert store.load().bots['IdleBot'] == original_idle
    assert window.account_selector.count() == 1

    # Detach IdleBot during a busy cycle; preserve its plan and allow zero managed Bots.
    window.check()
    assert window.request_detach('IdleBot')
    wait_idle(window)
    assert not window.client.bots and not window.selected_name()
    assert not window.plan_panel.isEnabled() and window.account_selector.count() == 0
    archived_idle = store.load().bots['IdleBot']
    assert archived_idle.schedules == original_idle.schedules
    assert archived_idle.enabled == original_idle.enabled and not archived_idle.managed
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == []
    assert window.backend.configs['UntouchedBot']['FarmingPreferences'] == 16
    payload = store.path.read_text()
    assert all(value not in payload for value in window.backend.identities.values())
    assert 'BotConfig' not in payload and 'Synthetic private' not in payload

    # Reattach restores the archived schedule, then closing stops every managed Bot.
    assert window.attach_bot('IdleBot')
    wait_idle(window)
    assert window.config.bots['IdleBot'] == original_idle
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == [10]
    assert window.attach_bot('SecondBot')
    wait_idle(window)
    window.backend.fail_queries.add('IdleBot')
    window.backend.configs['SecondBot']['GamesPlayedWhileIdle'] = [30]
    window.close()
    wait_idle(window)
    assert not window.closed_cleanly
    assert window.backend.configs['SecondBot']['GamesPlayedWhileIdle'] == []
    assert 'IdleBot' in window.client.bots
    assert mac_ui.snapshot(window)["asf"]["waiting"] == ["IdleBot"] and window.stop_retry.isActive()
    window.backend.fail_queries.clear()
    mac_ui.perform(window, {"action": "retryStop", "bot": window.selected_name(), "value": ""})
    assert not window.stop_retry.isActive()
    wait_idle(window)
    assert window.closed_cleanly and not window.isVisible()
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == []
    assert window.backend.configs['UntouchedBot']['FarmingPreferences'] == 16

    # Restart with all archived: no ASF connection, no implicit adoption of IdleBot.
    saved = store.load()
    for plan in saved.bots.values():
        plan.managed = False
    store.save(saved)
    empty = live_ui.LiveWindow(store.load(), store)
    empty.show()
    wait_idle(empty)
    assert not empty.client.bots and empty.backend.calls == []
    empty.close()
    wait_idle(empty)
    assert empty.closed_cleanly

    # A fresh IdleBot is also private by default; preference/save failures abort adoption.
    fresh_store = ConfigStore(Path(directory) / 'fresh.json')
    fresh_store.save(Config(mode='live'))
    fresh = live_ui.LiveWindow(fresh_store.load(), fresh_store)
    fresh.show()
    wait_idle(fresh)
    discover(fresh)
    with patch.object(live_ui, 'update_preferences', side_effect=OSError('Synthetic failure')):
        assert not fresh.attach_bot('IdleBot')
    assert not fresh.client.bots and not fresh_store.load().bots
    with patch.object(fresh_store, 'save', side_effect=OSError('Synthetic failure')):
        assert not fresh.attach_bot('IdleBot')
    assert not fresh.client.bots
    assert fresh.attach_bot('IdleBot')
    wait_idle(fresh)
    assert not fresh.steam_enabled and not fresh.steam_monitor.calls
    assert fresh.config.mode == 'live'
    fresh.close()
    wait_idle(fresh)
    assert fresh.closed_cleanly

print('Multi Bot GUI smoke passed: attach/detach, archive/restore, failures, empty state, privacy, shutdown')
