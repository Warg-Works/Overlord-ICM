"""Overlord writes nothing that did not change: a scanner on the computer reads each file that is written again, and the app asks for the status often."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable  # noqa: E402
import work  # noqa: E402
from test_v04 import V04  # noqa: E402


class Same(unittest.TestCase):
    def test_the_same_bytes_are_not_written_again(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "a.md"
            durable.write(file, "one\n")
            os.utime(file, (1, 1))
            durable.write(file, "one\n")
            durable.write(file, b"one\n")
            self.assertEqual(file.stat().st_mtime, 1)
            self.assertEqual([f.name for f in Path(folder).iterdir()], ["a.md"])  # no temporary file either
            durable.write(file, "two\n")
            self.assertEqual((file.read_text(), file.stat().st_mtime != 1), ("two\n", True))


class Idle(V04):
    def files(self):
        return {f: f.stat().st_mtime_ns for f in self.root.rglob("*") if f.is_file() and ".git" not in f.parts}

    def test_reading_commands_write_nothing_the_second_time(self):
        reads = (("status", {}), ("resume", {}), ("assign", {}), ("spec", {}), ("roadmap", {}), ("metrics", {}), ("affected", {}))
        for action, options in reads:
            work.work(action, path=self.info, **options)
        for action, options in reads:
            with self.subTest(action):
                before = self.files()
                time.sleep(0.02)
                work.work(action, path=self.info, **options)
                after = self.files()
                self.assertEqual([str(f.relative_to(self.root)) for f in after if before.get(f) != after[f]], [])


class Left(unittest.TestCase):
    def test_the_tests_keep_their_files_in_a_folder_of_their_own(self):
        self.assertTrue(Path(tempfile.gettempdir()).name.startswith("overlord-tests-"))  # tests/__init__.py removes it at the end
        self.assertEqual(os.environ["TEMP"], tempfile.gettempdir())  # also for the programs the tests start


if __name__ == "__main__":
    unittest.main()
