from copy import deepcopy
from datetime import datetime

from PySide6.QtCore import QSignalBlocker, QDateTime, QTime, QTimer, Qt, QPropertyAnimation, QEasingCurve, QSize
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDateTimeEdit, QDialog, QDialogButtonBox,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
    QTimeEdit, QVBoxLayout, QWidget, QGraphicsDropShadowEffect, QProgressBar, QLayout,
    QComboBox, QGridLayout, QApplication,
)

from .mock import MockClient
from .models import BotPlan, Config, Schedule, local_now, minute
from .scheduler import Scheduler
from .storage import ConfigStore
from . import theme
from .preferences import update_preferences
from .visuals import (HeroCard, DayTimeline, MotionButton, MotionStack, Notice, line_icon,
                      TiltCard, LiquidIndicator, LiquidProgress, Backdrop)


def label(text="", role="Body", wrap=False):
    widget = QLabel(text)
    widget.setObjectName(role)
    widget.setWordWrap(wrap)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def button(text, callback, layout, role=""):
    widget = MotionButton(text)
    for prefix, kind in (("▦", "grid"), ("◷", "clock"), ("⚙", "settings"), ("＋", "plus"), ("▷", "play"), ("↻", "refresh")):
        if text.startswith(prefix):
            widget.setText(text[len(prefix):].strip())
            widget.icon_kind = kind
            break
    widget.setObjectName(role)
    paint_icon(widget)
    if role == "Nav":
        widget.magnet = 4.0
    elif role in ("Subtle", "Danger"):
        widget.magnet = 2.0
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(callback)
    layout.addWidget(widget)
    return widget


def paint_icon(widget):
    """按当前主题重绘按钮图标；切换主题时再次调用。"""
    kind = getattr(widget, "icon_kind", None)
    if kind:
        role = widget.objectName()
        widget.setIcon(line_icon(kind, "#ffffff" if role == "Primary" else theme.MUTED if role == "Nav" else theme.TEXT_2,
                                 "#ffffff" if role == "Nav" else None))


def card(role="Card", margins=22):
    widget = QFrame()
    widget.setObjectName(role)
    layout = QVBoxLayout(widget)
    layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    layout.setContentsMargins(margins, margins, margins, margins)
    layout.setSpacing(12)
    return widget, layout


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


class BotCard(TiltCard):
    """账号卡片：3D 视差倾斜，选中时顶部亮起一道光。"""
    def __init__(self, bot):
        super().__init__()
        self.setObjectName("BotCard")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 19, 22, 19)
        layout.setSpacing(7)
        row = QHBoxLayout()
        row.addWidget(label(bot.name, "Heading"))
        row.addStretch()
        self.connection = label("", "Muted")
        row.addWidget(self.connection)
        layout.addLayout(row)
        layout.addWidget(label(bot.persona.replace(" · 演示", ""), "Muted"))
        self.status = label("等待检查", "Body", True)
        layout.addWidget(self.status)
        for child in self.findChildren(QLabel):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class ScheduleDialog(QDialog):
    def __init__(self, bot, schedule=None, parent=None, *, template=None):
        super().__init__(parent)
        self.setWindowTitle("编辑挂机计划" if schedule else "添加挂机计划")
        self.resize(600, 650)
        self.setStyleSheet(theme.stylesheet())
        self.original = schedule
        config = getattr(parent, "config", None)
        self.plan = config.bots.get(bot.name, BotPlan()) if config else BotPlan()
        initial = schedule or template
        self.selected_ids = set(initial.games) if initial else set()
        self.initial_display = initial.display_game if initial else None
        self.media_service = getattr(parent, 'media_service', None)
        self.library = list(bot.library)
        from .mock import Game
        known = {game.app_id for game in self.library}
        self.library.extend(Game(app_id, f'未在当前库返回 · {app_id}') for app_id in (initial.games if initial else []) if app_id not in known)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(label(f"{bot.name} 的每日计划", "Title", True))
        if template:
            day = "次日 " if template.end < template.start else ""
            layout.addWidget(label(f"沿用 {template.start} – {day}{template.end} 的游戏和展示方式，请确认新时段。", "Muted", True))
        box, content = card(margins=14)
        row = QHBoxLayout()
        times = (schedule.start, schedule.end) if schedule else self.plan.suggested_times()
        start, end = times or ("09:00", "11:00")
        self.start = QTimeEdit(QTime.fromString(start, "HH:mm"))
        self.end = QTimeEdit(QTime.fromString(end, "HH:mm"))
        for edit, title in ((self.start, "开始时间"), (self.end, "结束时间")):
            edit.setDisplayFormat("HH:mm")
            edit.setAccessibleName(title)
        row.addWidget(label("每天", "Body"))
        row.addWidget(self.start)
        row.addWidget(label("至", "Muted"))
        row.addWidget(self.end)
        row.addStretch()
        self.duration = label("", "Body")
        row.addWidget(self.duration)
        self.start.timeChanged.connect(self.update_duration)
        self.end.timeChanged.connect(self.update_duration)
        content.addLayout(row)
        self.conflict = label("", "Error", True)
        content.addWidget(self.conflict)
        if not schedule and times is None:
            content.addWidget(label("全天已有计划。可以先保存为暂停时段，腾出时间后再启用。", "Muted", True))
        layout.addWidget(box)
        gallery_row = QHBoxLayout()
        gallery_row.addWidget(label("游戏", "Heading"))
        gallery_row.addStretch()
        button("打开封面游戏库…", self.open_gallery, gallery_row).setEnabled(bool(self.library))
        layout.addLayout(gallery_row)
        from .game_gallery import GameSearch
        self.search = GameSearch()
        self.search.setEnabled(bool(self.library))
        self.search.setPlaceholderText("搜索游戏名称或 AppID")
        self.search.setClearButtonEnabled(True)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self.search.setFocus)
        self.search.textChanged.connect(self.filter_games)
        search_row = QHBoxLayout()
        search_row.addWidget(self.search, 1)
        self.only_selected = QCheckBox("只看已选")
        self.only_selected.setEnabled(bool(self.library))
        self.only_selected.toggled.connect(self.filter_games)
        search_row.addWidget(self.only_selected)
        self.reset_filter = button("清除筛选", self.clear_filters, search_row)
        layout.addLayout(search_row)
        self.empty = label("", "Muted", True)
        layout.addWidget(self.empty)
        self.games = QListWidget()
        self.games.setIconSize(QSize(48, 28))
        self.game_items = {}
        for game in self.library:
            media = self.media_service.cache.cached(game.app_id) if self.media_service else None
            name = media.name if media and media.name else game.name
            item = QListWidgetItem(f"{name}   ·   {game.app_id}")
            item.setData(Qt.ItemDataRole.UserRole, game.app_id)
            item.setData(int(Qt.ItemDataRole.UserRole)+2, game.name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if game.app_id in self.selected_ids else Qt.CheckState.Unchecked)
            self.games.addItem(item)
            self.game_items[game.app_id] = item
            if media and media.icon:
                from PySide6.QtGui import QIcon
                item.setIcon(QIcon(media.icon))
        self.game_order = {app_id: i for i, app_id in enumerate(self.game_items)}
        layout.addWidget(self.games, 1)
        self.filter_games()
        self.selection_hint = label("", "Muted")
        layout.addWidget(self.selection_hint)
        layout.addWidget(label("Steam 展示方式", "Heading"))
        self.display_combo = QComboBox()
        self.display_combo.currentIndexChanged.connect(self.update_display_hint)
        layout.addWidget(self.display_combo)
        self.display_hint = label("", "Muted", True)
        layout.addWidget(self.display_hint)
        self.enabled = QCheckBox("启用此时间段")
        self.enabled.setChecked(schedule.enabled if schedule else times is not None)
        self.enabled.toggled.connect(self.update_save_state)
        layout.addWidget(self.enabled)
        if self.plan.account_paused or not self.plan.enabled:
            reason = "账号维护中" if self.plan.account_paused else "此账号的自动执行已关闭"
            layout.addWidget(label(reason + "，保存此时段不会恢复自动执行。", "Muted", True))
        self.games.itemChanged.connect(self.selection_changed)
        buttons = QDialogButtonBox()
        self.save_button = buttons.addButton("保存计划", QDialogButtonBox.ButtonRole.AcceptRole)
        self.save_button.setObjectName("Primary")
        self.save_button.setDefault(True)
        self.save_button.setShortcut(QKeySequence.StandardKey.Save)
        buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.update_duration()
        self.update_selection_hint()
        if self.media_service:
            self.media_service.ready.connect(self.media_ready)

    def update_duration(self):
        delta = self.start.time().secsTo(self.end.time()) // 60
        hours, minutes = divmod(delta % 1440, 60)
        length = (f"{hours} 小时" if hours else "") + (f" {minutes} 分钟" if minutes else "")
        self.duration.setText(("次日结束 · " if delta < 0 else "") + (length.strip() or "起止时间不能相同"))
        self.update_save_state()

    def update_save_state(self):
        start, end = (widget.time().toString("HH:mm") for widget in (self.start, self.end))
        message = ""
        if start != end and self.enabled.isChecked():
            other = self.plan.conflict(start, end, self.original.id if self.original else None)
            if other:
                day = "次日 " if other.end < other.start else ""
                message = f"与 {other.start} – {day}{other.end} 重叠。请调整时间，或取消勾选“启用此时间段”。"
        self.conflict.setText(message)
        self.conflict.setVisible(bool(message))
        self.save_button.setEnabled(1 <= len(self.selected_ids) <= 32 and start != end and not message)

    def selection_changed(self, item):
        app_id = item.data(Qt.ItemDataRole.UserRole)
        if item.checkState() == Qt.CheckState.Checked:
            self.selected_ids.add(app_id)
        else:
            self.selected_ids.discard(app_id)
        if self.only_selected.isChecked():
            self.filter_games()
        self.update_selection_hint()

    def open_gallery(self):
        from .game_gallery import GameGallery
        dialog = GameGallery(self.library, self.selected_ids.copy(), self, self.media_service)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selected = dialog.selected()
            with QSignalBlocker(self.games):
                for app_id in selected ^ self.selected_ids:
                    self.game_items[app_id].setCheckState(
                        Qt.CheckState.Checked if app_id in selected else Qt.CheckState.Unchecked)
            self.selected_ids = selected
            self.filter_games()
            self.update_selection_hint()
            for app_id in self.ordered_games():
                if not self.game_items[app_id].isHidden():
                    self.games.scrollToItem(self.game_items[app_id])
                    break
        dialog.deleteLater()

    def media_ready(self, app_id, media):
        item = self.game_items.get(app_id)
        if item is None:
            return
        with QSignalBlocker(self.games):
            if media.name:
                item.setText(f'{media.name}   ·   {app_id}')
            if media.icon:
                from PySide6.QtGui import QIcon
                item.setIcon(QIcon(media.icon))
        if media.name and self.search.text().strip():
            self.filter_games()
        if media.name and app_id in self.selected_ids:
            self.update_selection_hint()

    def update_display_hint(self, *args):
        if not hasattr(self, 'display_hint'):
            return
        single = self.display_combo.currentData() is not None
        self.display_hint.setText('运行全部所选游戏，指定游戏排在首位。Steam 不保证展示顺序，可在公开反馈中核对。' if single else
            '按计划运行所有所选游戏。Steam 同时运行多款时，展示哪一款不固定。')

    def update_selection_hint(self):
        count = len(self.selected_ids)
        hint = "至少选择 1 款" if not count else "最多 32 款"
        if count > 32:
            hint = f"请取消选择 {count - 32} 款后再保存"
        self.selection_hint.setText(f"已选择 {count} 款游戏 · {hint}")
        self.update_save_state()
        previous = self.display_combo.currentData() if self.display_combo.count() else self.initial_display
        self.display_combo.blockSignals(True)
        self.display_combo.clear()
        self.display_combo.addItem('运行全部所选游戏（展示游戏不固定）', None)
        for app_id in self.ordered_games():
            self.display_combo.addItem('运行全部，优先展示：' + self.game_items[app_id].text().split('   ·   ')[0], app_id)
        index = self.display_combo.findData(previous)
        self.display_combo.setCurrentIndex(index if index >= 0 else 0)
        self.display_combo.blockSignals(False)
        self.update_display_hint()

    def clear_filters(self):
        self.search.clear()
        self.only_selected.setChecked(False)
        self.search.setFocus()

    def filter_games(self, *_):
        query = self.search.text().strip().casefold()
        only = self.only_selected.isChecked()
        self.reset_filter.setVisible(bool(query or only))
        has_match = False
        for app_id, item in self.game_items.items():
            alias = item.data(int(Qt.ItemDataRole.UserRole) + 2) or ""
            match = (not only or app_id in self.selected_ids) and query in (item.text() + " " + alias).casefold()
            item.setHidden(not match)
            has_match |= match
        if not self.game_items:
            self.empty.setText("尚未读取到游戏。请确认账号已登录，关闭此窗口并刷新游戏库。")
        elif only and not self.selected_ids:
            self.empty.setText("还没有选择游戏。清除筛选后可以从游戏库中选择。")
        else:
            self.empty.setText("没有匹配的游戏。试试其他名称或 AppID，已选游戏会保留。")
        self.empty.setVisible(not has_match)

    def ordered_games(self):
        return sorted(self.selected_ids, key=self.game_order.get)

    def value(self):
        games = self.ordered_games()
        kwargs = {"id": self.original.id} if self.original else {}
        return Schedule(self.start.time().toString("HH:mm"), self.end.time().toString("HH:mm"),
                        games, self.enabled.isChecked(), display_game=self.display_combo.currentData(), **kwargs)


class MainWindow(QMainWindow):
    def __init__(self, config: Config, store: ConfigStore, client=None):
        super().__init__()
        self.config, self.store = config, store
        self.client = client if client is not None else MockClient()
        self.scheduler = Scheduler(self.client)
        self.current_bot = next(iter(self.client.bots), "")
        self.last_check_real = None
        self.bot_cards = {}
        self.schedule_badges = {}
        self.setWindowTitle("ASFManager · 演示模式")
        self.setStyleSheet(theme.stylesheet())
        self.resize(1320, 960)
        self.setMinimumSize(1000, 700)
        root = Backdrop()
        root.setObjectName("Shell")
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(14, 14, 14, 14)
        shell.setSpacing(6)
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(180)
        self.nav_indicator = LiquidIndicator(sidebar)
        nav = QVBoxLayout(sidebar)
        nav.setContentsMargins(14, 26, 14, 20)
        nav.setSpacing(6)
        nav.addWidget(label("ASFManager", "Brand"))
        nav.addWidget(label("游戏时间，自有节奏", "SidebarHint"))
        nav.addSpacing(32)
        self.nav_group = QButtonGroup(self)
        for index, text in enumerate(("▦   控制总览", "◷   每日计划", "⚙   演示设置")):
            item = button(text, lambda checked=False, index=index: self.show_page(index), nav, "Nav")
            item.setCheckable(True)
            self.nav_group.addButton(item)
        self.nav_group.buttons()[0].setChecked(True)
        nav.addStretch()
        button("?   使用指南", self.show_help, nav, "Subtle")
        nav.addWidget(label("●  本地模拟模式", "SidebarHint"))
        nav.addWidget(label("数据仅保存在这台电脑\n关闭窗口即退出", "SidebarHint", True))
        shell.addWidget(sidebar)
        workspace = QWidget()
        workspace.setObjectName("Workspace")
        workspace.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(30, 26, 26, 18)
        workspace_layout.setSpacing(18)
        shell.addWidget(workspace, 1)
        heading = QHBoxLayout()
        titles = QVBoxLayout()
        self.page_title = label("控制总览", "Title")
        self.page_subtitle = label("你的账号、游戏与每一段自由时间。", "Body", True)
        titles.addWidget(self.page_title)
        titles.addWidget(self.page_subtitle)
        heading.addLayout(titles, 1)
        self.account_selector = QComboBox()
        self.account_selector.addItems(list(self.client.bots))
        self.account_selector.setAccessibleName("当前管理的账号")
        self.account_selector.currentTextChanged.connect(self.select_bot)
        heading.addWidget(self.account_selector)
        heading.addWidget(label("●  模拟数据 / 未连接 ASF", "Badge"), 0, Qt.AlignmentFlag.AlignVCenter)
        workspace_layout.addLayout(heading)
        self.pages = MotionStack()
        workspace_layout.addWidget(self.pages, 1)
        self.page_layouts = []
        for _ in range(3):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            page = QWidget()
            page.setObjectName("Page")
            scroll.setWidget(page)
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 8, 0)
            page_layout.setSpacing(18)
            self.pages.addWidget(scroll)
            self.page_layouts.append(page_layout)
        layout = self.page_layouts[0]
        feature = QHBoxLayout()
        feature.setSpacing(18)
        hero = HeroCard()
        self.hero = hero
        hero.setMinimumHeight(250)
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(32, 28, 32, 26)
        hero_layout.setSpacing(10)
        hero_layout.addWidget(label("YOUR DAILY PLAYTIME", "HeroEyebrow"))
        hero_layout.addWidget(label("把时间，留给喜欢的游戏", "HeroTitle", True))
        self.hero_summary = label("", "HeroBody", True)
        hero_layout.addWidget(self.hero_summary)
        hero_layout.addStretch()
        hero_layout.addWidget(label("01  选择账号    /    02  安排计划    /    03  自动执行", "HeroBody", True))
        for child in hero.findChildren(QLabel):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        feature.addWidget(hero, 5)
        quick, quick_layout = card("Quick", 20)
        quick_layout.addWidget(label("快捷操作", "Heading"))
        button("＋  新建挂机计划", lambda: self.edit_schedule(new=True), quick_layout, "Primary")
        button("▷  体验一次挂机", self.try_demo, quick_layout)
        button("↻  检查 / 重试", self.manual_check, quick_layout, "Subtle")
        quick_layout.addWidget(label("演示不会累计 Steam 时长", "Muted", True))
        feature.addWidget(quick, 3)
        layout.addLayout(feature)
        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.metrics = []
        for title, subtitle in [("在线账号", "模拟连接状态"), ("正在挂机", "当前运行中的账号"), ("每日计划", "已启用的时间段")]:
            box, content = card("MetricCard", margins=14)
            content.setSpacing(2)
            content.addWidget(label(title, "Muted"))
            value = label("0", "Metric")
            self.metrics.append(value)
            content.addWidget(value)
            value.setToolTip(subtitle)
            stats.addWidget(box, 1)
        layout.addLayout(stats)
        account_header = QHBoxLayout()
        account_header.addWidget(label("我的账号", "Heading"))
        account_header.addStretch()
        account_header.addWidget(label("点击卡片切换账号", "Muted"))
        layout.addLayout(account_header)
        self.accounts_layout = QGridLayout()
        self.accounts_layout.setSpacing(14)
        self.account_group = QButtonGroup(self)
        self.account_group.setExclusive(True)
        self.rebuild_bot_cards()
        layout.addLayout(self.accounts_layout)
        status_card, status_layout = card("StatusCard", 20)
        self.status_card = status_card
        status_card.setMinimumWidth(235)
        status_root = status_layout
        status_columns = QHBoxLayout()
        status_root.addLayout(status_columns)
        status_layout = QVBoxLayout()
        status_columns.addLayout(status_layout, 1)
        status_layout.addWidget(label("当前状态", "Eyebrow"))
        self.details = label("", "Heading", True)
        status_layout.addWidget(self.details)
        self.account_detail = label("", "Muted", True)
        status_layout.addWidget(self.account_detail)
        status_layout.addSpacing(8)
        self.current_status = label("", "Badge")
        status_layout.addWidget(self.current_status, 0, Qt.AlignmentFlag.AlignLeft)
        self.current_game = label("", "GameTitle", True)
        status_layout.addWidget(self.current_game)
        status_layout = QVBoxLayout()
        status_columns.addLayout(status_layout, 1)
        self.timing = label("", "Body", True)
        status_layout.addWidget(self.timing)
        self.remaining = label("", "Countdown")
        status_layout.addWidget(self.remaining)
        self.progress = LiquidProgress()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(10)
        self.progress.setToolTip("当前计划时间段的进度，不代表 Steam 累计时长")
        status_layout.addWidget(self.progress)
        self.error = label("", "Error", True)
        status_layout.addWidget(self.error)
        status_actions = QHBoxLayout()
        status_root.addLayout(status_actions)
        self.plan_enabled = QCheckBox("每天自动执行计划")
        self.plan_enabled.clicked.connect(self.toggle_plan)
        status_actions.addWidget(self.plan_enabled)
        status_actions.addStretch()
        self.plan_check_button = button("刷新状态", self.manual_check, status_actions)
        button("管理这个账号的计划", lambda: self.show_page(1), status_actions, "Primary")
        status_root.addWidget(label("关闭应用会停止模拟调度。", "Muted", True))
        layout.addWidget(status_card)
        layout.addStretch()
        layout = self.page_layouts[1]
        self.plan_panel, plans_layout = card()
        plan_header = QHBoxLayout()
        plan_header.addWidget(label("每日挂机计划", "Heading"))
        plan_header.addStretch()
        button("+ 添加计划", lambda: self.edit_schedule(new=True), plan_header, "Primary")
        plans_layout.addLayout(plan_header)
        self.plan_caption = label("", "Muted", True)
        plans_layout.addWidget(self.plan_caption)
        self.timeline = DayTimeline()
        self.timeline.scheduleClicked.connect(lambda index: self.edit_schedule(index=index))
        plans_layout.addWidget(self.timeline)
        plans_layout.addWidget(label("24 小时计划 · 点击色条编辑 · 粉线为当前时间", "Muted", True))
        self.schedule_container = QVBoxLayout()
        self.schedule_container.setSpacing(12)
        plans_layout.addLayout(self.schedule_container)
        plans_layout.addStretch()
        layout.addWidget(self.plan_panel)
        layout.addStretch()
        layout = self.page_layouts[2]
        self.tools, tool_layout = card("Tools", 18)
        tool_layout.addWidget(label("用演示时钟快速验证计划", "Heading"))
        tool_layout.addWidget(label("固定时间不会自动前进；取消勾选回到真实时间。故障开关只影响当前账号。", "Muted", True))
        sim_layout = QHBoxLayout()
        self.simulate = QCheckBox("使用固定时间")
        self.simulate.clicked.connect(self.check)
        sim_layout.addWidget(self.simulate)
        self.sim_time = QDateTimeEdit(QDateTime.currentDateTime())
        self.sim_time.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.sim_time.setCalendarPopup(True)
        self.sim_time.dateTimeChanged.connect(lambda _: self.sim_changed())
        sim_layout.addWidget(self.sim_time)
        button("+1 分钟", lambda: self.advance(60), sim_layout)
        button("+1 小时", lambda: self.advance(3600), sim_layout)
        tool_layout.addLayout(sim_layout)
        mock_layout = QHBoxLayout()
        self.online = QCheckBox("账号在线")
        self.online.clicked.connect(self.change_mock)
        mock_layout.addWidget(self.online)
        self.failure = QCheckBox("模拟请求失败")
        self.failure.clicked.connect(self.change_mock)
        mock_layout.addWidget(self.failure)
        mock_layout.addStretch()
        button("立即检查 / 重试", self.manual_check, mock_layout)
        tool_layout.addLayout(mock_layout)
        settings = QHBoxLayout()
        settings.addWidget(label("计划时区", "Muted"))
        self.timezone = QLineEdit(config.timezone)
        settings.addWidget(self.timezone)
        button("保存时区", self.save_timezone, settings)
        tool_layout.addLayout(settings)
        self.motion_toggle = QCheckBox("启用界面动效（仅本次打开有效）")
        self.motion_toggle.setChecked(True)
        self.motion_toggle.toggled.connect(self.set_motion_enabled)
        tool_layout.addWidget(self.motion_toggle)
        appearance_row = QHBoxLayout()
        appearance_row.addWidget(label("外观", "Muted"))
        appearance_row.addSpacing(8)
        segments = QFrame()
        segments.setObjectName("Segments")
        segment_layout = QHBoxLayout(segments)
        segment_layout.setContentsMargins(3, 3, 3, 3)
        segment_layout.setSpacing(2)
        self.appearance_group = QButtonGroup(self)
        self.appearance_buttons = {}
        for value, text in theme.APPEARANCES:
            item = button(text, lambda checked=False, value=value: self.change_appearance(value), segment_layout, "Segment")
            item.magnet = 0
            item.setCheckable(True)
            item.setAccessibleName(f"外观：{text}")
            self.appearance_group.addButton(item)
            self.appearance_buttons[value] = item
        self.appearance_buttons[theme.mode].setChecked(True)
        appearance_row.addWidget(segments)
        appearance_row.addStretch()
        tool_layout.addLayout(appearance_row)
        self.saved = label(f"计划自动保存 · {store.path}", "Muted", True)
        tool_layout.addWidget(self.saved)
        layout.addWidget(self.tools)
        layout.addStretch()
        footer = QHBoxLayout()
        self.save_summary = label("所有计划已保存在本地", "Muted")
        footer.addWidget(self.save_summary)
        footer.addStretch()
        self.clock = label("", "Muted")
        footer.addWidget(self.clock)
        self.zone_summary = label(config.timezone, "Muted")
        footer.addWidget(self.zone_summary)
        workspace_layout.addLayout(footer)
        self.notice = Notice(self)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.heartbeat)
        self.timer.start(1000)
        self.select_bot(self.current_bot)
        self.check()
        self.show_page(0)

    @property
    def scroll(self):
        return self.pages.currentWidget()

    def show_page(self, index):
        self.pages.switch_to(index)
        self.nav_group.buttons()[index].setChecked(True)
        self.nav_indicator.track(self.nav_group.buttons()[index])
        title, subtitle = (
            ("控制总览", "查看账号连接、当前游戏与运行状态。"),
            ("每日计划", "为当前账号安排游戏时间，保存后自动生效。"),
            ("演示设置", "调整演示时钟、模拟故障与本地设置。"),
        )[index]
        self.page_title.setText(title)
        self.page_subtitle.setText(subtitle)

    def change_appearance(self, value):
        """切换深色 / 浅色 / 跟随系统；立即生效并保存为本机偏好（合并已有字段）。"""
        app = QApplication.instance()
        if value == theme.mode:
            return
        theme.apply_theme(app, value)
        theme.refresh_windows(app)
        names = dict(theme.APPEARANCES)
        try:
            update_preferences({"mac_appearance" if app.property("nativeUI") else "appearance": value})
        except Exception:
            self.notice.show_message(f"已切换为{names[value]}外观，但未能保存偏好，下次打开会恢复原设置")
            return
        self.notice.show_message(f"已切换为{names[value]}外观" if value != "system"
                                 else f"外观将跟随系统，当前为{names[theme.resolved]}")

    def apply_theme_styles(self):
        """主题切换后刷新本窗口：样式表、图标、自绘缓存与动态着色的文字。"""
        self.setStyleSheet(theme.stylesheet())
        for widget in self.findChildren(MotionButton):
            paint_icon(widget)
        if hasattr(self, "appearance_buttons"):
            self.appearance_buttons[theme.mode].setChecked(True)
        self.refresh_bots()
        for widget in self.findChildren(QWidget):
            widget.update()

    def set_motion_enabled(self, enabled):
        for widget in self.findChildren(QWidget):
            if hasattr(widget, "set_motion_enabled"):
                widget.set_motion_enabled(enabled)

    def selected_name(self):
        return self.current_bot

    def rebuild_bot_cards(self):
        for widget in self.bot_cards.values():
            self.account_group.removeButton(widget)
        clear_layout(self.accounts_layout)
        self.bot_cards = {}
        for index, (name, bot) in enumerate(self.client.bots.items()):
            widget = BotCard(bot)
            widget.clicked.connect(lambda checked=False, name=name: self.select_bot(name))
            if hasattr(self, "motion_toggle"):
                widget.set_motion_enabled(self.motion_toggle.isChecked())
            self.account_group.addButton(widget)
            self.bot_cards[name] = widget
            self.accounts_layout.addWidget(widget, index // 3, index % 3)
        if not self.client.bots:
            self.accounts_layout.addWidget(label("尚未接管 Bot，请在连接与设置中发现并接入。", "Muted", True), 0, 0)
        self.account_selector.blockSignals(True)
        self.account_selector.clear()
        self.account_selector.addItems(list(self.client.bots))
        self.account_selector.blockSignals(False)
        if self.current_bot not in self.client.bots:
            self.current_bot = next(iter(self.client.bots), "")

    def select_bot(self, name=None):
        if name and name in self.client.bots:
            self.current_bot = name
        name = self.current_bot
        self.account_selector.blockSignals(True)
        self.account_selector.setCurrentText(name)
        self.account_selector.blockSignals(False)
        self.plan_panel.setEnabled(bool(name))
        self.plan_enabled.setEnabled(bool(name))
        if not name:
            self.plan_enabled.setChecked(False)
            self.render_schedules()
            self.refresh_bots()
            return
        bot, plan = self.client.bots[name], self.config.bots[name]
        self.bot_cards[name].setChecked(True)
        self.details.setText(bot.persona.replace(" · 演示", ""))
        self.account_detail.setText(f"{name}  ·  游戏库 {len(bot.library)} 款")
        self.plan_enabled.setChecked(plan.enabled)
        self.online.setChecked(bot.online)
        self.failure.setChecked(bot.failure)
        self.render_schedules()
        for widget in self.plan_panel.findChildren(MotionButton):
            widget.set_motion_enabled(self.motion_toggle.isChecked())
        self.refresh_bots()

    def render_schedules(self):
        clear_layout(self.schedule_container)
        self.schedule_badges = {}
        name = self.selected_name()
        if not name:
            self.plan_caption.setText("尚未接管 Bot")
            self.schedule_container.addWidget(label("先接入已有 Bot，再添加计划。", "Muted"))
            return
        plan = self.config.bots[name]
        self.plan_caption.setText(f"{name} · 每天重复 · {self.config.timezone} · 保存后自动生效")
        if not plan.schedules:
            empty, content = card("Guide", 24)
            content.addWidget(label("还没有安排游戏时间", "Heading"))
            content.addWidget(label("先挑一款游戏，再选一个你喜欢的时间段。其余的交给自动调度。", "Body", True))
            button("添加第一个计划", lambda: self.edit_schedule(new=True), content, "Primary")
            self.schedule_container.addWidget(empty)
            return
        for index in sorted(range(len(plan.schedules)), key=lambda i: plan.schedules[i].start):
            schedule = plan.schedules[index]
            box, content = card(margins=16)
            content.setSpacing(9)
            header = QHBoxLayout()
            suffix = "  次日" if schedule.end < schedule.start else ""
            header.addWidget(label(f"{schedule.start} — {schedule.end}{suffix}", "TimeRange"))
            header.addStretch()
            badge = label("每天", "Muted")
            self.schedule_badges[schedule.id] = badge
            header.addWidget(badge)
            content.addLayout(header)
            content.addWidget(label(self.game_names(name, schedule.games), "Body", True))
            if schedule.display_game is not None:
                content.addWidget(label('运行全部 · 优先展示：' + self.game_names(name, [schedule.display_game]), 'Muted', True))
            actions = QHBoxLayout()
            enabled = QCheckBox("已启用" if schedule.enabled else "已暂停")
            enabled.setChecked(schedule.enabled)
            enabled.clicked.connect(lambda checked, index=index: self.toggle_schedule(index, checked))
            actions.addWidget(enabled)
            actions.addStretch()
            button("编辑", lambda checked=False, index=index: self.edit_schedule(index=index), actions, "Subtle")
            button("删除", lambda checked=False, index=index: self.delete_schedule(index), actions, "Danger")
            content.addLayout(actions)
            self.schedule_container.addWidget(box)

    def now(self):
        if self.simulate.isChecked():
            from zoneinfo import ZoneInfo
            value = self.sim_time.dateTime()
            date, time = value.date(), value.time()
            return datetime(date.year(), date.month(), date.day(), time.hour(), time.minute(), time.second(),
                            tzinfo=ZoneInfo(self.config.timezone))
        return local_now(self.config)

    def game_names(self, name, games):
        library = {game.app_id: game.name for game in self.client.bots[name].library}
        return "、".join(library.get(game, str(game)) for game in games) or "还没到游戏时间"

    def status_text(self, name):
        bot = self.client.bots[name]
        decision = self.scheduler.decisions.get(name)
        if not bot.online:
            return "账号离线"
        if decision and decision.error:
            return "连接遇到问题"
        if bot.games:
            return "模拟挂机中"
        if not self.config.bots[name].enabled:
            return "自动计划已暂停"
        return "等待下次计划" if self.config.bots[name].schedules else "等待添加计划"

    def display_decision(self, name):
        return self.scheduler.decisions.get(name)

    def refresh_bots(self):
        now = self.now()
        self.timeline.set_state(self.config.bots.get(self.selected_name(), BotPlan()), now)
        self.clock.setText(now.strftime("%m月%d日  %H:%M:%S") + (" · 演示时间" if self.simulate.isChecked() else ""))
        self.metrics[0].setText(f"{sum(bot.online for bot in self.client.bots.values())} / {len(self.client.bots)}")
        self.metrics[1].setText(str(sum(bool(bot.games) and bot.online for bot in self.client.bots.values())))
        self.metrics[2].setText(str(sum(s.enabled for plan in self.config.bots.values() if plan.enabled and plan.managed for s in plan.schedules)))
        if not self.selected_name():
            self.remaining.setText("")
            self.progress.setValue(0)
            self.hero_summary.setText("尚未接管 Bot")
            self.details.setText("请先接入本机已有 Bot")
            self.account_detail.setText("")
            self.current_status.setText("未接管")
            self.current_game.setText("")
            self.timing.setText("")
            self.remaining.hide()
            self.progress.hide()
            self.error.hide()
            return
        self.hero_summary.setText(f"{self.selected_name()}  /  {self.status_text(self.selected_name())}\n每天自动协调 · {self.config.timezone}")
        for name, bot in self.client.bots.items():
            widget = self.bot_cards[name]
            widget.connection.setText("● 在线" if bot.online else "○ 离线")
            widget.connection.setStyleSheet(f"color: {theme.MINT if bot.online else theme.MUTED};")
            widget.status.setText(self.game_names(name, bot.games) if bot.games else self.status_text(name))
            widget.setAccessibleName(f"{name}，{self.status_text(name)}，点击查看计划")
        name = self.selected_name()
        bot, decision = self.client.bots[name], self.display_decision(name)
        self.current_status.setText(self.status_text(name))
        self.current_game.setText(self.game_names(name, bot.games))
        self.progress.setValue(0)
        self.remaining.setText("")
        self.remaining.setVisible(False)
        self.progress.setVisible(False)
        self.timing.setText("添加计划后，会在设定的时间自动开始。")
        self.error.setVisible(bool(decision and decision.error))
        if decision:
            self.error.setText(decision.error + "。可以在演示工具中恢复状态，然后重试。" if decision.error else "")
            if decision.end:
                seconds = max(0, int(decision.end.timestamp() - now.timestamp()))
                self.timing.setText(f"本段计划 {decision.schedule.start} — {decision.schedule.end}\n"
                                    f"{decision.end:%m月%d日 %H:%M} 结束" + (" · 尚未成功执行" if decision.error else " · 剩余时间"))
                self.remaining.setVisible(True)
                self.remaining.setText(f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}")
                schedule = decision.schedule
                duration = (minute(schedule.end) - minute(schedule.start)) % 1440 * 60
                self.progress.setValue(round(1000 * max(0, min(1, 1 - seconds / duration))))
                self.progress.setVisible(True)
            elif decision.next_start:
                self.timing.setText(f"下次开始\n{decision.next_start:%m月%d日  %H:%M}")
            elif self.config.bots[name].account_paused:
                self.timing.setText("登录后可恢复原计划")
            elif not self.config.bots[name].enabled:
                self.timing.setText("打开自动执行即可恢复")
            elif self.config.bots[name].schedules:
                self.timing.setText("请在每日计划中启用时段")
        for schedule in self.config.bots[name].schedules:
            badge = self.schedule_badges.get(schedule.id)
            if badge:
                active = decision and decision.schedule and decision.schedule.id == schedule.id
                badge.setText("执行遇到问题" if active and decision.error else "当前时间段" if active
                              else "已暂停" if not schedule.enabled or not self.config.bots[name].enabled else "每天重复")
                role = "Badge" if active else "Muted"
                if badge.objectName() != role:
                    badge.setObjectName(role)
                    badge.style().unpolish(badge)
                    badge.style().polish(badge)

    def commit(self, candidate):
        try:
            self.store.save(candidate)
        except Exception as error:
            QMessageBox.warning(self, "计划还没有保存", str(error) + "\n\n原来的计划保持不变，请调整后重试。")
            return False
        self.config = candidate
        self.saved.setText(f"已保存 {local_now(candidate):%H:%M:%S} · {self.store.path}")
        self.save_summary.setText(f"已自动保存 · {local_now(candidate):%H:%M}")
        self.zone_summary.setText(candidate.timezone)
        self.select_bot()
        self.check()
        self.notice.show_message("计划已保存到本机")
        return True

    def save_timezone(self):
        candidate = deepcopy(self.config)
        candidate.timezone = self.timezone.text().strip()
        if not self.commit(candidate):
            self.timezone.setText(self.config.timezone)

    def toggle_plan(self):
        if not self.selected_name():
            return
        candidate = deepcopy(self.config)
        candidate.bots[self.selected_name()].enabled = self.plan_enabled.isChecked()
        if not self.commit(candidate):
            self.select_bot()

    def toggle_schedule(self, index, enabled):
        candidate = deepcopy(self.config)
        candidate.bots[self.selected_name()].schedules[index].enabled = enabled
        if not self.commit(candidate):
            self.render_schedules()

    def edit_schedule(self, new=False, index=None, duplicate=False):
        name = self.selected_name()
        if not name:
            return
        if not new and index is None:
            return
        current = None if new else self.config.bots[name].schedules[index]
        template = current if duplicate else None
        if duplicate:
            new, current = True, None
        dialog = ScheduleDialog(self.client.bots[name], current, self, template=template)
        for widget in dialog.findChildren(MotionButton):
            widget.set_motion_enabled(self.motion_toggle.isChecked())
        while dialog.exec() == QDialog.DialogCode.Accepted:
            candidate = deepcopy(self.config)
            if new:
                candidate.bots[name].schedules.append(dialog.value())
            else:
                candidate.bots[name].schedules[index] = dialog.value()
            if self.commit(candidate):
                break
        dialog.deleteLater()

    def delete_schedule(self, index):
        schedule = self.config.bots[self.selected_name()].schedules[index]
        if QMessageBox.question(self, "删除计划", f"删除每天 {schedule.start} — {schedule.end} 的计划？") != QMessageBox.StandardButton.Yes:
            return
        candidate = deepcopy(self.config)
        del candidate.bots[self.selected_name()].schedules[index]
        self.commit(candidate)

    def change_mock(self):
        name = self.selected_name()
        bot = self.client.bots[name]
        bot.online, bot.failure = self.online.isChecked(), self.failure.isChecked()
        if not bot.online:
            bot.games = ()
        self.scheduler.invalidate(name)
        self.check()

    def sim_changed(self):
        if self.simulate.isChecked():
            self.check()

    def advance(self, seconds):
        if not self.simulate.isChecked():
            self.simulate.setChecked(True)
        self.sim_time.setDateTime(self.sim_time.dateTime().addSecs(seconds))

    def try_demo(self):
        # 使用现有计划而非硬编码时间，用户修改演示配置后仍可体验。
        choices = [self.selected_name()] + [name for name in self.client.bots if name != self.selected_name()]
        selected = None
        for name in choices:
            plan = self.config.bots[name]
            bot = self.client.bots[name]
            if plan.enabled and bot.online and not bot.failure:
                selected = next(((name, schedule) for schedule in plan.schedules if schedule.enabled), None)
                if selected:
                    break
        if selected is None:
            QMessageBox.information(self, "先添加一个计划", "请为一个在线账号添加并启用计划，再体验自动挂机。")
            return
        name, schedule = selected
        self.select_bot(name)
        self.simulate.setChecked(True)
        now = local_now(self.config)
        hour, minute = map(int, schedule.start.split(":"))
        self.sim_time.setDateTime(QDateTime(now.year, now.month, now.day, hour, minute, 0))
        self.check()
        self.show_page(0)
        self.scroll.ensureWidgetVisible(self.status_card)
        self.notice.show_message("已进入演示计划，可在演示设置中调整时间")

    def show_help(self):
        QMessageBox.information(self, "开始使用", "1. 点击账号卡片，选择要管理的账号。\n\n"
            "2. 点击“添加计划”，选择游戏和每天的开始、结束时间。\n\n"
            "3. 保持“每天自动执行计划”开启，设置会自动保存。\n\n"
            "跨午夜示例：23:00 — 01:00。时间重叠时会提醒你。\n\n"
            "想快速体验？在控制总览点击“体验一次挂机”，或切换到“演示设置”调整时钟。\n\n"
            "演示模式不连接真实账号。开启菜单栏常驻后，关闭窗口可继续演示。")

    def check(self):
        self.scheduler.tick(self.config, self.now())
        self.last_check_real = datetime.now().astimezone()
        self.refresh_bots()

    def manual_check(self):
        self.check()
        failures = sum(bool(d.error) for d in self.scheduler.decisions.values())
        self.notice.show_message(f"检查完成 · {failures} 个账号需要处理" if failures else "检查完成 · 所有账号状态已更新")

    def heartbeat(self):
        now = datetime.now().astimezone()
        if self.last_check_real is None or abs((now - self.last_check_real).total_seconds()) >= 60:
            self.check()
        else:
            self.refresh_bots()
