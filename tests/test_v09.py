"""Finer steps of v0.9: the design in parts, the bug hunt, and tests and code by different models."""
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import roadmap  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
from project_files import code_state, source_tree  # noqa: E402
from test_v03 import FAIL, PASS  # noqa: E402
from test_v06 import Loop  # noqa: E402

PLAN = """# Roadmap

Version: 0.0.0.0

### [ ] M1 Core | depends: none
- [ ] M1.1 F Sum
  - [ ] M1.1.1 T Adds | test: a.py
  - [ ] M1.1.2 T Subtracts | test: b.py
"""


def red(item, path):
    return {"item": item, "id": item, "passed": False, "exit_code": 1, "error": None, "files": {path: "h"}, "kind": "behavior"}


class Fixing(Loop):
    def add(self, lines):
        board = self.docs / "roadmap.md"
        text = board.read_text(encoding="utf-8")
        head, mark, tail = text.partition("\n## Backlog")
        board.write_text(head.rstrip("\n") + "\n" + lines + mark + tail, encoding="utf-8")

    def build(self, task, feature):
        self.write("check_x.py", FAIL)
        self.check(task)
        self.write("check_x.py", PASS)
        for item in (task, feature):
            self.check(item)
            self.assertNotIn("error", self.gate(item))


class Hunt(Fixing):
    def features(self):
        self.green()
        for item in ("M1.1.1", "M1.1"):
            self.check(item)
            result = self.gate(item)
            self.assertNotIn("error", result)
        return result

    def test_it_comes_before_the_module_is_tested(self):
        self.assertIn("Open: M1.1", self.hunt("passed")["error"])
        r = self.features()
        self.assertEqual((r["step"], r["assigned"]["key"]), ("3.6", "3.6-hunt"))
        given = self.hunt()["reviewer"]
        self.assertTrue((self.root / given["read"]).is_file())
        self.assertIn("/quality/", given["read"])
        r = self.hunt("passed", "No bugs found.")
        self.assertEqual(r["assigned"]["key"], "3.6-docs")
        self.assertEqual(self.document()["assigned"]["key"], "3.6-test")
        self.assertIn("quality check, passed", self.log("reviews/M1.md"))
        self.check("M1")
        r = self.gate("M1")
        self.assertEqual((r.get("error"), r["assigned"]["key"]), (None, "3.6-review"))

    def test_found_bugs_become_tasks_and_another_hunt(self):
        self.features()
        r = self.hunt("failed", "main.py:1 is wrong")
        self.assertEqual((r["step"], r["assigned"]["key"]), ("3.3", "3-plan"))
        self.assertIn("reviews/M1.md", r["next_action"])
        self.add("- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n")
        self.assertEqual(work.work("resume", path=self.info)["assigned"]["key"], "3.4-test")
        self.build("M1.2.1", "M1.2")
        self.assertEqual(work.work("resume", path=self.info)["assigned"]["key"], "3.6-hunt")
        self.assertEqual(self.hunt("passed")["assigned"]["key"], "3.6-docs")

    def test_wrong_findings_need_no_task(self):
        self.features()
        self.hunt("failed", "x")
        self.assertEqual(self.hunt("passed", "It was the test.")["assigned"]["key"], "3.6-docs")

    def test_a_task_in_a_finished_feature_reopens_it(self):
        self.features()
        self.hunt("failed", "x")
        self.add("  - [ ] M1.1.2 T Zero | test: check_x.py\n")
        self.assertIn("gate --id M1 --reopen", work.work("resume", path=self.info)["next_action"])
        self.assertIn("finished", self.gate("M1.1.2")["error"])
        self.assertNotIn("error", self.gate("M1", reopen=True))
        self.build("M1.1.2", "M1.1")
        self.assertEqual(work.work("resume", path=self.info)["assigned"]["key"], "3.6-hunt")

    def test_a_fix_after_signoff_can_be_hunted(self):
        self.gated()
        self.review("passed")
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))
        self.add("- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n")
        self.build("M1.2.1", "M1.2")
        self.assertIn("M1.2", self.hunt()["reviewer"]["only"])
        r = self.hunt("passed")
        self.assertEqual((r.get("error"), r["step"]), (None, "4.1"))
        r = self.hunt("failed", "Not for zero.")
        self.assertEqual((r["step"], r["assigned"]["key"]), ("3.3", "3-plan"))
        self.add("- [ ] M1.3 F Fix: zero again\n  - [ ] M1.3.1 T Zero | test: check_x.py\n")
        self.build("M1.3.1", "M1.3")
        self.assertEqual(work.work("resume", path=self.info)["assigned"]["key"], "3.6-hunt")
        self.assertEqual(self.hunt("passed")["step"], "4.1")

    def test_a_task_that_is_done_after_the_gate_reopens_its_feature(self):
        self.features()
        rm = work._roadmap(self.info)[1]
        checks = work._checks(self.info)
        self.assertFalse(roadmap.grown(rm, roadmap._log(checks), rm.items["M1.1"]))
        checks.append({**checks[-1], "id": "late"})
        rm.items["M1.1.1"].fields["green"] = "late"
        self.assertIn("--reopen", roadmap.position(rm, checks)[2])
        self.assertIsNone(roadmap.gate(rm, "M1", checks, today="2026-12-16", reopen=True))
        self.assertFalse(rm.items["M1.1"].done)

    def test_a_bug_of_another_module_is_fixed_there(self):
        self.features()
        self.add("### [ ] M2 Other | depends: M1\n")
        self.hunt("failed", "x")
        self.add("- [ ] M2.1 F Fix\n  - [ ] M2.1.1 T Zero | test: check_x.py\n")
        self.assertEqual(work.work("resume", path=self.info)["assigned"]["key"], "3.6-hunt")

    def test_only_in_the_development_loop(self):
        workspace.set_cursor(self.info, "2.6", "overlord/2_architecture_and_planning/6_roadmap/skills.md", "Go.")
        for action in ("module_ui", "document", "hunt", "review"):
            with self.subTest(action):
                r = work.work(action, path=self.info, item="M1", outcome="skipped", markdown="x", approved=True)
                self.assertIn("Stage 3", r["error"])
                self.assertEqual(r["step"], "2.6")

    def test_only_the_user_skips_it(self):
        self.features()
        self.assertIn("only the user", self.hunt("skipped", "")["error"])
        self.assertEqual(self.hunt("skipped", "", approved=True)["assigned"]["key"], "3.6-docs")
        self.assertIn("hunted: skipped", self.roadmap())

    def test_a_module_reviewed_before_is_not_hunted_again(self):
        rm = roadmap.Roadmap.parse(PLAN.replace("depends: none", "depends: none | gate: x | inspected: 2026-12-01").replace("[ ]", "[x]"))
        self.assertEqual(roadmap.position(rm, [])[0], "3.7")


class BeforePushing(Fixing):
    def test_code_changed_after_the_hunt_is_hunted_too(self):
        self.repository()
        self.gated()
        self.assertEqual(self.review("passed")["step"], "3.7")
        self.write("extra.py", "print('new')\n")  # nobody added it to git yet
        r = work.work("resume", path=self.info)
        self.assertIn("after the quality check", self.gate("M1", signoff=True, approved=True)["error"])
        given = self.hunt()["reviewer"]
        self.assertIn("only", given)
        shown = self.asked(*given["changes"].split()[1:])
        self.assertIn("extra.py", shown)
        self.assertNotIn("check_x.py", shown)
        self.assertEqual(self.hunt("passed")["step"], "3.7", r)
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))

    def test_a_failed_second_hunt_stops_the_signoff(self):
        self.repository()
        self.gated()
        self.review("passed")
        self.write("extra.py", "1/0\n")
        self.assertEqual(self.hunt("failed", "extra.py:1")["step"], "3.3")
        self.assertIn("not gated", self.gate("M1", signoff=True, approved=True)["error"])
        self.add("- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n")
        self.build("M1.2.1", "M1.2")
        self.assertEqual(self.hunt("passed")["assigned"]["key"], "3.6-docs")
        self.document()
        self.check("M1")
        self.assertNotIn("error", self.gate("M1"))
        self.assertEqual(self.review("passed")["step"], "3.7")
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))

    def test_the_hunter_gets_files_that_are_not_in_git_yet(self):
        self.repository()
        self.green()
        self.assertIn("committed", self.gate("M1.1.1", commit=True))
        self.write("late.py", "print(1)\n")
        shown = subprocess.run(self.hunt()["reviewer"]["changes"].replace('"', ""), cwd=self.root, capture_output=True, text=True, shell=os.name == "nt") \
            if os.name == "nt" else subprocess.run(self.hunt()["reviewer"]["changes"], cwd=self.root, capture_output=True, text=True, shell=True)
        self.assertIn("late.py", shown.stdout)
        self.assertNotIn("roadmap.md", shown.stdout)
        self.assertIn("late.py", self.review()["reviewer"]["not_in_git_yet"])

    def test_what_is_not_the_code_of_this_project_does_not_count(self):
        self.repository()
        for state in (code_state, source_tree):
            with self.subTest(state.__name__):
                before = state(self.root)
                self.assertTrue(before)
                self.write(".claude/settings.local.json", "{}")
                self.write("README.md", "# x\n")
                self.assertEqual(state(self.root), before)
                inner = self.root / "part"
                self.write("part/a.py", f"a{state}\n")
                part = state(inner)
                self.write("other.py", f"b{state}\n")
                self.assertEqual(state(inner), part)
                self.assertNotEqual(state(self.root), before)

    def test_the_state_is_the_same_before_and_after_a_commit(self):
        self.repository()
        self.write("a b.py", "1\n")
        (self.root / "main.py").unlink(missing_ok=True)
        before = code_state(self.root)
        self.git("add", "-A")
        self.assertEqual(code_state(self.root), before)
        self.git("commit", "-qm", "x")
        self.assertEqual(code_state(self.root), before)

    def test_a_file_that_git_cannot_take_hides_no_other(self):
        self.repository()
        subprocess.run(["git", "init", "-q", "nested"], cwd=self.root, check=True)  # without a commit git add fails
        before = code_state(self.root), source_tree(self.root)
        self.assertTrue(all(before))
        self.write("n.py", "1\n")
        for old, new in zip(before, (code_state(self.root), source_tree(self.root))):
            self.assertNotIn(new, (old, ""))

    def test_line_ends_and_settings_of_git_change_nothing(self):
        self.repository()
        (self.root / "w.py").write_bytes(b"a\r\nb\r\n")
        states = set()
        for setting in ("false", "true", "input"):
            self.git("config", "core.autocrlf", setting)
            states.add(code_state(self.root))
            self.git("add", "-A")
            states.add(code_state(self.root))
        (self.root / "w.py").write_bytes(b"a\nb\n")
        self.assertEqual({*states, code_state(self.root)}, {code_state(self.root)})

    def test_a_folder_that_its_repository_ignores_does_not_loop(self):
        self.write(".gitignore", "*\n")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.gated()
        self.assertEqual(self.review("passed")["step"], "3.7")
        self.assertRegex(self.roadmap(), r"hunted: \d{4}-\d\d-\d\d( \||\n)")

    def test_open_changes_in_a_submodule_count(self):
        other = self.root / "other"
        other.mkdir()
        run = lambda *args, cwd: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "protocol.file.allow=always", *args],  # noqa: E731
                                                cwd=cwd, check=True, capture_output=True)
        (other / "a.py").write_text("1\n", encoding="utf-8")
        run("init", "-q", cwd=other)
        run("add", ".", cwd=other)
        run("commit", "-qm", "x", cwd=other)
        self.write(".gitignore", "other/\n")
        self.repository()
        run("submodule", "add", "-q", "./other", "sub", cwd=self.root)
        run("commit", "-qm", "sub", cwd=self.root)
        self.assertNotIn("also", self.hunt()["reviewer"])
        states = [code_state(self.root)]
        for name, text in (("a.py", "2\n"), ("new.py", "3\n")):
            (self.root / "sub" / name).write_text(text, encoding="utf-8")
            states.append(code_state(self.root))
        self.assertEqual(len(set(states)), 3)
        self.assertIn("git -C sub diff HEAD", self.hunt()["reviewer"]["also"][0])
        (self.root / "sub" / "a.py").write_text("1\n", encoding="utf-8")
        (self.root / "sub" / "new.py").unlink()
        self.assertEqual(code_state(self.root), states[0])

    def test_the_state_is_only_read(self):
        self.repository()
        inside = lambda: sorted((str(f), f.stat().st_mtime_ns) for f in (self.root / ".git").rglob("*") if f.is_file())
        self.write("n.py", "1\n")
        before = inside()
        self.assertTrue(code_state(self.root))
        self.assertEqual(inside(), before)

    def test_without_git_nothing_is_compared(self):
        self.assertEqual((code_state(self.root), source_tree(self.root)), ("", ""))
        self.repository()
        self.write(".gitignore", "inner/\n")
        self.write("inner/a.py", "1\n")
        self.assertEqual(code_state(self.root / "inner"), "")

    def test_records_and_pages_are_no_code(self):
        self.repository()
        self.gated()
        self.review("passed")
        staged = self.asked("status", "--porcelain")
        self.write("README.md", "# New words\n")
        self.write("overlord/docs/session-notes.md", "x\n")
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))
        self.assertNotIn("A  ", staged + self.asked("status", "--porcelain"))  # the index is as it was


class Branches(Fixing):
    def on(self, name):
        self.git("switch", "-q", "-C", name)
        return self.advice()

    def advice(self):
        return work.work("resume", path=self.info).get("branch", "")

    def follow(self, advice):
        for command in advice.split("`")[1::2]:
            self.git(*command.split()[1:])

    def test_each_module_has_its_own(self):
        self.repository()
        self.git("branch", "-M", "main")
        advice = self.advice()
        self.assertIn("git branch dev main", advice)
        self.follow(advice)
        self.assertEqual((self.asked("branch", "--show-current").strip(), self.advice()), ("m1-core", ""))
        for wrong in ("main", "dev", "m27-old", "m10-x"):
            with self.subTest(wrong):
                self.assertIn("git switch --no-track -C m1-core dev`", self.on(wrong))
        for right in ("M1", "m1-anything", "my-branch", "milestone-work"):
            with self.subTest(right):
                self.assertEqual(self.on(right), "")
        self.git("switch", "-q", "--detach")
        self.assertIn("You are on no branch", self.advice())

    def test_other_names_and_no_commit(self):
        self.git("init", "-q", "-b", "master")
        self.assertEqual(self.advice(), "")
        self.repository()
        self.git("branch", "develop")
        self.assertIn("git switch --no-track -c m1-core develop`", self.advice())
        self.assertIn("develop", self.on("develop"))

    def test_finished_work_goes_into_dev_and_milestones_into_main(self):
        self.write("overlord/docs/roadmap.md", self.roadmap().replace("### [ ] M1", "## Milestone A Start\n\n### [ ] M1")
                   .replace("## Backlog", "## Milestone B More\n\n### [ ] M2 More | depends: M1\n- [ ] M2.1 F Sum\n  - [ ] M2.1.1 T Sum | test: check_x.py\n## Backlog"))
        self.repository()
        self.git("branch", "-M", "main")
        self.git("branch", "dev")
        self.on("m1-core")
        self.gated()
        self.review("passed")
        r = self.gate("M1", signoff=True, approved=True)
        self.assertEqual((r["version"], r["merge"]), ("0.1.0-1", "Commit the signoff first. Then ask the user, and open a pull request for m1-core into dev. "
                                                     "dev goes into main after the tidying up (3.8)."))
        self.assertIn("-c m1-tidy dev`", self.on("dev"))
        work.work("tidy", path=self.info, item="M1")
        self.assertTrue(work.work("check", path=self.info, item="M1")["passed"])
        r = work.work("tidy", path=self.info, item="M1", outcome="passed", markdown="Nothing was worth it.")
        self.assertEqual((r.get("error"), r["merge"]), (None, "Commit the tidying up first. Then ask the user, and open a pull request for dev into main, as the milestone is complete."))
        self.assertIn("-c m2-more dev`", self.advice())
        self.git("branch", "m2-more")
        self.assertIn("git switch --no-track -C m2-more dev`", self.advice())  # nothing in it that dev has not
        self.add("")
        board = self.docs / "roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("\n## Milestone B", "\n- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n## Milestone B"), encoding="utf-8")
        self.assertIn("-c m1-fix dev`", self.on("dev"))

    def test_commits_without_a_branch_are_kept(self):
        self.repository()
        self.git("branch", "-M", "main")
        self.git("branch", "dev")
        self.git("branch", "m1-core")
        self.git("switch", "-q", "--detach")
        self.write("n.py", "1\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        self.assertIn("`git switch -c m1-core-2`", self.advice())

    def test_a_branch_on_the_server_is_used(self):
        self.repository()
        self.git("branch", "-M", "main")
        self.git("branch", "dev")
        self.on("m1-core")
        self.write("n.py", "1\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        self.git("update-ref", "refs/remotes/origin/m1-core", "HEAD")
        self.git("switch", "-q", "dev")
        self.git("branch", "-D", "m1-core")
        self.assertIn("`git switch m1-core`", self.advice())
        self.git("branch", "m1-core", "dev")  # older here than on the server
        self.assertIn("`git switch m1-core` and then `git pull`", self.advice())

    def test_dev_goes_into_main_only_between_milestones_or_at_the_end(self):
        self.repository()
        self.git("branch", "-M", "main")
        self.on("dev")
        self.write("n.py", "1\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        text = "# R\n\nVersion: 0.1.0.0\n\n## Milestone A Old\n### [x] M1 A | depends: none | gate: x | signoff: 2026-12-01 | version: 0.1.0.0\n"
        more = roadmap.Roadmap.parse(text + "## Milestone B New\n### [ ] M2 B | depends: M1\n")
        self.assertIn("dev into main", work._open_merge(self.root, more))
        self.assertEqual(work._open_merge(self.root, roadmap.Roadmap.parse(text)), "")
        self.assertIn("dev into main", work._open_merge(self.root, roadmap.Roadmap.parse(text), finished=True))

    def test_the_status_names_what_is_still_due(self):
        self.repository()
        self.git("branch", "-M", "main")
        self.git("branch", "dev")
        status = lambda: work.work("status", path=self.info)  # noqa: E731
        self.assertIn("-c m1-core dev`", status()["branch"])
        self.on("m1-core")
        self.gated()
        self.review("passed")
        self.assertNotIn("merge", status())
        self.gate("M1", signoff=True, approved=True)
        self.git("add", "-A")
        self.git("commit", "-qm", "M1")
        self.assertEqual(status()["merge"], "m1-core into dev")
        board = (self.docs / "roadmap.md").read_text(encoding="utf-8")
        self.add("- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n")
        self.assertNotIn("merge", status())
        (self.docs / "roadmap.md").write_text(board, encoding="utf-8")
        self.git("branch", "-f", "dev", "m1-core")
        self.assertNotIn("merge", status())

    def test_the_last_module_waits_for_the_handoff(self):
        self.repository()
        self.on("m1-core")
        self.gated()
        self.review("passed")
        self.assertNotIn("milestone", self.gate("M1", signoff=True, approved=True)["merge"])
        self.assertIn("as the milestone is complete", work._merges(self.root, None, "handoff")["merge"])

    def test_the_user_may_leave_merges_into_dev_to_the_agent_but_never_those_into_main(self):
        self.repository()
        self.git("branch", "-M", "main")
        self.git("branch", "dev")
        self.on("m1-core")
        complete = roadmap.Roadmap.parse("# R\n\nVersion: 0.1.0.0\n\n## Milestone A Old\n### [x] M1 A | depends: none | gate: x | signoff: 2026-12-01 | version: 0.1.0.0\n"
                                         "## Milestone B New\n### [ ] M2 B | depends: M1\n")
        asked = "Commit the signoff first. Then ask the user, and open a pull request for m1-core into dev, and after that merge for dev into main, as the milestone is complete."
        for text in ('{"merge_into_dev": "user"}', '{"merge_into_dev": true}', '{"merge_into_main": "auto"}', "[]", "{", None):
            file = self.root / "overlord/_config/branches.json"
            file.write_text(text, encoding="utf-8") if text else file.unlink()
            self.assertEqual(work._merges(self.root, complete, complete=True)["merge"], asked, text)
        self.write("overlord/_config/branches.json", '{"merge_into_dev": "auto", "merge_into_main": "auto"}')
        merge = work._merges(self.root, complete, complete=True)["merge"]
        self.assertIn("open a pull request for m1-core into dev and merge it without asking", merge)
        self.assertIn("Then ask the user, and open a pull request for dev into main, as the milestone is complete. Merging into main always needs the user.", merge)
        self.on("dev")
        self.assertEqual(work._merges(self.root, complete, complete=True)["merge"],
                         "Commit the signoff first. Then ask the user, and open a pull request for dev into main, as the milestone is complete.")
        for text, asks in (('{"copilot_review": true}', True), ('{"copilot_review": "no"}', False), ('{"copilot_review": false}', False)):
            self.write("overlord/_config/branches.json", text)
            self.assertEqual("Ask Copilot for a review" in work._merges(self.root, complete, complete=True)["merge"], asks, text)
        self.write("overlord/_config/branches.json", '{"merge_into_dev": "auto"}')
        self.on("m1-tidy")
        self.assertNotIn("ask the user", work._merges(self.root, roadmap.Roadmap.parse("# R\n\nVersion: 0.1.1.0\n\n### [ ] M1 A | depends: none\n"))["merge"])

    def test_without_git_nothing_is_said(self):
        self.gated()
        self.review("passed")
        self.assertNotIn("merge", self.gate("M1", signoff=True, approved=True))
        self.assertNotIn("branch", work.work("resume", path=self.info))


class Tidy(Fixing):
    def tidy(self, outcome=None, text="Less.", **more):
        return work.work("tidy", path=self.info, item="M1", outcome=outcome, markdown=text if outcome else "", **more)

    def complete(self, last=True):
        """The end of a milestone. After the last one Stage 4 runs the whole suite, otherwise the tidying up."""
        board = self.roadmap().replace("### [ ] M1", "## Milestone A Start\n\n### [ ] M1")
        self.write("overlord/docs/roadmap.md", board if last else board.replace("## Backlog", "## Milestone B More\n\n### [ ] M2 More | depends: M1\n\n## Backlog"))
        self.gated()
        self.review("passed")
        return self.gate("M1", signoff=True, approved=True)

    def test_it_comes_after_a_milestone(self):
        self.repository()
        r = self.complete()
        self.assertEqual((r["step"], r["assigned"]["key"], r["version"]), ("3.8", "3-tidy", "0.1.0-1"))
        self.assertIn("Begin with tidy", self.tidy("passed")["error"])
        given = self.tidy()["tidy"]
        self.assertTrue((self.root / given["read"]).is_file() and given["lean"])
        self.assertEqual(self.tidy("passed", "Nothing is worth it.")["step"], "4.1")
        self.assertRegex(self.info.read_text(encoding="utf-8"), r"- \[x\] \[Stage 3")
        with self.assertRaisesRegex(roadmap.GateError, "nothing to tidy up"):
            roadmap.tidy(work._roadmap(self.info)[1], "M1", "passed", today="2026-12-16")
        self.assertIn("Nothing is worth it.", self.log("reviews/M1.md"))

    def test_a_change_needs_a_hunt_and_the_end_of_a_milestone_the_suite(self):
        self.repository()
        self.complete(last=False)
        self.tidy()
        self.write("main.py", "print(2)\n")
        self.assertIn("quality check of the changes", self.tidy("passed")["error"])
        given = self.hunt()["reviewer"]
        self.assertIn("behave as before", given["only"])
        shown = self.asked(*given["changes"].split()[1:])
        self.assertIn("main.py", shown)
        self.assertNotIn("check_ok.py", shown)
        self.assertEqual(self.hunt("passed")["step"], "3.8")
        self.assertIn("no module ran the whole suite. Run it once", self.tidy("passed")["error"])
        self.assertNotIn("error", self.check("M1"))
        r = self.tidy("passed")
        self.assertEqual((r.get("error"), r["step"]), (None, "3.1"))

    def test_without_git_it_needs_the_suite_too(self):
        self.complete(last=False)
        self.tidy()
        self.write("main.py", "print(2)\n")
        self.assertIn("whole suite", self.tidy("passed")["error"])
        self.check("M1")
        self.assertNotIn("error", self.tidy("passed"))

    def test_without_git_and_without_a_change(self):
        self.complete()
        self.tidy()
        self.assertNotIn("error", self.tidy("passed", "Nothing."))

    def test_an_older_check_or_one_without_the_changed_file_proves_nothing(self):
        self.write("far.py", "print(1)\n")
        self.repository()
        self.complete(last=False)
        self.tidy()
        self.write("far.py", "raise SystemExit('broken')\n")  # the check of M1 never had it
        self.hunt("passed")
        self.assertIn("whole suite", self.tidy("passed")["error"])
        self.check("M1")
        self.assertIn("far.py", self.tidy("passed")["error"])

    def test_after_a_failed_hunt_the_change_is_undone(self):
        self.repository()
        self.complete()
        self.tidy()
        before = (self.root / "main.py").read_text(encoding="utf-8")
        self.write("main.py", "print(3)\n")
        self.assertEqual(self.hunt("failed", "It prints 3.")["step"], "3.8")
        self.write("main.py", before)
        r = self.tidy("passed", "Undone.")
        self.assertEqual((r.get("error"), r["step"]), (None, "4.1"))

    def test_only_the_user_skips_it(self):
        self.complete()
        self.assertIn("only the user", self.tidy("skipped")["error"])
        self.assertEqual(self.tidy("skipped", "", approved=True)["step"], "4.1")

    def test_counting_an_old_project_anew_asks_for_nothing(self):
        rm = roadmap.Roadmap.parse("# R\n\nVersion: 0.0.0.0\n\n## Milestone A Old\n### [x] M1 A | depends: none | gate: x | signoff: 2026-12-01\n")
        rm.count_module(rm.items["M1"])
        self.assertEqual((rm.version, rm.items["M1"].fields.get("tidy")), ("0.1.0-1", None))

    def test_older_milestones_are_left_alone_and_an_existing_project_can_begin_with_it(self):
        board = ("# Roadmap\n\nVersion: 1.4.2.0\n\n## Milestone A Old\n### [x] M1 Old | depends: none | gate: baseline | signoff: baseline{}\n"
                 "## Milestone B New\n### [ ] M2 New | depends: M1\n- [ ] M2.1 F Sum\n  - [ ] M2.1.1 T Sum | test: check_x.py\n## Backlog\n")
        self.write("overlord/docs/roadmap.md", board.format(""))
        self.assertEqual(roadmap.position(work._roadmap(self.info)[1], [])[1], "M2.1.1")
        self.write("overlord/docs/roadmap.md", board.format(" | tidy: due"))
        self.assertEqual(roadmap.position(work._roadmap(self.info)[1], [])[:2], ("3.8", "M1"))
        self.assertEqual(self.tidy()["tidy"]["changes"], "The whole project.")
        self.assertEqual(self.tidy("skipped", "", approved=True)["item"], "M2.1.1")


class Lean(Fixing):
    def test_it_names_what_is_often_too_much(self):
        same = "".join(f"    value_{n} = compute(value, {n})\n" for n in range(12))
        self.write("pack/pyproject.toml", "[project]\nname='pack'\n")
        self.write("pack/pack/a.py", "def used(value):\n" + same + "    return value\n\n\ndef forgotten(value):\n    return value\n")
        self.write("pack/pack/b.py", "from pack.a import used\n\n\ndef other(value):\n" + same + "    return used(value)\n\n\nprint(other(1))\n")
        self.write("pack/pack/long.py", "".join(f"x{n} = {n}\n" for n in range(900)))
        self.write("pack/tests/test_a.py", "def test_nobody_calls():\n    pass\n")
        hints = "\n".join(work._lean(self.root, ""))
        for part in ("a.py: no use of forgotten found", "long.py: 900 lines", "have the same 10 lines"):
            self.assertIn(part, hints)
        for part in ("use of used", "use of other", "test_nobody"):
            self.assertNotIn(part, hints)

    def test_a_few_files_beside_their_tests_are_a_project(self):
        for name in ("main.py", "check_ok.py", "check_x.py"):
            (self.root / name).unlink()
        for name in ("price", "order", "receipt"):
            self.write(f"{name}.py", f"def {name}():\n    pass\n")
            self.write(f"tests/test_{name}.py", "def test_it():\n    pass\n")
        self.write("tests/test_all.py", "def test_it():\n    pass\n")
        component, = work.codemap.scan(self.root, "shop")
        self.assertEqual([f.name for f in component.files], ["order.py", "price.py", "receipt.py"])

    def test_a_use_outside_the_code_counts(self):
        self.write("pack/pyproject.toml", "[project]\nname='pack'\n[project.scripts]\nrun='pack.a:entry'\n")
        self.write("pack/pack/a.py", "def entry():\n    globals()['handle_' + 'x']()\n\n\ndef handle_x():\n    pass\n\n\n@route('/')\ndef home():\n    pass\n\n\n"
                                     "def money(n):\n    return n\n\n\ndef lost():\n    pass\n")
        self.write("pack/a.html", "{{ 3 | money }}\n")
        hints = [h for h in work._lean(self.root, "") if "a.py" in h]
        self.assertEqual(hints, ["pack/pack/a.py: no use of lost found"])

    def test_many_equal_lines_take_no_time(self):
        self.write("pack/pyproject.toml", "[project]\nname='pack'\n")
        self.write("pack/pack/table.py", "T = [\n" + "    0.0, 0.0, 0.0,\n" * 20000 + "]\n")
        started = time.time()
        self.assertTrue(work._lean(self.root, ""))
        self.assertLess(time.time() - started, 5)

    def test_many_unused_names_take_no_time(self):
        self.write("pack/pyproject.toml", "[project]\nname='pack'\n")
        self.write("pack/pack/many.py", "".join(f"def name{n}():\n    pass\n\n\n" for n in range(5000)))
        started = time.time()
        self.assertTrue(work._lean(self.root, ""))
        self.assertLess(time.time() - started, 5)

    def test_names_with_other_signs(self):
        self.write("pack/pyproject.toml", "[project]\nname='pack'\n")
        self.write("pack/pack/größe.py", "def alt():\n    pass\n")
        self.repository()
        self.write("pack/pack/größe.py", "def neu():\n    pass\n")
        self.assertIn("neu", " ".join(work._lean(self.root, "HEAD")))

    def test_only_the_files_of_the_module(self):
        self.write("pack/pyproject.toml", "[project]\nname='pack'\n")
        self.write("pack/pack/old.py", "def forgotten():\n    pass\n")
        self.repository()
        self.write("pack/pack/new.py", "def lost():\n    pass\n")
        hints = "\n".join(work._lean(self.root, "HEAD"))
        self.assertIn("lost", hints)
        self.assertNotIn("forgotten", hints)

    def test_one_implementation(self):
        self.write("Cargo.toml", "[package]\nname = 'one'\nversion = '0.1.0'\n")
        self.write("src/lib.rs", "pub trait Store { fn get(&self); }\npub struct Disk;\nimpl Store for Disk { fn get(&self) {} }\npub fn open(d: Disk) { d.get() }\n")
        self.assertIn("trait Store has one implementation, Disk", "\n".join(work._lean(self.root, "")))

    def test_the_hunter_gets_it_and_the_reviewer_the_missing_decision(self):
        self.write("pack/pyproject.toml", "[project]\nname='pack'\n")
        self.write("pack/pack/new.py", "def lost():\n    pass\n")
        self.assertIn("lost", " ".join(self.hunt()["reviewer"]["lean"]))
        self.assertIn("## Patterns", self.review()["reviewer"]["without_patterns"])
        self.write("overlord/docs/modules/M1.md", "# M1\n\n## Patterns\n\nNone\n")
        self.assertNotIn("without_patterns", self.review()["reviewer"])


class Guides(unittest.TestCase):
    def test_no_step_needs_a_skill_of_one_harness(self):
        repo = Path(__file__).resolve().parents[1]
        self.assertFalse((repo / ".opencode" / "skills").exists())
        for file in (repo / "overlord").rglob("*.md"):
            self.assertNotRegex(file.read_text(encoding="utf-8"), r"(?i)\bload `[a-z-]+`|when available|skill is unavailable", file)


class Documentation(Loop):
    def test_it_names_pages_of_the_project(self):
        self.green()
        for item in ("M1.1.1", "M1.1"):
            self.check(item)
            self.gate(item)
        self.hunt("passed")
        do = lambda **more: work.work("document", path=self.info, item="M1", **more)
        self.assertIn("--file", do()["error"])
        self.assertIn("reason", do(outcome="skipped")["error"])
        for wrong in ("no.md", "overlord/agent.md", "../x.md"):
            with self.subTest(wrong):
                self.assertIn("not a page", do(files=[wrong])["error"])
        self.write("README.md", "# Sum\n")
        self.assertEqual(do(files=["README.md"])["assigned"]["key"], "3.6-test")
        self.assertIn("- README.md", self.log("reviews/M1.md"))


class ModuleInterface(Loop):
    def setUp(self):
        super().setUp()
        self.write("overlord/docs/design-record.md", "# Design Record\n\nInterface: visual\n")
        self.write("overlord/docs/roadmap.md", "# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 Core | depends: none\n- [ ] M1.1 F Sum\n")

    def do(self, action, **more):
        return work.work(action, path=self.info, item="M1", **more)

    def test_between_features_and_tasks(self):
        rm = work._roadmap(self.info)[1]
        self.assertEqual(roadmap.position(rm, [])[0], "3.2")
        self.assertIn("User experience and User interface", self.do("module_ui")["error"])
        self.write("overlord/docs/modules/M1.md", "# M1\n\n## User experience\n\n## User interface\n\nA field.\n")
        self.assertIn("sections User experience (##)", self.do("module_ui")["error"])
        self.write("overlord/docs/modules/M1.md", "# M1\n\n## User experience\n\nType, see.\n\n## User interface\n\nA field.\n")
        r = self.do("module_ui")
        self.assertEqual((r.get("error"), r["assigned"]["key"]), (None, "3-plan"))
        self.assertIn("ui: planned", self.roadmap())

    def test_a_module_without_one(self):
        self.assertIn("reason", self.do("module_ui", outcome="skipped")["error"])
        self.do("module_ui", outcome="skipped", markdown="Only storage.")
        self.assertIn("ui: none", self.roadmap())

    def test_not_in_a_project_without_screens_nor_for_a_module_with_tasks(self):
        rm = work._roadmap(self.info)[1]
        rm.visual = False
        self.assertEqual(roadmap.position(rm, [])[0], "3.1")
        rm = roadmap.Roadmap.parse(PLAN)
        rm.visual = True
        self.assertEqual(roadmap.position(rm, [])[0], "3.4")


class Apart(unittest.TestCase):
    def test_all_tests_of_a_feature_come_first(self):
        rm = roadmap.Roadmap.parse(PLAN)
        first, both = [red("M1.1.1", "a.py")], [red("M1.1.1", "a.py"), red("M1.1.2", "b.py")]
        self.assertIn("least code to make M1.1.1", roadmap.position(rm, first)[2])
        rm.apart = True
        self.assertIn("failing test for M1.1.2", roadmap.position(rm, first)[2])
        self.assertIn("least code to make M1.1.1", roadmap.position(rm, both)[2])
        rm.items["M1.1.1"].done = True
        self.assertIn("least code to make M1.1.2", roadmap.position(rm, both)[2])

    def test_a_decision_comes_before_the_tests_after_it(self):
        rm = roadmap.Roadmap.parse(PLAN.replace("T Adds | test: a.py", "E Pick a library | report: docs/pick.md"))
        rm.apart = True
        self.assertEqual(roadmap.position(rm, [])[1], "M1.1.1")


class DesignInParts(Loop):
    def setUp(self):
        super().setUp()
        self.write("overlord/docs/scope-and-acceptance.md", "# Scope and Acceptance\n\n## In Scope\n\n- FR-1: Add numbers\n")
        workspace.set_cursor(self.info, "2.1", "overlord/2_architecture_and_planning/1_user_flows/skills.md", "Go.")

    def do(self, action, **options):
        return work.work(action, path=self.info, **options)

    def test_each_part_goes_to_its_model(self):
        self.do("assign", owners=["2-arch=claude-code opus high", "2.5=codex gpt-6.3-astra high", "2.6=claude-code opus high"])
        r = self.do("resume")
        self.assertEqual(r["assigned"]["key"], "2-arch")
        self.assertNotIn("save_design", r["next_action"])
        self.do("propose_stack", stack_needs=["script"])
        for said in (self.do("resume")["next_action"], self.do("status")["next_action"], self.do("save_design", markdown="Flows.", stack_needs=["script"])["error"]):
            self.assertIn("Step 2.5 belongs to another model", said)
            self.assertIn("hand over. A session may see only the models of its own provider, so not seeing that model is no reason to stay.", said)
        r = self.do("design_step", to_step="2.5", markdown="## User flows\n\nAdd.\n", stack_needs=["script"])
        self.assertEqual((r.get("error"), r["step"], r["assigned"]["key"]), (None, "2.5", "2.5"))
        self.assertIn("5_ui_and_ux", r["step_file"])
        self.assertIn("Add.", self.log("design-record.md"))
        self.assertIn("--step 2.6", self.do("resume")["next_action"])
        r = self.do("design_step", to_step="2.6")  # nothing new to save: what is there stays
        self.assertEqual((r["step"], r["assigned"]["harness"]), ("2.6", "claude-code"))
        self.assertIn("Add.", self.log("design-record.md"))
        self.assertIn("save_design", self.do("resume")["next_action"])

    def test_each_role_has_a_session_of_its_own_also_with_the_same_model(self):
        self.do("assign", owners=["preset=standard-chatgpt"])  # planner and designer are the same model there
        self.do("propose_stack", stack_needs=["script"])
        for said in (self.do("resume")["next_action"], self.do("save_design", markdown="Flows.", stack_needs=["script"])["error"]):
            self.assertIn("Step 2.5 belongs to the designer, in a session of its own", said)
            self.assertNotIn("another model", said)
            self.assertNotIn("only the models of its own provider", said)
        self.do("design_step", to_step="2.5", markdown="## User flows\n\nAdd.\n", stack_needs=["script"])
        r = self.do("handoff", sender="opencode")
        self.assertEqual((r["handed_to"], r["user_reply"]), ("opencode", "Next: 2.5 → opencode (gpt-6.3-astra, effort high). Say resume there in the session of the designer, or in a new one."))

    def test_one_model_does_it_in_one_go(self):
        self.do("propose_stack", stack_needs=["script"])
        self.assertIn("save_design", self.do("resume")["next_action"])

    def test_any_fits_whoever_does_the_design(self):
        self.do("assign", owners=["2-arch=claude-code opus high", "2.6=claude-code"])
        self.do("propose_stack", stack_needs=["script"])
        self.assertIn("save_design", self.do("resume")["next_action"])

    def test_without_an_interface_nobody_waits_for_its_design(self):
        self.do("assign", owners=["2.5=codex"])
        error = self.do("save_design", markdown="Interface: nonvisual\n\nAdd.\n", stack_needs=["script"]).get("error") or ""
        self.assertNotIn("belongs to another model", error)

    def test_refuses_steps_outside_the_design(self):
        for step in ("", "2.7", "3.1"):
            with self.subTest(step):
                self.assertIn("2.1 to 2.6", self.do("design_step", to_step=step, markdown="x")["error"])


if __name__ == "__main__":
    unittest.main()
