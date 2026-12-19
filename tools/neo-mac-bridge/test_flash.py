"""Local tests with synthetic data. Never open the real device directory."""

import os
import tempfile
import unittest
from pathlib import Path

from flash import Flash


class TestFlash(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.temp.name)
        Path("switch-merged.bin").write_bytes(b"0" * 0x20000)

    def test_commit_restore(self):
        dev = Flash("state")
        with self.assertRaises(BlockingIOError):
            Flash("state")
        blob = dev.work.read_bytes().ljust(4194304, b"1")
        dev.work.write_bytes(blob)
        self.assertTrue(dev.commit(0))
        dev.lock.close()
        again = Flash("state")
        self.assertEqual(again.work.read_bytes(), blob)
        again.work.write_bytes(blob[:-1] + b"2")
        self.assertTrue(again.commit(0))
        self.assertEqual(Path("state/previous.bin").read_bytes(), blob)
        self.assertEqual(Path("switch-merged.bin").stat().st_size, 0x20000)
        again.lock.close()

    def test_truncated(self):
        dev = Flash("state")
        self.assertFalse(dev.commit(0))
        self.assertFalse(dev.saved.exists())
        dev.lock.close()
        with self.assertRaises(RuntimeError):
            Flash("state")

    def test_unexpected_exit(self):
        dev = Flash("state")
        dev.work.write_bytes(dev.work.read_bytes().ljust(4194304, b"1"))
        self.assertFalse(dev.commit(-9))
        self.assertFalse(dev.saved.exists())
        dev.lock.close()


if __name__ == "__main__":
    unittest.main()
