"""Qt 主线程只展示快照，单个后台线程串行执行 ASF 请求。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
import sys

from PySide6.QtCore import QObject, Signal, QTimer, Qt
from PySide6.QtWidgets import (QLabel, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QHeaderView, QAbstractItemView)
from PySide6.QtWidgets import QLineEdit, QHBoxLayout, QFileDialog

from .ipc import LocalASF, BOT_NAME
from .mock import Bot
from .models import BotPlan, local_now
from .bot_control import managed_names, coordinate, validate_live_config
from .ipc import validate_bot_names
from .scheduler import Scheduler, Decision, occurrence
from .ui import MainWindow
from .ui import card, label, button
from .steam_status import SteamMonitor, SteamSnapshot, valid_steam_id
from .asf_process import ASFLauncher, ASFStarting, ASFLaunchError
from .runtime_ui import RuntimePanel
from .preferences import read_preferences, update_preferences
from .game_gallery import MediaService
from .account_ui import AccountPanelMixin
from PySide6.QtWidgets import QCheckBox, QComboBox


class Completion(QObject):
    ready = Signal(object)


class LiveWindow(AccountPanelMixin, MainWindow):
    def __init__(self, config, store):
        validate_live_config(config)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="asf-ipc")
        self.backend = LocalASF()
        self.init_account_state()
        self.launcher = ASFLauncher()
        self.startup_waiting = False
        preferences = read_preferences()
        self.steam_default = preferences.get('steam_feedback_enabled', True) is not False
        self.steam_by_bot = preferences.get('steam_feedback_by_bot', {})
        if not isinstance(self.steam_by_bot, dict):
            self.steam_by_bot = {}
        self.steam_enabled = False
        self.pending_removals = set()
        self.discovered_names = []
        self.discover_busy = False
        self.persona_targets = {}
        self.persona_statuses = {}
        self.feedback_generation = 0
        self.assets_enabled = preferences.get('game_media_enabled', True) is not False
        self.media_service = None
        self.engine = Scheduler(self.backend)
        self.busy = False
        self.pending = False
        self.closing = False
        self.closed_cleanly = False
        self.stop_waiting = []
        self.stop_confirmed = 0
        self.stopped = Completion()
        self.stopped.ready.connect(self.confirmed_stop)
        self.stop_retry = QTimer()
        self.stop_retry.setSingleShot(True)
        self.stop_retry.timeout.connect(self.check)
        self.completion = Completion()
        self.completion.ready.connect(self.completed)
        self.steam_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="steam-status")
        self.steam_monitor = SteamMonitor()
        self.steam_snapshot = SteamSnapshot()
        self.steam_busy = False
        self.steam_pending = False
        self.steam_force = False
        self.playtime_baseline = {}
        self.steam_completion = Completion()
        self.steam_completion.ready.connect(self.steam_completed)
        view = SimpleNamespace(bots={name: Bot(name, name, "", [], False) for name in managed_names(config)})
        super().__init__(config, store, client=view)
        self.media_service = MediaService(self) if self.assets_enabled else None
        self.setWindowTitle("ASFManager · 本机 Bot")
        self.nav_group.buttons()[2].setText("连接与设置")
        replacements = {
            "●  本地模拟模式": "●  真实 ASF · 已选 Bot",
            "●  模拟数据 / 未连接 ASF": "真实 IPC · 127.0.0.1:1242",
            "模拟连接状态": "ASF 登录状态",
            "正在挂机": "已配置游戏",
            "当前运行中的账号": "配置反馈，非 Steam 实际时长",
            "演示不会累计 Steam 时长": "仅接管已选 Bot · 时间段外停止游戏",
            "关闭应用会停止模拟调度。": "退出时清空已接管 Bot 的游戏列表。ASF 重载配置时可能短暂重新登录。",
            "用演示时钟快速验证计划": "真实 ASF 连接与调度",
            "固定时间不会自动前进；取消勾选回到真实时间。故障开关只影响当前账号。":
                "仅接管已选 Bot；时间段外清空游戏列表，自动卡牌挂机保持暂停。下方可查看 Steam 公开状态与累计时长。",
        }
        for widget in self.findChildren(QLabel):
            if widget.text() in replacements:
                widget.setText(replacements[widget.text()])
        for widget in (self.simulate, self.sim_time, self.online, self.failure):
            widget.setEnabled(False)
            widget.hide()
        for widget in self.findChildren(QPushButton):
            if widget.text() in ("+1 分钟", "+1 小时") or "体验一次挂机" in widget.text():
                widget.hide()
        self.terminal = None
        if sys.platform == 'darwin':
            from .mac_terminal import BotTerminal
            self.terminal = BotTerminal(self)
        self.build_steam_panel()
        self.build_asf_settings()
        self.build_bot_settings()
        self.build_account_panel()
        self.runtime_panel = RuntimePanel(self)
        self.diagnosis = label("", "Body", True)
        self.diagnosis.setTextFormat(Qt.TextFormat.PlainText)
        self.status_card.layout().insertWidget(0, self.diagnosis)
        actions = QHBoxLayout()
        self.overview_account = label("", "Heading", True)
        self.overview_meta = label("", "Muted", True)
        self.overview_note = label("", "Muted", True)
        self.overview_login = button("手动登录", self.open_login, actions, "Primary")
        self.overview_refresh = button("刷新账号状态", lambda: self.run_account_action('refresh'), actions, "Subtle")
        self.overview_resume = button("恢复计划", lambda: self.run_account_action('resume'), actions, "Subtle")
        self.connection_action = button("连接设置", lambda: self.show_page(2), actions, "Subtle")
        self.status_card.layout().insertWidget(0, self.overview_account)
        self.status_card.layout().insertWidget(1, self.overview_meta)
        self.status_card.layout().insertLayout(2, actions)
        self.status_card.layout().insertWidget(3, self.overview_note)
        if self.terminal:
            terminal_row = QHBoxLayout()
            self.terminal_button = button('打开终端', self.terminal.open, terminal_row, 'Subtle')
            terminal_row.addStretch()
            self.status_card.layout().insertLayout(3, terminal_row)
        self.plan_check_button.setText("立即检查计划")
        self.page_layouts[0].insertWidget(0, self.status_card)
        self.select_bot()
        for widget in (self.current_game, self.details, self.hero_summary):
            widget.setTextFormat(Qt.TextFormat.PlainText)
        self.refresh_bots()

    def build_bot_settings(self):
        panel, layout = card()
        layout.addWidget(label("本机 Bot 接入", "Heading"))
        layout.addWidget(label("发现只读取本机 Bot 名称，不自动接管。接入后时间段外及正常退出会清空游戏，卡牌挂机保持暂停。", "Muted", True))
        row = QHBoxLayout()
        self.discover_button = button("发现已有 Bot", self.discover_bots, row, "Subtle")
        self.discovery_selector = QComboBox()
        self.discovery_selector.setAccessibleName("可接入的本机 Bot")
        row.addWidget(self.discovery_selector, 1)
        self.attach_button = button("接入所选 Bot", self.confirm_attach, row, "Primary")
        layout.addLayout(row)
        self.discovery_note = label("点击发现，只连接 127.0.0.1:1242。", "Muted", True)
        layout.addWidget(self.discovery_note)
        self.detach_button = button("从 ASFManager 移除当前 Bot", self.confirm_detach, layout, "Subtle")
        layout.addWidget(label("移除须先确认停止游戏；保留原计划和 ASF 账号配置。重新接入可恢复计划。", "Muted", True))
        self.page_layouts[2].insertWidget(0, panel)
        self.discovery_completion = Completion()
        self.discovery_completion.ready.connect(self.discovery_completed)
        self.update_management_buttons()

    def update_management_buttons(self):
        if not hasattr(self, "attach_button"):
            return
        self.attach_button.setEnabled(bool(self.discovery_selector.count()) and not self.closing and not self.discover_busy and not self.account_busy)
        self.discover_button.setEnabled(not self.closing and not self.discover_busy and not self.account_busy)
        name = self.selected_name()
        self.detach_button.setEnabled(bool(name) and name not in self.pending_removals and not self.closing and not self.account_busy)

    def discover_bots(self):
        if self.closing or self.closed_cleanly or self.discover_busy:
            return
        self.discover_busy = True
        self.discovered_names = []
        self.discovery_selector.clear()
        self.discovery_note.setText("正在后台读取本机 Bot 名称…")
        self.update_management_buttons()
        def discover():
            self.launcher.reconnect(self.account_cancelled, timeout=30)
            return self.backend.discover()
        future = self.executor.submit(discover)
        future.add_done_callback(lambda done: self.discovery_completion.ready.emit(done))

    def discovery_completed(self, future):
        self.discover_busy = False
        if self.closing or self.closed_cleanly:
            return
        try:
            self.discovered_names = validate_bot_names(future.result())
            self.refresh_discovery_choices()
            self.discovery_note.setText("仅显示受支持的本机 Bot 名称；接入前可核对目标与停止策略。" if self.discovered_names else
                                        "没有发现受支持的 Bot；支持英文字母、数字、下划线和连字符名称。")
        except Exception as error:
            self.discovered_names = []
            self.discovery_selector.clear()
            self.discovery_note.setText(str(error) if isinstance(error, ASFLaunchError) else
                f"本机 Bot 发现失败（{type(error).__name__}），请检查连接后重试。")
        self.update_management_buttons()

    def refresh_discovery_choices(self):
        self.discovery_selector.clear()
        self.discovery_selector.addItems([name for name in self.discovered_names
            if name not in self.config.bots or not self.config.bots[name].managed])
        self.update_management_buttons()

    def confirm_attach(self):
        name = self.discovery_selector.currentText()
        if not name or self.closing:
            return
        restored = name in self.config.bots
        message = (f"接入本机 Bot：{name}？\n" +
            ("将恢复保留的原计划与启用状态。\n" if restored else "新 Bot 默认不启用计划、不读取 Steam 公开反馈。\n") +
            "接入后时间段外和正常退出均会清空游戏，卡牌挂机保持暂停。")
        if QMessageBox.question(self, "接入已有 Bot", message) == QMessageBox.StandardButton.Yes:
            self.attach_bot(name)

    def attach_bot(self, name):
        if self.closing or self.closed_cleanly or self.account_busy or name not in self.discovered_names or name in self.client.bots:
            return False
        validate_bot_names([*self.config.bots.keys(), name] if name not in self.config.bots else self.config.bots)
        candidate = deepcopy(self.config)
        candidate.mode = "live"
        if name in candidate.bots:
            candidate.bots[name].managed = True
        else:
            # Persist opt-out before adopting a new Bot, including a newly added
            # IdleBot. A settings failure must never enable public feedback.
            changes = dict(self.steam_by_bot, **{name: False})
            try:
                update_preferences({'steam_feedback_by_bot': changes})
            except Exception as error:
                self.discovery_note.setText(f"隐私设置未保存（{type(error).__name__}），未接入 Bot。")
                return False
            self.steam_by_bot = changes
            candidate.bots[name] = BotPlan(enabled=False)
        try:
            self.store.save(candidate)
        except Exception as error:
            self.discovery_note.setText(f"接入未保存（{type(error).__name__}），原计划保持不变。")
            return False
        self.config = candidate
        self.client.bots[name] = Bot(name, name, "", [], False)
        self.rebuild_bot_cards()
        self.select_bot(name)
        self.refresh_discovery_choices()
        self.check()
        self.notice.show_message("已接入本机 Bot，正在后台核对配置")
        return True

    def confirm_detach(self):
        name = self.selected_name()
        if not name or self.closing:
            return
        message = f"从 ASFManager 移除 {name}？\n先停止该 Bot 的游戏并确认卡牌挂机暂停，再解除接管。\n原计划保留，ASF Bot 与账号配置不会删除；失败时保持接管并重试。"
        if QMessageBox.question(self, "从 ASFManager 移除 Bot", message) == QMessageBox.StandardButton.Yes:
            self.request_detach(name)

    def request_detach(self, name):
        if self.closing or self.closed_cleanly or self.account_busy or name not in self.client.bots or name in self.pending_removals:
            return False
        self.pending_removals.add(name)
        self.persona_targets.pop(name, None)
        self.select_bot()
        self.update_management_buttons()
        self.check()
        return True

    def finish_detach(self, name):
        candidate = deepcopy(self.config)
        candidate.bots[name].managed = False
        try:
            self.store.save(candidate)
        except Exception as error:
            self.notice.show_message(f"游戏已停止，但移除未保存（{type(error).__name__}）；保持接管并重试")
            return False
        self.config = candidate
        self.pending_removals.discard(name)
        self.persona_targets.pop(name, None)
        self.persona_statuses.pop(name, None)
        self.client.bots.pop(name, None)
        self.account_checked.pop(name, None)
        self.account_unconfirmed.pop(name, None)
        self.account_notes.pop(name, None)
        self.account_snapshots.pop(name, None)
        self.scheduler.decisions.pop(name, None)
        self.feedback_generation += 1
        self.steam_snapshot = SteamSnapshot()
        self.playtime_baseline.clear()
        self.rebuild_bot_cards()
        self.select_bot()
        self.refresh_discovery_choices()
        self.notice.show_message("已停止游戏并从 ASFManager 移除；原计划保留")
        return True

    def commit(self, candidate):
        if self.closing or self.closed_cleanly:
            return False
        return super().commit(candidate)

    def edit_schedule(self, new=False, index=None, duplicate=False):
        if self.closing or self.selected_name() in self.pending_removals:
            return
        super().edit_schedule(new, index, duplicate)

    def build_asf_settings(self):
        layout = self.tools.layout()
        layout.insertWidget(0, label("外部 ASF 启动路径 · 已运行时直接连接", "Heading"))
        row = QHBoxLayout()
        self.asf_path = QLineEdit(str(self.launcher.executable))
        row.addWidget(self.asf_path, 1)
        button("选择 ASF", self.choose_asf, row, "Subtle")
        button("使用外部 ASF", self.save_asf_path, row, "Primary")
        layout.insertLayout(1, row)
        persona_row = QHBoxLayout()
        persona_row.addWidget(label('Steam 状态', 'Body'))
        self.persona_combo = QComboBox()
        for title, value in (('保持 ASF 现有状态', None), ('在线', 1), ('离开', 3), ('忙碌', 2), ('隐身', 7)):
            self.persona_combo.addItem(title, value)
        self.persona_combo.activated.connect(self.choose_persona)
        persona_row.addWidget(self.persona_combo)
        self.persona_label = label('等待读取 ASF 当前状态', 'Muted', True)
        persona_row.addWidget(self.persona_label, 1)
        layout.insertLayout(2, persona_row)
        self.steam_toggle = QCheckBox('读取并显示 Steam 当前游戏与时长（官方公开反馈）')
        self.steam_toggle.setChecked(self.steam_enabled)
        self.steam_toggle.toggled.connect(self.toggle_steam_feedback)
        layout.insertWidget(3, self.steam_toggle)
        self.assets_toggle = QCheckBox('自动获取游戏名称、图标和封面（仅 Steam 官方）')
        self.assets_toggle.setChecked(self.assets_enabled)
        self.assets_toggle.toggled.connect(self.toggle_game_media)
        layout.insertWidget(4, self.assets_toggle)
        layout.insertWidget(5, label('Steam 展示哪款游戏在每个计划内选择；隐身不会保证向其他用户展示游戏。', 'Muted', True))

    @property
    def desired_persona(self):
        return self.persona_targets.get(self.selected_name())

    def choose_persona(self, index):
        name = self.selected_name()
        if not name or self.closing or name in self.pending_removals:
            return
        value = self.persona_combo.itemData(index)
        if value is None:
            self.persona_targets.pop(name, None)
        else:
            self.persona_targets[name] = value
        self.update_persona_label()
        self.check()

    def update_persona_label(self):
        if not hasattr(self, "persona_label"):
            return
        titles = {1: '在线', 2: '忙碌', 3: '离开', 7: '隐身'}
        name = self.selected_name()
        self.persona_combo.setEnabled(bool(name) and name not in self.pending_removals and not self.closing and not self.account_busy)
        self.persona_label.setText('状态待确认，正在重试…' if name in self.persona_targets else
            'ASF 配置状态：' + titles.get(self.persona_statuses.get(name), '未返回 / 其他状态'))

    def select_bot(self, name=None):
        previous = getattr(self, "current_bot", "")
        super().select_bot(name)
        selected = self.selected_name()
        self.steam_enabled = bool(selected) and self.steam_by_bot.get(selected,
            self.steam_default if selected == BOT_NAME else False) is True and not self.config.bots[selected].account_paused
        if getattr(self, 'terminal', None) and self.terminal.name and self.terminal.name != selected:
            self.terminal.close()
        if hasattr(self, 'terminal_button'):
            self.terminal_button.setEnabled(bool(selected) and not self.closing and selected not in self.pending_removals)
        if previous != selected:
            self.feedback_generation += 1
            self.steam_snapshot = SteamSnapshot()
            self.playtime_baseline.clear()
            if hasattr(self, "playtime_table"):
                self.playtime_table.setRowCount(0)
            self.steam_render_key = None
            if hasattr(self, "persona_combo"):
                self.persona_combo.setCurrentIndex(0)
        if hasattr(self, "steam_toggle"):
            self.steam_toggle.blockSignals(True)
            self.steam_toggle.setChecked(self.steam_enabled)
            self.steam_toggle.setEnabled(bool(selected) and not self.closing and not self.config.bots[selected].account_paused)
            self.steam_toggle.blockSignals(False)
        if hasattr(self, "steam_panel"):
            self.steam_panel.setVisible(True)
        self.plan_panel.setEnabled(bool(selected) and selected not in self.pending_removals and not self.closing and not self.account_busy)
        self.plan_enabled.setEnabled(self.plan_panel.isEnabled())
        self.update_persona_label()
        self.update_management_buttons()
        self.update_account_panel()
        self.refresh_bots()
        if previous != selected and hasattr(self, "steam_panel"):
            self.refresh_steam()

    def save_preference(self, key, checked, widget):
        try:
            update_preferences({key: checked})
            return True
        except Exception as error:
            widget.blockSignals(True)
            widget.setChecked(not checked)
            widget.blockSignals(False)
            QMessageBox.warning(self, '设置未保存', f'本机设置写入失败（{type(error).__name__}）')
            return False

    def toggle_steam_feedback(self, checked):
        name = self.selected_name()
        if not name or self.config.bots[name].account_paused:
            return
        changes = dict(self.steam_by_bot, **{name: checked})
        if not self.save_preference('steam_feedback_by_bot', changes, self.steam_toggle):
            self.steam_toggle.blockSignals(True)
            self.steam_toggle.setChecked(self.steam_enabled)
            self.steam_toggle.blockSignals(False)
            return
        self.steam_by_bot = changes
        self.steam_enabled = checked
        self.feedback_generation += 1
        self.steam_snapshot = SteamSnapshot()
        self.playtime_baseline.clear()
        self.steam_panel.setVisible(True)
        self.refresh_bots()
        if checked:
            self.refresh_steam(force=True)

    def toggle_game_media(self, checked):
        if not self.save_preference('game_media_enabled', checked, self.assets_toggle):
            return
        self.assets_enabled = checked
        if self.media_service:
            self.media_service.shutdown()
        self.media_service = MediaService(self) if checked else None

    def choose_asf(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 ArchiSteamFarm", str(self.launcher.executable.parent))
        if path:
            self.asf_path.setText(path)

    def save_asf_path(self):
        try:
            self.launcher.save_path(self.asf_path.text().strip())
            self.launcher.retry()
            self.runtime_panel.refresh()
            if self.client.bots:
                self.manual_check()
            else:
                self.discover_bots()
        except Exception as error:
            QMessageBox.warning(self, "ASF 路径未保存", str(error))

    def build_steam_panel(self):
        panel, layout = card()
        self.steam_panel = panel
        panel.setVisible(True)
        layout.addWidget(label("Steam 实际反馈", "Heading"))
        self.steam_presence = label("等待读取 Steam 公开状态…", "Body", True)
        self.steam_presence.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.steam_presence)
        self.steam_evidence = label("", "Muted", True)
        layout.addWidget(self.steam_evidence)
        self.steam_updated = label("", "Muted", True)
        layout.addWidget(self.steam_updated)
        self.playtime_table = QTableWidget(0, 3)
        self.playtime_table.setObjectName("SteamPlaytime")
        self.playtime_table.setAlternatingRowColors(True)
        self.playtime_table.setShowGrid(False)
        self.style_playtime_table()
        self.playtime_table.setHorizontalHeaderLabels(["游戏 / AppID", "Steam 累计时长", "本次观察变化"])
        self.playtime_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.playtime_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.playtime_table.verticalHeader().hide()
        self.playtime_table.verticalHeader().setDefaultSectionSize(40)
        self.playtime_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.playtime_table.setMinimumHeight(180)
        layout.addWidget(self.playtime_table)
        self.playtime_note = label("", "Muted", True)
        layout.addWidget(self.playtime_note)
        actions = QHBoxLayout()
        self.steam_refresh_button = button("刷新 Steam 反馈", lambda: self.refresh_steam(force=True), actions, "Subtle")
        button("公开反馈设置", lambda: self.show_page(2), actions, "Subtle")
        layout.addLayout(actions)
        layout.addWidget(label("Steam 公开状态只展示单款游戏，不能枚举多开列表。累计时长可能延迟、舍入；"
                               "观察到增长也可能包含其他设备的运行时间。", "Muted", True))
        self.page_layouts[0].insertWidget(self.page_layouts[0].count() - 1, panel)
        self.render_steam()

    def style_playtime_table(self):
        from . import theme
        self.playtime_table.setStyleSheet(f"""
            QTableWidget#SteamPlaytime {{ background: {theme.SURFACE_2}; alternate-background-color: {theme.SURFACE};
                border: 1px solid {theme.LINE}; border-radius: 12px; color: {theme.TEXT}; }}
            QTableWidget#SteamPlaytime::item {{ padding: 8px; border-bottom: 1px solid {theme.LINE}; }}
            QHeaderView::section {{ background: {theme.SURFACE}; color: {theme.MUTED}; padding: 9px;
                border: none; border-bottom: 1px solid {theme.LINE}; font-weight: 600; }}
        """)

    def apply_theme_styles(self):
        super().apply_theme_styles()
        if hasattr(self, "playtime_table"):
            self.style_playtime_table()

    def refresh_steam(self, force=False):
        name = self.selected_name()
        if self.closing or self.closed_cleanly or not self.steam_enabled or not name:
            return
        if self.steam_busy:
            self.steam_pending = True
            return
        steam_id = str(self.client.bots[name].steam_id)
        if not valid_steam_id(steam_id):
            self.render_steam()
            return
        if self.steam_snapshot.steam_id != steam_id:
            self.steam_snapshot = SteamSnapshot(steam_id=steam_id)
            self.playtime_baseline.clear()
            self.render_steam()
        self.steam_busy = True
        self.steam_pending = False
        self.render_steam()
        generation = self.feedback_generation
        future = self.steam_executor.submit(self.steam_monitor.refresh, steam_id, force=force)
        future.add_done_callback(lambda done: self.steam_completion.ready.emit((done, name, steam_id, generation)))

    def steam_completed(self, request):
        future, name, steam_id, generation = request
        self.steam_busy = False
        if self.closed_cleanly:
            return
        if (not self.steam_enabled or self.closing or name != self.selected_name()
                or generation != self.feedback_generation
                or steam_id != str(self.client.bots[name].steam_id)):
            self.refresh_steam(force=True)
            return
        try:
            result = future.result()
            if result.steam_id != steam_id:
                return
            if result.game_id is None and result.game_name:
                # Name-only presence: resolve against this Bot's library, only on a unique exact match.
                wanted = result.game_name.casefold()
                matches = {game.app_id for game in self.client.bots[name].library if game.name.strip().casefold() == wanted}
                if len(matches) == 1:
                    result.game_id = matches.pop()
                    result.game_source = (result.game_source or "profile") + "+library"
            self.steam_snapshot = result
            for app_id, record in result.playtimes.items():
                key = (name, result.steam_id, app_id, record.approximate, result.playtime_source)
                self.playtime_baseline.setdefault(key, record.minutes)
        except Exception as error:
            self.steam_snapshot.profile_error = f"Steam 反馈读取失败（{type(error).__name__}）"
            self.steam_snapshot.playtime_error = "本轮刷新失败，显示上次读取的时长与时间戳。"
        self.render_steam()
        self.refresh_bots()
        if self.steam_pending:
            self.refresh_steam(force=True)

    def steam_summary(self):
        name = self.selected_name()
        if name and self.config.bots[name].account_paused:
            return "账号维护暂停中，暂不读取 Steam 公开反馈"
        if not self.steam_enabled:
            return 'Steam 公开反馈已关闭'
        data = self.steam_snapshot
        if data.profile_error:
            return "Steam 状态读取失败" + ("，保留上次记录" if data.profile_at else "，尚无成功记录")
        if not data.profile_at:
            if name and not valid_steam_id(str(self.client.bots[name].steam_id)):
                return "尚未获得账号身份，请先确认 ASF 已登录"
            return "正在读取 Steam 公开反馈…" if self.steam_busy else "等待刷新 Steam 公开反馈"
        if not self.steam_presence_fresh():
            return "Steam 状态已过期，等待刷新"
        if data.visibility != "public":
            return "Steam 资料未公开，无法确认当前游戏"
        if data.game_name or data.game_id:
            return "Steam 当前展示：" + (data.game_name or str(data.game_id))
        if data.online_state in ("in-game", "ingame"):
            return "Steam 显示游戏中，但未公开具体游戏（请将 Steam 隐私中的“游戏详情”设为公开）"
        if data.online_state == "online":
            return "Steam 在线，未展示游戏"
        return "Steam 未展示游戏（离线或状态未知，不能确认已停止）"

    def steam_presence_fresh(self):
        at = self.steam_snapshot.profile_at
        return bool(at and (datetime.now(timezone.utc) - at).total_seconds() <= 180)

    def render_steam(self):
        if not hasattr(self, "steam_presence"):
            return
        from zoneinfo import ZoneInfo
        data = self.steam_snapshot
        name = self.selected_name()
        self.steam_refresh_button.setEnabled(bool(name) and self.steam_enabled and not self.steam_busy and not self.closing)
        self.steam_refresh_button.setText("正在读取…" if self.steam_busy else "刷新 Steam 反馈")
        self.playtime_table.setVisible(bool(name) and self.steam_enabled)
        if not name:
            self.playtime_table.setRowCount(0)
            self.steam_presence.setText("尚未接管 Bot")
            self.steam_evidence.setText("")
            self.steam_updated.setText("")
            self.playtime_note.setText("")
            return
        decision = self.display_decision(name)
        target = decision.games
        chosen = decision.schedule.display_game if decision.schedule else None
        planned = {game for schedule in self.config.bots[name].schedules for game in schedule.games}
        key = (name, self.steam_enabled, self.config.bots[name].account_paused, self.steam_busy,
               str(self.client.bots[name].steam_id), id(data), data.profile_error, data.playtime_error, tuple(target), chosen, tuple(sorted(planned)),
               self.config.timezone, self.steam_presence_fresh(), id(self.client.bots[name].library))
        if getattr(self, "steam_render_key", None) == key:
            return
        self.steam_render_key = key
        self.steam_presence.setText(self.steam_summary())
        if not self.steam_enabled:
            self.steam_evidence.setText("可在公开反馈设置中单独开启当前 Bot 的读取；反馈开关不影响计划调度。")
            self.steam_updated.setText("")
            self.playtime_note.setText("")
            self.playtime_table.setRowCount(0)
            return
        if data.profile_error or not self.steam_presence_fresh() or data.visibility != "public":
            evidence = (data.profile_error + "。" if data.profile_error else "") + "暂不能用 Steam 状态确认计划。"
        elif data.game_id is not None:
            if chosen is not None and data.game_id == chosen:
                evidence = "Steam 正在展示指定游戏。其他游戏的运行状态无法通过公开资料逐一确认。"
            elif chosen is not None and data.game_id in target:
                evidence = "Steam 展示了计划中的其他游戏，未按首位展示指定游戏；可稍后刷新，Steam 不保证展示顺序。"
            else:
                evidence = ("已观察到一个目标游戏；其余多开游戏仍不可确认。" if data.game_id in target
                            else "Steam 展示的游戏与当前计划目标不一致，请检查其他客户端或等待状态更新。")
        elif data.game_name:
            evidence = "Steam 返回了游戏名称，但未在游戏库中唯一匹配到 AppID，暂不能核对计划。"
        elif data.online_state in ("in-game", "ingame"):
            evidence = ("Steam 显示游戏中，但公开资料未包含具体游戏，通常是“游戏详情”隐私不是公开；"
                        "可将其设为公开，或配置 Steam Web API 密钥作为补充来源。")
        else:
            evidence = "当前未观察到目标游戏；Steam 状态可能延迟或受游戏详情隐私影响。" if target else "公开状态未显示游戏；不能据此证明所有多开游戏均已停止。"
        self.steam_evidence.setText(evidence)
        def stamp(value):
            return value.astimezone(ZoneInfo(self.config.timezone)).strftime("%m-%d %H:%M:%S") if value else "尚未成功读取"
        self.steam_updated.setText(f"来源：Steam 公开资料 · 状态更新 {stamp(data.profile_at)}\n"
                                   f"时长来源：{data.playtime_source or '尚无数据'} · 更新 {stamp(data.playtime_at)}")
        ids = sorted(planned | set(target) | ({data.game_id} if data.game_id else set()))
        if not ids:
            ids = sorted(data.playtimes)
        self.playtime_table.setRowCount(len(ids))
        library = {game.app_id: game.name for game in self.client.bots[name].library}
        for row, app_id in enumerate(ids):
            record = data.playtimes.get(app_id)
            game_title = library.get(app_id) or (record.name if record else str(app_id))
            delta = "尚无基准记录"
            if record:
                baseline = self.playtime_baseline.get((name, data.steam_id, app_id, record.approximate, data.playtime_source), record.minutes)
                change = record.minutes - baseline
                delta = ("较首次读取减少，等待核实" if change < 0 else
                         f"+{change / 60:g} 小时（粗略）" if record.approximate else f"+{change} 分钟")
            for col, text in enumerate((f"{game_title} · {app_id}", record.display() if record else "未返回（不代表 0）", delta)):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.playtime_table.setItem(row, col, item)
        self.playtime_table.setFixedHeight(min(360, max(160, 40 + 40 * len(ids))))
        self.playtime_note.setText(data.playtime_error or ("累计时长覆盖公开资料中的部分近期游戏；未列出的计划游戏显示未知。"
            "变化从本次打开首次读取计算。可选 Steam Web API 获取更完整的分钟数据，配置方法见 README。" if "公开资料" in data.playtime_source else
            "变化以本次打开后的首次成功读取为基准；不是本计划独占累计时长。"))

    def now(self):
        return local_now(self.config)

    def try_demo(self):
        return

    def change_mock(self):
        return

    def advance(self, seconds):
        return

    def show_page(self, index):
        super().show_page(index)
        if index == 2:
            self.page_title.setText("连接与设置")
            self.page_subtitle.setText("本机 Bot 的接入、移除、连接与计划设置。")

    def display_decision(self, name):
        # The worker can still be applying an older plan. Never mutate its snapshot.
        target = (Decision() if self.closing or name in self.pending_removals
                  else occurrence(self.config.bots[name], self.now()))
        last = self.scheduler.decisions.get(name)
        if last and last.games == target.games:
            target.error = last.error
        return target

    def awaiting_confirmation(self, name, target):
        last = self.scheduler.decisions.get(name)
        return not last or self.pending or last.games != target.games

    def status_text(self, name):
        if name in self.pending_removals:
            return "正在确认停止后移除"
        if name in self.account_unconfirmed:
            return self.account_unconfirmed[name]
        if self.config.bots[name].account_paused:
            return "账号维护暂停 · 原计划保留"
        bot = self.client.bots[name]
        if not bot.online and bot.required_input:
            return "等待账号验证 · 前往连接与设置"
        if not bot.online and (bot.keep_running is False or bot.asf_enabled is False):
            return "Bot 已停止 / 未启用"
        decision = self.display_decision(name)
        if not bot.online and bot.keep_running:
            return "Steam 未登录 · ASF 正在连接"
        if decision and decision.error:
            return "等待 ASF 确认 / 重试"
        if not self.client.bots[name].online:
            return "账号离线 / 正在连接"
        if self.awaiting_confirmation(name, decision):
            return "等待 ASF 确认计划"
        plan = self.config.bots[name]
        if not plan.enabled:
            return "自动计划已暂停"
        if not any(s.enabled for s in plan.schedules):
            return "尚无已启用的时间段"
        if decision and not decision.games:
            return "时间段外 · 等待下次计划"
        if name != self.selected_name():
            return "ASF 配置已确认"
        if not self.steam_enabled:
            return "配置已确认 · Steam 公开反馈已关闭"
        feedback = "Steam 反馈已更新" if self.steam_enabled and self.steam_presence_fresh() and not self.steam_snapshot.profile_error else "Steam 反馈待确认"
        return "配置已确认 · " + feedback

    def diagnosis_text(self, name):
        if name in self.pending_removals:
            return "确认游戏已停止并保存原计划后，会自动移除这个账号。"
        if name in self.account_unconfirmed:
            return "请检查本机 ASF 是否运行，再刷新账号状态。"
        plan, bot = self.config.bots[name], self.client.bots[name]
        if plan.account_paused:
            return "停止原因：账号维护暂停。确认 Steam 已登录后，点击“恢复计划”；原计划已保留。"
        if not bot.online:
            if bot.required_input:
                return "停止原因：Steam 账号尚未完成验证。点击“继续验证”查看当前步骤。"
            if bot.keep_running is False or bot.asf_enabled is False:
                return "停止原因：ASF Bot 已停止或未启用。点击“手动登录”启动此 Bot。"
            if bot.keep_running:
                return "停止原因：ASF 尚未登录 Steam，正在尝试连接。请检查 Steam 网络连接；计划保留，登录后自动重试。"
            return "尚未确认 ASF 连接。请检查本机连接与设置，再点击刷新状态。"
        decision = self.display_decision(name)
        if decision and decision.error:
            return "计划执行尚未确认。请检查本机 ASF 与游戏库后刷新状态。"
        if self.awaiting_confirmation(name, decision):
            return "当前显示本地计划，ASF 反馈会在回读配置后更新。"
        if not plan.enabled:
            return "自动执行已关闭。启用后按原时间段恢复。"
        if not any(s.enabled for s in plan.schedules):
            return "停止原因：没有已启用的时间段。请添加计划，或在每日计划中启用已有时间段。"
        if decision and not decision.games:
            return "当前在计划时段外，ASFManager 会清空此账号的计划游戏。"
        return "Steam 公开反馈可用于核对展示状态，读取失败不会暂停调度。"

    def refresh_bots(self):
        super().refresh_bots()
        name = self.selected_name()
        if hasattr(self, "diagnosis"):
            self.diagnosis.setText(self.diagnosis_text(name) if name else "请先到连接与设置接入本机 Bot。")
            self.connection_action.setEnabled(not self.closing)
        if not name:
            self.render_steam()
            return
        target = self.display_decision(name)
        desired = self.game_names(name, target.games) if target and target.games else "停止计划游戏"
        submitted = self.configured_text(name)
        self.current_game.setText(f"计划目标：{desired}\nASF 上次配置反馈：{submitted}\n{self.steam_summary()}")
        self.render_steam()
        if target and target.error:
            self.error.setText(target.error + "；请检查 ASF 后点击重试。")
        if name in self.pending_removals:
            self.current_status.setText("正在停止游戏并等待移除确认")

    def configured_text(self, name):
        if not name or name not in self.account_checked or name in self.account_unconfirmed:
            return "尚未确认"
        games = self.client.bots[name].games
        return self.game_names(name, games) if games else "空游戏列表"

    def check(self):
        if self.closed_cleanly:
            return
        if self.busy or self.account_busy:
            self.pending = True
            return
        self.stop_retry.stop()
        self.busy = True
        self.pending = False
        self.last_check_real = datetime.now().astimezone()
        config = deepcopy(self.config)
        stopping = self.closing
        removals = set(self.pending_removals)
        for name in managed_names(config):
            if stopping or name in removals:
                config.bots[name].enabled = False
        personas = {} if stopping else {name: value for name, value in self.persona_targets.items() if name not in removals}
        if stopping:
            self.stop_confirmed = 0
        future = self.executor.submit(self.run_cycle, config, personas, stopping)
        future.add_done_callback(lambda done: self.completion.ready.emit((done, stopping, personas, removals)))

    def confirmed_stop(self, name):
        if self.closing and not self.closed_cleanly and name in self.client.bots:
            self.stop_confirmed += 1
            if hasattr(self, "native"):
                self.native.refresh()

    def run_cycle(self, config, personas=None, stopping=False):
        self.startup_waiting = False
        try:
            if managed_names(config):
                self.launcher.ensure_running()
            return coordinate(self.backend, self.engine, config, personas, now=local_now(config),
                              on_stopped=self.stopped.ready.emit if stopping else None)
        except Exception as error:
            self.startup_waiting = isinstance(error, ASFStarting)
            decisions = {}
            for name in managed_names(config):
                self.engine.invalidate(name)
                decision = occurrence(config.bots[name], local_now(config))
                if self.startup_waiting:
                    decision.error = "本机 ASF 正在启动"
                elif isinstance(error, ASFLaunchError):
                    decision.error = str(error)
                else:
                    decision.error = "本机 ASF 连接尚未确认，请检查连接设置"
                decisions[name] = decision
            return {}, decisions, {}, {}

    def completed(self, result):
        future, stopping, personas, removals = result
        self.busy = False
        waiting = list(self.client.bots)
        try:
            bots, decisions, library_errors, statuses = future.result()
            for name in self.client.bots:
                old_id = self.client.bots[name].steam_id
                if name in bots:
                    self.client.bots[name] = bots[name]
                else:
                    self.client.bots[name].online = False
                if name == self.selected_name() and old_id != self.client.bots[name].steam_id:
                    self.feedback_generation += 1
                    self.steam_snapshot = SteamSnapshot()
                    self.playtime_baseline.clear()
                if name in decisions:
                    self.scheduler.decisions[name] = decisions[name]
                if name in statuses:
                    self.account_read_confirmed(name)
                    self.persona_statuses[name] = statuses[name]
                    if self.persona_targets.get(name) == statuses[name] == personas.get(name):
                        self.persona_targets.pop(name, None)
                elif name in decisions:
                    self.account_unconfirmed[name] = decisions[name].error
            if not stopping:
                for name in removals:
                    decision = decisions.get(name)
                    if decision is not None and not decision.error and not decision.games and name in bots and not bots[name].games:
                        self.finish_detach(name)
            self.update_persona_label()
            name = self.selected_name()
            if name:
                bot = self.client.bots[name]
                self.account_detail.setText(f"{name} · 游戏库 {len(bot.library)} 款" +
                    (f" · {library_errors[name]}" if library_errors.get(name) else ""))
            self.render_schedules()
            if stopping:
                waiting = [name for name in self.client.bots if name not in decisions or decisions[name].error
                           or decisions[name].games or name not in bots or bots[name].games]
        except Exception as error:
            self.account_unconfirmed.update(dict.fromkeys(self.client.bots, "本机 ASF 状态待确认"))
            self.scheduler.decisions = {name: Decision(error=f"后台任务失败（{type(error).__name__}）")
                                        for name in self.client.bots}
        self.update_account_panel()
        self.refresh_bots()
        if not self.closing:
            self.refresh_steam(force=self.steam_force)
            self.steam_force = False
        if stopping:
            self.pending = False
            self.stop_waiting = waiting
            if waiting:
                self.stop_confirmed = len(self.client.bots) - len(waiting)
                self.notice.show_message(f"正在安全退出 · 还有 {len(waiting)} 个账号待确认，5 秒后自动重试")
                self.stop_retry.start(5000)
                if hasattr(self, "native"):
                    self.native.refresh()
            else:
                self.closed_cleanly = True
                self.close()
        elif self.closing or self.pending:
            QTimer.singleShot(0, self.check)
        elif self.startup_waiting:
            QTimer.singleShot(2000, self.check)
        elif self.pending_removals or self.persona_targets:
            QTimer.singleShot(5000, self.check)

    def manual_check(self):
        if self.closing:
            if self.stop_waiting and not self.busy and not self.closed_cleanly:
                self.launcher.retry()
                self.check()
            return
        self.launcher.retry()
        self.steam_force = True
        name = self.selected_name()
        if name and not self.closing and not self.closed_cleanly:
            self.executor.submit(self.backend.loaded_libraries.discard, name)
        self.check()
        self.notice.show_message("正在后台更新游戏库并协调计划")

    def closeEvent(self, event):
        if self.closed_cleanly:
            self.executor.shutdown(wait=False)
            self.steam_executor.shutdown(wait=False, cancel_futures=True)
            if self.media_service:
                self.media_service.shutdown()
            event.accept()
        else:
            event.ignore()
            self.closing = True
            self.runtime_panel.shutdown()
            if self.terminal:
                self.terminal.close()
            self.account_cancelled.set()
            self.account_poll.stop()
            self.update_account_panel()
            self.plan_panel.setEnabled(False)
            self.plan_enabled.setEnabled(False)
            self.update_management_buttons()
            self.update_persona_label()
            self.notice.show_message("正在安全退出 · 正在结束计划游戏，完成后窗口会自动关闭")
            if hasattr(self, "native"):
                self.native.refresh()
            self.check()

    def show_help(self):
        QMessageBox.information(self, "真实调度", "仅管理明确接入的本机 Bot。移除前先停止游戏，原计划保留。\n"
            "开启菜单栏常驻后，关闭窗口仍会执行计划。右键点菜单栏图标可退出。\n"
            "时间段外、禁用计划或退出时清空游戏列表，自动卡牌挂机保持暂停。\n"
            "网络请求在后台执行，每分钟重新协调。ASF 重载配置时可能短暂重新登录。\n"
            "Steam 反馈来自公开资料：当前仅展示单款游戏，累计时长仅覆盖部分近期游戏且可能舍入。\n"
            "可选 Web API 密钥读取分钟数据，隐私设置仍可能限制结果。\n"
            "Mac 睡眠或程序意外退出期间无法调度，ASF 可能继续运行最后配置的游戏。")
