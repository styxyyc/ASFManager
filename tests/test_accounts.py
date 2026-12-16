from copy import deepcopy
from datetime import datetime
from threading import Event
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fake_asf import MemoryASF
from asf_controller.accounts import AccountService, SecretInput, steam_qr_challenge
from asf_controller.bot_control import coordinate
from asf_controller.ipc import minimal_bot_config, valid_input_payload
from asf_controller.models import BotPlan, Config, Schedule
from asf_controller.scheduler import Scheduler, occurrence


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.backend = MemoryASF()
        self.service = AccountService(self.backend)

    def test_create_is_disabled_private_and_does_not_adopt_or_overwrite(self):
        old = deepcopy(self.backend.configs)
        result = self.service.execute('create', 'FreshBot')
        self.assertTrue(result.ok)
        self.assertEqual(self.backend.configs['FreshBot'], minimal_bot_config())
        self.assertFalse(result.snapshot.running)
        self.assertNotIn('FreshBot', self.backend.bots)
        self.assertIsNone(self.backend.creating_name)
        for name, config in old.items():
            self.assertEqual(self.backend.configs[name], config)
        for name in ('FreshBot', 'freshbot', 'IdleBot'):
            self.assertFalse(self.service.execute('create', name).ok)
        self.assertEqual(self.backend.configs['IdleBot'], old['IdleBot'])

    def test_create_target_is_temporary_and_only_accepts_minimal_config(self):
        with self.backend.creation_target('FreshBot'):
            with self.assertRaises(ValueError):
                self.backend.request('/Api/Bot/FreshBot', {'BotConfig': {'Enabled': True}})
        with self.assertRaises(ValueError):
            self.backend.request('/Api/Bot/FreshBot')
        with self.assertRaises(ValueError):
            with self.backend.creation_target('ASF'):
                pass

    def test_unknown_create_outcome_is_not_retried_or_overwritten(self):
        original = self.backend.request
        def lost_reply(path, payload=None, **kwargs):
            result = original(path, payload, **kwargs)
            if payload is not None:
                raise ConnectionError('synthetic_private_response')
            return result
        with patch.object(self.backend, 'request', side_effect=lost_reply):
            result = self.service.execute('create', 'FreshBot')
        self.assertFalse(result.ok)
        self.assertNotIn('synthetic_private_response', repr(result))
        self.assertIsNone(self.backend.creating_name)
        self.assertIn('FreshBot', self.backend.discover())
        self.assertFalse(self.service.execute('create', 'FreshBot').ok)

    def test_configuration_merges_fresh_fields_and_validates_before_write(self):
        old = deepcopy(self.backend.configs['IdleBot'])
        result = self.service.execute('configure', 'IdleBot', changes={'OnlineStatus': 7, 'UseLoginKeys': False})
        self.assertTrue(result.ok)
        new = self.backend.configs['IdleBot']
        self.assertEqual(new['PluginField'], old['PluginField'])
        self.assertEqual(new['Enabled'], old['Enabled'])
        self.assertEqual(new['OnlineStatus'], 7)
        self.assertFalse(new['UseLoginKeys'])
        count = len(self.backend.writes)
        for changes in ({'SteamPassword': 'synthetic'}, {'Enabled': 1}, {'OnlineStatus': True}, {'OnlineStatus': 0}):
            with self.assertRaises(ValueError):
                self.backend.configure('IdleBot', changes)
        self.assertEqual(len(self.backend.writes), count)

    def test_login_input_is_one_use_bound_to_fresh_step_and_does_not_persist(self):
        self.service.execute('create', 'FreshBot')
        self.backend.manage(['FreshBot'])
        self.assertTrue(self.service.execute('start', 'FreshBot').ok)
        config = deepcopy(self.backend.configs['FreshBot'])
        for kind, value in ((8, 'N'), (1, 'synthetic_user'), (2, 'synthetic_password'), (5, 'ABCDE')):
            secret = SecretInput(value)
            result = self.service.execute('input', 'FreshBot', secret=secret, input_type=kind)
            self.assertTrue(result.ok)
            if len(value) > 1:
                self.assertNotIn(value, repr(secret))
            self.assertEqual(secret.take(), '')
            if len(value) > 1:
                self.assertNotIn(value, repr(result))
                self.assertNotIn(value, repr(self.backend.calls))
        self.assertTrue(result.snapshot.online)
        self.assertEqual(self.backend.configs['FreshBot'], config)
        self.assertNotIn('SteamLogin', config)
        self.assertNotIn('SteamPassword', config)

    def test_relogin_restarts_only_running_target_and_verifies_stop_first(self):
        result = self.service.execute('restart', 'IdleBot')
        self.assertTrue(result.ok)
        self.assertFalse(result.snapshot.online)
        lifecycle = [path for path, _ in self.backend.calls if path.endswith(('/Start', '/Stop'))]
        self.assertEqual(lifecycle, ['/Api/Bot/IdleBot/Stop', '/Api/Bot/IdleBot/Start'])
        with patch.object(self.backend, 'lifecycle', side_effect=ConnectionError) as lifecycle:
            self.assertFalse(self.service.execute('restart', 'IdleBot').ok)
            lifecycle.assert_called_once_with('IdleBot', 'Stop')

    def test_stale_or_unmanaged_input_is_rejected_and_erased(self):
        self.backend.online['IdleBot'] = False
        self.backend.required['IdleBot'] = 3
        for name, kind in (('IdleBot', 2), ('SecondBot', 3)):
            secret = SecretInput('ABCDE')
            result = self.service.execute('input', name, input_type=kind, secret=secret)
            self.assertFalse(result.ok)
            self.assertEqual(secret.take(), '')
        self.assertEqual(self.backend.inputs, [])

    def test_cancelled_input_and_raw_exception_do_not_retain_secrets(self):
        event = Event()
        event.set()
        secret = SecretInput('synthetic_password')
        result = self.service.execute('input', 'IdleBot', secret=secret, input_type=2, cancelled=event)
        self.assertFalse(result.ok)
        self.assertEqual(secret.take(), '')
        secret = SecretInput('synthetic_password')
        with patch.object(self.backend, 'state', side_effect=ConnectionError('synthetic_password')):
            result = self.service.execute('input', 'IdleBot', secret=secret, input_type=2)
        self.assertNotIn('synthetic_password', repr(result))
        self.assertEqual(secret.take(), '')

    def test_disconnect_is_confirmed_and_other_accounts_are_untouched(self):
        before = deepcopy(self.backend.configs['SecondBot'])
        self.backend.configs['IdleBot']['GamesPlayedWhileIdle'] = [10]
        result = self.service.execute('stop', 'IdleBot')
        self.assertTrue(result.ok)
        self.assertFalse(result.snapshot.online)
        self.assertFalse(result.snapshot.running)
        self.assertFalse(result.snapshot.enabled)
        self.assertEqual(self.backend.configs['IdleBot']['GamesPlayedWhileIdle'], [])
        self.assertEqual(self.backend.configs['SecondBot'], before)
        self.assertFalse(self.service.execute('stop', 'SecondBot').ok)

    def test_paused_account_preserves_plan_and_can_stop_while_offline(self):
        now = datetime(2026, 10, 22, 10, tzinfo=ZoneInfo('Asia/Shanghai'))
        plan = BotPlan(schedules=[Schedule('09:00', '11:00', [10])], account_paused=True)
        config = Config(bots={'IdleBot': plan})
        restored = Config.from_dict(config.to_dict())
        self.assertEqual(restored, config)
        self.assertTrue(plan.enabled)
        self.assertEqual(occurrence(plan, now).games, ())
        self.backend.online['IdleBot'] = self.backend.running['IdleBot'] = False
        _, decisions, _, _ = coordinate(self.backend, Scheduler(self.backend), config, now=now)
        self.assertFalse(decisions['IdleBot'].error)
        self.assertEqual(self.backend.configs['IdleBot']['GamesPlayedWhileIdle'], [])

    def test_scan_is_bound_to_current_step_and_official_challenge(self):
        backend = self.backend
        self.assertFalse(self.service.execute('scan', 'IdleBot', include_qr=True).ok)
        backend.online['IdleBot'] = False
        backend.required['IdleBot'] = 8
        result = self.service.execute('scan', 'IdleBot', include_qr=True)
        url = backend.qr_challenges['IdleBot']
        self.assertEqual(result.qr_challenge, url)
        self.assertNotIn(url, repr(result))
        self.assertIsNone(self.service.execute('refresh', 'IdleBot').qr_challenge)
        self.service.execute('scan', 'IdleBot', include_qr=True)
        self.assertEqual(backend.inputs, [('IdleBot', 8)])
        for invalid in (url.replace('s.team', 's.team.example'), url + '?x=y', url.replace('https:', 'http:'), {}, None):
            backend.qr_challenges['IdleBot'] = invalid
            self.assertIsNone(steam_qr_challenge(backend.state('IdleBot')))

    def test_confirmed_input_can_continue_stopped_bot_once(self):
        self.backend.online['IdleBot'] = self.backend.running['IdleBot'] = False
        self.backend.required['IdleBot'] = 8
        state = self.backend.state('IdleBot')
        state['RequiredInput'] = 0
        with patch.object(self.backend, 'submit_input', return_value=state) as submit:
            result = self.service.execute('input', 'IdleBot', secret=SecretInput('N'), input_type=8)
        submit.assert_called_once_with('IdleBot', 8, 'N')
        self.assertTrue(result.ok)
        self.assertEqual(sum(path.endswith('/Start') for path, _ in self.backend.calls), 1)

    def test_input_and_lifecycle_transport_are_limited(self):
        for value in ({'Type': 6, 'Value': 'key'}, {'Type': 8, 'Value': 'yes'},
                      {'Type': 2, 'Value': 'X'*65}, {'Type': True, 'Value': 'X'},
                      {'Type': 1, 'Value': 'Name\nOther'}, {'Type': 5, 'Value': '密码'}):
            self.assertFalse(valid_input_payload(value))
            with self.assertRaises(ValueError):
                self.backend.request('/Api/Bot/IdleBot/Input', value)
        for path in ('/Api/Bot/ASF/Start', '/Api/Bot/SecondBot/Stop', '/Api/Bot/IdleBot/Delete'):
            with self.assertRaises(ValueError):
                self.backend.request(path, method='POST')
