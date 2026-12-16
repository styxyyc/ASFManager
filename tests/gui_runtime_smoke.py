"""Update controls and native bridge with a synthetic package. No ASF or network."""
from contextlib import nullcontext
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from asf_controller import asf_runtime, live_ui, mac_ui, theme
from asf_controller.models import Config
from asf_controller.preferences import read_preferences, update_preferences
from asf_controller.storage import ConfigStore
from fake_asf import MemoryASF
from test_asf_runtime import package


def wait_until(ready):
    deadline = monotonic() + 5
    while not ready():
        assert monotonic() < deadline
        QTest.qWait(20)


def send(action):
    mac_ui.perform(window, dict(action=action, value="", bot=window.selected_name()))


app = QApplication([])
theme.apply_theme(app)
release, raw = package()
with TemporaryDirectory() as directory, patch.dict(os.environ, ASFMANAGER_DATA_DIR=directory), \
        patch.object(live_ui, "LocalASF", MemoryASF), patch.object(asf_runtime, "BUNDLE", None), \
        patch("asf_controller.asf_process.supported", return_value=True), \
        patch("asf_controller.runtime_ui.supported", return_value=True), \
        patch("socket.socket.connect", side_effect=AssertionError("network forbidden")), \
        patch("subprocess.Popen") as spawn:
    update_preferences({"game_media_enabled": False, "asf_executable": "/synthetic/ArchiSteamFarm"})
    store = ConfigStore(Path(directory) / "live.json")
    store.save(Config(mode="live"))
    window = live_ui.LiveWindow(store.load(), store)
    window.show()
    window.show_page(2)
    panel = window.runtime_panel
    wait_until(lambda: not window.busy)
    assert "checkASF" in mac_ui.snapshot(window)["asf"]["allowed"]
    assert not panel.controls["installASF"].isEnabled()
    with patch("asf_controller.runtime_ui.check_latest", return_value=release) as check:
        send("checkASF")
        send("checkASF")
        wait_until(lambda: not panel.job)
        check.assert_called_once()
        assert release.version in panel.status.text()
        assert panel.controls["installASF"].isEnabled()
        with patch.object(asf_runtime, "_asset", return_value=nullcontext(BytesIO(raw[:-1]))):
            send("installASF")
            wait_until(lambda: not panel.job)
            assert "SHA-256" in panel.status.text() and not window.launcher.runtime.installed
        with patch.object(asf_runtime, "_asset", return_value=nullcontext(BytesIO(raw))):
            send("installASF")
            wait_until(lambda: not panel.job)
        assert window.launcher.runtime.installed == release.version
        assert not window.launcher.internal and "useASF" in mac_ui.snapshot(window)["asf"]["allowed"]
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            send("useASF")
        assert window.launcher.internal and read_preferences()["asf_executable"] == "/synthetic/ArchiSteamFarm"
        send("checkASF")
        wait_until(lambda: not panel.job)
        assert "无需更新" in panel.status.text() and not panel.controls["installASF"].isEnabled()
    gate = Event()
    def pending_download(release, progress, cancel):
        progress(50)
        gate.set()
        assert cancel.wait(4)
        raise asf_runtime.ASFUpdateError("已取消安装。")
    with patch("asf_controller.runtime_ui.check_latest", return_value=package("7.0.0.10")[0]), \
            patch.object(window.launcher.runtime, "install", side_effect=pending_download):
        send("checkASF")
        wait_until(lambda: not panel.job)
        send("installASF")
        wait_until(lambda: gate.is_set() and "50%" in panel.status.text())
        window.check()
        wait_until(lambda: not window.busy)
        assert "cancelASF" in mac_ui.snapshot(window)["asf"]["allowed"]
        send("cancelASF")
        wait_until(lambda: not panel.job)
        assert "已取消" in panel.status.text()
        gate.clear()
        send("installASF")
        wait_until(gate.is_set)
        window.close()
        wait_until(lambda: window.closed_cleanly and panel.job.done())
        assert panel.cancelled.is_set()
    spawn.assert_not_called()
print("Runtime GUI smoke passed: check, retry, install, select, cancel, shutdown")
