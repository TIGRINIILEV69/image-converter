"""Resize editor. The preview uses a bounded image and the conversion size rules."""
from dataclasses import replace

from PyQt6.QtCore import QObject, QRectF, QSignalBlocker, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractSpinBox, QCheckBox, QDialog, QFrame, QGridLayout, QScrollArea,
    QSizePolicy, QSlider, QSpinBox, QWidget,
)

from .engine import OPAQUE, Options, _check_size, preview, source_dimensions
from .style import C, Button, Choice, label, row, rule, stack

PRESETS = [
    ("4K", 3840, 2160), ("Full HD", 1920, 1080), ("HD", 1280, 720),
    ("Small", 800, 800), ("Half size", 50, 0), ("Quarter size", 25, 0),
]
EXACT = {"Pad": "Fit", "Crop": "Crop", "Exact size": "Stretch"}
MODES = ("By dimensions", "By percentage", "Exact size")


def summary(opts):
    if opts.resize == "Original":
        return "Off"
    if opts.resize == "Percentage":
        return f"{opts.percent}%"
    if opts.resize in ("Width", "Height"):
        n = opts.width if opts.resize == "Width" else opts.height
        return f"{opts.resize} {n} px"
    return f"{EXACT.get(opts.resize, 'Max')} {opts.width} × {opts.height}"


def number(title, maximum=50000, unit=" px"):
    spin = QSpinBox()
    spin.setAccessibleName(title)
    spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    spin.setRange(1, maximum)
    spin.setSuffix(unit)
    spin.setFixedHeight(38)
    return spin


def silent_value(control, value):
    with QSignalBlocker(control):
        control.setValue(value)


def illustration(mode):
    """The same landscape inside a square frame, with each sizing method."""
    pix = QPixmap(64, 56)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(C["dash"]))
    p.drawRoundedRect(QRectF(6, 2, 52, 52), 5, 5)
    p.setClipRect(9, 5, 46, 46)
    p.translate(32, 28)
    if mode == "Pad":
        p.scale(1, .6)
    elif mode == "Crop":
        p.scale(1.67, 1)
    p.fillRect(-23, -23, 46, 46, QColor(C["accent"]))
    p.setBrush(QColor(C["on"]))
    p.drawEllipse(QRectF(-11, -16, 11, 18))
    p.rotate(32)
    p.drawRect(1, -3, 38, 40)
    p.end()
    return QIcon(pix)


class Canvas(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(210, 115)
        self.image = QImage()
        self.message = "Add images to see a preview."
        self.options = Options()
        self.original = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["bg"]))
        if self.image.isNull():
            p.setPen(QColor(C["sub"]))
            p.drawText(self.rect().adjusted(12, 12, -12, -12),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)
            return
        opts = self.options
        w, h = self.original
        tw, th = opts.dimensions(w, h)
        scale = min((self.width() - 24) / tw, (self.height() - 24) / th)
        p.translate(self.width() / 2, self.height() / 2)
        if opts.format == "ICO":
            scale = (min(self.width(), self.height()) - 24) / max(tw, th)
        dest = QRectF(-tw * scale / 2, -th * scale / 2, tw * scale, th * scale)
        if opts.format == "ICO":
            side = max(dest.width(), dest.height())
            p.fillRect(QRectF(-side/2, -side/2, side, side), QColor(C["field"]))
        p.setClipRect(dest)
        if opts.format in OPAQUE:
            p.fillRect(dest, QColor(opts.background))
        else:
            p.fillRect(dest, QColor(C["card"]))
            for y in range(int(dest.top()) - 10, int(dest.bottom()) + 1, 10):
                for x in range(int(dest.left()) - 10, int(dest.right()) + 1, 10):
                    if (x // 10 + y // 10) % 2:
                        p.fillRect(x, y, 10, 10, QColor(C["field"]))
        if opts.resize in {"Pad", "Crop"}:
            ratio = min if opts.resize == "Pad" else max
            factor = ratio(dest.width() / w, dest.height() / h)
            dest = QRectF(-w * factor / 2, -h * factor / 2, w * factor, h * factor)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(dest, self.image)


class PreviewSignals(QObject):
    ready = pyqtSignal(int, object, QImage)


class ResizeDialog(QDialog):
    def __init__(self, options, model, selected, parent):
        super().__init__(parent)
        self.setWindowTitle("Resize images")
        available = self.screen().availableGeometry()
        self.resize(min(880, available.width()), min(570, available.height() - 40))
        self.model = model
        self.base = options
        self.kind = options.resize
        self.request = 0
        self.signals = PreviewSignals()
        self.signals.ready.connect(self.loaded)
        outer = stack(self, 16, 20)
        body = row(gap=18)
        outer.addLayout(body, 1)
        panel = QFrame()
        panel.setObjectName("panel")
        body.addWidget(panel, 1)
        left = stack(panel, 12, 16)
        heading = row()
        heading.addWidget(label("Preview", "heading"))
        heading.addStretch()
        self.position = label("", "small")
        heading.addWidget(self.position)
        left.addLayout(heading)
        self.select = Choice([], 36)
        self.select.setAccessibleName("Preview image")
        self.select.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.select.setModel(model)
        self.select.setVisible(bool(model.items))
        self.select.setCurrentIndex(max(0, selected))
        left.addWidget(self.select)
        self.canvas = Canvas()
        left.addWidget(self.canvas, 1)
        self.original = label("—", "muted")
        self.result = label("—", "value")
        for title, field in (("Original", self.original), ("Result", self.result)):
            line = row()
            line.addWidget(label(title, "fieldTitle"))
            line.addStretch()
            line.addWidget(field)
            left.addLayout(line)
        self.warning = label("", "muted", True)
        left.addWidget(self.warning)
        self.select.currentIndexChanged.connect(self.load)

        scroll = QScrollArea()
        scroll.setFixedWidth(350)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        form = QWidget()
        scroll.setWidget(form)
        body.addWidget(scroll)
        right = stack(form, 11)
        right.setContentsMargins(2, 2, 6, 2)
        heading = row()
        heading.addWidget(label("Resize", "heading"))
        heading.addStretch()
        self.enabled = QCheckBox("Enabled")
        self.enabled.setChecked(True)
        heading.addWidget(self.enabled)
        right.addLayout(heading)
        self.controls = QWidget()
        right.addWidget(self.controls)
        fields = stack(self.controls, 11)
        fields.addWidget(label("Quick presets", "fieldTitle"))
        grid = QGridLayout()
        grid.setSpacing(6)
        self.presets = []
        for i, (name, width, height) in enumerate(PRESETS):
            caption = f"{width} × {height}" if height else f"{width}%"
            button = Button(f"{name}\n{caption}", kind="presetSize", height=52,
                            action=lambda checked=False, n=i: self.preset(n))
            button.setCheckable(True)
            grid.addWidget(button, i // 3, i % 3)
            self.presets.append(button)
        fields.addLayout(grid)
        fields.addWidget(rule())
        self.mode = Choice(MODES)
        self.mode.setAccessibleName("Resize method")
        fields.addWidget(self.mode)
        self.sizes = QWidget()
        sizes = row(self.sizes, 8)
        self.w, self.h = number("Width"), number("Height")
        self.width_label, self.height_label = label("Width", "small"), label("Height", "small")
        self.link = Button("", "link", "ghost", "Keep proportions", height=36)
        self.link.setCheckable(True)
        for title, spin in ((self.width_label, self.w), (self.height_label, self.h)):
            col = stack(gap=5)
            col.addWidget(title)
            col.addWidget(spin)
            sizes.addLayout(col, 1)
            if spin is self.w:
                sizes.addWidget(self.link, 0, Qt.AlignmentFlag.AlignBottom)
        fields.addWidget(self.sizes)
        self.no_enlarge = QCheckBox("Don’t enlarge smaller images")
        fields.addWidget(self.no_enlarge)
        self.percentage = QWidget()
        scale = row(self.percentage, 12)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Scale percentage")
        self.slider.setRange(1, 500)
        self.percent = number("Percentage", 500, " %")
        scale.addWidget(self.slider, 1)
        scale.addWidget(self.percent)
        fields.addWidget(self.percentage)
        self.methods = QWidget()
        methods = row(self.methods, 6)
        self.buttons = {}
        for mode, name in EXACT.items():
            button = Button(name, kind="presetSize", height=44,
                            action=lambda checked=False, key=mode: self.exact(key))
            button.setCheckable(True)
            button.setIcon(illustration(mode))
            button.setIconSize(QSize(27, 24))
            self.buttons[mode] = button
            methods.addWidget(button, 1)
        fields.addWidget(self.methods)
        self.note = label("", "muted", True)
        right.addWidget(self.note)
        right.addStretch()
        footer = row(gap=10)
        self.reset = Button(" Reset resize", "reset", "ghost", action=self.reset_size)
        footer.addWidget(self.reset)
        footer.addStretch()
        if len(model.items) > 1:
            footer.addWidget(label(f"Applies to all {len(model.items):,} images", "small"))
        footer.addWidget(Button("Cancel", action=self.reject, height=42))
        self.apply = Button("Apply", "check", "primary", action=self.accept, height=42)
        footer.addWidget(self.apply)
        outer.addLayout(footer)
        for button in self.findChildren(Button):
            button.setAutoDefault(False)
        self.apply.setDefault(True)

        self.w.setValue(options.width)
        self.h.setValue(options.height)
        self.percent.setValue(options.percent)
        self.slider.setValue(options.percent)
        self.no_enlarge.setChecked(options.no_enlarge)
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.enabled.toggled.connect(self.refresh)
        self.w.valueChanged.connect(lambda: self.edit("Width"))
        self.h.valueChanged.connect(lambda: self.edit("Height"))
        self.link.clicked.connect(self.toggle_link)
        self.slider.valueChanged.connect(self.percent.setValue)
        self.percent.valueChanged.connect(self.scale_changed)
        self.no_enlarge.toggled.connect(self.refresh)
        self.load(self.select.currentIndex())

    def load(self, index):
        self.request += 1
        self.canvas.image = QImage()
        self.canvas.original = None
        if index >= 0:
            source = self.model.items[index].source
            self.position.setText(f"{index+1} of {len(self.model.items)}")
            self.canvas.message = "Loading…"
            signals, request = self.signals, self.request

            def read():
                try:
                    size = source_dimensions(source)
                    image = preview(source.path, source.page, 900)
                except Exception:
                    size, image = None, QImage()
                signals.ready.emit(request, size, image)

            self.model.pool.start(read)
        self.refresh()

    def loaded(self, request, size, image):
        if request != self.request:
            return
        self.canvas.original, self.canvas.image = size, image
        self.canvas.message = "Preview unavailable. Try another image."
        self.refresh()

    def reset_size(self):
        self.kind = "Original"
        silent_value(self.percent, 50)
        silent_value(self.slider, 50)
        self.no_enlarge.setChecked(True)
        self.enabled.setChecked(False)
        self.refresh()

    def preset(self, index):
        _, width, height = PRESETS[index]
        if height:
            self.kind = "Fit within"
            silent_value(self.w, width)
            silent_value(self.h, height)
            self.no_enlarge.setChecked(True)
        else:
            self.kind = "Percentage"
            self.percent.setValue(width)
        self.refresh()

    def edit(self, dimension):
        if self.kind not in EXACT:
            self.kind = dimension
        self.refresh()

    def toggle_link(self):
        self.kind = "Width" if self.kind in EXACT else "Exact size"
        self.refresh()

    def change_mode(self, index):
        self.kind = ("Width", "Percentage", "Pad")[index]
        self.refresh()

    def exact(self, mode):
        self.kind = mode
        self.refresh()

    def scale_changed(self, value):
        self.slider.setValue(value)
        self.refresh()

    def options(self):
        if not self.enabled.isChecked() or self.kind == "Original":
            return replace(self.base, resize="Original", width=1920, height=1080, percent=50, no_enlarge=True)
        # Browsing the batch must not change the stored rule (or invalidate completed results).
        width = self.base.width if self.kind in ("Height", "Percentage") else self.w.value()
        height = self.base.height if self.kind in ("Width", "Percentage") else self.h.value()
        return replace(self.base, resize=self.kind, width=width, height=height,
                       percent=self.percent.value(), no_enlarge=self.no_enlarge.isChecked())

    def refresh(self):
        kind = self.kind
        exact, percent = kind in EXACT, kind == "Percentage"
        with QSignalBlocker(self.mode):
            self.mode.setCurrentIndex(2 if exact else 1 if percent else 0)
        self.controls.setEnabled(self.enabled.isChecked())
        self.sizes.setVisible(not percent)
        self.no_enlarge.setVisible(not exact and not percent)
        self.percentage.setVisible(percent)
        self.methods.setVisible(exact)
        self.link.setChecked(not exact)
        self.link.glyph = "unlink" if exact else "link"
        self.link.setToolTip("Link width and height" if exact else "Unlink to set an exact size")
        self.link.setAccessibleName(self.link.toolTip())
        self.link.refresh()
        self.width_label.setText("Max width" if kind == "Fit within" else "Width")
        self.height_label.setText("Max height" if kind == "Fit within" else "Height")
        for key, button in self.buttons.items():
            button.setChecked(key == kind)
        for button, (_, w, h) in zip(self.presets, PRESETS):
            button.setChecked((kind == "Fit within" and (w, h) == (self.w.value(), self.h.value()))
                              or (percent and not h and self.percent.value() == w))
        size = self.canvas.original
        if kind == "Original":
            w, h = size or (1920, 1080)
            silent_value(self.w, w)
            silent_value(self.h, h)
        elif size and kind in ("Width", "Height"):
            w, h = size
            if kind == "Width":
                silent_value(self.h, round(self.w.value() * h / w))
            else:
                silent_value(self.w, round(self.h.value() * w / h))
        opts = self.options()
        self.canvas.options = opts
        self.canvas.update()
        self.note.setText({
            "Original": "Choose a preset or enter a width or height. The other side adjusts automatically.",
            "Fit within": "Each image fits inside these limits without cropping. Edit either side to resize by that side.",
            "Width": "Height adjusts automatically to keep each image’s proportions.",
            "Height": "Width adjusts automatically to keep each image’s proportions.",
            "Percentage": "100% keeps the original size. 50% halves both sides.",
            "Pad": "Fit keeps the whole image and adds space around it.",
            "Crop": "Crop fills the frame and trims the edges equally on opposite sides.",
            "Exact size": "Stretch forces both dimensions and may distort the image.",
        }[kind] if self.enabled.isChecked() else "Resizing is off. Images keep their original dimensions.")
        self.update_result(opts, size)

    def update_result(self, opts, size):
        self.apply.setEnabled(True)
        self.original.setText("—")
        self.result.setText("—")
        warning = ""
        if size:
            w, h = size
            tw, th = opts.dimensions(w, h)
            self.original.setText(f"{w} × {h} px")
            out = (tw, th)
            if opts.format == "ICO":
                side = min(256, max(out))
                out = side, side
            self.result.setText(f"{out[0]} × {out[1]} px")
            if opts.no_enlarge and (tw, th) != replace(opts, no_enlarge=False).dimensions(w, h):
                warning = "This image is smaller, so it will keep its size."
            elif (min if opts.resize == "Pad" else max)(tw / w, th / h) > 1:
                warning = "Enlarging can make the image look blurry."
            elif opts.resize in ("Width", "Height", "Fit within", "Percentage") and tw < w and th < h:
                warning = f"About {100 * (1 - tw / w):.0f}% smaller in each dimension."
        if size or opts.resize in EXACT:
            try:
                _check_size(*opts.dimensions(*(size or (1, 1))))
            except ValueError:
                warning = "Too many pixels. Choose a smaller size."
                self.apply.setEnabled(False)
        self.warning.setText(warning)
        self.warning.setVisible(bool(warning))
