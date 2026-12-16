"""仅在保存成功后提交配置；损坏文件绝不自动覆盖。"""
import json
import os
from pathlib import Path
import tempfile

from .models import Config


class ConfigStore:
    def __init__(self, path: Path):
        self.path = path.resolve()

    def load(self) -> Config:
        with self.path.open(encoding="utf-8") as stream:
            return Config.from_dict(json.load(stream))

    def save(self, config: Config) -> None:
        payload = json.dumps(config.to_dict(), ensure_ascii=False, indent=2) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix=".schedules-", suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
