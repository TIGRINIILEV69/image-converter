"""Output settings and reusable conversion presets."""
import json
import re
from dataclasses import asdict, replace

from PyQt6.QtCore import QSettings, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox, QColorDialog, QInputDialog, QLineEdit, QMenu,
    QScrollArea, QSlider, QWidget,
)

from .engine import ANIMATED, OPAQUE, QUALITY, Options, output_formats
from .resize import EXACT, summary
from .style import C, Button, Choice, icon, label, row, rule, stack


def _mapping(store, key):
    try:
        value = json.loads(store.value(key, "{}"))
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _restore(values):
    """Ignore old fields and values that cannot safely be passed to Qt."""
    defaults = asdict(Options())
    if isinstance(values, dict):
        # Before the checkbox existed, Width and Height always permitted enlargement.
        if values.get("resize") in ("Width", "Height") and "no_enlarge" not in values:
            defaults["no_enlarge"] = False
        for key, default in defaults.items():
            value = values.get(key)
            if type(value) is not type(default):
                continue
            if type(value) is int and not 1 <= value <= 50000:
                continue
            if key == "background" and not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
                continue
            defaults[key] = value
    return Options(**defaults)


class Section(Button):
    def __init__(self, title, glyph, collapsible=True):
        super().__init__(" " + title, glyph, "section", height=53)
        self.setCheckable(collapsible)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        arrow = "up" if self.isChecked() else "down"
        icon(arrow if self.isCheckable() else "right", C["sub"]).paint(
            painter, self.width() - 21, (self.height() - 18)//2, 18, 18)


class Settings(QWidget):
    changed = pyqtSignal()

    def __init__(self, store: QSettings):
        super().__init__()
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.store = store
        self.setFixedWidth(334)
        outer = stack(self, margin=22)
        title = row(gap=10)
        self.symbol = label("")
        title.addWidget(self.symbol)
        title.addWidget(label("Output settings", "heading"))
        title.addStretch()
        self.reset = Button("", "reset", "ghost", "Reset settings", lambda: self.apply(Options()), 32)
        title.addWidget(self.reset)
        outer.addLayout(title)
        outer.addSpacing(15)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        form = QWidget()
        self.scroll.setWidget(form)
        outer.addWidget(self.scroll, 1)
        fields = stack(form)
        fields.setContentsMargins(1, 4, 3, 5)
        fields.addWidget(label("Convert to", "fieldTitle"))
        fields.addSpacing(10)
        self.fmt = Choice(output_formats(), 47)
        self.fmt.setAccessibleName("Output format")
        self.fmt.setObjectName("format")
        fields.addWidget(self.fmt)

        self.quality_box = QWidget()
        quality = stack(self.quality_box)
        quality.addSpacing(23)
        head = row()
        head.addWidget(label("Quality", "fieldTitle"))
        head.addStretch()
        self.level = label("", "value")
        head.addWidget(self.level)
        quality.addLayout(head)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Quality")
        self.slider.setRange(1, 100)
        self.slider.setFixedHeight(32)
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        quality.addWidget(self.slider)
        bounds = row()
        bounds.addWidget(label("Smaller file", "small"))
        bounds.addStretch()
        bounds.addWidget(label("Higher quality", "small"))
        quality.addLayout(bounds)
        fields.addWidget(self.quality_box)
        self.hint = label("", "muted", True)
        self.hint.setContentsMargins(0, 9, 0, 0)
        fields.addWidget(self.hint)
        fields.addSpacing(22)
        fields.addWidget(rule())
        self.resize_button = Section("Resize", "resize", collapsible=False)
        self.resize_button.setToolTip("Change dimensions and preview the result")
        fields.addWidget(self.resize_button)
        fields.addWidget(rule())
        self.advanced_button = Section("Advanced options", "advanced")
        fields.addWidget(self.advanced_button)
        self.advanced_box = QWidget()
        advanced = stack(self.advanced_box, 13)
        self.color = Button("Background", height=38, action=self.pick_background)
        self.color.setToolTip("Fill transparent pixels with this color")
        advanced.addWidget(self.color)
        self.strip = QCheckBox("Remove metadata")
        self.folders = QCheckBox("Keep folder structure")
        self.animate = QCheckBox("Keep animation")
        for box in (self.strip, self.folders, self.animate):
            box.setCursor(Qt.CursorShape.PointingHandCursor)
            advanced.addWidget(box)
        self.rename = QLineEdit()
        self.rename.setFixedHeight(38)
        self.rename.setMaxLength(80)
        self.rename.setPlaceholderText("Keep original names")
        self.rename.setClearButtonEnabled(True)
        advanced.addWidget(label("Rename files", "fieldTitle"))
        advanced.addWidget(self.rename)
        self.rename_example = label("", "small", True)
        advanced.addWidget(self.rename_example)
        advanced.addSpacing(3)
        fields.addWidget(self.advanced_box)
        fields.addStretch()
        self.actions = stack(gap=9)
        outer.addSpacing(14)
        outer.addLayout(self.actions)

        self.advanced_button.toggled.connect(self.advanced_box.setVisible)
        self.advanced_button.toggled.connect(lambda opened: self.reveal(self.advanced_box) if opened else None)
        self.advanced_box.hide()
        self.slider.valueChanged.connect(self.update_fields)
        self.fmt.currentTextChanged.connect(self.update_fields)
        for control in (self.strip, self.folders, self.animate):
            control.toggled.connect(self.changed)
        self.rename.textChanged.connect(self.update_fields)
        self.background = "#ffffff"
        self.presets = {name: asdict(_restore(values))
                        for name, values in _mapping(store, "presets").items()
                        if name.strip() and isinstance(values, dict)}
        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self.populate)
        self.apply(_restore(_mapping(store, "options")))
        self.refresh()

    def refresh(self):
        self.symbol.setPixmap(icon("settings", C["accent"]).pixmap(21, 21))
        for idx in range(self.fmt.count()):
            self.fmt.setItemIcon(idx, icon("image", C["accent"]))

    def reveal(self, box):
        QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(box, 0, 10))

    def update_fields(self):
        fmt = self.fmt.currentText()
        self.quality_box.setVisible(fmt in QUALITY)
        self.level.setText(f"{self.slider.value()}%")
        hint = {
            "ICO": "Icons are padded to a square up to 256 px.",
            "PDF": "Creates one PDF per image or page.",
            "GIF": "GIF uses up to 256 colors per frame.",
            "PNG": "Lossless compression with transparency.",
            "TIFF": "Lossless TIFF with ZIP compression.",
        }.get(fmt, "")
        self.hint.setVisible(bool(hint))
        self.hint.setText(hint)
        self.color.setVisible(fmt in OPAQUE)
        self.strip.setVisible(fmt in {"JPG", "WebP", "AVIF", "PNG", "TIFF"})
        self.animate.setVisible(fmt in ANIMATED)
        base = self.rename.text().strip()
        self.rename_example.setText(f"{base}-0001.{fmt.lower()}" if base else "")
        self.rename_example.setVisible(bool(base))
        self.changed.emit()

    def set_background(self, color):
        self.background = color
        square = QPixmap(18, 18)
        square.fill(QColor(color))
        self.color.setIcon(QIcon(square))
        self.color.setText(f"  Background  {color.upper()}")
        self.changed.emit()

    def pick_background(self):
        color = QColorDialog.getColor(QColor(self.background), self, "Transparency background")
        if color.isValid():
            self.set_background(color.name())

    def options(self):
        return replace(self.resize_options, format=self.fmt.currentText(), quality=self.slider.value(),
                       background=self.background, strip=self.strip.isChecked(), folders=self.folders.isChecked(),
                       rename=self.rename.text(), animate=self.animate.isChecked())

    def set_resize(self, opts):
        if opts.resize not in {"Original", "Width", "Height", "Fit within", "Percentage", *EXACT}:
            opts = Options()
        self.resize_options = opts
        self.resize_button.setText(" Resize  ·  " + summary(opts))
        self.changed.emit()

    def apply(self, opts):
        self.set_resize(opts)
        self.fmt.setCurrentText(opts.format if self.fmt.findText(opts.format) >= 0 else "JPG")
        self.slider.setValue(opts.quality)
        self.set_background(opts.background)
        self.strip.setChecked(opts.strip)
        self.folders.setChecked(opts.folders)
        self.animate.setChecked(opts.animate)
        self.rename.setText(opts.rename)
        self.update_fields()

    def populate(self):
        self.menu.clear()
        self.menu.addAction("Save current settings…", self.save_preset)
        self.menu.addSeparator()
        for title, opts in [("Smaller WebP", Options("WebP", 80)),
                            ("JPG for sharing", Options("JPG", 85, "Fit within", 1920, 1920)),
                            ("Transparent PNG", Options("PNG"))]:
            self.menu.addAction(title, lambda checked=False, o=opts: self.apply(o))
        if self.presets:
            self.menu.addSeparator()
            for title, values in self.presets.items():
                self.menu.addAction(title, lambda checked=False, v=values: self.apply(Options(**v)))
            remove = self.menu.addMenu("Delete preset")
            for title in self.presets:
                remove.addAction(title, lambda checked=False, t=title: self.delete_preset(t))

    def save_preset(self):
        title, ok = QInputDialog.getText(self, "Save preset", "Preset name")
        if ok and title.strip():
            self.presets[title.strip()] = asdict(self.options())
            self.store.setValue("presets", json.dumps(self.presets))

    def delete_preset(self, title):
        self.presets.pop(title)
        self.store.setValue("presets", json.dumps(self.presets))
