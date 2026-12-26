"""Test files run in batches, as many at once as the computer has room for. What decides gets its numbers handed in; the runs are real and small."""
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import apart  # noqa: E402
import batch  # noqa: E402
import intake  # noqa: E402
import pipeline  # noqa: E402
import project_files  # noqa: E402
import work  # noqa: E402
import test_v04  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
UNITTEST = [sys.executable, "-m", "unittest"]


def load(busy=0.1, free=20000, **more):
    return batch.Load(**{"busy": busy, "free": free, "total": 32000, "cores": 16, **more})


class Judged(unittest.TestCase):
    """What a look at the computer means."""

    def said(self, need=300, **more):
        return batch.judge(load(**more), need)

    def test_room_while_a_part_of_the_processor_stays_free_for_the_person(self):
        self.assertEqual(self.said(busy=0.78), (batch.ROOM, ""))
        self.assertEqual(self.said(busy=0.80), (batch.FULL, "the processor is busy"))  # one more would leave less than 15 %
        self.assertEqual(self.said(busy=0.96), (batch.TIGHT, "the processor is busy"))
        self.assertEqual(self.said(busy=0.40, cores=4)[0], batch.ROOM)
        self.assertEqual(self.said(busy=0.65, cores=4)[0], batch.FULL)  # one batch is a quarter of this computer
        self.assertEqual(self.said(busy=0.30, processor_waits=45)[0], batch.FULL)

    def test_memory_keeps_a_reserve_and_what_one_more_takes(self):
        self.assertEqual(self.said(free=5200), (batch.ROOM, ""))  # 15 % of 32000 are 4800
        self.assertEqual(self.said(free=5000), (batch.FULL, "memory is short"))
        self.assertEqual(self.said(free=6000, need=2000), (batch.FULL, "memory is short"))
        self.assertEqual(self.said(free=4700), (batch.TIGHT, "memory is short"))
        self.assertEqual(self.said(free=2200, total=8000, need=100)[0], batch.ROOM)  # at least 2 GB, on a small computer a quarter of it
        self.assertEqual(self.said(free=1900, total=8000, need=100)[0], batch.TIGHT)
        self.assertEqual(self.said(free=1200, total=4000, need=100)[0], batch.ROOM)
        self.assertEqual(self.said(memory_waits=3)[0], batch.FULL)
        self.assertEqual(self.said(memory_waits=12)[0], batch.TIGHT)

    def test_a_slow_disk(self):
        self.assertEqual(self.said(disk=2)[0], batch.ROOM)
        self.assertEqual(self.said(disk=60), (batch.FULL, "the disk is busy"))
        self.assertEqual(self.said(disk=250), (batch.TIGHT, "the disk is busy"))

    def test_where_something_cannot_be_measured(self):
        for unknown in ({"busy": None}, {"free": None}):
            self.assertEqual(self.said(**unknown), (batch.BLIND, "nobody can say here how busy the computer is"))


class Paced(unittest.TestCase):
    """How many batches a run has at once."""

    def pace(self, *looks, running=1):
        pace = batch.Pace()
        for one in looks:
            pace.looked(one, 300, running)
        return pace

    def test_one_always_runs(self):
        for one in (load(1.0), load(free=100), load(None), load(disk=900)):
            self.assertEqual(self.pace(one, running=0).why_not(0, [(9, True)], lambda: False), "")

    def test_one_more_only_with_room_and_only_one_run_at_a_time(self):
        self.assertEqual(batch.Pace().why_not(1, [], lambda: True), batch.LATER)  # not before it has looked
        pace = self.pace(load())
        self.assertEqual(pace.why_not(1, [], lambda: False), batch.LATER)
        self.assertEqual(pace.why_not(1, [], lambda: True), "")
        self.assertEqual(self.pace(load(.9)).why_not(1, [], lambda: True), "the processor is busy")
        self.assertEqual(pace.why_not(10, [(3, False), (3, False)], lambda: True), "as many as the processor has threads")

    def test_a_full_computer_keeps_the_number_and_a_tight_one_lowers_it(self):
        pace = batch.Pace()
        pace.level = 4
        pace.looked(load(.88), 300, 4)
        self.assertEqual(pace.why_not(3, [], lambda: False), "")  # in the place of one that ended
        self.assertEqual(pace.why_not(4, [], lambda: True), "the processor is busy")
        pace.looked(load(.99), 300, 4)
        self.assertEqual(pace.why_not(3, [], lambda: True), "the processor is busy")
        pace.looked(load(.99), 300, 3)
        pace.looked(load(.88), 300, 3)
        self.assertEqual(pace.why_not(2, [], lambda: False), "")
        self.assertNotEqual(pace.why_not(3, [], lambda: False), "")  # not back to 4 without room

    def test_two_where_nothing_can_be_measured(self):
        pace = self.pace(load(None))
        self.assertEqual(pace.why_not(1, [], lambda: True), "")
        self.assertEqual(pace.why_not(2, [], lambda: True), "nobody can say here how busy the computer is")

    def test_who_has_more_lets_the_others_go_first(self):
        pace = self.pace(load())
        self.assertEqual(pace.why_not(3, [(1, True)], lambda: True), "another run comes first")
        self.assertEqual(pace.why_not(3, [(1, False)], lambda: True), "")  # that one needs no more
        self.assertEqual(pace.why_not(3, [(3, True), (5, True)], lambda: True), "")

    def play(self, seconds, sizes, cores=16, person=0.05):
        """Runs on a made up computer. For each (batches, seconds that each keeps one thread busy, when it begins). Returns [(numbers at once, share in use)] by second."""
        runs = [{"pace": batch.Pace(), "left": left, "ends": []} for left, *_ in sizes]
        told, stepped = [], -9
        for now in range(seconds):
            for run in runs:
                run["ends"] = [end for end in run["ends"] if end > now]
            seen = [share for _, share in told[-3:]] or [person]
            busy = sum(seen) / len(seen)  # a look says what happened since the last one
            for n, run in enumerate(runs):
                if now < sizes[n][2]:
                    continue
                others = [(len(o["ends"]), o["left"] > 0) for o, (_, _, begins) in zip(runs, sizes) if o is not run and now >= begins and (o["left"] or o["ends"])]

                def step():
                    nonlocal stepped
                    if now - stepped < 3:
                        return False
                    stepped = now
                    return True

                look = now > 2 and (now + n) % 3 == 0
                if look:
                    run["pace"].looked(load(busy, cores=cores), 300, len(run["ends"]))
                while run["left"] and not run["pace"].why_not(len(run["ends"]), others, step if look else lambda: False):
                    run["ends"].append(now + sizes[n][1])
                    run["left"] -= 1
            told.append(([len(run["ends"]) for run in runs], min(1, person + sum(len(run["ends"]) for run in runs) / cores)))
        return told

    def test_a_run_alone_fills_the_computer_up_to_the_reserve_and_no_further(self):
        told = self.play(120, [(200, 10, 0)])
        self.assertEqual(told[0][0], [1])
        self.assertLessEqual(max(share for _, share in told), 0.95)
        self.assertGreaterEqual(min(have for (have,), _ in told[45:100]), 10)

    def test_three_runs_share_and_the_last_ones_get_what_the_first_gives_back(self):
        told = self.play(400, [(400, 7, 0), (150, 8, 0), (12, 9, 0)])
        self.assertTrue(all(min(have) >= 1 for have, _ in told[1:20]))
        third = [have for have, _ in told[25:60] if have[2]]
        for have in third[-5:]:
            self.assertLessEqual(max(have[:2]) - min(have[:2]), 2, third)
        self.assertLessEqual(max(share for _, share in told), 0.95)
        late = [have[0] for have, _ in told if not have[1] and not have[2] and have[0]]
        self.assertGreaterEqual(max(late), 10)

    def test_a_run_that_begins_on_a_full_computer_gets_its_share(self):
        told = self.play(300, [(400, 10, 0), (400, 10, 100)])
        self.assertGreaterEqual(told[99][0][0], 10)
        self.assertEqual(told[100][0][1], 1)  # one at once, whatever the others do
        self.assertTrue(all(abs(one - other) <= 2 for (one, other), _ in told[200:]), told[200:])
        self.assertLessEqual(max(share for _, share in told), 0.95)


class Taken(unittest.TestCase):
    """Which files go into the next batch."""

    def all(self, files, known, level=4):
        left, made, most = list(files), [], 1
        while left:
            made.append(batch.take(left, known, level, most))
            left = [f for f in left if f not in made[-1]]
            most = max(most, 2 * len(made[-1]))
        return made

    def test_every_file_goes_into_one_batch(self):
        files = [f"t{n}" for n in range(144)]
        for known in ({}, {f: 3 for f in files[:70]}, {f: n for n, f in enumerate(files)}):
            self.assertEqual(sorted(f for one in self.all(files, known) for f in one), sorted(files))

    def test_without_knowledge_it_begins_small(self):
        self.assertEqual([len(one) for one in self.all([f"t{n}" for n in range(144)], {})][:4], [1, 2, 4, 8])

    def test_the_longest_come_first_and_the_batches_take_about_the_same_time(self):
        known = {"long": 100, **{f"t{n}": 10 for n in range(60)}}
        made = self.all(known, known)
        self.assertEqual(made[0][0], "long")
        times = [sum(known[f] for f in one) for one in made]
        self.assertLessEqual(max(times), batch.MOST)
        self.assertEqual(times, sorted(times, reverse=True))  # small ones at the end: nobody waits for one long batch then
        self.assertEqual(self.all(["a", "b", "c"], {"a": 1, "b": 1.5, "c": 2}), [["c", "b", "a"]])  # not worth a second process
        self.assertEqual([len(one) for one in self.all([f"t{n}" for n in range(20)], {f"t{n}": 2 for n in range(20)}, 1)][:2], [5, 3])  # nor does a short run wait for a long batch


class Whole(unittest.TestCase):
    """How many workers a command may start that does not run in batches: the number holds until its end."""

    def test_what_is_free_now_and_never_more_than_its_share(self):
        for others, more, number in (([], {}, 12), ([], {"busy": 0}, 13), ([4], {}, 6), ([4, 1], {}, 4), ([], {"busy": .5}, 5), ([9], {"busy": 0}, 4), ([], {"free": 8000}, 3),
                                     ([], {"cores": 4, "busy": 0}, 3), ([], {"cores": 1, "busy": 0}, 1)):
            self.assertEqual(batch.workers(load(**more), others), number, (others, more))

    def test_two_on_a_busy_computer_and_one_where_memory_is_short(self):
        self.assertEqual(batch.workers(load(busy=1), [13, 2]), 2)
        self.assertEqual(batch.workers(load(busy=1, free=5000), []), 1)
        self.assertEqual(batch.workers(load(memory_waits=12), []), 1)

    def test_two_where_nobody_can_say(self):
        self.assertEqual(batch.workers(load(busy=None), []), 2)
        self.assertEqual(batch.workers(load(free=None), []), 2)

    def test_the_command_of_one_worker(self):
        for head, one in ((["node", "--test"], "--test-concurrency=1"), (["npx", "vitest", "run"], "--no-file-parallelism"), (["npx", "jest"], "--maxWorkers=1"),
                          (["node_modules/.bin/playwright", "test"], "--workers=1")):
            self.assertEqual(batch.one_worker(head, "/t/1-x")[:len(head) + 1], [*head, one])
        self.assertEqual(batch.one_worker(["npx", "playwright", "test"], "/t/1-x")[-1], "--output=/t/1-x/results")  # it empties that folder when it begins
        for head in (["pytest", "-q"], ["python3", "-m", "unittest"], ["node", "tools/run.js"]):
            self.assertEqual(batch.one_worker(head, "/t/1-x"), head)


class Split(unittest.TestCase):
    """Which commands can run in batches."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for name in ("tests/test_a.py", "tests/test_b.py", "tests/deep/test_c.py", "tests/a.test.js", "tests/b.test.js", "setup.js", "run.py"):
            self.write(name, "")

    def write(self, name, text):
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(text, encoding="utf-8")

    def split(self, *command, **more):
        return batch.split(self.root, self.root, list(command), **more)

    def test_a_known_runner_with_files_at_its_end(self):
        python, js = ["tests/test_a.py", "tests/test_b.py"], ["tests/a.test.js", "tests/b.test.js"]
        for head, files in ((["python3", "-m", "unittest"], python), (["python3", "-m", "unittest", "-v"], python), (["node", "--test"], js),
                            (["node", "--import", "./setup.js", "--test", "--test-reporter=spec"], js), (["pytest"], python),
                            (["python3", "-m", "pytest", "-q", "-m", "not slow"], python), (["uv", "run", "--locked", "pytest", "-x"], python)):
            self.assertEqual(self.split(*head, *files), (head, files))

    def test_the_project_names_its_own_runner(self):
        self.assertIsNone(self.split("npx", "playwright", "test", "tests/a.test.js", "tests/b.test.js"))
        self.write("overlord/_config/affected.json", '{"runners": {".js": ["npx", "playwright", "test"]}}')
        self.assertEqual(self.split("npx", "playwright", "test", "tests/a.test.js", "tests/b.test.js")[0], ["npx", "playwright", "test"])

    def test_anything_else_runs_as_it_is(self):
        two = ["tests/test_a.py", "tests/test_b.py"]
        for command in (["pytest", "tests/test_a.py"], ["python3", "run.py", *two], ["cargo", "test"], ["npm", "test"], ["node", "--test", "--import", "setup.js", "tests/a.test.js"],
                        ["pytest", "--cov=app", *two], ["pytest", "-n", "4", *two], ["pytest", "--lf", *two], ["pytest", "--unknown", *two], ["pytest", "tests/test_a.py::test_x", "tests/test_b.py"],
                        ["pytest", "tests/test_a.py", "tests/none.py"], ["docker", "compose", "run", "api", "pytest", *two], ["pytest", "--basetemp=x", *two],
                        ["node", "--test", "--test-concurrency=2", "tests/a.test.js", "tests/b.test.js"]):  # who says a number of workers keeps it
            self.assertIsNone(self.split(*command), command)

    def test_settings_that_a_command_does_not_need_do_not_stop_it(self):
        self.write("overlord/_config/affected.json", "{")
        self.assertIsNone(self.split("cargo", "test"))

    def test_a_list_of_affected_is_known_to_hold_tests(self):
        two = ["tests/test_a.py", "tests/test_b.py"]
        self.assertEqual(self.split("python3", "run.py", *two, listed=two), (["python3", "run.py"], two))
        self.assertEqual(self.split("pytest", "-m", "model or not model", *two, listed=two), (["pytest", "-m", "model or not model"], two))  # so it says how far it is

    def test_the_settings(self):
        two = ["tests/test_a.py", "tests/test_b.py"]
        self.write("overlord/_config/checks.json", '{"batch": false}')
        self.assertIsNone(self.split("pytest", *two))
        self.write("overlord/_config/checks.json", '{"batch": {"alone": {"tests/deep/**": "measures time"}}}')
        self.assertEqual(batch.settings(self.root), {"tests/deep/**": "measures time"})
        self.assertIsNotNone(self.split("pytest", *two))
        for wrong in ('{"batch": 4}', '{"batch": {"alone": ["tests/*"]}}', '{"batch": {"alone": {"tests/*": ""}}}', '{"batch": {"most": 3}}'):
            self.write("overlord/_config/checks.json", wrong)
            with self.assertRaisesRegex(ValueError, "checks.json"):
                self.split("pytest", *two)

    def fake(self, text, code=0):
        """A pytest that only lists."""
        self.write("bin/pytest", f"#!{sys.executable}\nimport sys\nopen({str(self.root / 'asked')!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\nprint({text!r})\nsys.exit({code})\n")
        (self.root / "bin/pytest").chmod(0o755)
        return mock.patch.dict(os.environ, {"PATH": f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}"})

    @unittest.skipIf(os.name == "nt", "the stand-in is a script")
    def test_pytest_says_which_files_a_folder_holds(self):
        listed = "tests/deep/test_c.py::test_1\ntests/deep/test_c.py::test_2[a::b]\ntests/test_a.py::Case::test_3\n\n3/9 tests collected (6 deselected) in 0.02s"
        with self.fake(listed):
            for command, head in ((["pytest", "-v", "tests", "-m", "slow"], ["pytest", "-v", "-m", "slow"]), (["pytest", "--tb=short"], ["pytest", "--tb=short"])):
                self.assertEqual(self.split(*command), (head, ["tests/deep/test_c.py", "tests/test_a.py"]))
        self.assertEqual((self.root / "asked").read_text().splitlines(), ["tests -m slow --collect-only -q -rs", "--tb=short --collect-only -q -rs"])
        with self.fake("tests/deep/test_c.py: 2\ntests/test_a.py: 1\n\nSKIPPED [1] tests/test_b.py:2: no device: 7"):  # its settings say -q too
            self.assertEqual(self.split("pytest")[1], ["tests/deep/test_c.py", "tests/test_a.py", "tests/test_b.py"])
        with self.fake("tests/test_a.py::test_1\n\nSKIPPED [2] tests/test_b.py:2: no a::b\n1 test collected in 1s"):  # it skips itself, and is not lost
            self.assertEqual(self.split("pytest")[1], ["tests/test_a.py", "tests/test_b.py"])

    @unittest.skipIf(os.name == "nt", "the stand-in is a script")
    def test_a_list_that_is_not_complete_counts_as_none(self):
        for text, code in (("tests/test_a.py::test_1\ntests/test_b.py::test_1\n5 tests collected in 1s", 0), ("tests/test_a.py::a\ntests/test_b.py::b\n2 tests collected", 2),
                           ("tests/test_a.py::a\ntests/test_z.py::b\n2 tests collected", 0), ("<Module test_a.py>\n2 tests collected", 0)):
            with self.fake(text, code):
                self.assertIsNone(self.split("pytest", "tests"), text)


class Named(unittest.TestCase):
    """Which files of a batch failed, by what its runner says."""
    FILES = ["tests/test_a.py", "tests/test_errors.py", "tests/test_a_failed.py", "tests/deep/test_c.py"]

    def test_only_those_that_a_line_about_a_failure_begins_with(self):
        for text, named in (("tests/test_errors.py ... [ 50%]\ntests/test_a.py F [100%]\n=== short test summary info ===\nFAILED tests/test_a.py::test_x - assert 'tests/test_errors.py failed'", ["tests/test_a.py"]),
                            ("tests/test_a.py::test_errors_fail PASSED\nERROR tests/deep/test_c.py", ["tests/deep/test_c.py"]),
                            ("test_x (tests.test_errors.A.test_x) ... ok\nERROR: test_y (tests.deep.test_c.A.test_y)\nFAIL: test_z (tests.test_a_failed.A.test_z)", ["tests/test_a_failed.py", "tests/deep/test_c.py"]),
                            ("ERROR: test_a (unittest.loader._FailedTest.test_a)", ["tests/test_a.py"]),
                            ("Segmentation fault", self.FILES)):
            self.assertEqual(batch.named(text, self.FILES), named, text)

    def test_what_node_playwright_and_vitest_say(self):
        files = ["test/a.test.js", "test/aa.test.js", "test/errors.test.js"]
        self.assertEqual(batch.named("ok 1 - says an error in test/a.test.js\nnot ok 2 - breaks\n  ---\n  type: 'test'\n  location: '/x/p/test/aa.test.js:3:1'\n  error: '1 == 2'", files), ["test/aa.test.js"])
        self.assertEqual(batch.named("✔ adds an error page (1ms)\n✖ breaks (2ms)\n\n✖ failing tests:\n\ntest at test/a.test.js:3:1\n✖ breaks (2ms)", files), ["test/a.test.js"])
        self.assertEqual(batch.named("  ✓  1 test/a.test.js:1:43 › errors (5ms)\n  ✘  2 test/aa.test.js:1:50 › bad (12ms)\n\n  1) test/aa.test.js:1:50 › bad ───", files), ["test/aa.test.js"])
        self.assertEqual(batch.named(" ✓ test/a.test.js (2 tests)\n FAIL  test/errors.test.js > breaks", files), ["test/errors.test.js"])


class Unproven(unittest.TestCase):
    """What runs again after a failure: the others of its run came to their turn only when the runner sums up and was not told to stop."""

    def test_each_runner(self):
        files = ["tests/test_a.py", "tests/test_b.py"]
        failed = "FAILED tests/test_b.py::test_it - assert 0\n"
        for command, text, again in (
                (["pytest"], failed + "=== 1 failed, 1 passed in 0.02s ===\n", ["tests/test_b.py"]),
                (["bash", "run.sh"], failed + "1 failed, 1 passed in 0.02s\n", ["tests/test_b.py"]),
                (["pytest"], failed + "!!!! stopping after 1 failures !!!!\n=== 1 failed in 0.02s ===\n", files),
                (["pytest", "-x"], failed + "=== 1 failed in 0.02s ===\n", files),
                (["pytest"], failed + "Fatal Python error: Segmentation fault\n", files),
                (["python3", "-m", "unittest"], "FAIL: test_it (tests.test_b.B.test_it)\nRan 2 tests in 0.1s\n\nFAILED (failures=1)\n", ["tests/test_b.py"]),
                (["python3", "-m", "unittest", "-f"], "FAIL: test_it (tests.test_b.B.test_it)\nRan 2 tests in 0.1s\n\nFAILED (failures=1)\n", files),
                (["bash", "run.sh"], "FAIL: test_it (tests.test_b.B.test_it)\nRan 2 tests in 0.1s\n\nFAILED (failures=1)\n", files)):
            self.assertEqual(batch.unproven(command, text, files), again, (command, text))
        specs = ["tests/a.spec.ts", "tests/b.spec.ts"]
        text = "  1) [chromium] › tests/b.spec.ts:3:1 › opens\n\n    Error: no\n\n  1 failed\n    [chromium] › tests/b.spec.ts:3:1 › opens\n  4 passed (3.1s)\n"
        self.assertEqual(batch.unproven(["npx", "playwright", "test"], text, specs), specs[1:])
        self.assertEqual(batch.unproven(["npx", "playwright", "test"], text + "Testing stopped early after 1 maximum allowed failures.\n", specs), specs)


class Project(unittest.TestCase):
    """A small project with real test files. The computer always has room, and is looked at often."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "p"
        self.runs, own = self.root.parent / "runs", self.root.parent / "t"
        own.mkdir()
        for patch in (mock.patch.object(batch, "LOOK", .1), mock.patch.object(batch.Meter, "look", lambda _: self.load),
                      mock.patch.object(tempfile, "tempdir", str(own)),
                      mock.patch.dict(os.environ, {"OVERLORD_RUNS": str(self.runs), "PYTHONDONTWRITEBYTECODE": "1", **dict.fromkeys(apart.NAMES, str(own))})):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("OVERLORD_JOBS")
        self.load = load()
        self.told = []

    def write(self, name, text):
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(text, encoding="utf-8")

    def case(self, name, body="pass", before=""):
        """A file with one test, which first writes down that it ran, and where. Each process has a log of its own: on Windows two that add to one file at once lose a line."""
        log = ("import json, os, time, unittest\nfrom pathlib import Path\n"
               f"def note(what):\n    with open({str(self.root / 'log-')!r} + str(os.getpid()), 'a') as f: f.write(json.dumps([time.perf_counter_ns(), what, {name!r}, os.environ.get('OVERLORD_BATCH'), os.environ['TMPDIR'], os.getpid()]) + '\\n')\n")
        self.write(f"tests/{name}.py", f"{log}{before}\nclass A(unittest.TestCase):\n    def test_it(self):\n        note('begin')\n        try:\n            {body}\n        finally:\n            note('end')\n")
        return f"tests/{name}.py"

    def run_batches(self, files, head=UNITTEST, **more):
        with tempfile.TemporaryFile() as output:
            try:
                return batch.run(self.root, self.root, head, files, output, say=self.told.append, **more)
            finally:
                output.seek(0)
                self.output = output.read().decode()

    def log(self):
        return [said for _, *said in sorted((json.loads(line) for file in self.root.glob("log-*") for line in file.read_text().splitlines()), key=lambda line: line[0])]


class PassedOver(Project):
    """vitest and jest run only the files that their settings include, and say nothing about the others."""
    def setUp(self):
        super().setUp()
        for name in ("a.test.ts", "b.test.ts", "e2e/x.spec.ts"):
            self.write(name, "")
        self.write("runner.py", "import sys\nran = [f for f in sys.argv[1:] if not f.startswith(('-', 'e2e'))]\nif not ran:\n    sys.exit('No test files found, exiting with code 1\\n\\nfilter: ' + ' '.join(sys.argv[1:]))\n"
                                "for f in ran:\n    print(f' \u2713 {f} (1 test) 2ms')\nprint(f'\\n Test Files  {len(ran)} passed ({len(ran)})\\n      Tests  {len(ran)} passed ({len(ran)})')\n")

    def test_a_file_that_the_runner_does_not_take_did_not_pass(self):
        head = [sys.executable, "-X", "utf8", "runner.py"]
        done = self.run_batches(["a.test.ts", "b.test.ts"], head)
        self.assertEqual((done.code, done.failed, done.none), (0, [], []))
        done = self.run_batches(["a.test.ts", "b.test.ts", "e2e/x.spec.ts"], head)
        self.assertNotEqual(done.code, 0)
        self.assertEqual((done.failed, done.none), (["e2e/x.spec.ts"], ["e2e/x.spec.ts"]))
        self.assertIn("No test ran in: e2e/x.spec.ts", self.output)
        self.assertNotIn("Failed: ", self.output)

    def test_what_they_sum_up(self):
        files = ["a.test.ts", "e2e/x.spec.ts"]
        for text, past in ((" \u2713 a.test.ts (1 test)\n\x1b[2m Test Files \x1b[22m \x1b[32m1 passed\x1b[39m\x1b[90m (1)\x1b[39m\n", files[1:]), ("PASS a.test.ts\n\nTest Suites: 1 passed, 1 total\nTests:       3 passed, 3 total\n", files[1:]),
                           ("..\n Test Files  1 passed (1)\n", files), (" Test Files  1 passed | 1 skipped (2)\n", []), ("2 passed in 0.02s\n", [])):
            self.assertEqual(batch.passed_over(text, files), past, text)

    def test_a_file_without_tests_is_not_what_failed(self):
        files = [self.case("test_a", "self.fail()"), self.case("test_b")]
        self.write("tests/test_help.py", "")
        self.assertEqual(self.run_batches([*files, "tests/test_help.py"]).failed, ["tests/test_a.py"])


class Runs(Project):
    def test_every_file_runs_once_and_several_at_a_time(self):
        files = [self.case(f"test_{n}", "time.sleep(.2)") for n in range(12)]
        done = self.run_batches(files)
        self.assertEqual((done.code, done.beside), (0, []))
        self.assertEqual(sorted(name for what, name, *_ in self.log() if what == "begin"), sorted(Path(f).stem for f in files))
        self.assertGreater(done.at_once, 2)
        self.assertRegex(self.output, r"^12 test files in \d+ batches, up to \d+ at once, in \d+ seconds?: 12 passed\. 12 tests ran\.\n$")
        self.assertRegex(self.told[-1], r"^12 of 12 test files")

    def test_each_batch_has_a_number_and_a_folder_of_its_own(self):
        files = [self.case(f"test_{n}", "time.sleep(.2); Path(os.environ['TMPDIR'], 'x').write_text('x')") for n in range(10)]
        self.assertEqual(self.run_batches(files).code, 0)
        open_ones = {}
        for what, _, number, folder, pid in self.log():
            if what == "begin":
                self.assertNotIn(number, [n for p, n in open_ones.items() if p != pid])
                open_ones[pid] = number
            else:
                del open_ones[pid]
            self.assertFalse(Path(folder).exists())  # it goes with a batch that passed
            self.assertLess(len(folder), len(tempfile.gettempdir()) + 25)
        self.assertEqual(len({folder for _, _, _, folder, _ in self.log()}), len({pid for *_, pid in self.log()}))

    def test_a_batch_has_one_worker(self):
        files = [self.case(f"test_{n}", "time.sleep(.2); self.assertEqual([os.environ[n] for n in ('OVERLORD_JOBS', 'CARGO_BUILD_JOBS', 'PYTEST_XDIST_AUTO_NUM_WORKERS')], ['1', '1', '7'])") for n in range(4)]
        with mock.patch.dict(os.environ, {"PYTEST_XDIST_AUTO_NUM_WORKERS": "7"}):  # what the user set stays
            self.assertEqual(self.run_batches(files).code, 0, self.output)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_node_runs_the_files_of_a_batch_one_after_the_other(self):
        for n in range(4):
            self.write(f"t/{n}.test.js", "const fs = require('fs')\nrequire('node:test')('it', async () => { fs.mkdirSync('database'); await new Promise(r => setTimeout(r, 200)); fs.rmdirSync('database') })\n")
        files = [f"t/{n}.test.js" for n in range(4)]
        with mock.patch.object(batch, "take", lambda waiting, *_: waiting):
            self.assertEqual(self.run_batches(files, head=["node", "--test"]).code, 0, self.output)

    def test_batches_inside_another_run_keep_to_its_number(self):
        files = [self.case(f"test_{n}", "time.sleep(.1)") for n in range(8)]
        with mock.patch.dict(os.environ, {"OVERLORD_JOBS": "2"}):
            self.assertEqual(self.run_batches(files).at_once, 2)
        self.assertEqual(json.loads((self.runs / "run-1.json").read_text()), [0, False])  # the run around them counts already

    def test_a_failure_is_shown_whole_and_the_rest_in_one_line(self):
        files = [self.case(f"test_{n}", "time.sleep(1)") for n in range(8)] + [self.case("test_bad", "time.sleep(.3); self.assertEqual('what it is', 'what it should be')")]
        done = self.run_batches(files)
        self.assertEqual((done.code, done.beside, done.again), (1, [], True))
        self.assertIn("AssertionError: 'what it is' != 'what it should be'", self.output)
        self.assertIn("FAIL: test_it (tests.test_bad.A.test_it)", self.output)
        self.assertRegex(self.output.splitlines()[0], r": \d passed, 1 failed")
        self.assertTrue(self.output.rstrip().splitlines()[-1].startswith("Failed: tests/test_bad.py"), self.output)
        self.assertEqual(len([1 for what, name, *_ in self.log() if (what, name) == ("begin", "test_bad")]), 2)  # and once more alone
        self.assertEqual(len([1 for what, name, *_ in self.log() if what == "begin"]), 10)

    def test_what_ran_in_a_batch_with_a_failure_does_not_count_as_passed(self):
        files = [self.case("test_a", "self.fail('first')"), *(self.case(f"test_{n}") for n in range(4))]
        self.run_batches(files)
        self.write("tests/test_a.py", (self.root / "tests/test_a.py").read_text().replace("self.fail('first')", "pass"))
        self.run_batches(files)  # now it knows all of them, and one process is enough
        self.write("tests/test_a.py", (self.root / "tests/test_a.py").read_text().replace("pass", "self.fail('first')"))
        with mock.patch.object(batch, "take", side_effect=[files[:4], files[4:]]):
            self.assertEqual(self.run_batches(files, head=[*UNITTEST, "-f"]).code, 1)
        self.assertIn(": 1 passed, 1 failed, 3 in a batch with a failure.", self.output.splitlines()[0])

    def test_a_crash_is_a_failure(self):
        for body, code in (("os._exit(7)", 7), *([("os.kill(os.getpid(), 9)", -9)] if os.name != "nt" else [])):
            shutil.rmtree(self.runs, ignore_errors=True)  # nothing is known yet: each file gets a batch
            files = [self.case(f"test_{n}") for n in range(4)] + [self.case("test_crash", body)]
            self.assertEqual(self.run_batches(files).code, code)
            self.assertIn("Failed: tests/test_crash.py", self.output)

    def test_what_fails_only_beside_others_fails_and_is_named(self):
        shared = "Path('database').mkdir(); time.sleep(.5); Path('database').rmdir()"
        files = [self.case(f"test_{n}", shared) for n in range(3)]
        done = self.run_batches(files)
        self.assertNotEqual(done.code, 0)
        self.assertTrue(done.beside)
        self.assertLessEqual(set(done.beside), set(files))
        last = self.output.rstrip().splitlines()[-1]
        for words in ("beside", *done.beside, "OVERLORD_BATCH", "checks.json", '"alone"', '"batch": false'):
            self.assertIn(words, last)

    def test_files_that_run_alone_come_last_with_nothing_beside_them(self):
        shared = "Path('database').mkdir(); time.sleep(.3); Path('database').rmdir()"
        self.write("overlord/_config/checks.json", '{"batch": {"alone": {"tests/test_db_*": "one database for all"}}}')
        files = [self.case(f"test_db_{n}", shared) for n in range(3)] + [self.case(f"test_{n}", "time.sleep(.1)") for n in range(6)]
        done = self.run_batches(files)
        self.assertEqual(done.code, 0, self.output)
        order = [name for what, name, *_ in self.log() if what == "begin"]
        self.assertTrue(all(name.startswith("test_db_") for name in order[-3:]), order)
        self.assertEqual(len({pid for _, name, _, _, pid in self.log() if name.startswith("test_db_")}), 1)

    @unittest.skipUnless(sys.version_info >= (3, 12), "older ones end with 0 without a test")
    def test_a_file_without_a_test_is_said_and_only_files_without_any_test_fail(self):
        for n in range(3):
            self.write(f"tests/test_none_{n}.py", "")
        none = [f"tests/test_none_{n}.py" for n in range(3)]
        done = self.run_batches([self.case("test_a"), none[0]])
        self.assertEqual(done.code, 0)
        self.assertIn("No test ran in: tests/test_none_0.py", self.output)
        self.assertEqual(list(Path(tempfile.gettempdir()).glob("overlord-[0-9]*")), [])
        self.assertEqual(self.run_batches(none).code, 5)

    def test_a_file_that_no_batch_ran_is_a_failure(self):
        files = [self.case(f"test_{n}") for n in range(3)]
        real = batch.Batches.begin
        with mock.patch.object(batch.Batches, "begin", lambda me, files, *more: real(me, [f for f in files if "test_1" not in f] or files[:0] or ["tests/test_0.py"], *more)):
            done = self.run_batches(files)
        self.assertNotEqual(done.code, 0)
        self.assertIn("Never ran: tests/test_1.py", self.output)

    def test_what_it_learned_is_used_the_next_time(self):
        files = [self.case(f"test_{n}", f"time.sleep({3 if n == 5 else .01})") for n in (5, 0, 1, 2, 3, 4)]  # the first of them runs by itself
        self.run_batches(files)
        self.run_batches(files)
        saved, = self.runs.glob("known-*.json")
        known = json.loads(saved.read_text())
        times = known["files"]
        self.assertEqual(set(times), set(files))
        self.assertEqual(max(times, key=times.get), "tests/test_5.py")
        saved.write_text(json.dumps({**known, "files": {name: 3 if name == "tests/test_5.py" else .1 for name in times}}))  # a busy computer takes longer
        with mock.patch.object(batch, "take", wraps=batch.take) as take:
            self.run_batches(files)
        self.assertEqual(take.call_count, 1)  # all of them take a few seconds: one process, as without batches
        self.assertIn("Ran 6 tests", self.output)

    def test_a_silent_batch_stops_the_run_and_everything_that_it_started(self):
        files = [self.case("test_hangs", "time.sleep(60)")] + [self.case(f"test_{n}") for n in range(3)]
        with self.assertRaises(project_files.Silent) as stop:
            self.run_batches(files, silent=2)
        self.assertRegex(str(stop.exception), "wrote nothing for 2 seconds")
        self.assertIn("tests/test_hangs.py", self.output)
        self.gone([pid for *_, pid in self.log()])

    def test_a_limit_of_the_caller_holds_for_the_whole_run(self):
        with self.assertRaises(subprocess.TimeoutExpired) as stop:
            self.run_batches([self.case(f"test_{n}", "time.sleep(60)") for n in range(3)], seconds=1)
        self.assertNotIsInstance(stop.exception, project_files.Silent)
        self.gone([pid for *_, pid in self.log()])

    def gone(self, pids):
        for pid in pids:
            if os.name == "nt":  # there os.kill with 0 is Ctrl+C
                listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True).stdout
                self.assertNotIn(f'"{pid}"', listed)
                continue
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_a_run_that_is_ended_while_it_starts_a_batch_leaves_none(self):
        begun = []
        real = project_files.start

        def start(*args):
            begun.append(real(*args))
            if len(begun) == 2:
                raise SystemExit(143)  # what a signal does, at the worst moment
            return begun[-1]

        with mock.patch.object(project_files, "start", start), self.assertRaises(SystemExit):
            self.run_batches([self.case(f"test_{n}", "time.sleep(60)") for n in range(3)])
        project_files.stop(begun[1])  # the test's own way in: it never got back
        self.gone([begun[0].pid])
        one = batch.Shared()
        self.addCleanup(one.lock.close)
        self.assertEqual(one.number, 1)
        self.assertEqual(list(Path(tempfile.gettempdir()).glob("overlord-[0-9]*")), [])

    def test_a_command_that_is_not_there(self):
        with self.assertRaises(OSError):
            self.run_batches([self.case(f"test_{n}") for n in range(3)], head=["no-such-program"])
        place = apart.Place()
        self.assertEqual(place.number, 1)
        place.leave()

    @unittest.skipIf(os.name == "nt", "Windows ends a program without telling it")
    def test_a_run_that_is_ended_takes_its_batches_along(self):
        files = [self.case(f"test_{n}", "time.sleep(60)") for n in range(3)]
        run = subprocess.Popen([sys.executable, "-B", str(REPO / "overlord/tooling/batch.py"), *UNITTEST, *files], cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 30
        while not list(self.root.glob("log-*")):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.05)
        run.send_signal(signal.SIGTERM)
        self.assertEqual(run.wait(20), 128 + signal.SIGTERM)
        run.stdout.close()
        self.gone([pid for *_, pid in self.log()])
        for _, _, _, folder, _ in self.log():
            self.assertFalse(Path(folder).exists())

    @unittest.skipIf(os.name == "nt", "Windows ends a program without telling it")
    def test_tests_of_a_run_that_is_ended_take_down_what_they_started(self):
        body = "try: time.sleep(60)\n            finally: time.sleep(1); note('down')"
        files = [self.case(f"test_{n}", body) for n in range(3)]
        command = [sys.executable, "-B", str(REPO / "overlord/tooling/batch.py"), *UNITTEST, *files]
        for number, words in ((signal.SIGINT, command), (signal.SIGTERM, command), (signal.SIGTERM, ["sh", "-c", 'trap "" INT; exec "$@"', "sh", *command])):  # a shell's & does that
            for file in self.root.glob("log-*"):
                file.unlink()
            run = subprocess.Popen(words, cwd=self.root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic() + 30
            while not list(self.root.glob("log-*")):
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.05)
            run.send_signal(number)
            self.assertNotEqual(run.wait(40), 0)
            said = [what for what, *_ in self.log()]
            self.assertEqual(said.count("begin"), said.count("down"), said)
            self.gone([pid for *_, pid in self.log()])

    @unittest.skipIf(os.name == "nt", "Windows ends a program without telling it")
    def test_a_test_that_does_not_listen_is_ended_after_a_while(self):
        self.write("deaf.py", "import signal, sys, time\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\nprint(1, flush=True)\ntime.sleep(60)\n")
        with (self.root / "out").open("w+b") as output, mock.patch.object(project_files, "PATIENCE", 1):
            place = apart.Place()
            self.addCleanup(place.leave)
            deaf = project_files.start([sys.executable, "deaf.py"], self.root, output, place)
            while not (self.root / "out").stat().st_size:
                time.sleep(.02)
            began = time.monotonic()
            project_files.stop(deaf, gently=True)
        self.assertTrue(1 <= time.monotonic() - began < 10)
        self.gone([deaf.pid])


class Together(Project):
    """Several runs of the user on one computer."""

    def test_two_runs_share_the_numbers_and_both_get_on(self):
        for name in "ab":
            for n in range(5):
                self.case(f"test_{name}{n}", "time.sleep(.4)")
        runs = [subprocess.Popen([sys.executable, "-B", str(REPO / "overlord/tooling/batch.py"), *UNITTEST, *(f"tests/test_{name}{n}.py" for n in range(5))],
                                 cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for name in "ab"]
        said = [run.communicate(timeout=120)[0] for run in runs]
        self.assertEqual([run.returncode for run in runs], [0, 0], said)
        at_once, both = {}, False
        for what, name, number, _, pid in self.log():
            if what == "begin":
                self.assertNotIn(number, [n for p, (n, _) in at_once.items() if p != pid])
                at_once[pid] = number, name[5]
                both = both or {run for _, run in at_once.values()} == {"a", "b"}
            else:
                del at_once[pid]
        self.assertTrue(both)

    def shared(self):
        one = batch.Shared()
        self.addCleanup(one.lock.close)
        return one

    def test_a_run_knows_the_others_until_they_end(self):
        one, two = self.shared(), self.shared()
        one.tell(4, True)
        two.tell(1, False)
        self.assertEqual((one.others(), two.others()), ([(1, False)], [(4, True)]))
        self.assertEqual({one.number, two.number}, {1, 2})
        one.lock.close()  # as when its process dies: what it said counts no more
        self.assertEqual(two.others(), [])
        self.assertEqual(self.shared().number, 1)

    def test_a_command_that_is_not_split_takes_its_part_of_the_room(self):
        one = self.shared()
        with batch.room(self.root) as jobs:
            self.assertEqual((jobs, one.others()), (6, [(6, False)]))  # 85 % of 16 threads for two runs
        self.assertEqual(one.others(), [])
        with mock.patch.dict(os.environ, {"OVERLORD_JOBS": "3"}), batch.room(self.root) as jobs:  # a part of another run
            self.assertEqual((jobs, one.others()), (3, []))
        self.write("overlord/_config/checks.json", '{"cores": 2}')
        with batch.room(self.root) as jobs:
            self.assertEqual((jobs, one.others()), (2, [(2, False)]))
        with mock.patch.dict(os.environ, {"OVERLORD_JOBS": "3"}), batch.room(self.root) as jobs:
            self.assertEqual(jobs, 2)

    def test_one_step_at_a_time(self):
        one, two = self.shared(), self.shared()
        with mock.patch.object(batch, "LOOK", 5):
            one.step()
            self.assertFalse(two.step())
            before = time.time() - 6
            os.utime(self.runs / "step.lock", (before, before))
            self.assertTrue(two.step())
            self.assertFalse(one.step())
            ahead = time.time() + 9999  # a clock that was put back stops nobody
            os.utime(self.runs / "step.lock", (ahead, ahead))
            self.assertTrue(one.step())


class Apart(Project):
    """What every run of tests gets, also one that is not split."""

    def look(self, code, folder=None):
        with tempfile.TemporaryFile() as output:
            self.code = project_files.run([sys.executable, "-c", code], folder or self.root.parent, None, output)
            output.seek(0)
            return output.read().decode().strip()

    def test_an_ordinary_run_has_a_number_a_folder_and_a_low_priority_too(self):
        number, folder, nice = self.look("import os; t = os.environ['TMPDIR']; open(t + '/x', 'w'); print(os.environ['OVERLORD_BATCH'], t, os.nice(0) if os.name != 'nt' else 5)").split()
        self.assertEqual((number, Path(folder).exists()), ("1", False))
        self.assertEqual(int(nice), 5 if os.name == "nt" else max(5, os.getpriority(os.PRIO_PROCESS, 0)))
        self.assertEqual((self.look("import os, tempfile; print(tempfile.gettempdir()); os._exit(3)") != "", self.code), (True, 3))

    @unittest.skipUnless(sys.platform == "linux", "Linux limits the size of a dump")
    def test_a_crash_wakes_no_reporter_of_the_system(self):
        import resource
        core, mine = resource.RLIMIT_CORE, resource.getrlimit(resource.RLIMIT_CORE)
        limits = "import resource as r; print(*r.getrlimit(r.RLIMIT_CORE))"
        least = min(1, mine[1]) if mine[1] >= 0 else 1
        self.assertEqual(self.look(limits), f"{least} {mine[1]}")  # a test that wants a dump can raise it
        self.assertEqual(resource.getrlimit(core), mine)
        self.addCleanup(resource.setrlimit, core, mine)
        resource.setrlimit(core, (0, mine[1]))
        self.assertEqual(self.look(limits), f"{least} {mine[1]}")  # with 0 the system starts its reporter all the same
        resource.setrlimit(core, mine)
        with mock.patch.object(resource, "setrlimit", side_effect=ValueError):  # it may not even be 1
            self.assertEqual(self.look("print('runs')"), "runs")
        self.write("overlord/_config/checks.json", '{"crash_reports": true}')
        (self.root / "deep").mkdir()
        for folder in (self.root, self.root / "deep"):
            self.assertEqual(self.look(limits, folder), f"{mine[0]} {mine[1]}")
        self.write("overlord/_config/checks.json", '{"crash_reports": "yes"}')
        with self.assertRaisesRegex(ValueError, "crash_reports.*checks.json"):
            self.look(limits, self.root)

    def test_what_windows_is_asked(self):
        import ctypes
        asked = []
        kernel = mock.Mock(SetErrorMode=lambda mode: asked.append(mode) or 0x8000)
        with mock.patch.object(ctypes, "windll", mock.Mock(kernel32=kernel), create=True), mock.patch.object(project_files, "sys", mock.Mock(platform="win32")), project_files._without_reports(self.root):
            self.assertEqual(asked, [3, 0x8003])
        self.assertEqual(asked[2:], [0x8000])

    def test_the_folder_stays_after_a_failure_and_goes_after_a_day(self):
        folder = Path(self.look("import os; print(os.environ['TMPDIR']); os._exit(1)"))
        self.assertTrue(folder.is_dir())
        self.look("")
        self.assertTrue(folder.is_dir())
        before = time.time() - 90000
        os.utime(folder, (before, before))
        self.look("")
        self.assertFalse(folder.exists())

    @unittest.skipIf(os.name == "nt", "Linux has folders in memory")
    def test_folders_go_to_the_disk_where_the_usual_one_is_in_memory(self):
        disk = self.root.parent / "disk"
        with mock.patch.object(apart, "DISK", str(disk)), mock.patch.object(apart, "_in_memory", lambda folder: folder != disk):
            with mock.patch.dict(os.environ):
                for name in ("TMPDIR", "TEMP", "TMP"):
                    os.environ.pop(name, None)
                self.assertEqual(apart.parent(), disk)
                self.assertEqual(disk.stat().st_mode & 0o777, 0o700)
                disk.chmod(0o755)
                self.assertEqual(apart.parent(), Path(tempfile.gettempdir()))  # others can write or read there: not used
                disk.rmdir()
                disk.symlink_to(self.root.parent)
                self.assertEqual(apart.parent(), Path(tempfile.gettempdir()))
                disk.unlink()
            self.assertEqual(apart.parent(), Path(tempfile.gettempdir()))  # the user set one

    def test_where_the_home_folder_cannot_be_written(self):
        self.write("file", "")
        with mock.patch.dict(os.environ, {"OVERLORD_RUNS": str(self.root / "file" / "x")}):
            self.assertTrue(apart.home().is_dir())


class Measured(unittest.TestCase):
    def test_this_computer(self):
        meter = batch.Meter()
        time.sleep(.3)
        seen = meter.look()
        self.assertEqual(seen.cores, os.cpu_count())
        if sys.platform.startswith("linux") or os.name == "nt":
            self.assertTrue(0 <= seen.busy <= 1, seen)
            self.assertTrue(0 < seen.free < seen.total, seen)

    def test_a_system_that_says_nothing(self):
        with mock.patch.object(batch, "_times", side_effect=OSError), mock.patch.object(batch, "_memory", side_effect=ValueError), mock.patch.object(batch, "_disk", side_effect=OSError), \
                mock.patch.object(batch, "_pressure", return_value=0):
            seen = batch.Meter().look()
        self.assertEqual((seen.busy, seen.free), (None, None))


class Checks(test_v04.V04):
    """A check runs in batches, and its evidence is that of the whole command."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(batch, "LOOK", .1), mock.patch.object(batch.Meter, "look", lambda _: load()),
                      mock.patch.dict(os.environ, {"OVERLORD_RUNS": str(self.root.parent / (self.root.name + "-runs"))})):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(lambda: shutil.rmtree(self.root.parent / (self.root.name + "-runs"), ignore_errors=True))
        os.environ.pop("OVERLORD_JOBS")
        self.command = ["python3", "-m", "unittest"]

    def files(self, bodies):
        for n, body in enumerate(bodies):
            self.write(f"tests/test_p{n}.py", f"import pathlib, time, unittest\nclass A(unittest.TestCase):\n    def test_a(self):\n        {body}\n")
        return [f"tests/test_p{n}.py" for n in range(len(bodies))]

    def check(self, files):
        return work.work("check", path=self.info, command=[*self.command, *files], files=["tests" if files else "run.py"], kind="behavior", item="M1.1.1")

    def test_it_passes_as_one_check(self):
        files = self.files(["pass"] * 6)
        r = self.check(files)
        self.assertTrue(r["passed"], r)
        last = work._checks(self.info)[-1]
        self.assertEqual((last["command"], last["exit_code"], sorted(last["files"])), ([*self.command, *files], 0, files))
        self.assertIn("6 test files in ", r["output"])
        self.assertIn("6 tests ran", last["output_tail"])

    def test_a_failure_names_its_tests_and_is_no_flaky_one(self):
        files = self.files(["pass", "self.fail('broken')", "pass", "pass"])
        with mock.patch.object(work, "_flaky") as flaky:
            r = self.check(files)
        self.assertEqual((r["passed"], r["failed_tests"], flaky.called), (False, ["tests.test_p1.A.test_a"], False))
        self.assertIsNone(work._checks(self.info)[-1]["error"])
        self.assertIn("check --rerun", r["next_action"])
        with mock.patch.object(batch, "run", side_effect=AssertionError):
            again = work.work("check", path=self.info, kind="behavior", item="M1.1.1", rerun=True)
        self.assertFalse(again["passed"])

    def test_what_fails_only_beside_others_never_counts_as_flaky(self):
        files = self.files(["pathlib.Path('database').mkdir(); time.sleep(.5); pathlib.Path('database').rmdir()"] * 3)
        r = self.check(files)
        self.assertEqual((r["passed"], "flaky_tests" in r), (False, False))
        self.assertIn("beside", r["output"])
        self.assertEqual(work._checks(self.info)[-1]["error"], "beside")  # so it is no red of a task either
        self.assertFalse((self.root / "overlord/docs/flaky.md").exists())
        self.write("overlord/_config/checks.json", '{"batch": false}')
        self.assertTrue(self.check(files)["passed"])

    def test_a_command_that_is_not_split_hears_how_many_workers_it_may_start(self):
        self.write("run.py", "import os; print('jobs', os.environ['OVERLORD_JOBS'])")
        self.command = ["python3", "run.py"]
        self.assertEqual(self.check([])["output"].strip(), "jobs 12")
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "whole", "command": ["python3", "run.py", "7"], "inputs": ["run.py"]}]}))
        self.write("run.py", "import os; print('jobs', os.environ['OVERLORD_JOBS']); raise SystemExit(1)")
        self.assertEqual(pipeline.run(self.root)["steps"][0]["output"].strip(), "jobs 12")

    @unittest.skipUnless(sys.platform == "linux", "it would wake the crash reporter")
    def test_a_crash_is_recorded_as_ever(self):
        crash = "import os, resource\nprint('what it said')\nif resource.getrlimit(resource.RLIMIT_CORE)[0] == 1: os.abort()\n"  # never where this computer would report it
        self.write("run.py", crash)
        self.command = ["python3", "run.py"]
        r = self.check([])
        last = work._checks(self.info)[-1]
        self.assertEqual((r["passed"], last["passed"], last["exit_code"], last["error"]), (False, False, -signal.SIGABRT, None))
        self.assertIn("what it said", r["output"])

    def test_a_wrong_setting_is_said(self):
        self.write("run.py", "")
        self.command = ["python3", "run.py"]
        self.write("overlord/_config/checks.json", '{"crash_reports": "yes"}')
        self.assertIn("crash_reports in overlord/_config/checks.json", self.check([])["error"])
        self.write("overlord/_config/checks.json", '{"batch": 4}')
        self.assertIn("overlord/_config/checks.json is false, or", self.check([])["error"])

    def test_others_see_how_far_it_is(self):
        seen = []
        real = batch.run

        def run(*args, say, **more):
            def told(text):
                say(text)
                seen.append(work.work("resume", path=self.info))
            return real(*args, say=told, **more)

        with mock.patch.object(batch, "run", run):
            self.check(self.files(["time.sleep(.2)"] * 4))
        self.assertRegex(seen[-1]["running_check"]["progress"], r"^\d of 4 test files, \d at once")
        self.assertIn(seen[-1]["running_check"]["progress"], seen[-1]["next_action"])
        self.assertIn("data.running.progress", (REPO / "overlord/tooling/status_view.html").read_text(encoding="utf-8"))

    def test_a_gate_shows_how_far_the_pipeline_is(self):
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "unit", "command": [*self.command, *self.files(["time.sleep(.2)"] * 3)], "inputs": ["tests"]}]}))
        notes = []
        real = intake._progress
        with mock.patch.object(work, "_progress", lambda path, running, text: (real(path, running, text), notes.append(json.loads(intake._running_path(path).read_text())))):
            self.assertEqual(work._pipeline_problem(self.info), "")
        self.assertRegex(notes[-1]["progress"], "^unit: 3 of 3 test files")
        self.assertIn("pipeline.py", notes[-1]["command"])
        self.assertFalse(intake._running_path(self.info).exists())

    def test_a_step_of_the_pipeline(self):
        files = self.files(["pass", "self.fail('broken')", "pass"])
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "unit", "command": [*self.command, *files], "inputs": ["tests"]}]}))
        step, = pipeline.run(self.root)["steps"]
        self.assertEqual(step["result"], "failed")
        self.assertIn("Failed: tests/test_p1.py", step["output"])
        self.files(["pass"] * 3)
        told = []
        self.assertTrue(pipeline.run(self.root, say=told.append)["passed"])
        self.assertRegex(told[-1], "^unit: 3 of 3 test files")


for name in {n for base in Checks.__mro__[1:] for n in vars(base) if n.startswith("test")}:
    setattr(Checks, name, None)


class Command(Project):
    def test_by_hand(self):
        files = [self.case(f"test_{n}") for n in range(3)]
        said = subprocess.run([sys.executable, "-B", str(REPO / "overlord/tooling/batch.py"), *UNITTEST, *files], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertIn("3 test files in", said.stdout)
        said = subprocess.run([sys.executable, "-B", str(REPO / "overlord/tooling/batch.py"), sys.executable, "-c", "import os; print('whole', int(os.environ['OVERLORD_JOBS']) > 0); raise SystemExit(3)"], cwd=self.root, capture_output=True, text=True)
        self.assertEqual((said.returncode, said.stdout.strip()), (3, "whole True"))

    def test_a_session_hears_how_it_starts_what_it_tries(self):
        self.assertEqual(shlex.split(work._aside())[1:3], ["overlord/tooling/batch.py", "--aside"])
        engines = mock.patch.object(work.cleanup, "engines", lambda: [])
        engines.start()
        self.addCleanup(engines.stop)
        with mock.patch.object(work.cleanup, "scratch", lambda *_: "/s/m1"):
            self.assertEqual(work._scratch(self.root, "M1"), {"scratch": "/s/m1", "aside": work._aside(self.root)})
            self.assertEqual(shlex.split(work._aside(Path("/my projects/p")))[1], "/my projects/p/overlord/tooling/batch.py")  # from a copy of the project too
        with mock.patch.object(work.cleanup, "scratch", lambda *_: ""):
            self.assertEqual(work._scratch(self.root, "M1"), {})

    SEES = """import json, os, subprocess, sys
found = {"jobs": int(os.environ["OVERLORD_JOBS"])}
if os.name == "nt":
    import ctypes
    mine, all_ = ctypes.c_size_t(), ctypes.c_size_t()
    ctypes.WinDLL("kernel32").GetProcessAffinityMask(ctypes.c_void_p(-1), ctypes.byref(mine), ctypes.byref(all_))
    found["cores"] = bin(mine.value).count("1")
else:
    found["nice"] = os.nice(0)
    if hasattr(os, "sched_getaffinity"):
        found["cores"] = len(os.sched_getaffinity(0))
print(json.dumps(found))
if sys.argv[1:]:
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", sys.argv[1], "--aside", sys.executable, __file__])
"""

    def test_what_a_session_tries_beside_its_work_takes_a_quarter_of_the_processor_and_comes_last(self):
        self.write("all_cases.py", self.SEES)
        tool, quarter = str(REPO / "overlord/tooling/batch.py"), max(1, (os.cpu_count() or 1) // 4)
        said = subprocess.run([sys.executable, "-B", tool, "--aside", sys.executable, "all_cases.py", tool], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(said.returncode, 0, said.stderr)
        found = [json.loads(line) for line in said.stdout.splitlines()]
        self.assertEqual(len(found), 2)  # what it starts the same way gets no quarter of the quarter
        for one in found:
            self.assertLessEqual(one["jobs"], quarter)
            self.assertLessEqual(one.get("cores", 1), quarter)
            self.assertGreaterEqual(one.get("nice", 15), 15)
        self.assertEqual(found[0], found[1])
        with mock.patch.dict(os.environ, {"OVERLORD_JOBS": "1"}):  # what the run around it may start still holds
            said = subprocess.run([sys.executable, "-B", tool, "--aside", sys.executable, "all_cases.py"], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(json.loads(said.stdout)["jobs"], 1)


if __name__ == "__main__":
    unittest.main()
