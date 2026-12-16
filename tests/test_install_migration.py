from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PySide6.QtCore import QLockFile

from asf_controller.models import Config, BotPlan, Schedule
from asf_controller.mock import demo_config
from asf_controller.storage import ConfigStore
from tools.install_mac import migrate_real_plan, migrate_data_directory, replace_installation, verify_bundle
from asf_controller.app_paths import data_dir


class InstallMigrationTests(unittest.TestCase):
    def test_migration_keeps_multi_bot_archives_and_maintenance(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / 'source.json', Path(directory) / 'target.json'
            config = Config(mode='live', bots={'IdleBot': BotPlan(schedules=[Schedule('09:00', '11:00', [10])]),
                'SecondBot': BotPlan(enabled=False, account_paused=True), 'ArchiveBot': BotPlan(managed=False)})
            ConfigStore(source).save(config)
            original_bytes = source.read_bytes()
            self.assertTrue(migrate_real_plan(source, target))
            self.assertEqual(ConfigStore(target).load(), config)
            self.assertEqual(source.read_bytes(), original_bytes)

    def test_existing_plan_is_not_touched_even_if_source_is_invalid(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / 'source.json', Path(directory) / 'target.json'
            source.write_text('invalid json')
            target.write_text('existing private plan')
            self.assertFalse(migrate_real_plan(source, target))
            self.assertEqual(target.read_text(), 'existing private plan')

    def test_demo_and_corrupt_source_never_create_target(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / 'source.json', Path(directory) / 'target.json'
            ConfigStore(source).save(demo_config())
            with self.assertRaises(ValueError):
                migrate_real_plan(source, target)
            self.assertFalse(target.exists())
            source.write_text('invalid json')
            with self.assertRaises(ValueError):
                migrate_real_plan(source, target)
            self.assertFalse(target.exists())

    def test_rename_keeps_lock_settings_and_plans(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {}, clear=True), \
                patch("pathlib.Path.home", return_value=Path(directory)):
            legacy = Path(directory) / 'Library/Application Support/游时'
            legacy.mkdir(parents=True)
            (legacy / 'settings.json').write_bytes(b'{"keep":true}')
            (legacy / 'schedules-idlebot.json').write_bytes(b'original')
            lock = QLockFile(str(legacy / 'idlebot-control.lock'))
            self.assertTrue(lock.tryLock(0))
            self.assertEqual(data_dir(), legacy)
            new = migrate_data_directory(legacy)
            try:
                self.assertEqual(data_dir(), new)
                self.assertTrue(legacy.samefile(new))
                self.assertFalse(QLockFile(str(new / 'idlebot-control.lock')).tryLock(0))
                self.assertEqual((new / 'settings.json').read_bytes(), b'{"keep":true}')
                self.assertEqual((new / 'schedules-idlebot.json').read_bytes(), b'original')
            finally:
                lock.unlock()
            self.assertFalse((new / 'idlebot-control.lock').exists())

    def test_conflicting_data_is_not_merged(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {}, clear=True), \
                patch("pathlib.Path.home", return_value=Path(directory)):
            root = Path(directory) / 'Library/Application Support'
            for name in ('游时', 'ASFManager'):
                (root / name).mkdir(parents=True)
            with self.assertRaises(RuntimeError):
                data_dir()
            with self.assertRaises(RuntimeError):
                migrate_data_directory(root / '游时')

    def test_failed_registration_rolls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy, staged = root / "游时.app", root / 'staged.app'
            legacy.mkdir()
            staged.mkdir()
            target = root / "ASFManager.app"
            with patch("tools.install_mac.subprocess.run", side_effect=OSError("failed")):
                with self.assertRaises(OSError):
                    replace_installation(staged, target, [legacy], root)
            self.assertTrue(legacy.exists() and staged.exists())
            self.assertFalse(target.exists())

    def test_reject_unrelated_bundle(self):
        import plistlib
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ASFManager.app"
            (path / 'Contents').mkdir(parents=True)
            (path / 'Contents/Info.plist').write_bytes(plistlib.dumps({
                "CFBundleExecutable": "ASFManager", "CFBundleIdentifier": "other.app"}))
            with self.assertRaises(RuntimeError):
                verify_bundle(path, "local.asfmanager")
