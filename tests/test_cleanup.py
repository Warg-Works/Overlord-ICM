"""What finished modules leave behind is removed, and everything that could be missed stays."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import apart  # noqa: E402
import cleanup  # noqa: E402
import moving  # noqa: E402
import test_merging  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402

WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight")
BOARD = "# Roadmap\n\nVersion: 0.1.0-8\nReleased: 0.0.0\n\n## Milestone A Parts\n\n" + "".join(
    f"### [x] M{n} Part {word} | depends: none | signoff: 2026-12-01 | version: 0.1.0-{n}\n- [x] M{n}.1 F Does {word}\n  - [x] M{n}.1.1 T Does it | test: tests/{word}.py\n\n"
    for n, word in enumerate(WORDS, 1)) + "### [ ] M9 Part nine | depends: none\n- [ ] M9.1 F Does nine\n  - [ ] M9.1.1 T Does it | test: tests/nine.py\n\n## Backlog\n"


class Finished(test_merging.Worktrees):
    """A project on dev with eight finished modules, a ninth to build, and a server."""
    board = BOARD

    def prepare(self):
        self.write(self.dev, ".gitignore", "__pycache__/\nnode_modules/\ntarget/\ndist/\n.env\n*.log\n.coverage\n")
        self.write(self.dev, "package.json", "{}\n")
        self.write(self.dev, "overlord/_config/branches.json", '{"merge_into_dev": "auto"}')

    def setUp(self):
        super().setUp()
        self.server = self.base / "server.git"
        self.git(self.base, "init", "-q", "--bare", str(self.server))
        self.git(self.dev, "remote", "add", "origin", str(self.server))
        self.git(self.dev, "push", "-q", "origin", "main", "dev")
        clock = mock.patch.object(cleanup, "time", SimpleNamespace(time=lambda: time.time() + 30 * cleanup.DAY))  # nothing sets back when a file last changed
        none = mock.patch.object(cleanup, "engines", lambda: [])  # the containers of this computer are nobody's business here
        for patch in (clock, none):
            patch.start()
            self.addCleanup(patch.stop)

    def settings(self, **values):
        self.write(self.dev, cleanup.FILE, json.dumps(values))

    def built(self, name, *, merged=True, pushed=True):
        """A branch with a commit of its own. Returns its last commit."""
        self.git(self.dev, "switch", "-q", "-c", name, "dev")
        self.write(self.dev, f"src/{name}.txt", name)
        self.commit(self.dev, name)
        self.git(self.dev, "switch", "-q", "dev")
        if merged:
            self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", name)
        if pushed:
            self.git(self.dev, "push", "-q", "origin", "dev", name)
        return self.git(self.dev, "rev-parse", name).strip()

    def worktree(self, name):
        place = self.base / f"project-{name}"
        self.git(self.dev, "worktree", "add", "-q", str(place), name)
        return place

    def scratch(self, module):
        return Path(cleanup.scratch(self.dev, module))

    def old(self, name, days=30):
        """A build that somebody read last so long ago."""
        file = self.dev / name / "out.bin"
        self.write(self.dev, f"{name}/out.bin", "")
        os.truncate(file, cleanup.SMALL)
        os.utime(file, (time.time() + (30 - days) * cleanup.DAY - 60, file.stat().st_mtime))

    def clean(self, **more):
        return self.do("cleanup", self.dev, **more)

    def why(self, **more):
        """{name: why it stays}, after a cleaning, for everything that is left."""
        self.clean(**more)
        return {one["name"]: one["why"] for one in self.clean(dry=True)["stays"]}

    def names_why(self, result):
        return {one["name"]: one["why"] for one in result.get("stays", [])}

    def log(self):
        return (self.dev / cleanup.LOG).read_text(encoding="utf-8")

    def here(self):
        return set(self.git(self.dev, "for-each-ref", "--format=%(refname:short)", "refs/heads").split())

    def there(self):
        return set(self.git(self.server, "for-each-ref", "--format=%(refname:short)", "refs/heads").split())

    def names(self, result, key="removed"):
        return {one["name"] for one in result.get(key, [])}

    @contextmanager
    def program(self, place, code="import sys; print(1, flush=True); sys.stdin.read()", at=None):
        running = subprocess.Popen([sys.executable, "-c", code, *([] if at is None else [str(place)])], cwd=at or place, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            running.stdout.readline()
            yield running
        finally:
            running.communicate()


class Branches(Finished):
    def test_a_merged_branch_goes_and_can_be_made_again(self):
        tip = self.built("m1-part-one")
        self.assertEqual(self.clean()["cleaned"], "Removed 1 branch. The list is in overlord/docs/cleaned.md.")
        self.assertEqual((self.here(), self.there()), ({"main", "dev"}, {"main", "dev", "m1-part-one"}))
        self.assertIn(f"· branch m1-part-one · {tip}\n", self.log())
        self.git(self.dev, "branch", "m1-part-one", tip)
        self.assertEqual(self.git(self.dev, "status", "--short"), "")

    def test_what_is_not_provably_merged_or_not_overlords_stays(self):
        self.built("m1-experiment")  # named after the module by somebody else
        self.built("feature")
        self.built("m2-only-access")
        self.built("m3-part-three", merged=False)
        self.built("m5-part-five")
        self.git(self.dev, "worktree", "add", "-q", str(self.base / "elsewhere"), "m5-part-five")
        self.built("m9-part-nine")
        self.built("m7-part-seven")
        before = self.here(), self.there()
        why = self.why()
        self.assertEqual((self.here(), self.there()), (before[0] - {"m7-part-seven"}, before[1]))
        self.assertTrue((self.base / "elsewhere/package.json").is_file())
        for name, words in {"m1-experiment": "nothing shows that Overlord made it", "feature": "nothing shows that Overlord made it", "m2-only-access": "nothing shows that Overlord made it",
                            "m3-part-three": "its commits are not in dev", "m5-part-five": "it is open in ../elsewhere", "../elsewhere": "Overlord did not make this folder",
                            "m9-part-nine": "M9 is not finished"}.items():
            self.assertIn(words, why.pop(name), name)
        self.assertEqual(why, {})  # main and dev are not even looked at

    def test_a_branch_without_a_commit_of_its_own_stays_with_its_worktree_and_scratch_folder(self):
        """Another session has just begun a fix of the finished module."""
        place = self.scratch("M1")
        self.git(self.dev, "branch", "m1-fix", "dev")
        self.worktree("m1-fix")
        self.git(self.dev, "commit", "-q", "--allow-empty", "-m", "Here only")
        self.git(self.dev, "update-ref", "refs/remotes/origin/dev", self.git(self.dev, "commit-tree", "dev^{tree}", "-p", "dev~1", "-m", "On the server").strip())
        self.git(self.dev, "branch", "m2-fix", "origin/dev")  # it begins at the server's dev, which a pull then merges
        self.git(self.dev, "merge", "-q", "--no-edit", "origin/dev")
        why = self.why()
        self.assertEqual(self.here(), {"main", "dev", "m1-fix", "m2-fix"})
        self.assertTrue((self.base / "project-m1-fix/package.json").is_file() and place.is_dir())
        self.assertIn("no commit of its own", why["m1-fix"])
        self.assertEqual(why[str(place)], "the branch m1-fix is still there")

    def test_the_branch_in_use_and_that_of_a_milestone_being_tidied_up_stay(self):
        self.built("m1-part-one")
        self.built("m8-part-eight")
        self.write(self.dev, "overlord/docs/roadmap.md", BOARD.replace("version: 0.1.0-8\n- ", "version: 0.1.0-8 | tidy: due\n- "))
        self.commit(self.dev, "Due")
        self.git(self.dev, "switch", "-q", "m1-part-one")
        self.git(self.dev, "merge", "-q", "--no-edit", "dev")
        self.git(self.dev, "switch", "-q", "dev")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m1-part-one")
        self.git(self.dev, "switch", "-q", "m1-part-one")
        self.assertEqual(self.why(), {"m1-part-one": "it is the branch in use", "m8-part-eight": "the tidying up after M8 is still due"})
        self.assertEqual(self.here(), {"main", "dev", "m1-part-one", "m8-part-eight"})

    def test_new_commits_since_the_look_keep_it_and_git_has_the_last_word(self):
        old = self.built("m1-part-one")
        tip = self.git(self.dev, "commit-tree", f"{old}^{{tree}}", "-p", old, "-m", "newer").strip()
        self.git(self.dev, "update-ref", "refs/heads/m1-part-one", tip)
        self.assertEqual(cleanup._take(self.dev, cleanup.Thing("branch", "m1-part-one", "", commit=old))[0], "it got new commits")
        self.assertIn("not fully merged", cleanup._take(self.dev, cleanup.Thing("branch", "m1-part-one", "", commit=tip))[0])
        self.assertIn("m1-part-one", self.here())

    def test_the_server_is_asked_about_once_and_the_answer_is_kept(self):
        self.built("m1-part-one")
        asked = self.clean()["ask_once"]
        for words in ("server_branches in overlord/_config/cleanup.json", "for everybody who uses the project when that file is in git", "a colleague's merged branch that was once checked out here"):
            self.assertIn(words, asked)
        self.assertNotIn("ask_once", self.clean())
        self.assertIn("m1-part-one", self.there())
        self.settings(server_branches="off")
        self.assertEqual(self.clean(), {"cleaned": "Nothing to remove."})
        self.settings(server_branches="auto")
        self.built("m2-part-two")
        self.built("m3-part-three")
        self.git(self.dev, "branch", "-q", "-D", "m3-part-three")  # by hand: nobody knows who wants it
        found = self.clean()
        self.assertEqual(found["cleaned"], "Removed 1 branch and 2 server branches. The list is in overlord/docs/cleaned.md.")
        self.assertEqual(self.there(), {"main", "dev", "m3-part-three"})
        self.assertRegex(self.log(), r"· server branch origin/m1-part-one · \w{40,64}\n")

    def test_on_the_server_only_the_same_commit_goes_and_only_when_its_dev_has_it(self):
        self.settings(server_branches="auto")
        for name in ("m1-part-one", "m2-part-two", "m3-part-three", "m4-part-four"):
            self.built(name)
        self.built("m5-part-five", pushed=False)
        self.git(self.dev, "push", "-q", "origin", "m5-part-five")  # its dev has not got it yet
        self.git(self.dev, "push", "-q", "--force", "origin", "dev:m2-part-two")  # somebody went on
        run = cleanup._run
        def meanwhile(root, *command, **more):
            if command[1] == "push" and "m3" in command[-1]:
                self.git(self.server, "update-ref", "refs/heads/m3-part-three", "main")
            return run(root, *command, **more)
        with mock.patch.object(cleanup, "_run", meanwhile), mock.patch.object(cleanup, "_local", self.again("m4-part-four")):
            found = self.clean()
        self.assertEqual(self.there(), {"main", "dev", "m2-part-two", "m3-part-three", "m4-part-four", "m5-part-five"})
        why = {one["name"]: one["why"] for one in found["stays"]}
        self.assertIn("git refuses", why["origin/m3-part-three"])
        self.assertNotIn("origin/m2-part-two", why)  # it is no longer this tool's
        self.assertEqual(why["origin/m5-part-five"], "its commits are not in dev on the server")
        self.server.rename(self.base / "away")
        self.assertEqual({one["why"] for one in self.clean()["stays"]}, {"the server does not answer"})

    def again(self, name):
        """The list of branches, in which this one is made again after it went."""
        local = cleanup._local
        def listed(root, *which):
            found = local(root, *which)
            return found if any(one[0] == name for one in found) else [*found, [name, "", ""]]
        return listed


class OnGitHub(Finished):
    def setUp(self):
        super().setUp()
        self.settings(server_branches="auto")
        self.commit(self.dev, "Settings")
        self.git(self.dev, "push", "-q", "origin", "dev")
        self.write(self.base, "ssh", f"cd '{self.base.as_posix()}' && eval \"$2\"\n")
        for name, value in (("core.sshCommand", f"sh '{(self.base / 'ssh').as_posix()}'"), ("ssh.variant", "simple"), ("remote.origin.url", "git@github.com:server.git")):
            self.git(self.dev, "config", name, value)
        self.open, self.merged = set(), {}
        self.enterContext(mock.patch.object(work, "_looks", False))  # a `status` of another test in this process only looked
        work._on_github.cache_clear()
        self.addCleanup(work._on_github.cache_clear)

    def gh(self, root, *args):
        if "merged" in args:
            return json.dumps([{"headRefOid": self.merged[name]} for name in self.merged if name == args[args.index("--head") + 1]])
        return json.dumps([{"number": 7}] if (args[4], args[5]) in self.open else [])

    def clean(self, **more):
        with mock.patch.object(work, "_gh", self.gh):
            return super().clean(**more)

    def test_a_branch_with_an_open_pull_request_stays(self):
        for name in ("m1-part-one", "m2-part-two", "m3-part-three"):
            self.built(name)
        self.open = {("--head", "m1-part-one"), ("--base", "m2-part-two")}
        self.assertEqual(self.why(), {"m1-part-one": "pull request 7 is open", "m2-part-two": "pull request 7 is open"})
        self.assertEqual(self.there(), {"main", "dev", "m1-part-one", "m2-part-two"})

    def test_when_nobody_can_say_whether_one_is_open_it_stays(self):
        self.built("m1-part-one")
        self.built("m2-part-two", pushed=False)
        def silent(root, *args):
            raise ConnectionError("no answer")
        for gh, words in ((lambda root, *args: None, "gh is missing or not logged in"), (silent, "it cannot be judged: no answer")):
            with mock.patch.object(self, "gh", gh):
                why = self.why()
            self.assertEqual(list(why), ["m1-part-one"])
            self.assertIn(words, why["m1-part-one"])
        self.git(self.dev, "config", "remote.origin.url", "git@example.com:server.git")
        self.assertIn("only GitHub can be asked", self.why()["m1-part-one"])

    def test_a_squashed_branch_goes_only_when_github_merged_its_last_commit(self):
        tip = self.built("m1-part-one", merged=False)
        self.merged = {"m1-part-one": self.git(self.dev, "rev-parse", "main").strip()}
        self.assertIn("no pull request is known that squashed them", self.why()["m1-part-one"])
        work._on_github.cache_clear()
        work._lock_path(self.dev / "overlord/tooling/info.md").with_suffix(".github").unlink()  # the answer that is kept for some minutes
        self.merged = {"m1-part-one": tip}
        self.assertEqual(self.names(self.clean()), {"m1-part-one", "origin/m1-part-one"})
        self.assertIn(f"branch m1-part-one · {tip}", self.log())
        self.assertEqual(self.there(), {"main", "dev"})


    def test_a_squashed_branch_that_a_folder_uses_stays_here_and_on_the_server(self):
        for name in ("m1-part-one", "m2-part-two"):
            self.merged[name] = self.built(name, merged=False)
        self.write(self.dev, "src/m1-part-one.txt", "squashed")
        self.commit(self.dev, "Squashed")
        place = self.worktree("m1-part-one")
        self.git(place, "rebase", "dev", fails=True)  # it stops at a conflict, and git lists no folder for the branch
        log = cleanup._log
        def meanwhile(root, one, *more):
            if one.name == "m2-part-two" and not more:  # after the look another session opens it
                self.git(self.dev, "worktree", "add", "-q", str(self.base / "elsewhere"), "m2-part-two")
            log(root, one, *more)
        with mock.patch.object(cleanup, "_log", meanwhile):
            stays = {one["name"]: one["why"] for one in self.clean()["stays"]}
        self.assertEqual(set(stays), {"m1-part-one", "m2-part-two"})
        self.assertIn("../project-m1-part-one, the folder of M1, is still there", stays["m1-part-one"])
        self.assertIn("git refuses: cannot delete branch 'm2-part-two'", stays["m2-part-two"])
        self.assertEqual((self.here(), self.there()), ({"main", "dev", "m1-part-one", "m2-part-two"},) * 2)
        self.write(place, "src/m1-part-one.txt", "both")
        self.git(place, "add", "-A")
        self.git(place, "-c", "core.editor=true", "rebase", "--continue")
        self.assertEqual(self.git(place, "branch", "--show-current").strip(), "m1-part-one")


class Folders(Finished):
    def test_the_worktree_of_a_merged_module_goes_with_its_branch(self):
        self.built("m1-part-one")
        place = self.worktree("m1-part-one")
        for name in ("node_modules/x/index.js", "src/__pycache__/a.pyc", "overlord/docs/time.md", ".coverage"):
            self.write(place, name, "1")
        found = self.clean()
        self.assertEqual(self.names(found), {"../project-m1-part-one", "m1-part-one"}, found)
        self.assertFalse(place.exists())
        self.assertNotIn("m1-part-one", self.git(self.dev, "worktree", "list") + self.git(self.dev, "branch"))

    def test_the_branch_of_a_module_stays_as_long_as_its_folder(self):
        for name in ("m1-part-one", "m1-fix"):
            self.built(name)
        place = self.worktree("m1-part-one")
        self.git(place, "switch", "-q", "m1-fix")  # a repair in the module's folder
        self.write(place, "note.md", "mine")
        self.assertNotIn("m1-part-one", [one["name"] for one in cleanup.brief(self.dev, self.items(), work._lines(self.dev))["things"]])
        self.assertIn("../project-m1-part-one, the folder of M1, is still there", self.why()["m1-part-one"])
        (place / "note.md").unlink()
        self.clean()
        self.assertNotIn("m1-part-one", self.git(self.dev, "worktree", "list") + self.git(self.dev, "branch"))

    def test_a_worktree_with_anything_that_could_be_missed_stays_and_so_does_its_branch(self):
        cases = (("one", "note.md", "not committed: note.md"), ("two", "package.json", "not committed: package.json"), ("three", ".env", "git ignores .env, which may be nowhere else"),
                 ("four", "data.log", "git ignores data.log"), ("five", "node_modules/mine/.git/HEAD", "it holds a git repository: node_modules/mine"), ("six", "dist/.env.local", "it holds .env.local"),
                 ("seven", "dist/shop.sqlite3", "it holds shop.sqlite3"), ("eight", "target/x", "git ignores target/"))  # nothing says how target is made
        self.git(self.dev, "config", "status.showUntrackedFiles", "no")
        for n, (word, name, _) in enumerate(cases, 1):
            self.built(f"m{n}-part-{word}")
            self.write(self.worktree(f"m{n}-part-{word}"), name, "mine")
        before, why = self.here(), self.why()
        self.assertEqual(self.here(), before)
        for n, (word, name, said) in enumerate(cases, 1):
            place = f"../project-m{n}-part-{word}"
            self.assertIn(said, why[place])
            self.assertEqual(why[place[11:]], f"it is open in {place}")
            self.assertEqual((self.dev / place / name).read_text(encoding="utf-8"), "mine")

    def test_what_git_cannot_say_or_refuses_stays(self):
        places = {}
        for n, word in enumerate(WORDS[:7], 1):
            self.built(f"m{n}-part-{word}")
            places[n] = self.worktree(f"m{n}-part-{word}")
        for n, option in ((1, "--skip-worktree"), (2, "--assume-unchanged")):
            self.git(places[n], "update-index", option, "package.json")
            self.write(places[n], "package.json", "mine")
        self.git(self.dev, "worktree", "remove", "--force", str(places[3]))  # by hand, and something else in its place
        self.git(self.dev, "worktree", "add", "-q", str(places[3]), "m3-part-three")
        cleanup.apart.remove(places[3])
        self.git(self.dev, "clone", "-q", ".", str(places[3]))
        self.commit(places[3], "Only here")
        places[4].rename(self.base / "moved")
        self.git(self.dev, "worktree", "lock", str(places[5]))
        self.write(places[6], "dist/index.js", "1")
        (self.dev / "dist").symlink_to(places[6] / "dist", target_is_directory=True)
        (places[7] / "node_modules").mkdir()
        (places[7] / "node_modules/out").symlink_to(self.base / "outside", target_is_directory=True)
        why = self.why()
        for n, said in ((1, "whether package.json changed"), (2, "whether package.json changed"), (3, "git's worktree is not there"), (4, "git's worktree is not there"), (5, "it is locked"),
                        (6, "dist leads into it"), (7, "it holds a link: out")):
            self.assertIn(said, why[f"../{places[n].name}"], n)
            self.assertIn(places[n].name[8:], self.here())
        self.assertEqual([place.exists() for place in places.values()], [True] * 3 + [False] + [True] * 3)
        self.assertEqual(self.git(places[3], "log", "-1", "--format=%s").strip(), "Only here")
        self.assertEqual(self.git(self.dev, "worktree", "list").count("project-m4-part-four"), 1)
        with mock.patch.object(cleanup, "_worktree", lambda *args: ("", 0)):  # what this tool overlooks, git refuses
            found = {one["name"]: one["why"] for one in self.clean()["stays"]}
        self.assertIn("git refuses: validation failed", found[f"../{places[3].name}"])
        self.assertIn("git refuses: cannot remove a locked working tree", found[f"../{places[5].name}"])

    @unittest.skipIf(os.name == "nt", "Windows refuses by itself")
    def test_what_a_program_or_a_container_uses_stays(self):
        self.built("m1-part-one")
        place, tried = self.worktree("m1-part-one"), self.scratch("M2")
        self.write(tried, "copy/a.py", "1")
        with self.program(place / "src"), self.program(tried / "copy", at=self.base):
            why = self.why()
        self.assertEqual((why["../project-m1-part-one"], why[str(tried)]), ("a program uses it", "a program uses it"))
        read = Path.read_text
        def mounted(file, *args, **more):
            other = file.name == "mountinfo" and file.parent.name.isdigit()
            return read(file, *args, **more) + f"9 9 0:9 /@home/{place.parent.name}/{place.name} /app rw - btrfs x rw\n" * other
        with mock.patch.object(Path, "read_text", mounted):
            self.assertEqual(self.why()["../project-m1-part-one"], "a container uses it")
        self.assertTrue((place / "src").is_dir())
        with mock.patch.object(cleanup.sys, "platform", "darwin"), mock.patch.object(cleanup.subprocess, "run", self.without("lsof")):
            self.assertIn("nobody can say", self.why()["../project-m1-part-one"])
        self.assertEqual(self.names(self.clean()), {"../project-m1-part-one", "m1-part-one"})

    def without(self, program):
        run = subprocess.run
        def missing(command, *args, **more):
            if command[0] == program:
                raise FileNotFoundError(program)
            return run(command, *args, **more)
        return missing


class Scratch(Finished):
    def test_scripts_logs_and_what_a_commit_has_go(self):
        place = self.scratch("M1")
        self.write(self.dev, "docs/plan.md", "Old.\n")
        self.commit(self.dev, "Plan")
        self.write(place, "copy/docs/plan.md", "Old.\n")
        self.write(self.dev, "docs/plan.md", "New.\n")
        self.commit(self.dev, "Plan again")
        self.write(place, "copy/src/shared.py", "planted = 1\n")
        self.write(place, "run.log", "1\n")
        self.write(place, "copy/.env.example", "KEY=\n")
        for name in ("node_modules/x", ".pytest_cache", ".venv/lib/x"):
            self.write(place, f"copy/{name}/README.md", "A tool wrote this.\n")
        self.assertEqual(self.names(self.clean()), {str(place)})
        self.assertFalse(place.exists())

    def test_with_anything_else_in_it_the_whole_folder_stays_and_is_named(self):
        words = {}
        for module, name, text, said in (("M1", "report.md", "limit is 80", "no commit has report.md"), ("M2", "copy/.git/HEAD", "ref", "it holds a git repository: copy/.git"),
                                         ("M3", "bare/HEAD", "ref", "it holds a git repository: bare/objects"), ("M4", "link", "", "it holds a link: link"), ("M5", "staged.md", "Mine.", "no commit has staged.md"),
                                         ("M6", "copy/.env", "KEY=1", "it holds copy/.env"), ("M7", "junction/mine.py", "mine", "it holds a link: junction"), ("M8", "a.py", "1", "")):
            place = self.scratch(module)
            words[str(place)] = said
            if name == "link":
                (place / name).symlink_to(self.base)
            else:
                self.write(place, name, text)
        (self.scratch("M3") / "bare/objects").mkdir()
        self.write(self.dev, "docs/limits.md", "limit is 8000\n")
        self.commit(self.dev, "Limits")
        self.git(self.dev, "hash-object", "-w", str(self.scratch("M5") / "staged.md"))  # git holds it, no commit does
        link = apart.link
        with mock.patch.object(apart, "link", lambda one: Path(one).name == "junction" or link(one)):  # as Windows has them
            why = self.why()
        self.assertEqual({name for name in words if not Path(name).exists()}, {str(self.scratch("M8"))} - {str(self.scratch("M8"))} | {name for name, said in words.items() if not said})
        for name, said in words.items():
            self.assertIn(said, why.get(name, ""), name)
        self.assertTrue((self.scratch("M7") / "junction/mine.py").is_file())

    def test_what_was_changed_or_read_in_the_last_day_stays(self):
        place, words = self.scratch("M1"), "something in it was used in the last day"
        self.write(place, "a.py", "1")
        file = place / "a.py"
        os.utime(file, (0, 0))  # unpacked just now, with the dates of long ago
        with mock.patch.object(cleanup, "time", time):
            self.assertEqual(self.why(), {str(place): words})
        os.utime(file, (time.time() + 30 * cleanup.DAY - 60, file.stat().st_mtime))  # read a minute ago, by the clock of these tests
        self.assertEqual(self.why(), {str(place): words})
        os.utime(file, (time.time(), file.stat().st_mtime))
        self.assertEqual(self.names(self.clean()), {str(place)})

    def test_one_that_a_link_of_the_project_leads_into_stays(self):
        place = self.scratch("M1")
        self.write(place, "data/a.csv", "1")
        (self.dev / "data").symlink_to(place / "data", target_is_directory=True)
        self.assertEqual(self.why(), {str(place): "data leads into it"})
        self.assertTrue((self.dev / "data/a.csv").is_file())

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "getuid") or os.getuid() == 0, "needs a folder that this user cannot read")
    def test_one_that_cannot_be_judged_keeps_only_itself(self):
        one, two = self.scratch("M1"), self.scratch("M2")
        self.write(one, "locked/note.md", "Mine.")
        (one / "locked").chmod(0)
        self.addCleanup((one / "locked").chmod, 0o700)
        found = self.clean()
        self.assertEqual(self.names(found), {str(two)})
        self.assertIn("it cannot be judged", found["stays"][0]["why"])
        (one / "locked").chmod(0o700)
        (one / "locked/note.md").chmod(0)
        self.assertIn("it cannot be judged: git says", self.clean()["stays"][0]["why"])
        with mock.patch.object(apart, "mounts", lambda: [("/", "ext4"), (f"{os.path.realpath(one)}/data", "ext4")]):
            self.assertIn("is mounted in it", self.clean()["stays"][0]["why"])

    def test_that_of_an_unfinished_module_or_with_a_branch_left_stays(self):
        self.built("m3-part-three", merged=False)
        nine, three = self.scratch("M9"), self.scratch("M3")
        why = self.why()
        self.assertEqual((why[str(nine)], why[str(three)]), ("M9 is not finished", "the branch m3-part-three is still there"))
        self.assertTrue(nine.is_dir() and three.is_dir())

    def test_two_projects_in_one_repository_have_their_own(self):
        other = self.dev / "web"
        workspace.make_workspace(other)
        self.write(other, "overlord/docs/roadmap.md", BOARD.replace("### [x] M1 Part one | depends: none | signoff: 2026-12-01 |", "### [ ] M1 Part one | depends: none |"))
        self.commit(self.dev, "Two projects")
        mine, theirs = self.scratch("M1"), Path(cleanup.scratch(other, "M1"))
        self.assertEqual(self.names(self.clean()), {str(mine)})
        self.assertTrue(theirs.is_dir())
        self.git(self.dev, "branch", "m9-part-nine", "dev")
        self.assertEqual(cleanup._name(self.worktree("m9-part-nine") / "web"), cleanup._name(other))

    @unittest.skipIf(os.name == "nt", "Windows has other rights")
    def test_a_link_or_a_folder_that_others_can_read_is_not_overlords(self):
        place, outside = self.scratch("M1"), self.base / "outside"
        self.write(outside, "mine.txt", "mine")
        (place.parent / "m2").symlink_to(outside, target_is_directory=True)
        (place.parent / "m3").mkdir()
        (place.parent / "m3").chmod(0o755)
        self.assertEqual(self.names(self.clean()), {str(place)})
        self.assertTrue((outside / "mine.txt").is_file() and (place.parent / "m3").is_dir())

    def test_a_module_has_one_folder_whatever_the_temporary_folder_of_a_session(self):
        first, other = self.scratch("M9"), self.base / "session"
        (other / "opencode").mkdir(parents=True)
        def there(module, **env):
            with mock.patch.object(tempfile, "tempdir", str(other)), mock.patch.dict(os.environ, env):
                return self.scratch(module)
        for env in ({}, {"OPENCODE": "1"}):
            self.assertEqual(there("M9", **env), first)
        opened = there("M8", OPENCODE="1")  # OpenCode began this one, in the folder that it opens without a question
        self.assertEqual(opened.parents[1], other / "opencode")
        self.assertEqual(there("M8"), opened)
        old = other / first.parent.name / "m7"  # as a version before made it
        old.mkdir(mode=0o700, parents=True)
        old.parent.chmod(0o700)
        self.assertEqual(there("M7"), old)
        with mock.patch.object(tempfile, "tempdir", str(other)):
            self.assertEqual({*cleanup._scratches(self.dev)}, {first, opened, old})
        with mock.patch.object(apart, "make", lambda place, make=apart.make: other in Path(place).parents and make(place)):  # a sandbox opens only its own
            self.assertEqual(there("M6"), other / first.parent.name / "m6")

    def clone(self, module, name="copy"):
        place = self.scratch(module) / name
        self.git(self.base, "clone", "-q", str(self.dev), str(place))
        return place

    def asked(self, **more):
        return {one["name"]: one["why"] for one in self.clean(**more).get("asks", [])}

    def test_a_clone_goes_with_a_yes_and_is_asked_about_once(self):
        place = self.clone("M1").parent
        found = self.clean()
        self.assertEqual([(one["name"], one["why"]) for one in found["asks"]], [(str(place), "it holds a git repository. The project has its commits, or they came from a server, and the other files in it are in a commit too, or git ignores them")])
        self.assertIn("size", found["asks"][0])
        self.assertIn(f"cleanup --approved --file {place}", found["next_action"])
        self.assertNotIn("nobody can bring it back", found["next_action"])
        self.assertTrue(place.is_dir())
        for days in (0, 40):
            with mock.patch.object(cleanup, "datetime", self.later(days)):
                self.assertNotIn("asks", self.clean())
                self.assertNotIn("cleanup_due", self.ok("resume", self.dev))
        self.assertEqual(self.names(self.clean(approved=True, files=[str(place)])), {str(place)})
        self.assertFalse(place.exists())

    def later(self, days):
        class Later(cleanup.datetime):
            @classmethod
            def now(cls, tz=None):
                return super().now(tz) + cleanup.timedelta(days=days)
        return Later

    def test_work_that_is_nowhere_else_is_named(self):
        self.write(self.dev, ".gitignore", self.read(".gitignore", self.dev) + "\n*.key\n.env\n")
        self.commit(self.dev, "Ignore")
        words, lost = {}, "it may hold work that is nowhere else: "
        def case(module, said):
            place = self.clone(module)
            words[str(place.parent)] = said and lost + said
            return place
        one = case("M1", "1 commit, src/new.py in copy")
        self.write(one, "src/shared.py", "own = 1\n")
        self.commit(one, "Own")
        self.write(one, "src/new.py", "own = 2\n")
        two = case("M2", "a.py, b.py, c.py, 2 more files in copy; plan.md")
        for name in "abcde":
            self.write(two, f"{name}.py", f"{name} = 1\n")
        self.write(two.parent, "plan.md", "Mine.")
        three = case("M3", "")  # what was tried there and then came into the project
        self.write(three, "src/tried.py", "tried = 1\n")
        self.write(self.dev, "src/tried.py", "tried = 1\n")
        self.commit(self.dev, "Tried")
        four = case("M4", "1 commit in tree")  # a worktree of the project itself
        cleanup.apart.remove(four)
        self.git(self.dev, "worktree", "add", "-q", "--detach", str(four.parent / "tree"), "dev")
        self.write(four.parent / "tree", "src/shared.py", "own = 4\n")
        self.commit(four.parent / "tree", "Own")
        five = case("M5", "")
        self.write(five, ".env", "KEY=1")
        found = self.clean()
        asked = {one["name"]: one["why"] for one in found["asks"]}
        self.assertEqual({name: why for name, why in asked.items() if why.startswith(lost)}, {name: why for name, why in words.items() if why})
        self.assertIn("The project has its commits, or they came from a server", asked[str(three.parent)])
        self.assertEqual(self.names_why(found), {str(five.parent): "it holds copy/.env"})
        self.assertIn("nobody can bring it back, and advise to keep it", found["next_action"])
        self.assertEqual(self.names(self.clean(approved=True, files=[str(four.parent)])), {str(four.parent)})  # asked about above
        self.assertNotIn("m4", self.git(self.dev, "worktree", "list"))
        self.assertTrue(one.is_dir() and two.is_dir())

    def whys(self):
        return {one["name"]: one["why"] for one in self.clean(dry=True).get("asks", [])}

    def test_a_yes_does_not_hold_for_what_was_made_after_the_question(self):
        for module, change in (("M1", lambda place: self.write(place, "src/later.py", "own = 1\n")), ("M2", lambda place: (self.write(place, "src/shared.py", "own = 1\n"), self.commit(place, "Own"))),
                               ("M3", lambda place: self.git(place, "tag", "mine")), ("M4", lambda place: self.write(place, "a.log", "ignored\n"))):
            with self.subTest(module):
                place = self.clone(module)
                self.assertEqual(self.names(self.clean(), "asks"), {str(place.parent)})
                change(place)
                again = self.clean(approved=True, files=[str(place.parent)])
                self.assertEqual((self.names(again), self.names(again, "asks")), (set(), set()))
                self.assertIn("Something in it changed since the question", again["next_action"])
                self.assertEqual(self.names(self.clean(approved=True, files=[str(place.parent)])), set())  # in the same breath: nobody was asked
                self.assertTrue(place.is_dir())
                self.assertEqual(self.names(self.clean(), "asks"), {str(place.parent)})
                self.assertEqual(self.names(self.clean(approved=True, files=[str(place.parent)])), {str(place.parent)})

    def test_a_yes_that_nobody_asked_for_is_asked_first(self):
        place = self.clone("M1").parent
        for _ in range(2):
            self.assertEqual(self.names(self.clean(approved=True, files=[str(place)])), set())
        self.assertEqual(self.names(self.clean(), "asks"), {str(place)})
        self.assertEqual(self.names(self.clean(approved=True, files=[str(place)])), {str(place)})

    def test_a_repository_that_a_folder_elsewhere_works_with_stays(self):
        place, tree = self.clone("M1"), self.base / "elsewhere"
        self.git(place, "worktree", "add", "-q", "--detach", str(tree))
        self.write(tree, "src/shared.py", "own = 1\n")
        self.commit(tree, "Own")
        found = self.clean()
        self.assertEqual(self.names_why(found), {str(place.parent): "../elsewhere is a worktree of a git repository in it"})
        self.assertNotIn("asks", found)
        self.assertEqual(self.names(self.clean(approved=True, files=[str(place.parent)])), set())
        self.git(tree, "status")

    def test_work_in_the_corners_of_a_repository_is_named(self):
        lost = "it may hold work that is nowhere else: "
        one = self.clone("M1")  # staged, and gone from the disk
        self.write(one, "src/new.py", "own = 1\n")
        self.git(one, "add", "-A")
        (one / "src/new.py").unlink()
        two = self.clone("M2")  # only a log of git still names it
        self.write(two, "src/shared.py", "own = 2\n")
        self.commit(two, "Own")
        self.git(two, "reset", "-q", "--hard", "HEAD~1")
        self.git(self.base, "init", "-q", str(self.base / "library"))
        self.write(self.base / "library", "README.md", "A library.\n")
        self.commit(self.base / "library", "Library")
        three = self.clone("M3")  # a submodule that was taken out, with a commit of its own
        self.git(three, "-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(self.base / "library"), "lib")
        self.write(three / "lib", "own.txt", "Mine.\n")
        self.commit(three / "lib", "Own")
        self.git(three, "submodule", "--quiet", "deinit", "-f", "lib")
        self.git(three, "reset", "-q", "--hard")
        four = self.clone("M4")  # staged, and the file says again what dev has
        self.write(four, "src/shared.py", "own = 4\n")
        self.git(four, "add", "-A")
        self.write(four, "src/shared.py", self.read("src/shared.py", self.dev))
        self.assertEqual(self.whys(), {str(one.parent): lost + "src/new.py in copy", str(two.parent): lost + "1 commit in copy",
                                       str(three.parent): lost + "2 commits in copy/.git/modules/lib", str(four.parent): lost + "src/shared.py in copy"})

    def test_what_a_server_has_is_no_work_of_its_own(self):
        place = self.scratch("M1") / "library"
        self.git(self.base, "init", "-q", str(self.base / "library"))
        self.write(self.base / "library", "README.md", "A library.\n")
        self.commit(self.base / "library", "Library")
        self.git(self.base, "clone", "-q", str(self.base / "library"), str(place))
        self.assertIn("1 commit in library", self.clean(dry=True)["asks"][0]["why"])  # it came from a folder that may go too
        log = place / ".git/logs/HEAD"
        before = log.read_text(encoding="utf-8")
        for url, came, own in (("https://example.org/library.git", "", True),  # changed later: that server never gave a commit
                               ("https://example.org/library.git", "https://example.org/library.git", False), ("git@example.org:library.git", "example.org:library.git", False),
                               ("https://me:secret@example.org/library", "https://example.org/library.git", False), ("file:///gone/library", "file:///gone/library", True)):
            self.git(place, "remote", "set-url", "origin", url)
            log.write_text(re.sub(r"clone: from .+", lambda _: f"clone: from {came}", before) if came else before, encoding="utf-8")
            self.assertEqual("nowhere else" in self.clean(dry=True)["asks"][0]["why"], own, (url, came))
        self.git(self.base, "init", "-q", "--bare", str(self.scratch("M2") / "server.git"))
        self.git(self.base, "init", "-q", str(self.scratch("M3") / "empty"))
        self.assertEqual([one["why"].split(":")[0] for one in self.clean(dry=True)["asks"]][1:], ["it holds a git repository. The project has its commits, or they came from a server, and the other files in it are in a commit too, or git ignores them"] * 2)

    def test_each_step_and_each_hunter_and_reviewer_gets_the_folder_of_the_module(self):
        self.assertEqual(self.ok("resume", self.dev)["scratch"], str(self.scratch("M9")))
        for action in ("hunt", "review"):
            self.assertEqual(cleanup.scratch(self.dev, "M1"), self.do(action, self.dev, item="M1").get("reviewer", {}).get("scratch"), action)


class Builds(Finished):
    def test_an_unused_build_goes_only_when_the_user_says_so(self):
        self.old("target")
        self.old("node_modules")
        self.write(self.dev, "Cargo.toml", "")
        found = self.clean()
        self.assertEqual((found["cleaned"], self.names(found, "asks")), ("Nothing to remove.", {"target", "node_modules"}))
        self.assertIn("cleanup --approved --file node_modules --file target.", found["next_action"])
        self.assertNotIn("asks", self.clean())  # once is enough
        self.assertEqual(self.ok("status", self.dev)["cleanup"]["things"], [{"kind": "build", "name": name, "size": "10 MB"} for name in ("node_modules", "target")])
        for more in ({"approved": True}, {"files": ["target"]}):  # it takes a yes, and a name
            self.assertEqual(self.clean(**more)["cleaned"], "Nothing to remove.")
        with mock.patch.object(apart, "link", lambda one: Path(one).name == "target"):  # a junction of Windows
            self.assertIn("There is no target to clean up", self.clean(approved=True, files=["target"])["error"])
        self.assertEqual(self.clean(approved=True, files=["target"])["cleaned"], "Removed 1 build: 10 MB. The list is in overlord/docs/cleaned.md.")
        self.assertEqual([(self.dev / name).exists() for name in ("target", "node_modules")], [False, True])
        self.assertIn("There is no x to clean up", self.clean(approved=True, files=["x"])["error"])

    def test_a_build_that_somebody_could_miss_stays_even_when_asked_for(self):
        self.old("dist", days=3)
        self.old("target")  # nothing says how it is made
        self.old("build")  # git does not ignore it
        self.old("kept")
        (self.dev / "node_modules").symlink_to(self.dev / "kept", target_is_directory=True)
        cases = {"dist": "used less than 14 days ago"}
        for name, inner, said in (("one", ".git", "it holds a git repository: .git"), ("two", "mine/.git/HEAD", "it holds a git repository"), ("three", "a/.env", "it holds a/.env"), ("four", "shop.db", "it holds shop.db")):
            self.old(f"{name}/dist")
            self.write(self.dev, f"{name}/package.json", "{}")
            self.write(self.dev, f"{name}/dist/{inner}", "gitdir: x")
            cases[f"{name}/dist"] = said
        self.old("five/dist")
        self.write(self.dev, "five/package.json", "{}")
        (self.dev / "five/dist/out").symlink_to(self.base)
        cases["five/dist"] = "it holds a link: out"
        self.old("six/.venv")
        self.write(self.dev, "six/pyproject.toml", "")
        self.write(self.dev, "six/.venv/pyvenv.cfg", "")
        (self.dev / "six/.venv/bin").mkdir()
        (self.dev / "six/.venv/bin/python3").symlink_to(sys.executable)
        with (self.dev / ".gitignore").open("a", encoding="utf-8") as file:
            file.write(".venv/\n")
        why = self.why(approved=True, files=[*cases, "six/.venv", "target", "build", "node_modules"])
        self.assertEqual(set(why), set(cases))
        for name, said in cases.items():
            self.assertIn(said, why[name])
        self.assertEqual([(self.dev / name).exists() for name in (*cases, "target", "build", "node_modules", "six/.venv")], [True] * 9 + [False])
        self.assertTrue(Path(sys.executable).exists())

    def test_a_running_check_or_program_keeps_the_builds(self):
        self.old("node_modules")
        yes = {"approved": True, "files": ["node_modules"]}
        with work._lock(self.dev / "overlord/tooling/info.md"):
            self.assertEqual(self.clean(**yes)["stays"][0]["why"], "a check is running")
        if os.name != "nt":
            with self.program(self.dev / "node_modules"):
                self.assertEqual(self.clean(**yes)["stays"][0]["why"], "a program uses it")
        self.assertTrue((self.dev / "node_modules").is_dir())
        self.assertEqual(self.names(self.clean(**yes)), {"node_modules"})


class Runs(Finished):
    def test_the_settings(self):
        self.built("m1-part-one")
        self.old("node_modules")
        for text, said in (("{", "no valid JSON"), ("[1]", "no valid JSON"), ('{"build": "ask"}', "not one of its settings"), ('{"builds": "auto"}', 'builds in overlord/_config/cleanup.json is "auto", not ask or off'),
                           ('{"unused_days": 0}', "not a number from 1"), ('{"unused_days": true}', "not a number from 1")):
            self.write(self.dev, cleanup.FILE, text)
            with self.assertRaisesRegex(ValueError, re.escape(said)):
                self.clean()
            self.assertIn(said, self.ok("status", self.dev)["cleanup"]["error"])
        self.settings(finished_modules="off", builds="off")
        self.assertEqual(self.clean(approved=True), {"cleaned": "Nothing to remove."})
        self.settings(finished_modules="ask")
        self.worktree("m1-part-one")
        self.assertEqual(self.names(self.clean(), "asks"), {"../project-m1-part-one", "m1-part-one", "node_modules"})
        self.assertIn("m1-part-one", self.here())
        (self.dev / cleanup.FILE).unlink()
        found = self.clean()
        self.assertEqual(self.names(found), {"../project-m1-part-one", "m1-part-one"})
        self.assertIn("ask_once", found)
        self.assertTrue((self.dev / "node_modules").is_dir())

    def test_a_dry_run_changes_nothing(self):
        self.built("m2-part-two")
        self.clean()
        self.settings(server_branches="auto")
        self.built("m1-part-one")
        self.worktree("m1-part-one")
        self.scratch("M1")
        state = lambda: sorted((str(one), one.lstat().st_mtime_ns) for one in self.base.rglob("*") if ".git" not in one.parts and one.name != "server.git")  # noqa: E731
        before = state(), self.here(), self.there()
        found = self.clean(dry=True)
        self.assertEqual({one["kind"] for one in found["goes"]}, {"branch", "worktree", "scratch folder", "server branch"})
        self.assertEqual((state(), self.here(), self.there()), before)

    def test_it_waits_while_a_module_is_built_here_unless_the_user_asks(self):
        self.built("m1-part-one")
        self.git(self.dev, "switch", "-q", "-c", "m9-part-nine")
        with mock.patch.object(work, "_pending", lambda text, path, **more: {"step": "3.4", "item": "M9.1.1"}):
            self.assertIn("M9 is being built here", self.clean()["next_action"])
            self.assertIn("m1-part-one", self.here())
            self.assertEqual(self.names(self.clean(approved=True)), {"m1-part-one"})

    def test_it_runs_only_in_the_projects_own_folder_and_only_with_git(self):
        self.built("m1-part-one")
        self.git(self.dev, "branch", "m9-part-nine", "dev")
        place = self.worktree("m9-part-nine")
        self.assertEqual(Path(self.ok("cleanup", place)["next_action"].split("own folder: ")[1]), self.dev)
        self.assertIn("m1-part-one", self.here())
        info = workspace.make_workspace(self.base / "plain")
        workspace.set_cursor(info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan.")
        self.write(self.base / "plain", "overlord/docs/roadmap.md", BOARD)
        kept = Path(cleanup.scratch(self.base / "plain", "M1"))
        self.assertIn("Without git", self.ok("cleanup", self.base / "plain")["next_action"])
        self.assertTrue(kept.is_dir())

    def test_only_one_session_cleans_at_a_time(self):
        self.built("m1-part-one")
        with cleanup._alone(self.dev), self.assertRaisesRegex(BlockingIOError, "Another session is cleaning"):
            self.clean()
        self.assertEqual(self.names(self.clean()), {"m1-part-one"})

    def test_a_cut_in_the_middle_loses_nothing_and_the_next_run_goes_on(self):
        tip = self.built("m1-part-one")
        self.built("m2-part-two")
        with mock.patch.object(cleanup, "_take", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.clean()
        self.assertIn(f"branch m1-part-one · {tip}", self.log())  # written before it goes
        self.assertEqual(self.names(self.clean()), {"m1-part-one", "m2-part-two"})

    def test_status_says_what_could_go_without_a_look_into_any_folder(self):
        self.built("m1-part-one")
        self.worktree("m1-part-one")
        self.built("m2-experiment")
        self.git(self.dev, "branch", "m4-fix", "dev")
        place = self.scratch("M3")
        with mock.patch.object(cleanup, "_look", side_effect=AssertionError), mock.patch.object(cleanup, "_run", side_effect=AssertionError):
            found = self.ok("status", self.dev)["cleanup"]
        self.assertEqual(found, {"finished_modules": "auto", "server_branches": "ask", "builds": "ask", "things": [
            {"kind": "worktree", "name": "../project-m1-part-one"}, {"kind": "branch", "name": "m1-part-one"}, {"kind": "scratch folder", "name": str(place)}]})
        self.assertEqual(self.ok("resume", self.dev)["cleanup_due"], f"Finished modules left ../project-m1-part-one and 2 more. Run {cleanup.COMMAND}.")
        self.write(self.base / "project-m1-part-one", "note.md", "new")
        self.clean()
        found = self.ok("status", self.dev)["cleanup"]
        self.assertEqual(found["things"][0], {"kind": "worktree", "name": "../project-m1-part-one", "stays": "not committed: note.md"})
        self.assertIn("Removed 1 scratch folder", found["last"]["said"])
        self.assertNotIn("cleanup_due", self.ok("resume", self.dev))  # it has just been looked at


@unittest.skipIf(os.name == "nt", "Windows has other rights")
class Remove(unittest.TestCase):
    def test_read_only_folders_go_and_nothing_outside_changes(self):
        base = Path(work.tempfile.mkdtemp())
        for folder in ("outside", "gone/locked"):
            (base / folder).mkdir(parents=True)
            (base / folder / "file").write_text("1", encoding="utf-8")
        os.link(base / "outside/file", base / "gone/locked/same")
        (base / "gone/locked/link").symlink_to(base / "outside", target_is_directory=True)
        for name, mode in (("outside/file", 0o400), ("outside", 0o500), ("gone/locked", 0o500)):
            (base / name).chmod(mode)
        base.chmod(0o750)
        apart.remove(base / "gone")
        self.assertFalse((base / "gone").exists())
        self.assertEqual([oct((base / name).stat().st_mode & 0o777) for name in ("", "outside", "outside/file")], ["0o750", "0o500", "0o400"])
        (base / "outside").chmod(0o700)


class Containers(Finished):
    """What a module started goes with it: its test databases ran for days, and held its folder."""

    def setUp(self):
        super().setUp()
        self.boxes, self.pods, self.removed, real = [], [], [], cleanup._run
        run = lambda root, *command, **more: self.engine(*command[1:]) if command[0] == "podman" else real(root, *command, **more)  # noqa: E731
        for patch in (mock.patch.object(cleanup, "_run", run), mock.patch.object(cleanup, "engines", lambda: ["podman"]), mock.patch.object(cleanup, "_connected", lambda pid: self.connected)):
            patch.start()
            self.addCleanup(patch.stop)
        self.connected, self.name = False, cleanup._name(self.dev)

    def engine(self, *words):
        """What podman says and does, for these containers."""
        pods, words = words[0] == "pod", [word for word in words if word != "pod"]
        some = self.pods if pods else self.boxes
        if words[0] == "ps":
            label = words[words.index("--filter") + 1].removeprefix("label=").split("=") if "--filter" in words else []
            of = lambda one: (one["Labels"] if pods else one["Config"]["Labels"]) or {}  # noqa: E731
            return "\n".join(one["Id"] for one in some if not label or of(one).get(label[0]) == label[1]), ""
        found = [one for one in some if one["Id"] in words]
        if pods and words[0] == "inspect":
            found = [{**one, "Containers": [{"Id": box["Id"]} for box in self.boxes if box["Pod"] == one["Id"]] + one.get("Containers", []), "InfraContainerID": f"{one['Id']}-infra"} for one in found]
        if words[0] == "rm" and found:
            self.assertEqual(words[1:-1], ["--force"] if pods else ["--force", "--volumes"])
            some.remove(found[0])
            self.removed.append(found[0]["Name"])
        return (json.dumps(found), "") if found else (None, "no such thing")

    def box(self, name, module="", project=None, pod="", volumes=(), at="", infra=False, **state):
        labels = {"overlord.project": project or self.name, "overlord.module": module} if module else {}
        self.boxes.append({"Id": f"id-{name}", "Name": name, "Pod": pod and f"id-{pod}", "IsInfra": infra, "State": {"Running": True, "Pid": 1, **state},
                           "Mounts": [{"Type": "volume", "Name": one} for one in volumes], "Config": {"Labels": {**labels, **({cleanup.COMPOSE: str(at)} if at else {})} or None}})

    def pod(self, name, module="", project=None, at=""):
        self.pods.append({"Id": f"id-{name}", "Name": name, "Labels": {"overlord.project": project or self.name, "overlord.module": module} if module else None})
        self.box(f"{name}-infra", module, project, pod=name, infra=True, at=at)  # podman gives it the labels of the pod

    def test_what_carries_the_label_of_a_merged_module_goes_and_nothing_else(self):
        self.box("m1-pg", "M1", volumes=["a" * 64, "kept"])
        self.pod("m2-pod", "M2")
        self.box("m2-pg", "M2", pod="m2-pod")
        self.box("m9-pg", "M9")
        self.box("theirs", "M1", project="shop-12345678")
        self.box("the-users-own")
        done = self.clean()
        self.assertEqual(self.removed, ["m1-pg", "m2-pg", "m2-pod"])
        self.assertEqual(done["cleaned"], "Removed 1 container and 1 pod. The list is in overlord/docs/cleaned.md.")
        self.assertEqual({one["name"] for one in done.get("stays", [])}, set())
        self.assertEqual({one["name"]: one["why"] for one in self.clean(dry=True)["stays"]}, {"m9-pg": "M9 is not finished"})
        self.assertIn("container m1-pg", self.log())

    def test_they_stay_before_the_merge_while_a_check_runs_and_when_the_user_says_so(self):
        self.box("m1-pg", "M1")
        rm = work._roadmap(self.dev / "overlord/tooling/info.md")[1]
        things = lambda busy="", **config: [one.why for one in cleanup.look(self.dev, rm, work._lines(self.dev), {**cleanup.DEFAULTS, **config}, {}, None, None, busy)  # noqa: E731
                                            if one.kind == "container"]
        self.assertEqual(things("a check is running"), ["a check is running"])
        self.assertEqual((things(), things(finished_modules="off")), ([""], []))
        rm.in_dev = lambda module: False
        self.assertEqual(things(), ["M1 is not in dev yet"])
        self.settings(finished_modules="ask")
        self.assertEqual(self.names(self.clean(), "asks"), {"m1-pg"})
        self.assertEqual(self.removed, [])

    def test_without_a_label_only_what_nobody_uses_goes(self):
        self.built("m3-part-three")
        place = self.worktree("m3-part-three")
        self.box("m3-db", at=place, volumes=["b" * 64])
        self.box("m3-kept", at=place / "ops", volumes=["prices"])
        self.box("own", at=self.dev)
        self.box("m9-try", at=self.scratch("M9"))
        self.box("m4-try", at=self.scratch("M4") / "plan", Running=False)
        self.connected = True
        stays = self.why()
        self.assertEqual(self.removed, ["m4-try"])  # nobody is connected to what does not run
        self.assertEqual((stays["m3-db"], stays["m3-kept"]), ("it has no label of its module, and somebody is connected to it", "it has no label of its module, and keeps the volume prices"))
        self.assertNotIn("own", stays)
        self.connected = None
        self.assertIn("nobody can say here whether somebody is connected", self.why()["m3-db"])
        self.connected = False
        self.assertEqual(self.names(self.clean()), {"m3-db"})
        self.assertEqual([one["Name"] for one in self.boxes], ["m3-kept", "own", "m9-try"])

    def test_a_pod_without_a_label_is_one_thing(self):
        self.built("m3-part-three")
        place = self.worktree("m3-part-three")
        self.pod("m3-pod", at=place)
        self.box("m3-db", pod="m3-pod", at=place)
        self.box("other", pod="m3-pod", at=self.dev)
        self.clean()
        self.assertEqual(self.removed, [])  # somebody put another one into it
        self.boxes.pop()
        self.assertEqual(self.names(self.clean()), {"m3-pod"})
        self.assertEqual(self.removed, ["m3-db", "m3-pod"])

    def test_a_pod_stays_when_something_in_it_belongs_to_somebody_else(self):
        self.built("m3-part-three")
        place = self.worktree("m3-part-three")
        for more, whose in ((dict(module="M9"), "M9 is not finished"), (dict(module="M2"), "x belongs to M2"), (dict(module="M1", project="shop-12345678"), "x belongs to another project"),
                            (dict(), "nobody knows whose x is"), (dict(at=self.dev), "nobody knows whose x is")):
            for label in ("M1", ""):
                with self.subTest(more, label=label):
                    self.boxes, self.pods = [], []
                    self.pod("pod", label, at=place)
                    self.box("own", label, pod="pod", at=place)
                    self.box("x", pod="pod", **more)
                    self.assertIn(whose, self.why()["pod"])
                    self.assertEqual((self.removed, len(self.boxes), len(self.pods)), ([], 3, 1))

    def test_a_pod_of_somebody_else_stays_with_all_that_is_in_it(self):
        self.built("m3-part-three")
        place = self.worktree("m3-part-three")
        self.pod("theirs", "M1", project="shop-12345678")
        self.box("m3-db", pod="theirs", at=place)
        self.pod("own")
        self.box("m1-db", "M1", pod="own")
        self.pod("seen", "M2")
        self.pods[-1]["Containers"] = [{"Id": "id-that-no-list-has"}]
        stays = self.why()
        self.assertEqual(self.removed, [])
        self.assertEqual(stays["theirs"], "theirs belongs to another project")
        self.assertEqual(stays["own"], "nobody knows whose own is")
        self.assertIn("cannot be looked at", stays["seen"])
        whole = self.engine  # podman does not describe its pods
        self.engine = lambda *words: (None, "it is busy") if words[0] == "pod" else whole(*words)
        self.clean()
        self.assertEqual(self.removed, [])

    def test_what_comes_into_a_pod_while_it_goes_keeps_it(self):
        self.pod("m1-pod", "M1")
        self.box("m1-db", "M1", pod="m1-pod")
        whole = self.engine

        def late(*words):
            said = whole(*words)
            if words[0] == "rm":
                self.box("new", "M9", pod="m1-pod")
            return said
        self.engine = late
        self.assertIn("something came into it", self.names_why(self.clean())["m1-pod"])
        self.assertEqual([one["Name"] for one in self.boxes], ["m1-pod-infra", "new"])

    def test_nothing_goes_while_the_module_is_repaired_or_somebody_works_in_it(self):
        self.box("m1-pg", "M1")
        self.box("m2-pg", "M2")
        self.box("m3-pg", "M3")
        self.boxes[-1]["ExecIDs"] = ["one"]
        self.git(self.dev, "branch", "m1-fix", "dev")  # just begun: git calls it merged
        self.built("m2-fix", merged=False)
        stays = self.why()
        self.assertEqual(self.removed, [])
        self.assertEqual((stays["m1-pg"], stays["m2-pg"]), ("the branch m1-fix is still there", "the branch m2-fix is still there"))
        self.assertIn("a command that somebody started runs in it", stays["m3-pg"])
        self.git(self.dev, "branch", "-D", "m1-fix")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m2-fix")
        self.clean()
        self.assertEqual(self.removed, ["m1-pg", "m2-pg"])

    @unittest.skipUnless(sys.platform == "linux", "only Linux says where a container was started")
    def test_podman_remembers_the_folder_in_which_it_was_started(self):
        self.built("m3-part-three")
        place = self.worktree("m3-part-three")
        with self.program(place) as running:
            self.box("m3-db", ConmonPid=running.pid)
            self.assertIn("m3-db", self.names(self.clean(dry=True), "goes"))
            shutil.rmtree(place)  # the folder can be gone before it
            self.assertIn("m3-db", self.names(self.clean(dry=True), "goes"))

    def test_a_move_names_what_carries_the_label_of_the_old_place(self):
        info, said = "overlord/tooling/info.md", f"the containers of podman with the label overlord.project={self.name}"
        look = lambda: moving.move(self.dev / info, str(self.base / "new" / "project"), dry=True).get("from_before", "")  # noqa: E731
        self.box("theirs", "M1", project="shop-12345678")
        self.box("own")
        self.assertNotIn("podman", look())
        self.pod("m1-pod", "M1")
        self.assertIn(said, look())
        self.pods, self.boxes = [], [one for one in self.boxes if not one["IsInfra"]]
        self.assertNotIn("podman", look())
        self.box("m1-pg", "M1", Running=False)
        self.assertIn(said, look())
        self.assertEqual(moving.move(self.dev / info, str(self.base / "new" / "project"))["status"], "Moved")
        self.assertEqual([one["Name"] for one in self.boxes], ["theirs", "own", "m1-pg"])
        there = self.base / "new" / "project"
        self.assertEqual(self.names_why(self.do("cleanup", there, dry=True)).keys() & {"m1-pg", "theirs"}, set())  # as the answer says, it does not see them there
        self.assertEqual(self.removed, [])

    def test_a_container_that_goes_while_they_are_listed_keeps_nothing_from_being_seen(self):
        self.box("m1-pg", "M1")
        self.box("gone", "M1")
        whole = self.engine
        self.engine = lambda *words: (None, "no such container") if "id-gone" in words else whole(*words)
        self.clean()
        self.assertEqual(self.removed, ["m1-pg"])

    def test_the_words_for_a_new_one_are_given_to_the_session_and_to_its_tests(self):
        words = f"--label overlord.project={self.name} --label overlord.module=M9"
        self.assertEqual(self.ok("resume", self.dev)["labels"], words)
        self.assertEqual(self.do("hunt", self.dev, item="M1")["reviewer"]["labels"], words.replace("M9", "M1"))
        self.write(self.dev, "tests/nine.py", f"import os\nraise SystemExit(os.environ.get('OVERLORD_LABELS') != {words!r})\n")
        self.assertTrue(self.ok("check", self.dev, command=["python3", "tests/nine.py"], files=["tests/nine.py"], kind="behavior", item="M9.1.1")["passed"])
        self.assertNotIn("OVERLORD_LABELS", os.environ)
        with mock.patch.object(cleanup, "engines", lambda: []):
            self.assertNotIn("labels", self.ok("resume", self.dev))


class Engines(unittest.TestCase):
    def test_nothing_is_said_where_there_is_none(self):
        with mock.patch.object(cleanup.shutil, "which", lambda name: None):
            self.assertEqual((cleanup.engines(), cleanup.labels(Path.cwd(), "M1")), ([], ""))

    @unittest.skipUnless(sys.platform == "linux", "only Linux says who is connected")
    def test_a_connection_is_seen(self):
        with socket.create_server(("127.0.0.1", 0)) as server, socket.create_connection(server.getsockname()):
            self.assertIs(cleanup._connected(os.getpid()), True)

    @unittest.skipUnless(sys.platform == "linux", "only Linux says who is connected")
    def test_a_connection_through_a_socket_file_is_seen(self):
        text = "Num       RefCount Protocol Flags    Type St Inode Path\n0: 00000002 00000000 00010000 0001 01 10 /run/db.sock\n0: 00000003 00000000 00000000 0001 03 11\n"
        said = {"tcp": "head\n", "tcp6": "head\n", "unix": text}
        with mock.patch.object(Path, "read_text", lambda file, **_: said[file.name]):
            self.assertIs(cleanup._connected(os.getpid()), False)  # a server that waits, and the two ends of a program's own pipe
            said["unix"] = text + "0: 00000003 00000000 00000000 0001 03 12 /run/db.sock\n"
            self.assertIs(cleanup._connected(os.getpid()), True)
        self.assertIsNone(cleanup._connected(-1))


if __name__ == "__main__":
    unittest.main()
