"""封面选择器交互验收；仅本机测试图片，不访问网络。"""
from pathlib import Path
from types import SimpleNamespace
import tempfile

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget, QDialog

from asf_controller.game_media import GameMediaCache
from asf_controller.game_gallery import GameGallery, MediaService
from asf_controller.mock import Bot, Game
from asf_controller.models import Schedule
from asf_controller.ui import ScheduleDialog
from asf_controller.theme import apply_theme

app = QApplication([])
apply_theme(app)
with tempfile.TemporaryDirectory() as directory:
    service = MediaService(cache=GameMediaCache(directory))
    service.closed = True  # Read cached local assets, forbid all network scheduling.
    library = [Game(i, f'Original Game {i}') for i in range(1, 41)]
    image = QImage(120, 180, QImage.Format.Format_RGB32)
    image.fill(QColor('#7484e7'))
    image.save(str(Path(directory)/'cover.png'))
    cache_dir = Path(directory)/'1'
    cache_dir.mkdir()
    (cache_dir/'cover.img').write_bytes((Path(directory)/'cover.png').read_bytes())
    (cache_dir/'info.json').write_text('{"name":"本地化游戏一","fetched_at":"2026-10-21"}')
    gallery = GameGallery(library, {1, 2}, service=service)
    gallery.show()
    QTest.qWait(100)
    assert gallery.selected() == {1, 2}
    gallery.search.setText("no-such-match")
    QTest.keyClick(gallery.search, Qt.Key.Key_Return)
    assert gallery.isVisible() and gallery.empty.isVisible()
    gallery.search.setText('本地化')
    assert not gallery.items[1].isHidden() and gallery.items[2].isHidden()
    assert gallery.selected() == {1, 2}
    gallery.search.setText('Original Game 1')
    assert not gallery.items[1].isHidden()
    gallery.search.clear()
    gallery.only_selected.setChecked(True)
    assert gallery.items[3].isHidden()
    gallery.only_selected.setChecked(False)
    rect = gallery.games.visualItemRect(gallery.items[1])
    QTest.mouseClick(gallery.games.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    assert 1 not in gallery.selected()
    gallery.games.setCurrentItem(gallery.items[1])
    QTest.keyClick(gallery.games, Qt.Key.Key_Space)
    assert 1 in gallery.selected()
    for i in range(1, 34):
        gallery.items[i].setCheckState(Qt.CheckState.Checked)
    assert not gallery.confirm.isEnabled()
    gallery.reject()
    parent = QWidget()
    parent.media_service = service
    bot = Bot('IdleBot', 'Local', '', library)
    editor = ScheduleDialog(bot, Schedule('09:00', '11:00', [1, 2], display_game=2), parent)
    editor.show()
    QTest.qWait(100)
    assert editor.value().display_game == 2
    assert '运行全部所选游戏' in editor.display_hint.text() and '首位' in editor.display_hint.text()
    editor.only_selected.setChecked(True)
    assert editor.game_items[3].isHidden()
    editor.search.setText("no-such-match")
    assert editor.empty.isVisible() and editor.value().games == [1, 2]
    QTest.keyClick(editor.search, Qt.Key.Key_Return)
    assert editor.isVisible()
    editor.reset_filter.click()
    assert not editor.only_selected.isChecked() and not editor.empty.isVisible()
    service.ready.emit(2, SimpleNamespace(name="更新名称", icon=None))
    assert editor.value().display_game == 2 and '更新名称' in editor.display_combo.currentText()
    editor.search.setText('Original Game 2')
    assert not editor.game_items[2].isHidden()
    editor.search.setText('2')
    assert editor.value().games == [1, 2]
    editor.search.clear()
    # Canceling the gallery must preserve both selection and specific display mode.
    QTimer.singleShot(30, lambda: QApplication.activeModalWidget().reject())
    editor.open_gallery()
    assert editor.value().games == [1, 2] and editor.value().display_game == 2
    # Accepting a new gallery selection updates the editor without losing its times.
    def accept_gallery():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, GameGallery)
        for app_id, item in dialog.items.items():
            item.setCheckState(Qt.CheckState.Checked if app_id == 3 else Qt.CheckState.Unchecked)
        dialog.accept()
    QTimer.singleShot(30, accept_gallery)
    editor.open_gallery()
    assert editor.value().games == [3] and editor.value().display_game is None
    assert editor.value().start == '09:00' and editor.value().end == '11:00'
    index = editor.display_combo.findData(3)
    editor.display_combo.setCurrentIndex(index)
    assert editor.value().display_game == 3
    editor.grab().save('preview-gallery-editor.png')
    editor.only_selected.setChecked(True)
    editor.game_items[3].setCheckState(Qt.CheckState.Unchecked)
    assert editor.empty.isVisible() and not editor.save_button.isEnabled()
    assert editor.value().display_game is None
    editor.close()
    gallery = GameGallery(library[:6], {1, 2}, service=service)
    gallery.resize(800, 650)
    gallery.show()
    QTest.qWait(100)
    gallery.grab().save('preview-gallery.png')
    gallery.close()
    service.shutdown()
print('Gallery smoke passed: cover cards, search aliases, persistent checks, keyboard, max count, cancel, apply, display game')
