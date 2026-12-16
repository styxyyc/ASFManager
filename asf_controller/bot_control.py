"""串行 ASF 工作线程内的多 Bot 协调；单个 Bot 故障不阻塞其他 Bot。"""
from copy import deepcopy

from .accounts import account_read_error
from .ipc import validate_bot_names
from .models import Config, local_now
from .scheduler import occurrence


def validate_live_config(config):
    config.validate()
    validate_bot_names(config.bots)
    if config.mode == "demo" or (config.mode is None and
            {"MainBot", "LibraryBot", "OfflineBot"} <= set(config.bots)):
        raise ValueError("不自动接管演示计划中的 Bot，请使用独立真实计划文件")


def managed_names(config):
    return [name for name, plan in config.bots.items() if plan.managed]


def coordinate(backend, engine, config, personas=None, now=None, on_stopped=None):
    now = local_now(config) if now is None else now
    names = managed_names(config)
    backend.manage(names)
    engine.applied = {name: games for name, games in engine.applied.items() if name in names}
    engine.decisions = {name: decision for name, decision in engine.decisions.items() if name in names}
    statuses = {}
    for name in names:
        try:
            state = backend.refresh(name)
            statuses[name] = state["BotConfig"].get("OnlineStatus")
            actual = tuple(sorted(state["BotConfig"].get("GamesPlayedWhileIdle", [])))
            if (not state.get("IsConnectedAndLoggedOn") or engine.applied.get(name) != actual
                    or (state.get("CardsFarmer") or {}).get("Paused") is False
                    or not int(state["BotConfig"].get("FarmingPreferences", 0)) & 1):
                engine.invalidate(name)
            engine.tick(Config(timezone=config.timezone, bots={name: config.bots[name]}), now)
            if personas and name in personas:
                try:
                    statuses[name] = backend.set_persona(name, personas[name])
                except Exception:
                    engine.decisions[name].error = "Steam 状态尚未确认，计划协调已单独执行"
            # Scheduler clients may raise exceptions containing server data. Keep only
            # a fixed message in UI snapshots; transport/config contents stay local.
            if engine.decisions[name].error:
                decision = engine.decisions[name]
                missing = set(decision.games) - {game.app_id for game in backend.bots[name].library}
                if backend.bots[name].online and name in backend.loaded_libraries and missing:
                    ids = '、'.join(str(app_id) for app_id in sorted(missing))
                    decision.error = f"计划等待游戏库确认。请核对 AppID {ids}，本时段保留全部 {len(decision.games)} 款。"
                else:
                    decision.error = "ASF 操作未确认，请检查本机连接、登录状态和游戏库后重试"
        except Exception as error:
            backend.bots[name].online = False
            engine.invalidate(name)
            decision = occurrence(config.bots[name], now)
            decision.error = account_read_error(error)
            engine.decisions[name] = decision
        if on_stopped:
            decision = engine.decisions[name]
            if not decision.error and not decision.games and not backend.bots[name].games:
                on_stopped(name)
    return deepcopy(backend.bots), deepcopy(engine.decisions), dict(backend.library_errors), statuses
