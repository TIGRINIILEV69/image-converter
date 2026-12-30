"""Desktop batch workflow and application window."""
from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from PyQt6.QtCore import QSettings, QStandardPaths, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFrame, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QScrollArea, QStackedWidget, QWidget,
)

from .engine import Names, input_formats, output_formats
from .gallery import Comparison, DropArea, Gallery, GalleryModel, readable_size
from .jobs import Job, batch_convert, save_batch, scan
from .resize import ResizeDialog
from .settings import Settings
from .style import ASSETS, C, Button, icon, label, row, rule, stack, theme

APP_NAME = "Image Converter"


def location(kind):
    return QStandardPaths.writableLocation(getattr(QStandardPaths.StandardLocation, kind)) or str(Path.home())


class Window(QMainWindow):
    def __init__(self, store=None, cache=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(ASSETS / "converter.svg")))
        available = self.screen().availableGeometry()
        self.setMinimumSize(min(885, available.width()), min(585, available.height()))
        self.resize(min(1100, available.width()), min(733, available.height()))
        self.setAcceptDrops(True)
        self.store = store or QSettings()
        root = Path(cache or location("CacheLocation"))
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="batch-", dir=root)
        self.staging = Path(self.temp.name)
        self.dark = self.store.value("dark", True, type=bool)
        self.job = None
        self.options_used = None
        self.model = GalleryModel()
        self.last_saved = None
        self.closing = False
        self.gallery = Gallery(self.model)
        self.gallery.remove.connect(self.remove)
        self.gallery.save.connect(lambda idx: self.save("single", idx))
        self.gallery.inspect.connect(self.inspect)
        self.settings = Settings(self.store)
        self.settings.resize_button.clicked.connect(self.edit_resize)
        self.drop = DropArea(self.pick_files, self.pick_folder, self.help)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.drop)
        self.pages.addWidget(self.build_queue())
        central = QWidget()
        self.setCentralWidget(central)
        layout = stack(central)
        layout.addWidget(self.build_header())
        main = row(gap=22)
        main.setContentsMargins(26, 24, 26, 0)
        main.addWidget(self.pages, 1)
        main.addWidget(self.settings)
        layout.addLayout(main, 1)
        footer = row(gap=7)
        footer.setContentsMargins(29, 13, 29, 14)
        self.shield = label("")
        footer.addWidget(self.shield)
        footer.addWidget(label("Files stay on this device", "small"))
        footer.addStretch()
        self.footer_text = label("Originals are never overwritten", "small")
        footer.addWidget(self.footer_text)
        layout.addLayout(footer)
        self.build_actions()
        self.settings.changed.connect(self.refresh)
        self.set_theme()
        self.refresh()
        central.setFocus()
        for sequence, action in [("Ctrl+O", self.pick_files), ("Ctrl+Shift+O", self.pick_folder),
                                 ("Ctrl+V", self.paste), ("Ctrl+Return", self.start_conversion),
                                 ("Ctrl+S", lambda: self.save("zip")), ("F1", self.help)]:
            QShortcut(QKeySequence(sequence), self).activated.connect(action)

    def build_header(self):
        bar = QFrame()
        bar.setObjectName("bar")
        bar.setFixedHeight(75)
        header = row(bar, 9)
        header.setContentsMargins(26, 0, 24, 0)
        logo = label("")
        logo.setPixmap(self.windowIcon().pixmap(39, 39))
        header.addWidget(logo)
        header.addSpacing(1)
        header.addWidget(label(APP_NAME, "brand"))
        header.addStretch()
        self.presets = Button(" Presets  ▾", "preset", height=36)
        self.presets.setMenu(self.settings.menu)
        header.addWidget(self.presets)
        header.addSpacing(5)
        divider = QFrame()
        divider.setFixedSize(1, 21)
        divider.setObjectName("rule")
        header.addWidget(divider)
        self.toggle = Button("", "sun", "ghost", "Switch theme", self.toggle_theme)
        header.addWidget(self.toggle)
        header.addWidget(Button("", "help", "ghost", "Formats and shortcuts (F1)", self.help))
        return bar

    def build_queue(self):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = stack(panel)
        tools = row(gap=8)
        tools.setContentsMargins(20, 15, 14, 15)
        tools.addWidget(label("Images", "heading"))
        self.count = label("0", "value")
        tools.addWidget(self.count, 0, Qt.AlignmentFlag.AlignVCenter)
        tools.addStretch()
        self.add = Button(" Add images", "add", action=self.pick_files)
        self.folder = Button("", "folder", "ghost", "Add folder", self.pick_folder)
        self.empty = Button("", "clear", "ghost", "Clear all", self.clear)
        for button in (self.add, self.folder, self.empty):
            tools.addWidget(button)
        layout.addLayout(tools)
        layout.addWidget(rule())
        layout.addWidget(self.gallery, 1)
        layout.addWidget(rule())
        footer = stack(gap=9)
        footer.setContentsMargins(20, 14, 20, 14)
        info = row(gap=8)
        self.status = label("", "muted", True)
        info.addWidget(self.status, 1)
        self.open = Button("Open folder", "folder", "link", action=self.open_folder, height=32)
        info.addWidget(self.open)
        footer.addLayout(info)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        footer.addWidget(self.progress)
        layout.addLayout(footer)
        return panel

    def build_actions(self):
        buttons = self.settings.actions
        self.convert = Button(" Convert all", "convert", "primary", "Convert all (Ctrl+Enter)",
                              self.start_conversion, 48)
        self.again = Button(" Convert again", "convert", action=self.start_conversion, height=40)
        self.zip = Button(" Download all (.zip)", "save", "primary", "Save all as a ZIP (Ctrl+S)",
                          lambda: self.save("zip"), 48)
        self.save_folder = Button(" Save to folder", "folder", action=lambda: self.save("folder"), height=41)
        self.pause = Button(" Pause", "pause", action=self.pause_job, height=41)
        self.cancel = Button(" Cancel", "close", action=self.cancel_job, height=41)
        for button in (self.again, self.convert, self.zip, self.save_folder, self.pause, self.cancel):
            buttons.addWidget(button)

    def toggle_theme(self):
        self.dark = not self.dark
        self.store.setValue("dark", self.dark)
        self.set_theme()

    def set_theme(self):
        self.toggle.glyph = "sun" if self.dark else "moon"
        self.toggle.setToolTip("Use light theme" if self.dark else "Use dark theme")
        theme(self.dark)
        self.settings.refresh()
        self.shield.setPixmap(icon("shield", C["dim"]).pixmap(16, 16))
        self.gallery.viewport().update()
        self.drop.update()

    def refresh(self):
        model = self.model
        count = len(model.items)
        busy = self.job is not None
        ready = bool(model.converted)
        self.pages.setCurrentIndex(int(bool(count) or busy))
        self.count.setText(f"{count:,}")
        for widget in (self.add, self.folder, self.empty, self.presets, self.settings.scroll, self.settings.reset):
            widget.setEnabled(not busy)
        self.convert.setVisible(not ready and not busy)
        self.convert.setEnabled(bool(count))
        self.again.setVisible(ready and not busy)
        self.zip.setVisible(ready and not busy)
        self.save_folder.setVisible(ready and not busy)
        self.cancel.setVisible(busy)
        self.pause.setVisible(busy and self.job.function == batch_convert)
        self.progress.setVisible(busy)
        self.open.setVisible(not busy and self.last_saved is not None)
        if busy:
            return
        same = self.settings.options() == self.options_used
        pending = count - model.converted
        self.again.setText(" Convert remaining" if same and pending else " Convert again")
        self.convert.setText(" Convert all" if not model.failed else " Retry conversion")
        if self.last_saved:
            self.status.setText(f"Saved to {self.last_saved.name or self.last_saved}")
            self.status.setToolTip(str(self.last_saved))
        elif ready or model.failed:
            message = f"{model.converted:,} of {count:,} converted  ·  {readable_size(model.output_size)}"
            if model.failed:
                message += f"  ·  {model.failed} failed"
            self.status.setText(message)
            self.status.setToolTip("Click an image to compare or view an error.")
        else:
            self.status.setText(f"{readable_size(model.total)} total  ·  Click an image to preview")
            self.status.setToolTip("")
        self.footer_text.setText("Changes apply on the next conversion" if ready and not same
                                 else "Originals are never overwritten")

    def pick_files(self):
        if self.job:
            return
        pattern = " ".join(f"*.{ext}" for ext in sorted(input_formats()))
        names, _ = QFileDialog.getOpenFileNames(self, "Add images",
            self.store.value("input", location("PicturesLocation")), f"Images and documents ({pattern});;All files (*)")
        if names:
            self.store.setValue("input", str(Path(names[0]).parent))
            self.add_paths([Path(n) for n in names])

    def pick_folder(self):
        if self.job:
            return
        folder = QFileDialog.getExistingDirectory(self, "Add folder and subfolders",
                                                  self.store.value("input", location("PicturesLocation")))
        if folder:
            self.store.setValue("input", folder)
            self.add_paths([Path(folder)])

    def add_paths(self, paths):
        if not paths or self.job:
            return
        self.before_scan = len(self.model.items)
        self.last_saved = None
        self.run(Job(scan, paths), "Adding images…")

    def paste(self):
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit):
            focused.paste()
            return
        if not self.job:
            self.import_data(QApplication.clipboard().mimeData())

    def import_data(self, data):
        paths = [Path(url.toLocalFile()) for url in data.urls() if url.isLocalFile()] if data else []
        if paths:
            self.add_paths(paths)
        elif data and data.hasImage():
            path = self.staging / f"Clipboard-{uuid4().hex[:8]}.png"
            image = data.imageData()
            if image is not None and image.save(str(path), "PNG"):
                self.add_paths([path])
            else:
                self.alert("Could not read the clipboard image.")
        else:
            self.alert("Copy an image or local files first.")

    def dragEnterEvent(self, event):
        data = event.mimeData()
        if not self.job and (data.hasImage() or any(url.isLocalFile() for url in data.urls())):
            event.acceptProposedAction()
            self.drop.active = True
            self.drop.update()

    def dragLeaveEvent(self, event):
        self.drop.active = False
        self.drop.update()

    def dropEvent(self, event):
        self.drop.active = False
        self.drop.update()
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        self.import_data(event.mimeData())

    def confirm_discard(self, items):
        if not any(item.result and not item.saved for item in items):
            return True
        answer = QMessageBox.question(self, "Unsaved images",
            "Discard the unsaved conversions? Your original files will stay unchanged.",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        return answer == QMessageBox.StandardButton.Discard

    def remove_files(self, entry, source=True):
        if entry.result:
            entry.result.path.unlink(missing_ok=True)
        if source and entry.source.path.parent == self.staging:
            entry.source.path.unlink(missing_ok=True)

    def remove(self, idx):
        if self.job:
            return
        entry = self.model.items[idx]
        if self.confirm_discard([entry]):
            self.remove_files(entry)
            self.model.remove(idx)
            self.last_saved = None
            self.refresh()

    def clear(self):
        if not self.job and self.confirm_discard(self.model.items):
            for entry in self.model.items:
                self.remove_files(entry)
            self.model.clear()
            self.last_saved = None
            self.refresh()

    def inspect(self, idx):
        if not self.job:
            dialog = Comparison(self.model.items[idx], self.model.pool, self)
            dialog.exec()
            dialog.deleteLater()

    def edit_resize(self):
        dialog = ResizeDialog(self.settings.options(), self.model, self.gallery.currentIndex().row(), self)
        if dialog.exec():
            self.settings.set_resize(dialog.options())
            self.store.setValue("options", json.dumps(asdict(self.settings.options())))
            if dialog.select.currentIndex() >= 0:
                self.gallery.setCurrentIndex(self.model.index(dialog.select.currentIndex()))
        dialog.deleteLater()

    def start_conversion(self):
        if self.job or not self.model.items:
            return
        options = self.settings.options()
        items = self.model.items
        reuse = options == self.options_used and self.model.converted < len(items)
        if not reuse and not self.confirm_discard(items):
            return
        self.options_used = options
        self.store.setValue("options", json.dumps(asdict(options)))
        self.last_saved = None
        names = Names()
        todo = []
        self.model.failed = 0
        if not reuse:
            self.model.converted = self.model.output_size = 0
        for idx, entry in enumerate(items):
            if reuse and entry.result:
                names.used.add(str(entry.result.relative).casefold())
                continue
            self.remove_files(entry, source=False)
            entry.result, entry.error, entry.percent, entry.saved = None, "", 0, False
            todo.append((idx, entry.source))
        self.gallery.viewport().update()
        self.run(Job(batch_convert, todo, options, self.staging, names), "Converting…")

    def save(self, mode, idx=None):
        if self.job or not self.model.converted:
            return
        base = Path(self.store.value("output", location("DownloadLocation")))
        if mode == "folder":
            name = QFileDialog.getExistingDirectory(self, "Save all converted images", str(base))
        else:
            if mode == "zip":
                filename, pattern = "Converted images.zip", "ZIP archive (*.zip)"
            else:
                filename = self.model.items[idx].result.relative.name
                pattern = f"Image (*{Path(filename).suffix})"
            name, _ = QFileDialog.getSaveFileName(self, "Save converted images", str(base / filename),
                                                   pattern, options=QFileDialog.Option.DontConfirmOverwrite)
            if name and not name.lower().endswith(Path(filename).suffix.lower()):
                name += Path(filename).suffix
        if name:
            self.start_save(mode, Path(name), idx)

    def start_save(self, mode, path, idx=None):
        self.saving = [self.model.items[idx]] if mode == "single" else [
            entry for entry in self.model.items if entry.result]
        self.store.setValue("output", str(path if mode == "folder" else path.parent))
        self.run(Job(save_batch, [e.result for e in self.saving], path, mode), "Saving…")

    def open_folder(self):
        path = self.last_saved
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if path.is_dir() else path.parent)))

    def run(self, job, message):
        self.job = job
        job.update.connect(self.job_update)
        job.finished.connect(self.finished)
        self.progress.setRange(0, 0 if job.function == scan else 100)
        self.progress.setValue(0)
        self.status.setText(message)
        self.status.setToolTip("")
        self.cancel.setEnabled(True)
        self.pause.setEnabled(True)
        self.pause.setText(" Pause")
        self.pause.glyph = "pause"
        self.pause.refresh()
        self.refresh()
        job.start()

    def job_update(self, payload):
        if self.job.function == scan:
            self.model.add(payload)
            self.count.setText(f"{len(self.model.items):,}")
        elif self.job.function == batch_convert:
            idx, percent, result, error = payload
            self.model.update_item(idx, percent, result, error)
            done = self.model.converted + self.model.failed
            total = len(self.model.items)
            self.progress.setValue(int((100*done + percent % 100) / total))
            if self.job.resume.is_set() and not self.job.cancelled:
                self.status.setText(f"Converting  ·  {done:,} of {total:,} complete")
        else:
            self.progress.setValue(payload)
            if not self.job.cancelled:
                self.status.setText(f"Saving  ·  {payload}%")

    def pause_job(self):
        if not self.job:
            return
        paused = self.job.resume.is_set()
        if paused:
            self.job.resume.clear()
        else:
            self.job.resume.set()
        self.pause.setText(" Resume" if paused else " Pause")
        self.pause.glyph = "play" if paused else "pause"
        self.pause.refresh()
        self.status.setText("Paused" if paused else "Converting…")

    def cancel_job(self):
        if self.job:
            self.job.cancel()
            self.cancel.setEnabled(False)
            self.pause.setEnabled(False)
            self.status.setText("Cancelling…")

    def finished(self):
        job = self.job
        self.job = None
        message = job.error
        if job.function == batch_convert:
            for entry in self.model.items:
                if entry.percent != 100:
                    entry.percent = 0
        elif job.function == scan and not job.cancelled and not message:
            if job.outcome:
                message = f"Skipped {len(job.outcome)} item(s).\n" + "\n".join(job.outcome[:5])
            elif self.before_scan == len(self.model.items):
                message = "No new supported images found. Files already in the list are skipped."
        elif job.function == save_batch:
            if job.outcome:
                self.last_saved = job.outcome
                for entry in self.saving:
                    entry.saved = True
            self.saving = []
        self.gallery.viewport().update()
        self.refresh()
        job.deleteLater()
        if self.closing:
            self.closing = False
            self.close()
        elif message:
            self.alert(message)

    def alert(self, message):
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(message)
        box.exec()
        box.deleteLater()

    def help(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Formats and shortcuts")
        dialog.resize(560, 610)
        outer = stack(dialog, 12, 24)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        layout = stack(body, 12)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        for heading, text in [
            ("Open", "  ·  ".join(sorted(ext.upper() for ext in input_formats()))),
            ("Convert to", "  ·  ".join(output_formats())),
            ("Batch conversion", "Drop files or folders, choose a format and click Convert all. "
             "Click a row to compare images. Download all saves a ZIP of successful results. "
             "Save to folder writes separate files. Duplicate names are numbered."),
            ("Resize", "Choose a preset or enter one side in pixels. Use By percentage to scale each "
             "image. Exact size lets you fit, crop or stretch. Select a filename to preview another "
             "image. Apply sets the rule for the entire batch."),
            ("Pages and animations", "PDF and TIFF pages become separate images. GIF, PNG and WebP "
             "can keep animation. Other formats use the first frame."),
            ("Keyboard shortcuts", "Ctrl+O   Add images       Ctrl+Shift+O   Add folder\n"
             "Ctrl+V   Paste                  Ctrl+Enter   Convert all\nCtrl+S   Download all as ZIP")]:
            layout.addWidget(label(heading, "fieldTitle"))
            layout.addWidget(label(text, "muted", True))
        layout.addStretch()
        outer.addWidget(Button("Close", action=dialog.accept), 0, Qt.AlignmentFlag.AlignRight)
        dialog.exec()
        dialog.deleteLater()

    def closeEvent(self, event):
        if self.job:
            # The worker may finish while the confirmation runs its own event loop.
            answer = QMessageBox.question(self, APP_NAME, "Cancel the current operation and close?",
                                          defaultButton=QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            if self.job:
                event.ignore()
                self.closing = True
                self.cancel_job()
                return
        if not self.confirm_discard(self.model.items):
            event.ignore()
            return
        self.model.pool.clear()
        self.model.pool.waitForDone()
        self.temp.cleanup()
        self.store.sync()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("ImageConverter")
    app.setDesktopFileName("image-converter")
    app.setStyle("Fusion")
    window = Window()
    window.show()
    if len(sys.argv) > 1:
        paths = [Path(arg) for arg in sys.argv[1:]]
        QTimer.singleShot(0, lambda: window.add_paths(paths))
    return app.exec()
