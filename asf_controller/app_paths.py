"""用户数据与应用资源分离，应用包内不保存账号、密钥或计划。"""
import os
from pathlib import Path


def data_override():
    return os.environ.get("ASFMANAGER_DATA_DIR") or os.environ.get("YOUSHI_DATA_DIR")


def data_dir():
    override = data_override()
    if override:
        return Path(override).expanduser().resolve()
    root = Path.home() / "Library/Application Support"
    current, legacy = root / "ASFManager", root / "游时"
    if legacy.exists() and current.exists() and not legacy.samefile(current):
        raise RuntimeError("检测到两套独立的计划目录，为避免重复调度，已停止启动。")
    return legacy if legacy.exists() and not current.exists() else current
