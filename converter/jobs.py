"""Interruptible background operations. Only the GUI thread modifies the queue."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from uuid import uuid4

from PyQt6.QtCore import QThread, pyqtSignal

from .engine import Names, Options, Source, convert, discover
from .export import export


class Cancelled(Exception):
    pass


class Job(QThread):
    update = pyqtSignal(object)

    def __init__(self, function, *args):
        super().__init__()
        self.function = function
        self.args = args
        self.resume = threading.Event()
        self.resume.set()
        self.error = ""
        self.outcome = None
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        self.resume.set()

    def checkpoint(self):
        self.resume.wait()
        if self.cancelled:
            raise Cancelled

    def run(self):
        try:
            self.outcome = self.function(self, *self.args)
        except Cancelled:
            pass
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


def scan(job: Job, paths: list[Path]):
    batch = []
    issues = []
    for source in discover(paths, issues.append, job.checkpoint):
        job.checkpoint()
        batch.append(source)
        if len(batch) == 256:
            job.update.emit(batch)
            batch = []
    if batch:
        job.update.emit(batch)
    return issues


def batch_convert(job: Job, queue: list[tuple[int, Source]], options: Options,
                  staging: Path, names: Names):
    for index, source in queue:
        job.checkpoint()
        name = names.next(source, options, index + 1)
        path = staging / (uuid4().hex + name.suffix)

        def progress(percent):
            job.checkpoint()
            job.update.emit((index, percent, None, ""))

        try:
            result = convert(source, path, name, options, progress)
        except Cancelled:
            raise
        except Exception as exc:
            job.update.emit((index, 100, None, str(exc) or "Error reading image"))
        else:
            job.update.emit((index, 100, result, ""))


def save_batch(job: Job, results, destination, mode):
    last = 0

    def progress(done, total):
        nonlocal last
        job.checkpoint()
        if time.monotonic() - last > 0.06 or done == total:
            job.update.emit(round(done / max(total, 1) * 100))
            last = time.monotonic()

    return export(results, destination, mode, progress)
