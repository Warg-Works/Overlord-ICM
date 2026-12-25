"""Runs are timed and not limited. Only one that writes nothing for a long time is stopped, or one that has a limit of its own."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline  # noqa: E402
import planted  # noqa: E402
import project_files  # noqa: E402
import work  # noqa: E402
import test_v04  # noqa: E402
import test_v06  # noqa: E402
import test_v10  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SETTINGS = "overlord/_config/checks.json"
OLD = '{"default_timeout_seconds": 1, "max_timeout_seconds": 1}'  # a project's own values from before v0.14.1
QUIET = "import time\nprint('waits for the database')\ntime.sleep(60)\n"  # not flushed: Python keeps such a line to itself in a file


def only(case):
    """The fixtures of another test case, without its tests."""
    return type(case.__name__, (case,), {name: None for name in dir(case) if name.startswith("test")})


class Runs(unittest.TestCase):
    def run_code(self, code, seconds=None, silent=None):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, tempfile.TemporaryFile() as output:
            try:
                return project_files.run([sys.executable, "-c", code], folder, seconds, output, silent)
            finally:
                output.seek(0)
                self.output = output.read().decode()

    def test_the_end_is_noticed_at_once(self):
        self.assertEqual(self.run_code("import time; print(time.time()); raise SystemExit(3)", silent=1800), 3)
        self.assertLess(time.time() - float(self.output), 0.7)  # it looks for output once a second

    def test_silence_stops_it_and_keeps_its_last_words(self):
        with self.assertRaises(project_files.Silent) as stop:
            self.run_code(QUIET, silent=2)
        self.assertRegex(str(stop.exception), r"^wrote nothing for 2 seconds, after [2-9] seconds in all")
        self.assertEqual(self.output.strip(), "waits for the database")

    def test_every_output_starts_the_time_again(self):
        self.assertEqual(self.run_code("import time\nfor n in range(10): print(n); time.sleep(.3)", silent=2), 0)

    def test_a_limit_of_its_own_holds_also_while_it_writes(self):
        with self.assertRaises(subprocess.TimeoutExpired) as stop:
            self.run_code("import time\nfor n in range(600): print(1); time.sleep(.1)", seconds=1)
        self.assertNotIsInstance(stop.exception, project_files.Silent)
        self.assertEqual(stop.exception.timeout, 1)


class Left(unittest.TestCase):
    def test_what_a_killed_check_leaves_behind_ends_by_itself(self):
        self.assertIn(" + 300", test_v04.WAITS)
        for code in (test_v04.WAITS.replace(" + 300", " + 1"), test_v04.WAITS.replace("until =", "pathlib.Path('started').unlink()\nuntil =")):  # nobody comes; the folder is gone
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                said = subprocess.run([sys.executable, "-c", code], cwd=folder, capture_output=True, text=True, timeout=60)
            self.assertIn("nobody said stop", said.stderr)


class Setting(test_v04.V04):
    def test_whole_minutes_or_never(self):
        for text, seconds in (("{}", 1800), (OLD, 1800), ('{"max_timeout_seconds": "7200"}', 1800), ('{"stop_after_silent_minutes": 5}', 300),
                              ('{"stop_after_silent_minutes": "never"}', None)):
            self.write(SETTINGS, text)
            self.assertEqual(project_files.silence(self.root), seconds, text)
        (self.root / SETTINGS).unlink()
        self.assertEqual(project_files.silence(self.root), 1800)
        self.assertEqual(json.loads((REPO / SETTINGS).read_text(encoding="utf-8")), {"stop_after_silent_minutes": 30})

    def test_anything_else_is_named(self):
        self.write("check_x.py", "")
        for text in ("[]", "{", '{"stop_after_silent_minutes": 0}', '{"stop_after_silent_minutes": 1.5}', '{"stop_after_silent_minutes": true}', '{"stop_after_silent_minutes": null}'):
            self.write(SETTINGS, text)
            self.assertIn(SETTINGS, self.run_check("M1.1.1", ["check_x.py"])["error"], text)


class Checks(test_v04.V04):
    def check(self, code, **more):
        self.write("check_x.py", code)
        return work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py"], kind="behavior", item="M1.1.1", **more)

    def last(self):
        return work._checks(self.info)[-1]

    def test_old_settings_and_old_records_cut_nothing_off(self):
        self.write(SETTINGS, OLD)
        r = self.check("import time\ntime.sleep(1.6)\n")
        self.assertTrue(r["passed"], r)
        self.assertEqual((self.last()["seconds"], "timeout" in self.last()), (2, False))
        log = self.root / "overlord/docs/checks/M1.md"
        log.write_text(log.read_text(encoding="utf-8").replace('"seconds":2', '"seconds":2,"timeout_seconds":1'), encoding="utf-8")
        self.assertEqual(self.last()["timeout_seconds"], 1)
        self.assertNotIn("timeout_seconds", work.work("resume", path=self.info)["latest_check"])  # it was Overlord's limit, not the caller's

    def test_a_limit_that_the_caller_gives_is_the_only_one(self):
        with mock.patch.object(work, "_run", side_effect=[0, 1, 0]) as run:
            self.check("", timeout_seconds=100000)
            self.assertEqual(run.call_args.args[2:3] + run.call_args.args[4:], (100000, None))  # it may also be silent for so long
            self.assertEqual((self.last()["timeout"], work.work("resume", path=self.info)["latest_check"]["timeout_seconds"]), (100000, 100000))
            self.check("")
            self.assertEqual(run.call_args.args[2:3] + run.call_args.args[4:], (None, 1800))
        for wrong in (0, -1, 1.5):
            self.assertIn("whole number", self.check("", timeout_seconds=wrong)["error"])

    def test_a_silent_run_is_neither_red_nor_green(self):
        with mock.patch.object(project_files, "MINUTE", 2):
            self.write(SETTINGS, '{"stop_after_silent_minutes": 1}')
            r = self.check(QUIET)
        self.assertEqual((r["passed"], r["exit_code"], self.last()["error"]), (False, None, "silent"))
        for words in ("wrote nothing for 2 seconds, after ", "stop_after_silent_minutes in overlord/_config/checks.json", "waits for the database"):
            self.assertIn(words, r["output"])
            self.assertIn(words, self.last()["output_tail"])
        self.assertTrue(self.check("")["passed"])
        self.assertIn("no failing check", work.work("gate", path=self.info, item="M1.1.1")["error"])

    def test_failed_tests_run_again_under_the_same_rule(self):
        calls = []
        with mock.patch.object(work, "_run", side_effect=lambda *a: calls.append(a) or 0), mock.patch.object(work, "_only", return_value=["python3", "check_x.py"]):
            work._flaky(self.info, [], ["python3"], self.root, None, ["a"], 1800)
        self.assertEqual(calls[0][2:3] + calls[0][4:], (None, 1800))

    @unittest.skipIf(os.name == "nt", "Windows ends a program without telling it")
    def test_a_check_that_the_user_ends_takes_its_programs_along(self):
        self.write("check_x.py", "import pathlib, time\nfor n in range(600): pathlib.Path('alive').write_text(str(n)); time.sleep(.05)\n")
        for number in (signal.SIGTERM, signal.SIGHUP):
            (self.root / "alive").unlink(missing_ok=True)
            check = subprocess.Popen([sys.executable, "-B", "overlord/tooling/work.py", "check", "--kind=behavior", "--id=M1.1.1", "--command=python3",
                                      "--command=check_x.py", "--file=check_x.py"], cwd=self.root, stdout=subprocess.DEVNULL, start_new_session=True)
            deadline = time.monotonic() + 20
            while not (self.root / "alive").exists():
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.02)
            check.send_signal(number)
            self.assertEqual(check.wait(10), 128 + number)
            before = (self.root / "alive").read_text()
            time.sleep(.3)
            self.assertEqual((self.root / "alive").read_text(), before)
            self.assertNotIn("running_check", work.work("resume", path=self.info))


class Pipeline(test_v04.V04):
    def steps(self, code, **more):
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "unit", "command": ["python3", "-c", code], "inputs": ["src"], **more}]}))

    def test_a_step_ends_by_silence_or_by_its_own_limit(self):
        self.steps(QUIET)
        with mock.patch.object(project_files, "MINUTE", 2):
            self.write(SETTINGS, '{"stop_after_silent_minutes": 1}')
            step = pipeline.run(self.root)["steps"][0]
        self.assertEqual((step["result"], step["output"]), ("failed", "waits for the database"))
        self.assertIn("wrote nothing for 2 seconds", step["error"])
        with mock.patch.object(project_files, "run", return_value=0) as run:
            pipeline.run(self.root)
            self.assertEqual(run.call_args.args[2:3] + run.call_args.args[4:], (None, 60))
            self.steps(QUIET, timeout=7200)
            pipeline.run(self.root, ci=True)  # also with the inputs that passed
            self.assertEqual(run.call_args.args[2:3] + run.call_args.args[4:], (7200, None))


class Mutates(only(test_v06.Mutated)):
    def runs(self, *ends, **more):
        with mock.patch.object(planted, "run", side_effect=ends) as run, mock.patch.object(planted, "_write"):
            r = self.mutate(self.change("n > 3", "n >= 3"), **more)
        return r, [call.args[2:3] + call.args[4:] for call in run.call_args_list]

    def test_only_the_runs_with_a_change_have_a_limit(self):
        self.assertEqual(self.runs(0, 1)[1], [(None, 1800), (30,)])
        self.assertEqual(self.runs(0, 1, timeout_seconds=9000)[1], [(9000, None), (30,)])
        self.assertEqual(self.runs(0, 1, timeout_seconds=9)[1], [(9, None), (9,)])
        self.assertIn("wrote nothing for 30 minutes, after 47 minutes", self.runs(project_files.Silent("x", 1800, 2820))[0]["error"])
        self.assertIn("more than 9 seconds", self.runs(subprocess.TimeoutExpired("x", 9), timeout_seconds=9)[0]["error"])


class LastRun(only(test_v04.ReadDuringCheck)):
    def test_a_running_check_says_how_long_the_last_run_took(self):
        log = self.root / "overlord/docs/checks/M1.md"

        def ran(code, seconds, **more):
            self.write("check_x.py", code)
            self.run_check("M1.1.1", ["check_x.py"], **more)
            text = log.read_text(encoding="utf-8")
            at = text.rindex('"seconds":')
            log.write_text(text[:at] + re.sub(r'^"seconds":\d+', f'"seconds":{seconds}', text[at:]), encoding="utf-8")

        ran("raise SystemExit(1)\n", 4)
        self.assertEqual(self.said(), "failed after 4 seconds")
        ran("", 118)
        self.assertEqual(self.said(), "took 2 minutes")
        ran("raise SystemExit(1)\n", 4)
        self.assertEqual(self.said(), "failed after 4 seconds, and the last that passed took 2 minutes")
        with mock.patch.object(work, "_run", side_effect=subprocess.TimeoutExpired("x", 9)):
            ran("", 9)  # cut off: that says nothing
        self.assertEqual(self.said(), "failed after 4 seconds, and the last that passed took 2 minutes")

    def said(self):
        (self.root / "stop").unlink(missing_ok=True)
        (self.root / "started").unlink(missing_ok=True)
        thread, _ = self.start()
        r = work.work("status", path=self.info)
        (self.root / "stop").touch()
        thread.join()
        log = self.root / "overlord/docs/checks/M1.md"
        text = log.read_text(encoding="utf-8")
        log.write_text(text[:text.rindex("- **Passed**")], encoding="utf-8")  # as if that run had never been
        self.assertIn(f", its last run {r['running_check']['last_run']}: `", r["next_action"])
        self.assertEqual(r["dashboard"]["running"], r["running_check"])
        return r["running_check"]["last_run"]

    def test_the_page_says_it_too(self):
        self.assertIn("data.running.last_run", (REPO / "overlord/tooling/status_view.html").read_text(encoding="utf-8"))


NODE = shutil.which("node")


@unittest.skipUnless(NODE and subprocess.run([NODE, "-e", "process.exit(process.features.typescript ? 0 : 1)"]).returncode == 0, "needs a Node.js that runs TypeScript")
class OpenCode(only(test_v10.Plugins)):
    SPY = """
        import child from "node:child_process"
        import { appendFileSync } from "node:fs"
        import { syncBuiltinESMExports } from "node:module"
        import { promisify } from "node:util"
        const real = child.execFile
        const spy = (...all) => real(...all)
        spy[promisify.custom] = (file, args, options) => {
          if (args.some((arg) => arg.endsWith("work.py"))) appendFileSync("calls", JSON.stringify([args.slice(args.findIndex((arg) => arg.endsWith("work.py")) + 1), options.timeout, "signal" in options]) + "\\n")
          return real[promisify.custom](file, args, options)
        }
        child.execFile = spy
        syncBuiltinESMExports()"""

    def test_no_limit_around_what_runs_tests(self):
        (self.root / "run.mjs").write_text(self.SPY + self.RUN, encoding="utf-8")
        (self.root / "check_x.py").write_text("", encoding="utf-8")
        check = {"command": ["python3", "check_x.py"], "files": ["check_x.py"], "id": "M1.1.1"}
        self.call("overlord-work", "overlord_check", **check)
        self.call("overlord-work", "overlord_check", **check, timeout_seconds=100000)
        self.call("overlord-work", "overlord_work", action="gate", id="M1")
        self.call("overlord-work", "overlord_work", action="roadmap")
        calls = [json.loads(line) for line in (self.root / "calls").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(args[0], limit, abort) for args, limit, abort in calls], [("check", 0, True), ("check", 0, True), ("gate", 0, True), ("roadmap", 30000, True)])
        self.assertEqual([[arg for arg in args if arg.startswith("--timeout")] for args, *_ in calls[:2]], [[], ["--timeout=100000"]])


class Texts(unittest.TestCase):
    def test_nothing_names_the_old_limits(self):
        files = [REPO / "README.md", REPO / "docs/settings.md", *(f for place in ("overlord", ".opencode", ".claude", ".agents") for f in (REPO / place).rglob("*")
                                       if f.is_file() and f.suffix in (".md", ".json", ".py", ".ts", ".html") and "node_modules" not in f.parts)]
        for file in files:
            said = file.read_text(encoding="utf-8")
            for old in ("max_timeout_seconds", "default_timeout_seconds", "How long may one check run"):
                self.assertNotIn(old, said, file)

    def test_the_setting_is_explained_where_it_is_looked_for(self):
        for name in ("docs/settings.md", "overlord/agent.md"):
            self.assertIn("stop_after_silent_minutes", (REPO / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
