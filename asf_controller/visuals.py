"""Qt 原生动效组件；不依赖网络图片或 WebView。

交互语言：
- 磁吸：按钮被光标轻微吸引，内部光斑跟随光标；
- 液态：按下时扩散带波动边缘的液滴，导航指示器在项之间拉伸流动，进度条为流动波面；
- 3D 视差：主视觉与账号卡片按光标透视倾斜，前景文字与背景层反向位移。
所有动效都可通过 set_motion_enabled(False) 关闭，隐藏时停止计时器。
"""
import math
import time

from PySide6.QtCore import (QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal, QVariantAnimation,
                            QPropertyAnimation, QParallelAnimationGroup, QEasingCurve, QTimer, QEvent)
from PySide6.QtGui import (QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient, QTransform)
from PySide6.QtWidgets import (QFrame, QWidget, QToolTip, QPushButton, QStackedWidget, QProgressBar,
                               QLabel, QGraphicsOpacityEffect, QStyle, QStyleOptionButton)

from . import theme
from .theme import qcolor


def _lerp(a, b, t):
    return a + (b - a) * t


def _rounded(rect, radius):
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def _liquid_path(center, radius, phase, wobble=0.07, lobes=5):
    """边缘带轻微波动的圆，用于液滴和光斑。"""
    path = QPainterPath()
    steps = 48
    for step in range(steps + 1):
        angle = step / steps * math.tau
        r = radius * (1 + wobble * math.sin(angle * lobes + phase) + wobble * .5 * math.sin(angle * 3 - phase * 1.3))
        point = QPointF(center.x() + math.cos(angle) * r, center.y() + math.sin(angle) * r)
        path.moveTo(point) if step == 0 else path.lineTo(point)
    path.closeSubpath()
    return path


class _Spring:
    """临界阻尼弹簧，用于平滑跟随光标，帧率无关。"""
    def __init__(self, value=0.0, stiffness=170.0, damping=22.0):
        self.value = value
        self.target = value
        self.velocity = 0.0
        self.stiffness, self.damping = stiffness, damping

    def step(self, dt):
        force = (self.target - self.value) * self.stiffness - self.velocity * self.damping
        self.velocity += force * dt
        self.value += self.velocity * dt
        return abs(self.target - self.value) > 1e-3 or abs(self.velocity) > 1e-3

    def snap(self, value):
        self.value = self.target = value
        self.velocity = 0.0


class _Ticker:
    """共享 60fps 节拍，没有订阅者时自动停止。"""
    _timer = None
    _clients = set()
    _last = 0.0

    @classmethod
    def add(cls, client):
        if cls._timer is None:
            from PySide6.QtCore import QCoreApplication
            cls._timer = QTimer(QCoreApplication.instance())
            cls._timer.destroyed.connect(cls._reset)
            cls._timer.setTimerType(Qt.TimerType.PreciseTimer)
            cls._timer.timeout.connect(cls._tick)
        cls._clients.add(client)
        if not cls._timer.isActive():
            cls._last = time.perf_counter()
            cls._timer.start(16)

    @classmethod
    def _reset(cls, *args):
        cls._timer = None
        cls._clients = set()

    @classmethod
    def remove(cls, client):
        cls._clients.discard(client)
        if not cls._clients and cls._timer is not None:
            cls._timer.stop()

    @classmethod
    def _tick(cls):
        now = time.perf_counter()
        dt = min(.05, max(.001, now - cls._last))
        cls._last = now
        for client in list(cls._clients):
            try:
                keep = client.tick(dt)
            except RuntimeError:  # 底层 C++ 对象已销毁
                keep = False
            if not keep:
                cls._clients.discard(client)
        if not cls._clients:
            cls._timer.stop()


class MotionButton(QPushButton):
    """磁吸按钮：光标靠近时轻微吸附，内部光斑跟随，按下扩散液滴。

    不推迟 clicked 信号，也不移动布局：位移只发生在自绘层内。
    """
    def __init__(self, text=""):
        super().__init__(text)
        self.motion_enabled = True
        self.magnet = 3.0          # 最大吸附位移（像素），同时作为绘制留白
        self.ripple = 1.0
        self.ripple_origin = None
        self.press_origin = None
        self.pointer = None
        self.offset_x, self.offset_y = _Spring(), _Spring()
        self.glow = _Spring(stiffness=140, damping=20)
        self.ripple_animation = QVariantAnimation(self)
        self.ripple_animation.setDuration(520)
        self.ripple_animation.setStartValue(0.0)
        self.ripple_animation.setEndValue(1.0)
        self.ripple_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.ripple_animation.valueChanged.connect(self.update_ripple)
        self.pressed.connect(self.start_ripple)
        self.setMouseTracking(True)

    # ---- 动效开关 ----
    def set_motion_enabled(self, enabled):
        self.motion_enabled = enabled
        if not enabled:
            self.ripple_animation.stop()
            self.update_ripple(1.0)
            self.reset_motion()

    def reset_motion(self):
        for spring in (self.offset_x, self.offset_y, self.glow):
            spring.snap(0.0)
        _Ticker.remove(self)
        self.update()

    def tick(self, dt):
        moving = any([spring.step(dt) for spring in (self.offset_x, self.offset_y, self.glow)])
        self.update()
        return moving and self.isVisible()

    def kick(self):
        if self.motion_enabled and self.isVisible():
            _Ticker.add(self)

    # ---- 尺寸：为吸附位移预留留白 ----
    def margin(self):
        return int(self.magnet)

    def sizeHint(self):
        hint = super().sizeHint()
        return QSize(hint.width() + 2 * self.margin(), hint.height() + 2 * self.margin())

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        return QSize(hint.width() + 2 * self.margin(), hint.height() + 2 * self.margin())

    def hitButton(self, pos):
        return QRect(self.rect()).contains(pos)

    # ---- 波纹 ----
    def update_ripple(self, value):
        self.ripple = value
        self.update()

    def start_ripple(self):
        if self.motion_enabled:
            self.ripple_origin = self.press_origin or QPointF(self.rect().center())
            self.ripple_animation.stop()
            self.ripple_animation.start()

    # ---- 事件 ----
    def mousePressEvent(self, event):
        self.press_origin = event.position()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self.press_origin = None

    def mouseMoveEvent(self, event):
        self.pointer = event.position()
        if self.motion_enabled and self.isEnabled() and self.magnet:
            center = QPointF(self.rect().center())
            dx = (self.pointer.x() - center.x()) / max(1, self.width() / 2)
            dy = (self.pointer.y() - center.y()) / max(1, self.height() / 2)
            self.offset_x.target = max(-1, min(1, dx)) * self.magnet
            self.offset_y.target = max(-1, min(1, dy)) * self.magnet
            self.kick()
        elif self.motion_enabled:
            self.update()
        super().mouseMoveEvent(event)

    def enterEvent(self, event):
        if self.motion_enabled and self.isEnabled():
            self.glow.target = 1.0
            self.kick()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.pointer = None
        self.offset_x.target = self.offset_y.target = self.glow.target = 0.0
        if self.motion_enabled:
            self.kick()
        else:
            self.reset_motion()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self.ripple_animation.stop()
        self.ripple = 1.0
        self.press_origin = None
        self.pointer = None
        self.reset_motion()
        super().hideEvent(event)

    # ---- 绘制 ----
    def face_rect(self):
        m = self.margin()
        return QRectF(self.rect()).adjusted(m, m, -m, -m).translated(self.offset_x.value, self.offset_y.value)

    def face_radius(self):
        return {"Primary": 13, "Nav": 13, "Segment": 9}.get(self.objectName(), 12)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        face = self.face_rect()
        option.rect = face.toAlignedRect()
        self.style().drawControl(QStyle.ControlElement.CE_PushButton, option, painter, self)
        if not self.motion_enabled or not self.isEnabled():
            return
        painter.setClipPath(_rounded(face, self.face_radius()))
        painter.setPen(Qt.PenStyle.NoPen)
        primary = self.objectName() == "Primary"
        if self.glow.value > .01 and self.pointer is not None and self.objectName() != "Nav":
            spot = QRadialGradient(self.pointer, max(face.width(), face.height()) * .7)
            spot.setColorAt(0, qcolor("#ffffff", int((46 if primary else 30) * self.glow.value)))
            spot.setColorAt(1, qcolor("#ffffff", 0))
            painter.setBrush(spot)
            painter.drawRect(face)
        if self.ripple < 1:
            origin = self.ripple_origin or QPointF(self.rect().center())
            radius = max(face.width(), face.height()) * (.15 + 1.05 * self.ripple)
            alpha = int((90 if primary else 70) * (1 - self.ripple) ** 1.4)
            drop = QRadialGradient(origin, radius)
            drop.setColorAt(0, qcolor("#ffffff" if primary else theme.ACCENT, alpha))
            drop.setColorAt(.75, qcolor("#ffffff" if primary else theme.ACCENT, int(alpha * .55)))
            drop.setColorAt(1, qcolor(theme.ACCENT, 0))
            painter.setBrush(drop)
            painter.drawPath(_liquid_path(origin, radius, self.ripple * 9, wobble=.08 * (1 - self.ripple)))


class TiltCard(MotionButton):
    """可选中的 3D 视差卡片：背景板按光标透视倾斜，镜面高光跟随，内容反向轻移。"""
    MAX_TILT = 7.0

    def __init__(self, text=""):
        super().__init__(text)
        self.magnet = 0
        self.inset = 5
        self.tilt_x, self.tilt_y = _Spring(stiffness=120, damping=16), _Spring(stiffness=120, damping=16)
        self.lift = _Spring(stiffness=150, damping=18)
        self.light = QPointF(.5, 0)
        self.base_margins = None

    def margin(self):
        return 0

    def reset_motion(self):
        for spring in (getattr(self, "tilt_x", None), getattr(self, "tilt_y", None), getattr(self, "lift", None)):
            if spring:
                spring.snap(0.0)
        super().reset_motion()
        self.apply_parallax()

    def tick(self, dt):
        moving = any([spring.step(dt) for spring in (self.tilt_x, self.tilt_y, self.lift, self.glow)])
        self.apply_parallax()
        self.update()
        return moving and self.isVisible()

    def apply_parallax(self):
        layout = self.layout()
        if layout is None:
            return
        if self.base_margins is None:
            margins = layout.contentsMargins()
            self.base_margins = (margins.left(), margins.top(), margins.right(), margins.bottom())
        left, top, right, bottom = self.base_margins
        dx = round(self.tilt_y.value / self.MAX_TILT * 3)
        dy = round(-self.tilt_x.value / self.MAX_TILT * 3)
        current = layout.contentsMargins()
        if (current.left(), current.top()) != (left + dx, top + dy):
            layout.setContentsMargins(left + dx, top + dy, right - dx, bottom - dy)

    def mouseMoveEvent(self, event):
        if self.motion_enabled:
            x = event.position().x() / max(1, self.width())
            y = event.position().y() / max(1, self.height())
            self.light = QPointF(x, y)
            self.tilt_y.target = (x - .5) * 2 * self.MAX_TILT
            self.tilt_x.target = -(y - .5) * 2 * self.MAX_TILT * .7
            self.kick()
        super().mouseMoveEvent(event)

    def enterEvent(self, event):
        self.lift.target = 1.0
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.tilt_x.target = self.tilt_y.target = self.lift.target = 0.0
        super().leaveEvent(event)

    def plate_transform(self):
        center = QPointF(self.rect().center())
        transform = QTransform()
        transform.translate(center.x(), center.y())
        transform.rotate(self.tilt_x.value, Qt.Axis.XAxis)
        transform.rotate(self.tilt_y.value, Qt.Axis.YAxis)
        scale = 1 + .012 * self.lift.value
        transform.scale(scale, scale)
        transform.translate(-center.x(), -center.y())
        return transform

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        plate = QRectF(self.rect()).adjusted(self.inset, self.inset, -self.inset, -self.inset)
        painter.setTransform(self.plate_transform())
        checked = self.isChecked()
        lift = self.lift.value
        # 背板
        fill = QLinearGradient(plate.topLeft(), plate.bottomRight())
        if checked:
            fill.setColorAt(0, QColor(theme.CARD_ON_A))
            fill.setColorAt(1, QColor(theme.CARD_ON_B))
        else:
            top = qcolor(theme.SURFACE_2)
            fill.setColorAt(0, top.lighter(100 + int(12 * lift)) if theme.is_dark() else top)
            fill.setColorAt(1, QColor(theme.SURFACE))
        painter.setPen(QPen(qcolor(theme.CARD_ON_LINE if checked else theme.LINE_LIT, 230 if checked else 255), 1.4 if checked else 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(plate, 16, 16)
        painter.setClipPath(_rounded(plate, 16))
        # 镜面高光
        if self.motion_enabled and (lift > .01 or checked):
            light = QPointF(plate.left() + plate.width() * self.light.x(), plate.top() + plate.height() * self.light.y())
            if lift <= .01:
                light = QPointF(plate.right() - plate.width() * .15, plate.top())
            sheen = QRadialGradient(light, plate.width() * .75)
            sheen.setColorAt(0, qcolor(theme.SHEEN, int((70 if theme.is_dark() else 40) * max(lift, .45 if checked else 0))))
            sheen.setColorAt(1, qcolor(theme.SHEEN, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sheen)
            painter.drawRect(plate)
        if checked:
            bar = QLinearGradient(plate.topLeft(), plate.topRight())
            bar.setColorAt(0, qcolor(theme.ACCENT, 0))
            bar.setColorAt(.5, qcolor(theme.SHEEN, 220))
            bar.setColorAt(1, qcolor(theme.ACCENT, 0))
            painter.setPen(QPen(bar, 2))
            painter.drawLine(QPointF(plate.left() + 18, plate.top() + 1), QPointF(plate.right() - 18, plate.top() + 1))
        if self.ripple < 1 and self.motion_enabled:
            origin = self.ripple_origin or QPointF(self.rect().center())
            radius = max(plate.width(), plate.height()) * (.1 + 1.0 * self.ripple)
            drop = QRadialGradient(origin, radius)
            drop.setColorAt(0, qcolor(theme.ACCENT, int(70 * (1 - self.ripple))))
            drop.setColorAt(1, qcolor(theme.ACCENT, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(drop)
            painter.drawPath(_liquid_path(origin, radius, self.ripple * 8, wobble=.07 * (1 - self.ripple)))
        if self.hasFocus():
            painter.setClipping(False)
            painter.setPen(QPen(qcolor(theme.ACCENT, 200), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(plate.adjusted(-2, -2, 2, 2), 18, 18)


class LiquidIndicator(QWidget):
    """导航选中态：一颗液滴在导航项之间流动——前缘先到、后缘被拉长再收拢。"""
    def __init__(self, host):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.motion_enabled = True
        self.target = None
        self.top, self.bottom = _Spring(stiffness=260, damping=26), _Spring(stiffness=260, damping=26)
        self.lower()
        host.installEventFilter(self)

    def set_motion_enabled(self, enabled):
        self.motion_enabled = enabled
        if not enabled:
            self.snap()

    def track(self, button):
        moving_down = self.target is not None and button.y() > self.target.y()
        self.target = button
        if not self.motion_enabled or not self.isVisible() or self.bottom.value <= self.top.value:
            self.snap()
            return
        geometry = button.geometry()
        self.top.target, self.bottom.target = geometry.top(), geometry.bottom()
        # 运动方向的前缘更“硬”，后缘更“软”，形成拉伸的液滴
        lead, trail = (self.bottom, self.top) if moving_down else (self.top, self.bottom)
        lead.stiffness, lead.damping = 300, 28
        trail.stiffness, trail.damping = 110, 19
        _Ticker.add(self)

    def snap(self):
        _Ticker.remove(self)
        if self.target is not None:
            geometry = self.target.geometry()
            self.top.snap(geometry.top())
            self.bottom.snap(geometry.bottom())
        self.update()

    def tick(self, dt):
        moving = any([self.top.step(dt), self.bottom.step(dt)])
        self.update()
        return moving and self.isVisible()

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest):
            self.setGeometry(watched.rect())
            QTimer.singleShot(0, self.snap)
        return False

    def paintEvent(self, event):
        if self.target is None or self.bottom.value <= self.top.value:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        geometry = self.target.geometry()
        rect = QRectF(geometry.left(), self.top.value, geometry.width(), self.bottom.value - self.top.value)
        stretch = max(0.0, rect.height() / max(1, geometry.height()) - 1)
        # 拉伸时变窄，模拟液体体积守恒
        rect = rect.adjusted(min(6, stretch * 10), 0, -min(6, stretch * 10), 0)
        fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
        fill.setColorAt(0, qcolor("#5f6ff0", 235))
        fill.setColorAt(1, qcolor("#9a72ee", 235))
        painter.setPen(Qt.PenStyle.NoPen)
        for spread, alpha in ((9, 10), (6, 16), (3, 26)):  # 柔和外发光
            painter.setBrush(qcolor("#8d7dff", alpha))
            painter.drawRoundedRect(rect.adjusted(-spread, -spread + 2, spread, spread + 2), 13 + spread, 13 + spread)
        painter.setBrush(fill)
        radius = min(13.0, rect.height() / 2)
        painter.drawRoundedRect(rect, radius, radius)
        painter.setPen(QPen(qcolor("#ffffff", 50), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(.5, .5, -.5, -.5), radius, radius)


class Backdrop(QWidget):
    """窗口底色：左上角一团冷色夜光。渐变按尺寸缓存为位图，避免每次全窗重绘都重算。"""
    def __init__(self):
        super().__init__()
        self.cache = QPixmap()

    def resizeEvent(self, event):
        self.cache = QPixmap()
        super().resizeEvent(event)

    def paintEvent(self, event):
        dpr = self.devicePixelRatioF()
        if self.cache.isNull() or self.cache.size() != self.size() * dpr or getattr(self, "cache_theme", None) != theme.resolved:
            self.cache_theme = theme.resolved
            self.cache = QPixmap(self.size() * dpr)
            self.cache.setDevicePixelRatio(dpr)
            painter = QPainter(self.cache)
            rect = QRectF(self.rect())
            painter.fillRect(rect, QColor(theme.INK))
            glow = QRadialGradient(QPointF(rect.width() * .08, 0), max(rect.width(), rect.height()) * 1.1)
            glow.setColorAt(0, QColor(theme.GLOW_A))
            glow.setColorAt(.45, QColor(theme.GLOW_B))
            glow.setColorAt(1, QColor(theme.INK))
            painter.fillRect(rect, glow)
            painter.end()
        painter = QPainter(self)
        painter.drawPixmap(event.rect(), self.cache, QRectF(event.rect()).toRect() if dpr == 1 else
                           QRect(event.rect().topLeft() * dpr, event.rect().size() * dpr))


class MotionStack(QStackedWidget):
    """旧页快照轻移淡出，实际页面立即切换，快速连点也能直接到目标页。"""
    def __init__(self):
        super().__init__()
        self.motion_enabled = True
        self.overlay = QLabel(self)
        self.overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.overlay.hide()
        self.opacity = QGraphicsOpacityEffect(self.overlay)
        self.overlay.setGraphicsEffect(self.opacity)
        self.transition = QParallelAnimationGroup(self)
        self.fade = QPropertyAnimation(self.opacity, b"opacity")
        self.slide = QPropertyAnimation(self.overlay, b"pos")
        for animation in (self.fade, self.slide):
            animation.setDuration(220)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            self.transition.addAnimation(animation)
        self.transition.finished.connect(self.overlay.hide)

    def finish_transition(self):
        self.transition.stop()
        self.overlay.hide()

    def set_motion_enabled(self, enabled):
        self.motion_enabled = enabled
        if not enabled:
            self.finish_transition()

    def switch_to(self, index):
        previous = self.currentIndex()
        if previous == index:
            return
        self.finish_transition()
        snapshot = self.currentWidget().grab() if self.motion_enabled and self.isVisible() else None
        self.setCurrentIndex(index)
        if snapshot is not None:
            self.overlay.setPixmap(snapshot)
            self.overlay.setGeometry(self.rect())
            self.overlay.show()
            self.overlay.raise_()
            self.fade.setStartValue(1.0)
            self.fade.setEndValue(0.0)
            self.slide.setStartValue(QPoint(0, 0))
            self.slide.setEndValue(QPoint(0, -22 if index > previous else 22))
            self.transition.start()

    def resizeEvent(self, event):
        self.finish_transition()
        super().resizeEvent(event)

    def hideEvent(self, event):
        self.finish_transition()
        super().hideEvent(event)


class Notice(QLabel):
    """自动消失的操作反馈；玻璃质感浮层自下浮起，不抢焦点、不阻塞编辑。"""
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("Notice")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.motion_enabled = True
        self.opacity = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity)
        self.fade = QPropertyAnimation(self.opacity, b"opacity", self)
        self.fade.setDuration(200)
        self.fade.finished.connect(self.finish_fade)
        self.rise = QPropertyAnimation(self, b"pos", self)
        self.rise.setDuration(320)
        self.rise.setEasingCurve(QEasingCurve.Type.OutBack)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        self.hide()

    def finish_fade(self):
        if self.opacity.opacity() == 0:
            self.hide()

    def set_motion_enabled(self, enabled):
        self.motion_enabled = enabled
        self.fade.stop()
        self.rise.stop()
        self.setVisible(self.timer.isActive())
        self.opacity.setOpacity(1)

    def show_message(self, message):
        self.fade.stop()
        self.rise.stop()
        self.setText(message)
        self.adjustSize()
        target = QPoint(max(20, self.parentWidget().width() - self.width() - 40),
                        max(20, self.parentWidget().height() - self.height() - 62))
        self.show()
        self.raise_()
        if self.motion_enabled:
            self.move(target + QPoint(0, 18))
            self.rise.setStartValue(target + QPoint(0, 18))
            self.rise.setEndValue(target)
            self.rise.start()
            self.fade.setStartValue(0.0)
            self.fade.setEndValue(1.0)
            self.fade.start()
        else:
            self.move(target)
            self.opacity.setOpacity(1)
        self.timer.start(2600)

    def dismiss(self):
        self.timer.stop()
        if self.motion_enabled:
            self.fade.stop()
            self.fade.setStartValue(self.opacity.opacity())
            self.fade.setEndValue(0.0)
            self.fade.start()
        else:
            self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
        fill.setColorAt(0, QColor("#2b3473"))
        fill.setColorAt(1, QColor("#2b2662"))
        painter.setPen(QPen(qcolor("#8d9cff", 120), 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 14, 14)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.MINT))
        painter.drawEllipse(QPointF(11, rect.center().y()), 3, 3)
        painter.end()
        super().paintEvent(event)


class LiquidProgress(QProgressBar):
    """流动波面进度条：保留 QProgressBar 的取值接口。"""
    def __init__(self):
        super().__init__()
        self.motion_enabled = True
        self.phase = 0.0
        self.shown_value = None
        self.flow = QTimer(self)
        self.flow.setTimerType(Qt.TimerType.PreciseTimer)
        self.flow.timeout.connect(self.advance)

    def set_motion_enabled(self, enabled):
        self.motion_enabled = enabled
        self.sync_timer()
        self.update()

    def sync_timer(self):
        if self.motion_enabled and self.isVisible():
            if not self.flow.isActive():
                self.flow.start(33)
        else:
            self.flow.stop()

    def advance(self):
        if self.window().isMinimized():
            return
        self.phase = (self.phase + .055) % math.tau
        target = self.fraction()
        self.shown_value = target if self.shown_value is None else _lerp(self.shown_value, target, .14)
        self.update()

    def fraction(self):
        span = max(1, self.maximum() - self.minimum())
        return max(0.0, min(1.0, (self.value() - self.minimum()) / span))

    def showEvent(self, event):
        super().showEvent(event)
        self.sync_timer()

    def hideEvent(self, event):
        self.flow.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        radius = rect.height() / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.TRACK))
        painter.drawRoundedRect(rect, radius, radius)
        fraction = self.shown_value if (self.motion_enabled and self.shown_value is not None) else self.fraction()
        width = rect.width() * fraction
        if width <= 0.5:
            return
        painter.setClipPath(_rounded(rect, radius))
        fill = QLinearGradient(0, 0, rect.width(), 0)
        fill.setColorAt(0, QColor("#6b7af2"))
        fill.setColorAt(.6, QColor("#a07cf6"))
        fill.setColorAt(1, QColor(theme.ROSE))
        path = QPainterPath()
        path.moveTo(0, rect.bottom())
        # 波面：顶部沿起伏，前端呈液态圆头
        steps = max(8, int(width / 6))
        for i in range(steps + 1):
            x = width * i / steps
            amp = 1.4 if self.motion_enabled else 0
            y = rect.height() * .18 + amp * math.sin(x / 11 + self.phase * 2) + amp * .6 * math.sin(x / 5 - self.phase * 3)
            path.lineTo(x, max(0, y))
        path.lineTo(width, rect.bottom())
        path.closeSubpath()
        painter.setBrush(fill)
        painter.drawPath(path)
        cap = QRadialGradient(QPointF(width, rect.center().y()), rect.height() * 2.2)
        cap.setColorAt(0, qcolor("#ffd2e8", 200))
        cap.setColorAt(1, qcolor("#ffd2e8", 0))
        painter.setClipping(False)
        painter.setBrush(cap)
        painter.drawEllipse(QPointF(width, rect.center().y()), rect.height() * 2.2, rect.height() * 2.2)
        if self.motion_enabled:
            sheen_x = (self.phase / math.tau) * (width + 80) - 40
            sheen = QLinearGradient(sheen_x - 30, 0, sheen_x + 30, 0)
            sheen.setColorAt(0, qcolor("#ffffff", 0))
            sheen.setColorAt(.5, qcolor("#ffffff", 80))
            sheen.setColorAt(1, qcolor("#ffffff", 0))
            painter.setClipPath(_rounded(QRectF(0, 0, width, rect.height()), radius))
            painter.setBrush(sheen)
            painter.drawRect(rect)


def line_icon(kind, color=None, on_color=None):
    """矢量绘制小图标，避免不同平台字体缺少符号；on_color 用于选中态。"""
    icon = QIcon(_icon_pixmap(kind, color or theme.TEXT_2))
    if on_color:
        icon.addPixmap(_icon_pixmap(kind, on_color), QIcon.Mode.Normal, QIcon.State.On)
        icon.addPixmap(_icon_pixmap(kind, on_color), QIcon.Mode.Active, QIcon.State.On)
    return icon


def _icon_pixmap(kind, color):
    pixmap = QPixmap(36, 36)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(2, 2)
    painter.setPen(QPen(QColor(color), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if kind == "grid":
        for x, y in ((3, 3), (10.5, 3), (3, 10.5), (10.5, 10.5)):
            painter.drawRoundedRect(QRectF(x, y, 4.5, 4.5), 1.4, 1.4)
    elif kind == "clock":
        painter.drawEllipse(QRectF(2, 2, 14, 14))
        painter.drawLine(QPointF(9, 5), QPointF(9, 9))
        painter.drawLine(QPointF(9, 9), QPointF(12, 11))
    elif kind == "settings":
        for x, y in ((4, 6), (9, 12), (14, 5)):
            painter.drawLine(QPointF(x, 2), QPointF(x, 16))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        for x, y in ((4, 6), (9, 12), (14, 5)):
            painter.setBrush(Qt.GlobalColor.black)
            painter.drawEllipse(QRectF(x - 2.6, y - 2.6, 5.2, 5.2))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for x, y in ((4, 6), (9, 12), (14, 5)):
            painter.drawEllipse(QRectF(x - 2, y - 2, 4, 4))
    elif kind == "plus":
        painter.drawLine(QPointF(9, 3.5), QPointF(9, 14.5))
        painter.drawLine(QPointF(3.5, 9), QPointF(14.5, 9))
    elif kind == "play":
        path = QPainterPath()
        path.moveTo(5.5, 3.5)
        path.lineTo(14, 9)
        path.lineTo(5.5, 14.5)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "refresh":
        painter.drawArc(QRectF(3, 3, 12, 12), 40 * 16, 285 * 16)
        painter.drawLine(QPointF(15, 2.5), QPointF(15, 6.5))
        painter.drawLine(QPointF(11, 6.5), QPointF(15, 6.5))
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return pixmap


class HeroCard(QFrame):
    """液态极光主视觉。

    三层视差：远景极光团块缓慢流动、中景流线波纹、前景文字；
    光标在卡片上移动时背景板透视倾斜，各层按深度不同位移。
    """
    MAX_TILT = 4.5
    BLOBS = (  # (基准x, 基准y, 半径系数, 颜色, 速度, 深度)
        (.18, .95, .62, "#5b5cf0", .23, .35),
        (.62, .15, .55, "#b24fd8", .17, .6),
        (.92, .85, .48, "#ff6fae", .29, .9),
        (.42, .55, .38, "#3fb7e8", .21, .5),
        (.78, .45, .30, "#8d7dff", .34, 1.0),
    )

    def __init__(self):
        super().__init__()
        self.setObjectName("Hero")
        self.motion_enabled = True
        self.setMouseTracking(True)
        self.clock = 0.0
        self.pointer = QPointF(.5, .5)
        self.tilt_x, self.tilt_y = _Spring(stiffness=90, damping=15), _Spring(stiffness=90, damping=15)
        self.hover = _Spring(stiffness=90, damping=16)
        self.shift_x, self.shift_y = _Spring(stiffness=90, damping=15), _Spring(stiffness=90, damping=15)
        self.base_margins = None
        self.inset = 4
        self.idle_frame = False
        self.reveal = 0.0  # 首次出现时极光淡入；首帧只画静态底板

    # 兼容旧接口：光照点
    @property
    def light(self):
        return self.pointer

    def set_motion_enabled(self, enabled):
        self.motion_enabled = enabled
        if enabled:
            self.start()
        else:
            self.reveal = 1.0
            _Ticker.remove(self)
            for spring in (self.tilt_x, self.tilt_y, self.hover, self.shift_x, self.shift_y):
                spring.snap(0.0)
            self.apply_parallax()
            self.update()

    def start(self):
        if self.motion_enabled and self.isVisible():
            _Ticker.add(self)

    def tick(self, dt):
        if not self.isVisible() or not self.motion_enabled:
            return False
        if self.window().isMinimized():
            return True
        self.clock += dt
        if self.reveal < 1:
            self.reveal = min(1.0, self.reveal + dt / .6)
        settling = self.reveal < 1 or any([spring.step(dt) for spring in (self.tilt_x, self.tilt_y, self.hover, self.shift_x, self.shift_y)])
        self.apply_parallax()
        # 光标交互时 60fps；仅有缓慢的极光流动时降为 30fps，减轻主线程负担
        self.idle_frame = not self.idle_frame if not settling and self.hover.target == 0 else False
        if not self.idle_frame:
            self.update()
        return True

    def apply_parallax(self):
        layout = self.layout()
        if layout is None:
            return
        if self.base_margins is None:
            margins = layout.contentsMargins()
            self.base_margins = (margins.left(), margins.top(), margins.right(), margins.bottom())
        left, top, right, bottom = self.base_margins
        dx, dy = round(self.shift_x.value), round(self.shift_y.value)
        current = layout.contentsMargins()
        if (current.left(), current.top()) != (left + dx, top + dy):
            layout.setContentsMargins(left + dx, top + dy, right - dx, bottom - dy)

    def mouseMoveEvent(self, event):
        if self.motion_enabled:
            x = event.position().x() / max(1, self.width())
            y = event.position().y() / max(1, self.height())
            self.pointer = QPointF(x, y)
            self.tilt_y.target = (x - .5) * 2 * self.MAX_TILT
            self.tilt_x.target = -(y - .5) * 2 * self.MAX_TILT
            # 前景文字朝光标反方向移动，强化纵深
            self.shift_x.target = -(x - .5) * 10
            self.shift_y.target = -(y - .5) * 6
            self.hover.target = 1.0
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        for spring in (self.tilt_x, self.tilt_y, self.hover, self.shift_x, self.shift_y):
            spring.target = 0.0
        super().leaveEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # 尺寸变化时就准备好静态层，首帧绘制更轻
        rect = QRectF(self.rect()).adjusted(self.inset, self.inset, -self.inset, -self.inset)
        if rect.width() >= 2 and rect.height() >= 2:
            self.static_layers(rect.width(), rect.height(), 1.0)

    def hideEvent(self, event):
        _Ticker.remove(self)
        for spring in (self.tilt_x, self.tilt_y, self.hover, self.shift_x, self.shift_y):
            spring.snap(0.0)
        self.apply_parallax()
        super().hideEvent(event)

    def plate_transform(self):
        center = QPointF(self.rect().center())
        transform = QTransform()
        transform.translate(center.x(), center.y())
        transform.rotate(self.tilt_x.value, Qt.Axis.XAxis)
        transform.rotate(self.tilt_y.value, Qt.Axis.YAxis)
        transform.translate(-center.x(), -center.y())
        return transform

    def aurora(self, w, h, t, px, py, factor=4):
        size = QSize(max(1, int(w / factor)), max(1, int(h / factor)))
        if getattr(self, "_aurora", None) is None or self._aurora.size() != size:
            self._aurora = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        image = self._aurora
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.scale(1 / factor, 1 / factor)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        for bx, by, scale, color, speed, depth in self.BLOBS:
            cx = w * (bx + .07 * math.sin(t * speed + depth * 3)) + px * 46 * depth
            cy = h * (by + .1 * math.cos(t * speed * 1.3 + bx * 5)) + py * 30 * depth
            radius = w * scale * (1 + .06 * math.sin(t * speed * 2 + by * 4))
            # 液态形变：团块随时间旋转并沿一轴拉伸、另一轴收缩
            stretch = .22 * math.sin(t * speed * 1.7 + depth * 5)
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(math.degrees(t * speed * .6 + bx * 4))
            painter.scale(1 + stretch, 1 - stretch * .8)
            blob = QRadialGradient(QPointF(0, 0), radius)
            blob.setColorAt(0, qcolor(color, 150))
            blob.setColorAt(.45, qcolor(color, 60))
            blob.setColorAt(1, qcolor(color, 0))
            painter.setBrush(blob)
            painter.drawEllipse(QPointF(0, 0), radius, radius)
            painter.restore()
        painter.end()
        return image

    def static_layers(self, w, h, dpr):
        """底色、压暗层与圆角遮罩只随尺寸变化，缓存复用。"""
        key = (int(w), int(h), dpr)
        if getattr(self, "_static_key", None) == key:
            return self._static
        def canvas():
            image = QImage(max(1, int(w * dpr)), max(1, int(h * dpr)), QImage.Format.Format_ARGB32_Premultiplied)
            image.setDevicePixelRatio(dpr)
            image.fill(Qt.GlobalColor.transparent)
            return image
        rect = QRectF(0, 0, w, h)
        base, veil, mask = canvas(), canvas(), canvas()
        painter = QPainter(base)
        fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
        fill.setColorAt(0, QColor("#15193f"))
        fill.setColorAt(.55, QColor("#21225a"))
        fill.setColorAt(1, QColor("#33215e"))
        painter.fillRect(rect, fill)
        painter.end()
        painter = QPainter(veil)  # 左侧压暗，保证文字对比度
        shade = QLinearGradient(rect.topLeft(), rect.topRight())
        shade.setColorAt(0, qcolor("#0d1030", 150))
        shade.setColorAt(.55, qcolor("#0d1030", 40))
        shade.setColorAt(1, qcolor("#0d1030", 0))
        painter.fillRect(rect, shade)
        painter.end()
        painter = QPainter(mask)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(Qt.GlobalColor.white)
        painter.drawRoundedRect(rect, 26, 26)
        painter.end()
        self._static_key, self._static = key, (base, veil, mask)
        return self._static

    def compose(self, w, h, dpr):
        base, veil, mask = self.static_layers(w, h, dpr)
        if getattr(self, "_plate", None) is None or self._plate.size() != base.size():
            self._plate = QImage(base.size(), QImage.Format.Format_ARGB32_Premultiplied)
            self._plate.setDevicePixelRatio(dpr)
        plate = self._plate
        t = self.clock
        px, py = (self.pointer.x() - .5) * self.hover.value, (self.pointer.y() - .5) * self.hover.value
        painter = QPainter(plate)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.drawImage(0, 0, base)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        reveal = 1.0 if not self.motion_enabled else 1 - (1 - self.reveal) ** 3
        if reveal <= 0:
            painter.drawImage(0, 0, veil)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            painter.drawImage(0, 0, mask)
            painter.end()
            return plate
        painter.setOpacity(reveal)
        # 远景：极光团块在 1/3 分辨率离屏绘制后放大——柔光放大无损，成本约降至 1/9
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QRectF(0, 0, w, h), self.aurora(w, h, t, px, py))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 中景：流线，比极光层视差更小
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index in range(5):
            path = QPainterPath()
            y0 = h * (.58 + index * .075) + py * 14
            amplitude = h * (.06 + index * .012)
            for step in range(41):
                x = w * step / 40 + px * 20
                y = y0 + amplitude * math.sin(step / 40 * math.tau * 1.15 + t * (.45 + index * .08) + index * .9) \
                    + amplitude * .45 * math.sin(step / 40 * math.tau * 2.4 - t * .6 + index)
                path.moveTo(x, y) if step == 0 else path.lineTo(x, y)
            line = QLinearGradient(0, 0, w, 0)
            line.setColorAt(0, qcolor("#ffffff", 0))
            line.setColorAt(.5, qcolor("#ffffff", 34 - index * 4))
            line.setColorAt(1, qcolor("#ffb8dc", 52 - index * 6))
            painter.setPen(QPen(line, 1))
            painter.drawPath(path)
        # 光标镜面高光
        if self.hover.value > .01:
            spot = QRadialGradient(QPointF(w * self.pointer.x(), h * self.pointer.y()), w * .45)
            spot.setColorAt(0, qcolor("#ffffff", int(34 * self.hover.value)))
            spot.setColorAt(1, qcolor("#ffffff", 0))
            painter.fillRect(QRectF(0, 0, w, h), spot)
        painter.setOpacity(1.0)
        painter.drawImage(0, 0, veil)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.drawImage(0, 0, mask)
        painter.end()
        return plate

    def paintEvent(self, event):
        rect = QRectF(self.rect()).adjusted(self.inset, self.inset, -self.inset, -self.inset)
        if rect.width() < 2 or rect.height() < 2:
            return
        # 背板全为柔光与细线：按 1 倍像素合成后放大，Retina 下成本约为原生的 1/4；外圈描边仍按原生分辨率绘制
        plate = self.compose(rect.width(), rect.height(), 1.0)
        painter = QPainter(self)
        tilted = abs(self.tilt_x.value) > .02 or abs(self.tilt_y.value) > .02
        if tilted:
            # 透视绘制用快速采样（平滑采样成本约 2.5 倍）；边缘锯齿由其上的抗锯齿描边覆盖
            painter.setTransform(self.plate_transform())
        painter.drawImage(rect, plate)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
        rim.setColorAt(0, qcolor("#ffffff", 70))
        rim.setColorAt(.5, qcolor("#ffffff", 14))
        rim.setColorAt(1, qcolor("#ff9fd0", 60))
        painter.setPen(QPen(rim, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(.5, .5, -.5, -.5), 26, 26)


class DayTimeline(QWidget):
    """真实计划的 24 小时分布；暂停计划也可点击编辑。"""
    scheduleClicked = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(98)
        self.setMouseTracking(True)
        self.setAccessibleName("每日计划时间轴，点击时间段编辑，也可使用下方编辑按钮")
        self.plan = None
        self.minute = 0
        self.motion_enabled = True
        self.hovered = None
        self.hover_amount = 0.0
        self.hover_animation = QVariantAnimation(self)
        self.hover_animation.setDuration(160)
        self.hover_animation.setStartValue(0.0)
        self.hover_animation.setEndValue(1.0)
        self.hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.hover_animation.valueChanged.connect(self.update_hover)

    def set_motion_enabled(self, enabled):
        self.motion_enabled = enabled
        self.hover_animation.stop()
        self.update_hover(1.0 if self.hovered is not None else 0.0)

    def update_hover(self, value):
        self.hover_amount = value
        self.update()

    def bands(self):
        if not self.plan:
            return
        # 每个计划单独一行，暂停计划与其他计划重叠时仍然可以独立点击。
        for index, schedule in enumerate(self.plan.schedules):
            for start, end in schedule.segments():
                yield index, schedule, QRectF(8 + start / 1440 * (self.width() - 16),
                                            24 + index * 15, (end - start) / 1440 * (self.width() - 16), 10)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rows = max(1, len(self.plan.schedules) if self.plan else 0)
        baseline = 24 + rows * 15
        span = self.width() - 16
        # 夜—昼—夜的底色带
        sky = QLinearGradient(8, 0, 8 + span, 0)
        for stop, color, alpha in ((0, "#3a3f8f", 40), (.25, "#5d6bd6", 34), (.5, "#ffb38a", 26),
                                   (.75, "#a06bd8", 34), (1, "#3a3f8f", 40)):
            sky.setColorAt(stop, qcolor(color, int(alpha * theme.SKY_ALPHA / 36)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(sky)
        painter.drawRoundedRect(QRectF(8, 18, span, baseline - 14), 8, 8)
        for hour in range(0, 25, 3):
            x = 8 + hour / 24 * span
            major = hour % 6 == 0
            painter.setPen(QPen(qcolor(theme.GRID, theme.GRID_ALPHA if major else theme.GRID_ALPHA // 2), 1))
            painter.drawLine(QPointF(x, 18), QPointF(x, baseline + 4))
            if major:
                painter.setPen(QColor(theme.MUTED))
                painter.drawText(QRectF(x - 18, baseline + 7, 36, 20), Qt.AlignmentFlag.AlignCenter, f"{hour:02}")
        for index, schedule, rect in self.bands():
            active = schedule.enabled and self.plan.enabled
            hovered = index == self.hovered
            if hovered:
                rect = rect.adjusted(0, -2 * self.hover_amount, 0, 2 * self.hover_amount)
            if active:
                glow = QRectF(rect).adjusted(-6, -6, 6, 6)
                halo = QLinearGradient(glow.topLeft(), glow.topRight())
                halo.setColorAt(0, qcolor("#7d8cff", 40 + int(50 * self.hover_amount * hovered)))
                halo.setColorAt(1, qcolor("#b48cff", 40 + int(50 * self.hover_amount * hovered)))
                painter.setBrush(halo)
                painter.drawRoundedRect(glow, 10, 10)
                fill = QLinearGradient(rect.topLeft(), rect.topRight())
                fill.setColorAt(0, QColor("#8796ff" if hovered else "#6f7ff5"))
                fill.setColorAt(1, QColor("#c09bff" if hovered else "#a27ff2"))
                painter.setBrush(fill)
            else:
                painter.setBrush(qcolor(theme.BAND_OFF_HOVER if hovered else theme.BAND_OFF))
            painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        x = 8 + self.minute / 1440 * span
        painter.setPen(QPen(qcolor(theme.ROSE, 60), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(x, 18), QPointF(x, baseline + 2))
        painter.setPen(QPen(QColor(theme.ROSE), 2))
        painter.drawLine(QPointF(x, 16), QPointF(x, baseline + 4))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ROSE))
        painter.drawEllipse(QRectF(x - 4, 9, 8, 8))
        painter.setBrush(qcolor("#ffffff", 220))
        painter.drawEllipse(QRectF(x - 1.6, 11.4, 3.2, 3.2))

    def hit(self, position):
        return next(((i, s) for i, s, rect in self.bands() if rect.contains(position)), None)

    def mouseMoveEvent(self, event):
        hit = self.hit(event.position())
        hovered = hit[0] if hit else None
        if self.hovered != hovered:
            self.hovered = hovered
            self.hover_animation.stop()
            if self.motion_enabled and hovered is not None:
                self.hover_animation.start()
            else:
                self.update_hover(1.0 if hovered is not None else 0.0)
        self.setCursor(Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.ArrowCursor)
        if hit:
            schedule = hit[1]
            QToolTip.showText(event.globalPosition().toPoint(),
                             f"{schedule.start} — {schedule.end} · {'已启用' if schedule.enabled and self.plan.enabled else '已暂停'}\n点击编辑", self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, event):
        self.hovered = None
        self.hover_animation.stop()
        self.update_hover(0.0)
        QToolTip.hideText()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self.hovered = None
        self.hover_animation.stop()
        self.hover_amount = 0.0
        QToolTip.hideText()
        super().hideEvent(event)

    def mousePressEvent(self, event):
        hit = self.hit(event.position())
        if event.button() == Qt.MouseButton.LeftButton and hit:
            self.scheduleClicked.emit(hit[0])
        super().mousePressEvent(event)

    def set_state(self, plan, now):
        if self.plan is not plan:
            self.hovered = None
            self.hover_animation.stop()
            self.hover_amount = 0.0
        self.plan = plan
        self.minute = now.hour * 60 + now.minute + now.second / 60
        self.setFixedHeight(max(98, 68 + len(plan.schedules) * 15))
        self.update()
