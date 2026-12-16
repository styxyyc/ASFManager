from dataclasses import asdict, dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo
import re
from uuid import uuid4


def minute(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("时间必须为 HH:MM，范围 00:00—23:59")
    hour, minutes = map(int, value.split(":"))
    return hour * 60 + minutes


@dataclass
class Schedule:
    start: str
    end: str
    games: list[int]
    enabled: bool = True
    id: str = field(default_factory=lambda: uuid4().hex)
    display_game: int | None = None

    def segments(self) -> list[tuple[int, int]]:
        start, end = minute(self.start), minute(self.end)
        if start == end:
            raise ValueError("开始和结束时间不能相同")
        return [(start, end)] if start < end else [(start, 1440), (0, end)]


@dataclass
class BotPlan:
    enabled: bool = True
    schedules: list[Schedule] = field(default_factory=list)
    managed: bool = True
    account_paused: bool = False

    def conflict(self, start: str, end: str, excluding: str | None = None) -> Schedule | None:
        proposed = Schedule(start, end, [], id="").segments()
        for slot in self.schedules:
            if slot.enabled and slot.id != excluding:
                if any(max(a, c) < min(b, d) for a, b in proposed for c, d in slot.segments()):
                    return slot
        return None

    def suggested_times(self) -> tuple[str, str] | None:
        """Prefer two hours from 09:00 onward, otherwise use the longest free interval."""
        busy = sorted((minute(s.start), minute(s.end)) for s in self.schedules if s.enabled)
        if not busy:
            return "09:00", "11:00"
        gaps = []
        for index, (_, end) in enumerate(busy):
            next_start = busy[(index + 1) % len(busy)][0]
            length = (next_start - end) % 1440
            if length:
                gaps.append((end, length))
        if not gaps:
            return None
        preferred = 9 * 60
        if any((preferred - start) % 1440 + 120 <= length for start, length in gaps):
            return "09:00", "11:00"
        # Among equally usable gaps, pick the first one after the preferred time.
        start, length = min(gaps, key=lambda gap: (-min(120, gap[1]), (gap[0] - preferred) % 1440))

        def clock(value):
            return f"{value // 60 % 24:02d}:{value % 60:02d}"

        return clock(start), clock(start + min(120, length))


@dataclass
class Config:
    version: int = 1
    timezone: str = "Asia/Shanghai"
    bots: dict[str, BotPlan] = field(default_factory=dict)
    mode: str | None = None

    def validate(self) -> None:
        if type(self.version) is not int or self.version != 1:
            raise ValueError("不支持的配置版本")
        if self.mode is not None and self.mode not in ("demo", "live"):
            raise ValueError("配置模式无效")
        ZoneInfo(self.timezone)
        for name, plan in self.bots.items():
            if not isinstance(name, str) or not name.strip() or type(plan.enabled) is not bool or type(plan.managed) is not bool or type(plan.account_paused) is not bool:
                raise ValueError("Bot 名称或启用状态无效")
            segments = []
            ids = set()
            for schedule in plan.schedules:
                if not isinstance(schedule.id, str) or not schedule.id or schedule.id in ids:
                    raise ValueError(f"{name} 的计划 ID 无效或重复")
                ids.add(schedule.id)
                if type(schedule.enabled) is not bool:
                    raise ValueError("时间段启用状态必须为布尔值")
                if not isinstance(schedule.games, list) or not 1 <= len(schedule.games) <= 32:
                    raise ValueError("每个时间段必须选择 1—32 款游戏")
                if any(type(game) is not int or not 0 < game <= 4294967295 for game in schedule.games):
                    raise ValueError("AppID 必须为有效的正整数")
                if len(set(schedule.games)) != len(schedule.games):
                    raise ValueError("时间段中存在重复游戏")
                if schedule.display_game is not None and (type(schedule.display_game) is not int or schedule.display_game not in schedule.games):
                    raise ValueError("展示游戏必须是本计划已选择的游戏")
                for start, end in schedule.segments():
                    if schedule.enabled:
                        if any(start < b and a < end for a, b in segments):
                            raise ValueError(f"{name} 的已启用时间段存在重叠（含跨午夜）")
                        segments.append((start, end))

    def to_dict(self) -> dict:
        self.validate()
        result = asdict(self)
        if self.mode is None:
            result.pop("mode")
        return result

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        if not isinstance(data, dict) or not {"version", "timezone", "bots"} <= set(data) or set(data) - {"version", "timezone", "bots", "mode"}:
            raise ValueError("配置必须包含 version、timezone、bots")
        bots = {}
        for name, plan in data["bots"].items():
            if not {"enabled", "schedules"} <= set(plan) or set(plan) - {"enabled", "schedules", "managed", "account_paused"}:
                raise ValueError("Bot 配置字段不完整")
            bots[name] = BotPlan(plan["enabled"], [Schedule(**s) for s in plan["schedules"]], plan.get("managed", True), plan.get("account_paused", False))
        result = cls(data["version"], data["timezone"], bots, data.get("mode"))
        result.validate()
        return result


def local_now(config: Config) -> datetime:
    return datetime.now(ZoneInfo(config.timezone))
