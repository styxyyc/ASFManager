"""纯内存模拟，不连接 Steam 或 ASF，不打开任何端口。"""
from dataclasses import dataclass

from .models import BotPlan, Config, Schedule


@dataclass(frozen=True)
class Game:
    app_id: int
    name: str


@dataclass
class Bot:
    name: str
    persona: str
    steam_id: str
    library: list[Game]
    online: bool = True
    games: tuple[int, ...] = ()
    failure: bool = False
    writes: int = 0
    required_input: int = 0
    keep_running: bool | None = None
    asf_enabled: bool | None = None


class MockClient:
    def __init__(self):
        library = [Game(570, "Dota 2"), Game(730, "Counter-Strike 2"),
                   Game(400, "Portal"), Game(620, "Portal 2"), Game(440, "Team Fortress 2")]
        self.bots = {
            "MainBot": Bot("MainBot", "主账号 · 演示", "模拟账号 001", library),
            "LibraryBot": Bot("LibraryBot", "游戏收藏 · 演示", "模拟账号 002", library[:4]),
            "OfflineBot": Bot("OfflineBot", "离线账号 · 演示", "模拟账号 003", library[2:], False),
        }

    def set_games(self, name: str, games: tuple[int, ...]) -> None:
        bot = self.bots[name]
        if not bot.online:
            raise ConnectionError("Bot 离线，等待恢复连接")
        if bot.failure:
            raise ConnectionError("模拟 IPC 请求失败；关闭故障开关后重试")
        if not set(games) <= {game.app_id for game in bot.library}:
            raise ValueError("选择的游戏不在该 Bot 的模拟游戏库中")
        bot.games = games
        bot.writes += 1


def demo_config() -> Config:
    return Config(mode="demo", bots={
        "MainBot": BotPlan(schedules=[Schedule("09:00", "11:00", [570]),
                                       Schedule("23:00", "01:00", [620])]),
        "LibraryBot": BotPlan(schedules=[Schedule("14:00", "16:30", [400, 620])]),
        "OfflineBot": BotPlan(),
    })
