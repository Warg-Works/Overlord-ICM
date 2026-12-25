"""The user's home folder, and with it their name, stays out of what Overlord writes into a project. All names here are invented."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import codemap  # noqa: E402
import intake  # noqa: E402
import pipeline  # noqa: E402
import private  # noqa: E402
import spec  # noqa: E402
import test_v04  # noqa: E402
import work  # noqa: E402

NAME = "annexample"


def home(folder, **more):
    """An environment whose home is `folder`."""
    return mock.patch.dict(os.environ, {"USERPROFILE": folder, "HOME": folder, "HOMEDRIVE": "", "HOMEPATH": "", "TEMP": "", "TMP": "", **more})


class Forms(unittest.TestCase):
    def expect(self, folder, cases, **more):
        with home(folder, **more):
            for text, wanted in cases.items():
                with self.subTest(text):
                    self.assertEqual(private.clean(text), wanted)

    def test_each_form_of_a_windows_home(self):
        self.expect(r"C:\Users\annexample", {
            r"in C:\Users\annexample\app\a.py:3": r"in ~\app\a.py:3",
            "C:/Users/annexample/app": "~/app",
            r'"C:\\Users\\annexample\\app"': r'"~\\app"',
            r'"one\nC:\\Users\\annexample\\app"': r'"one\n~\\app"',
            r"C:\\\\Users\\\\annexample\\\\app": r"~\\\\app",
            "/c/Users/annexample/app": "~/app",
            "/mnt/c/Users/annexample/app": "~/app",
            "/cygdrive/c/Users/annexample": "~",
            r"\Users\annexample\app": r"~\app",
            "file:///C:/Users/annexample/app": "file:///~/app",
            "file:///c%3A/Users/annexample/app": "file:///~/app",
            "path=C%3A%5CUsers%5Cannexample%5Capp": "path=~%5Capp",
            r"c:\users\ANNEXAMPLE\app": r"~\app",
            r"\\?\C:\Users\annexample\app": r"\\?\~\app",
            "-IC:/Users/annexample/include": "-I~/include",
            "-v /c/Users/annexample:/data": "-v ~:/data",
            "see C:\\Users\\annexample.": "see ~.",
            "\x1b[36mC:\\Users\\annexample\x1b[39m": "\x1b[36m~\x1b[39m",
            "/@fs/C:/Users/annexample/x.js": "/@fs/~/x.js",
        })

    def test_a_project_on_another_disk(self):
        """Its path has the user's name too, beside the home folder of this system."""
        def expect(tool, cases):
            private._known.cache_clear()
            self.addCleanup(private._known.cache_clear)
            with mock.patch.object(private, "__file__", tool), mock.patch.object(Path, "resolve", lambda self: self):
                self.expect("/home/annexample", cases)
        expect("/run/media/annexample/DISK/Users/ann/work/app/overlord/tooling/private.py", {
            "at /run/media/annexample/DISK/Users/ann/work/app/a.py:3": "at ~/work/app/a.py:3",
            "/run/media/annexample/OTHER/b.py": "~/OTHER/b.py",
            "/home/annexample/c.py": "~/c.py",
            "/run/media/other/d.py": "/run/media/other/d.py"})
        expect("/Volumes/DISK/home/ann/app/overlord/tooling/private.py", {"/Volumes/DISK/home/ann/app": "~/app", "/Volumes/DISK/x": "/Volumes/DISK/x"})
        expect("/srv/site/home/app/overlord/tooling/private.py", {"/srv/site/home/app/a.py": "/srv/site/home/app/a.py"})  # the project itself is nobody's home

    def test_a_command_runs_in_the_home_that_holds_the_project(self):
        """The project moved to another disk, and its old folder is still there."""
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve() / "ann"
            disk = base.parent / "disk/Users/ann"
            for place in (base, disk):
                for name in ("shop/.venv/bin/python", "tools/lint.py"):
                    (place / name).parent.mkdir(parents=True)
                    (place / name).write_text("", encoding="utf-8")
            (base / "tools/mine.py").write_text("", encoding="utf-8")
            (base / "shop/old.py").write_text("", encoding="utf-8")
            private._known.cache_clear()
            self.addCleanup(private._known.cache_clear)
            with home(str(base)), mock.patch.object(private, "__file__", str(disk / "shop/overlord/tooling/private.py")):
                found = {word: Path(private._full(f"~/{word}")) for word in ("shop/.venv/bin/python", "tools/lint.py", "tools/mine.py", "shop/old.py", "nowhere")}
            self.assertEqual(found, {"shop/.venv/bin/python": disk / "shop/.venv/bin/python", "tools/lint.py": disk / "tools/lint.py", "tools/mine.py": base / "tools/mine.py",
                                     "shop/old.py": disk / "shop/old.py",  # of this project, and missing here: the old folder's is no answer
                                     "nowhere": base / "nowhere"})

    def test_the_name_in_the_folders_of_pytest(self):
        self.expect("/home/annexample", {
            "PosixPath('/tmp/pytest-of-annexample/pytest-3/test_a0/x.log')": "PosixPath('/tmp/pytest-of-~/pytest-3/test_a0/x.log')",
            "pytest-of-annexample2": "pytest-of-annexample2"})

    def test_the_short_name_that_the_temp_folder_uses(self):
        self.expect(r"C:\Users\annexample", {
            r"C:\Users\ANNEXA~1\AppData\Local\Temp\x": r"~\AppData\Local\Temp\x",
            "c:/users/annexa~1/AppData": "~/AppData",
            r"C:\Users\ANNEXA~2\x": r"C:\Users\ANNEXA~2\x",
        }, TEMP=r"C:\Users\ANNEXA~1\AppData\Local\Temp")

    def test_homes_of_linux_and_macos(self):
        self.expect("/home/annexample", {
            "at /home/annexample/app/a.py:3": "at ~/app/a.py:3",
            '"/home/annexample"': '"~"',
            r'"one\n/home/annexample/app"': r'"one\n~/app"',
            "file:///home/annexample/app": "file://~/app",
            "file://localhost/home/annexample/app": "file://localhost~/app",
            "a:/home/annexample/bin:/bin": "a:~/bin:/bin",
            "cc -I/home/annexample/include": "cc -I~/include",
            "--out=/home/annexample/x": "--out=~/x",
            "[36m/home/annexample/x.js[39m": "[36m~/x.js[39m",
            "path=%2Fhome%2Fannexample%2Fx": "path=~%2Fx",
            "/srv/home/annexample/x": "/srv/home/annexample/x",
            "./home/annexample/x": "./home/annexample/x",
            "https://example.com/home/annexample": "https://example.com/home/annexample",
            "https://home/annexample": "https://home/annexample",
            "/home/Annexample/x": "/home/Annexample/x",
        })
        self.expect("/Users/annexample", {"/Users/annexample/app": "~/app", "/users/Annexample/app": "~/app", "/Users/annexample2": "/Users/annexample2"})

    def test_other_folders_and_the_bare_name_stay(self):
        same = [r"C:\Users\annexample2\x", r"C:\Users\annexample.old\x", r"C:\Users\annexample-2", r"C:\Users\annexample_b", r"D:\Users\annexample\x",
                "D:/Users/annexample", "/d/Users/annexample/x", r"C:\Users\other\annexample", "annexample wrote Users/annexample", r"C:\Users",
                "file:///C:/Users/annexample%20two/x", r'"C:\\Users\\annexample\u00e9\\x"']
        self.expect(r"C:\Users\annexample", {text: text for text in same})

    def test_names_with_spaces_and_letters_beyond_ascii(self):
        self.expect(r"C:\Users\Änn Example", {
            r"C:\Users\Änn Example\x": r"~\x",
            json.dumps("C:\\Users\\Änn Example\\x"): r'"~\\x"',
            "file:///C:/Users/%C3%84nn%20Example/x": "file:///~/x",
            r"/c/Users/Änn\ Example/x": "~/x",
        })

    def test_a_folder_that_names_nobody_is_no_home(self):
        self.expect("/root", {"GET /root": "GET /root"})
        self.expect("/", {"a / b": "a / b"})

    def test_cleaning_twice_changes_nothing_more(self):
        with home(r"C:\Users\annexample"):
            once = private.clean(r"C:\Users\annexample\x ~/y")
            self.assertEqual(private.clean(once), once)

    def test_output_names_files_of_the_project_relative_to_it(self):
        cases = {r'File "C:\Users\annexample\work\app\src\a.py", line 3': r'File "src\a.py", line 3',
                 "file:///C:/Users/annexample/work/app/src/a.js:3": "src/a.js:3",
                 r"cd C:\Users\annexample\work\app": "cd .",
                 r"C:\Users\annexample\work\app2\x": r"~\work\app2\x"}
        with home(r"C:\Users\annexample"):
            for text, wanted in cases.items():
                with self.subTest(text):
                    self.assertEqual(private.relative(text, r"C:\Users\annexample\work\app"), wanted)


class Commands(unittest.TestCase):
    def test_a_command_is_written_without_the_home_and_read_as_it_ran(self):
        command = ["tool", r"C:\Users\annexample\x.cfg", "-IC:/Users/annexample/inc", "~/literal", "HEAD~1"]
        with home(r"C:\Users\annexample"), mock.patch.object(private, "_homes", return_value=[("c", ("Users", NAME))]):
            made = private.record({"id": "1", "command": command})
            self.assertEqual((made["command"], made["home"]), (["tool", r"~\x.cfg", "-I~/inc", "~/literal", "HEAD~1"], [1, 2]))
            self.assertEqual(private.restore(dict(made))["command"], command)
            self.assertEqual(private.record(private.restore(dict(made))), made)
            self.assertTrue(private.same(["a", "/c/Users/annexample/x"], ["a", "C:/Users/annexample/x"]))
            self.assertNotIn("home", private.record({"id": "2", "command": ["tool", "~/literal"]}))
            made = private.record({"command": ["work.py", "check"], "parts": [{"cwd": ".", "command": command}]})
            self.assertNotIn(command, [part["command"] for part in made["parts"]])
            self.assertEqual(private.restore(made)["parts"][0]["command"], command)

    def test_a_linux_command_comes_back_too(self):
        with mock.patch.object(private, "_homes", return_value=[("", ("home", NAME))]):
            made = private.record({"command": ["cat", "/home/annexample/x", "file:///home/annexample/y"]})
            self.assertEqual(made["command"], ["cat", "~/x", "file://~/y"])
            self.assertEqual(private.restore(made)["command"], ["cat", "/home/annexample/x", "file:///home/annexample/y"])


class Home(test_v04.V04):
    """A project of a user whose home is a folder that really exists."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve() / "people" / NAME
        self.home.mkdir(parents=True)
        (self.home / "data.txt").write_text("x", encoding="utf-8")
        patch = mock.patch.dict(os.environ, {"USERPROFILE": str(self.home), "HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)

    def records(self):
        return {f.relative_to(self.root).as_posix(): f.read_bytes().decode("utf-8", "replace") for f in (self.root / "overlord").rglob("*")
                if f.is_file() and "tooling/" not in f.as_posix() or f.name in ("info.md", "graph.md")}

    def assertPrivate(self):
        for name, text in self.records().items():
            self.assertNotIn(NAME, text.lower(), name)

    def failing(self, *more):
        self.write("check_x.py", "import sys\nprint('looked in', sys.argv[1:], __file__)\nprint(sys.argv[1])\nraise SystemExit(1)\n")
        return work.work("check", path=self.info, command=["python3", "check_x.py", str(self.home / "data.txt"), *more], files=["check_x.py", "main.py"],
                         kind="behavior", item="M1.1.1")


class Written(Home):
    def test_a_failed_check_leaves_no_home_in_any_record(self):
        r = self.failing()
        self.assertIn(str(self.home), r["output"])  # whoever runs it sees the real paths
        self.assertPrivate()
        self.assertIn("~", self.raw()[-1]["output_tail"])
        self.assertEqual(self.full()[-1]["command"][2], str(self.home / "data.txt"))
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])

    def test_a_path_that_the_shortened_output_cuts_is_no_rest_of_the_name(self):
        for pad in range(0, 60, 7):
            self.write("check_x.py", f"import sys\nprint('y' * {pad}, (sys.argv[1] + ' ') * 900)\nraise SystemExit(1)\n")
            work.work("check", path=self.info, command=["python3", "check_x.py", str(self.home)], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
            self.assertEqual(re.findall(r"people|nnex|exam|mple", self.log()), [], pad)

    def test_notes_handoffs_and_the_brief(self):
        self.failing()
        said = f"Saved in {self.home}"
        work.work("handoff", path=self.info, sender="codex", receiver="opencode", notes=(said, f"Look at {self.home.as_posix()}/x", "Nothing."))
        self.assertPrivate()
        self.assertIn("Saved in ~", self.log("handoff-log.md"))
        brief = self.log("step-brief.md")
        self.assertIn("~", brief.partition("## Last check")[2])
        self.assertIn("`~` in a command is the home folder", brief)

    def test_the_command_of_the_brief_runs_again_as_it_did(self):
        self.failing()
        written = self.raw()[-1]["command"]
        self.assertTrue(written[2].startswith("~"), written)
        r = work.work("check", path=self.info, command=written, files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        self.assertIn(str(self.home / "data.txt"), r["output"])
        self.assertEqual(self.raw()[-1]["command"], written)

    def test_a_tilde_that_the_command_really_has_stays(self):
        r = self.failing("~/literal")
        self.assertIn("'~/literal'", r["output"])
        self.assertEqual(self.raw()[-1]["home"], [2])
        self.assertEqual(self.full()[-1]["command"][3], "~/literal")

    def test_a_rerun_finds_the_command(self):
        self.write("check_x.py", "import os, unittest\nclass A(unittest.TestCase):\n    def test_a(self):\n        self.fail(os.environ['USERPROFILE'])\n")
        script = str(self.home / "run.py")
        Path(script).write_text("import unittest\nunittest.main(module=None)\n", encoding="utf-8")
        work.work("check", path=self.info, command=["python3", "-m", "unittest", "check_x.py"], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        r = work.work("check", path=self.info, item="M1.1.1", rerun=True)
        self.assertEqual(r["command"], ["python3", "-m", "unittest", "check_x.A.test_a"])
        self.assertPrivate()

    def test_what_was_written_earlier_stays_until_somebody_asks(self):
        log = self.docs / "session-notes.md"
        log.write_text(f"old {self.home}\n", encoding="utf-8")
        intake._atomic_write(log, f"old {self.home}\nnew {self.home}\n")
        self.assertEqual(log.read_text(encoding="utf-8"), f"old {self.home}\nnew ~\n")

    def test_the_code_map_is_stable(self):
        self.write("main.py", f'"""Reads {self.home.as_posix()}/data."""\nx = 1\n')
        codemap.update(self.info)
        self.assertPrivate()
        self.assertNotIn("changed", codemap.update(self.info))

    def test_the_pipeline_still_skips_what_passed(self):
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [
            {"name": f"look {self.home}", "command": ["python3", "-c", "pass", str(self.home)], "inputs": ["main.py"]}]}))
        self.assertTrue(pipeline.run(self.root)["passed"])
        self.assertNotIn(NAME, (self.root / pipeline.STATE).read_text(encoding="utf-8"))
        self.assertEqual(pipeline.run(self.root)["steps"][0]["result"], "unchanged")

    def test_compact_keeps_the_commands(self):
        for _ in range(3):
            self.failing()
        before = self.full()
        self.assertNotIn("left_alone", work.work("compact", path=self.info)["compacted"])
        self.assertEqual(self.full(), before)
        self.assertPrivate()

    def test_a_design_in_the_home_folder_is_no_conflict(self):
        self.assertIsNone(work._launch_conflict("Entry point: main.py\nWorking directory: ~/app\nLaunch command: python3 main.py"))


class Redact(Home):
    def old(self):
        """Records as an earlier version wrote them."""
        with mock.patch.object(private, "clean", lambda text: text), mock.patch.object(private, "relative", lambda text, root: text):
            for _ in range(3):
                self.failing()
            self.write("check_x.py", "import sys\nprint(sys.argv[1])\n")
            work.work("check", path=self.info, command=["python3", "check_x.py", str(self.home / "data.txt")], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        (self.docs / "session-notes.md").write_bytes(f"# Notes\r\n\r\nin {self.home}\r\n".encode())
        (self.docs / "picture.png").write_bytes(b"\x89PNG\0" + str(self.home).encode())
        self.assertIn(json.dumps(str(self.home))[1:-1], self.log())

    def test_a_dry_run_lists_and_changes_nothing(self):
        self.old()
        before = self.records()
        r = work.work("redact", path=self.info, dry=True)
        self.assertEqual(self.records(), before)
        self.assertEqual(r["status"], "Preview")
        self.assertEqual(r["redact"]["files"]["overlord/docs/session-notes.md"], 1)
        self.assertGreater(r["redact"]["files"]["overlord/docs/checks/M1.md"], 4)
        self.assertIn("Git's history still holds", r["redact"]["history"])

    def test_the_records_are_cleaned_and_the_evidence_still_counts(self):
        self.old()
        before = self.full()
        r = work.work("redact", path=self.info)
        self.assertNotIn("left_alone", r["redact"])
        self.assertIn("Git's history still holds", r["redact"]["history"])
        self.assertNotIn(NAME, self.log().lower())
        self.assertEqual((self.docs / "session-notes.md").read_bytes(), b"# Notes\r\n\r\nin ~\r\n")
        self.assertIn(NAME.encode(), (self.docs / "picture.png").read_bytes())
        after = self.full()
        for field in ("id", "files", "passed", "command", "item", "commit", "exit_code", "shape"):
            self.assertEqual([c.get(field) for c in after], [c.get(field) for c in before], field)
        self.assertNotIn("error", work.work("gate", path=self.info, item="M1.1.1"))
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])
        self.assertEqual(work.work("redact", path=self.info)["redact"]["files"], {})

    def test_settings_are_named_and_left(self):
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "x", "command": ["python3", str(self.home / "x.py")]}]}))
        r = work.work("redact", path=self.info)
        self.assertEqual(r["redact"]["left_alone"], ["overlord/_config/pipeline.json"])
        self.assertIn(NAME, (self.root / "overlord/_config/pipeline.json").read_text(encoding="utf-8"))

    def test_what_the_user_was_shown_still_counts_as_shown(self):
        record = self.docs / "design-record.md"
        record.write_text(f"# Design Record\n\nRuns in {self.home}.\n", encoding="utf-8")
        self.write("docs/specification.md", f"# Specification\n\n{spec.MADE}\n")
        both = record.read_text(encoding="utf-8") + self.log("roadmap.md")
        self.info.write_text(intake._show(self.info.read_text(encoding="utf-8"), self.info, both), encoding="utf-8")
        work.work("redact", path=self.info)
        self.assertIn("Runs in ~.", record.read_text(encoding="utf-8"))
        self.assertTrue(intake._was_shown(self.info.read_text(encoding="utf-8"), self.info, record.read_text(encoding="utf-8") + self.log("roadmap.md")))

    def test_the_command_line_has_it(self):
        said = subprocess.run([sys.executable, str(self.root / "overlord/tooling/work.py"), "redact", "--dry-run"], cwd=self.root, capture_output=True, encoding="utf-8")
        self.assertIn("files", json.loads(said.stdout)["redact"], said.stdout + said.stderr)


# The inherited tests run in their own files.
for case in (Home, Written, Redact):
    for name in {n for base in case.__mro__[1:] for n in vars(base) if n.startswith("test")} - set(vars(case)):
        setattr(case, name, None)
del case

if __name__ == "__main__":
    unittest.main()
