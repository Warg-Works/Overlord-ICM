"""v0.6: fresh review, one-step commits, affected tests, mutation testing, status page, notifications."""
import json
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
import affected  # noqa: E402
import notify  # noqa: E402
import planted  # noqa: E402
import project_files  # noqa: E402
import roadmap  # noqa: E402
import status  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
from test_v03 import FAIL, PASS  # noqa: E402
from test_v04 import V04  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


class Loop(V04):
    def gated(self):
        self.green()
        for item in ("M1.1.1", "M1.1", "M1"):
            if item == "M1":
                self.assertNotIn("error", self.hunt("passed"))
                self.assertNotIn("error", self.document())
            self.check(item)
            result = self.gate(item)
            self.assertNotIn("error", result)
        return result

    def document(self):
        return work.work("document", path=self.info, item="M1", outcome="skipped", markdown="A library for tests.")

    def hunt(self, outcome=None, text="Nothing.", **more):
        return work.work("hunt", path=self.info, item="M1", outcome=outcome, markdown=text if outcome else "", **more)

    def review(self, outcome=None, text="Nothing.", **more):
        return work.work("review", path=self.info, item="M1", outcome=outcome, markdown=text if outcome else "", **more)

    def data(self):
        page = (self.docs / "status.html").read_text(encoding="utf-8")
        start = page.index("const data = ") + len("const data = ")
        return json.loads(page[start:page.index("\n", start)])

    def repository(self):
        self.git("init", "-q")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")
        self.git("add", ".")
        self.git("commit", "-qm", "start")

    def asked(self, *args):
        return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=self.root, capture_output=True, text=True, encoding="utf-8").stdout


class Review(Loop):
    def test_a_module_is_reviewed_before_the_user_sees_it(self):
        self.assertIn("not gated", self.review("passed")["error"])
        r = self.gated()
        self.assertEqual(r["step"], "3.6")
        self.assertNotIn("notify", r)
        self.assertIn("fresh eyes", self.gate("M1", signoff=True, approved=True)["error"])
        given = self.review()["reviewer"]
        self.assertTrue((self.root / given["read"]).is_file())
        self.assertIn("--markdown-file", self.review("passed", " ")["error"])
        r = self.review("passed")
        self.assertEqual((r["step"], r["notify"]), ("3.7", "Module Core is ready for you to try."))
        self.assertTrue(self.log("reviews/M1.md").startswith("# Reviews of module M1\n"))
        self.assertIn("Nothing.", self.log("reviews/M1.md"))
        self.assertEqual(self.gate(None, verify=True)["problems"], [])
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))

    def test_defects_reopen_and_need_another_review(self):
        self.gated()
        r = self.review("failed", "main.py:1 is wrong")
        self.assertEqual(r["step"], "3.6")
        self.assertIn("--reopen", r["next_action"])
        self.assertIn("error", self.gate("M1", signoff=True, approved=True))
        self.review("passed")
        self.gate("M1", reopen=True)
        self.assertNotIn("inspected", self.roadmap())
        self.assertEqual(self.log("reviews/M1.md").count("## "), 4)  # with the hunt and the documentation

    def test_a_failed_review_takes_back_an_earlier_one(self):
        self.gated()
        for earlier, approved in (("passed", False), ("skipped", True)):
            with self.subTest(earlier):
                self.assertEqual(self.review(earlier, approved=approved)["step"], "3.7")
                self.assertEqual(self.review("failed", "main.py:1 is wrong")["step"], "3.6")
                self.assertNotIn("inspected", self.roadmap())
                self.assertIn("fresh eyes", self.gate("M1", signoff=True, approved=True)["error"])

    def signoff(self):
        return self.gate("M1", signoff=True, approved=True)

    def reviewed(self, git):
        self.tearDown()
        self.setUp()
        if git:
            self.repository()
        self.gated()
        self.assertEqual(self.review("passed")["step"], "3.7")
        return self.log("reviews/M1.md")

    def test_after_a_changed_test_a_new_check_is_enough(self):
        for git in (False, True):
            for gate in (False, True):
                with self.subTest(git=git, gate=gate):
                    said = self.reviewed(git)
                    self.write("tests/check_bad.py", "raise SystemExit(1)\n")
                    self.write("check_x.py", PASS + "# More.\n")
                    refused = self.signoff()["error"]
                    self.assertRegex(refused, r"check_x\.py.*check --id=M1 --file=check_x\.py, then gate --id=M1 --signoff")
                    self.assertNotIn("review", refused)
                    self.assertFalse(self.check("M1", script="tests/check_bad.py", files=["check_x.py"])["passed"])
                    self.assertIn("check --id=M1", self.signoff()["error"])  # a failed one does not count
                    self.assertTrue(self.check("M1")["passed"])
                    if gate:
                        r = self.gate("M1")
                        self.assertEqual((r.get("error"), r["step"]), (None, "3.7"))
                    r = self.signoff()
                    self.assertEqual((r.get("error"), r["step"]), (None, "3.8" if r["step"] == "3.8" else "4.1"))
                    self.assertEqual(self.log("reviews/M1.md"), said)
                    self.assertEqual(self.gate(None, verify=True)["problems"], [])

    def test_after_changed_code_the_review_is_asked_for_again(self):
        for git in (False, True):
            with self.subTest(git=git):
                self.reviewed(git)
                self.write("main.py", "print(3)\n")
                self.assertRegex(self.signoff()["error"], r"main\.py.*check --id=M1, .*gate --id=M1, .*review")
                self.assertTrue(self.check("M1")["passed"])
                refused = self.signoff()["error"]
                self.assertRegex(refused, r"review.* read changed: main\.py.*gate --id=M1")
                self.assertNotIn("check --id", refused)
                self.assertIn("inspected: ", self.roadmap())
                r = self.gate("M1")
                self.assertEqual((r.get("error"), r["step"]), (None, "3.6"))
                self.assertIn("fresh eyes", r["next_action"])
                self.assertIn("main.py", r["review_again"])
                self.assertNotIn("inspected: ", self.roadmap())
                self.assertIn("docs: none", self.roadmap())  # the reviewer holds the documentation against the code
                self.assertIn("fresh eyes", self.signoff()["error"])
                self.review("passed")
                if git:
                    self.assertIn("quality check", self.signoff()["error"])
                    self.hunt("passed")
                self.assertNotIn("error", self.signoff())

    def test_a_review_that_read_the_changed_code_stands(self):
        self.repository()
        self.gated()
        self.write("main.py", "print(3)\n")
        self.review("passed")
        self.hunt("passed")
        self.assertNotIn("review", self.signoff()["error"])
        self.check("M1")
        self.assertNotIn("error", self.signoff())

    def test_a_new_check_of_fewer_files_stands_together_with_the_old_one(self):
        self.reviewed(False)
        self.write("check_x.py", PASS + "# More.\n")
        self.assertTrue(self.run_check("M1", ["check_x.py"])["passed"])
        board = self.roadmap()
        self.assertNotIn("error", self.gate("M1"))
        self.assertEqual(self.roadmap(), board)  # its gate names the check that stands for more
        self.write("main.py", "print(3)\n")
        self.assertIn("main.py", self.signoff()["error"])
        self.write("main.py", "print(1 + 1)\n")
        self.assertNotIn("error", self.signoff())

    def test_only_the_user_skips_it(self):
        self.gated()
        self.assertIn("only the user", self.review("skipped", "")["error"])
        self.assertEqual(self.review("skipped", "", approved=True)["step"], "3.7")
        self.assertIn("inspected: skipped", self.roadmap())

    def test_reviewer_gets_the_changes_of_the_module_only(self):
        self.repository()
        base = self.asked("rev-parse", "HEAD").strip()
        self.green()
        self.assertIn("committed", self.gate("M1.1.1", commit=True))
        self.assertEqual(self.review()["reviewer"]["changes"], f"git diff {base[:12]} -- . :!overlord")

    def test_skipped_is_no_outcome_of_a_phase(self):
        workspace.set_cursor(self.info, "4.1", "overlord/4_finalization/1_full_test_suite/skills.md", "Test.")
        r = work.work("checkpoint", path=self.info, phase="testing", outcome="skipped", markdown="x")
        self.assertIn("passed or failed", r["error"])


class Position(unittest.TestCase):
    def plan(self, title, extra=""):
        rm = roadmap.Roadmap.parse(
            f"# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M2 {title} | depends: none\n- [x] M2.1 F Fix M1: wrong sum | gate: x\n"
            f"  - [x] M2.1.1 T Sum | test: t.py | red: a | green: b\n{extra}")
        return roadmap.position(rm, [])

    def test_a_fix_alone_does_not_finish_the_next_module(self):
        self.assertEqual(self.plan("M2 Playtest")[0], "3.1")
        self.assertIn("own features", self.plan("M2 Playtest")[2])
        own = "- [x] M2.2 F Own work | gate: x\n  - [x] M2.2.1 T Own | test: t.py | red: a | green: b\n"
        self.assertEqual(self.plan("M2 Playtest", own)[0], "3.6")
        self.assertEqual(self.plan("M2 Fix what testers found")[0], "3.6")

    def test_milestones(self):
        rm = roadmap.Roadmap.parse("# R\n\nVersion: 0.0.0.0\n\n### [ ] M1 A\n## Milestone 2 Two\n### [ ] M2 B\n"
                                   "### [ ] M3 C\n## Backlog\n- idea\n")
        self.assertEqual([(h, [m.id for m in ms]) for h, ms in rm.milestones()], [("", ["M1"]), ("Milestone 2 Two", ["M2", "M3"])])


class Commits(Loop):
    def one_step(self, **more):
        return work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "main.py"],
                         kind="behavior", item="M1.1.1", gate=True, **more)

    def test_check_gate_and_commit_in_one_step(self):
        self.write("other.py", "x = 1\n")
        self.repository()
        self.assertFalse(self.run_check("M1.1.1", ["check_x.py", "main.py"])["passed"])
        self.write("check_x.py", PASS)
        self.write("other.py", "x = 2\n")
        self.write("häßlich.txt", "new and not ours")
        self.write("overlord/kept.pyc", "what Python makes again")
        self.git("add", "other.py")  # the user prepared this for a commit of their own
        r = self.one_step(commit=True, trailers=["Co-Authored-By: A <a@example.com>"])
        self.assertEqual((r.get("error"), r.get("gated"), r["passed"], r["step"]), (None, "M1.1.1", True, "3.5"), r)
        self.assertEqual(r.get("not_committed"), ["häßlich.txt", "other.py", "overlord/kept.pyc"], r)
        self.assertNotIn("commit", r)
        self.assertEqual(self.asked("log", "-1", "--format=%B").strip(), "M1.1.1: Adds two numbers\n\nCo-Authored-By: A <a@example.com>")
        names = self.asked("show", "--name-only", "--format=", "HEAD").split()
        self.assertIn("check_x.py", names)
        self.assertIn("overlord/docs/roadmap.md", names)
        self.assertNotIn("other.py", names)
        self.assertNotIn("overlord/docs/status.html", names)
        self.assertIn("other.py", self.asked("diff", "--cached", "--name-only"))

    def test_failing_check_is_not_gated(self):
        self.repository()
        r = self.one_step(commit=True)
        self.assertEqual((r["passed"], r["item"]), (False, "M1.1.1"))
        self.assertNotIn("committed", r)
        self.assertIn("- [ ] M1.1.1", self.roadmap())

    def test_check_that_passes_without_a_red_one_is_reported(self):
        self.write("check_x.py", PASS)
        r = self.one_step()
        self.assertTrue(r["passed"])
        self.assertIn("no failing check", r["error"])
        self.assertNotIn("gated", r)

    def test_folders_deleted_files_and_hooks(self):
        self.write("src/a.py", "a = 1\n")
        self.write("src/b.py", "b = 1\n")
        self.repository()
        self.write("src/a.py", "a = 2\n")
        (self.root / "src/b.py").unlink()
        self.assertIn("committed", work._commit(self.info.resolve(), "v1: x", ["src"]))
        self.assertEqual(sorted(self.asked("show", "--name-only", "--format=", "HEAD").split()), ["src/a.py", "src/b.py"])
        self.write(".git/hooks/pre-commit", "#!/bin/sh\necho not today >&2\nexit 1\n")
        os.chmod(self.root / ".git/hooks/pre-commit", 0o755)
        self.write("src/a.py", "a = 3\n")
        self.assertIn("not today", work._commit(self.info.resolve(), "v1: y", ["src"])["commit_error"])

    def test_without_git(self):
        self.green()
        r = self.gate("M1.1.1", commit=True)
        self.assertNotIn("committed", r)
        self.assertNotIn("error", r)


class Affected(Loop):
    def setUp(self):
        super().setUp()
        for name, body in {
            "core/pyproject.toml": "[project]\nname='core'\n", "core/core/sums.py": "def add(): pass\n", "core/tests/test_sums.py": "from core.sums import add\n",
            "shop/pyproject.toml": "[project]\nname='shop'\n", "shop/shop/price.py": "from core.sums import add\ndef price(): pass\n", "shop/shop/cart.py": "x = 1\n", "shop/tests/test_price.py": "from shop.price import price\n",
            "web/pyproject.toml": "[project]\nname='web'\n", "web/web/page.py": "from shop.price import price\n", "web/tests/test_page.py": "import web.page\n",
            "alone/pyproject.toml": "[project]\nname='alone'\n", "alone/alone/x.py": "y = 1\n",
        }.items():
            self.write(name, body)

    def ask(self, **more):
        return work.work("affected", path=self.info, **more)

    def test_direct_and_indirect_users(self):
        found = self.ask(files=["core/core/sums.py"])["affected"]
        self.assertEqual((found["changed"], found.get("uses_it"), found.get("uses_it_indirectly")),
                         ({"core": ["core/core/sums.py"]}, ["shop"], ["web"]))
        self.assertEqual(found["commands"], [["pytest", "core/tests/test_sums.py", "shop/tests/test_price.py"]])

    def test_git_says_what_changed(self):
        self.repository()
        self.assertIn("Nothing", self.ask()["error"])
        (self.root / "shop/shop/price.py").unlink()
        self.write("alone/alone/new.py", "z = 1\n")
        self.assertEqual(set(self.ask()["affected"]["changed"]), {"shop", "alone"})
        self.git("add", ".")
        self.git("commit", "-qm", "more")
        self.assertEqual(set(self.ask(since="HEAD~1")["affected"]["changed"]), {"shop", "alone"})
        self.assertIn("cannot compare", self.ask(since="nowhere")["error"])

    def test_rust_command(self):
        for name, uses in (("a", ""), ("b", 'a = { path = "../a" }\n')):
            self.write(f"crates/{name}/Cargo.toml", f'[package]\nname = "{name}"\n[dependencies]\n{uses}')
            self.write(f"crates/{name}/src/lib.rs", "pub struct X;\n")
        self.write("Cargo.toml", '[workspace]\nmembers = ["crates/*"]\n')
        found = affected.affected(self.root, "x", ["crates/a/src/lib.rs"])
        self.assertIn(["cargo", "test", "-p", "a", "-p", "b"], found["commands"])
        self.assertIn(["cargo", "test", "-p", "a", "-p", "b"], found["closest"])


class Commands(unittest.TestCase):
    def test_no_command_leaves_python_caches(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = workspace.make_workspace(Path(tmp))
            env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
            commands = [p for p in sorted(info.parent.glob("*.py")) if "__main__" in p.read_text(encoding="utf-8")]
            self.assertGreater(len(commands), 5)
            for command in commands:
                with self.subTest(command.name):
                    subprocess.run([sys.executable, str(command), "--help"], cwd=tmp, env=env, capture_output=True, timeout=30)
                    self.assertEqual(list(Path(tmp).rglob("__pycache__")), [])


class Mutated(Loop):
    def setUp(self):
        super().setUp()
        self.source = b"def price(n):\r\n    return 0 if n > 3 else 5\r\n"
        (self.root / "shop.py").write_bytes(self.source)
        self.write("test_shop.py", "from shop import price\nassert price(4) == 0 and price(1) == 5\n")

    def mutate(self, *changes, **more):
        self.write("changes.json", json.dumps(changes))
        return work.work("mutate", path=self.info, changes="changes.json", command=["python3", "-B", "test_shop.py"], **more)

    def change(self, old, new, name=""):
        return {"file": "shop.py", "old": old, "new": new, "name": name}

    def test_names_the_changes_that_no_test_noticed(self):
        r = self.mutate(self.change("n > 3", "n >= 3", "limit"), self.change("else 5", "else 6", "amount"))["mutated"]
        self.assertEqual((r["survived"], [c["change"] for c in r["caught"]]), (["limit"], ["amount"]))
        self.assertIn("AssertionError", r["caught"][0]["end"])
        self.assertEqual((self.root / "shop.py").read_bytes(), self.source)
        self.assertFalse(work._planted_path(self.info.resolve()).exists())

    def test_no_change_lives_on_in_a_cache(self):
        self.write("test_shop.py", "from shop import price\nassert price(1) == 5\n")
        self.write("changes.json", json.dumps([self.change("else 5", "else 6")]))
        command = ["python3", "test_shop.py"]  # writes __pycache__
        self.assertEqual(work.work("mutate", path=self.info, changes="changes.json", command=command)["mutated"]["survived"], [])
        self.assertEqual(subprocess.run([sys.executable, "test_shop.py"], cwd=self.root).returncode, 0)

    def test_refusals_change_nothing(self):
        for changes, why in (
            ([self.change("return 9", "x")], "0 times"), ([self.change("n", "m")], "times"), ([], "JSON list"), ([{"file": "shop.py"}], "JSON list"),
            ([{**self.change("a", "b"), "file": "../x.py"}], "workspace-relative"), ([{**self.change("a", "b"), "file": "overlord/agent.md"}], "workspace-relative"),
        ):
            self.assertIn(why, self.mutate(*changes)["error"])
        self.write("test_shop.py", FAIL)
        self.assertIn("must pass", self.mutate(self.change("n > 3", "n >= 3"))["error"])
        self.assertEqual((self.root / "shop.py").read_bytes(), self.source)

    def ran(self, *changes, long=0, near="def test_it(self):\n        self.assertEqual(shop.price(1), 5)"):
        """What mutation testing returns, and the test files of each run after the first, with what stands before them."""
        case = "import unittest\n\n\nclass Case(unittest.TestCase):\n    def test_it(self):\n        {}\n"
        self.write("tests/test_far.py", case.format(f"__import__('subprocess').run([{sys.executable!r}, '-c', 'import shop; assert shop.price(3) == 5'], check=True)"))
        self.write("tests/test_near.py", f"import shop\nimport unittest\n\n\nclass Case(unittest.TestCase):\n    {near}\n")
        self.write("tests/test_other.py", case.format("pass"))
        self.write("changes.json", json.dumps(changes))
        runs, run = [], planted.run
        with mock.patch.object(planted, "LONG", long), mock.patch.object(planted, "run", lambda command, *a, **more: runs.append(command[1:]) or run(command, *a, **more)):
            r = work.work("mutate", path=self.info, changes="changes.json", command=["python3", "-m", "unittest", *(f"tests/test_{one}.py" for one in ("far", "near", "other"))])
        return r["mutated"], [(" ".join(words[:3]), [Path(w).stem[5:] for w in words[3:]]) for words in runs[1:]]

    def test_the_closest_tests_run_first_and_the_others_only_when_they_notice_nothing(self):
        done, runs = self.ran(self.change("else 5", "else 6", "amount"), self.change("n > 3", "n >= 3", "limit"), self.change("return 0", "return 0.0", "kind"))
        self.assertEqual(([c["change"] for c in done["caught"]], done["survived"]), (["amount", "limit"], ["kind"]))
        near, whole = ("-m unittest -f", ["near"]), ("-m unittest -f", ["far", "near", "other"])
        self.assertEqual(runs, [near, near, near, whole, near, whole])  # the first one without a change

    def test_closest_tests_that_do_not_pass_by_themselves_say_nothing(self):
        for near in ("pass  # for the tests of others", "def test_it(self):\n        self.assertIn('test_far', ' '.join(__import__('sys').argv))"):
            with self.subTest(near=near):
                done, runs = self.ran(self.change("n > 3", "n >= 3", "limit"), self.change("return 0", "return 0.0", "kind"), near=near)
                self.assertEqual(([c["change"] for c in done["caught"]], done["survived"]), (["limit"], ["kind"]))
                self.assertEqual((self.root / "shop.py").read_bytes(), self.source)

    def test_quick_tests_run_together(self):  # looking for the closest ones would take longer
        done, runs = self.ran(self.change("else 5", "else 6"), long=60)
        self.assertEqual((len(done["caught"]), runs), (1, [("-m unittest -f", ["far", "near", "other"])]))

    def test_endless_program_is_stopped(self):
        with mock.patch.object(planted, "run", side_effect=[0, subprocess.TimeoutExpired("x", 1)]):
            r = self.mutate(self.change("return 0", "for _ in range(10 ** 10): pass"))
        self.assertIn("stopped after", r["mutated"]["caught"][0]["end"])

    def test_next_command_restores_after_a_kill(self):
        # A process that ends at once in the middle of a run, as when somebody kills it.
        self.write("changes.json", json.dumps([self.change("n > 3", "n >= 3")]))
        code = ("import os, sys; sys.path.insert(0, 'overlord/tooling'); import planted, work\n"
                "runs = iter([lambda: 0, lambda: os._exit(9)])\nplanted.run = lambda *a, **more: next(runs)()\n"
                "work.work('mutate', changes='changes.json', command=['python3', 'test_shop.py'])")
        self.assertEqual(subprocess.run([sys.executable, "-B", "-c", code], cwd=self.root).returncode, 9)
        self.assertIn(b">= 3", (self.root / "shop.py").read_bytes())
        r = work.work("resume", path=self.info)
        self.assertEqual([Path(p).name for p in r["restored"]], ["shop.py"])
        self.assertEqual((self.root / "shop.py").read_bytes(), self.source)
        self.assertNotIn("restored", work.work("resume", path=self.info))


class Processes(unittest.TestCase):
    def test_a_stopped_run_ends_what_the_command_started(self):
        for limits in ((2, None), (None, 2)):  # its time limit, or silence
            with self.subTest(limits):
                self.stopped(*limits)

    def stopped(self, seconds, silent):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, tempfile.TemporaryFile() as output:
            mark = Path(folder) / "alive"
            child = f"import time,pathlib\nfor n in range(60): pathlib.Path({str(mark)!r}).write_text(str(n)); time.sleep(.1)"
            parent = f"import subprocess,sys; subprocess.run([sys.executable, '-c', {child!r}])"
            with self.assertRaises(subprocess.TimeoutExpired):
                project_files.run([sys.executable, "-c", parent], folder, seconds, output, silent)
            time.sleep(.3)
            before = mark.read_text()
            time.sleep(.6)
            self.assertEqual(mark.read_text(), before)


class StatusPage(Loop):
    def test_it_follows_the_work(self):
        self.write("overlord/docs/modules/M1.md", "# M1\n\n## Look and listen\n\n- Run it.\n  It prints <b>2</b>.\n- Close it.\n\n## Other\n\n- no\n")
        self.gated()
        self.assertEqual((self.data()["waiting"], self.data()["doing"]), ([], status.DOING["3.6"]))
        self.review("passed")
        waiting, = self.data()["waiting"]
        self.assertEqual((waiting["say"], waiting["list"]), ("approve module M1", ["Run it. It prints <b>2</b>.", "Close it."]))
        self.assertNotIn("<b>2", (self.docs / "status.html").read_text(encoding="utf-8"))
        self.gate("M1", signoff=True, approved=True, delegated=True)
        self.assertEqual([w["title"] for w in self.data()["waiting"]], ["Look at module Core"])
        self.gate("M1", signoff=True, approved=True)
        self.assertEqual(self.data()["waiting"], [])
        self.assertTrue(self.data()["milestones"][0]["modules"][0]["signed"])

    def test_a_running_check_is_shown(self):
        self.write("check_x.py", "import pathlib\npathlib.Path('seen.html').write_bytes(pathlib.Path('overlord/docs/status.html').read_bytes())\n")
        self.run_check("M1.1.1", ["check_x.py"])
        self.assertIn('"running":{"command":"python3 check_x.py"', (self.root / "seen.html").read_text(encoding="utf-8"))
        self.assertEqual(self.data()["running"], {})

    def test_a_decision_waits(self):
        (self.docs / "roadmap.md").write_text(self.roadmap().replace(
            "T Adds two numbers | test: check_x.py", "E Pick a library | report: docs/pick.md"), encoding="utf-8")
        self.write("docs/pick.md", "# Pick\n")
        r = work.work("check", path=self.info, command=["python3", "check_ok.py"], files=["check_ok.py", "docs/pick.md"],
                      kind="behavior", item="M1.1.1", gate=True)
        self.assertEqual((r.get("error"), r["notify"]), (None, "A decision waits for you: Pick a library."))
        waiting, = self.data()["waiting"]
        self.assertEqual((waiting["say"], waiting["link"]), ("approve decision M1.1.1", "../../docs/pick.md"))

    def test_a_broken_page_stops_nothing(self):
        with mock.patch.object(status, "write", side_effect=OSError("full")):
            self.assertIn("passed", self.run_check("M1.1.1", ["check_x.py"]))

    def test_the_page_needs_nothing_from_elsewhere(self):
        page = (REPO / "overlord/tooling/status_view.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, r"https?://|<link|src=|innerHTML|\bfetch\(")


class Notifications(Loop):
    ON = {"OVERLORD_NOTIFICATIONS": "", "CI": ""}

    def test_said_once_when_it_becomes_true(self):
        self.write("overlord/docs/roadmap.md", self.roadmap().replace("### [ ] M1", "## Milestone 1 Start\n\n### [ ] M1"))
        with mock.patch.object(notify, "send") as send:
            self.gated()
            send.assert_not_called()
            self.review("passed")
            r = self.gate("M1", signoff=True, approved=True)
        self.assertEqual(r["notify"], "Milestone 1 Start is complete.")
        self.assertEqual([c.args[2] for c in send.call_args_list], ["Module Core is ready for you to try.", "Milestone 1 Start is complete."])

    def test_texts_are_never_code(self):
        bad = "'; Remove-Item x; $(whoami) `n \""
        for platform in ("win32", "darwin", "linux"):
            with mock.patch.object(notify.sys, "platform", platform), mock.patch.object(notify.subprocess, "Popen") as start, \
                    mock.patch.object(notify.shutil, "which", return_value="x"), mock.patch.dict(os.environ, self.ON):
                self.assertTrue(notify.send(self.info, bad, bad))
            command = start.call_args.args[0]
            self.assertFalse([part for part in command if bad in part and part != bad], platform)
            self.assertEqual(bad in command, platform != "win32")
            self.assertEqual(start.call_args.kwargs["env"]["OVERLORD_TEXT"], bad)

    def test_can_be_turned_off(self):
        with mock.patch.dict(os.environ, self.ON):
            self.assertTrue(notify.wanted(self.info))
            for text in ('{"desktop": false}', "broken", "[]"):
                self.write("overlord/_config/notifications.json", text)
                self.assertFalse(notify.wanted(self.info))


class MapConflicts(Loop):
    def test_map_repairs_conflicts_in_generated_pages(self):
        self.write("one/pyproject.toml", "[project]\nname='one'\n")
        self.write("one/one/a.py", "class A: pass\n")
        work.work("map", path=self.info)
        pages = [self.docs / "map/index.html", next((self.docs / "map").glob("*.md")), self.root / "overlord/tooling/graph.md"]
        before = [p.read_text(encoding="utf-8") for p in pages]
        for page, text in zip(pages, before):
            line = "flowchart TB" if page.name == "graph.md" else text.splitlines()[4]
            page.write_text(text.replace(line, f"<<<<<<< HEAD\n{line}\n=======\nother\n>>>>>>> dev", 1), encoding="utf-8")
        self.assertNotIn("error", work.work("map", path=self.info))
        self.assertEqual([p.read_text(encoding="utf-8") for p in pages], before)


if __name__ == "__main__":
    unittest.main()
