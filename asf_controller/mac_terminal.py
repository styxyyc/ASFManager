"""A foreground macOS Terminal attached to one Bot in the existing GUI."""
from pathlib import Path
import shlex
import subprocess
import tempfile

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QLocalServer

from .ipc import valid_bot_name
from .models import local_now
from .scheduler import occurrence


class BotTerminal(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.name = ''
        self.directory = None
        self.peer = None
        self.last_status = ''
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self.connected)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.update_status)
        self.open_timeout = QTimer(self, singleShot=True, interval=30000)
        self.open_timeout.timeout.connect(self.open_failed)

    def available(self):
        w = self.window
        return (valid_bot_name(self.name) and self.name == w.selected_name()
                and self.name in w.client.bots and self.name not in w.pending_removals
                and not w.closing and not w.closed_cleanly)

    def open(self):
        name = self.window.selected_name()
        if self.name == name and self.directory:
            subprocess.Popen(['/usr/bin/open', '-b', 'com.apple.Terminal'])
            return
        self.close()
        self.name = name
        if not self.available():
            return
        try:
            self.directory = tempfile.TemporaryDirectory(prefix='asfmanager-', dir='/tmp')
            root = Path(self.directory.name)
            address = root / 'terminal.sock'
            if not self.server.listen(str(address)):
                raise OSError('local terminal unavailable')
            # Terminal runs a fixed local socket client in a private directory.
            # The shell never interprets the user's input or receives ASF secrets.
            command = root / 'ASFManager.command'
            command.write_text(
                "#!/bin/sh\n"
                "saved=$(/bin/stty -g) || exit 1\n"
                "trap '/bin/stty \"$saved\"' EXIT\n"
                "/bin/stty -echo\n"
                f"/usr/bin/nc -U {shlex.quote(str(address))}\n",
                encoding='utf-8')
            command.chmod(0o700)
            subprocess.Popen(['/usr/bin/open', '-b', 'com.apple.Terminal', str(command)])
            self.open_timeout.start()
        except OSError:
            self.open_failed()

    def open_failed(self):
        self.close()
        self.window.notice.show_message('终端未连接，请点击“打开终端”重试。')

    def connected(self):
        self.open_timeout.stop()
        self.peer = self.server.nextPendingConnection()
        self.server.close()
        if not self.peer or not self.available():
            self.close()
            return
        self.peer.setReadBufferSize(128)
        self.peer.readyRead.connect(self.read_command)
        self.peer.disconnected.connect(self.close)
        self.write(f'ASFManager 终端 · {self.name}\n输入字母后按回车：R 刷新，L 打开登录窗口，Y 扫码，N 账号密码，Q 关闭终端。\nY/N 会暂停此 Bot 的计划以进行登录。密码和验证码在 ASFManager 窗口填写。Steam 累计时长以 Steam 反馈为准。')
        self.update_status()
        self.timer.start()
        self.read_command()

    def write(self, message):
        if self.peer:
            self.peer.write((message + '\n').encode('utf-8'))
            self.peer.flush()

    def update_status(self):
        if not self.available():
            self.close()
            return
        w, name = self.window, self.name
        plan = w.config.bots[name]
        target = occurrence(plan, local_now(w.config)).games
        text = w.account_summary(name)
        if name in w.account_checked and name not in w.account_unconfirmed:
            games = w.client.bots[name].games
            policy = '维护暂停' if plan.account_paused else '启用' if plan.enabled else '关闭'
            text += f' ｜ 计划{policy} ｜ 目标 {len(target)} 款，ASF 上次反馈 {len(games)} 款'
            decision = w.scheduler.decisions.get(name)
            if decision and decision.error:
                text += '\n' + decision.error
            elif set(target) != set(games):
                text += '\n等待 ASF 确认当前计划'
        if text != self.last_status:
            self.write(text)
            self.last_status = text

    def read_command(self):
        while self.peer and self.peer.canReadLine():
            command = bytes(self.peer.readLine(128)).strip().upper()
            if not self.available() or command == b'Q':
                self.close()
                return
            w = self.window
            if command == b'R':
                self.last_status = ''
                w.run_account_action('refresh')
            elif command == b'L':
                w.open_login()
                if w.login_dialog:
                    w.login_dialog.raise_()
                    w.login_dialog.activateWindow()
            elif command in (b'Y', b'N'):
                bot = w.client.bots[self.name]
                if (self.name not in w.account_checked or self.name in w.account_unconfirmed
                        or bot.online or bot.required_input != 8 or w.account_busy):
                    self.write('当前没有待选择的登录方式；输入 R 可刷新。')
                    continue
                w.open_login()
                dialog = w.login_dialog
                if dialog is not None:
                    if command == b'Y':
                        if dialog.password_form:
                            dialog.password_form.reject()
                        dialog.start_scan()
                    else:
                        dialog.choose_password()
                    active = dialog.qr_dialog if dialog.scan_session else dialog.password_form or dialog
                    active.raise_()
                    active.activateWindow()
            else:
                self.write('请输入 R、L、Y、N 或 Q。')
        if self.peer and self.peer.bytesAvailable() >= 127:
            self.close()

    def close(self):
        self.timer.stop()
        self.open_timeout.stop()
        self.server.close()
        peer, self.peer = self.peer, None
        if peer is not None:
            peer.close()
            peer.deleteLater()
        if self.directory:
            self.directory.cleanup()
            self.directory = None
        self.name = self.last_status = ''
