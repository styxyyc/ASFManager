from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

from asf_controller.game_media import GameMediaCache, official_url
from asf_controller.models import Config, BotPlan, Schedule
from asf_controller.scheduler import occurrence
from asf_controller.preferences import read_preferences, update_preferences


class GalleryDataTests(unittest.TestCase):
    def test_display_game_runs_all_games_with_display_first(self):
        schedule = Schedule('09:00', '11:00', [30, 10, 20], display_game=20)
        config = Config(bots={'IdleBot': BotPlan(schedules=[schedule])})
        config.validate()
        restored = Config.from_dict(config.to_dict())
        when = datetime(2026, 10, 21, 10, tzinfo=ZoneInfo('Asia/Shanghai'))
        self.assertEqual(occurrence(restored.bots['IdleBot'], when).games, (20, 10, 30))
        self.assertEqual(occurrence(restored.bots['IdleBot'], when.replace(hour=11)).games, ())

    def test_old_schedule_remains_multigame_and_invalid_display_is_rejected(self):
        config = Config.from_dict({'version': 1, 'timezone': 'Asia/Shanghai', 'bots': {
            'IdleBot': {'enabled': True, 'schedules': [{'id': 'old', 'start': '09:00', 'end': '11:00', 'games': [10, 20], 'enabled': True}]}}})
        when = datetime(2026, 10, 21, 10, tzinfo=ZoneInfo('Asia/Shanghai'))
        self.assertEqual(occurrence(config.bots['IdleBot'], when).games, (10, 20))
        config.bots['IdleBot'].schedules[0].display_game = 30
        with self.assertRaises(ValueError):
            config.validate()

    def test_preferences_preserve_asf_path_and_existing_options(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            update_preferences({'asf_executable': '/local/ArchiSteamFarm', 'steam_feedback_enabled': False}, path)
            update_preferences({'game_media_enabled': True}, path)
            self.assertEqual(read_preferences(path)['asf_executable'], '/local/ArchiSteamFarm')
            self.assertFalse(read_preferences(path)['steam_feedback_enabled'])

    def test_media_is_cached_and_external_image_urls_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = GameMediaCache(directory)
            calls = []
            def fetch(url, image=False):
                calls.append(url)
                if image:
                    return b'\xff\xd8\xff' + b'dummy-test-image'
                return json.dumps({'10': {'success': True, 'data': {'name': '本地化游戏名称',
                    'header_image': 'https://example.com/tracker.jpg', 'capsule_image': 'https://example.com/icon.jpg'}}}).encode()
            cache.fetch = fetch
            result = cache.load(10, 'Old name')
            self.assertEqual(result.name, '本地化游戏名称')
            self.assertTrue(result.cover and result.icon)
            self.assertTrue(all(official_url(url) for url in calls))
            count = len(calls)
            self.assertEqual(cache.load(10).name, result.name)
            self.assertEqual(len(calls), count)
            self.assertEqual(set(json.loads((Path(directory)/'10/info.json').read_text())), {'name','fetched_at'})

    def test_missing_media_and_corrupt_cache_are_safe(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = GameMediaCache(directory)
            target = Path(directory)/'10'
            target.mkdir()
            (target/'info.json').write_text('[]')
            self.assertEqual(cache.cached(10).name, '')
            def fail(*args, **kwargs):
                raise TimeoutError()
            cache.fetch = fail
            result = cache.load(10, 'Kept name')
            self.assertEqual(result.name, 'Kept name')
            self.assertEqual(result.cover, '')
            self.assertTrue(result.error)
            with self.assertRaises(ValueError):
                cache.load('../private')

    def test_only_https_official_asset_hosts_are_allowed(self):
        for url in ('http://shared.fastly.steamstatic.com/a.jpg', 'https://steamstatic.com.evil.test/a',
                    'https://user:secret@store.steampowered.com/a', 'file:///tmp/x', 'https://example.com/a'):
            self.assertFalse(official_url(url))
        self.assertTrue(official_url('https://shared.fastly.steamstatic.com/a.jpg'))


if __name__ == '__main__':
    unittest.main()
