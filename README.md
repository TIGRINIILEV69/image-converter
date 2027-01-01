# Image Converter

Convert a folder of photos or turn a PDF into separate pictures. Everything runs locally. No account or internet connection is needed after setup.

<img src="docs/image-converter.png" width="720" alt="Image Converter with a drag-and-drop area, format selector, quality slider and advanced options">

## Run from source

Install **Python 3.11 or newer** (64-bit), download and extract this repository, then open a terminal in the folder containing `pyproject.toml`. Setup downloads Python dependencies once.

**Windows** (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\image-converter.exe
```

**Linux and macOS**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/image-converter
```

To reopen the app, run just the last line. To update, get the latest source and repeat the last two lines. On Linux, run `.venv/bin/python install.py --desktop` to install or refresh the app menu entry and desktop shortcut. Keep the virtual environment in place. On Ubuntu, install `python3-venv` if environment creation fails and `libxcb-cursor0` if Qt reports a missing xcb cursor library.

## Convert a batch

1. Drop files or folders onto the window, or paste an image from the clipboard.
2. Pick the output format. **Advanced options** controls renaming, subfolders, transparency and metadata removal.
3. Click **Convert all**. Select a row to compare the result with the original.
4. Choose **Save to folder**, **Download all (.zip)**, or the save icon on a row.

On startup, the app restores the settings from your last conversion. **Reset settings** restores the defaults, including JPG at 90% quality. Start a conversion to remember those settings next time.

**Background** appears for JPG, BMP, PDF and PPM to fill transparent areas. **Remove metadata** leaves details such as the camera model and GPS location out of the converted copy.

**Save before closing.** Results are temporary until exported. Existing files are kept and duplicate names are numbered.

Press **F1** for shortcuts and the formats available on your machine, including JPG, PNG, WebP, HEIC, AVIF and JPEG XL with the standard install. PDF and TIFF pages are queued separately. GIF, PNG and WebP can retain animation. Output uses 8-bit channels and flattens layers. Camera RAW support depends on installed Qt plugins.

## Tests

Run `.venv/bin/python -m unittest discover -s tests -v` (Windows: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`). Tests use temporary images and an offscreen Qt window.

## License

Image Converter is licensed under the [GNU General Public License, version 3 only](LICENSE) (`GPL-3.0-only`).
