"""安装验收：临时演示计划 + 只读真实连接，不输出账号或凭据。"""
from copy import deepcopy
import json
from pathlib import Path
import tempfile


def verify_install(app, report_path):
    from PySide6.QtCore import QDateTime, QTime, Qt
    from PySide6.QtTest import QTest
    from .app_paths import data_dir
    from .bot_control import managed_names, validate_live_config
    from .ipc import LocalASF
    from .mock import demo_config
    from .storage import ConfigStore
    from .ui import MainWindow, ScheduleDialog
    from .game_gallery import GameGallery

    report = {"application": app.applicationDisplayName(), "checks": {}}
    checks = report["checks"]
    checks["application_icon"] = not app.windowIcon().isNull()
    try:
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory) / "demo.json")
            store.save(demo_config())
            window = MainWindow(store.load(), store)
            window.show()
            QTest.qWait(150)
            window.select_bot("MainBot")
            editor = ScheduleDialog(window.client.bots["MainBot"], None, window)
            editor.start.setTime(QTime(16, 0))
            editor.end.setTime(QTime(17, 0))
            editor.games.item(0).setCheckState(Qt.CheckState.Checked)
            app_id = editor.games.item(0).data(Qt.ItemDataRole.UserRole)
            editor.display_combo.setCurrentIndex(editor.display_combo.findData(app_id))
            schedule = editor.value()
            checks['display_game_selection'] = schedule.display_game == app_id
            gallery = GameGallery(window.client.bots['MainBot'].library, {app_id}, editor)
            gallery.show()
            QTest.qWait(50)
            gallery.search.setText(str(app_id))
            checks['cover_gallery_search_and_selection'] = gallery.selected() == {app_id} and gallery.confirm.isEnabled()
            gallery.reject()
            config = deepcopy(window.config)
            config.bots["MainBot"].schedules.append(schedule)
            assert window.commit(config)
            assert store.load().bots["MainBot"].schedules[-1].games == schedule.games
            checks["time_game_edit_and_persistence"] = True
            window.simulate.setChecked(True)
            for hour, minute, expected in ((16, 30, tuple(schedule.games)), (17, 0, ())):
                window.sim_time.setDateTime(QDateTime(2026, 10, 21, hour, minute, 0))
                window.check()
                assert window.client.bots["MainBot"].games == expected
            checks["schedule_start_and_end"] = True
            window.sim_time.setDateTime(QDateTime(2026, 10, 21, 23, 30, 0))
            window.check()
            assert window.client.bots["MainBot"].games == (620,)
            checks["overnight_schedule"] = True
            for page in (0, 1, 2, 0):
                window.show_page(page)
            checks["page_navigation"] = True
            editor.close()
            window.close()
        # A diagnostic must never start ASF, pick an implicit Bot or enable public feedback.
        plan = ConfigStore(data_dir() / "schedules-idlebot.json").load()
        validate_live_config(plan)
        names = managed_names(plan)
        client = LocalASF()
        client.manage(names)
        report["managed_count"] = len(names)
        connected = 0
        for name in names:
            state = client.refresh(name)
            if not isinstance(state.get("IsConnectedAndLoggedOn"), bool):
                raise ValueError("账号状态无效")
            connected += int(client.bots[name].online)
        report["connected_count"] = connected
        checks["ipc_account_read"] = bool(names)
        if connected:
            checks["real_library_read"] = all(bot.library for bot in client.bots.values() if bot.online)
        report["passed"] = all(checks.values())
    except Exception as error:
        report["passed"] = False
        report["error_type"] = type(error).__name__
    Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["passed"] else 1
