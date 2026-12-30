"""Integration tests with real codecs, temporary files and offscreen Qt widgets."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from PyQt6.QtCore import QMimeData, QSettings, QTimer, QUrl
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

from converter.engine import Names, Options, Source, convert, discover, input_formats, output_formats, preview
from converter.export import export
from converter.jobs import Cancelled
from converter.resize import ResizeDialog
from converter.settings import Settings
from converter.style import ASSETS
from converter.window import Window

APP = QApplication.instance() or QApplication([])
APP.setStyle("Fusion")


class TemporaryCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.src = self.root / "source"
        self.src.mkdir()
        self.web = self.src / "Test.webp"
        Image.new("RGBA", (40, 20), (10, 20, 30, 0)).save(self.web, lossless=True)

    def inputs(self, path):
        return list(discover([path], self.fail))

    def convert_file(self, source, options):
        name = Names().next(source, options, 1)
        return convert(source, self.root / name.name, name, options)


class CodecTests(TemporaryCase):
    def test_all_output_formats_decode(self):
        source, = self.inputs(self.web)
        for fmt in output_formats():
            with self.subTest(format=fmt):
                result = self.convert_file(source, Options(fmt))
                self.assertGreater(result.size, 0)
                if fmt == "PDF" and "pdf" not in input_formats():
                    self.assertTrue(result.path.read_bytes().startswith(b"%PDF-"))
                else:
                    self.assertFalse(preview(result.path, 0, 60).isNull())
                self.assertEqual(result.width, 40)
                self.assertEqual(result.height, 40 if fmt == "ICO" else 20)

    def test_extended_formats_round_trip(self):
        source, = self.inputs(self.web)
        for fmt in ("HEIC", "JXL", "AVIF", "PDF"):
            if fmt not in output_formats() or fmt.lower() not in input_formats():
                continue
            with self.subTest(format=fmt):
                exported = self.convert_file(source, Options(fmt))
                again, = self.inputs(exported.path)
                result = self.convert_file(again, Options("PNG", resize="Width", width=18, rename=fmt))
                with Image.open(result.path) as output:
                    self.assertEqual(output.size, (18, 9))

    def test_portable_names_and_unicode(self):
        names = Names()
        one = Source(Path("COM1.png"), Path("aux/COM1.png"), 1)
        two = Source(Path("com1.webp"), Path("aux/com1.webp"), 1)
        self.assertEqual(names.next(one, Options(), 1), Path("_aux/_COM1.jpg"))
        self.assertEqual(names.next(two, Options(), 2), Path("_aux/_com1 (2).jpg"))
        path = self.src / "Žiema 雪.PNG"
        Image.new("RGB", (4, 6), "red").save(path)
        source, = self.inputs(path)
        result = self.convert_file(source, Options())
        with ZipFile(export([result], self.root / "snow.zip", "zip")) as archive:
            self.assertEqual(archive.namelist(), ["Žiema 雪.jpg"])

    def test_oversized_svg_resize_leaves_no_partial_file(self):
        path = self.src / "drawing.svg"
        path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50"/>')
        source, = self.inputs(path)
        with self.assertRaisesRegex(ValueError, "dimensions"):
            self.convert_file(source, Options("PNG", resize="Exact size", width=50000, height=50000))
        self.assertFalse((self.root / "drawing.png").exists())

    def test_webp_to_jpg_resize_and_transparency(self):
        source, = self.inputs(self.web)
        result = self.convert_file(source, Options(resize="Width", width=16, background="#00ff00"))
        with Image.open(result.path) as output:
            self.assertEqual(output.format, "JPEG")
            self.assertEqual(output.size, (16, 8))
            self.assertGreater(output.getpixel((4, 4))[1], 247)
        png = self.convert_file(source, Options("PNG"))
        with Image.open(png.path) as output:
            self.assertEqual(output.getpixel((0, 0))[3], 0)

    def test_exact_resize_pixels(self):
        path = self.src / "bands.png"
        bands = Image.new("RGB", (120, 60), "red")
        bands.paste("blue", (30, 0, 90, 60))
        bands.save(path)
        source, = self.inputs(path)
        for mode in ("Pad", "Crop", "Exact size"):
            with self.subTest(mode=mode):
                result = self.convert_file(source, Options("PNG", resize=mode, width=60, height=60, rename=mode))
                with Image.open(result.path) as output:
                    self.assertEqual(output.size, (60, 60))
                    pixels = output.convert("RGBA")
                    self.assertEqual(pixels.getpixel((30, 30)), (0, 0, 255, 255))
                    if mode == "Pad":
                        self.assertEqual(pixels.getpixel((30, 4))[3], 0)
                    elif mode == "Crop":
                        self.assertEqual(pixels.getpixel((5, 30)), (0, 0, 255, 255))
                    else:
                        self.assertEqual(pixels.getpixel((5, 30)), (255, 0, 0, 255))
        result = self.convert_file(source, Options("BMP", resize="Pad", width=60, height=60, background="#00ff00"))
        with Image.open(result.path) as output:
            self.assertEqual(output.getpixel((0, 0)), (0, 255, 0))

    def test_vector_and_pdf_exact_resize(self):
        svg = self.src / "vector.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50">'
                       '<rect width="100" height="50" fill="red"/>'
                       '<rect x="25" width="50" height="50" fill="blue"/></svg>')
        paths = [svg]
        if "pdf" in input_formats():
            pdf = self.src / "document.pdf"
            image = Image.new("RGB", (100, 50), "red")
            image.paste("blue", (25, 0, 75, 50))
            image.save(pdf)
            paths.append(pdf)
        for path in paths:
            source, = self.inputs(path)
            for mode in ("Crop", "Pad"):
                with self.subTest(file=path.name, mode=mode):
                    opts = Options("PNG", resize=mode, width=80, height=80, rename=path.stem + mode)
                    result = self.convert_file(source, opts)
                    with Image.open(result.path) as output:
                        self.assertEqual(output.size, (80, 80))
                        if mode == "Crop":
                            self.assertGreater(output.getpixel((8, 40))[2], 220)
                        else:
                            self.assertEqual(output.getpixel((40, 4))[3], 0)

    def test_auto_orient_and_remove_exif(self):
        path = self.src / "rotated.jpg"
        tags = Image.Exif()
        tags[274], tags[315] = 6, "Example"
        Image.new("RGB", (37, 18), "purple").save(path, exif=tags)
        source, = self.inputs(path)
        result = self.convert_file(source, Options("PNG"))
        with Image.open(result.path) as output:
            self.assertEqual(output.size, (18, 37))
            self.assertNotIn(315, output.getexif())
        result = self.convert_file(source, Options("JPG", strip=False))
        with Image.open(result.path) as output:
            self.assertEqual(output.getexif().get(315), "Example")
            self.assertNotIn(274, output.getexif())

    def test_multiple_pages(self):
        for fmt in ["pdf", "tiff"]:
            if fmt not in input_formats():
                continue
            path = self.src / f"pages-{fmt}.{fmt}"
            second = Image.new("RGB", (40, 20), "blue")
            Image.new("RGB", (40, 20), "red").save(path, save_all=True, append_images=[second])
            pages = self.inputs(path)
            self.assertEqual(len(pages), 2)
            result = self.convert_file(pages[1], Options("PNG"))
            self.assertIn("page-002", result.relative.name)
            with Image.open(result.path) as output:
                self.assertGreater(output.getpixel((5, 5))[2], 247)

    def test_animation_and_static_output(self):
        path = self.src / "frames.gif"
        second = Image.new("RGB", (40, 20), "blue")
        Image.new("RGB", (40, 20), "red").save(path, save_all=True, append_images=[second],
                                             duration=[100, 120], loop=0)
        source, = self.inputs(path)
        for fmt in ["WebP", "GIF", "PNG"]:
            result = self.convert_file(source, Options(fmt))
            with Image.open(result.path) as output:
                self.assertEqual(output.n_frames, 2)
                output.seek(1)
                self.assertGreater(output.convert("RGB").getpixel((5, 5))[2], 240)
        self.assertEqual(self.convert_file(source, Options("JPG")).note, "First frame")

    def test_renaming_and_flattening(self):
        source = Source(self.web, Path("photo/trip/test.webp"), 100)
        names = Names()
        self.assertEqual(names.next(source, Options(), 1), Path("photo/trip/Test.jpg"))
        self.assertEqual(names.next(source, Options(), 2), Path("photo/trip/Test (2).jpg"))
        self.assertEqual(names.next(source, Options(folders=False, rename="Beach"), 12),
                         Path("Beach-0012.jpg"))
        self.assertEqual(names.next(source, Options(rename="../../x"), 3).parent, Path("photo/trip"))

    def test_cancelled_archive_cleanup_and_existing_files(self):
        source, = self.inputs(self.web)
        result = self.convert_file(source, Options())
        destination = self.root / "Images.zip"
        destination.write_bytes(b"untouched")

        def stop(*args):
            raise Cancelled

        with self.assertRaises(Cancelled):
            export([result], destination, "zip", stop)
        self.assertEqual(list(self.root.glob("*.zip")), [destination])
        created = export([result], destination, "zip")
        self.assertEqual(created.name, "Images (2).zip")
        self.assertEqual(destination.read_bytes(), b"untouched")
        self.assertEqual(export([result], result.path, "single").name, "Test (2).jpg")


class SetupTests(TemporaryCase):
    def test_packaged_artwork(self):
        for name in ("converter", "drop", "check-dark", "check-light"):
            self.assertTrue((ASSETS / f"{name}.svg").is_file(), name)

    def test_preferences_recover_from_invalid_or_obsolete_data(self):
        store = QSettings(str(self.root / "bad.ini"), QSettings.Format.IniFormat)
        store.setValue("presets", "{broken")
        store.setValue("options", json.dumps({"quality": 10**30, "background": "invalid",
                                              "width": None, "old_field": 2, "format": "PNG"}))
        settings = Settings(store)
        self.assertEqual(settings.options(), Options("PNG"))
        self.assertEqual(settings.presets, {})
        settings.apply(Options("Unavailable", resize="old mode"))
        self.assertEqual(settings.options(), Options())
        settings.deleteLater()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux desktop shortcuts")
    def test_linux_install_update_and_conflict(self):
        home = self.root / "test home"
        data = home / ".local/share"
        (home / "Desktop").mkdir(parents=True)
        env = dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(data), XDG_CONFIG_HOME=str(home / ".config"))
        script = Path(__file__).resolve().parents[1] / "install.py"
        command = [sys.executable, str(script), "--desktop"]
        for _ in range(2):
            subprocess.run(command, env=env, cwd=home, capture_output=True, check=True)
        executable = home / ".local/bin/image-converter"
        self.assertIn(sys.executable, executable.read_text())
        self.assertTrue((data / "image-converter/assets/drop.svg").is_file())
        shortcut = data / "applications/image-converter.desktop"
        self.assertEqual(shortcut.read_bytes(), (home / "Desktop/Image Converter.desktop").read_bytes())
        shortcut.write_text("unrelated")
        self.assertNotEqual(subprocess.run(command, env=env, cwd=home, capture_output=True).returncode, 0)
        self.assertEqual(shortcut.read_text(), "unrelated")


class DesktopTests(TemporaryCase):
    def setUp(self):
        super().setUp()
        self.store = QSettings(str(self.root / "preferences.ini"), QSettings.Format.IniFormat)
        self.window = Window(self.store, self.root)
        self.window.confirm_discard = lambda entries: True
        self.alerts = []
        self.window.alert = self.alerts.append
        self.window.show()
        self.addCleanup(self.close)

    def wait(self):
        end = time.monotonic() + 15
        while self.window.job and time.monotonic() < end:
            QTest.qWait(8)
        self.assertIsNone(self.window.job)
        self.assertEqual(self.alerts, [])

    def close(self):
        if self.window.job:
            self.window.cancel_job()
            self.wait()
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()

    def editor(self, selected=0):
        win = self.window
        dialog = ResizeDialog(win.settings.options(), win.model, selected, win)
        dialog.show()
        self.addCleanup(dialog.close)
        self.wait_preview(dialog)
        return dialog

    def wait_preview(self, dialog):
        self.assertTrue(self.window.model.pool.waitForDone(5000))
        APP.processEvents()
        if self.window.model.items:
            self.assertFalse(dialog.canvas.image.isNull())

    def test_linked_dimensions_per_image_and_orientation(self):
        portrait = self.src / "photo.jpg"
        tags = Image.Exif()
        tags[274] = 6
        Image.new("RGB", (60, 20), "red").save(portrait, exif=tags)
        win = self.window
        win.add_paths([self.web, portrait])
        self.wait()
        d = self.editor()
        d.w.setValue(12)
        self.assertEqual(d.h.value(), 6)
        rule = d.options()
        d.select.setCurrentIndex(1)
        self.wait_preview(d)
        self.assertEqual(d.original.text(), "20 × 60 px")
        self.assertEqual(d.h.value(), 36)
        self.assertEqual(d.options(), rule)
        d.h.setValue(30)
        self.assertEqual(d.w.value(), 10)
        self.assertEqual(d.result.text(), "10 × 30 px")
        d.h.setValue(90)
        self.assertEqual(d.result.text(), "20 × 60 px")
        d.no_enlarge.click()
        self.assertIn("blurry", d.warning.text())
        self.assertEqual(d.result.text(), "30 × 90 px")
        win.settings.set_resize(d.options())
        d.close()
        win.convert.click()
        self.wait()
        self.assertEqual([(i.result.width, i.result.height) for i in win.model.items], [(180, 90), (30, 90)])

    def test_resize_presets_modes_and_reset(self):
        win = self.window
        win.settings.apply(Options("PNG", quality=76, rename="my photos"))
        win.add_paths([self.web])
        self.wait()
        d = self.editor()
        for button, expected in zip(d.presets, [(3840, 2160), (1920, 1080), (1280, 720),
                                                (800, 450), (3840, 2160), (1920, 1080)]):
            button.click()
            self.assertEqual(d.options().dimensions(7680, 4320), expected)
        d.slider.setValue(500)
        self.assertEqual(d.result.text(), "200 × 100 px")
        d.percent.setValue(1)
        self.assertEqual(d.slider.value(), 1)
        self.assertEqual(d.result.text(), "1 × 1 px")
        d.mode.setCurrentIndex(0)
        d.link.click()
        self.assertEqual(d.options().resize, "Exact size")
        d.w.setValue(18)
        d.h.setValue(18)
        for key in ("Crop", "Pad", "Exact size"):
            d.buttons[key].click()
            self.assertEqual(d.options().resize, key)
            self.assertEqual(d.result.text(), "18 × 18 px")
        d.w.setValue(50000)
        d.h.setValue(50000)
        self.assertFalse(d.apply.isEnabled())
        d.reset.click()
        self.assertTrue(d.apply.isEnabled())
        self.assertEqual(d.options(), win.settings.options())

    def test_apply_and_cancel_resize_before_import(self):
        win = self.window

        def apply_half():
            dialog = APP.activeModalWidget()
            dialog.presets[4].click()
            dialog.apply.click()

        QTimer.singleShot(0, apply_half)
        win.settings.resize_button.click()
        self.assertEqual(win.settings.options().resize, "Percentage")
        restored = Settings(self.store)
        self.assertEqual(restored.options(), win.settings.options())
        restored.deleteLater()

        def cancel():
            dialog = APP.activeModalWidget()
            dialog.presets[1].click()
            dialog.reject()

        QTimer.singleShot(0, cancel)
        win.settings.resize_button.click()
        self.assertEqual(win.settings.options().percent, 50)
        self.assertEqual(win.settings.options().resize, "Percentage")

    def test_legacy_width_rule_keeps_upscaling(self):
        self.store.setValue("options", json.dumps({"resize": "Width", "width": 200}))
        restored = Settings(self.store)
        self.assertEqual(restored.options().dimensions(100, 50), (200, 100))
        restored.deleteLater()

    def test_download_all_and_folder_with_one_failure(self):
        other = self.src / "Test.png"
        Image.new("RGB", (42, 42), "blue").save(other)
        nested = self.src / "summer"
        nested.mkdir()
        original = nested / "beach.jpg"
        Image.new("RGB", (16, 16), "yellow").save(original)
        before = original.read_bytes()
        (self.src / "invalid.jpg").write_bytes(b"invalid")
        (self.src / "ignored.txt").write_text("unrelated")
        win = self.window
        win.add_paths([self.src, other])
        self.wait()
        self.assertEqual(win.model.rowCount(), 4)
        win.convert.click()
        self.wait()
        self.assertEqual(win.model.failed, 1)
        self.assertEqual(win.model.converted, 3)
        self.assertTrue(win.zip.isVisible())
        dest = self.root / "Images.zip"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
            win.zip.click()
            self.wait()
        with ZipFile(dest) as archive:
            self.assertIsNone(archive.testzip())
            self.assertCountEqual(archive.namelist(),
                                  ["source/Test.jpg", "source/Test (2).jpg", "source/summer/beach.jpg"])
            for name in archive.namelist():
                with Image.open(io.BytesIO(archive.read(name))) as image:
                    self.assertEqual(image.format, "JPEG")
                    image.load()
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.root)):
            win.save_folder.click()
            self.wait()
        self.assertTrue((nested / "beach (2).jpg").is_file())
        self.assertEqual(original.read_bytes(), before)
        self.assertTrue(win.open.isVisible())
        win.empty.click()
        self.assertEqual(list(win.staging.iterdir()), [])

    def test_retry_existing_results_and_change_format(self):
        win = self.window
        win.add_paths([self.web])
        self.wait()
        win.convert.click()
        self.wait()
        first = win.model.items[0].result
        new = self.src / "Test.bmp"
        Image.new("RGB", (16, 16), "yellow").save(new)
        win.add_paths([new])
        self.wait()
        win.again.click()
        self.wait()
        self.assertEqual(win.model.items[0].result, first)
        self.assertEqual(win.model.items[1].result.relative.name, "Test (2).jpg")
        win.toggle.click()
        win.settings.apply(Options("PNG", resize="Percentage", percent=50))
        win.again.click()
        self.wait()
        self.assertFalse(first.path.exists())
        self.assertTrue(all(entry.result.path.suffix == ".png" for entry in win.model.items))
        self.assertEqual(win.model.items[0].result.width, 20)

    def test_close_when_job_finishes_during_confirmation(self):
        win = self.window
        win.add_paths([self.web])

        def answer(*args, **kwargs):
            self.wait()
            return QMessageBox.StandardButton.Yes

        with patch.object(QMessageBox, "question", side_effect=answer):
            self.assertTrue(win.close())
        self.assertFalse(win.isVisible())

    def test_clipboard_image_with_remote_url(self):
        from PyQt6.QtGui import QImage
        mime = QMimeData()
        mime.setUrls([QUrl("https://example.invalid/image.png")])
        image = QImage(12, 12, QImage.Format.Format_RGB32)
        image.fill(0x123456)
        mime.setImageData(image)
        self.window.import_data(mime)
        self.wait()
        self.assertEqual(self.window.model.rowCount(), 1)
        self.window.clear()
        self.assertEqual(list(self.window.staging.iterdir()), [])

    def test_pause_cancel_resume_and_clipboard(self):
        win = self.window
        from PyQt6.QtGui import QImage
        image = QImage(32, 32, QImage.Format.Format_RGB32)
        image.fill(0xff00ff)
        APP.clipboard().setImage(image)
        win.paste()
        self.wait()
        self.assertEqual(win.model.rowCount(), 1)
        win.convert.click()
        win.pause.click()
        self.assertFalse(win.job.resume.is_set())
        win.cancel.click()
        self.wait()
        if win.model.converted == 0:
            win.convert.click()
            self.wait()
        self.assertEqual(win.model.converted, 1)
        APP.clipboard().clear()


if __name__ == "__main__":
    unittest.main()
