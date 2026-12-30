"""Empty drop target, virtualized batch list, and asynchronous image previews."""
from __future__ import annotations

from collections import Counter, OrderedDict
from dataclasses import dataclass

from PyQt6.QtCore import QAbstractListModel, QModelIndex, QObject, QRect, QRectF, QSize, Qt, QThreadPool, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPen, QPixmap, QRadialGradient
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QAbstractItemView, QDialog, QListView, QStyle, QStyledItemDelegate, QWidget,
)

from .engine import Result, Source, input_formats, preview
from .style import ASSETS, C, Button, font, icon, label, row, stack

CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


def readable_size(size):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


class DropArea(QWidget):
    def __init__(self, add, folder, help_action):
        super().__init__()
        self.art = QSvgRenderer(str(ASSETS / "drop.svg"))
        layout = stack(self)
        layout.addStretch(5)
        self.picture = QWidget()
        self.picture.setFixedSize(282, 157)
        layout.addWidget(self.picture, 0, CENTER)
        layout.addSpacing(15)
        layout.addWidget(label("Drop images or folders here", "title"), 0, CENTER)
        layout.addSpacing(8)
        layout.addWidget(label("Choose files from your computer or paste with Ctrl + V", "muted"), 0, CENTER)
        layout.addSpacing(25)
        buttons = row(gap=12)
        buttons.addStretch()
        buttons.addWidget(Button(" Add images", "add", "primary", "Add images (Ctrl+O)", add, 45))
        buttons.addWidget(Button(" Add folder", "folder", tip="Include subfolders (Ctrl+Shift+O)",
                               action=folder, height=45))
        buttons.addStretch()
        layout.addLayout(buttons)
        layout.addStretch(4)
        formats = row()
        formats.addStretch()
        supported = input_formats()
        examples = [fmt for fmt in ("JPG", "PNG", "WebP", "HEIC", "AVIF") if fmt.lower() in supported]
        formats.addWidget(label(", ".join(examples), "small"))
        formats.addWidget(Button("and more", kind="link", action=help_action, height=30))
        formats.addStretch()
        layout.addLayout(formats)
        layout.addSpacing(20)
        self.active = False

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        pen = QPen(QColor(C["accent"] if self.active else C["dash"]), 1.5)
        pen.setDashPattern([5, 5])
        p.setPen(pen)
        p.setBrush(QColor(C["soft"] if self.active else C["card"]))
        p.drawRoundedRect(r, 18, 18)
        p.setPen(Qt.PenStyle.NoPen)
        center = self.picture.geometry().center()
        glow = QRadialGradient(center.x(), center.y(), 228)
        glow.setColorAt(0, QColor(255, 133, 71, 29))
        glow.setColorAt(1, QColor(255, 133, 71, 0))
        p.setBrush(glow)
        p.drawEllipse(center, 226, 226)
        for x in range(-16, 17):
            for y in range(-9, 10):
                alpha = int(60 * (1 - (x / 16)**2 - (y / 9)**2))
                if alpha > 0:
                    dot = QColor(C["sub"])
                    dot.setAlpha(alpha)
                    p.setBrush(dot)
                    p.drawEllipse(center.x() + x*15, center.y() + y*14, 2, 2)
        self.art.render(p, QRectF(self.picture.geometry()))


@dataclass
class Entry:
    source: Source
    result: Result | None = None
    error: str = ""
    percent: int = 0
    saved: bool = False


class GalleryModel(QAbstractListModel):
    loaded = pyqtSignal(object, QImage)

    def __init__(self):
        super().__init__()
        self.items: list[Entry] = []
        self.keys = set()
        self.page_counts = Counter()
        self.thumbnails = OrderedDict()
        self.loading = set()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.loaded.connect(self.receive)
        self.total = 0
        self.converted = 0
        self.output_size = 0
        self.failed = 0

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role):
        if not index.isValid():
            return None
        entry = self.items[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return entry.source.title
        if role == Qt.ItemDataRole.ToolTipRole:
            if entry.error:
                return entry.error
            if entry.result:
                return f"{entry.result.relative}  ·  {entry.result.width} × {entry.result.height} px\nClick to compare"
            return f"{entry.source.path}\nClick to preview"

    def add(self, sources):
        entries = []
        for source in sources:
            key = source.path, source.page
            if key not in self.keys:
                self.keys.add(key)
                entries.append(Entry(source))
                self.page_counts[source.path] += 1
                if self.page_counts[source.path] == 1:
                    self.total += source.size
        count = len(self.items)
        if entries:
            self.beginInsertRows(QModelIndex(), count, count + len(entries) - 1)
            self.items.extend(entries)
            self.endInsertRows()

    def clear(self):
        self.beginResetModel()
        self.items.clear()
        self.keys.clear()
        self.page_counts.clear()
        self.thumbnails.clear()
        self.total = self.converted = self.failed = self.output_size = 0
        self.endResetModel()

    def remove(self, index):
        self.beginRemoveRows(QModelIndex(), index, index)
        entry = self.items.pop(index)
        self.keys.discard((entry.source.path, entry.source.page))
        self.thumbnails.pop(entry.source, None)
        self.page_counts[entry.source.path] -= 1
        if not self.page_counts[entry.source.path]:
            del self.page_counts[entry.source.path]
            self.total -= entry.source.size
        if entry.result:
            self.converted -= 1
            self.output_size -= entry.result.size
        if entry.error:
            self.failed -= 1
        self.endRemoveRows()

    def update_item(self, index, percent, result, error):
        entry = self.items[index]
        entry.percent = percent
        entry.error = error
        entry.result = result
        if result:
            self.converted += 1
            self.output_size += result.size
        if error:
            self.failed += 1
        i = self.index(index)
        self.dataChanged.emit(i, i)

    def thumbnail(self, source):
        if source in self.thumbnails:
            self.thumbnails.move_to_end(source)
            return self.thumbnails[source]
        if source not in self.loading and len(self.loading) < 24:
            self.loading.add(source)

            def load():
                try:
                    image = preview(source.path, source.page, 108)
                except Exception:
                    image = QImage()
                self.loaded.emit(source, image)
            self.pool.start(load)
        return None

    def receive(self, source, image):
        self.loading.discard(source)
        if (source.path, source.page) in self.keys:
            self.thumbnails[source] = QPixmap.fromImage(image)
            if len(self.thumbnails) > 160:
                self.thumbnails.popitem(last=False)


class ItemPainter(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(300, 78)

    def paint(self, p, option, index):
        model = index.model()
        entry = model.items[index.row()]
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = option.rect
        p.translate(area.topLeft())
        w = area.width()
        if option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected):
            p.fillRect(0, 0, w, 78, QColor(C["field"]))
        p.setPen(QColor(C["line"]))
        p.drawLine(18, 77, w - 18, 77)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(C["bg"]))
        p.drawRoundedRect(18, 13, 52, 52, 7, 7)
        pix = model.thumbnail(entry.source)
        if pix and not pix.isNull():
            size = pix.size().scaled(50, 50, Qt.AspectRatioMode.KeepAspectRatio)
            p.drawPixmap(QRect(44-size.width()//2, 39-size.height()//2, size.width(), size.height()), pix)
        else:
            icon("image", C["dim"]).paint(p, 32, 27, 24, 24)
        if entry.error:
            status, color = "Failed", "red"
            meta = entry.error
        elif entry.result:
            status, color = ("Saved" if entry.saved else "Converted"), "green"
            meta = f"{entry.result.relative.name}  ·  {readable_size(entry.result.size)}"
            if entry.result.note:
                meta += f"  ·  {entry.result.note}"
            icon("save", C["text"]).paint(p, w - 82, 29, 20, 20)
        else:
            status, color = (f"{entry.percent}%", "accent") if entry.percent else ("Ready", "sub")
            meta = f"{entry.source.path.suffix[1:].upper()}  ·  {readable_size(entry.source.size)}"
        p.setFont(font(14, 600))
        p.setPen(QColor(C[color]))
        space = 97 if entry.result else 58
        p.drawText(QRect(w - space - 95, 13, 95, 52), RIGHT, status)
        available = max(60, w - space - 188)
        p.setFont(font(15, 600))
        p.setPen(QColor(C["text"]))
        name = QFontMetrics(p.font()).elidedText(entry.source.title, Qt.TextElideMode.ElideMiddle, available)
        p.drawText(QRect(85, 15, available, 24), LEFT, name)
        p.setFont(font(13, 400))
        p.setPen(QColor(C["sub"]))
        meta = QFontMetrics(p.font()).elidedText(meta, Qt.TextElideMode.ElideRight, available)
        p.drawText(QRect(85, 39, available, 22), LEFT, meta)
        icon("close", C["dim"]).paint(p, w - 41, 30, 18, 18)
        p.restore()


class Gallery(QListView):
    remove = pyqtSignal(int)
    save = pyqtSignal(int)
    inspect = pyqtSignal(int)

    def __init__(self, model):
        super().__init__()
        self.setModel(model)
        self.setUniformItemSizes(True)
        self.setItemDelegate(ItemPainter(self))
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAccessibleName("Image queue")
        model.loaded.connect(lambda *_: self.viewport().update())

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        index = self.indexAt(event.pos())
        if not index.isValid():
            return
        item = index.row()
        x = self.viewport().width() - event.pos().x()
        if x <= 52:
            self.remove.emit(item)
        elif x <= 93 and self.model().items[item].result:
            self.save.emit(item)
        else:
            self.inspect.emit(item)

    def keyPressEvent(self, event):
        idx = self.currentIndex().row()
        if idx >= 0:
            if event.key() == Qt.Key.Key_Delete:
                self.remove.emit(idx)
                return
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Space):
                self.inspect.emit(idx)
                return
        super().keyPressEvent(event)


class PreviewSignals(QObject):
    ready = pyqtSignal(int, QImage, str)


class Comparison(QDialog):
    def __init__(self, entry, pool, parent):
        super().__init__(parent)
        self.setWindowTitle(entry.source.title)
        self.resize(930 if entry.result else 570, 525)
        layout = stack(self, 15, 22)
        columns = row(gap=14)
        layout.addLayout(columns, 1)
        self.cells = []
        signals = PreviewSignals()
        signals.ready.connect(self.display)
        sources = [("Original", entry.source.path, entry.source.page, entry.source.size)]
        if entry.result:
            sources.append(("Converted", entry.result.path, 0, entry.result.size))
        for i, (title, path, page, size) in enumerate(sources):
            column = stack(gap=12)
            column.addWidget(label(f"{title}  ·  {path.suffix[1:].upper()}  ·  {readable_size(size)}", "fieldTitle"))
            image = label("Loading…", "muted", True)
            image.setAlignment(CENTER)
            image.setMinimumSize(250, 220)
            self.cells.append(image)
            column.addWidget(image, 1)
            columns.addLayout(column, 1)

            def load(idx=i, fn=path, n=page):
                try:
                    signals.ready.emit(idx, preview(fn, n, 1400), "")
                except Exception as exc:
                    signals.ready.emit(idx, QImage(), str(exc))
            pool.start(load)
        if entry.result:
            info = entry.result
            layout.addWidget(label(f"{info.relative}  ·  {info.width} × {info.height} px", "muted", True))
        if entry.error:
            layout.addWidget(label(entry.error, "muted", True))
        layout.addWidget(Button("Close", action=self.accept), 0, Qt.AlignmentFlag.AlignRight)

    def display(self, idx, image, message):
        cell = self.cells[idx]
        if message:
            cell.setText(message)
        else:
            pix = QPixmap.fromImage(image).scaled(cell.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation)
            cell.setPixmap(pix)
