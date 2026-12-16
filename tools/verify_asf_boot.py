"""隔离空配置冷启动真实 ASF：不复制账号、不停止用户现有 ASF。"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

from asf_controller.probe import NoRedirect


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundled", action="store_true", help="验证构建产物内置的官方压缩包")
    args = parser.parse_args()
    executable = Path.home() / 'ASF-osx-arm64/ArchiSteamFarm'
    try:
        with socket.create_connection(('127.0.0.1', 1243), timeout=0.5):
            raise RuntimeError('测试端口已占用，停止测试')
    except ConnectionRefusedError:
        pass
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with tempfile.TemporaryDirectory(prefix='asfmanager-asf-boot-') as directory:
        root = Path(directory)
        if args.bundled:
            from asf_controller import asf_runtime
            asf_runtime.BUNDLE = (Path(__file__).resolve().parents[1] /
                "dist/ASFManager.app/Contents/Resources/asf" / asf_runtime.ASSET)
            runtime = asf_runtime.ASFRuntime(root / "asf")
            executable = runtime.prepare()
            root = runtime.data
        config = root / 'config'
        if not args.bundled:
            config.mkdir()
            (config / 'ASF.json').write_text(json.dumps({'IPC': True, 'Headless': True,
                'AutoRestart': False, 'ShutdownIfPossible': False, 'UpdatePeriod': 0,
                'PluginsUpdateMode': 0, 'CurrentCulture': 'en-US'}))
        (config / 'IPC.config').write_text(json.dumps({'Kestrel': {'Endpoints': {
            'HTTP': {'Url': 'http://127.0.0.1:1243'}}}}))
        with (root / 'boot.log').open('w') as log:
            process = subprocess.Popen([str(executable), '--path', str(root)], cwd=root,
                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "USER", "LOGNAME")})
            try:
                deadline = time.monotonic() + 30
                while True:
                    if process.poll() is not None:
                        raise RuntimeError('隔离 ASF 提前退出')
                    try:
                        with opener.open('http://127.0.0.1:1243/Api/ASF', timeout=1) as stream:
                            result = json.load(stream)
                        assert result['Success']
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.5)
                with opener.open('http://127.0.0.1:1243/Api/Bot/asf', timeout=3) as stream:
                    bots = json.load(stream)
                assert bots.get('Success') and not bots.get('Result'), '隔离测试意外加载了 Bot'
                print(json.dumps({'isolated_cold_start': True, 'ipc': '127.0.0.1:1243',
                                  'bot_count': 0, 'production_asf_untouched': True}))
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == '__main__':
    main()
