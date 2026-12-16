"""仅启动用户本机 ASF 可执行文件；复用现有 IPC，不结束其他 Bot。"""
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.parse import urlsplit

from .app_paths import data_dir
from .asf_runtime import ASFRuntime, ASFUpdateError, supported
from .preferences import read_preferences, update_preferences


class ASFStarting(ConnectionError):
    pass


class ASFLaunchError(ConnectionError):
    """Only fixed, user-facing launcher failures."""


class ASFLauncher:
    def __init__(self, settings_path=None):
        self.settings_path = Path(settings_path) if settings_path else data_dir() / "settings.json"
        self.runtime = ASFRuntime(self.settings_path.parent / "asf-runtime")
        self.executable = Path.home() / "ASF-osx-arm64/ArchiSteamFarm"
        self.child = None
        settings = read_preferences(self.settings_path)
        if settings.get("asf_executable"):
            self.executable = Path(settings["asf_executable"]).expanduser()
        self.internal = settings.get("asf_internal") is True
        if "asf_internal" not in settings and not settings.get("asf_executable") and not self.executable.exists():
            self.internal = supported() and bool(self.runtime.available)

    def select_internal(self):
        if not supported() or not self.runtime.available:
            raise ValueError("请先安装 Apple Silicon 版 ASF。")
        update_preferences({"asf_internal": True}, self.settings_path)
        self.internal = True
        self.retry()

    @staticmethod
    def reachable():
        try:
            with socket.create_connection(("127.0.0.1", 1242), timeout=0.5):
                return True
        except OSError:
            return False

    def save_path(self, value):
        path = Path(value).expanduser().resolve()
        self.validate(path)
        if path.is_relative_to(self.runtime.root.resolve()):
            raise ValueError("请通过“使用内置 ASF”选择内置版本，以保留独立的账号目录。")
        update_preferences({"asf_executable": str(path), "asf_internal": False}, self.settings_path)
        self.executable = path
        self.internal = False

    @staticmethod
    def validate(path):
        if not path.is_absolute() or path.name != "ArchiSteamFarm" or not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError("请选择可执行的本机 ArchiSteamFarm 文件")

    def ensure_running(self):
        if self.reachable():
            return
        if self.child is not None and self.child.poll() is None:
            raise ASFStarting("ASF 正在启动，等待本机 IPC 就绪")
        if self.child is not None:
            raise ASFLaunchError("本机 ASF 已退出，请点击“启动或重连 ASF”")
        if self.internal:
            if not supported():
                raise ASFLaunchError("内置 ASF 仅支持 Apple Silicon Mac。")
            try:
                executable = self.runtime.prepare()
            except ASFUpdateError as error:
                raise ASFLaunchError(str(error)) from None
            working = self.runtime.data
            command = [str(executable), "--path", str(working)]
        else:
            executable = self.executable
            working = executable.parent
            command = [str(executable)]
        self.validate(executable)
        self.validate_ipc(working / 'config/IPC.config')
        # Do not inherit application/API-key environment into ASF. Logs remain in
        # ASF's own local log folder, never streamed into diagnostics or uploaded.
        environment = {key: value for key, value in os.environ.items()
                       if key in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "USER", "LOGNAME")}
        self.child = subprocess.Popen(command, cwd=working,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, env=environment)
        raise ASFStarting("ASF 已启动，等待本机 IPC 就绪")

    def reconnect(self, cancelled, timeout=15):
        """Explicit user retry, in the serial worker. Reuse a live/pending child."""
        self.retry()
        deadline = time.monotonic() + timeout
        while not cancelled.is_set():
            try:
                self.ensure_running()
                return
            except ASFStarting:
                if time.monotonic() >= deadline:
                    raise ASFLaunchError('本机 ASF 启动超时，请检查连接设置中的启动路径和 IPC 端口')
                cancelled.wait(0.25)
            except ValueError:
                raise ASFLaunchError('ASF 启动配置无效，请在连接设置中检查可执行文件及本机 IPC 地址') from None
            except OSError as error:
                if isinstance(error, ASFLaunchError):
                    raise
                raise ASFLaunchError('无法启动本机 ASF，请在连接设置中检查文件和执行权限') from None
        raise ASFLaunchError('已取消连接')

    @staticmethod
    def validate_ipc(path):
        if not path.exists():
            return  # ASF's default is localhost:1242.
        config = json.loads(path.read_text(encoding="utf-8"))
        endpoints = config.get("Kestrel", {}).get("Endpoints", {})
        urls = [value.get("Url", "") for value in endpoints.values()]
        for key in ("Urls", "urls"):
            if key in config:
                urls.extend(config[key].split(';'))
        ready = not urls
        for value in urls:
            url = urlsplit(value)
            if url.scheme not in ("http", "https") or url.hostname not in ("127.0.0.1", "::1", "localhost"):
                raise ValueError("ASF IPC 配置包含非本机监听地址，已拒绝启动；请改为 127.0.0.1:1242")
            ready = ready or (url.scheme == "http" and url.port == 1242)
        if not ready:
            raise ValueError("ASF IPC 需要提供本机 HTTP 1242 端口")

    def retry(self):
        if self.child is not None and self.child.poll() is not None:
            self.child = None
