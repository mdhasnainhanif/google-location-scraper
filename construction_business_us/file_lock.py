"""Cross-process file lock (Linux/Docker via fcntl)."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Iterator


def _acquire_fd_lock(fd: int, timeout_sec: float) -> None:
    import time

    if os.name == "nt":
        import msvcrt

        if timeout_sec > 0:
            deadline = time.monotonic() + timeout_sec
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    return
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Could not acquire lock") from None
                    time.sleep(0.05)
        else:
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        return

    import fcntl

    if timeout_sec > 0:
        deadline = time.monotonic() + timeout_sec
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Could not acquire lock") from None
                time.sleep(0.05)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX)


def _release_fd_lock(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def file_lock(lock_path: Path, *, timeout_sec: float = 120.0) -> Iterator[None]:
    """Exclusive lock on lock_path; creates parent dirs if needed."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    try:
        _acquire_fd_lock(fd, timeout_sec)
        yield
    finally:
        _release_fd_lock(fd)
        os.close(fd)


def lock_path_for(progress_file: Path) -> Path:
    return progress_file.with_name(progress_file.stem + ".lock")
