"""Synthetic archives and fake HTTPS only. No local ASF or network required."""
from contextlib import nullcontext
import hashlib
import io
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile, ZipInfo

from asf_controller import asf_runtime as runtime
from asf_controller.asf_process import ASFLauncher, ASFStarting
from asf_controller.preferences import read_preferences


def package(version="7.0.0.9", extra=None, executable=runtime.ARM64_HEADER):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("ArchiSteamFarm", executable)
        archive.writestr("config/default.json", "ignored")
        archive.writestr("LICENSE.txt", "license")
        if extra:
            archive.writestr(extra, "unexpected")
    raw = data.getvalue()
    return runtime.Release(version, len(raw), hashlib.sha256(raw).hexdigest()), raw


def metadata(release):
    return dict(tag_name=release.version, draft=False, prerelease=False, assets=[dict(
        name=runtime.ASSET, state="uploaded", size=release.size, digest="sha256:" + release.sha256,
        browser_download_url="https://github.com" + release.path)])


class UpdateTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.manager = runtime.ASFRuntime(self.root / "runtime")
        self.release, self.raw = package()
        self.archive = self.root / runtime.ASSET
        self.archive.write_bytes(self.raw)
        self.enterContext(patch("asf_controller.asf_process.supported", return_value=True))
        self.enterContext(patch.object(runtime, "BUNDLE", self.archive))
        self.enterContext(patch.object(runtime, "PINNED", self.release))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))

    def install(self, release, raw, cancel=None):
        with patch.object(runtime, "_asset", return_value=nullcontext(io.BytesIO(raw))):
            self.manager.install(release, None, cancel)

    def test_only_official_stable_asset_with_sha256(self):
        info = metadata(self.release)
        with patch.object(runtime, "_get", return_value=nullcontext(Mock(status=200,
                   read=Mock(return_value=json.dumps(info).encode())))) as get:
            self.assertEqual(runtime.check_latest(), self.release)
            get.assert_called_once_with("api.github.com", "/repos/JustArchiNET/ArchiSteamFarm/releases/latest")
        for change in (dict(prerelease=True), dict(draft=True), dict(tag_name="../evil"), dict(assets=[])):
            with self.assertRaises(runtime.ASFUpdateError):
                runtime.parse_release(info | change)
        for change in (dict(name="ASF-osx-x64.zip"), dict(size=True), dict(size=runtime.MAX_DOWNLOAD + 1),
                       dict(digest=None), dict(digest="sha256:123"), dict(browser_download_url="https://evil.invalid")):
            with self.assertRaises(runtime.ASFUpdateError):
                runtime.parse_release(info | {"assets": [info["assets"][0] | change]})

    def test_only_one_trusted_delivery_hop(self):
        cdn = "release-assets.githubusercontent.com"
        path = "/github-production-release-asset/123/abc?opaque=1"
        for url in ("http://" + cdn + path, "https://evil.invalid" + path,
                    "https://" + cdn + "@evil.invalid" + path, "https://" + cdn + "/other"):
            response = Mock(status=302, getheader=Mock(return_value=url))
            with patch.object(runtime, "_get", return_value=nullcontext(response)) as get:
                with self.assertRaises(runtime.ASFUpdateError):
                    with runtime._asset(self.release):
                        self.fail("unexpected redirect")
                self.assertEqual(get.call_count, 1)
        response = Mock(status=302, getheader=Mock(return_value="https://" + cdn + path))
        with patch.object(runtime, "_get", side_effect=[nullcontext(response), nullcontext(response)]) as get:
            with self.assertRaises(runtime.ASFUpdateError):
                with runtime._asset(self.release):
                    self.fail("second redirect")
            self.assertEqual(get.call_args.args, (cdn, path))

    def test_offline_then_upgrade_keeps_data_and_old_executable(self):
        first = self.manager.prepare()
        self.assertTrue(first.stat().st_mode & stat.S_IXUSR)
        self.assertFalse((first.parent / "config").exists())
        config = self.manager.data / "config"
        self.assertEqual(json.loads((config / "ASF.json").read_text())["UpdateChannel"], 0)
        ASFLauncher.validate_ipc(config / "IPC.config")
        sentinel = config / "keep.txt"
        sentinel.write_text("unchanged")
        new, raw = package("7.0.0.10")
        self.install(new, raw)
        second = self.manager.prepare()
        self.assertEqual(second.parent.name, new.version)
        self.assertTrue(first.exists())
        self.assertEqual(sentinel.read_text(), "unchanged")
        with self.assertRaises(runtime.ASFUpdateError):
            self.install(self.release, self.raw)
        self.assertEqual(self.manager.prepare(), second)

    def test_cancel_short_oversized_and_bad_digest_leave_old_version(self):
        old = self.manager.prepare()
        release, raw = package("7.0.0.10")
        for invalid in (raw[:-1], raw + b"!", b"x" + raw[1:]):
            with self.assertRaises(runtime.ASFUpdateError):
                self.install(release, invalid)
        cancel = Event()
        cancel.set()
        with self.assertRaises(runtime.ASFUpdateError):
            self.install(release, raw, cancel)
        self.assertEqual(self.manager.prepare(), old)
        self.assertEqual(list(self.manager.versions.iterdir()), [old.parent])
        self.assertEqual(set(self.manager.root.iterdir()), {self.manager.versions, self.manager.data})

    def test_reject_illegal_paths_links_wrong_architecture_and_excessive_size(self):
        link = ZipInfo("link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for extra in (link, "../escape", "/absolute", "www/../../escape", "x\\bad", "a:b"):
            with self.assertRaises(runtime.ASFUpdateError):
                self.install(*package(extra=extra))
        with self.assertRaises(runtime.ASFUpdateError):
            self.install(*package(executable=b"wrong"))
        with patch.object(runtime, "MAX_EXPANDED", 1), self.assertRaises(runtime.ASFUpdateError):
            self.install(self.release, self.raw)
        self.assertEqual(self.manager.installed, "")

    def test_bad_offline_package_fails_closed(self):
        self.archive.write_bytes(b"different")
        with self.assertRaises(runtime.ASFUpdateError):
            self.manager.prepare()
        self.assertFalse(self.manager.data.exists())

    def test_external_preference_preserved_and_internal_launch_uses_private_path(self):
        settings = self.root / "settings.json"
        external = self.root / "ArchiSteamFarm"
        external.touch(mode=0o700)
        settings.write_text(json.dumps({"asf_executable": str(external), "other": 7}))
        launcher = ASFLauncher(settings)
        self.assertFalse(launcher.internal)
        launcher.select_internal()
        launcher = ASFLauncher(settings)
        self.assertTrue(launcher.internal)
        with patch.object(launcher, "reachable", return_value=False), patch("subprocess.Popen") as start:
            with self.assertRaises(ASFStarting):
                launcher.ensure_running()
            path = launcher.runtime.prepare()
            self.assertEqual(start.call_args.args[0], [str(path), "--path", str(launcher.runtime.data)])
            self.assertEqual(start.call_args.kwargs["cwd"], launcher.runtime.data)
        self.assertEqual(read_preferences(settings)["asf_executable"], str(external))
        with self.assertRaises(ValueError):
            launcher.save_path(path)
        launcher.save_path(external)
        self.assertFalse(ASFLauncher(settings).internal)
        self.assertEqual(read_preferences(settings)["other"], 7)

    def test_fresh_mac_defaults_to_bundle_and_existing_ipc_skips_extraction(self):
        with patch.object(Path, "home", return_value=self.root):
            launcher = ASFLauncher(self.root / "settings.json")
            self.assertTrue(launcher.internal)
            with patch.object(launcher, "reachable", return_value=True), patch("subprocess.Popen") as start:
                launcher.ensure_running()
                start.assert_not_called()
                self.assertFalse(launcher.runtime.root.exists())
            launcher.executable.parent.mkdir()
            launcher.executable.touch()
            self.assertFalse(ASFLauncher(launcher.settings_path).internal)

    def test_cold_reconnect_after_previous_child_exits_uses_new_version(self):
        launcher = ASFLauncher(self.root / "settings.json")
        launcher.internal = True
        launcher.child = Mock()
        launcher.child.poll.return_value = 0
        first = launcher.runtime.prepare()
        release, raw = package("7.0.0.10")
        with patch.object(runtime, "_asset", return_value=nullcontext(io.BytesIO(raw))):
            launcher.runtime.install(release, None, None)
        with patch.object(launcher, "reachable", side_effect=[False, True]), patch("subprocess.Popen") as start:
            launcher.reconnect(Event())
            start.assert_called_once()
            self.assertEqual(Path(start.call_args.args[0][0]).parent.name, release.version)
            self.assertTrue(first.exists())


if __name__ == "__main__":
    unittest.main()
