"""Install the application. Optional offline ASF migration moves one directory intact."""
import argparse
from datetime import datetime
from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import tempfile

from PySide6.QtCore import QLockFile
from asf_controller.app_paths import data_dir, data_override
from asf_controller.asf_runtime import ASFRuntime, ASSET, PINNED, verify, initialize_config
from asf_controller.asf_process import ASFLauncher
from asf_controller.storage import ConfigStore
from asf_controller.bot_control import validate_live_config

ROOT = Path(__file__).resolve().parents[1]


def migrate_real_plan(source, target):
    """Only migrate when the destination is absent; never replace installed plans."""
    if target.exists() or not source.exists():
        return False
    config = ConfigStore(source).load()
    validate_live_config(config)
    ConfigStore(target).save(config)
    return True


def migrate_data_directory(private):
    """Rename under the existing live lock. Old releases must see the same lock and data."""
    if data_override() or private.name != "游时":
        return private
    current = private.with_name("ASFManager")
    if current.exists() or current.is_symlink() or private.is_symlink():
        raise RuntimeError("数据目录冲突，已停止迁移。")
    private.rename(current)
    try:
        private.symlink_to(current.name, target_is_directory=True)
    except OSError:
        current.rename(private)
        raise
    return current


def verify_bundle(path, identifier):
    if path.is_symlink():
        raise RuntimeError("应用路径为链接，已停止安装。")
    info = plistlib.loads((path / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != identifier or info.get("CFBundleExecutable") != path.stem:
        raise RuntimeError("应用标识或可执行文件不匹配，拒绝覆盖。")


def adopt_asf(private, archive):
    """Explicit one-time migration of the default standalone macOS installation."""
    launcher = ASFLauncher(private / "settings.json")
    source = Path.home() / "ASF-osx-arm64"
    runtime = launcher.runtime
    config = source / "config"
    if (data_override() or launcher.internal or launcher.executable != source / "ArchiSteamFarm"
            or source.is_symlink() or launcher.executable.is_symlink() or config.is_symlink()
            or not config.is_dir() or runtime.root.exists() or runtime.root.is_symlink()
            or (private / "backups").is_symlink() or config.stat().st_dev != private.stat().st_dev):
        raise RuntimeError("外部来源或内置数据目录冲突，未迁移 ASF。")
    launcher.validate(launcher.executable)
    if any((config / name).is_symlink() for name in ("IPC.config", "ASF.json")):
        raise RuntimeError("全局配置为链接，无法迁移。")
    launcher.validate_ipc(config / "IPC.config")
    if launcher.reachable() or subprocess.run(["/usr/bin/pgrep", "-x", "ArchiSteamFarm"],
                                             stdout=subprocess.DEVNULL).returncode != 1:
        raise RuntimeError("请先正常退出 ASF，再合并目录。")
    backup = private / "backups" / datetime.now().strftime("asf-%Y%m%d-%H%M%S-%f")
    backup.parent.mkdir(mode=0o700, exist_ok=True)
    # Build a complete private runtime before touching the standalone directory.
    with tempfile.TemporaryDirectory(dir=private) as directory:
        stage = ASFRuntime(Path(directory) / "runtime")
        stage.root.mkdir(mode=0o700)
        stage._publish(archive, PINNED)
        stage.data.mkdir(mode=0o700)
        stage.root.rename(runtime.root)
        # Never place account data in a temporary directory, even during rollback.
        destination = runtime.data / "config"
        missing = [name for name in ("IPC.config", "ASF.json") if not (config / name).exists()]
        try:
            source.rename(backup)
            (backup / "config").rename(destination)
            initialize_config(destination)
            launcher.select_internal()
        except Exception:
            if destination.is_dir():
                destination.rename(backup / "config")
            if backup.exists():
                backup.rename(source)
                for name in missing:
                    (config / name).unlink(missing_ok=True)
            runtime.root.rename(stage.root)
            raise


def replace_installation(staged, target, previous, private, *, adopt=False):
    backups = []
    backup = private / 'backups' / datetime.now().strftime('app-%Y%m%d-%H%M%S-%f')
    if previous:
        backup.mkdir(parents=True, mode=0o700)
    installed = False
    try:
        for path in previous:
            destination = backup / path.name
            os.replace(path, destination)
            backups.append((path, destination))
        os.replace(staged, target)
        installed = True
        subprocess.run(['/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister',
                        '-f', str(target)], check=True)
        if adopt:
            adopt_asf(private, target / "Contents/Resources/asf" / ASSET)
    except Exception:
        if installed:
            os.replace(target, staged)
        for path, destination in reversed(backups):
            os.replace(destination, path)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--adopt-asf", action="store_true", help="将已退出的默认独立 ASF 整体迁入内置目录")
    args = parser.parse_args()
    source = ROOT / 'dist/ASFManager.app'
    target = Path.home() / 'Applications/ASFManager.app'
    verify_bundle(source, 'local.asfmanager')
    previous = []
    for path, identifier in ((target, 'local.asfmanager'), (target.with_name('游时.app'), 'local.youshi')):
        if path.exists() or path.is_symlink():
            verify_bundle(path, identifier)
            previous.append(path)
    if (ROOT / '.idlebot-control.lock').exists():
        raise RuntimeError('请先正常关闭旧控制端，再安装')
    private = data_dir()
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    private.chmod(0o700)
    lock = QLockFile(str(private / 'idlebot-control.lock'))
    if not lock.tryLock(0):
        raise RuntimeError('请先关闭正在运行的 ASFManager')
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.asfmanager-install-', dir=target.parent))
    try:
        staged_app = stage / 'ASFManager.app'
        subprocess.run(['/usr/bin/ditto', str(source), str(staged_app)], check=True)
        subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(staged_app)], check=True)
        verify(staged_app / "Contents/Resources/asf" / ASSET, PINNED)
        private = migrate_data_directory(private)
        plan = private / 'schedules-idlebot.json'
        if plan.exists():
            validate_live_config(ConfigStore(plan).load())
        old_plan = ROOT / 'schedules-idlebot.json'
        migrate_real_plan(old_plan, plan)
        replace_installation(staged_app, target, previous, private, adopt=args.adopt_asf)
    finally:
        shutil.rmtree(stage)
        lock.unlock()
    print(target)


if __name__ == '__main__':
    main()
