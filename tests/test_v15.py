"""What v0.15 adds: git leaves Overlord out of a project's commits unless the user wants it in them."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_files  # noqa: E402
import update  # noqa: E402
import work  # noqa: E402
import test_update  # noqa: E402
import test_v07  # noqa: E402
import workspace  # noqa: E402
import roadmap  # noqa: E402
import spec  # noqa: E402
from test_v14 import only  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
FAIL, PASS = "raise SystemExit(1)\n", "pass\n"
PLACES = ["/overlord/", "/.claude/agents/overlord.md", "/.agents/skills/overlord/", "/.opencode/opencode.jsonc", "/.opencode/plugins/overlord-*"]
SMALL = [PLACES[0], PLACES[1]]


class Folder(unittest.TestCase):
    """A folder that may be a git repository, and gets Overlord."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "project"
        self.root.mkdir()
        self.info = self.root / "overlord/tooling/info.md"

    def git(self, *args, fails=False):
        done = subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode != 0, fails, done.stderr + done.stdout)
        return done.stdout

    def repository(self, **files):
        self.git("init", "-q", "-b", "main")
        for name, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            self.git("config", name, value)
        self.write("main.py", "print(1 + 1)\n")
        self.save("Start")

    def save(self, words, *names):
        self.git("add", *(names or ("-A",)))
        self.git("commit", "-qm", words)

    def write(self, name, text):
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_bytes(text.encode("utf-8"))

    def read(self, name):
        return (self.root / name).read_bytes().decode("utf-8")

    def install(self, **more):
        return update.install(REPO, self.root, **{"tools": ["claude-code"], **more})

    def do(self, action, **more):
        return work.work(action, path=self.info, **more)

    def ok(self, action, **more):
        result = self.do(action, **more)
        self.assertNotIn("error", result, result)
        self.assertNotIn("commit_error", result, result)
        return result

    def lines(self, name=".gitignore"):
        return [line for line in self.read(name).splitlines() if line.startswith("/")]

    def in_commits(self):
        """Every file that some commit of the project holds."""
        return set(self.git("log", "--all", "-m", "--format=", "--name-only").split())


class Install(Folder):
    def test_by_default_git_ignores_it(self):
        self.repository()
        self.write(".gitignore", "*.log\r\n!keep.log")
        self.save("Rules")
        preview = self.install(dry=True, tools=())
        self.assertEqual((preview["also_changed"], preview["overlord_in_git"]), ([".gitignore"], False))
        self.assertEqual(self.read(".gitignore"), "*.log\r\n!keep.log")
        done = self.install(tools=())
        self.assertEqual((done["also_changed"], done["overlord_in_git"], done["status"]), ([".gitignore"], False, "Installed"))
        self.assertTrue(done["next_action"].startswith("Commit .gitignore. "))
        text = self.read(".gitignore")
        self.assertTrue(text.startswith("*.log\r\n!keep.log\r\n\r\n# Overlord helps"), text)
        self.assertEqual((text.count("\r\n"), text.count("\n"), text.count("# ")), (9, 9, 1))
        self.assertEqual(self.lines(), PLACES)
        self.assertFalse((self.root / ".gitattributes").exists())  # what is in no commit is in no release
        self.write(".claude/settings.json", "{}")
        self.write(".opencode/plugins/mine/index.ts", "")
        self.assertEqual(self.git("ls-files", "--others", "--exclude-standard").split(), [".claude/settings.json", ".opencode/plugins/mine/index.ts"])

    def test_a_folder_that_becomes_a_repository_later(self):
        self.write("main.py", "print(1)\n")
        self.assertFalse(self.install()["overlord_in_git"])
        self.assertFalse(self.do("resume")["overlord_in_git"])
        self.assertEqual(self.lines(), SMALL)
        self.git("init", "-q")
        self.git("add", "-A")
        self.assertEqual(self.git("ls-files").split(), [".gitignore", "main.py"])
        self.assertTrue(project_files.left_out(self.root))

    def test_in_git_when_the_user_wants_it(self):
        self.repository()
        done = self.install(in_git=True)
        self.assertEqual((done["also_changed"], done["overlord_in_git"]), ([".gitattributes"], True))
        self.assertNotIn("why_in_git", done)
        self.assertFalse((self.root / ".gitignore").exists())
        self.assertTrue(self.do("resume")["overlord_in_git"])
        self.save("Overlord")
        self.assertTrue(self.do("status")["overlord_in_git"])

    def test_from_the_command_line(self):
        run = lambda *args: json.loads(subprocess.run([sys.executable, "-B", str(REPO / "overlord/tooling/update.py"), "--install", *args, str(self.root)],  # noqa: E731
                                                      capture_output=True, text=True, encoding="utf-8").stdout)
        self.assertEqual([run("--dry-run")["overlord_in_git"], run("--dry-run", "--in-git")["overlord_in_git"]], [False, True])

    def test_a_branch_that_holds_an_older_overlord_keeps_it_in_git(self):
        self.repository()
        self.install(in_git=True)
        self.write("overlord/docs/session-notes.md", "Old notes.\n")
        self.save("Overlord")
        for place in ("branch", "remote"):
            with self.subTest(place):
                self.git("branch", "-f", "older") if place == "branch" else self.git("update-ref", "refs/remotes/origin/older", "older")
                self.git("branch", "-D", "older") if place == "remote" else None
                self.git("rm", "-rq", "overlord", ".claude")
                self.git("commit", "-qm", "Remove Overlord")
                done = self.install()
                self.assertTrue(done["overlord_in_git"])
                self.assertIn("older", done["why_in_git"])
                self.assertFalse((self.root / ".gitignore").exists())
                self.save("Overlord again")

    def test_the_users_own_settings_of_opencode_stay_in_git(self):
        self.write(".opencode/opencode.jsonc", '{"theme": "mine"}\n')
        self.install()
        self.assertEqual(self.lines(), SMALL)


class Switch(Folder):
    def switch(self, chosen, **more):
        return self.do("in_git", chosen=chosen, **more)

    def test_on_and_off_change_only_the_lines(self):
        self.repository()
        self.write(".gitignore", "*.log\n")
        self.save("Rules")
        self.install()
        self.write("overlord/docs/session-notes.md", "Mine.\n")
        before = {name: self.read(name) for name in update._listed(self.root, "overlord/docs", "overlord/_config") if "time.md" not in name and "status.html" not in name}
        self.assertEqual(self.do("in_git")["overlord_in_git"], False)
        looked = self.switch("on", dry=True)
        self.assertEqual((looked["status"], looked["overlord_in_git"], looked["also_changed"]), ("Preview", True, [".gitattributes", ".gitignore"]))
        self.assertEqual(self.lines(), SMALL)
        done = self.switch("on")
        self.assertEqual((done.get("error"), done["overlord_in_git"], done["also_changed"]), (None, True, [".gitattributes", ".gitignore"]))
        self.assertEqual(self.read(".gitignore"), "*.log\n")
        self.assertTrue(project_files.left_out(self.root) is False and self.do("resume")["overlord_in_git"])
        self.assertIn("overlord/docs/session-notes.md", self.git("ls-files", "--others", "--exclude-standard"))
        done = self.switch("off")
        self.assertEqual((done["overlord_in_git"], self.lines()), (False, SMALL))
        self.assertFalse((self.root / ".gitattributes").exists())
        self.assertEqual({name: self.read(name) for name in before}, before)
        self.assertNotIn("also_changed", self.switch("off"))  # it is so already

    def test_off_is_refused_while_git_holds_it(self):
        self.repository()
        self.install(in_git=True)
        self.git("add", "overlord")
        refused = self.switch("off")["error"]
        self.assertIn("git rm -r --cached overlord", refused)  # only staged: nothing is lost by that
        self.save("Overlord")
        self.assertIn("main", self.switch("off")["error"])
        self.assertIn("main", self.switch("off", dry=True)["error"])
        self.git("switch", "-q", "-c", "clean")
        self.git("rm", "-rq", "--cached", "overlord", ".claude")
        self.git("commit", "-qm", "Out")
        refused = self.switch("off")["error"]
        self.assertIn("main", refused)
        self.assertNotIn("clean", refused)
        self.assertFalse((self.root / ".gitignore").exists())
        self.assertTrue(self.do("resume")["overlord_in_git"])

    def test_a_rule_of_the_users_own(self):
        self.repository()
        self.install(in_git=True)
        self.write(".git/info/exclude", "overlord/\n")
        self.assertFalse(self.do("resume")["overlord_in_git"])  # what git does counts
        done = self.switch("on")
        self.assertFalse(done["overlord_in_git"])
        self.assertIn(".git/info/exclude:1:overlord/", done["error"])

    def test_the_next_gate_commits_what_was_switched(self):
        self.repository()
        self.install()
        self.save("Rules")
        self.switch("on")
        self.write("main.py", "print(3)\n")
        made = work._commit(self.info, "M1.1.1: Adds", ["main.py"])
        self.assertNotIn("not_committed", made)
        held = self.git("ls-files").split()
        self.assertTrue({"overlord/docs/roadmap.md", "overlord/agent.md", ".claude/agents/overlord.md", ".gitattributes"} <= set(held), held)
        self.assertEqual(self.git("status", "--porcelain"), "")


class Built(Folder):
    """A project whose modules are built while git leaves Overlord out."""
    BOARD = ("# Roadmap\n\nVersion: 0.0.0\n\n## Milestone A Sums\n\n### [ ] M1 Core | depends: none\n- [ ] M1.1 F Add\n"
             "  - [ ] M1.1.1 T Adds | test: check_one.py\n  - [ ] M1.1.2 T Subtracts | test: check_two.py\n\n"
             "### [ ] M2 Print | depends: M1\n- [ ] M2.1 F Print\n  - [ ] M2.1.1 T Prints | test: check_three.py\n\n"
             "## Milestone B More\n\n### [ ] M3 Save | depends: M2\n- [ ] M3.1 F Save\n  - [ ] M3.1.1 T Saves | test: check_four.py\n\n## Backlog\n")

    def start(self, step="3.1", **more):
        self.install(**more)
        self.info.write_text(self.info.read_text(encoding="utf-8").replace(spec.REQUIRED, ""), encoding="utf-8")
        self.write("overlord/docs/scope-and-acceptance.md", "# Scope and Acceptance\n\n## In Scope\n- FR-1: Add numbers\n## Deferred\n")
        self.write("overlord/docs/roadmap.md", self.BOARD)
        workspace.set_cursor(self.info, step, f"overlord/{work.STEPS[step][0]}/skills.md", "Go on.")

    def records(self):
        """What Overlord keeps, without the pages and logs that every command writes again."""
        return {name: self.read(name) for name in update._listed(self.root, "overlord", ".claude") if not update.MADE.fullmatch(name)}

    def go(self, *args):
        """Switch branches. Every record survives it."""
        before = self.records()
        self.git("switch", "-q", *args)
        self.assertEqual(self.records(), before)

    def advised(self):
        """Do what `branch` says."""
        said = self.ok("resume")["branch"]
        self.go(*re.findall(r"`git switch ([^`]+)`", said)[-1].split())
        self.assertNotIn("branch", self.ok("resume"))
        return said

    def check(self, item, *scripts, **more):
        typed = {} if "." not in item else {"command": ["python3", scripts[0]], "files": [*scripts, "main.py"], "kind": "behavior"}  # Overlord knows what a module runs
        return self.ok("check", item=item, **typed, **more)

    def task(self, item, script, **more):
        self.write(script, FAIL)
        self.assertFalse(self.check(item, script)["passed"])
        self.write(script, PASS)
        self.write("main.py", f"print('{item}')\n")
        return self.check(item, script, gate=True, **more)

    def last(self):
        return self.git("show", "--name-only", "--format=%s", "HEAD").split("\n\n")

    def ready_for_the_user(self, module, *scripts):
        """Hunt, documents, check, gate and review."""
        for action, outcome in (("hunt", "passed"), ("document", "skipped")):
            self.ok(action, item=module, outcome=outcome, markdown="Nothing.")
        gated = self.check(module, *scripts, gate=True, commit=True)
        self.assertFalse({"commit", "committed"} & set(gated), gated)  # only records changed
        self.ok("review", item=module, outcome="passed", markdown="Nothing.")

    def finish(self, module, *scripts):
        self.ready_for_the_user(module, *scripts)
        signed = self.ok("gate", item=module, signoff=True, approved=True)
        self.assertNotIn("Commit", signed.get("merge", ""))
        return signed

    def bring(self, branch, tags):
        """What the pull request does, with its tags."""
        self.go("dev")
        self.git("merge", "-q", "--no-ff", "--no-edit", branch)
        for tag in tags.values():
            self.git("tag", tag)


class WholeWay(Built):
    def test_two_modules_from_the_install_to_the_release(self):
        self.repository()
        self.start("2.7")
        self.assertEqual(self.ok("check", command=["python3", "main.py"], files=["main.py"], kind="startup")["step"], "3.4")
        self.save("Set up")
        self.assertEqual(self.git("ls-files").split(), [".gitignore", "main.py"])
        self.git("branch", "dev")
        self.assertIn("-c m1-core dev", self.advised())
        first = self.task("M1.1.1", "check_one.py", commit=True)
        self.assertIn("committed", first)
        self.assertFalse({"commit", "uncommitted", "not_committed"} & set(first), first)
        self.assertEqual(self.last(), ["M1.1.1: Adds", "check_one.py\nmain.py\n"])
        second = self.task("M1.1.2", "check_two.py")
        self.assertEqual((second["commit"], "uncommitted" in second), ("M1.1.2: Subtracts", False))  # the first has its commit
        feature = self.check("M1.1", "check_one.py", "check_two.py", gate=True, commit=True)
        self.assertEqual(feature["uncommitted"], ["M1.1.2"])  # and the second had none
        self.assertEqual(self.last(), ["M1.1: Add", "check_two.py\nmain.py\n"])
        signed = self.finish("M1", "check_one.py", "check_two.py")
        self.assertEqual((signed["version"], signed["tag"]), ("0.1.0-1", "v0.1.0-1"))
        self.assertTrue(signed["merge"].startswith("Ask the user, and open a pull request for m1-core into dev"), signed)

        # The roadmap says on every branch that M1 is signed off, so somebody has to say where its code is missing.
        said = self.ok("resume")
        self.assertIn("M2 stands, and it depends on M1, which is not in dev yet", said["next_action"])
        self.assertEqual([one["why"] for one in said["waiting"]], ["Merge m1-core into dev"])
        self.go("dev")
        self.assertEqual(self.ok("status")["merge"], "m1-core into dev")
        self.go("m1-core")
        merged = self.ok("merge")
        self.assertEqual((merged["merged"], merged["tag_after_merge"]), ("", {"M1": "v0.1.0-1"}))
        self.bring("m1-core", merged["tag_after_merge"])
        self.assertNotIn("merge", self.ok("status"))

        self.assertNotIn("not in dev", self.advised())
        self.task("M2.1.1", "check_three.py", commit=True)
        self.assertEqual(self.git("branch", "--show-current"), "m2-print\n")
        self.go("dev")
        self.write("other.py", "x = 1\n")
        self.save("Somebody else")
        self.go("m2-print")
        self.check("M2.1", "check_three.py", gate=True, commit=True)
        signed = self.finish("M2", "check_three.py")
        self.assertTrue(signed["merge"].startswith("Run work.py merge: it brings dev in and names the tag. Then ask the user"), signed)
        merged = self.ok("merge")
        self.assertEqual((merged["merged"], merged["tag_after_merge"], merged["problems"]), ("dev", {"M2": "v0.1.0-2"}, []))
        self.bring("m2-print", merged["tag_after_merge"])
        self.assertEqual(self.ok("resume")["step"], "3.8")  # the milestone is tidied up
        done = self.ok("tidy", item="M2", outcome="skipped", approved=True)
        self.assertEqual(done["merge"], "Run the whole suite once, as no module did. Ask the user, and open a pull request for dev into main, as the milestone is complete.")
        self.go("main")
        self.git("merge", "-q", "--no-ff", "--no-edit", "dev")
        self.assertEqual(self.ok("gate", verify=True)["problems"], [])
        self.assertFalse([name for name in self.in_commits() if "verlord" in name])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_in_git_everything_is_as_before(self):
        self.repository()
        self.start("2.7", in_git=True)
        self.ok("check", command=["python3", "main.py"], files=["main.py"], kind="startup")
        self.save("Set up")
        self.git("switch", "-q", "-c", "dev")
        self.git("switch", "-q", "-c", "m1-core")
        self.assertTrue(self.ok("resume")["overlord_in_git"])
        first = self.task("M1.1.1", "check_one.py", commit=True)
        self.assertNotIn("not_committed", first)
        self.assertIn("overlord/docs/roadmap.md", self.last()[1])
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.task("M1.1.2", "check_two.py")
        feature = self.check("M1.1", "check_one.py", "check_two.py", gate=True)
        self.assertEqual((feature["commit"], feature["uncommitted"]), ("M1.1: Add", ["M1.1.2"]))


class Around(Built):
    """What else knew that Overlord is in git."""

    def ready(self, **more):
        self.repository()
        self.start(**more)
        self.save("Set up")
        self.git("branch", "dev")
        self.go("-c", "m1-core")

    def test_no_modules_in_parallel_without_it_in_git(self):
        self.ready()
        board = self.read("overlord/docs/roadmap.md").replace("| depends: none", "| depends: none | owns: src/one").replace("| depends: M1", "| depends: none | owns: src/two")
        self.write("overlord/docs/roadmap.md", board)
        r = self.ok("parallel")
        self.assertEqual(r["parallel"], [])
        self.assertIn("worktree", r["parallel_off"])
        self.assertFalse({"parallel_off"} & (set(self.ok("resume")) | set(self.ok("status"))))  # nobody asked for it
        self.write("overlord/_config/branches.json", '{"parallel_modules": true}')
        for action in ("parallel", "resume", "status", "in_git"):
            self.assertIn("work.py in_git --on", self.ok(action)["parallel_off"], action)
        self.assertEqual(self.ok("parallel")["parallel"], [])
        self.assertNotIn("parallel_off", self.ok("in_git", chosen="on"))
        self.assertEqual([one["module"] for one in self.ok("parallel")["parallel"]], ["M1", "M2"])

    def test_switching_it_needs_no_other_hunt(self):
        self.ready()
        self.task("M1.1.1", "check_one.py", commit=True)
        self.task("M1.1.2", "check_two.py", commit=True)
        self.check("M1.1", "check_one.py", "check_two.py", gate=True, commit=True)
        self.ready_for_the_user("M1", "check_one.py", "check_two.py")
        for chosen in ("on", "off"):
            self.assertIn("also_changed", self.ok("in_git", chosen=chosen))
            self.assertEqual(self.ok("resume")["step"], "3.7", chosen)
        self.write("other.py", "x = 1\n")
        self.assertIn("Do the quality check of module M1 again", self.ok("resume")["next_action"])

    def test_records_of_platforms_travel_by_hand(self):
        rm = roadmap.Roadmap.parse("# R\n\nVersion: 0.0.0\n\n### [ ] M1 A | depends: none | platforms: win32, linux | hunted: 2026-12-01 | docs: none\n"
                                   "- [x] M1.1 F A | gate: b\n  - [x] M1.1.1 T A | test: a.py | red: r | green: g\n")
        said = {}
        for out in (True, False):
            rm.left_out = lambda out=out: out
            said[out] = roadmap.position(rm, [])[2]
        self.assertIn("copy overlord/ to the other machine", said[True])
        self.assertIn("commit the roadmap and check logs", said[False])

    def test_the_fixer_gets_no_worktree(self):
        self.ready()
        for item, script, times in (("M1.1.1", "check_one.py", 4), ("M1.1.2", "check_two.py", 1)):
            self.write(script, FAIL)
            for _ in range(times):
                self.check(item, script)
        self.assertIn("(a git stash), run check on each", self.ok("resume")["next_action"])

    def test_a_broken_record_is_not_looked_for_in_git(self):
        self.ready()
        self.write("overlord/_config/branches.json", '{"merge_into_dev": ')
        r = self.do("resume")
        self.assertEqual([sorted(one) for one in r["damaged"]], [["file", "problem"]])
        self.assertIn("no commit holds it", r["next_action"])

    def test_old_records_are_not_said_to_be_in_gits_history(self):
        self.ready()
        self.assertNotIn("history", self.ok("redact", dry=True)["redact"])
        self.ok("in_git", chosen="on")
        self.assertIn("history", self.ok("redact", dry=True)["redact"])

    def test_a_decision_that_gets_another_number_is_looked_for_in_the_records(self):
        self.ready()
        decided = lambda *ones: f"# Mine\n\n{spec.MADE}\n\n## 11. Decisions\n\n" + "".join(f"### D-{n} {title}\n\nChoice: {title}.\n\n" for n, title in ones)  # noqa: E731
        self.git("switch", "-q", "dev")
        self.write("docs/specification.md", decided((1, "Files")))
        self.save("Specification")
        self.git("branch", "-f", "m1-core", "dev")
        self.write("docs/specification.md", decided((1, "Files"), (2, "A list")))
        self.save("Somebody else decided")
        self.go("m1-core")
        self.write("docs/specification.md", decided((1, "Files"), (2, "A cache")))
        self.save("M1.1.1: A cache")
        self.write("overlord/docs/modules/M1.md", "# M1\n\nBuilds the cache of D-2.\n")
        r = self.ok("merge")
        self.assertEqual((r["new_ids"], r["still_named_in"]), ({"D-2": "D-3"}, ["overlord/docs/modules/M1.md"]))
        self.assertIn("### D-3 A cache", self.read("docs/specification.md"))


class Numbers(only(test_v07.Renumber)):
    def test_new_names_say_that_git_cannot_undo_them(self):
        self.prepare()
        self.git("init", "-q")
        update.in_git(self.root, "off")
        for dry in (True, False):
            r = work.work("renumber", path=self.info, dry=dry)
            self.assertNotIn("error", r)
            self.assertIn("cannot bring this back", r["renumber"]["no_way_back"])
        self.assertNotIn("commit", r)
        self.assertNotIn("Commit", r["next_action"])


class Branches(Built):
    def test_a_branch_from_before_the_lines_gets_them_before_the_first_commit(self):
        self.repository()
        self.git("switch", "-q", "-c", "dev")
        self.start()
        self.save("Leave Overlord out")
        self.write("overlord/docs/session-notes.md", "Mine.\n")
        self.go("main")
        self.assertFalse(self.do("resume")["overlord_in_git"])
        self.assertFalse(self.do("status")["overlord_in_git"])
        self.assertFalse((self.root / ".gitignore").exists())  # looking changes nothing
        self.git("switch", "-q", "-c", "m1-core")
        self.assertIn("committed", self.task("M1.1.1", "check_one.py", commit=True))
        self.assertEqual(self.last(), ["M1.1.1: Adds", ".gitignore\ncheck_one.py\nmain.py\n"])
        self.go("dev")
        self.assertEqual(self.read("overlord/docs/session-notes.md"), "Mine.\n")
        self.assertFalse([name for name in self.in_commits() if "verlord" in name])

    def test_taking_the_lines_out_in_a_commit_of_its_own_counts(self):
        self.repository()
        self.git("branch", "other")
        self.install()
        self.save("Leave Overlord out")
        self.git("branch", "-f", "other")
        self.do("in_git", chosen="on")
        self.save("Commit Overlord from now on", ".gitignore")
        self.assertFalse(project_files.left_out(self.root))  # although the other branch has the lines


class Update(only(test_update.Update)):
    """An update and a removal while git ignores Overlord."""

    def setUp(self):
        super().setUp()
        self.git(self.project, "switch", "-q", "--orphan", "fresh")  # a project that never had Overlord in git
        for branch in ("main", "master"):
            subprocess.run(["git", "branch", "-q", "-D", branch], cwd=self.project, capture_output=True)
        self.put("app.py", "print(1)\n")
        self.git(self.new, "stash", "list")
        old = self.git(self.new, "rev-list", "--max-parents=0", "HEAD").strip()
        for name in self.git(self.new, "ls-tree", "-r", "--name-only", old).split("\n"):
            if name and "\\" not in name and '"' not in name:
                (self.project / name).parent.mkdir(parents=True, exist_ok=True)
                (self.project / name).write_bytes(subprocess.run(["git", "show", f"{old}:{name}"], cwd=self.new, check=True, capture_output=True).stdout)
        self.put(".gitignore", "*.log\n")
        self.assertEqual(update.in_git(self.project, "off")["overlord_in_git"], False)
        self.save(self.project)

    def test_an_update_changes_the_files_and_says_that_git_cannot_undo_it(self):
        self.put("overlord/docs/session-notes.md", "Mine.\n")
        before = self.git(self.project, "rev-parse", "HEAD")
        for dry in (True, False):
            r = self.run_update(dry=dry)
            self.assertEqual((r["status"], r["overlord_in_git"]), ("Preview" if dry else "Updated", False))
            self.assertIn("cannot bring", r["no_way_back"])
            self.assertFalse({"commit", "committed", "not_committed"} & set(r), r)
        self.assertNotIn("revert", r["next_action"])
        self.assertNotIn("commit", r["next_action"].lower())
        self.assertIn(self.version, self.read("overlord/agent.md"))
        self.assertEqual(self.read("overlord/docs/session-notes.md"), "Mine.\n")
        self.assertEqual((self.git(self.project, "rev-parse", "HEAD"), self.git(self.project, "status", "--porcelain")), (before, ""))
        self.assertEqual(self.run_update()["status"], "Updated")

    def test_changed_workflow_files_are_not_thrown_away_unseen(self):
        self.put("overlord/agent.md", self.read("overlord/agent.md") + "\nAlways sing.\n")
        r = self.run_update()
        self.assertEqual(r["status"], "Blocked")
        self.assertIn("Git has no copy of them", r["error"])
        self.assertEqual(self.run_update(replace=True)["status"], "Updated")

    def test_open_changes_of_the_user_stop_nothing_and_are_not_committed(self):
        self.put(".gitignore", "*.tmp\n" + self.read(".gitignore").replace("/.claude/agents/overlord.md\n", ""))
        r = self.run_update()
        self.assertEqual((r["status"], r["also_changed"]), ("Updated", [".gitignore"]))
        self.assertIn(".gitignore", r["next_action"])
        self.assertTrue(self.read(".gitignore").startswith("*.tmp\n*.log\n"))
        self.assertEqual(self.git(self.project, "status", "--porcelain"), " M .gitignore\n")

    def test_a_project_that_ignored_it_by_hand_stays_as_it_is(self):
        self.put(".gitignore", "overlord/\n.claude/\n")
        self.save(self.project)
        r = self.run_update()
        self.assertEqual((r["status"], r["overlord_in_git"], r.get("also_changed")), ("Updated", False, None))
        self.assertEqual(self.read(".gitignore"), "overlord/\n.claude/\n")

    def test_take_it_out_again(self):
        self.put("overlord/docs/roadmap.md", "# Roadmap\n\nMine.\n")
        out = lambda **more: update.uninstall(self.new, self.project, **more)  # noqa: E731
        refused = out(records=True)
        self.assertEqual(refused["status"], "Blocked")
        self.assertNotIn("Commit it", refused["error"])
        self.assertIn("--force", refused["error"])
        done = out()
        self.assertEqual((done["status"], done.get("also_changed")), ("Removed", None))
        self.assertNotIn("commit", done)
        self.assertNotIn("brings Overlord back", done["next_action"])
        self.assertEqual(self.git(self.project, "status", "--porcelain"), "")  # the records stay where git does not see them
        self.assertTrue((self.project / "overlord/docs/roadmap.md").is_file())

    def test_the_lines_go_with_the_last_of_it(self):
        for dry in (True, False):
            r = update.uninstall(self.new, self.project, records=True, force=True, dry=dry)
            self.assertEqual(r["also_changed"], [".gitignore"])
        self.assertEqual(self.read(".gitignore"), "*.log\n")
        self.assertEqual(r["commit"], "Remove Overlord")

    def test_a_project_with_overlord_in_git_gets_no_line(self):
        self.assertTrue(update.in_git(self.project, "on")["overlord_in_git"])
        self.save(self.project)
        r = self.run_update()
        self.assertIn("committed", r)
        self.assertNotIn("overlord_in_git", r)
        self.assertEqual(self.read(".gitignore"), "*.log\n")


if __name__ == "__main__":
    unittest.main()
