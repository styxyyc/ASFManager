"""按需读取 Steam 官方公共游戏资料；仅发送 AppID，不发送账号、Bot 或计划。"""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, ProxyHandler

from . import __version__
from .app_paths import data_dir
from .probe import NoRedirect


@dataclass
class GameMedia:
    app_id: int
    name: str = ''
    cover: str = ''
    icon: str = ''
    fetched_at: str = ''
    error: str = ''


def valid_app_id(value):
    return type(value) is int and 0 < value <= 4294967295


def official_url(url):
    try:
        parsed = urlsplit(url)
        return parsed.scheme == 'https' and not parsed.username and not parsed.password and parsed.port in (None, 443) and (
            parsed.hostname == 'store.steampowered.com' or bool(parsed.hostname and parsed.hostname.endswith('.steamstatic.com')))
    except (ValueError, TypeError):
        return False


class GameMediaCache:
    def __init__(self, root=None):
        self.root = Path(root) if root else data_dir() / 'game-media'
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def directory(self, app_id):
        if not valid_app_id(app_id):
            raise ValueError('无效 AppID')
        return self.root / str(app_id)

    def cached(self, app_id):
        directory = self.directory(app_id)
        try:
            value = json.loads((directory / 'info.json').read_text(encoding='utf-8'))
            if not isinstance(value, dict):
                return GameMedia(app_id)
            # Paths are reconstructed; cached metadata cannot reference arbitrary files.
            return GameMedia(app_id, str(value.get('name', ''))[:300],
                str(directory / 'cover.img') if (directory / 'cover.img').is_file() else '',
                str(directory / 'icon.img') if (directory / 'icon.img').is_file() else '',
                str(value.get('fetched_at', '')))
        except (OSError, ValueError, TypeError):
            return GameMedia(app_id)

    def fetch(self, url, image=False):
        if not official_url(url):
            raise ValueError('非 Steam 官方资料地址')
        req = Request(url, headers={'User-Agent': f'ASFManager/{__version__}'})
        limit = 3 * 1024 * 1024 if image else 1024 * 1024
        with self.opener.open(req, timeout=4) as stream:
            body = stream.read(limit + 1)
        if len(body) > limit:
            raise ValueError('资料响应过大')
        if image and not (body.startswith(b'\xff\xd8\xff') or body.startswith(b'\x89PNG\r\n\x1a\n') or
                          body.startswith(b'RIFF') and body[8:12] == b'WEBP'):
            raise ValueError('不是受支持的图片')
        return body

    @staticmethod
    def write(path, body):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(body)
            os.replace(temporary, path)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def load(self, app_id, fallback_name='', force=False):
        cached = self.cached(app_id)
        if cached.cover and cached.icon and cached.fetched_at and not force:
            return cached
        if cached.fetched_at and not force:
            try:
                if (datetime.now(timezone.utc) - datetime.fromisoformat(cached.fetched_at)).total_seconds() < 3600:
                    cached.error = '' if cached.cover else '封面暂不可用，保留名称与占位图'
                    return cached
            except (ValueError, TypeError):
                pass
        deadline = time.monotonic() + 12
        directory = self.directory(app_id)
        name = cached.name or fallback_name
        data = {}
        errors = []
        try:
            query = urlencode({'appids': app_id, 'l': 'schinese'})
            response = json.loads(self.fetch('https://store.steampowered.com/api/appdetails?' + query))
            entry = response.get(str(app_id), {})
            if entry.get('success') and isinstance(entry.get('data'), dict):
                data = entry['data']
                name = str(data.get('name') or name)[:300]
        except Exception as error:
            errors.append(type(error).__name__)
        base = f'https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{app_id}/'
        cover_urls = [base + 'library_600x900.jpg', base + 'library_600x900_2x.jpg', data.get('header_image', ''), base + 'header.jpg']
        icon_urls = [data.get('capsule_image', ''), data.get('header_image', ''), base + 'capsule_231x87.jpg']
        for filename, existing, urls in (('cover.img', cached.cover, cover_urls), ('icon.img', cached.icon, icon_urls)):
            if existing and not force:
                continue
            for url in dict.fromkeys(urls):
                if time.monotonic() >= deadline:
                    break
                if not url or not official_url(url):
                    continue
                try:
                    self.write(directory / filename, self.fetch(url, image=True))
                    break
                except Exception as error:
                    errors.append(type(error).__name__)
        stamp = datetime.now(timezone.utc).isoformat()
        self.write(directory / 'info.json', json.dumps({'name': name, 'fetched_at': stamp}, ensure_ascii=False).encode('utf-8'))
        result = self.cached(app_id)
        if not result.cover:
            result.error = '封面暂不可用，保留名称与占位图'
        return result
