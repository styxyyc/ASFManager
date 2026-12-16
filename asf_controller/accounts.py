"""本机账号操作服务；只返回脱敏状态，不保存或自动重试凭据。"""
from dataclasses import dataclass, field
import re
from urllib.error import HTTPError, URLError

from .ipc import minimal_bot_config, required_input, validate_bot_names


class SecretInput:
    """一次消费的输入容器。释放引用不等于保证清除 Python/Qt 的内存副本。"""
    def __init__(self, value):
        self._buffer = bytearray(value.encode('utf-8'))

    def __repr__(self):
        return '<SecretInput redacted>'

    def take(self):
        try:
            return self._buffer.decode('utf-8')
        finally:
            self.clear()

    def clear(self):
        self._buffer[:] = b'\0' * len(self._buffer)
        self._buffer.clear()


@dataclass(frozen=True)
class AccountSnapshot:
    name: str
    online: bool
    running: bool
    required: int
    enabled: bool
    remember: bool
    online_status: int | None


@dataclass(frozen=True)
class AccountResult:
    ok: bool
    message: str
    snapshot: AccountSnapshot | None = None
    qr_challenge: str | None = field(default=None, repr=False)


def steam_qr_challenge(state):
    if required_input(state) != 8 or state.get('IsConnectedAndLoggedOn') or not state.get('KeepRunning'):
        return None
    url = state.get('QrChallengeURL')
    if isinstance(url, str) and re.fullmatch(r'https://s\.team/q/[0-9]{1,3}/[A-Za-z0-9_-]{1,256}', url):
        return url
    return None


def account_read_error(error):
    if isinstance(error, HTTPError):
        if error.code in (401, 403):
            return '本机 ASF 拒绝访问，请检查 IPC 访问设置'
        if error.code in (400, 404):
            return '本机 ASF 未返回所选 Bot，请在连接设置中重新发现'
        return f'本机 ASF 返回 HTTP {error.code}'
    cause = error.reason if isinstance(error, URLError) else error
    if isinstance(cause, ConnectionRefusedError):
        return '本机 ASF 未连接（1242 端口拒绝连接）'
    if isinstance(cause, TimeoutError):
        return '本机 ASF 响应超时'
    return '账号状态读取失败，请刷新所选 Bot'


def snapshot(name, state):
    config = state['BotConfig']
    status = config.get('OnlineStatus')
    status = status if type(status) is int and status in (1, 2, 3, 7) else None
    return AccountSnapshot(name, state.get('IsConnectedAndLoggedOn') is True,
        state.get('KeepRunning') is True, required_input(state), config.get('Enabled') is True,
        config.get('UseLoginKeys', True) is True, status)


class AccountService:
    def __init__(self, backend):
        self.backend = backend

    def execute(self, action, name, *, changes=None, secret=None, input_type=None, cancelled=None, include_qr=False):
        """在 ASF 串行工作线程调用；Future 不持有原始异常、响应或凭据。"""
        try:
            if cancelled is not None and cancelled.is_set():
                return AccountResult(False, '操作已取消')
            validate_bot_names([name])
            if action == 'create':
                # Read the latest names. Never use a config POST to update an existing Bot.
                if any(existing.casefold() == name.casefold() for existing in self.backend.discover()):
                    return AccountResult(False, '名称已存在，未覆盖任何 Bot')
                config = minimal_bot_config()
                with self.backend.creation_target(name) as path:
                    result = self.backend.request(path, {'BotConfig': config})
                    if not isinstance(result, dict) or result.get(name) is not True:
                        return AccountResult(False, '创建结果未确认；请先发现 Bot，勿直接重复创建')
                    state = self.backend.request(path)
                    state = state[name]
                    if any(state['BotConfig'].get(key) != value for key, value in config.items()):
                        return AccountResult(False, '配置回读未确认；请先发现 Bot 后检查')
                return AccountResult(True, '已创建停用的 Bot；请发现并接入后登录', snapshot(name, state))
            self.backend.target(name)
            if action == 'refresh':
                state = self.backend.state(name)
            elif action == 'configure':
                self.backend.set_games(name, ())
                state = self.backend.configure(name, changes or {})
            elif action in ('start', 'restart'):
                self.backend.set_games(name, ())
                state = self.backend.state(name)
                if action == 'restart' and state.get('KeepRunning') is True:
                    state = self.backend.lifecycle(name, 'Stop')
                if cancelled is not None and cancelled.is_set():
                    return AccountResult(False, '操作已取消')
                if state['BotConfig'].get('Enabled') is not True:
                    state = self.backend.configure(name, {'Enabled': True})
                if state.get('KeepRunning') is not True:
                    state = self.backend.lifecycle(name, 'Start')
            elif action == 'stop':
                self.backend.set_games(name, ())
                state = self.backend.state(name)
                if state['BotConfig'].get('Enabled') is not False:
                    state = self.backend.configure(name, {'Enabled': False})
                if state.get('KeepRunning') is not False or state.get('IsConnectedAndLoggedOn'):
                    state = self.backend.lifecycle(name, 'Stop')
                if state.get('KeepRunning') is not False or state.get('IsConnectedAndLoggedOn'):
                    return AccountResult(False, '断开尚未确认；请刷新后重试')
            elif action == 'scan':
                state = self.backend.state(name)
                if not steam_qr_challenge(state):
                    state = self.backend.submit_input(name, 8, 'Y')
            elif action == 'input':
                if not isinstance(secret, SecretInput):
                    return AccountResult(False, '缺少一次性输入')
                value = secret.take()
                try:
                    state = self.backend.submit_input(name, input_type, value)
                finally:
                    value = None
            else:
                return AccountResult(False, '不支持的账号操作')
            # ASF can stop on a missing console input. IPC sets the value for
            # its next use. Continue the stopped Bot once after confirmed input.
            if (action in ('input', 'scan') and state.get('KeepRunning') is False
                    and not state.get('IsConnectedAndLoggedOn') and required_input(state) == 0
                    and state['BotConfig'].get('Enabled') is True):
                if cancelled is not None and cancelled.is_set():
                    return AccountResult(False, '操作已取消')
                state = self.backend.lifecycle(name, 'Start')
            messages = {'scan': '正在等待 Steam 登录二维码', 'refresh': '已读取本机账号状态', 'configure': '配置已回读确认',
                        'start': '已请求启动登录', 'restart': '已请求重新登录，请查看当前验证步骤', 'stop': '已断开并禁用自动启动；已有认证材料仍由 ASF 保留',
                        'input': '输入已提交；以随后读取的登录状态为准'}
            return AccountResult(True, messages[action], snapshot(name, state),
                                 steam_qr_challenge(state) if include_qr else None)
        except Exception as error:
            # No exception text, response body, account name, token or request payload.
            if action == 'refresh':
                return AccountResult(False, account_read_error(error))
            return AccountResult(False, '操作尚未确认，请刷新状态后检查；敏感输入不会自动重试')
        finally:
            if isinstance(secret, SecretInput):
                secret.clear()
