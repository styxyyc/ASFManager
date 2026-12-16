"""本机 Bot 创建与账号界面；凭据只存在于一次性输入框和任务中。"""
from threading import Event
from copy import deepcopy
from datetime import datetime
from io import BytesIO

import segno
from PySide6.QtGui import QPixmap

from PySide6.QtCore import QObject, Signal, QTimer, Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout,
                               QLineEdit, QComboBox, QCheckBox, QMessageBox)

from .accounts import AccountResult, AccountService, SecretInput
from .asf_process import ASFLaunchError
from .bot_control import managed_names
from .ipc import validate_bot_names, valid_input_payload
from .ui import card, label, button


INPUT_LABELS = {0: '无待输入验证', 1: 'Steam 登录名', 2: 'Steam 密码',
                3: '邮箱 Steam Guard 验证码（5 位）', 4: '家庭监护 PIN（4 位）',
                5: '手机验证器代码（5 位）', 7: '请在 Steam 手机应用确认',
                8: '选择扫码或账号密码登录'}


class AccountCompletion(QObject):
    ready = Signal(object)


class CreateBotDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('创建本机 Bot')
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.addWidget(label('为一个 Steam 账号使用一个独立 Bot', 'Heading'))
        layout.addWidget(label('新 Bot 初始停用、不运行游戏、不保存账号密码，且默认不记住登录会话。创建后再接入和登录。', 'Muted', True))
        self.name = QLineEdit()
        self.name.setAccessibleName('新 Bot 名称')
        self.name.setPlaceholderText('英文字母、数字、下划线或连字符')
        self.name.setMaxLength(64)
        layout.addWidget(self.name)
        self.error = label('', 'Error', True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        try:
            validate_bot_names([self.name.text()])
        except ValueError:
            self.error.setText('名称无效：使用 1—64 位英文字母、数字、下划线或连字符，首字符不能是连字符，也不能是 ASF。')
            return
        super().accept()


def secret_editor(title):
    editor = QLineEdit()
    editor.setPlaceholderText(title)
    editor.setAccessibleName(title)
    editor.setEchoMode(QLineEdit.EchoMode.Password)
    editor.setInputMethodHints(Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText | Qt.InputMethodHint.ImhNoAutoUppercase)
    editor.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
    editor.setMaxLength(64)
    return editor


class PasswordLoginDialog(QDialog):
    """Show the form immediately. Send one field only when ASF requests it."""
    def __init__(self, login):
        super().__init__(login)
        self.login = login
        self.cancelled = Event()
        self.setWindowTitle('使用账号密码 · ' + login.name)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        self.hint = label('', 'Body', True)
        layout.addWidget(self.hint)
        self.fields = {}
        for kind in (1, 2):
            layout.addWidget(label(INPUT_LABELS[kind], 'Body'))
            self.fields[kind] = secret_editor(INPUT_LABELS[kind])
            layout.addWidget(self.fields[kind])
        self.error = label('', 'Error', True)
        self.error.hide()
        layout.addWidget(self.error)
        row = QHBoxLayout()
        self.submit = button('', self.proceed, row, 'Primary')
        button('取消', self.reject, row, 'Subtle')
        layout.addLayout(row)
        self.submit.setDefault(True)
        self.kind = None

    def render(self):
        login, w = self.login, self.login.controller
        action, kind = login.step
        bot = w.client.bots[login.name]
        known = login.name in w.account_checked and login.name not in w.account_unconfirmed
        if action == 'done' or (known and (bot.online or bot.required_input not in (0, 1, 2, 8))):
            self.accept()
            return
        requested = kind if action == 'input' else 0
        titles = {1: '提交登录名', 2: '提交密码', 8: '请求账号密码登录'}
        resume_login = action == 'restart' and not bot.online
        title = titles.get(requested, '重新连接此 Bot' if resume_login else '刷新状态')
        hint = '请填写当前请求的字段并提交。' if requested in (1, 2) else '可以先填写。ASF 请求对应字段后，再点击提交。'
        if action == 'reconnect':
            title = '启动或重连 ASF'
            hint = 'ASFManager 会连接设置中的本机 ASF，再读取这个 Bot 的状态。'
        elif resume_login:
            hint = ('正在等待账号密码请求。若持续无响应，可重新连接此 Bot。' if bot.keep_running
                    else '此 Bot 已停止。点击“重新连接此 Bot”继续登录。')
        self.hint.setText(hint)
        self.submit.setText('处理中…' if w.account_busy else title)
        self.submit.setEnabled(not w.account_busy)
        if requested != self.kind and requested in self.fields:
            self.fields[requested].setFocus()
        self.kind = requested

    def proceed(self):
        if self.kind in self.fields:
            editor = self.fields[self.kind]
            value = editor.text()
            if not valid_input_payload({'Type': self.kind, 'Value': value}):
                self.show_error('请检查当前字段的长度和格式。')
                return
            editor.setText('')
            self.error.hide()
            self.login.send_input(self.kind, value)
        elif self.kind == 8:
            self.login.send_input(8, 'N')
        elif self.login.step[0] in ('restart', 'reconnect'):
            self.login.proceed()
        else:
            self.login.controller.run_account_action('refresh', name=self.login.name)

    def show_error(self, message):
        self.error.setText(message)
        self.error.setVisible(bool(message))

    def clear_fields(self):
        for field in self.fields.values():
            field.setText('')

    def done(self, result):
        self.cancelled.set()
        self.clear_fields()
        super().done(result)


class LoginDialog(QDialog):
    """One user-initiated login, bound to the selected Bot throughout verification."""
    def __init__(self, window, name):
        super().__init__(window)
        self.controller = window
        self.name = name
        self.step = None
        self.attempted = False
        self.setWindowTitle('手动登录 · ' + name)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        self.status = label('', 'Heading', True)
        self.hint = label('', 'Body', True)
        layout.addWidget(self.status)
        layout.addWidget(self.hint)
        self.password_form = None
        self.scan_session = None
        self.qr_dialog = QDialog(self)
        self.qr_dialog.setWindowTitle('扫码登录 · ' + name)
        self.qr_dialog.setMinimumWidth(360)
        qr_layout = QVBoxLayout(self.qr_dialog)
        self.qr_hint = label('', 'Body', True)
        qr_layout.addWidget(self.qr_hint)
        self.qr_image = label()
        self.qr_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_image.setAccessibleName('Steam 登录二维码')
        self.qr_image.hide()
        qr_layout.addWidget(self.qr_image)
        qr_buttons = QHBoxLayout()
        self.retry_scan = button('重新获取二维码', self.retry_qr, qr_buttons, 'Primary')
        button('返回', self.qr_dialog.reject, qr_buttons, 'Subtle')
        qr_layout.addLayout(qr_buttons)
        self.qr_dialog.finished.connect(self.end_scan)
        self.qr_expiry = QTimer(self, singleShot=True, interval=10000)
        self.qr_expiry.timeout.connect(self.expire_qr)
        self.value = secret_editor('一次性验证')
        layout.addWidget(self.value)
        self.error = label('', 'Error', True)
        layout.addWidget(self.error)
        self.error.hide()
        row = QHBoxLayout()
        self.submit = button('', self.proceed, row, 'Primary')
        self.scan = button('扫码登录', self.start_scan, row, 'Subtle')
        self.refresh = button('刷新状态', lambda: window.run_account_action('refresh', name=name), row, 'Subtle')
        self.dismiss = button('关闭', self.reject, row, 'Subtle')
        layout.addLayout(row)
        self.submit.setDefault(True)

    def render(self):
        w = self.controller
        name = self.name
        if w.selected_name() != name or name not in w.client.bots or name in w.pending_removals or w.closing:
            self.reject()
            return
        bot = w.client.bots[name]
        known = name in w.account_checked and name not in w.account_unconfirmed
        kind = bot.required_input if known and not bot.online else 0
        step = ('input', kind) if kind in (1, 2, 3, 4, 5, 8) else ('restart', 0)
        hint = '登录会清空此 Bot 的计划游戏并暂停调度，原时间段保留。'
        title = '重新登录' if bot.keep_running or bot.online else '开始登录'
        if not known:
            step, title = ('reconnect', 0), '启动或重连 ASF'
            hint = 'ASFManager 会连接设置中的本机 ASF。服务已退出时会启动它，随后自动读取当前 Bot。'
        elif step[0] == 'input':
            title = '使用账号密码' if kind == 8 else '提交并继续'
            hint = INPUT_LABELS[kind] + '。输入仅发送至本机 ASF。'
            if not w.config.bots[name].account_paused:
                hint += ' 提交将暂停此 Bot 的计划。'
        elif self.attempted and bot.online:
            step, title = ('done', 0), '完成'
            hint = '可关闭此窗口，再点击“恢复计划”。'
        elif kind == 7:
            step, title = ('refresh', 0), '我已在手机确认'
            hint = '请在 Steam 手机应用中确认登录。此窗口会自动更新。'
        elif kind:
            step, title = ('refresh', 0), '重新读取'
            hint = '请在当前 ASF 实例完成此验证，然后刷新状态。'
        elif self.attempted and bot.keep_running:
            hint = '正在等待 Steam 响应。需要验证时，输入框会在这里出现。若持续无响应，可点击“重新登录”重新连接此 Bot。'
        elif self.attempted:
            hint = '登录已停止。ASF 当前没有请求输入。点击“开始登录”可再次连接此 Bot。'
        if not known or bot.online or kind != 8 or not bot.keep_running:
            self.set_qr(None)
        if known and (bot.online or kind not in (0, 8)):
            self.end_scan()
        if self.scan_session:
            if not self.qr_image.isHidden():
                scan_hint = '用 Steam 手机应用的「Steam 令牌」扫描下方二维码，然后在手机上确认。'
            elif not known:
                scan_hint = w.account_summary(name)
            elif not bot.keep_running and not w.account_busy:
                scan_hint = '此 Bot 的登录已停止。点击下方按钮重新连接。'
            else:
                scan_hint = '正在等待 Steam 二维码。收到后会自动显示，也可以重新获取。'
            self.qr_hint.setText(scan_hint)
            self.retry_scan.setText('启动或重连 ASF' if not known else
                                    '重新连接此 Bot' if kind == 0 or not bot.keep_running else '重新获取二维码')
            self.retry_scan.setVisible(self.qr_image.isHidden())
            self.retry_scan.setEnabled(not w.account_busy and name not in w.account_reads)
        self.scan.setVisible(known and kind == 8)
        self.scan.setEnabled(not w.account_busy)
        changed = self.step != step
        if changed:
            self.value.setText('')
            self.show_error('')
        self.step = step
        editing = step[0] == 'input' and kind != 8
        self.value.setVisible(editing)
        self.value.setEnabled(not w.account_busy)
        if editing and changed:
            self.value.setFocus()
        if editing:
            self.value.setPlaceholderText(INPUT_LABELS[kind])
            self.value.setAccessibleName(INPUT_LABELS[kind])
        self.status.setText(w.account_summary(name))
        self.hint.setText(hint)
        self.submit.setText('处理中…' if w.account_busy else title)
        self.submit.setEnabled(not w.account_busy and (step[0] not in ('refresh', 'reconnect') or name not in w.account_reads))
        self.refresh.setEnabled(not w.account_busy and name not in w.account_reads)
        self.refresh.setText('刷新中…' if name in w.account_reads else '刷新状态')
        if self.password_form:
            self.password_form.render()

    def expire_qr(self):
        self.set_qr(None)
        self.render()

    def set_qr(self, challenge):
        self.qr_expiry.stop()
        self.qr_image.clear()
        self.qr_image.setVisible(False)
        if challenge and self.scan_session:
            buffer = BytesIO()
            segno.make_qr(challenge).save(buffer, kind='png', scale=6, border=4)
            pixmap = QPixmap()
            if pixmap.loadFromData(buffer.getvalue(), 'PNG'):
                self.qr_image.setPixmap(pixmap)
                self.qr_image.show()
                self.qr_expiry.start()

    def end_scan(self):
        if self.scan_session:
            self.scan_session.set()
            self.scan_session = None
        self.set_qr(None)
        self.qr_dialog.hide()

    def start_scan(self):
        if self.scan_session:
            self.qr_dialog.raise_()
            self.qr_dialog.activateWindow()
            return
        self.attempted = True
        self.scan_session = Event()
        self.render()
        self.qr_dialog.open()
        self.qr_dialog.raise_()
        self.qr_dialog.activateWindow()
        self.request_scan()

    def request_scan(self):
        if not self.controller.run_account_action('scan', name=self.name):
            self.qr_hint.setText(self.controller.account_notes.get(self.name) or '扫码请求未发送，请重新获取。')

    def retry_qr(self):
        if self.step[0] == 'reconnect':
            self.controller.run_account_action('reconnect', name=self.name)
        elif self.step != ('input', 8) or not self.controller.client.bots[self.name].keep_running:
            self.retry_login()
        else:
            self.request_scan()

    def retry_login(self):
        self.attempted = True
        self.controller.run_account_action('restart', name=self.name)

    def send_input(self, kind, value):
        self.attempted = True
        self.controller.run_account_action('input', name=self.name, input_type=kind, secret=SecretInput(value))

    def choose_password(self):
        self.end_scan()
        if self.password_form:
            self.password_form.raise_()
            return
        form = PasswordLoginDialog(self)
        self.password_form = form
        def finished():
            self.password_form = None
            form.deleteLater()
        form.finished.connect(finished)
        form.render()
        form.open()
        self.send_input(8, 'N')

    def show_error(self, message):
        self.error.setText(message)
        self.error.setVisible(bool(message))

    def proceed(self):
        action, kind = self.step
        if action == 'done':
            self.accept()
        elif action in ('refresh', 'reconnect'):
            self.controller.run_account_action(action, name=self.name)
        elif action == 'input':
            if kind == 8:
                self.choose_password()
                return
            value = self.value.text()
            if not valid_input_payload({'Type': kind, 'Value': value}):
                self.show_error('请检查输入的长度和格式。')
                return
            self.value.setText('')
            self.show_error('')
            self.send_input(kind, value)
        else:
            self.retry_login()

    def done(self, result):
        self.end_scan()
        if self.password_form:
            self.password_form.reject()
        self.value.setText('')
        super().done(result)


class BotOptionsDialog(QDialog):
    def __init__(self, account, parent=None):
        super().__init__(parent)
        self.setWindowTitle('配置 Bot · ' + account.name)
        layout = QVBoxLayout(self)
        layout.addWidget(label('修改配置前会暂停此 Bot 的计划；原时间段和启用状态保留。', 'Muted', True))
        self.status = QComboBox()
        for title, value in (('在线', 1), ('忙碌', 2), ('离开', 3), ('隐身', 7)):
            self.status.addItem(title, value)
        self.status.setCurrentIndex(max(0, self.status.findData(account.online_status)))
        layout.addWidget(self.status)
        self.remember = QCheckBox('允许 ASF 在本机保存会话令牌，以便重新登录')
        self.remember.setChecked(account.remember)
        layout.addWidget(self.remember)
        layout.addWidget(label('ASFManager 不保存密码或令牌。关闭此选项不会删除 ASF 已有的认证材料；断开也不等于撤销 Steam 会话。', 'Muted', True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def changes(self):
        return {'OnlineStatus': self.status.currentData(), 'UseLoginKeys': self.remember.isChecked()}


class AccountPanelMixin:
    def init_account_state(self):
        self.account_busy = False
        self.account_cancelled = Event()
        self.account_snapshots = {}
        self.account_reads = set()
        self.account_checked = {}
        self.account_unconfirmed = {}
        self.account_notes = {}
        self.login_dialog = None
        self.account_service = AccountService(self.backend)

    def build_account_panel(self):
        panel, layout = card()
        layout.addWidget(label('Bot 与 Steam 账号', 'Heading'))
        self.account_status_label = label('', 'Body', True)
        layout.addWidget(self.account_status_label)
        row = QHBoxLayout()
        self.account_start_button = button('登录', self.open_login, row, 'Primary')
        self.account_refresh_button = button('刷新账号状态', lambda: self.run_account_action('refresh'), row, 'Subtle')
        self.account_resume_button = button('恢复计划', lambda: self.run_account_action('resume'), row, 'Subtle')
        layout.addLayout(row)
        self.account_action_note = label('', 'Muted', True)
        layout.addWidget(self.account_action_note)
        row = QHBoxLayout()
        self.bot_options_button = button('配置当前 Bot', self.open_bot_options, row, 'Subtle')
        self.account_stop_button = button('断开登录', self.confirm_disconnect, row, 'Subtle')
        self.create_bot_button = button('创建 Bot', self.open_create_bot, row, 'Subtle')
        layout.addLayout(row)
        self.page_layouts[2].insertWidget(0, panel)
        self.account_completion = AccountCompletion()
        self.account_completion.ready.connect(self.account_action_completed)
        self.account_poll = QTimer(self)
        self.account_poll.setInterval(2000)
        self.account_poll.timeout.connect(self.poll_account_status)
        self.account_poll.start()
        self.update_account_panel()

    def account_read_confirmed(self, name):
        self.account_checked[name] = datetime.now().strftime('%H:%M:%S')
        old_error = self.account_unconfirmed.pop(name, None)
        if not old_error:
            return
        if self.account_notes.get(name) == old_error:
            self.account_notes.pop(name)
        dialog = self.login_dialog
        if dialog and dialog.name == name:
            for panel in (dialog, dialog.password_form):
                if panel and panel.error.text() == old_error:
                    panel.show_error('')

    def account_summary(self, name):
        if not name:
            return '尚未接入 Bot'
        if name in self.account_unconfirmed:
            return f'{name} · {self.account_unconfirmed[name]}'
        if name not in self.account_checked:
            return f'{name} · 等待读取本机 ASF'
        bot = self.client.bots[name]
        if bot.online:
            state = 'Steam 已登录'
        elif bot.required_input:
            state = INPUT_LABELS.get(bot.required_input, '请在本机 ASF 完成验证')
            if bot.required_input in (1, 2, 3, 4, 5):
                state = '等待输入' + state
        elif bot.keep_running:
            state = '正在连接 Steam'
        elif bot.asf_enabled is False:
            state = 'Bot 已停用'
        else:
            state = 'Bot 已停止 · Steam 未登录'
        return f'{name} · {state}'

    def update_account_panel(self):
        if not hasattr(self, 'account_status_label'):
            return
        name = self.selected_name()
        bot = self.client.bots.get(name)
        available = not self.closing and not self.closed_cleanly and not self.account_busy
        usable = bool(bot) and name not in self.pending_removals and available
        known = name in self.account_checked and name not in self.account_unconfirmed
        reading = name in self.account_reads
        paused = bool(name and self.config.bots[name].account_paused)
        title = '处理 ASF 连接' if name in self.account_unconfirmed else '手动登录'
        if known and bot:
            if not bot.online and bot.required_input:
                title = '继续验证'
            elif bot.keep_running or bot.online:
                title = '重新登录'
        stamp = self.account_checked.get(name)
        detail = ''
        if name:
            connection = '本机 ASF 已响应' if known else '本机 ASF 状态待确认'
            plan = '账号维护暂停' if paused else '计划已启用' if self.config.bots[name].enabled else '计划已关闭'
            detail = f'{connection}  ·  {plan}'
            if stamp:
                detail += '  ·  上次确认 ' + stamp
        self.account_status_label.setText(self.account_summary(name) + ('\n' + detail if detail else ''))
        note = self.account_notes.get(name, '')
        self.account_action_note.setText(note)
        self.account_action_note.setVisible(bool(note))
        self.create_bot_button.setEnabled(available and not self.discover_busy)
        self.bot_options_button.setEnabled(usable and known and name in self.account_snapshots)
        self.account_stop_button.setEnabled(usable)
        groups = [(self.account_start_button, self.account_refresh_button, self.account_resume_button)]
        if hasattr(self, 'overview_login'):
            groups.append((self.overview_login, self.overview_refresh, self.overview_resume))
            self.overview_account.setText(self.account_summary(name))
            self.overview_meta.setText(detail)
            self.overview_meta.setVisible(bool(detail))
            self.overview_note.setText(note)
            self.overview_note.setVisible(bool(note))
        for start, refresh, resume in groups:
            start.setText(title)
            start.setEnabled(usable)
            refresh.setText('正在刷新…' if reading else '刷新账号状态')
            refresh.setEnabled(usable and not reading)
            resume.setVisible(paused)
            resume.setEnabled(usable and known and bot.online)
        if self.login_dialog:
            self.login_dialog.render()

    def poll_account_status(self):
        name = self.selected_name()
        bot = self.client.bots.get(name)
        if bot and (self.login_dialog or bot.keep_running and not bot.online) and not self.busy and (self.login_dialog or name not in self.account_unconfirmed):
            self.run_account_action('refresh', automatic=True)

    def open_create_bot(self):
        dialog = CreateBotDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.run_account_action('create', name=dialog.name.text())
        dialog.deleteLater()

    def open_bot_options(self):
        data = self.account_snapshots.get(self.selected_name())
        if not data:
            return
        dialog = BotOptionsDialog(data, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.run_account_action('configure', name=data.name, changes=dialog.changes())
        dialog.deleteLater()

    def open_login(self):
        name = self.selected_name()
        if not name or self.closing or name in self.pending_removals:
            return
        if self.login_dialog:
            self.login_dialog.raise_()
            return
        dialog = LoginDialog(self, name)
        self.login_dialog = dialog
        def finished():
            self.login_dialog = None
            dialog.deleteLater()
        dialog.finished.connect(finished)
        dialog.render()
        dialog.show()
        self.run_account_action('refresh')

    def confirm_disconnect(self):
        name = self.selected_name()
        if not name:
            return
        text = f'断开 {name} 的 Steam 登录？此操作会暂停调度、清空计划游戏并禁用自动启动。原计划及 ASF 的认证材料会保留。'
        if QMessageBox.question(self, '断开登录', text) == QMessageBox.StandardButton.Yes:
            self.run_account_action('stop', name=name)

    def run_account_action(self, action, *, name=None, secret=None, input_type=None, changes=None, automatic=False):
        name = name or self.selected_name()
        if (self.closing or self.closed_cleanly or self.account_busy or name in self.pending_removals
                or (action in ('refresh', 'reconnect') and name in self.account_reads)
                or (action != 'create' and name not in self.client.bots)):
            if secret:
                secret.clear()
            return False
        if action not in ('create', 'refresh', 'reconnect', 'resume'):
            candidate = deepcopy(self.config)
            candidate.bots[name].account_paused = True
            try:
                self.store.save(candidate)
            except Exception:
                if secret:
                    secret.clear()
                self.account_notes[name] = '计划暂停未保存，请检查本机存储后重试。'
                self.update_account_panel()
                if self.login_dialog:
                    self.login_dialog.show_error(self.account_notes[name])
                    if self.login_dialog.password_form:
                        self.login_dialog.password_form.clear_fields()
                        self.login_dialog.password_form.show_error(self.account_notes[name])
                return False
            self.config = candidate
            self.persona_targets.pop(name, None)
        if action in ('refresh', 'reconnect'):
            self.account_reads.add(name)
        else:
            self.account_busy = True
        names = managed_names(self.config)
        if action not in ('refresh', 'reconnect', 'resume'):
            self.feedback_generation += 1
            self.steam_snapshot = type(self.steam_snapshot)()
            self.playtime_baseline.clear()
        if action in ('refresh', 'reconnect'):
            self.update_account_panel()
        else:
            self.account_notes[name] = '正在处理账号操作…'
            self.select_bot()
        dialog = self.login_dialog
        scan_session = dialog.scan_session if dialog and dialog.name == name else None
        cancelled = self.account_cancelled
        if action == 'scan':
            cancelled = scan_session or cancelled
        elif action == 'input' and dialog and dialog.name == name and dialog.password_form:
            cancelled = dialog.password_form.cancelled
        def work():
            try:
                if self.account_cancelled.is_set() or cancelled.is_set():
                    return AccountResult(False, '操作已取消')
                if action in ('refresh', 'reconnect'):
                    if action == 'reconnect':
                        self.launcher.reconnect(cancelled)
                    self.backend.manage(names)
                    return self.account_service.execute('refresh', name, include_qr=scan_session is not None)
                if action == "create":
                    self.launcher.reconnect(cancelled, timeout=30)
                else:
                    self.launcher.ensure_running()
                self.backend.manage(names)
                return self.account_service.execute('refresh' if action == 'resume' else action, name,
                    secret=secret, input_type=input_type, changes=changes, cancelled=cancelled, include_qr=scan_session is not None)
            except ASFLaunchError as error:
                return AccountResult(False, str(error))
            except Exception:
                return AccountResult(False, '本机连接未确认；敏感输入不会自动重试')
            finally:
                if secret:
                    secret.clear()
        future = self.executor.submit(work)
        future.add_done_callback(lambda done: self.account_completion.ready.emit((done, action, name, automatic, scan_session)))
        return True

    def account_action_completed(self, request):
        future, action, name, automatic, scan_session = request
        if action in ('refresh', 'reconnect'):
            self.account_reads.discard(name)
        else:
            self.account_busy = False
        result = future.result()
        if self.closed_cleanly:
            return
        if action in ('refresh', 'reconnect') and (self.closing or name not in self.client.bots or name in self.pending_removals or self.account_busy):
            self.update_account_panel()
            return
        if result.snapshot and name in self.client.bots:
            self.account_read_confirmed(name)
            self.account_snapshots[name] = result.snapshot
            self.client.bots[name].online = result.snapshot.online
            self.client.bots[name].required_input = result.snapshot.required
            self.client.bots[name].keep_running = result.snapshot.running
            self.client.bots[name].asf_enabled = result.snapshot.enabled
            # Credential operations invalidate all account-bound public/library data.
            if action not in ('refresh', 'reconnect', 'resume'):
                self.client.bots[name].library = []
                self.client.bots[name].steam_id = ''
        elif action in ('refresh', 'reconnect', 'resume') and not result.ok and name in self.client.bots:
            self.account_unconfirmed[name] = result.message
        if self.closing:
            self.check()
            return
        dialog = self.login_dialog
        if scan_session is not None and dialog and dialog.name == name and dialog.scan_session is scan_session:
            dialog.set_qr(result.qr_challenge)
        if action == 'create':
            # Even an unknown outcome is recovered by discovery, never blind retry.
            self.discover_bots()
        if action == 'resume' and result.ok and result.snapshot and result.snapshot.online:
            candidate = deepcopy(self.config)
            candidate.bots[name].account_paused = False
            try:
                self.store.save(candidate)
                self.config = candidate
            except Exception:
                self.account_notes[name] = '恢复计划未保存，继续暂停；请检查本机存储。'
            else:
                self.account_notes[name] = '登录状态已核对，原计划已恢复。'
        elif action == 'resume' and result.ok:
            self.account_notes[name] = '尚未确认登录，继续暂停原计划。'
        elif action == 'create':
            self.discovery_note.setText(result.message)
            self.notice.show_message(result.message)
        elif not automatic or not result.ok:
            self.account_notes[name] = result.message
        if action in ('refresh', 'reconnect'):
            self.update_account_panel()
            self.refresh_bots()
        else:
            self.select_bot()
            self.check()
        if not result.ok and self.login_dialog and self.login_dialog.name == name:
            self.login_dialog.show_error(result.message)
            if scan_session is not None and self.login_dialog.scan_session is scan_session:
                self.login_dialog.qr_hint.setText(result.message)
            if self.login_dialog.password_form:
                self.login_dialog.password_form.clear_fields()
                self.login_dialog.password_form.show_error(result.message)
