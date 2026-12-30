"""Stream completed images to local storage without replacing existing files."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Callable, Iterator
from zipfile import ZipFile, ZipInfo

from .engine import Result


@contextmanager
def _new_file(path: Path) -> Iterator[tuple[Path, BinaryIO]]:
    candidate = path
    count = 1
    while True:
        try:
            stream = candidate.open("xb")
            break
        except FileExistsError:
            count += 1
            candidate = path.with_name(f"{path.stem} ({count}){path.suffix}")
    try:
        with stream:
            yield candidate, stream
    except BaseException:
        candidate.unlink(missing_ok=True)
        raise


def export(results: list[Result], destination: Path, mode: str,
           progress: Callable[[int, int], None] = lambda *_: None) -> Path:
    """ZIP64 archives are streamed. Cancellation removes any unfinished file."""
    total = sum(result.size for result in results)
    written = 0

    def copy(item: Result, out: BinaryIO) -> None:
        nonlocal written
        with item.path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                out.write(chunk)
                written += len(chunk)
                progress(written, total)

    if not results:
        raise ValueError("There are no converted images to save.")
    if mode == "zip":
        with _new_file(destination) as (actual, stream):
            with ZipFile(stream, "w", allowZip64=True) as archive:
                for item in results:
                    info = ZipInfo.from_file(item.path, item.relative.as_posix())
                    with archive.open(info, "w") as member:
                        copy(item, member)
        return actual
    if mode == "single":
        with _new_file(destination) as (actual, stream):
            copy(results[0], stream)
        return actual
    if mode != "folder":
        raise ValueError("Unknown export mode")
    root = destination.resolve(strict=True)
    for result in results:
        parent = (root / result.relative.parent).resolve()
        if not parent.is_relative_to(root):
            raise ValueError(f"Folder points outside the selected destination: {parent}")
        parent.mkdir(parents=True, exist_ok=True)
        with _new_file(parent / result.relative.name) as (_, stream):
            copy(result, stream)
    return root
