"""账号维护 GUI 验收：假 HTTP、合成输入、临时存储、禁网。"""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from threading import Event
from urllib.error import URLError
import tempfile
import time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit

from fake_asf import MemoryASF
from asf_controller import live_ui
from asf_controller.account_ui import CreateBotDialog, BotOptionsDialog
from asf_controller.accounts import SecretInput
from asf_controller.models import Config, BotPlan, Schedule
from asf_controller.storage import ConfigStore
from asf_controller.theme import apply_theme


class Launcher:
    internal = False
    runtime = SimpleNamespace(available="")
    executable = Path('/synthetic/ArchiSteamFarm')

    def reconnect(self, cancelled, timeout=15):
        pass

    def ensure_running(self):
        pass

    def retry(self):
        pass


class NoSteam:
    def refresh(self, *args, **kwargs):
        raise AssertionError('Public feedback forbidden')


class SlowASF(MemoryASF):
    def refresh(self, name='IdleBot'):
        time.sleep(0.03)
        return super().refresh(name)


def wait_idle(window):
    until = time.monotonic() + 6
    while window.account_reads or window.busy or window.pending or window.discover_busy or window.account_busy or window.steam_busy:
        assert time.monotonic() < until, 'Worker did not settle'
        QTest.qWait(10)
    QTest.qWait(20)


app = QApplication([])
apply_theme(app)
fixed = datetime(2026, 10, 22, 10, tzinfo=ZoneInfo('Asia/Shanghai'))
with tempfile.TemporaryDirectory() as directory, \
        patch.object(live_ui, 'LocalASF', SlowASF), \
        patch.object(live_ui, 'ASFLauncher', Launcher), \
        patch.object(live_ui, 'SteamMonitor', NoSteam), \
        patch.object(live_ui, 'read_preferences', return_value={'steam_feedback_enabled': False, 'game_media_enabled': False}), \
        patch.object(live_ui, 'update_preferences'), \
        patch.object(live_ui, 'local_now', return_value=fixed), \
        patch('socket.socket.connect', side_effect=AssertionError('No network')):
    store = ConfigStore(Path(directory) / 'plans.json')
    original = Config(mode='live', bots={'IdleBot': BotPlan(schedules=[Schedule('09:00', '11:00', [10], id='preserve')])})
    store.save(original)
    window = live_ui.LiveWindow(store.load(), store)
    window.show()
    wait_idle(window)
    window.timer.stop()
    window.account_poll.stop()
    original_schedule = deepcopy(window.config.bots['IdleBot'].schedules)
    assert window.run_account_action('create', name='FreshBot')
    wait_idle(window)
    assert 'FreshBot' in window.discovered_names
    assert 'FreshBot' not in window.client.bots
    assert not window.backend.configs['FreshBot']['Enabled']
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == [10]
    assert window.attach_bot('FreshBot')
    wait_idle(window)
    assert window.run_account_action('start')
    wait_idle(window)
    assert window.config.bots['FreshBot'].account_paused
    assert window.account_start_button.isEnabled()
    assert window.account_start_button.text() == '继续验证'
    assert window.backend.required['FreshBot'] == 8
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == [10]
    assert not window.steam_enabled
    window.overview_login.click()
    wait_idle(window)
    dialog = window.login_dialog
    assert dialog.scan.isVisible() and dialog.submit.text() == '使用账号密码'
    gate = Event()
    window.executor.submit(lambda: gate.wait(3))
    QTest.mouseClick(dialog.scan, Qt.MouseButton.LeftButton)
    assert dialog.qr_dialog.isVisible() and app.activeModalWidget() == dialog.qr_dialog
    assert dialog.qr_image.isHidden() and '等待' in dialog.qr_hint.text()
    gate.set()
    wait_idle(window)
    assert dialog.qr_image.isVisible() and not dialog.qr_image.pixmap().isNull()
    first = dialog.qr_image.pixmap().toImage()
    window.backend.qr_challenges['FreshBot'] = 'https://s.team/q/1/654321'
    window.poll_account_status()
    wait_idle(window)
    assert dialog.qr_image.pixmap().toImage() != first
    assert 's.team' not in repr(window.account_snapshots)
    QTest.keyClick(dialog.qr_dialog, Qt.Key.Key_Escape)
    assert dialog.qr_dialog.isHidden() and dialog.scan_session is None
    dialog.submit.click()
    form = dialog.password_form
    assert form.isVisible() and form.fields[1].isVisible() and form.fields[2].isVisible()
    assert dialog.qr_image.isHidden()
    wait_idle(window)
    assert form.kind == 1
    form.fields[2].setText('synthetic_cancelled_password')
    form.reject()
    form.fields[2].undo()
    assert not form.fields[2].text()
    dialog.reject()
    assert window.backend.required['FreshBot'] == 1

    # Cancelled dialogs clear their widgets and never submit an input.
    count = len(window.backend.inputs)
    window.overview_login.click()
    wait_idle(window)
    dialog = window.login_dialog
    assert dialog.isVisible() and dialog.value.isVisible()
    dialog.value.setText('synthetic_cancelled_login')
    assert dialog.value.echoMode() == QLineEdit.EchoMode.Password
    dialog.reject()
    assert window.login_dialog is None
    dialog.value.undo()
    assert not dialog.value.text()
    assert len(window.backend.inputs) == count
    invalid = CreateBotDialog(window)
    invalid.name.setText('ASF')
    invalid.accept()
    assert invalid.result() != QDialog.DialogCode.Accepted
    invalid.reject()
    invalid.deleteLater()

    # Same window advances through each ASF step. Switching Bot clears the editor.
    window.account_start_button.click()
    wait_idle(window)
    for kind, value in ((1, 'synthetic_private_login'), (2, 'synthetic_private_password'), (5, 'ABCDE')):
        dialog = window.login_dialog
        assert dialog.isVisible() and dialog.step == ('input', kind)
        dialog.value.setText(value)
        dialog.submit.click()
        dialog.value.undo()
        assert not dialog.value.text()
        if kind == 2:
            window.select_bot('IdleBot')
            assert window.login_dialog is None
        wait_idle(window)
        assert value not in repr(window.account_snapshots)
        assert value not in store.path.read_text()
        assert value not in repr(window.backend.calls)
        if kind == 2:
            assert window.account_action_note.text() != '输入已提交；以随后读取的登录状态为准'
            window.select_bot('FreshBot')
            window.open_login()
            wait_idle(window)
    assert window.login_dialog.step == ('done', 0)
    window.login_dialog.submit.click()
    assert window.login_dialog is None
    assert window.backend.online['FreshBot']
    assert window.config.bots['FreshBot'].account_paused
    window.overview_resume.click()
    wait_idle(window)
    assert not window.config.bots['FreshBot'].account_paused
    assert not window.config.bots['FreshBot'].enabled  # Original setting is preserved.

    # Config dialog reads safe fields only; cancelling never changes config.
    before = deepcopy(window.backend.configs['FreshBot'])
    options = BotOptionsDialog(window.account_snapshots['FreshBot'], window)
    options.remember.setChecked(True)
    options.reject()
    options.deleteLater()
    assert window.backend.configs['FreshBot'] == before
    assert window.run_account_action('configure', changes={'OnlineStatus': 7, 'UseLoginKeys': False})
    wait_idle(window)
    assert window.backend.configs['FreshBot']['OnlineStatus'] == 7
    assert window.config.bots['FreshBot'].account_paused

    # Failure to persist maintenance state must prevent an account write and erase input.
    secret = SecretInput('synthetic_private_password')
    writes = len(window.backend.writes)
    with patch.object(store, 'save', side_effect=OSError('synthetic failure')):
        assert not window.run_account_action('input', input_type=2, secret=secret)
    assert secret.take() == '' and len(window.backend.writes) == writes
    assert window.run_account_action('stop')
    wait_idle(window)
    assert not window.backend.running['FreshBot'] and not window.backend.online['FreshBot']
    assert not window.backend.configs['FreshBot']['Enabled']
    assert window.config.bots['FreshBot'].account_paused
    assert window.config.bots['IdleBot'].schedules == original_schedule
    assert window.config.bots['IdleBot'].enabled

    # A wrong verification step is not retried; other Bot continues playing.
    assert window.run_account_action('input', input_type=2, secret=SecretInput('synthetic_private_password'))
    wait_idle(window)
    assert '未确认' in window.account_action_note.text()
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == [10]
    for label in (window.account_status_label, window.account_action_note, window.details):
        assert 'synthetic_private' not in label.text()
    # Reading status does not coordinate plans or lock the login button.
    calls = len(window.backend.calls)
    window.overview_refresh.click()
    assert not window.account_refresh_button.isEnabled() and window.overview_login.isEnabled()
    wait_idle(window)
    assert window.backend.calls[calls:] == [('/Api/Bot/FreshBot', None)]
    window.backend.fail_queries.add('FreshBot')
    window.account_refresh_button.click()
    wait_idle(window)
    assert '读取失败' in window.overview_account.text()
    assert not window.overview_resume.isEnabled()
    window.backend.fail_queries.clear()
    window.overview_refresh.click()
    wait_idle(window)
    assert '已停用' in window.overview_account.text()
    assert '账号维护暂停' in window.overview_meta.text()

    # A refused connection offers an explicit in-app start. A normal status
    # read stays read-only, and reconnect does not submit credentials or plans.
    with patch.object(window.backend, 'state', side_effect=URLError(ConnectionRefusedError())):
        window.open_login()
        wait_idle(window)
        assert '端口拒绝连接' in window.overview_account.text()
        assert window.login_dialog.submit.text() == '启动或重连 ASF'
    writes = len(window.backend.writes)
    with patch.object(window.launcher, 'reconnect', create=True) as reconnect:
        window.login_dialog.submit.click()
        wait_idle(window)
        reconnect.assert_called_once()
    assert len(window.backend.writes) == writes and '已停用' in window.overview_account.text()
    window.login_dialog.reject()

    with patch.object(window.backend, 'state', side_effect=URLError(ConnectionRefusedError())):
        window.open_login()
        wait_idle(window)
        assert '端口拒绝连接' in window.login_dialog.error.text()
    window.poll_account_status()
    wait_idle(window)
    assert '拒绝连接' not in window.overview_note.text()
    assert window.login_dialog.error.isHidden()
    window.login_dialog.reject()

    # A stopped login with no input request provides a retry without soliciting secrets.
    window.overview_login.click()
    wait_idle(window)
    dialog = window.login_dialog
    dialog.submit.click()
    wait_idle(window)
    assert dialog.step == ('input', 8)
    window.backend.running['FreshBot'] = False
    window.backend.required['FreshBot'] = 0
    window.poll_account_status()
    wait_idle(window)
    assert dialog.value.isHidden() and '登录已停止' in dialog.hint.text()
    dialog.reject()
    window.poll_account_status()
    assert window.login_dialog is None
    # Start from a method choice, submit both visible fields only on demand,
    # then return to the Steam Guard step. No field is submitted by polling.
    window.backend.running['FreshBot'] = True
    window.backend.required['FreshBot'] = 8
    window.open_login()
    wait_idle(window)
    dialog = window.login_dialog
    dialog.submit.click()
    form = dialog.password_form
    form.fields[1].setText('synthetic_name')
    form.fields[2].setText('synthetic_password')
    wait_idle(window)
    assert form.kind == 1 and form.submit.text() == '提交登录名'
    assert form.submit.isVisibleTo(form) and form.submit.window() is form
    assert form.rect().contains(form.submit.mapTo(form, form.submit.rect().center()))
    count = len(window.backend.inputs)
    QTest.mouseClick(form.submit, Qt.MouseButton.LeftButton)
    wait_idle(window)
    assert form.kind == 2 and not form.fields[1].text() and form.fields[2].text()
    assert len(window.backend.inputs) == count + 1
    QTest.keyClick(form.fields[2], Qt.Key.Key_Return)
    wait_idle(window)
    assert dialog.password_form is None and dialog.step == ('input', 5)
    assert len(window.backend.inputs) == count + 2
    dialog.reject()

    # Cancel during a delayed QR read, then reopen for the same Bot.
    window.backend.required['FreshBot'] = 8
    window.open_login()
    wait_idle(window)
    dialog = window.login_dialog
    dialog.scan.click()
    wait_idle(window)
    assert dialog.qr_image.isVisible()
    dialog.expire_qr()
    assert dialog.qr_image.isHidden() and dialog.qr_image.pixmap().isNull()
    gate = Event()
    window.executor.submit(lambda: gate.wait(2))
    window.poll_account_status()
    dialog.reject()
    window.open_login()
    gate.set()
    wait_idle(window)
    assert window.login_dialog.qr_image.isHidden()
    window.login_dialog.scan.click()
    wait_idle(window)
    assert window.login_dialog.qr_image.isVisible()
    window.backend.online['FreshBot'] = True
    window.backend.required['FreshBot'] = 0
    window.poll_account_status()
    wait_idle(window)
    assert window.login_dialog.step == ('done', 0)
    assert window.login_dialog.qr_dialog.isHidden() and window.login_dialog.qr_image.isHidden()
    assert window.config.bots['FreshBot'].account_paused
    window.login_dialog.reject()
    if window.terminal:
        from PySide6.QtNetwork import QLocalSocket
        with patch('asf_controller.mac_terminal.subprocess.Popen') as launch:
            window.terminal_button.click()
            launch.assert_called_once()
        local = QLocalSocket()
        address = window.terminal.server.fullServerName()
        assert address
        local.connectToServer(address)
        assert local.waitForConnected(1000)
        QTest.qWait(80)
        greeting = bytes(local.readAll()).decode()
        assert 'ASFManager 终端 · FreshBot' in greeting and 'ASF 上次反馈' in greeting
        local.write(b'Y\n')
        local.flush()
        QTest.qWait(40)
        assert '没有待选择' in bytes(local.readAll()).decode()
        window.backend.online['FreshBot'] = False
        window.backend.required['FreshBot'] = 8
        local.write(b'R\n')
        local.flush()
        QTest.qWait(30)
        wait_idle(window)
        local.write(b'Y\n')
        local.flush()
        QTest.qWait(30)
        wait_idle(window)
        assert window.login_dialog and window.login_dialog.qr_image.isVisible()
        assert 's.team/q/' not in bytes(local.readAll()).decode()
        local.write(b'N\n')
        local.flush()
        QTest.qWait(30)
        wait_idle(window)
        assert window.login_dialog.password_form and window.login_dialog.password_form.isVisible()
        window.select_bot('IdleBot')
        QTest.qWait(50)
        assert local.state() == QLocalSocket.LocalSocketState.UnconnectedState
        assert not Path(address).parent.exists()

    # Normal close cancels a queued credential action and waits for the stop cycle.
    window.select_bot('FreshBot')
    window.backend.required['FreshBot'] = 2
    window.backend.online['FreshBot'] = False
    blocker = Event()
    occupied = window.executor.submit(lambda: blocker.wait(2))
    secret = SecretInput('synthetic_private_password')
    count = len(window.backend.inputs)
    assert window.run_account_action('input', input_type=2, secret=secret)
    window.close()
    blocker.set()
    wait_idle(window)
    assert secret.take() == '' and len(window.backend.inputs) == count
    assert window.closed_cleanly
    assert window.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == []
    assert store.load().bots['FreshBot'].account_paused

    # Restart cannot run an account in maintenance, even if its original plan is enabled.
    restored = store.load()
    restored.bots['IdleBot'].account_paused = True
    store.save(restored)
    with patch.object(live_ui, 'LocalASF', return_value=window.backend):
        restarted = live_ui.LiveWindow(store.load(), store)
    restarted.show()
    wait_idle(restarted)
    restarted.timer.stop()
    restarted.account_poll.stop()
    assert restarted.config.bots['IdleBot'].enabled
    assert restarted.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == []
    assert restarted.run_account_action('resume', name='IdleBot')
    wait_idle(restarted)
    assert restarted.backend.configs['IdleBot']['GamesPlayedWhileIdle'] == [10]
    restarted.close()
    wait_idle(restarted)
    assert restarted.closed_cleanly

print('Account GUI smoke passed: create, one-time credentials, maintenance, cancel, isolation, restart, shutdown')
