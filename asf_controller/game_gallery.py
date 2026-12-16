"""封面游戏库：搜索与勾选保存在 AppID 上，后台资料仅补充呈现。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QObject, Signal, QSize, QRect, QRectF, QPointF, Qt, QTimer, QModelIndex, QPersistentModelIndex
from PySide6.QtGui import (QColor, QPainter, QPainterPath, QPixmap, QImageReader, QTransform, QPen,
                           QRadialGradient, QLinearGradient, QKeySequence, QShortcut)
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QStyledItemDelegate, QStyle, QAbstractItemView, QDialogButtonBox, QCheckBox, QPushButton)

from .game_media import GameMediaCache
from . import theme

APP_ID = Qt.ItemDataRole.UserRole
MEDIA = int(APP_ID) + 1
NAME = int(APP_ID) + 2
ORIGINAL_NAME = int(APP_ID) + 3


class MediaService(QObject):
    ready = Signal(int, object)

    def __init__(self, parent=None, cache=None):
        super().__init__(parent)
        self.cache = cache or GameMediaCache()
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='game-art')
        self.pending = set()
        self.closed = False
        self.ready.connect(self.delivered)

    def delivered(self, app_id, media):
        self.pending.discard(app_id)

    def request(self, app_id, name, force=False):
        if self.closed or app_id in self.pending or len(self.pending) >= 4:
            return False
        self.pending.add(app_id)
        future = self.executor.submit(self.cache.load, app_id, name, force)
        def completed(done):
            try:
                result = done.result()
            except Exception:
                result = self.cache.cached(app_id)
                result.error = '资料暂不可用，保留原有游戏'
            try:
                self.ready.emit(app_id, result)
            except RuntimeError:
                pass
        future.add_done_callback(completed)
        return True

    def shutdown(self):
        self.closed = True
        self.executor.shutdown(wait=False, cancel_futures=True)


def thumbnail(path):
    if not path:
        return QPixmap()
    reader = QImageReader(path)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 16_000_000:
        return QPixmap()
    reader.setScaledSize(size.scaled(QSize(360, 540), Qt.AspectRatioMode.KeepAspectRatio))
    return QPixmap.fromImage(reader.read())


class CoverDelegate(QStyledItemDelegate):
    """封面卡：悬停时整张卡片随光标做 3D 透视倾斜，封面上浮并带镜面高光。"""
    MAX_TILT = 9.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmaps = {}
        self.view = parent
        self.hovered = None
        self.pointer = QPointF()
        self.motion_enabled = True
        if parent is not None:
            parent.setMouseTracking(True)
            parent.viewport().setMouseTracking(True)
            parent.viewport().installEventFilter(self)

    def eventFilter(self, watched, event):
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.MouseMove:
            index = self.view.indexAt(event.position().toPoint())
            previous = self.hovered
            self.hovered = QPersistentModelIndex(index) if index.isValid() else None
            self.pointer = event.position()
            for target in (previous, self.hovered):
                if target is not None and target.isValid():
                    watched.update(self.view.visualRect(QModelIndex(target)).adjusted(-8, -8, 8, 8))
        elif event.type() == QEvent.Type.Leave and self.hovered is not None:
            previous, self.hovered = self.hovered, None
            if previous.isValid():
                watched.update(self.view.visualRect(QModelIndex(previous)).adjusted(-8, -8, 8, 8))
        return False

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = option.rect.adjusted(7, 7, -7, -7)
        checked = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        hovered = self.motion_enabled and self.hovered is not None and QModelIndex(self.hovered) == index
        if hovered:
            center = QPointF(rect.center())
            x = (self.pointer.x() - rect.left()) / max(1, rect.width())
            y = (self.pointer.y() - rect.top()) / max(1, rect.height())
            transform = QTransform()
            transform.translate(center.x(), center.y())
            transform.rotate(-(min(1, max(0, y)) - .5) * 2 * self.MAX_TILT * .7, Qt.Axis.XAxis)
            transform.rotate((min(1, max(0, x)) - .5) * 2 * self.MAX_TILT, Qt.Axis.YAxis)
            transform.scale(1.03, 1.03)
            transform.translate(-center.x(), -center.y())
            painter.setTransform(transform, True)
            glow = QRadialGradient(QPointF(rect.center()), rect.width() * .9)
            glow.setColorAt(0, QColor(141, 125, 255, 70))
            glow.setColorAt(1, QColor(141, 125, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawRoundedRect(QRectF(rect).adjusted(-6, -4, 6, 10), 18, 18)
        painter.setPen(QPen(QColor(theme.CARD_ON_LINE if checked else theme.COVER_LINE), 1.4 if checked else 1))
        painter.setBrush(QColor(theme.COVER_ON_BG if checked else theme.COVER_BG))
        painter.drawRoundedRect(rect, 16, 16)
        cover = QRect(rect.x()+9, rect.y()+9, rect.width()-18, 218)
        media = index.data(MEDIA)
        path = media.cover if media else ''
        if path not in self.pixmaps:
            self.pixmaps[path] = thumbnail(path)
        pixmap = self.pixmaps[path]
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(cover), 11, 11)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(cover, QColor(theme.COVER_EMPTY))
        if not pixmap.isNull():
            scaled = pixmap.scaled(cover.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(cover.x()+(cover.width()-scaled.width())//2, cover.y()+(cover.height()-scaled.height())//2, scaled)
        else:
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(cover, Qt.AlignmentFlag.AlignCenter, 'GAME\n'+str(index.data(APP_ID)))
        if hovered:
            sheen = QRadialGradient(self.pointer, cover.width() * .9)
            sheen.setColorAt(0, QColor(255, 255, 255, 60))
            sheen.setColorAt(1, QColor(255, 255, 255, 0))
            painter.fillRect(cover, sheen)
        if checked:
            badge = QRectF(cover.right() - 32, cover.top() + 8, 24, 24)
            fill = QLinearGradient(badge.topLeft(), badge.bottomRight())
            fill.setColorAt(0, QColor('#7d8cff'))
            fill.setColorAt(1, QColor('#9a7bf5'))
            painter.setPen(QPen(QColor(255, 255, 255, 120), 1))
            painter.setBrush(fill)
            painter.drawEllipse(badge)
            painter.setPen(QPen(QColor('#ffffff'), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPolyline([QPointF(badge.left()+7, badge.center().y()), QPointF(badge.left()+10.5, badge.bottom()-7.5),
                                  QPointF(badge.right()-6.5, badge.top()+8)])
        painter.restore()
        painter.setPen(QColor(theme.TEXT))
        name_rect = QRect(rect.x()+12, cover.bottom()+11, rect.width()-24, 40)
        painter.drawText(name_rect, Qt.TextFlag.TextWordWrap, str(index.data(NAME)))
        painter.setPen(QColor(theme.COVER_SELECTED if checked else theme.MUTED))
        painter.drawText(QRect(rect.x()+12, rect.bottom()-26, rect.width()-24, 18),
                         Qt.AlignmentFlag.AlignLeft, '✓ 已选择' if checked else f'AppID {index.data(APP_ID)}')
        if option.state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QPen(QColor(theme.ACCENT), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(rect).adjusted(-2, -2, 2, 2), 17, 17)
        painter.restore()

    def editorEvent(self, event, model, option, index):
        from PySide6.QtCore import QEvent
        toggle = event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
        toggle = toggle or (event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return))
        if toggle:
            current = index.data(Qt.ItemDataRole.CheckStateRole)
            model.setData(index, Qt.CheckState.Unchecked if current == Qt.CheckState.Checked.value else Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
            return True
        return False

    def sizeHint(self, option, index):
        return QSize(184, 314)


class GameSearch(QLineEdit):
    """Search is live. Don't propagate Return to the enclosing dialog's Save button."""

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()


class GameGallery(QDialog):
    def __init__(self, library, selected, parent=None, service=None):
        super().__init__(parent)
        self.setWindowTitle('选择游戏 · 封面游戏库')
        self.setStyleSheet(theme.stylesheet())
        self.resize(980, 760)
        self.setMinimumSize(680, 540)
        self.service = service
        self.items = {}
        self.requested = set()
        self.force_ids = set()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        title = QLabel('封面游戏库')
        title.setObjectName('Title')
        title.setWordWrap(True)
        layout.addWidget(title)
        bar = QHBoxLayout()
        self.search = GameSearch()
        self.search.setClearButtonEnabled(True)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self.search.setFocus)
        self.search.setPlaceholderText('搜索游戏名、原名称或 AppID…')
        self.search.textChanged.connect(self.filter_items)
        bar.addWidget(self.search, 1)
        self.only_selected = QCheckBox('只看已选')
        self.only_selected.toggled.connect(self.filter_items)
        bar.addWidget(self.only_selected)
        refresh = QPushButton('更新封面与名称')
        refresh.clicked.connect(self.refresh_visible)
        refresh.setEnabled(service is not None)
        bar.addWidget(refresh)
        layout.addLayout(bar)
        self.empty = QLabel("没有匹配的游戏。请更换关键词，或取消“只看已选”。")
        self.empty.setVisible(not library)
        layout.addWidget(self.empty)
        self.games = QListWidget()
        self.games.setViewMode(QListWidget.ViewMode.IconMode)
        self.games.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.games.setMovement(QListWidget.Movement.Static)
        self.games.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.games.setGridSize(QSize(188, 320))
        self.games.setSpacing(3)
        self.delegate = CoverDelegate(self.games)
        self.games.setItemDelegate(self.delegate)
        self.games.setStyleSheet('QListWidget { background: transparent; border: none; }')
        for game in sorted(library, key=lambda g: g.name.casefold()):
            media = service.cache.cached(game.app_id) if service else None
            item = QListWidgetItem()
            item.setData(APP_ID, game.app_id)
            item.setData(NAME, media.name if media and media.name else game.name)
            item.setData(ORIGINAL_NAME, game.name)
            item.setData(MEDIA, media)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if game.app_id in selected else Qt.CheckState.Unchecked)
            item.setToolTip(f'{game.name}\nAppID {game.app_id}')
            self.games.addItem(item)
            self.items[game.app_id] = item
        layout.addWidget(self.games, 1)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        note = QLabel('封面和名称按需取自 Steam 官方并缓存在本机；只发送 AppID，不发送 Bot、账号或计划。' if service else '离线游戏库 · 封面不可用时仍可搜索与选择游戏。')
        note.setWordWrap(True)
        note.setObjectName('Muted')
        layout.addWidget(note)
        buttons = QDialogButtonBox()
        self.confirm = buttons.addButton('使用所选游戏', QDialogButtonBox.ButtonRole.AcceptRole)
        self.confirm.setObjectName('Primary')
        buttons.addButton('取消', QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.games.itemChanged.connect(self.changed)
        self.games.verticalScrollBar().valueChanged.connect(lambda: self.load_visible())
        if service:
            service.ready.connect(self.media_ready)
        self.changed()
        QTimer.singleShot(0, self.load_visible)

    def selected(self):
        return {app_id for app_id, item in self.items.items() if item.checkState() == Qt.CheckState.Checked}

    def changed(self, *args):
        count = len(self.selected())
        tip = f"请取消选择 {count - 32} 款后再确认" if count > 32 else "最多 32 款 · 搜索不会清除已选游戏"
        self.hint.setText(f"已选择 {count} 款 · {tip}")
        self.confirm.setEnabled(1 <= count <= 32)
        if self.only_selected.isChecked():
            self.filter_items()

    def filter_items(self, *args):
        query = self.search.text().strip().casefold()
        only = self.only_selected.isChecked()
        any_visible = False
        for app_id, item in self.items.items():
            text = f'{item.data(NAME)} {item.data(ORIGINAL_NAME)} {app_id}'.casefold()
            visible = query in text and (not only or item.checkState() == Qt.CheckState.Checked)
            item.setHidden(not visible)
            any_visible |= visible
        self.empty.setVisible(not any_visible)
        QTimer.singleShot(0, self.load_visible)

    def load_visible(self):
        if not self.service or not self.isVisible():
            return
        viewport = self.games.viewport().rect()
        for app_id, item in self.items.items():
            if item.isHidden() or not self.games.visualItemRect(item).intersects(viewport) or app_id in self.requested:
                continue
            if self.service.request(app_id, item.data(ORIGINAL_NAME), app_id in self.force_ids):
                self.requested.add(app_id)
                self.force_ids.discard(app_id)

    def media_ready(self, app_id, media):
        if app_id not in self.items:
            return
        item = self.items[app_id]
        with QSignalBlocker(self.games):
            item.setData(MEDIA, media)
            if media.name:
                item.setData(NAME, media.name)
            item.setToolTip(f'{item.data(NAME)}\nAppID {app_id}' + (f'\n{media.error}' if media.error else ''))
        self.delegate.pixmaps.pop(media.cover, None)
        if media.name and self.search.text().strip():
            self.filter_items()
        else:
            QTimer.singleShot(0, self.load_visible)
        self.games.viewport().update()

    def refresh_visible(self):
        viewport = self.games.viewport().rect()
        for app_id, item in self.items.items():
            if not item.isHidden() and self.games.visualItemRect(item).intersects(viewport):
                self.requested.discard(app_id)
                self.force_ids.add(app_id)
        self.load_visible()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'games'):
            QTimer.singleShot(0, self.load_visible)

    def done(self, result):
        if self.service:
            try:
                self.service.ready.disconnect(self.media_ready)
            except RuntimeError:
                pass
        super().done(result)
