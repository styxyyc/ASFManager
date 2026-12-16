"""仅本机界面偏好；更新时保留 ASF 启动路径等现有字段。"""
import json
import os
from pathlib import Path
import tempfile

from .app_paths import data_dir


def read_preferences(path=None):
    target = Path(path) if path else data_dir() / 'settings.json'
    if not target.exists():
        return {}
    value = json.loads(target.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError('设置格式无效')
    return value


def update_preferences(changes, path=None):
    target = Path(path) if path else data_dir() / 'settings.json'
    value = read_preferences(target)
    value.update(changes)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
