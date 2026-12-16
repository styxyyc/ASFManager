"""集中管理配色与字体。

视觉方向「夜航」：深靛蓝夜色底，主视觉为可交互的液态极光；另有浅色「晨雾」主题。
颜色常量同时供 QSS 与 QPainter 自绘组件使用。自绘组件在绘制时读取 `theme.XXX`，
切换主题只需重新调用 apply_theme 并刷新窗口样式，无需重建界面。
"""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette

APPEARANCES = (("dark", "深色"), ("light", "浅色"), ("system", "跟随系统"))

PALETTES = {
    "dark": dict(
        INK="#0c0f22", PAGE="#121731", SURFACE="#181e3d", SURFACE_2="#1f2650", SURFACE_3="#283166",
        LINE="#262e5a", LINE_LIT="#343f7a", TEXT="#eceefb", TEXT_2="#b9bfdf", MUTED="#868db5",
        STRONG="#ffffff", HINT="#6f76a0",
        ACCENT="#8d9cff", ACCENT_DEEP="#6b7af2", VIOLET="#b48cff", ROSE="#ff8fc0", MINT="#5fe3b9", WARN="#ff9f85",
        METRIC_BG="rgba(31, 38, 80, 0.55)", GUIDE_A="#232b62", GUIDE_B="#2c2560", GUIDE_LINE="#3a4590",
        BADGE_BG="rgba(141, 156, 255, 0.16)", BADGE_FG="#c3cbff", BADGE_LINE="rgba(141, 156, 255, 0.32)",
        HOVER_LINE="#4a56a0", PRESSED="#2f3a78", FOCUS_BG="#232b5a", SUBTLE_HOVER="rgba(141, 156, 255, 0.1)",
        DISABLED_FG="#565d87", DISABLED_BG="#181d3a", DISABLED_LINE="#20264a",
        PRIMARY_OFF="#2a3163", PRIMARY_OFF_FG="#7b82ad", CHECK_LINE="#3d4786", SCROLL="#2e3768", SCROLL_HOVER="#46529a",
        # 自绘组件
        GLOW_A="#1c2050", GLOW_B="#10142e", TRACK="#232a57", GRID="#ffffff", GRID_ALPHA=22,
        BAND_OFF="#3a4170", BAND_OFF_HOVER="#5a6194", SKY_ALPHA=36,
        CARD_ON_A="#2a3272", CARD_ON_B="#2a2563", CARD_ON_LINE="#9aa6ff", SHEEN="#b9a8ff",
        COVER_BG="#1a2042", COVER_ON_BG="#262e66", COVER_LINE="#2c356a", COVER_EMPTY="#232a57",
        COVER_SELECTED="#b8a8ff",
    ),
    "light": dict(
        INK="#e4e7f6", PAGE="#f8f9fe", SURFACE="#ffffff", SURFACE_2="#f3f5fd", SURFACE_3="#e7ebfb",
        LINE="#e1e5f2", LINE_LIT="#e9ecf7", TEXT="#232b48", TEXT_2="#4e5976", MUTED="#7b85a0",
        STRONG="#141b36", HINT="#8a93ad",
        ACCENT="#5a6fe8", ACCENT_DEEP="#5165dd", VIOLET="#8a63e6", ROSE="#e0659c", MINT="#1d9b78", WARN="#c4553d",
        METRIC_BG="rgba(255, 255, 255, 0.8)", GUIDE_A="#eef1ff", GUIDE_B="#f4eeff", GUIDE_LINE="#d9def9",
        BADGE_BG="rgba(90, 111, 232, 0.1)", BADGE_FG="#4257c8", BADGE_LINE="rgba(90, 111, 232, 0.22)",
        HOVER_LINE="#b8c3ef", PRESSED="#dce3fd", FOCUS_BG="#ffffff", SUBTLE_HOVER="rgba(90, 111, 232, 0.08)",
        DISABLED_FG="#a3abc2", DISABLED_BG="#eef0f7", DISABLED_LINE="#e6e9f2",
        PRIMARY_OFF="#c3cbf3", PRIMARY_OFF_FG="#f4f6ff", CHECK_LINE="#c3cae6", SCROLL="#cdd3e8", SCROLL_HOVER="#aeb7d8",
        GLOW_A="#f1efff", GLOW_B="#e9ebf9", TRACK="#e4e8f6", GRID="#1d2547", GRID_ALPHA=18,
        BAND_OFF="#cfd4e6", BAND_OFF_HOVER="#b2b9d3", SKY_ALPHA=30,
        CARD_ON_A="#eef1ff", CARD_ON_B="#f3eeff", CARD_ON_LINE="#7d8cff", SHEEN="#9d8cff",
        COVER_BG="#ffffff", COVER_ON_BG="#eff2ff", COVER_LINE="#e3e7f4", COVER_EMPTY="#e9edfb",
        COVER_SELECTED="#6a58d6",
    ),
}

_ASSETS = Path(__file__).resolve().parent / "assets"


def _asset(name):
    return (_ASSETS / name).as_posix()


mode = "dark"          # 用户选择：dark / light / system
resolved = "dark"      # 实际生效：dark / light


def _use(name):
    global resolved
    resolved = name
    globals().update(PALETTES[name])


_use("dark")


def qcolor(value, alpha=None):
    color = QColor(value)
    if alpha is not None:
        color.setAlpha(alpha)
    return color


def is_dark():
    return resolved == "dark"


def normalize(value):
    return value if value in dict(APPEARANCES) else "dark"


def system_scheme():
    try:
        scheme = QGuiApplication.styleHints().colorScheme()
    except Exception:
        return "dark"
    return "light" if scheme == Qt.ColorScheme.Light else "dark"


def stylesheet():
    if QGuiApplication.instance() and QGuiApplication.instance().property("nativeUI"):
        return """
            QLabel#Title { font-size: 21px; font-weight: 600; }
            QLabel#Heading, QLabel#Eyebrow { font-size: 14px; font-weight: 600; }
            QLabel#Muted { font-size: 12px; }
            QLabel#Error, QPushButton#Danger { color: #e95049; }
            QFrame#Card { background: palette(base); border-radius: 12px; }
        """
    return _TEMPLATE.format(CHECK_SVG=_asset("ui-check.svg"), UP_SVG=_asset("ui-chevron-up.svg"),
                            DOWN_SVG=_asset("ui-chevron-down.svg"), **PALETTES[resolved])


def apply_theme(app, appearance=None):
    """应用字体、调色板与样式表。appearance 为 None 时沿用当前选择。"""
    global mode, STYLESHEET
    mode = normalize(appearance or mode)
    if app.property("nativeUI"):
        scheme = {"system": Qt.ColorScheme.Unknown, "light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}
        if appearance is not None:
            app.styleHints().setColorScheme(scheme[mode])
        _use(system_scheme() if mode == "system" else mode)
        STYLESHEET = stylesheet()
        app.setStyleSheet(STYLESHEET)
        _watch_system(app)
        return resolved
    _use(system_scheme() if mode == "system" else mode)
    app.setStyle("Fusion")
    available = set(QFontDatabase.families())
    for family in ("PingFang SC", "Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans CJK SC"):
        if family in available:
            font = QFont(family, 10)
            font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            app.setFont(font)
            break
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: PAGE, QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE_2, QPalette.ColorRole.AlternateBase: SURFACE,
        QPalette.ColorRole.Text: TEXT, QPalette.ColorRole.Button: SURFACE_2,
        QPalette.ColorRole.ButtonText: TEXT, QPalette.ColorRole.Highlight: ACCENT_DEEP,
        QPalette.ColorRole.HighlightedText: "#ffffff", QPalette.ColorRole.ToolTipBase: SURFACE_3,
        QPalette.ColorRole.ToolTipText: TEXT, QPalette.ColorRole.PlaceholderText: MUTED,
        QPalette.ColorRole.Link: ACCENT, QPalette.ColorRole.Mid: LINE,
        QPalette.ColorRole.Dark: INK, QPalette.ColorRole.Light: SURFACE_3,
    }
    for role, value in roles.items():
        palette.setColor(role, QColor(value))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED_FG))
    app.setPalette(palette)
    STYLESHEET = stylesheet()
    app.setStyleSheet(STYLESHEET)
    _watch_system(app)
    return resolved


def _watch_system(app):
    """“跟随系统”时，系统外观变化后自动重新应用并通知窗口刷新。"""
    if getattr(app, "_asfmanager_scheme_watch", False):
        return
    try:
        hints = QGuiApplication.styleHints()
        hints.colorSchemeChanged.connect(lambda *_: _system_changed(app))
        app._asfmanager_scheme_watch = True
    except Exception:
        pass


def _system_changed(app):
    if mode != "system":
        return
    apply_theme(app)
    refresh_windows(app)


def refresh_windows(app):
    for widget in app.topLevelWidgets():
        if hasattr(widget, "apply_theme_styles"):
            widget.apply_theme_styles()


_TEMPLATE = """
QWidget {{ color: {TEXT}; font-size: 13px; }}
QMainWindow {{ background: {INK}; }}
QDialog {{ background: {PAGE}; }}
QWidget#Workspace {{ background: {PAGE}; border: 1px solid {LINE}; border-top-color: {LINE_LIT};
    border-radius: 26px; }}
QWidget#Page, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QFrame#Sidebar {{ background: transparent; border: none; }}
QFrame#Sidebar QLabel {{ color: {MUTED}; background: transparent; }}
QLabel#Brand, QFrame#Sidebar QLabel#Brand {{ font-size: 17px; font-weight: 700; color: {TEXT}; letter-spacing: 1px; }}
QLabel#SidebarHint {{ color: {HINT}; font-size: 11px; }}
QPushButton#Nav {{ background: transparent; color: {MUTED}; text-align: left; border: none;
    padding: 12px 12px; border-radius: 13px; }}
QPushButton#Nav:hover {{ color: {TEXT}; }}
QPushButton#Nav:checked {{ color: #ffffff; font-weight: 600; }}

QFrame#Card, QFrame#Tools {{ background: {SURFACE}; border: 1px solid {LINE};
    border-top-color: {LINE_LIT}; border-radius: 18px; }}
QFrame#Quick, QFrame#StatusCard {{ background: {SURFACE}; border: 1px solid {LINE};
    border-top-color: {LINE_LIT}; border-radius: 22px; }}
QFrame#MetricCard {{ background: {METRIC_BG}; border: 1px solid {LINE}; border-radius: 16px; }}
QFrame#Guide {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {GUIDE_A}, stop:1 {GUIDE_B});
    border: 1px solid {GUIDE_LINE}; border-radius: 18px; }}
QFrame#Card QLabel, QFrame#Guide QLabel, QFrame#Tools QLabel, QFrame#Quick QLabel,
QFrame#StatusCard QLabel, QFrame#MetricCard QLabel {{ background: transparent; border: none; }}

QFrame#Hero QLabel {{ background: transparent; color: #d6dbff; }}
QFrame#Hero QLabel#HeroEyebrow {{ color: #c7c2ff; font-size: 11px; font-weight: 600; letter-spacing: 2px; }}
QFrame#Hero QLabel#HeroTitle {{ color: #ffffff; font-size: 28px; font-weight: 700; }}
QFrame#Hero QLabel#HeroBody {{ color: #d5daf6; font-size: 12px; }}

QLabel#Title {{ font-size: 26px; font-weight: 700; color: {TEXT}; }}
QLabel#Heading {{ font-size: 16px; font-weight: 600; color: {TEXT}; }}
QLabel#Metric {{ font-size: 30px; font-weight: 300; color: {TEXT}; }}
QLabel#Countdown {{ font-size: 46px; font-weight: 200; color: {STRONG}; letter-spacing: 2px; }}
QLabel#GameTitle {{ font-size: 24px; font-weight: 600; color: {STRONG}; }}
QLabel#TimeRange {{ font-size: 19px; font-weight: 500; color: {TEXT}; }}
QLabel#Muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#Notice {{ background: transparent; color: #eceefb; padding: 13px 20px; font-size: 13px; }}
QLabel#Body {{ color: {TEXT_2}; }}
QLabel#Eyebrow {{ color: {ACCENT}; font-size: 12px; font-weight: 600; }}
QLabel#Badge, QFrame#Card QLabel#Badge, QFrame#StatusCard QLabel#Badge {{
    background: {BADGE_BG}; color: {BADGE_FG}; border: 1px solid {BADGE_LINE};
    border-radius: 9px; padding: 4px 11px; font-size: 12px; }}
QLabel#Error, QFrame#Card QLabel#Error, QFrame#StatusCard QLabel#Error {{
    color: {WARN}; background: rgba(255, 159, 133, 0.1); border: 1px solid rgba(255, 159, 133, 0.28);
    border-radius: 10px; padding: 11px; }}

QPushButton {{ background: {SURFACE_2}; border: 1px solid {LINE}; border-top-color: {LINE_LIT};
    border-radius: 12px; padding: 9px 16px; color: {TEXT_2}; }}
QPushButton:hover {{ background: {SURFACE_3}; border-color: {HOVER_LINE}; color: {TEXT}; }}
QPushButton:pressed {{ background: {PRESSED}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {DISABLED_FG}; background: {DISABLED_BG}; border-color: {DISABLED_LINE}; }}
QPushButton#Primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7d8cff, stop:1 #9a7bf5);
    color: white; border: 1px solid #a7b2ff; font-weight: 600; border-radius: 13px; }}
QPushButton#Primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #8e9bff, stop:1 #aa8cff);
    border-color: #c4ccff; }}
QPushButton#Primary:pressed {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6676ef, stop:1 #8565e6); }}
QPushButton#Primary:disabled {{ background: {PRIMARY_OFF}; border-color: {PRIMARY_OFF}; color: {PRIMARY_OFF_FG}; }}
QPushButton#Subtle {{ background: transparent; border-color: transparent; color: {TEXT_2}; padding: 7px 10px; }}
QPushButton#Subtle:hover {{ background: {SUBTLE_HOVER}; color: {STRONG}; }}
QPushButton#Danger {{ background: transparent; border-color: transparent; color: {WARN}; padding: 7px 10px; }}
QPushButton#Danger:hover {{ background: rgba(255, 159, 133, 0.1); }}
QFrame#Segments {{ background: {SURFACE_2}; border: 1px solid {LINE}; border-radius: 12px; }}
QPushButton#Segment {{ background: transparent; border: 1px solid transparent; border-radius: 9px;
    padding: 6px 14px; color: {MUTED}; }}
QPushButton#Segment:hover {{ color: {TEXT}; background: {SUBTLE_HOVER}; }}
QPushButton#Segment:checked {{ background: {SURFACE}; border-color: {BADGE_LINE}; color: {STRONG}; font-weight: 600; }}
QPushButton#BotCard, QPushButton#BotCard:hover, QPushButton#BotCard:checked, QPushButton#BotCard:pressed {{
    background: transparent; border: none; text-align: left; padding: 0; }}
QPushButton#BotCard QLabel {{ background: transparent; border: none; }}

QLineEdit, QTimeEdit, QDateTimeEdit {{ background: {SURFACE_2}; border: 1px solid {LINE}; border-radius: 10px;
    padding: 8px 10px; min-height: 21px; color: {TEXT}; selection-background-color: {ACCENT_DEEP}; }}
QLineEdit:hover, QTimeEdit:hover, QDateTimeEdit:hover {{ border-color: {HOVER_LINE}; }}
QLineEdit:focus, QTimeEdit:focus, QDateTimeEdit:focus {{ border-color: {ACCENT}; background: {FOCUS_BG}; }}
QLineEdit:disabled {{ color: {DISABLED_FG}; }}
QTimeEdit::up-button, QDateTimeEdit::up-button {{ subcontrol-origin: border; subcontrol-position: top right;
    width: 22px; border: none; background: transparent; margin: 3px 4px 0 0; }}
QTimeEdit::down-button, QDateTimeEdit::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right;
    width: 22px; border: none; background: transparent; margin: 0 4px 3px 0; }}
QTimeEdit::up-button:hover, QDateTimeEdit::up-button:hover,
QTimeEdit::down-button:hover, QDateTimeEdit::down-button:hover {{ background: {SURFACE_3}; border-radius: 5px; }}
QTimeEdit::up-arrow, QDateTimeEdit::up-arrow {{ image: url("{UP_SVG}"); width: 10px; height: 10px; }}
QTimeEdit::down-arrow, QDateTimeEdit::down-arrow {{ image: url("{DOWN_SVG}"); width: 10px; height: 10px; }}
QDateTimeEdit::drop-down {{ border: none; width: 26px; }}

QComboBox {{ background: {SURFACE_2}; border: 1px solid {LINE}; border-top-color: {LINE_LIT}; border-radius: 12px;
    padding: 8px 12px; min-width: 120px; color: {TEXT}; }}
QComboBox:hover, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 30px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url("{DOWN_SVG}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; border: 1px solid {LINE_LIT}; border-radius: 10px;
    padding: 6px; outline: none; color: {TEXT}; selection-background-color: {SURFACE_3}; selection-color: {STRONG}; }}

QCheckBox {{ spacing: 10px; background: transparent; color: {TEXT_2}; }}
QCheckBox:hover {{ color: {TEXT}; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1px solid {CHECK_LINE}; background: {SURFACE_2}; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7d8cff, stop:1 #9a7bf5);
    border-color: #a7b2ff; image: url("{CHECK_SVG}"); }}
QCheckBox::indicator:disabled {{ background: {DISABLED_BG}; border-color: {DISABLED_LINE}; }}

QListWidget {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 14px; padding: 7px; outline: none; color: {TEXT}; }}
QListWidget::item {{ padding: 10px 8px; border-radius: 9px; }}
QListWidget::item:selected {{ background: {SURFACE_3}; color: {STRONG}; }}
QListWidget::item:hover {{ background: {SURFACE_2}; }}
QListWidget::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1px solid {CHECK_LINE}; background: {SURFACE_2}; }}
QListWidget::indicator:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7d8cff, stop:1 #9a7bf5);
    border-color: #a7b2ff; image: url("{CHECK_SVG}"); }}

QTableWidget {{ background: {SURFACE_2}; color: {TEXT}; gridline-color: {LINE}; border: 1px solid {LINE}; border-radius: 12px; }}
QHeaderView::section {{ background: {SURFACE}; color: {MUTED}; padding: 8px; border: none; border-bottom: 1px solid {LINE}; }}
QDialogButtonBox QPushButton {{ min-width: 84px; }}
QMessageBox {{ background: {PAGE}; }}
QMessageBox QLabel {{ color: {TEXT}; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {LINE_LIT}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {SURFACE_3}; }}
QCalendarWidget QWidget {{ alternate-background-color: {SURFACE}; }}
QCalendarWidget QToolButton {{ color: {TEXT}; background: transparent; border-radius: 6px; padding: 4px 8px; }}
QCalendarWidget QToolButton:hover {{ background: {SURFACE_3}; }}

QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 1px; }}
QScrollBar::handle:vertical {{ background: {SCROLL}; min-height: 36px; border-radius: 3px; }}
QScrollBar::handle:vertical:hover {{ background: {SCROLL_HOVER}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 1px 4px; }}
QScrollBar::handle:horizontal {{ background: {SCROLL}; min-width: 36px; border-radius: 3px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QToolTip {{ background: {SURFACE_3}; color: {TEXT}; border: 1px solid {LINE_LIT}; padding: 7px 9px; border-radius: 8px; }}
"""

STYLESHEET = stylesheet()
