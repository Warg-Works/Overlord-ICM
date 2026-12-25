"""Branches of modules that were built at the same time come together in dev without a hand on Overlord's records."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import merging  # noqa: E402
import roadmap  # noqa: E402
import spec  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402

PARTS = {"M1": "one", "M2": "two", "M3": "three"}
BOARD = ("# Roadmap\n\nVersion: 0.0.0.0\n\n## Milestone A Parts\n\n" + "".join(
    f"### [ ] {m} {name.title()} | depends: none | owns: src/{name}, tests/{name}\n- [ ] {m}.1 F Says {name}\n  - [ ] {m}.1.1 T Says it | test: tests/{name}/test_it.py\n\n"
    for m, name in PARTS.items()) + "## Milestone B Later\n\nMore words.\n\n### [ ] M4 Four | depends: M1\n\n## Backlog\n")


class Worktrees(unittest.TestCase):
    """A project on dev, and a worktree for the branch of each module."""
    board = BOARD
    passes = "print({feature})\n"

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.dev = self.base / "project"
        self.dev.mkdir()
        info = workspace.make_workspace(self.dev)
        workspace.set_cursor(info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan.")
        self.write(self.dev, "overlord/docs/roadmap.md", self.board)
        assigned = self.dev / "overlord/_config/assignments.md"
        assigned.write_text(re.sub(r"(?m)^(\| `3-plan` .*\| )user \|$", r"\1auto |", assigned.read_text(encoding="utf-8")), encoding="utf-8")
        self.write(self.dev, "src/shared.py", "A = 1\nB = 2\nC = 3\n")
        self.write(self.dev, ".gitignore", "__pycache__/\n")
        self.prepare()
        self.git(self.dev, "init", "-q", "-b", "main")
        self.commit(self.dev, "Set up")
        self.git(self.dev, "switch", "-q", "-c", "dev")
        self.places = {}

    def prepare(self):
        pass

    def write(self, root, name, text):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8", newline="\n")

    def git(self, root, *args, fails=False):
        done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=root, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode != 0, fails, done.stderr + done.stdout)
        return done.stdout

    def commit(self, root, words):
        for name, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            self.git(root, "config", name, value)
        self.git(root, "add", "-A")
        self.git(root, "commit", "-q", "--allow-empty", "-m", words)

    def branch(self, module, name=""):
        place = self.base / module
        self.git(self.dev, "worktree", "add", "-q", str(place), "-b", name or f"{module.lower()}-{PARTS[module]}", "dev")
        self.places[module] = place
        return place

    def do(self, action, root, **more):
        return work.work(action, path=root / "overlord/tooling/info.md", **more)

    def ok(self, action, root, **more):
        result = self.do(action, root, **more)
        self.assertNotIn("error", result, result)
        return result

    def check(self, module, item, passed=True):
        root, name = self.places[module], PARTS[module]
        r = self.ok("check", root, command=["python3", f"tests/{name}/test_it.py"], files=[f"src/{name}", f"tests/{name}"], kind="behavior", item=item)
        self.assertEqual(r["passed"], passed, r)

    def build(self, module, feature="1"):
        """One task and its feature, gated and committed."""
        root, name, item = self.places[module], PARTS[module], f"{module}.{feature}"
        self.write(root, f"src/{name}/it.py", f'"""Says {name}."""\nsaid = "{name} {feature}"\n')
        self.write(root, f"tests/{name}/test_it.py", "raise SystemExit(1)\n")
        self.check(module, f"{item}.1", passed=False)
        self.write(root, f"tests/{name}/test_it.py", self.passes.replace("{feature}", feature).replace("{base}", self.base.as_posix()))
        for one in (f"{item}.1", item):
            self.check(module, one)
            self.ok("gate", root, item=one)
        self.commit(root, f"{item}: built")

    def finish(self, module):
        """Hunt, document, check, gate, review and sign off."""
        root = self.places[module]
        self.ok("hunt", root, item=module, outcome="passed", markdown=f"No bugs in {module}.")
        self.ok("document", root, item=module, outcome="skipped", markdown="Nothing to say.")
        self.check(module, module)
        self.ok("gate", root, item=module)
        self.ok("review", root, item=module, outcome="passed", markdown=f"No defects in {module}.")
        return self.sign(module)

    def sign(self, module):
        result = self.ok("gate", self.places[module], item=module, signoff=True, approved=True)
        self.commit(self.places[module], f"{module}: signed off")
        return result

    def bring(self, module):
        """What the pull request of a branch does on the server, which knows nothing of Overlord."""
        branch = self.git(self.places[module], "branch", "--show-current").strip()
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", branch)

    def merge(self, module):
        result = self.ok("merge", self.places[module])
        self.assertNotIn("conflicts", result, result)
        self.assertEqual(self.git(self.places[module], "status", "--porcelain"), "")
        self.bring(module)
        return result

    def read(self, name, root=None):
        return ((root or self.dev) / name).read_text(encoding="utf-8")

    def items(self, root=None):
        return roadmap.Roadmap.parse(self.read("overlord/docs/roadmap.md", root))

    def sound(self, version, root=None):
        root = root or self.dev
        self.assertEqual(self.items(root).version, version)
        self.assertEqual(self.ok("gate", root, verify=True)["problems"], [])
        for file in (root / "overlord").rglob("*.md"):
            self.assertNotRegex(file.read_text(encoding="utf-8"), r"(?m)^(?:<{7}|={7}$|>{7})", str(file))


class TwoModules(Worktrees):
    def test_one_task_each_in_both_orders(self):
        for one, two in (("M1", "M2"), ("M2", "M1")):
            with self.subTest(first=one):
                self.doCleanups()
                self.setUp()
                for module in (one, two):
                    self.branch(module)
                    self.build(module)
                self.assertEqual(self.merge(one)["merged"], "")
                self.git(self.places[two], "merge", "--no-edit", "dev", fails=True)  # what git does by itself
                self.git(self.places[two], "merge", "--abort")
                r = self.merge(two)
                self.assertEqual((r["merged"], r["problems"]), ("dev", []))
                self.sound("0.0.0.0")
                rm = self.items()
                for module, name in PARTS.items():
                    done = module != "M3"
                    self.assertEqual([i.done for i in rm.descendants(module)], [done, done])
                    if done:
                        self.assertIn(f"Says {name}.", "".join(f.read_text(encoding="utf-8") for f in (self.dev / "overlord/docs/map").glob("*.md")))
                        self.assertEqual(self.read(f"overlord/docs/checks/{module}.md").count("overlord-check {"), 3)
                self.assertEqual(self.ok("resume", self.places[two])["item"], two)
                before = self.read("overlord/tooling/graph.md")
                self.ok("map", self.dev)
                self.assertEqual(self.read("overlord/tooling/graph.md"), before)  # it was made again

    def test_branches_that_meet_more_than_once(self):
        for module in ("M1", "M2"):
            self.branch(module)
            self.build(module)
        self.merge("M1")
        self.merge("M2")
        self.finish("M2")
        self.finish("M1")
        self.assertEqual(self.merge("M2")["tag_after_merge"], {"M2": "v0.1.0-1"})
        self.assertEqual(self.merge("M1")["tag_after_merge"], {"M1": "v0.1.0-2"})
        self.sound("0.1.0-2")

    def test_signed_off_before_and_after_the_merge_of_the_other(self):
        self.branch("M1")
        self.branch("M2")
        self.build("M1")
        self.build("M2")
        r = self.finish("M1")
        self.assertIn("work.py merge", r["merge"])
        self.assertNotIn("tag", r)  # another module may be there first
        self.assertEqual((r["step"], r["item"]), ("3.7", "M1"))
        self.assertIn("builds nothing else", r["next_action"])
        self.assertEqual(self.merge("M1")["tag_after_merge"], {"M1": "v0.1.0-1"})
        root = self.places["M2"]
        self.ok("hunt", root, item="M2", outcome="passed", markdown="No bugs.")
        self.ok("document", root, item="M2", outcome="skipped", markdown="Nothing.")
        self.check("M2", "M2")
        self.ok("gate", root, item="M2")
        self.ok("review", root, item="M2", outcome="passed", markdown="No defects.")
        self.commit(root, "M2: reviewed")
        r = self.merge("M2")
        self.assertEqual(r["version"], "0.1.0-1")  # M1; the feature of M2 gives none
        self.assertIn('":!src/one"', self.ok("review", root, item="M2")["reviewer"]["changes"])
        self.sign("M2")  # nothing of M1 asks for another hunt or review
        self.assertEqual(self.merge("M2")["tag_after_merge"], {"M2": "v0.1.0-2"})
        self.sound("0.1.0-2")
        fields = {m.id: m.fields for m in self.items().modules()}
        for module, version in (("M1", "0.1.0-1"), ("M2", "0.1.0-2")):
            self.assertEqual(fields[module]["version"], version)
            self.assertLessEqual({"hunted", "docs", "gate", "inspected", "signoff"}, fields[module].keys())
            self.assertIn("quality check", self.read(f"overlord/docs/reviews/{module}.md"))

    def test_one_signs_while_the_other_has_a_feature(self):
        for one, two in (("M1", "M2"), ("M2", "M1")):
            with self.subTest(first=one):
                self.doCleanups()
                self.setUp()
                self.branch("M1")
                self.branch("M2")
                self.build("M1")
                self.build("M2")
                self.finish("M1")
                self.merge(one)
                self.merge(two)
                self.sound("0.1.0-1")
                self.ok("map", self.dev)
                self.assertEqual(self.ok("resume", self.dev)["item"], "M2")

    def test_what_both_wrote_down_stays(self):
        self.branch("M1")
        self.branch("M2")
        for module in ("M1", "M2"):
            self.build(module)
            root = self.places[module]
            for name in ("session-notes", "handoff-log", "feedback"):
                self.write(root, f"overlord/docs/{name}.md", self.read(f"overlord/docs/{name}.md", root).rstrip("\n") + f"\n\n## Same day\n\nNothing.\n\nFrom {module}.\n")
            self.ok("hunt", root, item=module, outcome="passed", markdown=f"- Backlog: src/{PARTS[module]}/it.py is slow")
            self.commit(root, f"{module}: notes")
        self.merge("M1")
        self.merge("M2")
        self.sound("0.0.0.0")
        for name in ("session-notes", "handoff-log", "feedback"):
            text = self.read(f"overlord/docs/{name}.md")
            self.assertIn("## Same day\n\nNothing.\n\nFrom M1.\n", text)
            self.assertIn("## Same day\n\nNothing.\n\nFrom M2.\n", text)
        self.assertEqual(re.findall(r"(?m)^- \((M\d)\) src", self.read("overlord/docs/roadmap.md").partition("## Backlog")[2]), ["M1", "M2"])


class MayMerge(Worktrees):
    """Whether the last commit of a signed-off module may go into dev. The user's dev gets nothing that no check has run on."""
    passes = """import pathlib, time
base = pathlib.Path("{base}")
if (base / "slow").exists():
    (base / "started").touch()
    until = time.monotonic() + 300  # nobody says stop when the test itself is killed
    while not (base / "stop").exists() and time.monotonic() < until:
        time.sleep(.02)
raise SystemExit("B = 3" in pathlib.Path("src/shared.py").read_text())
"""

    def setUp(self):
        super().setUp()
        self.root = self.branch("M2")
        self.build("M2")

    def found(self, root=None, **more):
        """What status and resume say, which is the same."""
        root = root or self.root
        one, two = (self.ok(action, root).get("merge_check") for action in ("status", "resume"))
        self.assertEqual(one, two)
        if one:
            self.assertEqual(one["head"], self.git(root, "rev-parse", one["branch"]).strip())
            self.assertEqual(one["may_merge"], "why" not in one)
        return one

    def state(self, root=None):
        found = self.found(root)
        return found["state"], found.get("why", "")

    def dev_gets(self, name, text, words="Something else"):
        self.write(self.dev, name, text)
        self.commit(self.dev, words)

    def head(self):
        return self.git(self.root, "rev-parse", "HEAD").strip()

    def again(self, passed=True, **more):
        before = [self.read(f"overlord/{name}", self.root) for name in ("docs/roadmap.md", "tooling/info.md")]
        result = self.ok("check", self.root, item="M2", **more)
        self.assertEqual(result["passed"], passed, result)
        self.assertEqual([self.read(f"overlord/{name}", self.root) for name in ("docs/roadmap.md", "tooling/info.md")], before)  # nothing in the signoff
        self.assertEqual(self.ok("gate", self.root, verify=True)["problems"], [])
        return result

    def test_nothing_is_said_before_the_signoff_or_after_the_merge(self):
        self.assertIsNone(self.found())
        self.finish("M2")
        self.assertTrue(self.found()["may_merge"])
        self.merge("M2")
        self.assertIsNone(self.found())

    def test_nothing_came_in(self):
        self.finish("M2")
        last = work._checks(self.root / "overlord/tooling/info.md")[-1]["id"]
        self.assertEqual(self.found(), {"module": "M2", "branch": "m2-two", "into": "dev", "into_head": self.git(self.dev, "rev-parse", "dev").strip(), "head": self.head(),
                                        "may_merge": True, "state": "passed", "check_id": last})
        merged = self.ok("merge", self.root)
        self.assertEqual((merged["merged"], merged["merge_check"]), ("", self.found()))
        self.assertIn("Nothing to do", merged["next_action"])
        self.assertIn("may go into dev", merged["next_action"])

    def test_code_came_in(self):
        self.finish("M2")
        self.dev_gets("src/shared.py", "A = 2\nB = 2\nC = 3\n")
        self.assertEqual(self.state(), ("behind", "dev has commits that m2-two lacks."))
        self.assertIn("work.py merge", self.do("check", self.root, item="M2")["error"])  # it would run for nothing
        merged = self.ok("merge", self.root)
        came = f"dev came in at {self.head()[:7]}, and the module's check has not passed on it yet."
        self.assertEqual((merged["merged"], merged["merge_check"]), ("dev", self.found()))
        self.assertEqual(self.state(), ("missing", came))
        advice = f"Not into dev yet: {came} Run `work.py check --id M2`"
        self.assertIn(advice, merged["next_action"])
        self.assertTrue(self.ok("resume", self.root)["next_action"].startswith(advice))
        checked = self.again()
        self.assertEqual((checked["command"], checked["merge_check"], self.state()), (["python3", "tests/two/test_it.py"], self.found(), ("passed", "")))
        self.assertIn("may go into dev", checked["next_action"])
        self.assertEqual(self.git(self.root, "status", "--porcelain"), "")  # the record has its commit
        self.assertEqual(self.git(self.root, "show", "--format=", "--name-only", "HEAD").split(), ["overlord/docs/checks/M2.md"])
        self.assertEqual(self.ok("resume", self.root)["step"], "3.7")
        self.bring("M2")
        self.sound("0.1.0-1")

    def test_only_records_and_pages_came_in(self):
        self.write(self.root, "tests/two/pages.py", "NAMES = ['guide.md']\n")
        self.commit(self.root, "M2.1: a helper")
        self.finish("M2")
        self.dev_gets("overlord/docs/session-notes.md", "# Session notes\n\nMore.\n")
        self.dev_gets("docs/other.md", "What nobody tests.\n")
        merged = self.ok("merge", self.root)
        self.assertEqual((merged["merged"], self.state()), ("dev", ("passed", "")))
        self.assertNotIn("Not into dev", merged["next_action"])
        self.dev_gets("docs/guide.md", "What a test reads.\n")
        self.ok("merge", self.root)
        self.assertEqual(self.state()[0], "missing")

    def test_the_check_runs(self):
        self.finish("M2")
        self.dev_gets("src/new.py", "D = 4\n")
        self.ok("merge", self.root)
        (self.base / "slow").touch()
        tooling = Path(work.__file__).parent
        code = f"import sys; sys.path.insert(0, {str(tooling)!r}); import work; print(work.work('check', path={str(self.root / 'overlord/tooling/info.md')!r}, item='M2')['passed'])"
        run = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: ((self.base / "stop").touch(), run.wait(), run.stdout.close()))
        while not (self.base / "started").exists():
            self.assertIsNone(run.poll())
        self.assertEqual(self.ok("status", self.root)["running_check"]["item"], "M2")
        self.assertEqual(self.state(), ("running", "The check runs."))
        (self.base / "stop").touch()
        waited = self.ok("wait", self.root)
        self.assertEqual(run.communicate()[0].strip(), "True")
        self.assertEqual(waited["merge_check"], self.found())
        self.assertEqual(self.state(), ("passed", ""))

    def test_the_check_failed(self):
        self.finish("M2")
        self.dev_gets("src/shared.py", "A = 1\nB = 3\nC = 3\n")
        self.ok("merge", self.root)
        failed = self.again(passed=False)
        self.assertEqual((failed["merge_check"]["check_id"], self.state()), (failed["check_id"], ("failed", "The check failed on it.")))
        self.assertIn("Repair it on m2-two, commit, and run `work.py check --id M2` again", failed["next_action"])
        self.assertIn("The signoff stays.", failed["next_action"])
        self.write(self.root, "src/shared.py", "A = 1\nB = 4\nC = 3\n")
        self.assertIn("Commit src/shared.py first", self.do("check", self.root, item="M2")["error"])
        self.commit(self.root, "M2: fits the new B")
        self.assertEqual(self.state()[0], "missing")
        self.again()
        self.assertEqual(self.state(), ("passed", ""))
        self.sound("0.1.0-1", self.root)

    def test_a_commit_after_the_check(self):
        self.finish("M2")
        self.write(self.root, "overlord/docs/session-notes.md", "# Session notes\n\nMore.\n")
        self.commit(self.root, "Notes")
        self.assertEqual(self.state(), ("passed", ""))
        self.write(self.root, "src/two/it.py", "said = 'two'\n")
        self.assertEqual(self.state(), ("passed", ""))  # the question is about the commit
        self.commit(self.root, "One more thing")
        self.assertEqual(self.state(), ("missing", "src/two/it.py is not what the module's check passed on."))
        self.git(self.root, "revert", "--no-edit", "HEAD")
        self.assertEqual(self.state(), ("passed", ""))

    def test_what_no_commit_has_counts_too(self):
        self.write(self.root, "src/new.py", "D = 4\n")
        self.commit(self.root, "M2.1: more")  # since the check of the feature
        self.write(self.root, "src/forgotten.py", "E = 5\n")
        self.sign = lambda module: self.ok("gate", self.root, item=module, signoff=True, approved=True)
        self.finish("M2")
        self.git(self.root, "add", "-A", "--", ".", ":!src/forgotten.py")
        self.git(self.root, "commit", "-qm", "M2: signed off")
        self.assertEqual(self.state(), ("missing", "src/forgotten.py is not what the module's check passed on."))
        self.commit(self.root, "What was forgotten")
        self.assertEqual(self.state(), ("passed", ""))

    def test_a_check_with_fewer_tests_does_not_count(self):
        self.finish("M2")
        self.dev_gets("src/new.py", "D = 4\n")
        self.ok("merge", self.root)
        self.write(self.root, "tests/small.py", "pass\n")
        self.commit(self.root, "A small test")
        self.again(command=["python3", "tests/small.py"], files=["tests/small.py"])
        self.assertEqual(self.state()[0], "missing")

    def test_a_record_of_an_older_version_says_too_little(self):
        self.finish("M2")
        log = self.root / "overlord/docs/checks/M2.md"
        text = re.sub(r', ?"uncommitted": ?\{[^}]*\}', "", log.read_text(encoding="utf-8"))
        self.assertNotIn("uncommitted", text)
        log.write_text(text, encoding="utf-8")
        self.assertEqual(self.state(), ("missing", "The module's check has not passed on it yet."))
        self.again()
        self.assertEqual(self.state(), ("passed", ""))

    def fix(self, branch="m2-fix"):
        """A repair of the finished module, with its test."""
        if branch == "m2-fix":
            self.git(self.root, "switch", "-q", "-c", branch, "dev")
        self.write(self.root, "src/two/again.py", "again = 2\n")
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("\n### [ ] M3", "- [ ] M2.2 F Fix: says it twice\n  - [ ] M2.2.1 T Once | test: tests/two/test_once.py\n\n### [ ] M3"), encoding="utf-8")
        for text, passed, items in (("raise SystemExit(1)\n", False, ["M2.2.1"]), ("pass\n", True, ["M2.2.1", "M2.2"])):
            self.write(self.root, "tests/two/test_once.py", text)
            for item in items:
                self.assertEqual(self.ok("check", self.root, item=item, command=["python3", "tests/two/test_once.py"], files=["tests/two/test_once.py"], kind="behavior")["passed"], passed)
                if passed:
                    self.ok("gate", self.root, item=item)
        self.commit(self.root, "M2.2: once")

    def test_the_test_of_a_repair_is_enough(self):
        self.finish("M2")
        self.merge("M2")
        self.branch("M1")
        self.build("M1")
        self.merge("M1")  # dev goes on before the repair begins
        self.fix()
        self.assertEqual((self.found()["branch"], self.state()), ("m2-fix", ("passed", "")))
        self.dev_gets("src/new.py", "D = 4\n")
        self.ok("merge", self.root)
        self.assertEqual(self.state()[0], "missing")
        checked = self.again()  # code came in: the module's own test files, and no others
        self.assertEqual(checked["list"], {"own": 2})
        self.assertEqual(self.state(), ("passed", ""))

    def test_a_repair_after_a_squashed_pull_request_is_enough_too(self):
        self.finish("M2")
        self.git(self.dev, "merge", "-q", "--squash", "m2-two")
        self.dev_gets("src/new.py", "D = 4\n", "M2, squashed")
        self.fix()
        self.assertEqual(self.state(), ("passed", ""))

    def test_a_repair_before_the_merge_proves_nothing_about_what_a_rebase_brings(self):
        self.finish("M2")
        self.dev_gets("src/shared.py", "A = 1\nB = 3\nC = 3\n")  # breaks the test of M2, not that of the repair
        self.git(self.root, "rebase", "-q", "dev")
        self.fix("m2-two")
        self.assertEqual(self.state(), ("missing", "src/shared.py, src/two/again.py, tests/two/test_once.py are not what the module's check passed on."))
        self.again(passed=False)
        self.assertEqual(self.state()[0], "failed")

    def test_a_rebase_brings_code_in(self):
        self.write(self.root, "tests/two/test_more.py", "pass\n")
        self.commit(self.root, "M2.1: one more test")
        self.check = lambda module, item: self.ok("check", self.root, item=item)  # the tests that Overlord chooses
        self.finish("M2")
        self.dev_gets("src/shared.py", "A = 1\nB = 3\nC = 3\n")
        self.git(self.root, "rebase", "-q", "dev")
        self.assertEqual(self.state(), ("missing", "src/shared.py is not what the module's check passed on."))
        self.assertEqual(self.again(passed=False, files=["tests/two/test_more.py"])["list"], {"own": 2})  # one more file, never fewer
        self.write(self.root, "src/shared.py", "A = 1\nB = 4\nC = 3\n")
        self.commit(self.root, "M2: fits the new B")
        self.again()
        self.assertEqual(self.state(), ("passed", ""))

    def test_other_commits_with_the_same_code_are_the_same(self):
        self.finish("M2")
        self.git(self.root, "commit", "-q", "--amend", "-m", "M2: signed off, in other words")
        self.assertEqual(self.state(), ("passed", ""))
        self.git(self.root, "reset", "-q", "--soft", "dev")
        self.commit(self.root, "M2 in one commit")
        self.assertEqual(self.state(), ("passed", ""))

    def test_whatever_changes_after_the_signoff_the_named_command_gets_there(self):
        self.write(self.root, "src/old.py", "C = 3\n")
        self.finish("M2")
        for n, change in enumerate((lambda: self.write(self.root, "src/new.py", "D = 4\n"), lambda: self.write(self.root, ".gitignore", "__pycache__/\n*.log\n"),
                                    lambda: self.git(self.root, "rm", "-q", "src/old.py"),
                                    lambda: (self.dev_gets("src/other.py", "E = 5\n"), self.git(self.root, "cherry-pick", "dev")))):
            with self.subTest(n=n):
                change()
                self.git(self.root, "add", "-A")
                self.git(self.root, "commit", "-q", *(["--amend"] if n % 2 else []), "--allow-empty", "-m", "One more thing")
                if n == 3:
                    self.assertEqual(self.state()[0], "behind")
                    self.ok("merge", self.root)
                self.assertEqual(self.state()[0], "missing")
                self.assertIn("Run `work.py check --id=M2`, with --file for the test of the repair.", self.ok("resume", self.root)["next_action"])  # no test uses it, and both get there
                self.again(**({"files": ["tests/two/test_it.py"]} if n % 2 else {}))
                self.assertEqual(self.state(), ("passed", ""))
        self.assertIn("passed on exactly this code", self.do("check", self.root, item="M2")["error"])

    def test_a_check_on_another_branch_counts_only_for_the_same_code(self):
        self.finish("M2")
        self.write(self.root, "src/new.py", "D = 4\n")
        self.commit(self.root, "One more thing")
        self.git(self.root, "switch", "-q", "-c", "m2-other", "HEAD~1")
        self.assertIn("passed on exactly this code", self.do("check", self.root, item="M2")["error"])
        self.git(self.root, "switch", "-q", "m2-two")
        self.assertEqual(self.state()[0], "missing")
        self.again()
        self.git(self.root, "switch", "-q", "m2-other")
        self.git(self.root, "checkout", "-q", "m2-two", "--", ".")
        self.commit(self.root, "The same, by hand")
        self.assertEqual(self.state(), ("passed", ""))

    def test_a_typed_command_counts_only_when_it_names_the_tests(self):
        self.write(self.root, "tests/two/other.py", "pass\n")
        self.commit(self.root, "M2.1: a helper")
        other = {"command": ["python3", "tests/two/other.py"], "files": ["tests", "src"], "kind": "behavior"}
        for action in ("hunt", "document"):
            self.ok(action, self.root, item="M2", outcome="passed" if action == "hunt" else "skipped", markdown="Nothing.")
        self.assertIn("The command does not name every test file of M2", self.do("check", self.root, item="M2", **other)["error"])  # and does not run
        self.assertIn("`work.py check --id M2` runs them", self.do("gate", self.root, item="M2")["error"])
        self.finish("M2")
        self.dev_gets("src/shared.py", "A = 1\nB = 3\nC = 3\n")
        self.ok("merge", self.root)
        self.again(**other)
        self.assertEqual(self.state()[0], "missing")
        self.again(passed=False, command=["python3", "tests/two/test_it.py"], files=["src", "tests"])
        self.assertEqual(self.state()[0], "failed")

    def test_a_typed_command_names_also_the_tests_that_the_module_wrote_beside_its_tasks(self):
        self.write(self.root, "tests/two/test_more.py", "pass\n")
        self.commit(self.root, "M2.1: one more test")
        self.finish("M2")
        self.assertEqual(self.state(), ("missing", "The module's check did not run tests/two/test_more.py."))
        self.again()
        self.assertEqual(self.state(), ("passed", ""))

    def test_a_test_that_is_gone_did_not_pass(self):
        self.write(self.root, "tests/two/test_more.py", "pass\n")
        self.commit(self.root, "M2.1: one more test")
        self.finish("M2")
        self.git(self.root, "rm", "-q", "tests/two/test_it.py")
        self.commit(self.root, "Away with it")
        gone = "tests/two/test_it.py, a test of the module, is not in it."
        self.assertEqual(self.state(), ("missing", gone))
        self.assertIn(f"{gone} Bring it back, commit, and run `work.py check --id M2`.", self.ok("resume", self.root)["next_action"])
        self.again(command=["python3", "tests/two/test_more.py"], files=["tests"])
        self.assertEqual(self.state(), ("missing", gone))
        self.git(self.root, "revert", "--no-edit", "HEAD~1")
        self.again()
        self.assertEqual(self.state(), ("passed", ""))

    def test_a_test_that_is_in_dev_may_move_and_not_go(self):
        self.finish("M2")
        self.merge("M2")
        self.fix()
        self.git(self.root, "mv", "tests/two/test_it.py", "tests/two/test_first.py")
        self.commit(self.root, "Another name")
        self.again()
        self.assertEqual(self.state(), ("passed", ""))
        self.git(self.root, "rm", "-q", "tests/two/test_first.py")
        self.commit(self.root, "Away with it")
        self.again()
        self.assertEqual(self.state(), ("missing", "tests/two/test_it.py, a test of the module, is not in it."))
        self.git(self.dev, "rm", "-q", "tests/two/test_it.py")
        self.commit(self.dev, "Nobody needs it")
        self.ok("merge", self.root)
        self.assertEqual(self.state(), ("passed", ""))

    def test_records_alone_make_nobody_wait(self):
        self.finish("M2")
        before = self.found()
        for name in ("dev", "origin/dev"):  # a handoff on dev, here and on the server
            with self.subTest(name=name):
                self.dev_gets("overlord/docs/handoff-log.md", self.read("overlord/docs/handoff-log.md") + "| Done. |\n")
                if name != "dev":
                    self.git(self.dev, "update-ref", "refs/remotes/origin/dev", "dev")
                    self.git(self.dev, "reset", "-q", "--hard", "HEAD~2")
                self.assertEqual(self.found(), {**before, "into_head": self.git(self.dev, "rev-parse", name).strip()})
                said = self.do("check", self.root, item="M2")["error"]
                self.assertIn("passed on exactly this code. m2-two may go into dev", said)
                self.assertIn("When GitHub reports a conflict, run `work.py merge`", said)
        self.assertEqual(self.ok("merge", self.root)["merged"], "origin/dev")  # also without a conflict, for who wants it
        self.assertEqual(self.found(), {**before, "into_head": self.git(self.dev, "rev-parse", "origin/dev").strip(), "head": self.head()})
        self.git(self.dev, "update-ref", "-d", "refs/remotes/origin/dev")
        self.dev_gets("src/new.py", "D = 4\n")
        self.assertEqual(self.state()[0], "behind")

    def test_it_says_against_which_commit_of_dev(self):
        tip = lambda name="dev": self.git(self.dev, "rev-parse", name).strip()  # noqa: E731
        self.finish("M2")
        self.assertEqual(self.found()["into_head"], tip())
        self.dev_gets("src/new.py", "D = 4\n")
        self.assertEqual((self.state()[0], self.found()["into_head"]), ("behind", tip()))
        server = self.base / "server.git"
        self.git(self.dev, "clone", "-q", "--bare", str(self.dev), str(server))
        self.git(self.dev, "remote", "add", "origin", str(server))
        self.git(self.dev, "push", "-q", "origin", "dev")
        self.ok("merge", self.root)
        self.again()
        before = self.found()
        self.assertEqual((before["may_merge"], before["into_head"]), (True, tip("origin/dev")))
        self.git(self.dev, "push", "-q", "origin", "m2-two~1:dev")  # somebody else was faster
        self.git(self.dev, "update-ref", "refs/remotes/origin/dev", before["into_head"])
        self.assertEqual(self.found(), before)  # nobody asked the server
        self.git(self.dev, "fetch", "-q")
        self.assertNotEqual(self.found()["into_head"], before["into_head"])

    def test_the_same_without_a_worktree(self):
        self.root = self.places["M1"] = self.dev
        self.git(self.dev, "switch", "-q", "-c", "m1-one")
        self.build("M1")
        self.finish("M1")
        self.assertEqual((self.found()["module"], self.state()), ("M1", ("passed", "")))
        self.write(self.dev, "src/one/it.py", "said = 1\n")
        self.commit(self.dev, "One more thing")
        self.assertEqual(self.state()[0], "missing")
        self.assertTrue(self.ok("check", self.dev, item="M1")["merge_check"]["may_merge"])


class HandedOver(Worktrees):
    """The row of a handoff has a commit, and a folder whose module is merged gets none any more."""
    def hand(self, root, **more):
        said = self.ok("handoff", root, sender="claude-code", receiver="codex", notes=("Done.", "", ""), **more)
        return said, self.read("overlord/docs/handoff-log.md", root).count("| Done. |")

    def open(self, root):
        return self.git(root, "status", "--porcelain").split()[1::2]

    def test_before_the_merge_the_row_goes_in_with_the_module(self):
        root = self.branch("M2")
        self.build("M2")
        self.finish("M2")
        said, rows = self.hand(root, trailers=["Made-by: x"])
        self.assertEqual((rows, said["handed_to"], self.open(root)), (1, "codex", []))
        self.assertEqual(self.git(root, "show", "--format=%s%n%(trailers)", "--name-only", "HEAD").split("\n"), ["Overlord: handoff at 3.7", "Made-by: x", "", "", "overlord/docs/handoff-log.md", ""])
        self.assertTrue(self.ok("status", root)["merge_check"]["may_merge"])
        self.merge("M2")
        self.assertIn("| Done. |", self.read("overlord/docs/handoff-log.md"))
        before = self.git(root, "rev-parse", "HEAD")
        said, rows = self.hand(root)
        self.assertEqual((rows, said["handed_to"], self.open(root), self.git(root, "rev-parse", "HEAD")), (1, "", [], before))
        self.assertEqual(said["user_reply"], "M2 is merged into dev, and nothing is left to do in this folder. Go on in ../project: say resume there.")
        self.assertEqual(Path(said["go_on_in"]), self.dev)

    def test_after_the_merge_the_next_module_begins_without_the_user(self):
        self.git(self.dev, "switch", "-q", "-c", "m2-two")
        self.places["M2"] = self.dev
        self.build("M2")
        self.finish("M2")
        self.git(self.dev, "switch", "-q", "dev")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m2-two")
        self.git(self.dev, "switch", "-q", "m2-two")
        said, _ = self.hand(self.dev)
        self.assertEqual((said["next_action"], Path(said["go_on_in"])), ("Do not wait for the user: `git switch dev`, then resume and begin the next module.", self.dev))

    def test_a_plan_on_dev_gets_its_commit_with_the_row(self):
        board = self.dev / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("### [ ] M4 Four", "### [ ] M4 Fourth"), encoding="utf-8")
        self.write(self.dev, "src/open.py", "A = 1\n")
        said, rows = self.hand(self.dev)
        self.assertEqual((rows, said["handed_to"], self.open(self.dev)), (1, "codex", ["src/open.py"]))
        self.assertEqual(self.git(self.dev, "show", "--format=", "--name-only", "HEAD").split(), ["overlord/docs/handoff-log.md", "overlord/docs/roadmap.md"])

    def test_while_code_is_open_the_row_waits_for_its_commit(self):
        root = self.branch("M2")
        self.write(root, "src/two/it.py", "said = 2\n")
        before = self.git(root, "rev-parse", "HEAD")
        self.assertEqual(self.hand(root)[1], 1)
        self.assertEqual(self.git(root, "rev-parse", "HEAD"), before)
        self.git(self.dev, "switch", "-q", "main")  # nobody works there, and Overlord commits nothing of its own
        self.hand(self.dev)
        self.assertEqual(self.open(self.dev), ["overlord/docs/handoff-log.md"])

    def test_what_lies_outside_of_overlord_stays_open_and_is_named(self):
        self.write(self.dev, "docs/specification.md", f"# Specification\n{spec.MADE}\n")
        self.commit(self.dev, "Specification")
        self.write(self.dev, "docs/specification.md", f"# Specification\n{spec.MADE}\nHalf a sent\n")
        said, rows = self.hand(self.dev)
        self.assertEqual((rows, self.open(self.dev), said["not_committed"]), (1, ["docs/specification.md"], ["docs/specification.md"]))
        self.assertTrue(said["user_reply"].endswith(" Not committed: docs/specification.md."), said["user_reply"])

    def test_a_hook_that_refuses_leaves_the_row_out_of_the_index(self):
        self.write(self.dev, "overlord/docs/new.md", "New.\n")
        hook = self.dev / ".git/hooks/pre-commit"
        self.write(self.dev, ".git/hooks/pre-commit", "#!/bin/sh\necho 'not today' >&2\nexit 1\n")
        hook.chmod(0o755)
        said, rows = self.hand(self.dev)
        self.assertEqual((rows, said["commit_error"]), (1, "not today"))
        self.assertEqual(self.git(self.dev, "diff", "--cached", "--name-only"), "")
        self.assertEqual(self.open(self.dev), ["overlord/docs/handoff-log.md", "overlord/docs/new.md"])

    def test_in_the_middle_of_a_merge_it_hides_no_conflict(self):
        self.branch("M2")
        self.build("M2")
        self.finish("M2")
        log = "overlord/docs/handoff-log.md"
        self.write(self.places["M2"], log, self.read(log, self.places["M2"]) + "| there |\n")
        self.commit(self.places["M2"], "A row there")
        self.write(self.dev, log, self.read(log) + "| here |\n")
        self.commit(self.dev, "A row here")
        for command in ("merge", "cherry-pick"):
            with self.subTest(command=command):
                self.git(self.dev, command, "m2-two", fails=True)
                before = self.git(self.dev, "rev-parse", "HEAD"), self.git(self.dev, "ls-files", "-u")
                said, rows = self.hand(self.dev)
                self.assertIn("work.py merge", said["commit_error"])
                self.assertEqual((self.git(self.dev, "rev-parse", "HEAD"), self.git(self.dev, "ls-files", "-u")), before)
                self.assertIn(log, before[1])
                self.git(self.dev, "add", log)
                self.assertIn("commit_error", self.hand(self.dev)[0])  # settled, and still open
                self.git(self.dev, "reset", "-q", "--hard")
        self.git(self.dev, "merge", "m2-two", fails=True)
        self.hand(self.dev)
        self.assertIn("committed", self.ok("merge", self.dev))
        for row in ("| here |", "| there |"):
            self.assertIn(row, self.read(log))
        self.assertNotIn("<<<<", self.read(log))

    def test_the_last_module_of_a_milestone_is_merged_too(self):
        for module in PARTS:
            self.branch(module)
            self.build(module)
            self.finish(module)
            self.merge(module)
        root = self.places["M3"]
        self.assertEqual(self.ok("resume", root)["step"], "3.8")  # its tidying up is due, on a branch of its own
        said, rows = self.hand(root)
        self.assertEqual((rows, said["handed_to"], self.open(root)), (0, "", []))

    def test_a_repair_that_begins_is_no_merged_branch(self):
        self.branch("M2")
        self.build("M2")
        self.finish("M2")
        self.merge("M2")
        self.git(self.dev, "switch", "-q", "-c", "m2-fix")
        said, rows = self.hand(self.dev)
        self.assertEqual((rows, said["handed_to"]), (1, "codex"))


class LeftOut(Worktrees):
    """Git leaves Overlord out, so that dev knows of a finished module before its code is there."""
    def test_a_squashed_pull_request_is_merged(self):
        self.git(self.dev, "rm", "-rq", "--cached", "overlord")
        self.write(self.dev, ".gitignore", "/overlord/\n__pycache__/\n")
        self.commit(self.dev, "Out")
        self.git(self.dev, "remote", "add", "origin", "https://github.com/someone/project.git")
        self.git(self.dev, "switch", "-qc", "m1-one")
        self.places["M1"] = self.dev
        self.build("M1")
        self.finish("M1")
        tip = self.git(self.dev, "rev-parse", "HEAD").strip()
        self.git(self.dev, "switch", "-q", "dev")
        merged, asked = [], []

        def state():
            work._on_github.cache_clear()
            with mock.patch.object(work, "_gh", lambda *args, **more: asked.append(args) or json.dumps([{"headRefOid": one} for one in merged])):
                said = self.ok("resume", self.dev)
            return (said.get("merge_check") or {}).get("state"), said["next_action"]
        self.assertEqual(state()[0], "passed")
        self.assertIn("m1-one may go into dev", self.ok("resume", self.dev).get("merge", "") + work._to_merge(self.dev, work._merge_check(self.dev / "overlord/tooling/info.md", self.items())))
        self.git(self.dev, "merge", "-q", "--squash", "m1-one")
        self.commit(self.dev, "M1, squashed")
        self.assertEqual(state()[0], None)  # git sees that a merge would change nothing
        self.write(self.dev, "src/one/it.py", "said = 'something else'\n")
        self.commit(self.dev, "The same line again")
        found, action = state()
        self.assertEqual(found, "behind")
        self.assertIn("lacks. Switch to m1-one first. Run `work.py merge`.", action)  # on dev it is refused
        merged.append(tip)
        self.assertEqual((state()[0], len(asked)), ("behind", 1))  # a no holds until dev moves
        self.git(self.dev, "commit", "-q", "--allow-empty", "-m", "Moves")
        self.assertEqual(state()[0], None)
        self.assertNotIn("m1-one", state()[1])
        self.assertEqual(len(asked), 2)  # and a yes for good


class OfThisComputer(Worktrees):
    """Files that change with every command and that Overlord wants out of git, in a project that has had them there since before. The time log cannot be made again."""
    OURS = ("time.md", "step-brief.md", "pipeline-state.json")
    HEAD = "# Time\n\nEach line.\n"

    def prepare(self):
        (self.dev / "overlord/docs/.gitignore").unlink()
        self.write(self.dev, "overlord/docs/time.md", self.HEAD + "- 2026-12-01T10:00:00 2026-12-01T10:05:00 3.1 M1\n")
        self.write(self.dev, "overlord/docs/step-brief.md", "Old.\n")
        self.write(self.dev, "overlord/docs/pipeline-state.json", "{}\n")

    def both(self):
        for module in ("M1", "M2"):
            root = self.branch(module)
            self.build(module)
            n = int(module[1])
            log = root / "overlord/docs/time.md"
            log.write_text(self.HEAD + f"- 2026-12-01T10:00:00 2026-12-01T10:0{5 + n}:00 3.1 M1\n- 2026-12-0{4 - n}T10:00:00 2026-12-0{4 - n}T10:09:00 3.4 {module}.1.1\n", encoding="utf-8")
            self.write(root, "overlord/docs/step-brief.md", f"The brief of {module}.\n")
            self.write(root, "overlord/docs/pipeline-state.json", f'{{"{module}": 1}}\n')
            self.git(root, "add", "-f", *(f"overlord/docs/{name}" for name in self.OURS))
            self.commit(root, f"{module}: worked")

    def tracked(self, root):
        return [name for name in self.OURS if self.git(root, "ls-files", "--", f"overlord/docs/{name}")]

    def lines(self, root):
        return [line for line in self.read("overlord/docs/time.md", root).splitlines() if line.startswith("- 2026-12-0")]

    def test_the_merge_takes_out_of_git_what_can_be_made_again_and_joins_the_time_log(self):
        self.both()
        clone = self.base / "clone"
        self.git(self.dev, "clone", "-q", str(self.dev), str(clone))
        self.assertEqual(self.tracked(self.places["M2"]), list(self.OURS))
        self.merge("M1")
        root = self.places["M2"]
        with (root / "overlord/docs/time.md").open("a", encoding="utf-8") as log:
            log.write("- 2026-12-05T10:00:00 2026-12-05T10:01:00 3.5 M2.1\n")  # since the last commit
        self.merge("M2")
        self.assertIn("/time.md", self.read("overlord/docs/.gitignore").split())
        self.git(clone, "pull", "-q")
        for place in (root, self.dev, clone):
            self.assertEqual(self.tracked(place), ["time.md"])
            self.assertEqual(self.lines(place), ["- 2026-12-01T10:00:00 2026-12-01T10:07:00 3.1 M1", "- 2026-12-02T10:00:00 2026-12-02T10:09:00 3.4 M2.1.1",
                                                 "- 2026-12-03T10:00:00 2026-12-03T10:09:00 3.4 M1.1.1", "- 2026-12-05T10:00:00 2026-12-05T10:01:00 3.5 M2.1"])
            self.assertTrue(self.read("overlord/docs/time.md", place).startswith(self.HEAD))
        spent = work._time_spent(clone / "overlord/tooling/info.md", self.items(clone))["modules"]
        self.assertEqual({module: one["work"] for module, one in spent.items()}, {"M1": 16, "M2": 10})
        self.assertEqual(self.read("overlord/docs/pipeline-state.json", root), '{"M2": 1}\n')
        self.sound("0.0.0.0")

    def test_a_branch_from_before_that_keeps_its_own_too(self):
        self.both()
        third = self.branch("M3")
        self.build("M3")
        self.merge("M1")
        self.merge("M2")
        log = self.read("overlord/docs/time.md", third)
        self.assertEqual(self.tracked(third), list(self.OURS))
        self.merge("M3")
        self.assertEqual((self.tracked(third), self.tracked(self.dev)), (["time.md"],) * 2)
        self.assertTrue({line for line in log.splitlines() if "3.4" in line} <= set(self.read("overlord/docs/time.md").splitlines()))

    def test_a_merge_that_somebody_began_loses_nothing(self):
        self.both()
        self.merge("M1")
        root = self.places["M2"]
        self.write(root, "overlord/docs/cleaned.md", "What was removed.\n")
        self.write(root, "overlord/docs/status.html", "The page.\n")
        self.git(root, "merge", "--no-commit", "dev", fails=True)
        with (root / "overlord/docs/time.md").open("a", encoding="utf-8") as log:
            log.write("- 2026-12-05T10:00:00 2026-12-05T10:01:00 3.5 M2.1\n")
        self.assertNotIn("conflicts", self.ok("merge", root))
        self.assertEqual(self.tracked(root), ["time.md"])
        self.assertEqual(self.read("overlord/docs/cleaned.md", root), "What was removed.\n")
        self.assertEqual(self.read("overlord/docs/step-brief.md", root), "The brief of M2.\n")
        self.assertNotIn("<<<<", self.read("overlord/docs/time.md", root))
        self.assertEqual([line[-6:] for line in self.lines(root)], [" 3.1 M1"[-6:], "M2.1.1", "M1.1.1", "5 M2.1"])

    def test_lines_since_the_last_commit_stay_when_only_dev_has_changed_the_log(self):
        self.both()
        self.merge("M1")
        third = self.branch("M3")
        with (self.dev / "overlord/docs/time.md").open("a", encoding="utf-8") as log:
            log.write("- 2026-12-06T10:00:00 2026-12-06T10:01:00 3.5 M1.1\n")
        self.commit(self.dev, "Worked")
        with (third / "overlord/docs/time.md").open("a", encoding="utf-8") as log:
            log.write("- 2026-12-05T10:00:00 2026-12-05T10:01:00 3.5 M3.1\n")
        self.merge("M3")
        self.assertEqual([line[-6:] for line in self.lines(third)][-2:], ["5 M3.1", "5 M1.1"])

    def test_who_took_the_time_log_out_of_git_keeps_it_out(self):
        self.both()
        self.git(self.dev, "rm", "-q", "--cached", "overlord/docs/time.md")
        self.write(self.dev, "overlord/docs/.gitignore", "/time.md\n")
        self.commit(self.dev, "Out of git")
        self.merge("M2")
        root = self.places["M2"]
        self.assertEqual((self.tracked(root), self.tracked(self.dev)), ([], []))
        self.assertTrue(self.lines(root))
        self.assertTrue(self.lines(self.dev))

    def test_what_the_second_reader_said_on_both_branches_stays(self):
        for module in ("M1", "M2"):
            self.build(module) if self.branch(module) else None
            self.write(self.places[module], "overlord/docs/specification-reviews.md", f"# What the second reader found\n\n## 2026-12-02: the whole document, passed\n\nFrom {module}.\n")
            self.commit(self.places[module], "Read")
        self.merge("M1")
        self.merge("M2")
        text = self.read("overlord/docs/specification-reviews.md")
        self.assertEqual((text.count("From M1."), text.count("From M2.")), (1, 1))


class ThreeModules(Worktrees):
    def test_each_comes_first_once(self):
        for order in (("M1", "M2", "M3"), ("M3", "M1", "M2"), ("M2", "M3", "M1")):
            with self.subTest(order=order):
                self.doCleanups()
                self.setUp()
                for module in order:
                    self.branch(module)
                    self.build(module)
                    self.finish(module)
                tags = [self.merge(module)["tag_after_merge"][module] for module in order]
                self.assertEqual(tags, ["v0.1.0-1", "v0.1.0-2", "v0.1.0-3"])  # in the order in which they reach dev
                self.sound("0.1.0-3")
                rm = self.items()
                self.assertEqual({m: "tidy" in rm.items[m].fields for m in order}, {order[0]: False, order[1]: False, order[2]: True})
                r = self.ok("resume", self.dev)
                self.assertEqual((r["step"], r["item"]), ("3.8", order[2]))


class Fixes(Worktrees):
    def test_a_fix_of_a_signed_module_beside_a_new_one(self):
        for first in ("fix", "M2"):
            with self.subTest(first=first):
                self.doCleanups()
                self.setUp()
                self.branch("M1")
                self.build("M1")
                self.finish("M1")
                self.merge("M1")
                self.git(self.dev, "worktree", "remove", "--force", str(self.places["M1"]))
                self.branch("M2")
                self.branch("M1", "m1-fix")
                board = self.read("overlord/docs/roadmap.md", self.places["M1"])
                self.write(self.places["M1"], "overlord/docs/roadmap.md", board.replace(
                    "### [ ] M2 ", "- [ ] M1.2 F Fix: says it twice\n  - [ ] M1.2.1 T Once | test: tests/one/test_it.py\n\n### [ ] M2 "))
                self.assertEqual(self.ok("resume", self.places["M1"])["item"], "M1.2.1")
                self.build("M1", "2")
                self.build("M2")
                self.finish("M2")
                for module in ("M1", "M2") if first == "fix" else ("M2", "M1"):
                    self.merge(module)
                self.sound("0.1.0-3")
                self.assertTrue(self.items().items["M1.2"].done)


class Deviations(Worktrees):
    def prepare(self):
        self.write(self.dev, "overlord/docs/design-record.md", "# Design Record\n\n## Decisions\n\n### D-1 Files\n\nChoice: plain files.\n\n## Assumptions\n\nNone.\n")

    def test_each_keeps_its_own_decision(self):
        self.addCleanup(setattr, roadmap, "ASK_DEVIATIONS", roadmap.ASK_DEVIATIONS)
        roadmap.ASK_DEVIATIONS = True
        for module in ("M1", "M2"):
            root = self.branch(module)
            self.write(root, "overlord/docs/design-record.md", self.read("overlord/docs/design-record.md", root).replace(
                "\n## Assumptions", f"\n### D-2 A cache for {PARTS[module]}\n\nModule: {module}. Ask the user: no.\nProblem: slow. Choice: a cache. Rejected: none, as slow. Cost: memory. "
                "Look at it again: when it grows.\n\n## Assumptions"))
            self.write(root, f"overlord/docs/modules/{module}.md", f"# {module}\n\nBuilds the cache of D-2.\n")
            self.ok("deviate", root, item=module, outcome="passed")
            self.build(module)
        self.merge("M1")
        r = self.merge("M2")
        self.assertEqual(r["new_ids"], {"D-2": "D-3"})
        self.sound("0.0.0.0")
        fields = {m.id: m.fields.get("deviates") for m in self.items().modules()}
        self.assertEqual((fields["M1"], fields["M2"]), ("D-2", "D-3"))
        record = self.read("overlord/docs/design-record.md")
        self.assertEqual(re.findall(r"(?m)^### (D-\d .*)$", record), ["D-1 Files", "D-2 A cache for one", "D-3 A cache for two"])
        self.assertIn("## Assumptions", record)
        self.assertIn("cache of D-3", self.read("overlord/docs/modules/M2.md"))
        self.assertIn("cache of D-2", self.read("overlord/docs/modules/M1.md"))
        self.assertEqual(self.ok("resume", self.places["M2"])["item"], "M2")

    def test_a_yes_of_the_user_goes_with_its_entry(self):
        text = "## Decisions\n\n### D-2 Cache\n\nModule: M2. Replaces D-4.\nAsk the user: yes\nSay\n\n### D-4 Old\n\nReplaced by D-2.\n"
        entry = merging.decisions._entries(text, r"Decisions\b")[0]
        text = text.replace("Say\n", f"Say\nAgreed by the user on 2026-12-20. <!-- overlord:agreed {entry.digest} -->\n")
        new = merging.renamed(text, {"D-2": "D-7", "D-4": "D-8"}, r"Decisions\b")
        self.assertFalse(merging.decisions._entries(new, r"Decisions\b")[0].waits, new)


class RealConflicts(Worktrees):
    def clash(self):
        for module, value in (("M1", "10"), ("M2", "20")):
            root = self.branch(module)
            self.write(root, "src/shared.py", f"A = 1\nB = {value}\nC = 3\n")
            self.build(module)

    def test_the_projects_own_files_are_left_to_the_user(self):
        self.clash()
        self.merge("M1")
        root = self.places["M2"]
        r = self.ok("merge", root)
        self.assertEqual(list(r["conflicts"]), ["src/shared.py"])
        self.assertNotIn("committed", r)
        self.assertIn("<<<<<<<", self.read("src/shared.py", root))
        self.assertEqual(self.items(root).version, "0.0.0.0")
        self.assertEqual(list(self.ok("merge", root)["conflicts"]), ["src/shared.py"])  # asking again hides nothing
        self.write(root, "src/shared.py", "A = 1\nB = 30\nC = 3\n")
        self.assertIn("conflicts", self.ok("merge", root))  # not said to be done
        self.git(root, "add", "src/shared.py")
        self.assertIn("committed", self.ok("merge", root))
        self.bring("M2")
        self.sound("0.0.0.0")
        self.assertIn("B = 30", self.read("src/shared.py"))

    def test_the_same_words_of_a_record_changed_twice(self):
        for module, title in (("M1", "Better"), ("M2", "Worse")):
            root = self.branch(module)
            self.write(root, "overlord/docs/roadmap.md", self.read("overlord/docs/roadmap.md", root).replace("M3 Three", f"M3 {title}"))
            self.commit(root, "Words")
        self.merge("M1")
        root = self.places["M2"]
        r = self.ok("merge", root)
        self.assertEqual(list(r["conflicts"]), ["overlord/docs/roadmap.md"])
        self.assertIn("work.py merge", self.refused("resume", root))
        text = self.read("overlord/docs/roadmap.md", root)
        self.write(root, "overlord/docs/roadmap.md", re.sub(r"<{7}.*\n((?:.*\n)*?)={7}\n(?:.*\n)*?>{7}.*\n", r"\1", text))
        self.git(root, "add", "-A")
        self.assertIn("committed", self.ok("merge", root))
        self.assertIn("M3 Better", self.read("overlord/docs/roadmap.md", root))

    def refused(self, action, root):
        try:
            return self.do(action, root)["error"]
        except ValueError as error:
            return str(error)


class Ways(Worktrees):
    def test_a_pull_request_on_a_server(self):
        server, other = self.base / "server.git", self.base / "other"
        self.git(self.base, "clone", "-q", "--bare", str(self.dev), str(server))
        self.git(self.dev, "remote", "add", "origin", str(server))
        for module in ("M1", "M2"):
            self.branch(module)
            self.build(module)
            self.ok("merge", self.places[module])
            self.git(self.places[module], "push", "-q", "origin", "HEAD")
        self.git(self.base, "clone", "-q", str(server), str(other))
        self.git(other, "switch", "-q", "dev")

        def press(branch, fails=False):  # the button on the server
            self.git(other, "fetch", "-q")
            self.git(other, "merge", "-q", "--no-ff", "--no-edit", f"origin/{branch}", fails=fails)
        press("m1-one")
        self.git(other, "push", "-q", "origin", "dev")
        press("m2-two", fails=True)
        self.git(other, "merge", "--abort")
        self.assertEqual(self.ok("merge", self.places["M2"])["merged"], "origin/dev")  # this computer's dev never moved
        self.git(self.places["M2"], "push", "-q", "origin", "HEAD")
        press("m2-two")
        self.sound("0.0.0.0", other)

    def test_a_merge_that_somebody_began(self):
        self.branch("M1")
        self.branch("M2")
        self.build("M1")
        self.build("M2")
        self.finish("M1")
        self.finish("M2")
        self.bring("M1")
        self.git(self.dev, "merge", "--no-edit", "m2-two", fails=True)
        self.assertIn("committed", self.ok("merge", self.dev))
        self.sound("0.1.0-2")
        self.assertEqual([self.items().items[m].fields["version"] for m in ("M1", "M2")], ["0.1.0-1", "0.1.0-2"])

    def test_what_it_refuses(self):
        self.assertIn("Switch to the branch", self.refused(self.dev))
        root = self.branch("M1")
        self.assertIn("Nothing to do", self.ok("merge", root)["next_action"])
        self.build("M1")
        self.write(root, "src/shared.py", "A = 5\n")
        self.assertIn("Commit src/shared.py first", self.refused(root))

    def test_what_overlord_makes_again_does_not_stop_it(self):
        for module in ("M1", "M2"):
            self.build(module) if self.branch(module) else None
        self.merge("M1")
        root = self.places["M2"]
        page = next((root / "overlord/docs/map").glob("*.md"))
        page.write_text(page.read_text(encoding="utf-8") + "\nOld.\n", encoding="utf-8")
        self.assertIn("committed", self.ok("merge", root))

    def test_a_hook_that_refuses_the_commit_hides_nothing(self):
        for module in ("M1", "M2"):
            self.branch(module)
            self.build(module)
        self.bring("M1")
        hook = self.dev / ".git/hooks/pre-merge-commit"
        for name in ("pre-merge-commit", "pre-commit"):
            hook = self.dev / ".git/hooks" / name
            hook.parent.mkdir(exist_ok=True)
            hook.write_text("#!/bin/sh\necho no way >&2\nexit 1\n", encoding="utf-8", newline="\n")
            os.chmod(hook, 0o755)
        self.assertIn("no way", self.refused(self.places["M2"]))
        for name in ("pre-merge-commit", "pre-commit"):
            (self.dev / ".git/hooks" / name).unlink()
        self.assertIn("committed", self.ok("merge", self.places["M2"]))

    def refused(self, root):
        try:
            return self.do("merge", root)["error"]
        except ValueError as error:
            return str(error)


class OwnBranch(Worktrees):
    def test_a_worktree_builds_its_module_whatever_the_setting_says(self):
        root = self.branch("M2")
        self.assertNotIn('"parallel_modules": true', self.read("overlord/_config/branches.json", root))
        r = self.ok("resume", root)
        self.assertEqual((r["item"], "branch" in r), ("M2.1.1", False))
        self.build("M2")
        self.assertEqual(self.ok("resume", root)["item"], "M2")
        self.assertIn("outside the current module M2", self.do("gate", root, item="M1.1.1")["error"])
        self.assertEqual(self.ok("resume", self.dev)["item"], "M1.1.1")

    def test_a_branch_that_fits_no_open_module_says_so(self):
        root = self.base / "stray"
        self.git(self.dev, "worktree", "add", "-q", str(root), "-b", "m9-nothing", "dev")
        self.assertIn("M9 is not in the roadmap", self.ok("resume", root)["next_action"])

    def test_a_module_that_waits_for_another_says_so(self):
        root = self.base / "four"
        self.git(self.dev, "worktree", "add", "-q", str(root), "-b", "m4-four", "dev")
        r = self.ok("resume", root)
        self.assertEqual((r["step"], r["item"]), ("3.4", "M1.1.1"))
        self.assertIn("M1 gets its own branch", r["branch"])


class PlanOnDev(Worktrees):
    """With parallel modules on, their plan is on dev before any of them begins, and the project's own folder stays on dev."""
    PLAN = "- [ ] M1.1 F Says one\n  - [ ] M1.1.1 T Says it | test: tests/one/test_it.py\n"

    def prepare(self):
        self.write(self.dev, "overlord/_config/branches.json", '{"parallel_modules": true}')

    def advice(self, root=None):
        return self.ok("resume", root or self.dev).get("branch", "")

    def follow(self, advice, root=None):
        for command in re.findall(r"`(git [^`]+)`", advice):
            self.git(root or self.dev, *command.split()[1:])

    def unplanned(self):
        self.write(self.dev, "overlord/docs/roadmap.md", self.board.replace(self.PLAN, ""))
        self.commit(self.dev, "Not planned yet")

    def listed(self):
        return {one["module"]: one for one in self.ok("parallel", self.dev)["parallel"]}

    def start(self, module):
        """Run the command that `parallel` gives for a module, as it stands there."""
        one = self.listed()[module]
        self.git(self.dev, *one["start"].split()[1:])
        self.places[module] = self.base / f"project-{one['branch']}"
        self.assertEqual(self.git(self.places[module], "branch", "--show-current").strip(), one["branch"])
        return one["start"].split()[-1]

    def test_a_plan_is_written_on_dev(self):
        self.unplanned()
        self.assertEqual((self.ok("resume", self.dev)["step"], self.advice()), ("3.1", ""))
        self.git(self.dev, "switch", "-q", "main")
        self.follow(self.advice())
        self.assertEqual(self.git(self.dev, "branch", "--show-current"), "dev\n")
        self.git(self.dev, "switch", "-q", "main")
        self.git(self.dev, "branch", "-q", "-D", "dev")
        self.assertIn("git branch dev main", self.advice())
        self.follow(self.advice())
        self.assertEqual(self.git(self.dev, "branch", "--show-current"), "dev\n")

    def test_when_the_plan_stands_each_module_gets_its_worktree_and_this_folder_stays(self):
        self.write(self.dev, "overlord/docs/roadmap.md", self.board.replace("Says one", "Says one aloud"))
        said = self.advice()
        self.assertIn("work.py parallel", said)
        self.assertNotIn("git switch", said)
        self.commit(self.dev, "The plan of three modules")
        self.assertEqual({module: self.start(module) for module in PARTS}, dict.fromkeys(PARTS, "dev"))
        for module, place in self.places.items():
            self.assertIn("Says one aloud", self.read("overlord/docs/roadmap.md", place))
            self.assertEqual((self.ok("resume", place)["item"], self.advice(place)), (f"{module}.1.1", ""))
        self.build("M2")
        self.assertEqual(self.advice(self.places["M2"]), "")

    def test_a_plan_on_the_branch_of_a_module_goes_to_dev_first(self):
        for planned in (False, True):
            with self.subTest(planned=planned):
                self.unplanned()
                self.git(self.dev, "switch", "-q", "-C", "m1-one")
                self.write(self.dev, "docs/notes.md", f"{planned}\n")
                self.write(self.dev, "overlord/docs/roadmap.md", self.board if planned else self.board.replace(self.PLAN, "").replace("Three", "Third"))
                self.commit(self.dev, "Plan")
                said = self.advice()
                self.assertIn("`git switch dev` and then `git merge --ff-only m1-one`", said)
                self.follow(said)
                self.assertEqual(self.read("docs/notes.md"), f"{planned}\n")
                self.assertEqual("work.py parallel" in self.advice(), planned)
        self.assertEqual(self.listed()["M1"]["start"], "git worktree add ../project-m1-one -B m1-one dev")  # its commits are in dev
        self.assertEqual(self.start("M1"), "dev")

    def test_dev_that_went_on_comes_in_before(self):
        self.git(self.dev, "switch", "-q", "-c", "m1-one")
        self.write(self.dev, "docs/notes.md", "Plan\n")
        self.commit(self.dev, "Plan")
        self.git(self.dev, "switch", "-q", "dev")
        self.write(self.dev, "src/shared.py", "A = 2\n")
        self.commit(self.dev, "A repair")
        self.git(self.dev, "switch", "-q", "m1-one")
        self.assertIn("work.py merge", self.advice())
        self.ok("merge", self.dev)
        self.assertNotIn("work.py merge", self.advice())
        self.follow(self.advice())
        self.assertEqual(self.read("docs/notes.md"), "Plan\n")

    def test_a_module_that_has_begun_stays_on_its_branch(self):
        self.git(self.dev, "switch", "-q", "-c", "m1-one")
        self.assertIn("git switch dev", self.advice())
        self.write(self.dev, "tests/one/test_it.py", "raise SystemExit(1)\n")
        self.assertEqual(self.advice(), "")
        self.commit(self.dev, "Its test")
        self.assertEqual(self.advice(), "")
        one = self.listed()["M1"]  # the line ends with its own branch, so what it is merged into is said too
        self.assertEqual((one["start"], one["base"]), ("git worktree add ../project-m1-one m1-one", "dev"))

    def test_a_branch_from_before_its_module_got_another_title(self):
        self.git(self.dev, "switch", "-q", "-c", "m2-an-older-name")
        self.write(self.dev, "src/two/it.py", "x = 1\n")
        self.commit(self.dev, "Begun")
        self.git(self.dev, "switch", "-q", "dev")
        self.assertEqual((self.listed()["M2"]["branch"], self.listed()["M1"]["branch"]), ("m2-an-older-name", "m1-one"))
        self.assertEqual((self.start("M2"), self.start("M1")), ("m2-an-older-name", "dev"))
        self.assertTrue((self.places["M2"] / "src/two/it.py").is_file())

    def test_a_module_beside_which_nothing_can_be_built_gets_a_branch_here(self):
        self.write(self.dev, "overlord/docs/roadmap.md", re.sub(r" \| owns: [^\n]*", "", self.board))
        self.commit(self.dev, "One after the other")
        self.assertIn("`git switch --no-track -c m1-one dev`", self.advice())
        self.git(self.dev, "switch", "-q", "-c", "m1-one")
        self.assertEqual(self.advice(), "")


class BuiltElsewhere(PlanOnDev):
    """Git opens a branch in one folder only: the project's own folder does not begin a module again that has its worktree."""

    def alone(self, *plan):
        """M1 can be built beside nothing at the moment, and is built in its worktree."""
        text = re.sub(r"(### \[ \] M[23] .*depends: )none", r"\1M1", self.board)
        for module in plan:
            text = re.sub(rf"(### \[ \] {module} .*depends: )M1 \| owns: .*", r"\1none", text)
        self.write(self.dev, "overlord/docs/roadmap.md", text)
        self.commit(self.dev, "Plan")
        self.place = self.branch("M1")

    def here(self):
        """What resume says in the project's own folder. status says the same."""
        r, seen = self.ok("resume", self.dev), self.ok("status", self.dev)
        self.assertEqual([(one["next_action"], one.get("branch", ""), one.get("built_in")) for one in (r, seen)], [(r["next_action"], r.get("branch", ""), r.get("built_in"))] * 2)
        return r

    def test_the_folder_of_the_project_says_where_it_is_built(self):
        self.alone()
        r = self.here()
        self.assertEqual((r["item"], Path(r["built_in"]), r.get("branch"), r.get("step_brief"), r.get("assigned")), ("M1", self.place, None, None, None))
        self.assertTrue(r["next_action"].startswith("M1 is being built in ../M1: go on with it there, not here. Plan module M4 ahead: "), r["next_action"])
        self.git(self.dev, "switch", "-q", "main")
        self.assertIn("`git switch dev`", self.here()["branch"])
        r = self.ok("resume", self.place)
        self.assertEqual((r["item"], r.get("built_in"), r.get("branch")), ("M1.1.1", None, None))

    def test_what_could_be_built_beside_it_is_planned_here(self):
        self.alone("M2", "M3")
        r = self.here()
        self.assertIn("Plan M2 and M3 here, each with files of its own under `owns:`", r["next_action"])
        self.assertEqual(r["step_file"], "overlord/3_development_loop/1_finalize_module_plan/skills.md")
        self.write(self.dev, "overlord/docs/roadmap.md", self.board)
        self.commit(self.dev, "Planned")
        self.assertIn("M2 and M3 can begin beside it: `work.py parallel`", self.here()["next_action"])
        self.start("M2")
        said = self.here()["next_action"]
        self.assertIn(". M3 can begin beside it", said)
        self.start("M3")
        self.assertIn("not here. Plan module M4 ahead: ", self.here()["next_action"])

    def test_without_its_worktree_the_usual_rule_holds(self):
        for by_hand in (False, True):
            with self.subTest(by_hand=by_hand):
                self.doCleanups()
                self.setUp()
                self.alone()
                self.write(self.place, "src/one/it.py", "x = 1\n")
                self.commit(self.place, "Begun")
                shutil.rmtree(self.place) if by_hand else self.git(self.dev, "worktree", "remove", str(self.place))
                r = self.here()
                self.assertEqual((r["item"], r.get("built_in")), ("M1.1.1", None))
                self.assertIn("Write a failing test for M1.1.1", r["next_action"])
                self.follow(r["branch"])
                self.assertEqual(self.git(self.dev, "branch", "--show-current"), "m1-one\n")

    def test_without_parallel_modules_git_refuses_the_branch_as_well(self):
        self.write(self.dev, "overlord/_config/branches.json", "{}")
        self.alone("M2")
        self.assertIn("Nothing is left to do here until it is merged into dev.", self.here()["next_action"])
        self.git(self.dev, "worktree", "remove", str(self.place))
        self.follow(self.here()["branch"])
        self.assertEqual(self.git(self.dev, "branch", "--show-current"), "m1-one\n")


for _name in [n for n in vars(PlanOnDev) if n.startswith("test_")]:
    setattr(BuiltElsewhere, _name, None)


class OneAfterTheOther(Worktrees):
    """Modules that own nothing of their own: as it always was."""
    board = re.sub(r" \| owns: [^\n]*", "", BOARD)

    def test_nothing_changes(self):
        root = self.branch("M1")
        self.assertEqual(self.ok("resume", root)["item"], "M1.1.1")
        self.build("M1")
        r = self.finish("M1")
        self.assertEqual((r["tag"], r["version"], r["step"]), ("v0.1.0-1", "0.1.0-1", "3.4"))
        self.assertEqual(r["merge"], "Commit the signoff first. Then ask the user, and open a pull request for m1-one into dev.")
        r = self.ok("resume", root)
        self.assertEqual(r["item"], "M2.1.1")
        self.assertIn("M2 gets its own branch", r["branch"])
        self.assertIn("This branch fits no open module: M1 is signed off.", r["next_action"])
        self.bring("M1")
        self.sound("0.1.0-1")
        root = self.branch("M2")
        self.build("M2")
        r = self.finish("M2")
        self.assertEqual((r["tag"], r["version"]), ("v0.1.0-2", "0.1.0-2"))
        self.assertEqual(self.merge("M2")["merged"], "")
        self.sound("0.1.0-2")


if __name__ == "__main__":
    unittest.main()
