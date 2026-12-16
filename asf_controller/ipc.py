"""只接管显式选择的本机 Bot；发现结果不保留完整配置或账号身份。"""
from copy import deepcopy
from contextlib import contextmanager
import json
import re
from urllib.request import Request, build_opener, ProxyHandler

from .mock import Bot, Game
from .probe import NoRedirect

BOT_NAME = "IdleBot"  # 旧计划和只读诊断的兼容默认值。


def valid_bot_name(name):
    # Exclude ASF selectors, lists, regex, URLs, paths and command separators.
    return (isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}", name) is not None
            and name.casefold() != "asf")


def validate_bot_names(names):
    names = list(names)
    if any(not valid_bot_name(name) for name in names) or len({n.casefold() for n in names}) != len(names):
        raise ValueError("Bot 名称仅支持 1—64 位英文字母、数字、下划线和连字符，不能使用 ASF 或重复名称")
    return names


def minimal_bot_config():
    return {"Enabled": False, "FarmingPreferences": 1, "GamesPlayedWhileIdle": [],
            "UseLoginKeys": False, "RemoteCommunication": 0}


INPUT_TYPES = {"None": 0, "Login": 1, "Password": 2, "SteamGuard": 3,
               "SteamParentalCode": 4, "TwoFactorAuthentication": 5,
               "DeviceConfirmation": 7, "QrCodeLogin": 8}


def required_input(state):
    value = state.get("RequiredInput", 0)
    if type(value) is int:
        return value if value in INPUT_TYPES.values() else -1
    return INPUT_TYPES.get(value, -1) if isinstance(value, str) else -1


def valid_input_payload(payload):
    if not isinstance(payload, dict) or set(payload) != {"Type", "Value"}:
        return False
    kind, value = payload["Type"], payload["Value"]
    if type(kind) is not int or not isinstance(value, str) or not value or not value.isascii() or any(ord(c) < 32 or ord(c) == 127 for c in value):
        return False
    if kind == 1:
        return len(value) <= 64 and value.strip() == value
    if kind == 2:
        return len(value) <= 64
    if kind in (3, 5):
        return len(value) == 5 and value.isalnum()
    if kind == 4:
        return len(value) == 4 and value.isdigit()
    return kind == 8 and value in ("Y", "N")


class LocalASF:
    def __init__(self):
        self.creating_name = None
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.bots = {}
        self.loaded_libraries = set()
        self.library_errors = {}
        self.manage([BOT_NAME])

    def manage(self, names):
        names = validate_bot_names(names)
        self.bots = {name: self.bots.get(name, Bot(name, name, "", [], False)) for name in names}
        self.loaded_libraries.intersection_update(names)
        self.library_errors = {name: error for name, error in self.library_errors.items() if name in names}

    @property
    def library_loaded(self):
        return BOT_NAME in self.loaded_libraries

    @library_loaded.setter
    def library_loaded(self, value):
        if value:
            self.loaded_libraries.add(BOT_NAME)
        else:
            self.loaded_libraries.discard(BOT_NAME)

    @property
    def library_error(self):
        return self.library_errors.get(BOT_NAME, "")

    def target(self, name):
        if not valid_bot_name(name) or name not in self.bots:
            raise ValueError("只能操作 ASFManager 已接管的 Bot")
        return "/Api/Bot/" + name

    def request(self, path, payload=None, *, method=None):
        method = method or ("GET" if payload is None else "POST")
        allowed = path == "/Api/Bot/ASF" and payload is None and method == "GET"
        for name in self.bots:
            base = self.target(name)
            allowed |= path == base and method in ("GET", "POST")
            allowed |= path == base + "/Pause" and method == "POST" and payload == {"Permanent": True}
            allowed |= path in (base + "/Start", base + "/Stop") and method == "POST" and payload is None
            allowed |= path == base + "/Input" and method == "POST" and valid_input_payload(payload)
            allowed |= path == "/Api/Command" and method == "POST" and payload == {"Command": f"owns {name} regex/.*"}
        if self.creating_name and path == "/Api/Bot/" + self.creating_name:
            allowed |= method == "GET" and payload is None
            allowed |= method == "POST" and payload == {"BotConfig": minimal_bot_config()}
        if not allowed:
            raise ValueError("不允许的 IPC 接口或命令")
        if method == "GET" and payload is not None:
            raise ValueError("只读请求不能含配置")
        if method == "POST" and path.count("/") == 3 and path.startswith("/Api/Bot/"):
            if not isinstance(payload, dict) or set(payload) != {"BotConfig"} or not isinstance(payload["BotConfig"], dict):
                raise ValueError("无效的 Bot 配置请求")
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = Request("http://127.0.0.1:1242" + path, data=data,
                      headers={"Content-Type": "application/json"}, method=method)
        with self.opener.open(req, timeout=10) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise ConnectionError("ASF 响应超过大小限制")
        result = json.loads(raw)
        if not isinstance(result, dict) or result.get("Success") is not True:
            raise ConnectionError("ASF 拒绝请求，请检查 IPC 和 Bot 状态")
        return result.get("Result")

    def discover(self):
        result = self.request("/Api/Bot/ASF")
        if not isinstance(result, dict):
            raise ConnectionError("ASF 未返回有效 Bot 列表")
        # Never hand BotConfig, nickname, SteamID or credentials to the UI.
        return sorted(name for name in result if valid_bot_name(name))

    def state(self, name=BOT_NAME):
        result = self.request(self.target(name))
        if not isinstance(result, dict) or not isinstance(result.get(name), dict):
            raise ConnectionError("ASF 未返回目标 Bot")
        return result[name]

    def refresh(self, name=BOT_NAME):
        state = self.state(name)
        bot = self.bots[name]
        steam_id = str(state.get("s_SteamID", ""))
        if bot.steam_id and bot.steam_id != steam_id:
            bot.library = []
            self.loaded_libraries.discard(name)
        bot.online = bool(state.get("IsConnectedAndLoggedOn"))
        bot.required_input = required_input(state)
        bot.keep_running = state.get("KeepRunning")
        bot.asf_enabled = state["BotConfig"].get("Enabled")
        # Keep account nicknames out of card snapshots; the local Bot name is sufficient.
        bot.persona = name
        bot.steam_id = steam_id
        # Keep ASF's order: the first entry is the one Steam is asked to show.
        bot.games = tuple(state["BotConfig"].get("GamesPlayedWhileIdle", []))
        if bot.online and name not in self.loaded_libraries:
            try:
                self.load_library(name)
            except Exception as error:
                self.library_errors[name] = f"游戏库尚未加载（{type(error).__name__}）；稍后重试"
        return state

    def load_library(self, name=BOT_NAME):
        self.target(name)
        text = self.request("/Api/Command", {"Command": f"owns {name} regex/.*"})
        games = {}
        for line in (text or "").splitlines():
            match = re.search(r"app/(\d+)\s*\|\s*(.+)", line)
            if match:
                app_id = int(match[1])
                if 0 < app_id <= 4294967295:
                    games[app_id] = Game(app_id, match[2].strip())
        if not games:
            raise ValueError("游戏库返回为空或格式不受支持")
        self.bots[name].library = sorted(games.values(), key=lambda game: game.name.casefold())
        self.loaded_libraries.add(name)
        self.library_errors.pop(name, None)

    def set_games(self, name, games):
        path = self.target(name)
        if len(games) > 32 or any(type(game) is not int or not 0 < game <= 4294967295 for game in games):
            raise ValueError("无效的计划 AppID")
        if games and (name not in self.loaded_libraries or not set(games) <= {g.app_id for g in self.bots[name].library}):
            raise ValueError("计划包含未在真实游戏库确认的 AppID")
        state = self.state(name)
        if games and not state.get("IsConnectedAndLoggedOn"):
            raise ConnectionError("Bot 离线，等待恢复连接")
        config = deepcopy(state["BotConfig"])
        # Order matters: the scheduler puts the chosen display game first.
        target = list(dict.fromkeys(games))
        prefs = int(config.get("FarmingPreferences", 0)) | 1
        if list(config.get("GamesPlayedWhileIdle", [])) != target or config.get("FarmingPreferences") != prefs:
            config["GamesPlayedWhileIdle"] = target
            config["FarmingPreferences"] = prefs
            result = self.request(path, {"BotConfig": config})
            if not isinstance(result, dict) or result.get(name) is not True:
                raise ConnectionError("ASF 未确认保存 Bot 配置")
        feedback = self.state(name)
        current = feedback["BotConfig"]
        if sorted(current.get("GamesPlayedWhileIdle", [])) != sorted(target) or not int(current.get("FarmingPreferences", 0)) & 1:
            raise ConnectionError("配置已提交，等待 ASF 重新加载确认")
        if feedback.get("KeepRunning") is not False and (feedback.get("CardsFarmer") or {}).get("Paused") is False:
            self.request(path + "/Pause", {"Permanent": True})
            if (self.state(name).get("CardsFarmer") or {}).get("Paused") is not True:
                raise ConnectionError("等待 ASF 确认卡牌挂机暂停")
        self.bots[name].games = tuple(current.get("GamesPlayedWhileIdle", target))

    def set_persona(self, name, status):
        path = self.target(name)
        if type(status) is not int or status not in (1, 2, 3, 7):
            raise ValueError("仅允许修改在线、忙碌、离开或隐身状态")
        state = self.state(name)
        config = deepcopy(state["BotConfig"])
        if config.get("OnlineStatus") != status:
            config["OnlineStatus"] = status
            result = self.request(path, {"BotConfig": config})
            if not isinstance(result, dict) or result.get(name) is not True:
                raise ConnectionError("ASF 未确认保存 Steam 状态")
        if self.state(name)["BotConfig"].get("OnlineStatus") != status:
            raise ConnectionError("状态已提交，等待 ASF 重载确认")
        return status

    @contextmanager
    def creation_target(self, name):
        validate_bot_names([name])
        if self.creating_name is not None:
            raise ValueError("已有创建操作进行中")
        self.creating_name = name
        try:
            yield "/Api/Bot/" + name
        finally:
            self.creating_name = None

    def configure(self, name, changes):
        path = self.target(name)
        allowed = {"Enabled", "OnlineStatus", "UseLoginKeys"}
        if not changes or set(changes) - allowed:
            raise ValueError("不支持的 Bot 配置字段")
        for key, value in changes.items():
            if key == "OnlineStatus":
                if type(value) is not int or value not in (1, 2, 3, 7):
                    raise ValueError("无效的在线状态")
            elif type(value) is not bool:
                raise ValueError("配置开关必须为布尔值")
        config = deepcopy(self.state(name)["BotConfig"])
        config.update(changes)
        result = self.request(path, {"BotConfig": config})
        if not isinstance(result, dict) or result.get(name) is not True:
            raise ConnectionError("ASF 未确认配置保存")
        state = self.state(name)
        if any(state["BotConfig"].get(key) != value for key, value in changes.items()):
            raise ConnectionError("配置已提交，等待 ASF 回读确认")
        return state

    def lifecycle(self, name, action):
        if action not in ("Start", "Stop"):
            raise ValueError("不支持的 Bot 操作")
        self.request(self.target(name) + "/" + action, method="POST")
        state = self.state(name)
        if action == "Start" and state.get("KeepRunning") is not True and required_input(state) <= 0:
            raise ConnectionError("启动已提交，等待 ASF 确认")
        if action == "Stop" and (state.get("KeepRunning") is not False or state.get("IsConnectedAndLoggedOn")):
            raise ConnectionError("停止已提交，等待 ASF 确认")
        return state

    def submit_input(self, name, input_type, value):
        payload = {"Type": input_type, "Value": value}
        if not valid_input_payload(payload):
            raise ValueError("输入格式无效")
        state = self.state(name)
        if required_input(state) != input_type or state.get("IsConnectedAndLoggedOn"):
            raise ValueError("账号验证步骤已变化，请刷新后重新输入")
        self.request(self.target(name) + "/Input", payload)
        return self.state(name)
