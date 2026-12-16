"""无显示器时运行：QT_QPA_PLATFORM=offscreen python tests/gui_smoke.py。"""
from pathlib import Path
import tempfile
from time import monotonic

from PySide6.QtCore import QDateTime, QDate, QTime, Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtCore import QAbstractAnimation

from asf_controller.mock import demo_config
from asf_controller.storage import ConfigStore
from asf_controller.ui import MainWindow, ScheduleDialog
from asf_controller.theme import apply_theme


def wait_until(predicate, timeout=2):
    """Keep processing Qt events until the animation ends, even on a busy runner."""
    deadline = monotonic() + timeout
    while not predicate() and monotonic() < deadline:
        QTest.qWait(10)


app = QApplication([])
# Windows 的 offscreen 插件不自动枚举系统字体；显式载入以便检查中文截图。
font_path = Path("C:/Windows/Fonts/msyh.ttc")
if font_path.exists():
    font_id = QFontDatabase.addApplicationFont(str(font_path))
    families = QFontDatabase.applicationFontFamilies(font_id)
    if families:
        app.setFont(QFont(families[0], 10))
apply_theme(app)
with tempfile.TemporaryDirectory() as directory:
    store = ConfigStore(Path(directory) / "schedules.json")
    store.save(demo_config())
    window = MainWindow(store.load(), store)
    window.show()
    app.processEvents()
    # 快速连续切页不会留下遮罩，也不会延迟实际目标页的切换。
    for index in (1, 2, 0, 2, 1, 0):
        window.nav_group.buttons()[index].click()
        assert window.pages.currentIndex() == index
    wait_until(lambda: window.pages.transition.state() == QAbstractAnimation.State.Stopped)
    assert window.pages.overlay.isHidden()
    assert window.pages.transition.state() == QAbstractAnimation.State.Stopped
    # 点击反馈不阻塞操作，减少动效后连同新生成的计划按钮一起关闭。
    nav_button = window.nav_group.buttons()[1]
    QTest.mousePress(nav_button, Qt.MouseButton.LeftButton)
    assert nav_button.ripple_animation.state() == QAbstractAnimation.State.Running
    QTest.mouseRelease(nav_button, Qt.MouseButton.LeftButton)
    assert window.pages.currentIndex() == 1
    window.motion_toggle.setChecked(False)
    assert window.pages.overlay.isHidden()
    window.show_page(2)
    assert window.pages.transition.state() == QAbstractAnimation.State.Stopped
    window.select_bot("LibraryBot")
    from asf_controller.visuals import MotionButton
    assert all(not b.motion_enabled for b in window.plan_panel.findChildren(MotionButton))
    window.motion_toggle.setChecked(True)
    window.select_bot("MainBot")
    window.show_page(0)
    window.simulate.setChecked(True)
    window.sim_time.setDateTime(QDateTime(QDate(2026, 10, 21), QTime(9, 30)))
    window.check()
    assert window.client.bots["MainBot"].games == (570,)
    assert "模拟挂机中" == window.current_status.text()
    assert window.progress.value() == 250  # 09:30 位于两小时计划的四分之一
    plan = window.config.bots["MainBot"]
    editor = ScheduleDialog(window.client.bots["MainBot"], plan.schedules[0], window)
    assert editor.save_button.isEnabled()
    editor.start.setTime(QTime(0, 45))
    assert not editor.save_button.isEnabled() and "23:00 – 次日 01:00" in editor.conflict.text()
    editor.enabled.setChecked(False)
    assert editor.save_button.isEnabled()
    editor.enabled.setChecked(True)
    editor.start.setTime(QTime(1, 0))
    assert editor.save_button.isEnabled() and not editor.conflict.text()
    editor.reject()
    assert plan.schedules[0].start == "09:00"
    # 导航切换独立页面，其他页面的控件不可见；共享账号选择保持同步。
    assert window.pages.currentIndex() == 0
    assert not window.plan_panel.isVisible() and not window.tools.isVisible()
    window.nav_group.buttons()[1].click()
    app.processEvents()
    assert window.pages.currentIndex() == 1 and window.plan_panel.isVisible()
    assert not window.status_card.isVisible() and not window.tools.isVisible()
    window.account_selector.setCurrentText("LibraryBot")
    assert window.selected_name() == "LibraryBot"
    assert "LibraryBot" in window.plan_caption.text()
    window.account_selector.setCurrentText("MainBot")
    # 点击时间轴打开对应计划；跨午夜的两段指向同一个实际索引。
    edits = []
    original_edit = window.edit_schedule
    window.edit_schedule = lambda **kwargs: edits.append(kwargs["index"])
    bands = list(window.timeline.bands())
    for index, schedule, rect in bands:
        QTest.mouseClick(window.timeline, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
        assert edits[-1] == index
    assert len(bands) == 3
    window.edit_schedule = original_edit
    # 请求失败期间继续显示计划进度，但明确提示未执行；恢复后立即重试。
    window.failure.setChecked(True)
    window.change_mock()
    assert window.current_status.text() == "连接遇到问题"
    assert not window.error.isHidden()
    assert "尚未成功执行" in window.timing.text()
    window.failure.setChecked(False)
    window.change_mock()
    assert window.current_status.text() == "模拟挂机中"
    assert window.error.isHidden()
    window.sim_time.setDateTime(QDateTime(QDate(2026, 10, 21), QTime(11, 0)))
    assert window.client.bots["MainBot"].games == ()
    window.bot_cards["LibraryBot"].click()
    app.processEvents()
    assert window.selected_name() == "LibraryBot"
    dialog = ScheduleDialog(window.client.bots["LibraryBot"], parent=window)
    dialog.games.item(0).setCheckState(Qt.CheckState.Checked)
    candidate = store.load()
    candidate.bots["LibraryBot"].schedules.append(dialog.value())
    assert window.commit(candidate)
    assert len(store.load().bots["LibraryBot"].schedules) == 2
    window.toggle_schedule(1, False)
    assert not store.load().bots["LibraryBot"].schedules[1].enabled
    assert window.schedule_badges[window.config.bots["LibraryBot"].schedules[1].id].text() == "已暂停"
    window.select_bot("OfflineBot")
    assert window.schedule_container.count() == 1  # 新手空状态
    window.select_bot("MainBot")
    window.try_demo()
    assert window.client.bots["MainBot"].games == (570,)
    window.sim_time.setDateTime(QDateTime(QDate(2026, 10, 21), QTime(9, 30)))
    window.show_page(0)
    window.scroll.verticalScrollBar().setValue(0)
    QTest.qWait(360)
    window.grab().save(str(Path(__file__).resolve().parent.parent / "preview.png"))
    dialog.show()
    app.processEvents()
    dialog.grab().save(str(Path(__file__).resolve().parent.parent / "preview-editor.png"))
    dialog.close()
    window.show_page(1)
    QTest.qWait(280)
    window.grab().save(str(Path(__file__).resolve().parent.parent / "preview-plans.png"))
    window.nav_group.buttons()[2].click()
    app.processEvents()
    assert window.pages.currentIndex() == 2 and window.tools.isVisible()
    assert not window.plan_panel.isVisible() and not window.status_card.isVisible()
    window.account_selector.setCurrentText("OfflineBot")
    assert not window.online.isChecked()
    window.account_selector.setCurrentText("MainBot")
    QTest.qWait(280)
    window.grab().save(str(Path(__file__).resolve().parent.parent / "preview-settings.png"))
    window.resize(1000, 700)
    for index in range(3):
        window.show_page(index)
        app.processEvents()
        assert window.scroll.widget().width() <= window.scroll.viewport().width(), "小窗口不能横向裁切"
    window.show_page(0)
    window.scroll.verticalScrollBar().setValue(0)
    QTest.qWait(280)
    window.grab().save(str(Path(__file__).resolve().parent.parent / "preview-small.png"))
    window.manual_check()
    assert not window.notice.isHidden()
    assert "检查完成" in window.notice.text()
    window.notice.dismiss()
    wait_until(window.notice.isHidden)
    assert window.notice.isHidden()
    # 外观切换：即时生效，偏好合并保存到临时数据目录，不覆盖其他字段。
    import os
    from asf_controller import theme
    from asf_controller.preferences import read_preferences, update_preferences
    os.environ["ASFMANAGER_DATA_DIR"] = str(Path(directory) / "data")
    update_preferences({"asf_path": "/keep/me"})
    assert theme.resolved == "dark"
    window.resize(1320, 960)
    window.appearance_buttons["light"].click()
    assert theme.mode == "light" and theme.resolved == "light"
    assert read_preferences() == {"asf_path": "/keep/me", "appearance": "light"}
    assert theme.PAGE in window.styleSheet() and "浅色" in window.notice.text()
    assert window.appearance_buttons["light"].isChecked()
    window.show_page(0)
    window.scroll.verticalScrollBar().setValue(0)
    QTest.qWait(700)
    window.grab().save(str(Path(__file__).resolve().parent.parent / "preview-light.png"))
    window.appearance_buttons["system"].click()
    assert theme.mode == "system" and theme.resolved in ("dark", "light")
    window.appearance_buttons["dark"].click()
    assert theme.resolved == "dark" and read_preferences()["appearance"] == "dark"
    del os.environ["ASFMANAGER_DATA_DIR"]
    window.close()
print("GUI smoke passed: motion, rapid navigation, reduced motion, notices, shared account, timeline, recovery, save, demo, small window, appearance")
