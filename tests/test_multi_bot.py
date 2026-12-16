from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

from fake_asf import MemoryASF
from asf_controller.bot_control import coordinate, validate_live_config
from asf_controller.ipc import validate_bot_names
from asf_controller.models import BotPlan, Config, Schedule
from asf_controller.preferences import update_preferences, read_preferences
from asf_controller.scheduler import Scheduler
from asf_controller.storage import ConfigStore

NOW = datetime(2026, 10, 21, 10, tzinfo=ZoneInfo('Asia/Shanghai'))


class MultiBotTests(unittest.TestCase):
    def test_unconfirmed_game_identified_and_whole_plan_preserved(self):
        client = MemoryASF()
        plan = BotPlan(schedules=[Schedule('09:00', '11:00', [10, 20, 55])])
        config = Config(bots={'IdleBot': plan})
        _, decisions, _, _ = coordinate(client, Scheduler(client), config, now=NOW)
        self.assertIn('AppID 55', decisions['IdleBot'].error)
        self.assertEqual(decisions['IdleBot'].games, (10, 20, 55))
        self.assertEqual(client.configs['IdleBot']['GamesPlayedWhileIdle'], [])

    def test_legacy_roundtrip_and_archived_plan_are_preserved(self):
        legacy = {'version': 1, 'timezone': 'Asia/Shanghai', 'bots': {'IdleBot': {
            'enabled': True, 'schedules': [{'start': '09:00', 'end': '11:00', 'games': [10], 'id': 'legacy'}]}}}
        config = Config.from_dict(legacy)
        original = deepcopy(config.bots['IdleBot'])
        self.assertTrue(original.managed)
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory) / 'plans.json')
            config.bots['SecondBot'] = BotPlan(enabled=False)
            config.bots['IdleBot'].managed = False
            store.save(config)
            restored = store.load()
            self.assertEqual(restored.bots['IdleBot'].schedules, original.schedules)
            self.assertEqual(restored.bots['IdleBot'].enabled, original.enabled)
            self.assertFalse(restored.bots['IdleBot'].managed)
            restored.bots['IdleBot'].managed = True
            self.assertEqual(restored.bots['IdleBot'], original)
            self.assertNotIn('Steam', json.dumps(restored.to_dict()))

    def test_discovery_is_read_only_and_returns_only_names(self):
        client = MemoryASF()
        client.extra_discovery = {'ASF': {}, 'Bot,Other': {}, '../config': {}, '中文': {}}
        self.assertEqual(client.discover(), ['IdleBot', 'SecondBot', 'UntouchedBot'])
        self.assertEqual(client.writes, [])
        self.assertEqual(set(client.bots), {'IdleBot'})

    def test_routes_and_commands_cannot_select_multiple_or_unmanaged_bots(self):
        client = MemoryASF()
        for name in ('ASF', 'asf', 'A,B', 'regex/.*', '../X', 'A B', 'A\nB', '-A', 'A'*65):
            with self.assertRaises(ValueError):
                validate_bot_names([name])
        with self.assertRaises(ValueError):
            validate_bot_names(['IdleBot', 'idlebot'])
        for path, payload in (('/Api/Bot/SecondBot', None), ('/Api/Bot/ASF', {'BotConfig': {}}),
                ('/Api/Bot/IdleBot/Start', {}), ('/Api/Bot/IdleBot/Pause', {}),
                ('/Api/Command', {'Command': 'owns ASF regex/.*'}),
                ('/Api/Command', {'Command': 'owns IdleBot regex/.*\nstop ASF'}),
                ('https://example.invalid', None)):
            with self.assertRaises(ValueError):
                client.request(path, payload)
        self.assertEqual(client.calls, [])

    def test_schedule_library_persona_and_config_are_isolated(self):
        client = MemoryASF()
        engine = Scheduler(client)
        config = Config(bots={'IdleBot': BotPlan(schedules=[Schedule('09:00', '11:00', [10])]),
                             'SecondBot': BotPlan(schedules=[Schedule('09:00', '11:00', [30])])})
        untouched = deepcopy(client.configs['UntouchedBot'])
        bots, decisions, _, statuses = coordinate(client, engine, config, {'SecondBot': 7}, NOW)
        self.assertFalse(any(d.error for d in decisions.values()))
        self.assertEqual(bots['IdleBot'].games, (10,))
        self.assertEqual(bots['SecondBot'].games, (30,))
        self.assertEqual(statuses['SecondBot'], 7)
        self.assertEqual(client.configs['IdleBot']['OnlineStatus'], 1)
        self.assertEqual(client.configs['SecondBot']['PluginField'], {'keep': True})
        self.assertEqual(client.configs['SecondBot']['FarmingPreferences'], 17)
        self.assertEqual(client.configs['UntouchedBot'], untouched)
        self.assertNotIn('UntouchedBot', client.bots)
        with self.assertRaises(ValueError):
            client.set_games('SecondBot', (10,))
        self.assertNotIn('SYNTHETIC_PRIVATE_NICKNAME', repr(bots))

    def test_failure_does_not_prevent_other_bot_stop_and_error_is_private(self):
        client = MemoryASF()
        client.fail_queries.add('IdleBot')
        client.configs['SecondBot']['GamesPlayedWhileIdle'] = [30]
        config = Config(bots={'IdleBot': BotPlan(enabled=False), 'SecondBot': BotPlan(enabled=False)})
        _, decisions, _, _ = coordinate(client, Scheduler(client), config, now=NOW)
        self.assertTrue(decisions['IdleBot'].error)
        self.assertNotIn('SYNTHETIC_PRIVATE_ERROR', decisions['IdleBot'].error)
        self.assertFalse(decisions['SecondBot'].error)
        self.assertEqual(client.configs['SecondBot']['GamesPlayedWhileIdle'], [])
        self.assertTrue(client.paused['SecondBot'])

    def test_archived_bots_are_never_queried_or_written(self):
        client = MemoryASF()
        engine = Scheduler(client)
        config = Config(bots={'IdleBot': BotPlan(managed=False), 'SecondBot': BotPlan(enabled=False)})
        coordinate(client, engine, config, now=NOW)
        self.assertEqual(set(client.bots), {'SecondBot'})
        self.assertFalse(any('IdleBot' in path or 'IdleBot' in str(payload) for path, payload in client.calls))
        coordinate(client, engine, Config(), now=NOW)
        self.assertEqual(client.bots, {})
        self.assertEqual(engine.decisions, {})

    def test_account_change_invalidates_previously_confirmed_library(self):
        client = MemoryASF()
        client.refresh()
        client.identities['IdleBot'] = '76561198000000099'
        client.libraries['IdleBot'] = {}
        client.refresh()
        self.assertFalse(client.library_loaded)
        self.assertEqual(client.bots['IdleBot'].library, [])
        with self.assertRaises(ValueError):
            client.set_games('IdleBot', (10,))
        client.set_games('IdleBot', ())

    def test_unconfirmed_stop_is_not_acknowledged(self):
        client = MemoryASF()
        client.configs['SecondBot']['GamesPlayedWhileIdle'] = [30]
        client.fail_saves.add('SecondBot')
        config = Config(bots={'SecondBot': BotPlan(enabled=False)})
        bots, decisions, _, _ = coordinate(client, Scheduler(client), config, now=NOW)
        self.assertTrue(decisions['SecondBot'].error)
        self.assertEqual(bots['SecondBot'].games, (30,))

    def test_preferences_merge_preserves_existing_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            original = {'asf_executable': '/synthetic/ArchiSteamFarm', 'steam_feedback_enabled': True, 'other': 42}
            update_preferences(original, path)
            update_preferences({'steam_feedback_by_bot': {'SecondBot': False}}, path)
            saved = read_preferences(path)
            self.assertEqual(saved, dict(original, steam_feedback_by_bot={'SecondBot': False}))

    def test_demo_is_not_adopted_but_explicit_live_names_are_allowed(self):
        from asf_controller.mock import demo_config
        config = demo_config()
        with self.assertRaises(ValueError):
            validate_live_config(config)
        config.mode = None
        with self.assertRaises(ValueError):
            validate_live_config(config)
        config.mode = 'live'
        validate_live_config(config)
        self.assertEqual(Config.from_dict(config.to_dict()).mode, 'live')
        validate_live_config(Config(bots={'IdleBot': BotPlan()}))

    def test_persona_failure_does_not_block_stop(self):
        client = MemoryASF()
        client.configs['IdleBot']['GamesPlayedWhileIdle'] = [10]
        with patch.object(client, 'set_persona', side_effect=ConnectionError('SYNTHETIC_PRIVATE_ERROR')):
            _, decisions, _, _ = coordinate(client, Scheduler(client),
                Config(bots={'IdleBot': BotPlan(enabled=False)}), {'IdleBot': 7}, NOW)
        self.assertEqual(client.configs['IdleBot']['GamesPlayedWhileIdle'], [])
        self.assertTrue(client.paused['IdleBot'])
        self.assertTrue(decisions['IdleBot'].error)
        self.assertNotIn('SYNTHETIC_PRIVATE_ERROR', decisions['IdleBot'].error)

    def test_transport_bounds_response_without_including_server_content(self):
        client = MemoryASF()
        with patch.object(client, 'open', return_value=BytesIO(b'X' * (8 * 1024 * 1024 + 1))):
            with self.assertRaises(ConnectionError):
                client.discover()
