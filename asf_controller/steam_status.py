"""只读 Steam 公开状态与服务器累计时长；从不推算本地运行时长。"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from html import unescape
import json
import os
import re
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, build_opener
from xml.etree import ElementTree as ET

from .probe import NoRedirect


@dataclass(frozen=True)
class Playtime:
    app_id: int
    name: str
    minutes: int
    approximate: bool = False

    def display(self):
        if self.approximate:
            return f"约 {self.minutes / 60:g} 小时"
        return f"{self.minutes // 60} 小时 {self.minutes % 60:02} 分钟"


@dataclass
class SteamSnapshot:
    steam_id: str = ""
    profile_at: datetime | None = None
    profile_error: str = ""
    visibility: str = "unknown"
    online_state: str = "unknown"
    game_id: int | None = None
    game_name: str = ""
    game_source: str = ""
    playtimes: dict[int, Playtime] = field(default_factory=dict)
    playtime_at: datetime | None = None
    playtime_source: str = ""
    playtime_error: str = ""


def valid_steam_id(value):
    return isinstance(value, str) and re.fullmatch(r"7656119\d{10}", value) is not None


def public_status_error(error):
    """Only fixed diagnostics; never include URLs, identities or server messages."""
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        detail = "证书校验失败，请检查系统时间与证书"
    elif isinstance(reason, ssl.SSLError):
        detail = "安全连接中断，请检查本机到 Steam 的网络连接"
    elif isinstance(reason, socket.gaierror):
        detail = "域名解析失败，请检查网络与 DNS"
    elif isinstance(reason, (TimeoutError, socket.timeout)):
        detail = "连接超时，请稍后刷新"
    elif isinstance(error, HTTPError):
        detail = "Steam 服务暂未提供公开资料，请稍后刷新"
    elif isinstance(error, (ValueError, ET.ParseError)):
        detail = "公开资料格式无法识别，暂不能确认状态"
    else:
        detail = "无法连接公开资料服务，请检查网络后刷新"
    return "Steam 公开状态读取失败：" + detail


# Steam has served gameLink as http/https, with or without trailing slash or query.
APP_LINK = re.compile(r"https?://(?:steamcommunity\.com|store\.steampowered\.com)/app/(\d+)(?:[/?#][^\s]*)?", re.I)
# Icons/logos carry the AppID in their path on Steam's community CDN.
APP_IMAGE = re.compile(r"https?://(?:[a-z0-9-]+\.)*(?:steamstatic\.com|akamaihd\.net)/(?:[^\s?#]*/)?apps/(\d+)/", re.I)


def app_id_from(text, pattern):
    match = pattern.fullmatch((text or "").strip()) if pattern is APP_LINK else pattern.match((text or "").strip())
    if match and 0 < int(match[1]) <= 4294967295:
        return int(match[1])
    return None


def state_message_game(message):
    """"In-Game<br/>Name" — present even when inGameInfo is omitted."""
    parts = re.split(r"<br\s*/?>", message or "", maxsplit=1, flags=re.I)
    if len(parts) != 2 or parts[0].strip().casefold() not in ("in-game", "in game", "currently in-game"):
        return ""
    return unescape(re.sub(r"<[^>]*>", "", parts[1])).strip()[:300]


def presence_game(root):
    """Returns (app_id, name, source); missing details stay unknown."""
    app_id, name, source = None, "", ""
    current = root.find(".//inGameInfo")
    if current is not None:
        name = (current.findtext("gameName") or "").strip()[:300]
        app_id = app_id_from(current.findtext("gameLink"), APP_LINK)
        for tag in ("gameIcon", "gameLogo", "gameLogoSmall"):
            if app_id is None:
                app_id = app_id_from(current.findtext(tag), APP_IMAGE)
        if name or app_id:
            source = "profile"
    if not name:
        name = state_message_game(root.findtext("stateMessage"))
        if name and not source:
            source = "state_message"
    return app_id, name, source


def summary_game(payload, steam_id):
    """GetPlayerSummaries fallback: gameid / gameextrainfo for the same SteamID only."""
    players = (payload.get("response") or {}).get("players") if isinstance(payload, dict) else None
    if not isinstance(players, list):
        raise ValueError("Steam 未返回玩家摘要")
    for player in players:
        if isinstance(player, dict) and player.get("steamid") == steam_id:
            raw = str(player.get("gameid") or "")
            app_id = int(raw) if raw.isdigit() and 0 < int(raw) <= 4294967295 else None
            return app_id, str(player.get("gameextrainfo") or "").strip()[:300]
    return None, ""


def profile_snapshot(body, steam_id):
    if b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        raise ValueError("不支持的 XML")
    root = ET.fromstring(body)
    if root.tag != "profile" or root.findtext("steamID64") != steam_id:
        raise ValueError("Steam 资料账号不匹配或格式已改变")
    now = datetime.now(timezone.utc)
    result = SteamSnapshot(steam_id=steam_id, profile_at=now)
    result.visibility = root.findtext("privacyState", "unknown").lower()
    result.online_state = root.findtext("onlineState", "unknown").lower()
    if result.visibility != "public":
        return result
    result.game_id, result.game_name, result.game_source = presence_game(root)
    for game in root.findall("./mostPlayedGames/mostPlayedGame"):
        match = re.fullmatch(r"https://steamcommunity\.com/app/(\d+)/?", game.findtext("gameLink", ""))
        hours = game.findtext("hoursOnRecord", "").strip()
        if not match or not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", hours):
            continue
        app_id = int(match[1])
        if not 0 < app_id <= 4294967295:
            continue
        minutes = int(Decimal(hours.replace(",", "")) * 60)
        result.playtimes[app_id] = Playtime(app_id, game.findtext("gameName") or str(app_id), minutes, True)
    result.playtime_at = now
    result.playtime_source = "Steam 公开资料（近期游戏，舍入小时）"
    return result


def owned_playtimes(payload):
    response = payload.get("response")
    if not isinstance(response, dict) or not isinstance(response.get("games"), list):
        raise ValueError("Steam 未返回游戏详情，可能受隐私设置限制")
    records = {}
    for game in response["games"]:
        if not isinstance(game, dict):
            continue
        app_id, minutes = game.get("appid"), game.get("playtime_forever")
        # Missing and hidden playtime are unknown, never synthesized as zero.
        if type(app_id) is int and 0 < app_id <= 4294967295 and type(minutes) is int and minutes >= 0:
            records[app_id] = Playtime(app_id, game.get("name") or str(app_id), minutes)
    return records


class SteamMonitor:
    def __init__(self, api_key=None):
        self._api_key = os.environ.get("ASF_CONTROLLER_STEAM_API_KEY", "") if api_key is None else api_key
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.last = SteamSnapshot()
        self._last_api_attempt = None

    def fetch(self, url):
        # Callers construct URLs only from validated IDs and fixed Steam hosts.
        req = Request(url, headers={"User-Agent": "ASF-Local-Controller/0.1"})
        with self.opener.open(req, timeout=8) as response:
            body = response.read(8 * 1024 * 1024 + 1)
        if len(body) > 8 * 1024 * 1024:
            raise ValueError("Steam 响应过大")
        return body

    def refresh(self, steam_id, force=False):
        if not valid_steam_id(steam_id):
            raise ValueError("无效的 SteamID")
        if self.last.steam_id != steam_id:
            self.last = SteamSnapshot(steam_id=steam_id)
            self._last_api_attempt = None
        previous = self.last
        try:
            url = f"https://steamcommunity.com/profiles/{steam_id}/?xml=1&l=english"
            result = profile_snapshot(self.fetch(url), steam_id)
        except Exception as error:
            # Preserve prior timestamps and mark cached data unusable for confirmation.
            from copy import deepcopy
            result = deepcopy(previous)
            result.profile_error = public_status_error(error)
            if not self._api_key:
                result.playtime_error = "时长未刷新，显示上次记录" if result.playtime_at else "Steam 累计时长暂不可读取"
        if self._api_key:
            result.playtime_error = previous.playtime_error
            if previous.playtime_source.startswith("Steam Web API"):
                result.playtimes = dict(previous.playtimes)
                result.playtime_at = previous.playtime_at
                result.playtime_source = previous.playtime_source
            if not result.profile_error and result.visibility == "public" and result.game_id is None and (
                    result.game_name or result.online_state in ("in-game", "ingame")):
                try:
                    query = urlencode({"key": self._api_key, "steamids": steam_id})
                    body = self.fetch("https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?" + query)
                    app_id, name = summary_game(json.loads(body), steam_id)
                    if app_id is not None:
                        result.game_id, result.game_name = app_id, name or result.game_name
                        result.game_source = "web_api"
                except Exception:
                    pass  # Presence stays as the public profile reported it.
            now = datetime.now(timezone.utc)
            if force or self._last_api_attempt is None or (now - self._last_api_attempt).total_seconds() >= 300:
                self._last_api_attempt = now
                query = urlencode({"key": self._api_key, "steamid": steam_id, "include_appinfo": 1,
                                   "include_played_free_games": 1})
                try:
                    body = self.fetch("https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?" + query)
                    result.playtimes = owned_playtimes(json.loads(body))
                    result.playtime_at = datetime.now(timezone.utc)
                    result.playtime_source = "Steam Web API · playtime_forever（分钟）"
                    result.playtime_error = ""
                except HTTPError as error:
                    result.playtime_error = f"完整时长读取失败（HTTP {error.code}），仅显示已读取记录"
                except Exception as error:
                    result.playtime_error = f"完整时长读取失败（{type(error).__name__}），仅显示已读取记录"
        self.last = result
        return result
