"""Output settings and reusable conversion presets."""
import json
import re
from dataclasses import asdict

from PyQt6.QtCore import QSettings, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractSpinBox, QCheckBox, QColorDialog, QInputDialog, QLineEdit, QMenu,
    QScrollArea, QSlider, QSpinBox, QWidget,
)

from .engine import ANIMATED, OPAQUE, QUALITY, Options, output_formats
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
    def __init__(self, title, glyph):
        super().__init__(" " + title, glyph, "section", height=53)
        self.setCheckable(True)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        icon("up" if self.isChecked() else "down", C["sub"]).paint(
            painter, self.width() - 21, (self.height() - 18)//2, 18, 18)


def number(high=50000, unit=" px"):
    spin = QSpinBox()
    spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    spin.setRange(1, high)
    spin.setSuffix(unit)
    spin.setFixedHeight(38)
    return spin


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
        self.resize_button = Section("Resize", "resize")
        fields.addWidget(self.resize_button)
        self.resize_box = QWidget()
        resize = stack(self.resize_box, 9)
        self.mode = Choice(["Original", "Fit within", "Width", "Height", "Percentage", "Exact size"])
        self.mode.setAccessibleName("Resize method")
        resize.addWidget(self.mode)
        sizes = row(gap=6)
        self.w, self.h, self.percent = number(), number(), number(500, " %")
        self.cross = label("×", "muted")
        self.cross.setFixedWidth(12)
        self.cross.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for control, name in [(self.w, "Width"), (self.cross, ""), (self.h, "Height"), (self.percent, "Scale")]:
            control.setAccessibleName(name)
            sizes.addWidget(control)
        resize.addLayout(sizes)
        self.resize_note = label("", "small", True)
        resize.addWidget(self.resize_note)
        resize.addSpacing(7)
        fields.addWidget(self.resize_box)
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

        self.resize_button.toggled.connect(self.resize_box.setVisible)
        self.advanced_button.toggled.connect(self.advanced_box.setVisible)
        for button, widget in [(self.resize_button, self.resize_box), (self.advanced_button, self.advanced_box)]:
            button.toggled.connect(lambda opened, box=widget: self.reveal(box) if opened else None)
        self.advanced_box.hide()
        self.resize_box.hide()
        for control in (self.w, self.h, self.percent, self.slider):
            control.valueChanged.connect(self.update_fields)
        for control in (self.fmt, self.mode):
            control.currentTextChanged.connect(self.update_fields)
        self.mode.currentTextChanged.connect(lambda: self.reveal(self.resize_box))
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
        mode = self.mode.currentText()
        both = mode in {"Fit within", "Exact size"}
        self.w.setVisible(both or mode == "Width")
        self.h.setVisible(both or mode == "Height")
        self.cross.setVisible(both)
        self.percent.setVisible(mode == "Percentage")
        self.resize_button.setText(" Resize" if mode == "Original" else " Resize  ·  " + mode)
        self.resize_note.setText({
            "Original": "Keep the original dimensions.",
            "Fit within": "Fit inside these bounds without enlarging.",
            "Exact size": "Stretches the image to these dimensions.",
        }.get(mode, "Preserves the aspect ratio."))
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
        return Options(self.fmt.currentText(), self.slider.value(), self.mode.currentText(),
                       self.w.value(), self.h.value(), self.percent.value(), self.background,
                       self.strip.isChecked(), self.folders.isChecked(), self.rename.text(),
                       self.animate.isChecked())

    def apply(self, opts):
        self.fmt.setCurrentText(opts.format if self.fmt.findText(opts.format) >= 0 else "JPG")
        self.slider.setValue(opts.quality)
        self.mode.setCurrentText(opts.resize if self.mode.findText(opts.resize) >= 0 else "Original")
        self.resize_button.setChecked(self.mode.currentText() != "Original")
        self.w.setValue(opts.width)
        self.h.setValue(opts.height)
        self.percent.setValue(opts.percent)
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
