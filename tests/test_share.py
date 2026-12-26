"""How much of the computer the checks of a project take: what is free, or what the project says, also for builds that a test starts."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_files  # noqa: E402
import test_batch  # noqa: E402
import test_v04  # noqa: E402

SETTING = "overlord/_config/checks.json"
TOLD = ("CARGO_BUILD_JOBS", "CMAKE_BUILD_PARALLEL_LEVEL", "PYTEST_XDIST_AUTO_NUM_WORKERS")
LOOK = """import json, os
print(json.dumps({"nice": os.nice(0) if os.name != "nt" else None, "cores": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None, "env": dict(os.environ)}))
"""


class Share(test_batch.Project):
    def look(self, jobs=3, **env):
        self.write("look.py", LOOK)
        clean = {name: value for name, value in os.environ.items() if name not in (*TOLD, "MAKEFLAGS", "CARGO_HOME")}
        with mock.patch.dict(os.environ, {**clean, "CARGO_HOME": str(self.root / "no-cargo"), **env}, clear=True), tempfile.TemporaryFile() as output:
            self.assertEqual(project_files.run([sys.executable, "look.py"], self.root, None, output, jobs=jobs), 0)
            output.seek(0)
            return json.loads(output.read())

    def test_a_build_hears_how_many_workers_it_may_start(self):
        env = self.look()["env"]
        self.assertEqual({env[name] for name in (*TOLD, "OVERLORD_JOBS")}, {"3"})
        if sys.platform == "linux":
            self.assertEqual(env["MAKEFLAGS"], f"-l{max(1, int(os.cpu_count() * .85))}")

    def test_what_the_user_set_stays(self):
        env = self.look(CARGO_BUILD_JOBS="7", MAKEFLAGS="-j2", CMAKE_BUILD_PARALLEL_LEVEL="")["env"]
        self.assertEqual([env[name] for name in (*TOLD, "MAKEFLAGS")], ["7", "", "3", "-j2"])

    def test_the_settings_of_cargo_stay_too(self):
        for text, says in (("[build]\njobs = 4\n", True), ("# x\n[net]\nretry = 2\n\n[build]\ntarget-dir = 't'\n  jobs=4\n", True), ("build.jobs = 4\n", True), ("build = { jobs = 4 }\n", True),
                           ("[build]\ntarget-dir = 't'\n[other]\njobs = 4\n", False), ("[build]\n# jobs = 4\n", False), ("", False)):
            with self.subTest(text):
                self.write(".cargo/config.toml", text)
                self.assertEqual("CARGO_BUILD_JOBS" not in self.look()["env"], says)
                self.assertEqual(self.look(CARGO_BUILD_JOBS="7")["env"]["CARGO_BUILD_JOBS"], "7")

    @unittest.skipUnless(sys.platform == "linux", "GNU make")
    def test_make_alone_still_does_one_thing_after_the_other(self):
        try:
            subprocess.run(["make", "--version"], capture_output=True, check=True)
        except OSError:
            self.skipTest("no make here")
        self.write("Makefile", "all: a b\na:\n\t@sleep .3; echo a\nb:\n\t@echo b\n")
        with tempfile.TemporaryFile() as output:
            self.assertEqual(project_files.run(["make"], self.root, None, output, jobs=4), 0)
            output.seek(0)
            self.assertEqual(output.read().split(), [b"a", b"b"])

    def test_the_project_says_how_much(self):
        usual, mine = self.look(), os.getpriority(os.PRIO_PROCESS, 0) if os.name != "nt" else None
        self.write(SETTING, '{"cores": 1, "nice": 17}')
        said = self.look()
        if os.name != "nt":
            self.assertEqual((usual["nice"], said["nice"]), (max(5, mine), max(17, mine)))
            self.write(SETTING, '{"nice": 0}')
            self.assertEqual(self.look()["nice"], mine)
        if usual["cores"]:
            self.assertEqual(said["cores"], 1)
            self.assertEqual(usual["cores"], len(os.sched_getaffinity(0)))  # Overlord itself keeps all of them

    def test_batches_keep_to_it_too(self):
        self.write(SETTING, '{"cores": 1}')
        files = [self.case(f"test_{n}", "time.sleep(.2); self.assertEqual(os.environ['CMAKE_BUILD_PARALLEL_LEVEL'], '1')") for n in range(3)]
        with mock.patch.dict(os.environ):
            os.environ.pop("CMAKE_BUILD_PARALLEL_LEVEL", None)
            found = self.run_batches(files)
        self.assertEqual((found.code, found.at_once), (0, 1), self.output)

    def test_a_wrong_setting(self):
        for text, words in (('{"cores": 0}', "cores in"), ('{"cores": "8"}', "cores in"), ('{"cores": true}', "cores in"), ('{"nice": 20}', "nice in"), ('{"nice": -1}', "nice in"), ('{"nice": null}', "nice in")):
            self.write(SETTING, text)
            with self.subTest(text), self.assertRaisesRegex(ValueError, words):
                project_files.share(self.root)
        self.assertEqual(project_files.share(None), (None, 5))


class Check(test_v04.V04):
    def test_a_check_says_a_wrong_setting_before_it_runs(self):
        self.write(SETTING, '{"cores": 0}')
        self.assertIn("cores in overlord/_config/checks.json is a whole number from 1", self.run_check("M1.1.1", ["check_x.py", "main.py"])["error"])
        self.write(SETTING, '{"cores": 1}')
        self.assertNotIn("error", self.run_check("M1.1.1", ["check_x.py", "main.py"]))


if __name__ == "__main__":
    unittest.main()
