"""Operating-system locks survive shell disconnection and release on process exit.

The runner/maintenance lock is always acquired before the database usage lock.
Lock file presence does not imply ownership: only the OS lock does.
"""

from __future__ import annotations

import os
from pathlib import Path


class BackendBusy(RuntimeError):
    pass


class FileLock:
    def __init__(self, path: Path, *, blocking: bool = False) -> None:
        self.path = path
        self.blocking = blocking
        self._file = None

    def acquire(self) -> FileLock:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = self.path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                stream.seek(0)
                if not stream.read(1):
                    stream.write(b"\0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(
                    stream.fileno(), msvcrt.LK_LOCK if self.blocking else msvcrt.LK_NBLCK, 1
                )
            else:
                import fcntl

                fcntl.flock(
                    stream.fileno(), fcntl.LOCK_EX | (0 if self.blocking else fcntl.LOCK_NB)
                )
        except OSError as exc:
            stream.close()
            raise BackendBusy(f"后端正在运行或维护，无法获得锁：{self.path.name}") from exc
        self._file = stream
        return self

    def release(self) -> None:
        if self._file is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        finally:
            self._file.close()
            self._file = None

    def __enter__(self) -> FileLock:
        return self.acquire()

    def __exit__(self, *_args) -> None:
        self.release()


class MaintenanceLock:
    def __init__(self, data_dir: Path) -> None:
        self.instance = FileLock(data_dir / "locks/backend.lock")
        self.database = FileLock(data_dir / "locks/database.lock")

    def __enter__(self) -> MaintenanceLock:
        self.instance.acquire()
        try:
            self.database.acquire()
        except BaseException:
            self.instance.release()
            raise
        return self

    def __exit__(self, *_args) -> None:
        self.database.release()
        self.instance.release()
