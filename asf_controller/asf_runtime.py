"""Pinned offline ASF and opt-in updates from the official macOS ARM64 release feed."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
from pathlib import Path
import platform
import re
import shutil
import stat
import sys
import tempfile
from threading import Lock
import time
from urllib.parse import urlsplit
from zipfile import ZipFile, BadZipFile

REPO = "JustArchiNET/ArchiSteamFarm"
ASSET = "ASF-osx-arm64.zip"
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){3}")
MAX_DOWNLOAD = 100 * 1024**2
MAX_EXPANDED = 400 * 1024**2
ARM64_HEADER = bytes.fromhex("cffaedfe0c000001")
BUNDLE = Path(sys._MEIPASS) / "asf" / ASSET if getattr(sys, "frozen", False) else None


class ASFUpdateError(Exception):
    """Only fixed, displayable errors. Never forward network exceptions to the UI."""


def version_key(version):
    return tuple(map(int, version.split("."))) if version else ()


@dataclass(frozen=True)
class Release:
    version: str
    size: int
    sha256: str

    def __post_init__(self):
        if (not isinstance(self.version, str) or not VERSION.fullmatch(self.version)
                or type(self.size) is not int or not 0 < self.size <= MAX_DOWNLOAD
                or not isinstance(self.sha256, str) or not re.fullmatch("[a-f0-9]{64}", self.sha256)):
            raise ASFUpdateError("官方版本信息或 SHA-256 无效。")

    @property
    def path(self):
        return f"/{REPO}/releases/download/{self.version}/{ASSET}"


# Original unmodified archive, including LICENSE.txt. Pin separately from the online feed.
PINNED = Release("7.0.0.12", 19222454, "5a5806b68a832b78df59be0913c8c83ae1ade49163efbf8457c347bb9a66c3dd")


def parse_release(info):
    try:
        if info["prerelease"] is not False or info["draft"] is not False:
            raise ValueError
        asset, = [a for a in info["assets"] if a["name"] == ASSET and a["state"] == "uploaded"]
        algo, digest = asset["digest"].split(":")
        release = Release(info["tag_name"], asset["size"], digest)
        if algo != "sha256" or asset["browser_download_url"] != "https://github.com" + release.path:
            raise ValueError
        return release
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ASFUpdateError("未找到可验证的官方 Apple Silicon 稳定版。") from None


@contextmanager
def _get(host, path):
    # Direct TLS only. http.client neither uses proxy settings nor follows redirects.
    connection = HTTPSConnection(host, timeout=12)
    try:
        connection.request("GET", path, headers={"User-Agent": "ASFManager"})
        with connection.getresponse() as response:
            if response.status in (403, 429):
                raise ASFUpdateError("GitHub 限制了访问，请稍后重试。")
            yield response
    except (OSError, HTTPException):
        raise ASFUpdateError("无法连接 GitHub 或下载中断，请检查网络后重试。") from None
    finally:
        connection.close()


def check_latest():
    with _get("api.github.com", f"/repos/{REPO}/releases/latest") as response:
        if response.status != 200:
            raise ASFUpdateError("GitHub 未返回官方稳定版，请稍后重试。")
        data = response.read(1024**2 + 1)
        try:
            if len(data) > 1024**2:
                raise ValueError
            return parse_release(json.loads(data))
        except (ValueError, RecursionError):
            raise ASFUpdateError("官方版本信息无法解析。") from None


@contextmanager
def _asset(release):
    with _get("github.com", release.path) as response:
        if response.status == 200:
            yield response
            return
        if response.status != 302:
            raise ASFUpdateError("官方安装包暂时不可用。")
        # GitHub delegates asset delivery once. Never follow any further locations.
        target = urlsplit(response.getheader("Location") or "")
        if (target.scheme != "https" or target.netloc != "release-assets.githubusercontent.com"
                or not target.path.startswith("/github-production-release-asset/") or target.fragment):
            raise ASFUpdateError("已拒绝非官方安装包地址。")
    with _get(target.netloc, target.path + "?" + target.query) as response:
        if response.status != 200:
            raise ASFUpdateError("GitHub 安装包下载失败，请稍后重试。")
        yield response


def _cancelled(event):
    if event and event.is_set():
        raise ASFUpdateError("已取消安装。")


def verify(archive, release):
    if archive.stat().st_size == release.size:
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == release.sha256:
                return
    raise ASFUpdateError("安装包大小或 SHA-256 不匹配，已停止安装。")


def download(release, archive, progress=None, cancel=None):
    deadline = time.monotonic() + 180
    total = 0
    with archive.open("xb") as output, _asset(release) as response:
        while True:
            _cancelled(cancel)
            if time.monotonic() > deadline:
                raise ASFUpdateError("下载超时，请稍后重试。")
            block = response.read1(min(256 * 1024, release.size + 1 - total))
            if not block:
                break
            total += len(block)
            if total > release.size:
                raise ASFUpdateError("安装包超出预期大小，已停止下载。")
            try:
                output.write(block)
            except OSError:
                raise ASFUpdateError("无法保存安装包，请检查磁盘空间和目录权限。") from None
            if progress:
                progress(total * 100 // release.size)
    verify(archive, release)


def _unpack(archive, destination, cancel):
    with ZipFile(archive) as package:
        if len(package.filelist) > 5000 or sum(f.file_size for f in package.filelist) > MAX_EXPANDED:
            raise ASFUpdateError("安装包解压大小超出限制。")
        for entry in package.infolist():
            _cancelled(cancel)
            parts = entry.filename.removesuffix("/").split("/")
            kind = stat.S_IFMT(entry.external_attr >> 16)
            if (any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts)
                    or entry.orig_filename != entry.filename
                    or kind not in (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG)):
                raise ASFUpdateError("安装包包含不安全的路径或链接。")
            if parts[0].casefold() in ("config", "logs"):
                continue
            target = destination.joinpath(*parts)
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(entry) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, 256 * 1024)
    executable = destination / "ArchiSteamFarm"
    with executable.open("rb") as stream:
        if stream.read(8) != ARM64_HEADER:
            raise ASFUpdateError("安装包不是 Apple Silicon 版 ASF。")
    executable.chmod(0o700)


class ASFRuntime:
    """The live controller lock excludes other instances. Publish by same-volume rename."""
    def __init__(self, root):
        self.root = root
        self.versions = root / "versions"
        self.data = root / "data"
        self.lock = Lock()

    @property
    def installed(self):
        if not self.versions.is_dir():
            return ""
        return max((p.name for p in self.versions.iterdir() if VERSION.fullmatch(p.name)
                    and not p.is_symlink() and (p / ".installed").is_file()),
                   default="", key=version_key)

    @property
    def available(self):
        return self.installed or (PINNED.version if BUNDLE and BUNDLE.is_file() else "")

    def install(self, release, progress, cancel):
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            archive = Path(directory) / ASSET
            download(release, archive, progress, cancel)
            with self.lock:
                self._publish(archive, release, cancel)

    def _publish(self, archive, release, cancel=None):
        if version_key(release.version) <= version_key(self.installed):
            raise ASFUpdateError("已安装相同或更新版本。")
        verify(archive, release)
        self.versions.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.versions) as directory:
            stage = Path(directory) / "package"
            stage.mkdir(mode=0o700)
            try:
                _unpack(archive, stage, cancel)
            except (BadZipFile, EOFError, FileNotFoundError, FileExistsError):
                raise ASFUpdateError("安装包损坏或缺少必要文件。") from None
            with (stage / ".installed").open("x", encoding="ascii") as receipt:
                receipt.write(release.sha256)
            _cancelled(cancel)
            stage.rename(self.versions / release.version)

    def prepare(self):
        with self.lock:
            if not self.installed:
                if not BUNDLE or not BUNDLE.is_file():
                    raise ASFUpdateError("请先在设置中下载并安装 ASF。")
                self._publish(BUNDLE, PINNED)
            if not self.data.exists():
                # Initialize once, never read or replace an existing account directory.
                with tempfile.TemporaryDirectory(dir=self.root) as directory:
                    stage = Path(directory) / "data"
                    config = stage / "config"
                    config.mkdir(parents=True, mode=0o700)
                    initialize_config(config)
                    stage.rename(self.data)
            return self.versions / self.installed / "ArchiSteamFarm"


def initialize_config(config):
    defaults = {
        "ASF.json": {"Headless": True, "IPC": True, "UpdateChannel": 0, "UpdatePeriod": 0,
                     "PluginsUpdateMode": 0, "AutoRestart": False},
        "IPC.config": {"Kestrel": {"Endpoints": {"HTTP": {"Url": "http://127.0.0.1:1242"}}}},
    }
    for name, content in defaults.items():
        target = config / name
        if not target.exists():
            with target.open("x", encoding="utf-8") as stream:
                json.dump(content, stream)


def supported():
    return sys.platform == "darwin" and platform.machine() == "arm64"
