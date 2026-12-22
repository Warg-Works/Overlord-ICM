"""v0.4: folder inputs, packed records, reading during a check, commits, delegated signoff."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake  # noqa: E402
import roadmap  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
from test_v03 import Base, PASS  # noqa: E402

LAUNCH = "overlord/4_finalization/1_full_test_suite/skills.md"


class V04(Base):
    def write(self, name, text=""):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def run_check(self, item, files, script="check_x.py"):
        return work.work("check", path=self.info, command=["python3", script], files=files, kind="behavior", item=item)

    def log(self, name="checks/M1.md"):
        return (self.docs / name).read_text(encoding="utf-8")

    def raw(self, name="checks/M1.md"):
        import re
        return [json.loads(r) for r in re.findall(work.CHECK_EVIDENCE, self.log(name), re.M)]

    def full(self):
        return work._checks(self.info)

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=self.root, check=True, capture_output=True)

    def green(self, item="M1.1.1", files=("check_x.py", "main.py")):
        self.assertFalse(self.run_check(item, list(files))["passed"])
        self.write("check_x.py", PASS)
        self.assertTrue(self.run_check(item, list(files))["passed"])


class FolderInputs(V04):
    tasks = "  - [ ] M1.1.1 T Adds | test: app/tests/check_a.py\n"

    def setUp(self):
        super().setUp()
        self.write("app/tests/check_a.py", "raise SystemExit(1)\n")
        self.write("app/src/one.py")
        self.write("app/src/deep/two.py")
        self.write("app/src/notes.txt")
        self.write("app/target/built.bin")
        self.write("app/.cache/x")
        self.write("app/[id].tsx")

    def files(self, *values):
        return work._files(self.info, values)

    def test_folder_stands_for_its_files(self):
        self.assertEqual(self.files("app"), ["app/[id].tsx", "app/src/deep/two.py", "app/src/notes.txt",
                                             "app/src/one.py", "app/tests/check_a.py"])
        self.assertEqual(self.files("app/src/"), ["app/src/deep/two.py", "app/src/notes.txt", "app/src/one.py"])

    def test_patterns_and_literal_brackets(self):
        self.assertEqual(self.files("app/**/*.py"), ["app/src/deep/two.py", "app/src/one.py", "app/tests/check_a.py"])
        self.assertEqual(self.files("app/src/*.py"), ["app/src/one.py"])
        self.assertEqual(self.files("app/[id].tsx", "main.py", "main.py"), ["app/[id].tsx", "main.py"])

    def test_refusals(self):
        for value in (".", "..", "overlord", "overlord/**", "*/tooling/*.py", "app/*.rs", "none", "/app", "app\\src"):
            with self.assertRaises(ValueError, msg=value):
                self.files(value)

    def test_git_decides_in_a_repository(self):
        self.write(".gitignore", "*.txt\n")
        self.git("init", "-q")
        self.git("add", "app/src/one.py")
        self.assertEqual(self.files("app/src"), ["app/src/deep/two.py", "app/src/one.py"])
        # `build` is an ordinary source folder once git tracks or would track it
        self.write("app/build/shaders.py")
        self.assertEqual(self.files("app/build"), ["app/build/shaders.py"])
        (self.root / "app/src/one.py").unlink()  # still in the index
        self.assertEqual(self.files("app/src"), ["app/src/deep/two.py"])

    def test_gate_with_a_folder_proves_the_task_test(self):
        check = lambda: self.run_check("M1.1.1", ["app"], "app/tests/check_a.py")  # noqa: E731
        self.assertFalse(check()["passed"])
        self.write("app/tests/check_a.py", PASS)
        self.assertTrue(check()["passed"])
        record = self.full()[-1]
        self.assertEqual(record["inputs"], ["app"])
        self.assertIn("app/tests/check_a.py", record["files"])
        self.assertEqual(work.work("resume", path=self.info)["latest_check"]["files"], ["app"])

        self.write("app/src/new.py")
        error = self.gate("M1.1.1")["error"]
        self.assertIn("app/src/new.py", error)
        (self.root / "app/src/new.py").unlink()
        (self.root / "app/src/one.py").unlink()
        self.assertIn("app/src/one.py", self.gate("M1.1.1")["error"])
        self.write("app/src/one.py")
        self.assertNotIn("error", self.gate("M1.1.1"))


class PackedRecords(V04):
    def setUp(self):
        super().setUp()
        for n in range(30):
            self.write(f"src/f{n}.py", str(n))
        self.all = ["check_x.py", "main.py", "src"]

    def test_later_records_hold_only_changes(self):
        self.green(files=self.all)
        self.write("src/f3.py", "changed")
        (self.root / "src/f4.py").unlink()
        self.run_check("M1.1.1", self.all)
        first, second, third = self.raw()
        self.assertEqual(len(first["files"]), 32)
        self.assertEqual((list(second["files"]), second["base"]), (["check_x.py"], first["id"]))
        self.assertEqual((list(third["files"]), third["dropped"]), (["src/f3.py"], ["src/f4.py"]))
        full = self.full()[-1]
        self.assertEqual(len(full["files"]), 31)
        self.assertNotIn("base", full)
        self.assertEqual(full["files"], work._hash_files(self.root, work._files(self.info, self.all)))
        self.assertNotIn("error", self.gate("M1.1.1"))

    def test_record_without_its_base_is_no_evidence(self):
        self.green(files=self.all)
        log = self.docs / "checks/M1.md"
        lines = log.read_text(encoding="utf-8").splitlines()
        first = self.raw()[0]["id"]
        log.write_text("\n".join(l for l in lines if f'"id":"{first}"' not in l), encoding="utf-8")
        self.assertEqual(self.full(), [])
        self.assertIn("no passing check", self.gate("M1.1.1")["error"])

    def test_unrelated_files_stay_complete(self):
        self.run_check("M1.1.1", self.all)
        self.write("check_ok.py", PASS)
        self.run_check("M1.1.1", ["check_ok.py"], "check_ok.py")
        self.assertNotIn("base", self.raw()[-1])

    def test_compact_keeps_every_record(self):
        self.green(files=self.all)
        log = self.docs / "checks/M1.md"
        text = log.read_text(encoding="utf-8")
        for record, whole in zip(self.raw(), self.full()):  # as v0.3 wrote them
            text = text.replace(work._metadata(record), work._metadata(whole))
        log.write_text(text, encoding="utf-8")
        before = self.full()
        self.assertEqual(len(self.raw()[1]["files"]), 32)
        r = work.work("compact", path=self.info)
        self.assertNotIn("error", r)
        self.assertLess(r["compacted"]["bytes_after"], r["compacted"]["bytes_before"])
        self.assertEqual(self.full(), before)
        self.assertEqual(len(self.raw()[1]["files"]), 1)
        self.assertNotIn("error", self.gate("M1.1.1"))

    def test_base_before_a_release_mark_still_counts(self):
        record = {"id": "a", "files": {"x": "1", "y": "2"}, "hash": "lf"}
        later = {"id": "b", "base": "a", "files": {"y": "3"}, "dropped": [], "hash": "lf"}
        text = "\n".join([f"<!-- overlord-check {json.dumps(record)} -->", "<!-- overlord-release 1 -->",
                          f"<!-- overlord-check {json.dumps(later)} -->"])
        found = work._log_checks(text, recent=True)
        self.assertEqual([(c["id"], c["files"]) for c in found], [("b", {"x": "1", "y": "3"})])


class ReadDuringCheck(V04):
    def start(self):
        self.write("check_x.py", "import time, pathlib\npathlib.Path('started').touch()\n"
                                 "while not pathlib.Path('stop').exists(): time.sleep(0.02)\n")
        done = {}
        thread = threading.Thread(target=lambda: done.update(self.run_check("M1.1.1", ["check_x.py"])))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(lambda: (self.root / "stop").touch())
        deadline = time.monotonic() + 20
        while not (self.root / "started").exists():
            self.assertLess(time.monotonic(), deadline, done)
            time.sleep(0.02)
        return thread, done

    def test_reading_works_and_writing_says_why_not(self):
        thread, done = self.start()
        begin = time.monotonic()
        r = work.work("resume", path=self.info)
        self.assertLess(time.monotonic() - begin, 3)
        self.assertEqual(r["running_check"]["item"], "M1.1.1")
        self.assertIn("check_x.py", r["running_check"]["command"])
        for words in ("Nothing is blocked", "Wait for it", "`running` status line"):
            self.assertIn(words, r["next_action"])
        self.assertNotIn("usual", r["next_action"])  # it never ran before
        self.assertEqual(set(r["running_check"]), {"command", "item", "started"})
        self.assertIn("roadmap_slice", work.work("roadmap", path=self.info))
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])
        with self.assertRaisesRegex(OSError, "A check is running.*check_x.py"):
            work.work("gate", path=self.info, item="M1.1.1")
        for command in (["work.py", "gate", "--id=M1.1.1"], ["intake.py", "advance", "--step=1.1", "new"]):
            said = subprocess.run([sys.executable, "-B", str(self.info.parent / command[0]), *command[1:]], capture_output=True, encoding="utf-8")
            said = json.loads(said.stdout)
            self.assertEqual((said["status"], "Nothing is blocked" in said["error"]), ("Running", True), said)
        (self.root / "stop").touch()
        thread.join()
        self.assertTrue(done["passed"], done)
        self.assertNotIn("running_check", work.work("resume", path=self.info))

    def test_a_running_check_says_how_long_it_took_when_it_last_passed(self):
        log = self.root / "overlord/docs/checks/M1.md"
        self.write("check_x.py", "")
        self.assertTrue(self.run_check("M1.1.1", ["check_x.py"])["passed"])
        log.write_text(re.sub(r'"seconds": ?\d+', '"seconds":118', log.read_text(encoding="utf-8")), encoding="utf-8")
        self.write("check_x.py", "raise SystemExit(1)\n")
        self.assertFalse(self.run_check("M1.1.1", ["check_x.py"])["passed"])  # a failure ends early and says nothing about it
        self.start()
        r = work.work("resume", path=self.info)
        self.assertEqual(r["running_check"]["usual_seconds"], 118)
        self.assertRegex(r["next_action"], r"since \d\d:\d\d:\d\d, usually 2 min: `")
        self.assertEqual(work.work("status", path=self.info)["dashboard"]["running"], r["running_check"])

    def test_a_killed_check_leaves_no_trace(self):
        intake._running_path(self.info).write_text('{"command": "old"}', encoding="utf-8")
        self.assertNotIn("running_check", work.work("resume", path=self.info))
        self.assertFalse(intake._running_path(self.info).exists())

    @unittest.skipUnless(os.name == "nt", "Windows blocks replacing an open file")
    def test_replace_waits_for_a_reader(self):
        target = self.root / "main.py"
        reader = target.open(encoding="utf-8")
        threading.Timer(0.3, reader.close).start()
        intake._atomic_write(target, "new")
        self.assertEqual(target.read_text(encoding="utf-8"), "new")


class Commits(V04):
    tasks = ("  - [ ] M1.1.1 T Adds | test: check_x.py\n  - [ ] M1.1.2 T Subtracts | test: check_x.py\n")

    def gate_task(self, item):
        self.write("check_x.py", "raise SystemExit(1)\n")
        self.green(item)
        return self.gate(item)

    def test_no_repository_no_hint(self):
        r = self.gate_task("M1.1.1")
        self.assertNotIn("commit", r)
        self.assertNotIn("uncommitted", r)

    def test_gate_names_the_commit_and_what_was_skipped(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        r = self.gate_task("M1.1.1")
        self.assertEqual(r["commit"], "M1.1.1: Adds")
        self.assertNotIn("uncommitted", r)
        r = self.gate_task("M1.1.2")
        self.assertEqual((r["commit"], r["uncommitted"]), ("M1.1.2: Subtracts", ["M1.1.1"]))


class DelegatedSignoff(V04):
    def setUp(self):
        super().setUp()
        self.green()
        for item in ("M1.1.1", "M1.1", "M1"):
            self.check(item)
            self.assertNotIn("error", self.gate(item))
        workspace.inspect(self.info)

    def sign(self, **more):
        return work.work("gate", path=self.info, item="M1", signoff=True, **more)

    def test_delegated_signoff_waits_for_review(self):
        self.assertIn("approve module", self.sign(delegated=True)["error"])
        r = self.sign(approved=True, delegated=True)
        self.assertEqual(r["review_pending"], ["M1"])
        self.assertIn("review: pending", self.roadmap())
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])
        self.assertEqual(work.work("resume", path=self.info)["review_pending"], ["M1"])
        self.assertIn("error", self.sign())
        self.assertNotIn("review_pending", self.sign(approved=True))
        self.assertIn("reviewed: ", self.roadmap())
        self.assertNotIn("review: pending", self.roadmap())

    def test_ordinary_signoff_is_unchanged(self):
        self.assertNotIn("review_pending", self.sign(approved=True))
        self.assertNotIn("review", self.roadmap())


class PlatformWording(unittest.TestCase):
    def action(self, platforms):
        rm = roadmap.Roadmap.parse("# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 A | depends: none | platforms: "
                                   f"{platforms} | hunted: 2026-12-01 | docs: none\n- [x] M1.1 F B | gate: x\n  - [x] M1.1.1 T C | test: t.py | red: a | green: b\n")
        return roadmap.position(rm, [])[2]

    def test_machine_advice_only_with_several_platforms(self):
        self.assertEqual(self.action("win32"), "Run the tests that its changes affect on win32, then gate module M1.")
        self.assertIn("switching machines", self.action("win32, linux"))


if __name__ == "__main__":
    unittest.main()
