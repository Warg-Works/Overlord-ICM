"""One lock for each project folder: whoever works in it finds the same one, whatever their environment says, and can wait for the check that has it."""
import base64
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import apart  # noqa: E402
import intake  # noqa: E402
import planted  # noqa: E402
import test_update  # noqa: E402
import test_v04  # noqa: E402
import unsaved  # noqa: E402
import update  # noqa: E402
import work  # noqa: E402

PLACES = ("TMPDIR", "TEMP", "TMP", "HOME", "USERPROFILE", "XDG_RUNTIME_DIR", "XDG_CACHE_HOME", "XDG_STATE_HOME")
WAITS = "import pathlib, time\npathlib.Path('started').touch()\nwhile not pathlib.Path('stop').exists(): time.sleep(.02)\n"


class Project(test_v04.V04):
    def elsewhere(self, name):
        """The environment of a tool that gives each session folders of its own."""
        folder = self.root.parent / f"{self.root.name}-{name}"
        folder.mkdir()
        self.addCleanup(shutil.rmtree, folder, True)
        return {**os.environ, **dict.fromkeys(PLACES, str(folder))}

    def command(self, *words, env=None):
        return [sys.executable, "-B", str(self.info.parent / "work.py"), *words], {"cwd": self.root, "env": env, "stdin": subprocess.DEVNULL, "encoding": "utf-8"}

    def ask(self, *words, env=None):
        command, how = self.command(*words, env=env)
        return json.loads(subprocess.run(command, capture_output=True, **how).stdout)

    def begin(self, env=None, code=WAITS):
        """A check of M1.1.1 in a process of its own, which ends when the file `stop` is there."""
        self.write("check_x.py", code)
        command, how = self.command("check", "--kind=behavior", "--id=M1.1.1", "--command=python3", "--command=check_x.py", "--file=check_x.py", env=env)
        check = subprocess.Popen(command, stdout=subprocess.PIPE, **how)
        self.addCleanup(lambda: ((self.root / "stop").touch(), check.wait(), check.stdout.close()))
        deadline = time.monotonic() + 60
        while not (self.root / "started").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.02)
        return check

    def end(self, check):
        (self.root / "stop").touch()
        return json.loads(check.communicate()[0])


class Same(Project):
    def test_every_process_sees_the_check_whatever_its_environment_says(self):
        check = self.begin(self.elsewhere("one"))
        for env in (None, self.elsewhere("two")):
            self.assertEqual(self.ask("status", env=env)["running_check"]["item"], "M1.1.1")
            said = self.ask("gate", "--id=M1.1.1", env=env)
            self.assertEqual((said["status"], "A check is running for M1.1.1" in said["error"]), ("Running", True), said)
        self.assertTrue(self.end(check)["passed"])
        self.assertNotIn("running_check", self.ask("status"))

    def test_so_does_a_request_to_stop(self):
        self.ask("stop", env=self.elsewhere("one"))
        self.assertIn("safe point", self.ask("roadmap", env=self.elsewhere("two"))["stop"])

    def test_a_link_to_the_project_leads_to_the_same_lock(self):
        link = self.root.parent / f"{self.root.name}-link"
        try:
            link.symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("this system makes no links here")
        self.addCleanup(link.unlink)
        with intake._lock(self.info), intake._lock(link / "overlord/tooling/info.md", read=True) as running:
            self.assertEqual(running, {})

    def test_each_folder_and_each_file_has_its_own(self):
        other = self.root / "worktree"
        shutil.copytree(self.root / "overlord", other / "overlord")
        with intake._lock(self.info), intake._lock(other / "overlord/tooling/info.md"), intake._lock(self.root / "main.py"), intake._lock(self.root / "src/main.py"):
            self.assertRaises(BlockingIOError, intake._lock(self.root / "main.py", wait=0).__enter__)
        self.assertFalse((self.root / "src").exists())


class Waiting(Project):
    def waits(self, *words, env=None):
        command, how = self.command("wait", *words, env=env)
        waiter = subprocess.Popen(command, stdout=subprocess.PIPE, **how)
        self.addCleanup(lambda: (waiter.kill(), waiter.wait(), waiter.stdout.close()))
        return waiter

    def test_it_returns_the_result_when_the_check_ends(self):
        check = self.begin(code=WAITS + "raise SystemExit('the sum is wrong')\n")
        waiter = self.waits(env=self.elsewhere("two"))
        time.sleep(1.5)
        self.assertIsNone(waiter.poll())
        done = self.end(check)
        said = json.loads(waiter.communicate()[0])
        self.assertEqual({k: said[k] for k in ("check_id", "passed", "exit_code", "command", "next_action")}, {k: done[k] for k in ("check_id", "passed", "exit_code", "command", "next_action")})
        self.assertEqual((said["checked"], "the sum is wrong" in said["output"], "running_check" in said), ("M1.1.1", True, False))

    def test_it_ends_after_the_time_that_the_shell_gives_and_the_check_goes_on(self):
        check = self.begin()
        begun = time.monotonic()
        said = self.ask("wait", "--timeout=1")
        self.assertLess(time.monotonic() - begun, 20)
        self.assertEqual((said["running_check"]["item"], "passed" in said, "work.py wait" in said["next_action"]), ("M1.1.1", False, True))
        self.assertIsNone(check.poll())
        self.assertTrue(self.end(check)["passed"])

    def test_with_nothing_to_wait_for_it_names_the_last_check(self):
        said = work.work("wait", path=self.info)
        self.assertEqual(("last_check" in said, said["next_action"].partition(". ")[0]), (False, f"No check is running in {self.root}"))
        done = self.run_check("M1.1.1", ["check_x.py"])
        said = work.work("wait", path=self.info)
        self.assertEqual((said["last_check"]["check_id"], said["last_check"]["passed"], "passed" in said), (done["check_id"], False, False))
        self.assertIn(f"No check is running in {self.root}. `last_check` ended before. ", said["next_action"])

    def test_a_check_that_was_killed_has_no_result(self):
        check = self.begin()
        waiter = self.waits()
        time.sleep(1.5)
        check.kill()
        said = json.loads(waiter.communicate()[0])
        self.assertIn("ended without a result", said["error"])
        self.assertNotIn("passed", said)

    def test_it_counts_as_nobody_who_works_here(self):
        self.ask("resume")
        self.ask("wait")
        self.assertEqual(self.ask("status")["last_command"]["action"], "resume")


class Hidden(Project):
    def test_git_shows_and_commits_nothing_of_it(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        with intake._lock(self.info), intake._announce(self.info, "python3 check_x.py", None):
            shown = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=self.root, capture_output=True, text=True).stdout
            self.assertEqual(shown, "")
            self.git("add", "-A")
        self.assertNotIn(".local", subprocess.run(["git", "ls-files"], cwd=self.root, capture_output=True, text=True).stdout)

    def test_the_worktree_of_a_finished_module_can_go_with_it(self):
        self.assertTrue(unsaved.MADE.fullmatch("overlord/.local/" + "all"))

    def test_an_original_that_a_planted_bug_replaced_is_looked_for_in_this_folder(self):
        note = work._planted_path(self.info)
        self.write("main.py", "good\n")

        def killed(command, cwd, *_, **__):
            if (self.root / "main.py").read_text(encoding="utf-8") != "good\n":
                shutil.copytree(self.root, copy, ignore_dangling_symlinks=True)
                raise SystemExit
            return 0
        copy = self.root.parent / f"{self.root.name}-copy"
        self.addCleanup(shutil.rmtree, copy, True)
        self.write("bugs.json", json.dumps([{"file": "main.py", "old": "good", "new": "bad"}]))
        with mock.patch.object(planted, "run", killed), self.assertRaises(SystemExit):
            planted.plant(self.root, "bugs.json", ["x"], self.root, None, note, lambda names: names)
        self.assertEqual(work.work("resume", path=copy / "overlord/tooling/info.md")["restored"], ["main.py"])
        self.assertEqual((copy / "main.py").read_text(encoding="utf-8"), "good\n")


@unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "rights do not hold here")
class ReadOnly(Project):
    def close(self):
        folders = [self.root / "overlord", *(one for one in (self.root / "overlord").rglob("*") if one.is_dir())]
        for folder in folders:
            folder.chmod(0o555)
        self.addCleanup(lambda: [folder.chmod(0o755) for folder in folders])

    def test_what_only_looks_goes_on_and_what_writes_says_why_not(self):
        self.close()
        self.assertEqual(work.work("resume", path=self.info)["step"], "3.4")
        self.assertIn("roadmap_slice", work.work("roadmap", path=self.info))
        with self.assertRaisesRegex(OSError, "Overlord cannot write in .*overlord"):
            work.work("weigh", path=self.info, item="M1")

    def test_a_reader_without_rights_sees_the_check(self):
        check = self.begin()
        self.close()
        lock = intake._lock_path(self.info)
        lock.chmod(0o444)
        self.assertEqual(work.work("resume", path=self.info)["running_check"]["item"], "M1.1.1")
        for folder in (self.root / "overlord").rglob("*"):
            folder.chmod(0o755)
        self.end(check)


class NoLocks(Project):
    """A project on a drive that cannot lock files, as some network drives."""

    def setUp(self):
        super().setUp()
        module, name = ("msvcrt", "locking") if os.name == "nt" else ("fcntl", "flock")
        real, self.home = getattr(__import__(module), name), self.root.parent / f"{self.root.name}-home"
        self.addCleanup(shutil.rmtree, self.home, True)

        def refuse(handle, *more):
            if self.nowhere or any(os.path.samestat(os.fstat(handle), file.stat()) for file in (self.root / "overlord/.local").iterdir()):
                raise OSError(errno.ENOLCK, "No locks available")
            return real(handle, *more)
        self.nowhere = False
        for patch in (mock.patch(f"{module}.{name}", refuse), mock.patch.object(apart, "SHARED", [self.home])):
            patch.start()
            self.addCleanup(patch.stop)

    def test_everything_goes_on_and_two_commands_still_exclude_each_other(self):
        self.assertEqual(work.work("status", path=self.info)["step"], "3.4")
        with intake._lock(self.info), mock.patch("tempfile.tempdir", str(self.root / "docs")):
            intake._running_path(self.info).write_text('{"command": "pytest"}', encoding="utf-8")
            self.assertEqual(work.work("status", path=self.info)["running_check"]["command"], "pytest")
            with self.assertRaisesRegex(BlockingIOError, "`pytest`"), intake._lock(self.info, wait=0):
                pass
        self.assertNotIn("error", work.work("weigh", path=self.info, item="M1"))

    def test_a_computer_that_cannot_lock_at_all_is_named(self):
        self.nowhere = True
        with self.assertRaisesRegex(OSError, "cannot lock files"):
            work.work("resume", path=self.info)


class Shared(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "Windows has no such places")
    def test_runs_that_cannot_write_the_home_folder_still_share_one(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(apart, "SHARED", (Path(folder),)):
            folder, found = Path(folder), set()
            (folder / "file").touch()
            for name in ("one", "two"):
                (folder / name).mkdir()
                with mock.patch.dict(os.environ, {"OVERLORD_RUNS": str(folder / "file/x")}), mock.patch("tempfile.tempdir", str(folder / name)):
                    found.add(apart.home())
            self.assertEqual(len(found), 1, found)


class Updated(test_update.Update):
    def test_the_check_of_an_older_overlord_stops_the_update(self):
        for place in (self.project.parent, self.project.parent / "session"):
            old = self.older(place)
            with self.subTest(place=place), mock.patch.object(apart, "DISK", str(self.project.parent)), old.open("a+b") as handle:
                self.assertTrue(apart.try_lock(handle))
                old.with_suffix(".running.json").write_text('{"command": "pytest", "item": "M7", "started": "14:05:00"}', encoding="utf-8")
                with self.assertRaisesRegex(BlockingIOError, "before this update still runs `pytest`"):
                    self.run_update()
            self.assertIn("v0.5.0", self.read("overlord/agent.md"))
        self.assertEqual(self.run_update()["status"], "Updated")

    def older(self, place):
        """The lock of an Overlord from before v0.20 in this temporary folder."""
        place.mkdir(exist_ok=True)
        return place / f"overlord-intake-{hashlib.sha256(os.fsencode(self.project / 'overlord/tooling/info.md')).hexdigest()}.lock"

    @unittest.skipIf(os.name == "nt", "links need a right there")
    def test_a_session_whose_old_lock_is_a_link_can_update(self):
        real, link = self.older(self.project.parent / "all"), self.older(self.project.parent / "session")
        real.touch()
        link.symlink_to(real)
        with mock.patch.object(tempfile, "gettempdir", return_value=str(link.parent)), mock.patch.object(apart, "DISK", str(self.project.parent)):
            with real.open("a+b") as handle:
                self.assertTrue(apart.try_lock(handle))
                link.with_suffix(".running.json").write_text('{"command": "pytest"}', encoding="utf-8")
                with self.assertRaisesRegex(BlockingIOError, "before this update still runs `pytest`"):
                    self.run_update()
            self.assertEqual(self.run_update()["status"], "Updated")

    def test_a_bug_that_a_killed_run_of_an_older_overlord_left_is_taken_out(self):
        for name, place in (("one.py", self.project.parent), ("two.py", self.project.parent / "session")):
            source = self.project / name
            source.write_bytes(b"limit = 2\n")
            texts = {key: base64.b64encode(text).decode("ascii") for key, text in (("original", b"limit = 1\n"), ("planted", b"limit = 2\n"))}
            lock = self.older(place)
            lock.touch()
            lock.with_suffix(".planted.json").write_text(json.dumps({"path": str(source), **texts}), encoding="utf-8")
        with mock.patch.object(apart, "DISK", str(self.project.parent)):
            self.assertEqual(self.run_update(dry=True)["status"], "Preview")
            self.assertEqual((self.read("one.py"), self.read("two.py")), ("limit = 2\n",) * 2)
            done = self.run_update()
        self.assertEqual((done["status"], sorted(done["restored"])), ("Updated", ["one.py", "two.py"]))
        self.assertEqual((self.read("one.py"), self.read("two.py")), ("limit = 1\n",) * 2)
        self.assertEqual(list(self.project.parent.rglob("*.planted.json")), [])

    def test_an_update_and_an_installation_leave_it_behind(self):
        (self.new / "overlord/.local").mkdir()
        (self.new / "overlord/.local/info.stop").write_text("stopped", encoding="utf-8")
        self.assertNotIn(".local", json.dumps(self.run_update()))
        self.assertEqual(self.git(self.project, "status", "--porcelain"), "")
        update.install(self.new, self.new.parent / "fresh")
        self.assertFalse((self.new.parent / "fresh/overlord/.local").exists())
        self.assertNotIn(".local", " ".join(update.shipped(self.new)))

    def test_taking_overlord_out_leaves_nothing_of_it(self):
        self.assertEqual(self.run_update()["status"], "Updated")
        self.assertTrue((self.project / "overlord/.local").is_dir())
        done = update.uninstall(self.new, self.project, records=True)
        self.assertEqual((done["status"], done.get("own_files")), ("Removed", None), done)
        self.assertFalse((self.project / "overlord").exists())
        with self.assertRaisesRegex(ValueError, "There is no Overlord"):
            update.uninstall(self.new, self.project)
        self.assertFalse((self.project / "overlord").exists())


for _name in [n for n in dir(Updated) if n.startswith("test_") and n not in vars(Updated)]:
    setattr(Updated, _name, None)  # those of test_update run there


if __name__ == "__main__":
    unittest.main()
