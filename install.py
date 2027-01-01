#!/usr/bin/env python3
"""Install a private copy and KDE-compatible launchers for the current user."""
import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QStandardPaths
from converter.engine import output_formats


SOURCE = Path(__file__).resolve().parent
MARKER = "X-ImageConverter-Local=true"


def install(desktop_shortcut=False):
    if not sys.platform.startswith("linux"):
        raise SystemExit("The desktop shortcut installer is Linux-only. Use python -m pip install .")
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    target = data / "image-converter"
    executable = target / "image-converter"
    command = Path.home() / ".local/bin/image-converter"
    menu = data / "applications/image-converter.desktop"
    desktop = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation))
    shortcuts = [menu]
    if desktop_shortcut and desktop.is_dir() and desktop != Path.home():
        shortcuts.append(desktop / "Image Converter.desktop")

    for file in shortcuts:
        if file.is_symlink() or file.exists() and MARKER not in file.read_text():
            raise FileExistsError(f"Unrelated shortcut already exists at {file}")
    if target.is_symlink() or target.exists() and not (target / ".installed").is_file():
        raise FileExistsError(f"Unrelated folder already exists at {target}")
    if (command.is_symlink() or command.exists()) and command.resolve() != executable.resolve():
        raise FileExistsError(f"Unrelated command already exists at {command}")

    target.mkdir(parents=True, exist_ok=True)
    (target / ".installed").touch()
    shutil.copy2(SOURCE / "LICENSE", target / "LICENSE")
    for folder, pattern in [("converter", "*.py"), ("assets", "*.svg")]:
        (target / folder).mkdir(exist_ok=True)
        for file in (SOURCE / folder).glob(pattern):
            shutil.copy2(file, target / folder / file.name)
    # Preserve the exact Python environment used during installation, even
    # when launched by a desktop that never activated the virtual environment.
    script = target / "launch.py"
    shutil.copy2(SOURCE / "image-converter", script)
    executable.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(script))} \"$@\"\n")
    executable.chmod(0o755)
    command.parent.mkdir(parents=True, exist_ok=True)
    if not command.is_symlink():
        command.symlink_to(executable)
    exec_path = str(executable).replace("%", "%%")
    for char in ('\\', '"', '`', '$'):
        exec_path = exec_path.replace(char, '\\\\' + char)
    launch = f"""[Desktop Entry]
Type=Application
Name=Image Converter
Comment=Convert images and folders locally and save a ZIP
Exec="{exec_path}" %F
Icon={target / 'assets/converter.svg'}
Terminal=false
Categories=Graphics;Photography;
Keywords=convert;images;batch;WebP;JPEG;PNG;ZIP;
StartupNotify=true
{MARKER}
"""
    for file in shortcuts:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(launch)
        file.chmod(0o755)
        print(f"Launcher: {file}")
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(menu.parent)], check=False)
    print(f"Command: {command}")
    print(f"Output formats: {', '.join(output_formats())}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desktop", action="store_true", help="Also put a shortcut on the desktop")
    install(parser.parse_args().desktop)
