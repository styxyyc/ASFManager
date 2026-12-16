"""调度核心不依赖 Qt，后续可替换模拟客户端接入真实 IPC。"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from .models import BotPlan, Config, Schedule, minute


class BotClient(Protocol):
    def set_games(self, name: str, games: tuple[int, ...]) -> None: ...


@dataclass
class Decision:
    games: tuple[int, ...] = ()
    schedule: Schedule | None = None
    end: datetime | None = None
    next_start: datetime | None = None
    error: str = ""


def run_order(schedule: Schedule) -> tuple[int, ...]:
    """运行全部所选游戏；指定展示游戏排在首位，Steam 通常展示列表中的第一款。"""
    rest = tuple(sorted(game for game in schedule.games if game != schedule.display_game))
    return ((schedule.display_game,) + rest) if schedule.display_game is not None else rest


def occurrence(plan: BotPlan, now: datetime) -> Decision:
    if not plan.enabled or plan.account_paused:
        return Decision()
    future = []
    for schedule in plan.schedules:
        if not schedule.enabled:
            continue
        start_min, end_min = minute(schedule.start), minute(schedule.end)
        for offset in (-1, 0, 1):
            date = now.date() + timedelta(days=offset)
            start = datetime.combine(date, datetime.min.time(), now.tzinfo).replace(
                hour=start_min // 60, minute=start_min % 60)
            end = datetime.combine(date + timedelta(days=end_min < start_min),
                                   datetime.min.time(), now.tzinfo).replace(
                hour=end_min // 60, minute=end_min % 60)
            if start.timestamp() <= now.timestamp() < end.timestamp():
                return Decision(run_order(schedule), schedule, end)
            if start.timestamp() > now.timestamp():
                future.append(start)
    return Decision(next_start=min(future, key=lambda value: value.timestamp()) if future else None)


class Scheduler:
    def __init__(self, client: BotClient):
        self.client = client
        self.applied: dict[str, tuple[int, ...]] = {}
        self.decisions: dict[str, Decision] = {}
        self.last_check: datetime | None = None

    def invalidate(self, name: str) -> None:
        self.applied.pop(name, None)

    def tick(self, config: Config, now: datetime) -> None:
        config.validate()
        if now.tzinfo is None:
            raise ValueError("调度时间必须包含时区")
        now = now.astimezone(ZoneInfo(config.timezone))
        self.last_check = now
        for name, plan in config.bots.items():
            if not plan.managed:
                self.applied.pop(name, None)
                self.decisions.pop(name, None)
                continue
            decision = occurrence(plan, now)
            try:
                if self.applied.get(name) != decision.games:
                    self.client.set_games(name, decision.games)
                    self.applied[name] = decision.games
            except Exception as error:
                decision.error = str(error)
                self.invalidate(name)
            self.decisions[name] = decision
