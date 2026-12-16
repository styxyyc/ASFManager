from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch, Mock
from threading import Event

from asf_controller.asf_process import ASFLauncher, ASFStarting, ASFLaunchError


class ASFProcessTests(unittest.TestCase):
    def test_display_preferences_without_asf_path_use_default_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'settings.json'
            path.write_text('{"steam_feedback_enabled":false}')
            self.assertEqual(ASFLauncher(path).executable, Path.home()/'ASF-osx-arm64/ArchiSteamFarm')
    def test_existing_asf_is_reused_without_launch(self):
        launcher = ASFLauncher('/tmp/nonexistent-asfmanager-settings.json')
        with patch.object(launcher, 'reachable', return_value=True), patch('asf_controller.asf_process.subprocess.Popen') as spawn:
            launcher.ensure_running()
        spawn.assert_not_called()

    def test_cold_start_uses_exec_directory_and_does_not_pass_api_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / 'ArchiSteamFarm'
            executable.write_text('#!/bin/sh\nexit 0\n')
            executable.chmod(0o700)
            executable = executable.resolve()
            launcher = ASFLauncher(Path(directory) / 'settings.json')
            launcher.save_path(str(executable))
            self.assertEqual(ASFLauncher(launcher.settings_path).executable, executable)
            child = Mock()
            child.poll.return_value = None
            with patch.object(launcher, 'reachable', return_value=False), patch('asf_controller.asf_process.subprocess.Popen', return_value=child) as spawn, patch.dict(os.environ, {'ASF_CONTROLLER_STEAM_API_KEY': 'private-key'}):
                with self.assertRaises(ASFStarting):
                    launcher.ensure_running()
                with self.assertRaises(ASFStarting):
                    launcher.ensure_running()
                spawn.assert_called_once()
                self.assertEqual(spawn.call_args.args[0], [str(executable)])
                self.assertEqual(spawn.call_args.kwargs['cwd'], executable.parent)
                self.assertNotIn('ASF_CONTROLLER_STEAM_API_KEY', spawn.call_args.kwargs['env'])

    def test_failed_start_requires_explicit_retry(self):
        launcher = ASFLauncher('/tmp/nonexistent-asfmanager-settings.json')
        launcher.child = Mock()
        launcher.child.poll.return_value = 1
        with patch.object(launcher, 'reachable', return_value=False):
            with self.assertRaises(ConnectionError):
                launcher.ensure_running()
        launcher.retry()
        self.assertIsNone(launcher.child)

    def test_reconnect_clears_exited_child_and_waits_for_ipc(self):
        launcher = ASFLauncher('/tmp/nonexistent-asfmanager-settings.json')
        launcher.child = Mock()
        launcher.child.poll.return_value = 1
        event = Mock()
        event.is_set.return_value = False
        with patch.object(launcher, 'ensure_running', side_effect=[ASFStarting(), None]) as ensure:
            launcher.reconnect(event)
        self.assertIsNone(launcher.child)
        self.assertEqual(ensure.call_count, 2)
        event.wait.assert_called_once()
        with patch.object(launcher, 'ensure_running', side_effect=ASFStarting):
            with self.assertRaisesRegex(ASFLaunchError, '启动超时'):
                launcher.reconnect(Event(), timeout=0)

    def test_invalid_path_never_launches_or_saves(self):
        with tempfile.TemporaryDirectory() as directory:
            launcher = ASFLauncher(Path(directory) / 'settings.json')
            with self.assertRaises(ValueError):
                launcher.save_path('/bin/sh')
            self.assertFalse(launcher.settings_path.exists())

    def test_external_ipc_binding_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'IPC.config'
            for address in ('http://0.0.0.0:1242', 'http://*:1242', 'http://example.com:1242'):
                path.write_text(json.dumps({'Kestrel': {'Endpoints': {'HTTP': {'Url': address}}}}))
                with self.assertRaises(ValueError):
                    ASFLauncher.validate_ipc(path)
            path.write_text(json.dumps({'Kestrel': {'Endpoints': {'HTTP': {'Url': 'http://127.0.0.1:1242'}}}}))
            ASFLauncher.validate_ipc(path)


if __name__ == '__main__':
    unittest.main()
