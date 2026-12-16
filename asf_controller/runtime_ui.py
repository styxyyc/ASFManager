"""Shared Qt and native settings actions for the bundled ASF runtime."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QMessageBox

from .asf_runtime import ASFUpdateError, check_latest, supported, version_key
from .ui import button, card, label


class RuntimePanel:
    def __init__(self, window):
        self.window = window
        self.launcher = window.launcher
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="asf-download")
        self.cancelled = Event()
        self.job = self.release = None
        self.percent = 0
        self.silent_check = False
        self.timer = QTimer(window)
        self.timer.timeout.connect(self.poll)
        panel, layout = card()
        self.title = label("", "Heading", True)
        layout.addWidget(self.title)
        self.status = label("更新来自官方 GitHub，安装后在下次启动 ASF 时生效。", "Muted", True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.controls = {
            "checkASF": button("检查更新", self.check, row, "Subtle"),
            "installASF": button("下载并安装", self.install, row, "Primary"),
            "useASF": button("使用内置 ASF", self.select, row, "Subtle"),
            "cancelASF": button("取消下载", self.cancel, row, "Subtle"),
        }
        row.addStretch()
        layout.addLayout(row)
        window.page_layouts[2].insertWidget(0, panel)
        self.refresh()

    def refresh(self):
        version = self.launcher.runtime.available
        self.title.setText(f"内置 ASF {version or '未安装'}" + ("" if self.launcher.internal else " · 正在使用外部路径"))
        ready = supported() and not self.job and not self.window.closing
        if not supported():
            self.status.setText("内置 ASF 仅支持 Apple Silicon Mac。")
        self.controls["checkASF"].setEnabled(ready)
        self.controls["installASF"].setEnabled(ready and self.release is not None)
        self.controls["useASF"].setEnabled(ready and bool(version) and not self.launcher.internal)
        self.controls["cancelASF"].setVisible(bool(self.job and self.release))
        self.controls["cancelASF"].setEnabled(not self.cancelled.is_set())

    def check(self, *, silent=False):
        if not self.controls["checkASF"].isEnabled():
            return
        self.silent_check = silent
        self.release = None
        self.status.setText("正在检查 ASF 官方 GitHub 稳定版…")
        if not silent:
            self.window.notice.show_message("正在检查 ASF 更新…")
        self.job = self.executor.submit(check_latest)
        self.timer.start(100)
        self.refresh()

    def install(self):
        if not self.controls["installASF"].isEnabled():
            return
        self.silent_check = False
        self.percent = 0
        self.cancelled.clear()
        self.job = self.executor.submit(self.launcher.runtime.install, self.release, self.progress, self.cancelled)
        self.timer.start(100)
        self.refresh()
        self.poll()

    def progress(self, percent):
        self.percent = percent

    def cancel(self):
        self.cancelled.set()
        self.refresh()

    def poll(self):
        if not self.job or self.window.closing:
            return
        if not self.job.done():
            if self.release:
                self.status.setText("正在取消…" if self.cancelled.is_set() else
                    f"正在下载 ASF {self.release.version} · {self.percent}%" if self.percent < 100 else
                    "正在校验并安装…")
            return
        self.timer.stop()
        try:
            result = self.job.result()
            if self.release:
                self.status.setText(f"已安装 {self.release.version}。下次启动内置 ASF 时生效，正在运行的实例不受影响。")
                self.release = None
            elif version_key(result.version) > version_key(self.launcher.runtime.available):
                self.release = result
                self.status.setText(f"官方稳定版 {result.version} · {result.size / 1024**2:.1f} MB · 安装后保留账号目录。")
            else:
                self.status.setText(f"官方稳定版 {result.version}，无需更新。")
        except ASFUpdateError as error:
            self.status.setText(str(error))
        except Exception:
            self.status.setText("更新未完成，请检查网络、磁盘空间和目录权限后重试。")
        self.job = None
        self.refresh()
        if not self.silent_check or self.release:
            self.window.notice.show_message(self.status.text())
        if hasattr(self.window, "native"):
            self.window.native.refresh()

    def select(self):
        if not self.controls["useASF"].isEnabled():
            return
        if QMessageBox.question(self.window, "使用内置 ASF？",
                "下次启动 ASF 时使用独立账号目录，不迁移外部 Bot。已有计划仍按 Bot 名称接管。"
                "正在运行的 ASF 将继续使用。") != QMessageBox.StandardButton.Yes:
            return
        if self.window.closing:
            return
        try:
            self.launcher.select_internal()
            self.status.setText("已选择内置 ASF。点击“发现已有 Bot”可启动或连接本机 ASF。")
        except (ValueError, OSError):
            self.status.setText("无法保存选择，请检查内置版本和本机设置。")
        self.refresh()

    def shutdown(self):
        self.timer.stop()
        self.cancelled.set()
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.refresh()
