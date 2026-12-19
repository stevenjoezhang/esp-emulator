"""Single-owner flash with atomic promotion after a graceful emulator exit."""

import fcntl
import os
import shutil
from pathlib import Path


class Flash:
    def __init__(self, directory):
        self.root = Path(directory)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root.chmod(0o700)
        self.lock = (self.root / "lock").open("a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.saved = self.root / "switch.bin"
            self.work = self.root / "running.bin"
            self.original = Path("switch-merged.bin")
            if self.work.exists():
                # Preserve any interrupted run instead of silently resetting a device.
                raise RuntimeError("interrupted flash")
            if self.saved.exists() and not self.valid(self.saved):
                raise ValueError("invalid saved flash")
            shutil.copyfile(
                self.saved if self.saved.exists() else self.original, self.work
            )
            self.work.chmod(0o600)
        except Exception:
            self.lock.close()
            raise

    def valid(self, path):
        if path.stat().st_size != 4194304:
            return False
        with path.open("rb") as a, self.original.open("rb") as b:
            a.seek(0x8000)
            b.seek(0x8000)
            return a.read(4096) == b.read(4096)

    def commit(self, code):
        if code != 0 or not self.valid(self.work):
            return False
        with self.work.open("rb") as f:
            os.fsync(f.fileno())
        if self.saved.exists():
            tmp = self.root / "previous.tmp"
            shutil.copyfile(self.saved, tmp)
            os.replace(tmp, self.root / "previous.bin")
        os.replace(self.work, self.saved)
        return True
