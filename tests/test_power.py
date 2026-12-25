"""A power cut leaves each file that Overlord writes whole, the old one or the new one. A record that was wiped or cut off anyway is named, with the way back."""
import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable  # noqa: E402
import tests  # noqa: E402
import unsaved  # noqa: E402
import work  # noqa: E402
from test_v04 import V04  # noqa: E402

TOOLING = Path(__file__).resolve().parents[1] / "overlord" / "tooling"
# Locks are held, never written; what a test run tells the others counts only while it lives; the list of tests for a command lives in the
# system's temporary folder; git reads a copy of its index; moving.move is Overlord's own.
ALLOWED = {("intake.py", "open"), ("apart.py", "open"), ("batch.py", "open"), ("cleanup.py", "open"), ("issues.py", "open"), ("update.py", "open"), ("batch.py", "write_text"), ("work.py", "NamedTemporaryFile"), ("work.py", "move"), ("project_files.py", "copyfile")}


class OneWay(unittest.TestCase):
    def test_every_file_is_written_through_one_function(self):
        found = []
        for source in sorted(TOOLING.glob("*.py")):
            if source.name == "durable.py":
                continue
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                call = node.func
                name = call.attr if isinstance(call, ast.Attribute) else call.id if isinstance(call, ast.Name) else ""
                modes = [a.value for a in [*node.args, *(k.value for k in node.keywords if k.arg == "mode")] if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if (name in {"write_text", "write_bytes", "NamedTemporaryFile", "mkstemp", "copyfile", "copy", "copy2", "move"}
                        or name == "replace" and isinstance(call.value, ast.Name) and call.value.id == "os"
                        or name == "open" and any(set(mode) & set("wax+") for mode in modes)) and (source.name, name) not in ALLOWED:
                    found.append(f"{source.name}:{node.lineno} {name}")
        self.assertEqual(found, [], "Write with durable.write or durable.append.")

    def test_a_cut_before_the_new_file_takes_its_place_leaves_the_old_one(self):
        with tempfile.TemporaryDirectory() as folder:
            record = Path(folder) / "roadmap.md"
            record.write_bytes(b"old\n")
            done, sync = [], os.fsync

            def cut(*_):
                done.append("replace")
                raise SystemExit("the power went out")
            with mock.patch.object(durable.os, "fsync", side_effect=lambda fd: done.append("fsync") or sync(fd)), mock.patch.object(durable.os, "replace", side_effect=cut):
                with self.assertRaises(SystemExit):
                    durable.write(record, "new\n")
            self.assertEqual(record.read_bytes(), b"old\n")
            self.assertEqual(done[:2], ["fsync", "replace"])  # on the disk before it takes the old one's place
            durable.write(record, "new\n")
            durable.append(record, "more\n")
            durable.append(Path(folder) / "notes.md", "first\n")
            self.assertEqual((record.read_bytes(), (Path(folder) / "notes.md").read_bytes()), (b"new\nmore\n", b"first\n"))
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["notes.md", "roadmap.md"])

    def test_what_a_cut_left_behind_goes_away(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            docs = root / "overlord" / "docs"
            docs.mkdir(parents=True)
            old, new = docs / f".roadmap.md.x1{durable.SUFFIX}", docs / f".roadmap.md.x2{durable.SUFFIX}"
            for left in (old, new):
                left.write_bytes(b"\0\0")
            os.utime(old, (time.time() - 3600, time.time() - 3600))
            self.assertTrue(unsaved.by_itself(root, old.relative_to(root).as_posix()))
            durable.tidy(root)
            self.assertEqual((old.exists(), new.exists()), (False, True))  # a write of this moment may still need it


class Damaged(V04):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "start")

    def damaged(self, name):
        return [d for d in work.work("resume", path=self.info).get("damaged", []) if d["file"] == name]

    def test_a_wiped_roadmap_is_named_with_the_way_back(self):
        board = self.docs / "roadmap.md"
        board.write_bytes(b"\0" * len(board.read_bytes()))
        restore = "git restore --source=HEAD -- overlord/docs/roadmap.md"
        self.assertEqual(self.damaged("overlord/docs/roadmap.md"), [{"file": "overlord/docs/roadmap.md", "problem": "holds only null bytes", "restore": restore}])
        said = work.work("resume", path=self.info)
        self.assertIn(restore, said["next_action"])
        self.assertTrue(any(restore in problem for problem in work.work("gate", path=self.info, verify=True)["problems"]))
        with self.assertRaisesRegex(ValueError, "overlord/docs/roadmap.md holds only null bytes"):
            self.check("M1.1.1")
        subprocess.run(restore.split(), cwd=self.root, check=True)
        self.assertNotIn("damaged", work.work("resume", path=self.info))
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])

    def test_a_wiped_info_md(self):
        self.info.write_bytes(b"\0" * 4096)
        said = work.work("resume", path=self.info)
        self.assertEqual((said["status"], [d["file"] for d in said["damaged"]]), ("Blocked", ["overlord/tooling/info.md"]))
        self.assertIn("git restore --source=HEAD -- overlord/tooling/info.md", said["next_action"])
        with self.assertRaisesRegex(ValueError, "info.md holds only null bytes"):
            self.gate("M1.1.1")

    def test_records_that_were_cut_off(self):
        self.check("M1.1.1")
        log = self.docs / "checks" / "M1.md"
        self.git("add", ".")
        self.git("commit", "-qm", "a check")
        text = log.read_text(encoding="utf-8")
        log.write_text(text[:len(text) // 2], encoding="utf-8", newline="")
        settings = self.root / "overlord" / "_config" / "checks.json"
        settings.write_text(settings.read_text(encoding="utf-8")[:-3], encoding="utf-8")
        (self.root / "overlord" / "_config" / "branches.json").write_text("{\n", encoding="utf-8")
        notes = self.docs / "session-notes.md"
        notes.write_bytes(notes.read_bytes() + b"- More\x00\x00\x00")
        found = {d["file"]: d["problem"] for d in work.work("resume", path=self.info)["damaged"]}
        self.assertEqual(found, {"overlord/docs/checks/M1.md": "is cut off", "overlord/_config/checks.json": "is cut off", "overlord/_config/branches.json": "is cut off: no valid JSON",
                                 "overlord/docs/session-notes.md": "holds null bytes"})

    def test_decisions_and_not_the_files_of_the_projects_own(self):
        folder = self.root / "docs/specification/decisions"
        folder.mkdir(parents=True)
        (folder / "D-1.md").write_text("# D-1 One file\n\nChoice: a.\n", encoding="utf-8")
        for name in ("D-2.md", "D-3-notes.md"):
            (folder / name).write_text("# Notes\n", encoding="utf-16")
        self.git("add", "-f", ".")
        self.git("commit", "-qm", "decided")
        self.assertNotIn("damaged", work.work("resume", path=self.info))
        for file in folder.iterdir():
            file.write_bytes(b"\0" * 40)
        self.assertEqual([d["file"] for d in work.work("resume", path=self.info)["damaged"]], ["docs/specification/decisions/D-1.md"])

    def test_a_new_record_without_a_commit_and_a_record_the_user_shortened(self):
        self.check("M1.1.1")
        log = self.docs / "checks" / "M1.md"
        log.write_bytes(log.read_bytes().rstrip(b"\n")[:-5])  # its last record is cut in the middle
        roadmap = self.docs / "roadmap.md"
        roadmap.write_text(roadmap.read_text(encoding="utf-8").replace("## Backlog\n", ""), encoding="utf-8")  # shortened on purpose
        said = work.work("resume", path=self.info)
        self.assertEqual([(d["file"], d["problem"]) for d in said["damaged"]], [("overlord/docs/checks/M1.md", "is cut off")])
        self.assertIn("no commit holds it", said["next_action"])
        self.assertNotIn("restore", said["damaged"][0])

    def test_a_project_without_git(self):
        tests.remove(self.root / ".git")
        board = self.docs / "roadmap.md"
        board.write_bytes(b"\0" * 100)
        said = work.work("resume", path=self.info)
        self.assertEqual([d["file"] for d in said["damaged"]], ["overlord/docs/roadmap.md"])
        self.assertIn("no commit holds it", said["next_action"])


if __name__ == "__main__":
    unittest.main()
