from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from asf_controller.asf_process import ASFLauncher
from asf_controller.preferences import read_preferences, update_preferences
from tools import install_mac
from test_asf_runtime import package


class AdoptTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.enterContext(patch.object(install_mac, "data_override", return_value=None))
        self.enterContext(patch.object(ASFLauncher, "reachable", return_value=False))
        self.enterContext(patch("asf_controller.asf_process.supported", return_value=True))
        self.enterContext(patch.object(install_mac.subprocess, "run", return_value=SimpleNamespace(returncode=1)))
        release, raw = package()
        self.enterContext(patch.object(install_mac, "PINNED", release))
        self.archive = home / "archive.zip"
        self.archive.write_bytes(raw)
        self.private = home / "private"
        self.source = home / "ASF-osx-arm64"
        self.config = self.source / "config"
        self.config.mkdir(parents=True)
        self.original = self.config.stat().st_ino
        (self.config / "sentinel").write_text("synthetic")
        (self.source / "ArchiSteamFarm").touch(mode=0o700)
        self.settings = self.private / "settings.json"
        update_preferences({"other": 42}, self.settings)

    def test_reuses_directory_and_preserves_preferences(self):
        (self.config / "ASF.json").write_text("{}")
        install_mac.adopt_asf(self.private, self.archive)
        launcher = ASFLauncher(self.settings)
        self.assertTrue(launcher.internal)
        self.assertFalse(self.source.exists())
        self.assertEqual(read_preferences(self.settings)["other"], 42)
        new = launcher.runtime.data / "config"
        self.assertEqual(new.stat().st_ino, self.original)
        self.assertEqual((new / "ASF.json").read_text(), "{}")
        self.assertTrue((new / "sentinel").exists())
        self.assertTrue(launcher.runtime.prepare().is_file())
        self.assertFalse(any((self.private / "backups").rglob("sentinel")))

    def test_preference_failure_restores_original_directory(self):
        with patch.object(ASFLauncher, "select_internal", side_effect=OSError), self.assertRaises(OSError):
            install_mac.adopt_asf(self.private, self.archive)
        self.assertEqual(self.config.stat().st_ino, self.original)
        self.assertEqual(list(self.config.iterdir()), [self.config / "sentinel"])
        self.assertFalse((self.private / "asf-runtime").exists())
        self.assertEqual(read_preferences(self.settings), {"other": 42})

    def test_busy_or_conflicting_data_refused(self):
        with patch.object(ASFLauncher, "reachable", return_value=True), self.assertRaises(RuntimeError):
            install_mac.adopt_asf(self.private, self.archive)
        (self.private / "asf-runtime").mkdir()
        with self.assertRaises(RuntimeError):
            install_mac.adopt_asf(self.private, self.archive)
        self.assertEqual(self.config.stat().st_ino, self.original)
