"""Exclusive locks on sidecar files shared by Freehand processes."""
from __future__ import annotations

import errno
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

if os.name == "nt":
    import msvcrt
else:
    import fcntl


class FileLockBusy(Exception):
    """The lock is held and the caller requested an immediate result."""


@contextmanager
def file_lock(path: Path, *, blocking: bool = True) -> Iterator[None]:
    with path.open("a+b") as stream:
        fd = stream.fileno()
        if os.name == "nt":
            stream.seek(0)
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno != errno.EACCES:
                        raise
                    if not blocking:
                        raise FileLockBusy from None
                    time.sleep(0.05)
        else:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except BlockingIOError:
                raise FileLockBusy from None
        try:
            yield
        finally:
            if os.name == "nt":
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
