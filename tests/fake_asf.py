"""合成 Bot 与内存 HTTP 传输；不读取本机 ASF 或账号文件。"""
from copy import deepcopy
from io import BytesIO
import json

from asf_controller.ipc import LocalASF


class MemoryASF(LocalASF):
    def __init__(self):
        super().__init__()
        self.configs = {name: {"GamesPlayedWhileIdle": [], "FarmingPreferences": 16,
            "OnlineStatus": 1, "Enabled": True, "PluginField": {"keep": True}}
            for name in ("IdleBot", "SecondBot", "UntouchedBot")}
        self.online = {name: True for name in self.configs}
        self.paused = {name: False for name in self.configs}
        self.identities = {name: str(76561198000000000 + i) for i, name in enumerate(self.configs)}
        self.libraries = {"IdleBot": {10: "Synthetic A", 20: "Synthetic B"},
                          "SecondBot": {30: "Synthetic C"}, "UntouchedBot": {40: "Synthetic D"}}
        self.running = {name: True for name in self.configs}
        self.required = {name: 0 for name in self.configs}
        self.qr_challenges = {}
        self.inputs = []
        self.calls = []
        self.fail_queries = set()
        self.fail_saves = set()
        self.extra_discovery = {}
        self.opener = self

    def snapshot(self, name):
        if name in self.fail_queries:
            raise ConnectionError("SYNTHETIC_PRIVATE_ERROR_DO_NOT_DISPLAY")
        return {"BotConfig": deepcopy(self.configs[name]), "IsConnectedAndLoggedOn": self.online[name],
                "s_SteamID": self.identities[name], "Nickname": "SYNTHETIC_PRIVATE_NICKNAME",
                "CardsFarmer": {"Paused": self.paused[name]}, "KeepRunning": self.running[name],
                "RequiredInput": self.required[name], "QrChallengeURL": self.qr_challenges.get(name)}

    def open(self, request, timeout):
        assert request.full_url.startswith("http://127.0.0.1:1242/Api/")
        path = request.full_url.removeprefix("http://127.0.0.1:1242")
        payload = json.loads(request.data) if request.data else None
        self.calls.append((path, deepcopy(payload)))
        if path == "/Api/Bot/ASF":
            assert payload is None
            result = {name: self.snapshot(name) for name in self.configs}
            result.update(self.extra_discovery)
        elif path == "/Api/Command":
            name = payload["Command"].split()[1]
            result = "\n".join(f"<{name}> app/{app_id} | {title}" for app_id, title in self.libraries[name].items())
        else:
            name = path.split('/')[3]
            if path.endswith('/Start'):
                self.running[name] = True
                self.online[name] = False
                self.required[name] = 8
                result = 'Synthetic start'
            elif path.endswith('/Stop'):
                self.running[name] = self.online[name] = False
                self.required[name] = 0
                result = 'Synthetic stop'
            elif path.endswith('/Input'):
                # The fake deliberately records only type, never the secret value.
                self.inputs.append((name, payload['Type']))
                if payload['Type'] == 8:
                    if payload['Value'] == 'Y':
                        self.qr_challenges[name] = 'https://s.team/q/1/123456'
                    else:
                        self.qr_challenges.pop(name, None)
                        self.required[name] = 1
                elif payload['Type'] == 1:
                    self.required[name] = 2
                elif payload['Type'] == 2:
                    self.required[name] = 5
                else:
                    self.required[name] = 0
                    self.online[name] = True
                self.calls[-1] = (path, {'Type': payload['Type'], 'Value': '<redacted>'})
                result = None
            elif path.endswith('/Pause'):
                self.paused[name] = True
                result = {name: True}
            elif payload is not None:
                if name not in self.fail_saves:
                    is_new = name not in self.configs
                    self.configs[name] = deepcopy(payload["BotConfig"])
                    if is_new:
                        self.running[name] = self.online[name] = False
                        self.required[name] = 0
                        self.paused[name] = True
                        self.identities[name] = ''
                        self.libraries[name] = {}
                result = {name: True}
            else:
                result = {name: self.snapshot(name)}
        return BytesIO(json.dumps({"Success": True, "Result": result}).encode())

    @property
    def writes(self):
        return [(path, payload) for path, payload in self.calls if payload is not None and path != '/Api/Command']
