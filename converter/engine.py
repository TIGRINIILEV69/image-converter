"""Local image conversion. A source may represent one page of a document."""
from __future__ import annotations

import math
import os
import re
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Callable, Iterable, Iterator

from PIL import Image, ImageOps, ImageQt, features
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QImage, QImageReader, QImageWriter

# Distribution packages can use Qt's image plugins in place of these wheels.
try:
    from pillow_heif import register_heif_opener
except ImportError:
    pass
else:
    register_heif_opener()

try:
    import pillow_jxl  # Registers JPEG XL with Pillow.
except ImportError:
    pass

try:
    import pypdfium2 as pdfium
except ImportError:
    pdfium = None

# PDFium must never be called concurrently, including from preview threads.
_PDF_LOCK = Lock()
Image.init()

FORMATS = {
    "JPG": "JPEG", "PNG": "PNG", "WebP": "WEBP", "AVIF": "AVIF",
    "HEIC": "HEIF", "GIF": "GIF", "TIFF": "TIFF", "BMP": "BMP",
    "ICO": "ICO", "PDF": "PDF", "JXL": "JXL", "JP2": "JPEG2000",
    "TGA": "TGA", "QOI": "QOI", "PPM": "PPM",
}
QUALITY = {"JPG", "WebP", "AVIF", "HEIC", "JXL", "PDF"}
OPAQUE = {"JPG", "BMP", "PDF", "PPM"}
ANIMATED = {"GIF", "WebP", "PNG"}
QT_OUTPUT = {fmt for fmt in ("HEIC", "JXL") if FORMATS[fmt] not in Image.SAVE}
PIL_READERS = (
    "JPEG", "PNG", "WEBP", "AVIF", "GIF", "TIFF", "BMP", "ICO", "ICNS",
    "JPEG2000", "PPM", "TGA", "PSD", "QOI", "PCX", "DDS", "XBM", "XPM", "JXL", "HEIF",
)
PIL_READERS = tuple(fmt for fmt in PIL_READERS if fmt in Image.OPEN)
BASE_EXTENSIONS = set("jpg jpeg jpe jfif png apng webp avif gif bmp tif tiff ico icns "
                      "jp2 j2k ppm pgm pbm tga psd qoi pcx dds xbm xpm".split())
if "HEIF" in PIL_READERS:
    BASE_EXTENSIONS.update(("heic", "heif", "hif"))
if "JXL" in PIL_READERS:
    BASE_EXTENSIONS.add("jxl")
if "AVIF" not in PIL_READERS:
    BASE_EXTENSIONS.discard("avif")
if "WEBP" not in PIL_READERS:
    BASE_EXTENSIONS.discard("webp")
if not features.check_codec("jpg_2000"):
    BASE_EXTENSIONS.difference_update(("jp2", "j2k"))
EXTRA_EXTENSIONS = set("heic heif hif jxl pdf svg svgz exr hdr psb kra ora xcf cur raw "
                       "arw cr2 cr3 crw dng nef nrw orf pef raf rw2 sr2 srw 3fr x3f".split())


def input_formats() -> set[str]:
    codecs = {bytes(ext).decode() for ext in QImageReader.supportedImageFormats()}
    if pdfium:
        codecs.add("pdf")
    return BASE_EXTENSIONS | (EXTRA_EXTENSIONS & codecs)


def output_formats() -> list[str]:
    codecs = {bytes(ext).decode().upper() for ext in QImageWriter.supportedImageFormats()}
    return [fmt for fmt, encoder in FORMATS.items()
            if (fmt in codecs if fmt in QT_OUTPUT else encoder in Image.SAVE)
            and (fmt != "JP2" or features.check_codec("jpg_2000"))]


@dataclass(frozen=True)
class Options:
    format: str = "JPG"
    quality: int = 90
    resize: str = "Original"
    width: int = 1920
    height: int = 1080
    percent: int = 50
    background: str = "#ffffff"
    strip: bool = True
    folders: bool = True
    rename: str = ""
    animate: bool = True
    no_enlarge: bool = True

    def dimensions(self, w: int, h: int) -> tuple[int, int]:
        if self.resize in {"Exact size", "Pad", "Crop"}:
            return self.width, self.height
        scale = {
            "Fit within": min(self.width / w, self.height / h),
            "Width": self.width / w,
            "Height": self.height / h,
            "Percentage": self.percent / 100,
        }.get(self.resize, 1)
        if self.no_enlarge and self.resize in {"Width", "Height", "Fit within"}:
            scale = min(1, scale)
        return max(1, round(w * scale)), max(1, round(h * scale))

    def render_dimensions(self, w: int, h: int) -> tuple[int, int]:
        """Keep vector input proportional until padding or cropping is applied."""
        size = self.dimensions(w, h)
        _check_size(*size)
        if self.resize in {"Pad", "Crop"}:
            ratio = min if self.resize == "Pad" else max
            scale = ratio(self.width / w, self.height / h)
            size = max(1, round(w * scale)), max(1, round(h * scale))
            _check_size(*size)
        return size


@dataclass(frozen=True)
class Source:
    path: Path
    relative: Path
    size: int
    page: int = 0
    pages: int = 1

    @property
    def title(self) -> str:
        return self.path.name if self.pages == 1 else f"{self.path.name}  ·  Page {self.page + 1}"


@dataclass(frozen=True)
class Result:
    path: Path
    relative: Path
    size: int
    width: int
    height: int
    note: str = ""


def discover(paths: Iterable[Path], problem: Callable[[str], None],
             checkpoint: Callable[[], None] = lambda: None) -> Iterator[Source]:
    """Expand directories without following directory links or reading every image."""
    extensions = input_formats()

    def files() -> Iterator[tuple[Path, Path]]:
        for path in paths:
            checkpoint()
            path = Path(os.path.abspath(path))
            if path.is_dir():
                for root, dirs, names in os.walk(path, onerror=lambda e: problem(str(e))):
                    checkpoint()
                    dirs.sort()
                    for name in sorted(names):
                        item = Path(root) / name
                        if item.suffix.lower()[1:] in extensions:
                            yield item, item.relative_to(path.parent)
            elif path.suffix.lower()[1:] in extensions:
                yield path, Path(path.name)
            else:
                problem(f"Unsupported file type — {path.name}")

    for path, relative in files():
        try:
            if not path.is_file():
                raise OSError(f"Cannot open {path}")
            size = path.stat().st_size
            count = 1
            if path.suffix.lower() == ".pdf":
                if pdfium:
                    try:
                        with _PDF_LOCK, pdfium.PdfDocument(path) as document:
                            count = max(1, len(document))
                    except pdfium.PdfiumError:
                        pass  # Report unreadable documents alongside other failed inputs.
                else:
                    count = max(1, QImageReader(str(path)).imageCount())
            elif path.suffix.lower() in {".tiff", ".tif"}:
                try:
                    with Image.open(path, formats=["TIFF"]) as tif:
                        count = tif.n_frames
                except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                    pass  # Keep damaged inputs visible so the user can see the failure.
            for page in range(count):
                yield Source(path, relative, size, page, count)
        except OSError as exc:
            problem(str(exc))


def _component(value: str) -> str:
    safe = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", value).strip(" .")
    # Leave space for collision suffixes and the extension on common filesystems.
    safe = safe.encode("utf-8", "replace")[:200].decode("utf-8", "ignore").rstrip(" .")
    # Keep exported archives extractable on Windows, even when created on Linux.
    if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9¹²³]", safe.split(".")[0].rstrip(), re.I):
        safe = "_" + safe
    return safe or "image"


class Names:
    """Reserve distinct archive paths even when many files have the same stem."""
    def __init__(self) -> None:
        self.used: set[str] = set()
        self.counters: dict[str, int] = {}

    def next(self, source: Source, options: Options, number: int) -> Path:
        folder = Path()
        if options.folders:
            folder = Path(*(_component(p) for p in source.relative.parent.parts))
        base = _component(source.path.stem)
        if options.rename.strip():
            base = f"{_component(options.rename)}-{number:04d}"
        elif source.pages > 1:
            base += f"-page-{source.page + 1:03d}"
        ext = options.format.lower()
        key = str(folder / f"{base}.{ext}").casefold()
        n = self.counters.get(key, 0)
        while True:
            n += 1
            suffix = "" if n == 1 else f" ({n})"
            name = folder / f"{base}{suffix}.{ext}"
            actual = str(name).casefold()
            if actual not in self.used:
                self.used.add(actual)
                self.counters[key] = n
                return name


def _check_size(width: int, height: int) -> None:
    if min(width, height) < 1 or width * height > Image.MAX_IMAGE_PIXELS * 2:
        raise ValueError("Selected dimensions are too large or invalid")


def _pdf_read(path: Path, page: int, bound: int = 0, options: Options | None = None) -> Image.Image:
    with _PDF_LOCK, pdfium.PdfDocument(path) as document, closing(document[page]) as sheet:
        w, h = sheet.get_size()
        if bound:
            scale = min(2, bound / max(w, h))
            size = None
        else:
            size = options.render_dimensions(math.ceil(w * 2), math.ceil(h * 2))
            scale = min(size[0] / w, size[1] / h)
        _check_size(math.ceil(w * scale), math.ceil(h * scale))
        with closing(sheet.render(scale=scale)) as bitmap:
            image = bitmap.to_pil().copy()
    if size and image.size != size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    return image


def _qt_read(path: Path, page: int, bound: int = 0, options: Options | None = None) -> QImage:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    if page and not reader.jumpToImage(page):
        raise ValueError(f"Unable to read page {page + 1}")
    size = reader.size()
    if size.isValid() and not size.isEmpty():
        if bound:
            if max(size.width(), size.height()) > bound:
                reader.setScaledSize(size.scaled(bound, bound, Qt.AspectRatioMode.KeepAspectRatio))
        elif path.suffix.lower() in {".pdf", ".svg", ".svgz"}:
            if path.suffix.lower() == ".pdf":
                size *= 2  # 144 dpi
            if options:
                dimensions = options.render_dimensions(size.width(), size.height())
                size = QSize(*dimensions)
            reader.setScaledSize(size)
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString() or "Cannot decode this image")
    return image


def source_dimensions(source: Source) -> tuple[int, int]:
    """Dimensions before resizing, including orientation and 144 dpi PDF rendering."""
    path, page = source.path, source.page
    ext = path.suffix.lower()[1:]
    if pdfium and ext == "pdf":
        with _PDF_LOCK, pdfium.PdfDocument(path) as document, closing(document[page]) as sheet:
            w, h = sheet.get_size()
            return math.ceil(w * 2), math.ceil(h * 2)
    if ext in BASE_EXTENSIONS:
        with Image.open(path, formats=PIL_READERS) as image:
            image.seek(page)
            if image.getexif().get(274) in (5, 6, 7, 8):
                return image.height, image.width
            return image.size
    reader = QImageReader(str(path))
    if page and not reader.jumpToImage(page):
        raise ValueError(f"Unable to read page {page + 1}")
    size = reader.size()
    if size.isEmpty():
        size = _qt_read(path, page).size()
    elif reader.transformation().value & 4:  # Qt's Rotate90 flag, including mirrored variants.
        size.transpose()
    if ext == "pdf":
        size *= 2
    return size.width(), size.height()


def preview(path: Path, page: int, bound: int) -> QImage:
    """Return a detached, bounded image suitable for painting from the UI thread."""
    if pdfium and path.suffix.lower() == ".pdf":
        return ImageQt.ImageQt(_pdf_read(path, page, bound)).copy()
    if path.suffix.lower()[1:] in BASE_EXTENSIONS:
        try:
            with Image.open(path, formats=PIL_READERS) as image:
                image.seek(page)
                image.draft("RGB", (bound, bound))
                image.thumbnail((bound, bound))
                return ImageQt.ImageQt(ImageOps.exif_transpose(image).convert("RGBA")).copy()
        except (OSError, ValueError, EOFError):
            pass
    return _qt_read(path, page, bound).scaled(
        bound, bound, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )


def _prepare(image: Image.Image, opts: Options, rendered: bool = False) -> Image.Image:
    image = ImageOps.exif_transpose(image)
    if image.mode in ("I;16", "I;16L", "I;16B", "I"):
        image = image.convert("I").point(lambda x: x * (1 / 257)).convert("L")
    alpha = image.has_transparency_data
    image = image.convert("RGBA" if alpha else "RGB")
    if not rendered or opts.resize in {"Pad", "Crop"}:
        size = opts.dimensions(*image.size)
        _check_size(*size)
        if opts.resize == "Crop":
            image = ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)
        elif opts.resize == "Pad":
            image = ImageOps.pad(image.convert("RGBA"), size, method=Image.Resampling.LANCZOS,
                                 color=(0, 0, 0, 0))
            alpha = True
        elif image.size != size:
            image = image.resize(size, Image.Resampling.LANCZOS)
    if alpha and opts.format in OPAQUE:
        back = Image.new("RGB", image.size, opts.background)
        back.paste(image, mask=image.getchannel("A"))
        image = back
    if opts.format == "ICO":
        image.thumbnail((256, 256), Image.Resampling.LANCZOS)
        side = max(image.size)
        icon = Image.new("RGBA", (side, side))
        icon.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
        image = icon
    image.info.clear()
    return image


def _encode(original: Image.Image, target: Path, opts: Options, rendered: bool,
            progress: Callable[[int], None]) -> tuple[int, int, str]:
    fmt = opts.format
    args = {}
    if fmt in QUALITY:
        args["quality"] = opts.quality
    if fmt == "JPG":
        args["optimize"] = True
        if opts.quality >= 90:
            args["subsampling"] = 0
    if fmt == "TIFF":
        args["compression"] = "tiff_deflate"
    if fmt == "PNG":
        args["compress_level"] = 7
    if fmt == "AVIF":
        args["max_threads"] = 2
    if not opts.strip and fmt in {"JPG", "PNG", "WebP", "AVIF", "TIFF"}:
        exif = original.getexif()
        if exif:
            # The output pixels are already oriented. Do not copy TIFF storage tags.
            exif = ImageOps.exif_transpose(original).getexif()
            if original.format != "TIFF":
                args["exif"] = exif.tobytes()
        if original.info.get("icc_profile") and original.mode != "CMYK":
            args["icc_profile"] = original.info["icc_profile"]

    first = _prepare(original, opts, rendered)
    progress(45)
    note = ""
    if fmt == "ICO":
        args["sizes"] = [(s, s) for s in (16, 24, 32, 48, 64, 128, 256) if s < first.width] + [first.size]
    if getattr(original, "is_animated", False) and original.format != "TIFF":
        if fmt in ANIMATED and opts.animate:
            start = int(original.info.get("default_image", False))
            frames, durations = [], []
            count = original.n_frames
            if count * first.width * first.height * 4 > 512 * 1024**2:
                raise ValueError("Large animation. Resize it or disable Keep animation.")
            for i in range(start, count):
                original.seek(i)
                frame = _prepare(original, opts) if i else first
                frames.append(frame.convert("RGBA"))
                durations.append(original.info.get("duration", 100))
                progress(45 + i * 40 // count)
            first = frames[0]
            args.update(save_all=True, append_images=frames[1:], duration=durations,
                        loop=original.info.get("loop", 0))
            if fmt == "GIF":
                args["disposal"] = 2
            note = f"{len(frames)} frames"
        else:
            note = "First frame"
    progress(85)
    if fmt in QT_OUTPUT:
        writer = QImageWriter(str(target), fmt.lower().encode())
        writer.setQuality(opts.quality)
        if not writer.write(ImageQt.ImageQt(first)):
            raise ValueError(writer.errorString())
    else:
        first.save(target, format=FORMATS[fmt], **args)
    return first.width, first.height, note


def convert(source: Source, target: Path, relative: Path, options: Options,
            progress: Callable[[int], None] = lambda _: None) -> Result:
    """Write to a fresh, private staging path. Originals are only opened for reading."""
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    progress(5)
    ext = source.path.suffix.lower()[1:]
    try:
        if pdfium and ext == "pdf":
            image = _pdf_read(source.path, source.page, options=options)
        elif ext in BASE_EXTENSIONS:
            image = Image.open(source.path, formats=PIL_READERS)
        else:
            qimage = _qt_read(source.path, source.page, options=options)
            qimage = qimage.convertToFormat(QImage.Format.Format_RGBA8888)
            image = Image.frombytes("RGBA", (qimage.width(), qimage.height()),
                                    qimage.constBits().asstring(qimage.sizeInBytes()))
        with image:
            if ext in BASE_EXTENSIONS:
                image.seek(source.page)
            progress(20)
            width, height, note = _encode(image, target, options, ext in {"svg", "svgz", "pdf"}, progress)
        progress(98)
        return Result(target, relative, target.stat().st_size, width, height, note)
    except Exception:
        target.unlink(missing_ok=True)
        raise
