"""Palette, vector icons and common widgets for Image Converter."""
from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)

ASSETS = Path(__file__).resolve().parent / "assets"
if not ASSETS.is_dir():  # Source checkout and Linux desktop installer.
    ASSETS = ASSETS.parent.parent / "assets"
DARK = dict(bg="#141518", card="#1d1e22", field="#27292e", line="#35363c", dash="#494a52",
            text="#f5f5f7", sub="#adaeb7", dim="#92939e", hover="#32343a", accent="#ff8856",
            hot="#ff9b72", on="#261409", soft="#402d26", green="#68d5a5", red="#ff8588")
LIGHT = dict(bg="#f5f5f7", card="#ffffff", field="#f6f6f8", line="#dedee5", dash="#c8c8d0",
             text="#202126", sub="#565a67", dim="#696d7b", hover="#ebebf1", accent="#cd470f",
             hot="#b53909", on="#ffffff", soft="#ffede3", green="#147749", red="#bf293b")
C = DARK.copy()

ICONS = {
    "add": '<path d="M12 5v14M5 12h14"/>',
    "folder": '<path d="M3 19V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1ZM3 10h18"/>',
    "down": '<path d="m6 9 6 6 6-6"/>',
    "up": '<path d="m6 15 6-6 6 6"/>',
    "right": '<path d="m9 6 6 6-6 6"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
    "moon": '<path d="M20.9 13A9 9 0 0 1 11 3a9 9 0 1 0 9.9 10Z"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.3 9a2.8 2.8 0 1 1 4.2 2.4Q12 12 12 13.5m0 3v.2"/>',
    "preset": '<path d="M6 4q0-1 1-1h10q1 0 1 1v17l-6-4-6 4Z"/>',
    "settings": '<path d="M3 7h3m5 0h10M3 17h10m5 0h3"/><circle cx="8.5" cy="7" r="2.5"/><circle cx="15.5" cy="17" r="2.5"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7 .1l3-3a5 5 0 0 0-7-7L11 5M14 11a5 5 0 0 0-7-.1l-3 3a5 5 0 0 0 7 7l2-2"/>',
    "unlink": '<path d="M9 15l6-6M6 3v3H3m15 15v-3h3M8 10l-4 4a5 5 0 0 0 7 7l3-3M16 14l4-4a5 5 0 0 0-7-7l-3 3"/>',
    "resize": '<path d="M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5M4 4l5 5m6 6 5 5"/>',
    "advanced": '<path d="m9 3-.8 2.1-2 .9-2.1-.6L2 9l1.8 1.6v2.8L2 15l2.1 3.6 2.1-.6 2 .9L9 21h6l.8-2.1 2-.9 2.1.6L22 15l-1.8-1.6v-2.8L22 9l-2.1-3.6-2.1.6-2-.9L15 3Z"/><circle cx="12" cy="12" r="3"/>',
    "convert": '<path d="M3 8h17l-4-4M21 16H4l4 4"/>',
    "shield": '<path d="M4 5l8-3 8 3v6q0 7-8 11-8-4-8-11ZM9 12l2 2 4-5"/>',
    "image": '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m4 18 5-5 3 3 4-5 5 6"/>',
    "save": '<path d="M12 3v12m-5-5 5 5 5-5M4 15v4q0 1 1 1h14q1 0 1-1v-4"/>',
    "close": '<path d="m6 6 12 12M6 18 18 6"/>',
    "clear": '<path d="M3 6h18M9 6V3h6v3m-10 0 1 14h12l1-14m-9 4v6m4-6v6"/>',
    "pause": '<path stroke-width="3" d="M8 5v14m8-14v14"/>',
    "play": '<path d="M6 4v16l13-8Z"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "reset": '<path d="M4 4v6h6M4 10a8 8 0 1 1 1 7"/>',
}


@lru_cache(maxsize=160)
def icon(name, color):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">'
           f'{ICONS[name]}</svg>')
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(pixmap)


def font(px, weight=500):
    result = QFont(QApplication.font())
    result.setPixelSize(px)
    result.setWeight(QFont.Weight(weight))
    return result


def stack(parent=None, gap=0, margin=0, horizontal=False):
    layout = QHBoxLayout(parent) if horizontal else QVBoxLayout(parent)
    layout.setSpacing(gap)
    layout.setContentsMargins(margin, margin, margin, margin)
    return layout


def row(parent=None, gap=0):
    return stack(parent, gap, horizontal=True)


def label(text, kind="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(kind)
    widget.setWordWrap(wrap)
    return widget


def rule():
    line = QFrame()
    line.setObjectName("rule")
    line.setFixedHeight(1)
    return line


class Button(QPushButton):
    def __init__(self, title="", glyph="", kind="secondary", tip="", action=None, height=38):
        super().__init__(title)
        self.glyph = glyph
        self.setObjectName(kind)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(height)
        self.setIconSize(QSize(19, 19))
        if not title:
            self.setFixedWidth(height)
        if tip:
            self.setToolTip(tip)
            self.setAccessibleName(tip)
        if action:
            self.clicked.connect(action)
        self.refresh()

    def refresh(self):
        if self.glyph:
            key = {"primary": "on", "ghost": "sub", "link": "accent"}.get(self.objectName(), "text")
            self.setIcon(icon(self.glyph, C[key]))


class Choice(QComboBox):
    def __init__(self, items, height=40):
        super().__init__()
        self.addItems(items)
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMaxVisibleItems(16)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        icon("down", C["sub"]).paint(painter, self.width() - 34, (self.height() - 18)//2, 18, 18)

    def wheelEvent(self, event):
        event.ignore()


def theme(dark):
    C.update(DARK if dark else LIGHT)
    app = QApplication.instance()
    palette = QPalette()
    for role, key in {"Window": "bg", "WindowText": "text", "Text": "text", "Button": "field",
                      "ButtonText": "text", "Base": "card", "Highlight": "accent",
                      "HighlightedText": "on", "PlaceholderText": "dim", "ToolTipBase": "field",
                      "ToolTipText": "text", "Light": "line", "Mid": "line"}.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(C[key]))
    app.setPalette(palette)
    app.setStyleSheet("""
        QWidget {color: %(text)s; font-size: 15px; background: transparent;}
        QMainWindow, QDialog, QMessageBox, QInputDialog, QColorDialog {background:%(bg)s;}
        #bar, #panel {background:%(card)s;}
        #bar {border-bottom:1px solid %(line)s;}
        #panel {border:1px solid %(line)s; border-radius:17px;}
        #rule {background:%(line)s;}
        QLabel#brand {font-size:22px; font-weight:700; letter-spacing:-.5px;}
        QLabel#title {font-size:26px; font-weight:700; letter-spacing:-.5px;}
        QLabel#heading {font-size:18px; font-weight:650;}
        QLabel#fieldTitle {font-size:15px; font-weight:600;}
        QLabel#muted {font-size:14px; color:%(sub)s;}
        QLabel#small {font-size:13px; color:%(dim)s;}
        QLabel#value {font-size:14px; font-weight:650; color:%(accent)s;
                       background:%(soft)s; border-radius:6px; padding:3px 8px;}
        QPushButton {border-radius:9px; border:1px solid %(line)s; background:%(field)s;
                     font-size:14px; font-weight:600; padding:6px 13px;}
        QPushButton:hover, QPushButton#ghost:hover {background:%(hover)s;}
        QPushButton#primary {font-size:15px; background:%(accent)s; color:%(on)s; border:none; padding:6px 18px;}
        QPushButton#primary:hover {background:%(hot)s;}
        QPushButton#ghost, QPushButton#link, QPushButton#section {
            color:%(sub)s; background:transparent; border:none; padding:0 6px;}
        QPushButton#section {text-align:left; font-size:15px; color:%(text)s; padding:0; font-weight:600;}
        QPushButton#section:hover, QPushButton#link {color:%(accent)s;}
        QPushButton#link:hover {color:%(hot)s; text-decoration: underline;}
        QPushButton#presetSize {padding:2px; font-size:13px;}
        QPushButton#presetSize:checked {background:%(soft)s; border-color:%(accent)s; color:%(accent)s;}
        QPushButton:disabled, QPushButton#primary:disabled {background:%(line)s; color:%(dim)s; border:none;}
        QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus {border:1px solid %(accent)s;}
        QPushButton::menu-indicator {image:none;}
        QComboBox, QLineEdit, QSpinBox {border:1px solid %(line)s; background:%(field)s;
            padding:0 11px; border-radius:9px; font-size:14px;}
        QComboBox:hover, QLineEdit:hover, QSpinBox:hover {border-color:%(dim)s;}
        QComboBox#format {font-size:16px; font-weight:600;}
        QComboBox::drop-down {width:32px; border:none;}
        QComboBox::down-arrow {image:none;}
        QComboBox QAbstractItemView, QMenu {background:%(field)s; border:1px solid %(line)s;
            selection-background-color:%(hover)s; selection-color:%(text)s; padding:5px; outline:0;}
        QComboBox QAbstractItemView::item, QMenu::item {min-height:28px; padding:5px 12px; border-radius:4px;}
        QMenu::item:selected {background:%(hover)s;}
        QMenu::separator {background:%(line)s; height:1px; margin:4px;}
        QCheckBox {spacing:10px; font-size:14px;}
        QCheckBox::indicator {width:16px; height:16px; border:1px solid %(dim)s; border-radius:5px;}
        QCheckBox::indicator:checked {background:%(accent)s; border-color:%(accent)s; image:url("%(check)s");}
        QSlider::groove:horizontal {height:5px; background:%(line)s; border-radius:2px;}
        QSlider::handle:horizontal {width:16px; height:16px; margin:-6px 0; border-radius:8px;
            background:%(accent)s;}
        QSlider::handle:horizontal:hover {background:%(hot)s;}
        QSlider::sub-page:horizontal {background:%(accent)s; border-radius:2px;}
        QAbstractScrollArea {border:none; outline:0;}
        QScrollBar:vertical {background:transparent; width:8px; margin:0;}
        QScrollBar::handle:vertical {background:%(dash)s; border-radius:4px; min-height:24px;}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:none;}
        QProgressBar {background:%(line)s; border-radius:3px; border:none; max-height:6px;}
        QProgressBar::chunk {background:%(accent)s; border-radius:3px;}
        QToolTip {color:%(text)s; background:%(field)s; border:1px solid %(line)s; padding:5px;}
    """ % {**C, "check": (ASSETS / ("check-dark.svg" if dark else "check-light.svg")).as_posix()})
    for widget in app.allWidgets():
        if isinstance(widget, Button):
            widget.refresh()
