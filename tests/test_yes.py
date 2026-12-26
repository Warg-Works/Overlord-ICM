"""The user's yes to a merge, as a program reads it: `merge_approved` in status and resume."""
from pathlib import Path
import json
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_merging  # noqa: E402
import work  # noqa: E402

NOTES, BOARD = "overlord/docs/session-notes.md", "overlord/docs/roadmap.md"


class Yes(test_merging.Worktrees):
    def setUp(self):
        super().setUp()
        self.one = self.branch("M1")
        self.build("M1")
        self.finish("M1")

    def head(self, root):
        return self.git(root, "rev-parse", "HEAD").strip()

    def said(self, root=None, action="status"):
        """[(branch, into, whether it is for the last commit there)]"""
        found = self.ok(action, root or self.one).get("merge_approved")
        self.assertNotEqual(found, [])
        return [(one["branch"], one["into"], one["head"] == self.git(self.dev, "rev-parse", one["branch"]).strip()) for one in found or []]

    def yes(self, root=None, words="Yes, merge it", **more):
        return self.ok("merge", root or self.one, approved=True, markdown=words, **more)

    def beside(self, name="two", text="B = 1\n"):
        """Somebody else's work gets into dev."""
        self.write(self.dev, f"src/{name}/more.py", text)
        self.commit(self.dev, f"{name} went in")

    def refuses(self, words, root, **more):
        with self.assertRaisesRegex(ValueError, words):
            self.do("merge", root, **more)

    M1 = [("m1-one", "dev", True)]

    def test_it_says_which_branch_goes_where_at_which_commit(self):
        for action in ("status", "resume"):
            self.assertNotIn("merge_approved", self.ok(action, self.one))
        self.assertIn("After the user's yes to it: work.py merge --approved", self.ok("merge", self.one)["next_action"])
        r = self.yes()
        (one,) = r["merge_approved"]
        self.assertRegex(one.pop("at"), r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertEqual(one, {"branch": "m1-one", "into": "dev", "head": self.head(self.one), "words": "Yes, merge it"})
        self.assertIn("The user said yes to this merge.", r["next_action"])
        self.assertEqual(self.git(self.one, "status", "--porcelain"), "")  # it is in no commit
        for place in (self.one, self.dev, self.branch("M2")):
            for action in ("status", "resume"):
                self.assertEqual(self.said(place, action), self.M1, (place.name, action))
        self.assertEqual(self.ok("status", self.one)["merge_check"]["head"], self.head(self.one))
        self.bring("M1")
        self.assertEqual(self.said(), [])

    def test_a_squash_ends_it_too(self):
        self.yes()
        self.git(self.dev, "merge", "-q", "--squash", "m1-one")
        self.commit(self.dev, "M1, squashed")
        self.assertEqual(self.said(), [])

    def test_there_is_no_yes_without_words_and_the_last_ones_count(self):
        for words in ("", "  "):
            self.refuses("Pass what the user said", self.one, approved=True, markdown=words)
        self.assertEqual([one["words"] for one in self.yes(words="Go\n ahead")["merge_approved"]], ["Go ahead"])

    def test_the_user_takes_it_back(self):
        self.yes()
        self.assertNotIn("merge_approved", self.ok("merge", self.one, cancel=True))
        self.assertEqual(self.said(), [])

    def served(self):
        """A server that has dev as it is now."""
        self.git(self.base, "init", "-q", "--bare", str(self.base / "server.git"))
        self.git(self.dev, "remote", "add", "origin", str(self.base / "server.git"))
        self.git(self.dev, "push", "-q", "origin", "dev")

    def test_code_that_only_this_computer_has_ends_it(self):
        self.served()
        self.yes()
        self.beside("private")
        r = self.ok("merge", self.one)
        self.assertEqual((r["merged"], self.said()), ("dev", []))
        self.assertIn("what only the dev of this computer has: src/private/more.py", r["next_action"])
        self.beside("three")
        r = self.yes()  # and one said before that code is in is none either
        self.assertNotIn("merge_approved", r)
        self.assertIn("src/three/more.py", r["next_action"])
        self.yes()  # now they know
        self.assertEqual(self.said(), self.M1)

    def test_the_dev_of_the_server_and_records_of_this_computer_keep_it(self):
        self.served()
        self.yes()
        self.beside()
        self.git(self.dev, "push", "-q", "origin", "dev")
        self.assertEqual(self.ok("merge", self.one)["merged"], "origin/dev")
        self.assertEqual(self.said(), self.M1)
        self.write(self.dev, NOTES, self.read(NOTES) + "\nTold.\n")
        self.commit(self.dev, "Notes")
        self.assertEqual(self.ok("merge", self.one)["merged"], "dev")
        self.assertEqual(self.said(), self.M1)

    def test_a_hook_that_changes_the_commit_ends_it(self):
        self.yes()
        self.beside()
        hook = self.dev / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\necho 'more = 1' >> src/one/it.py\ngit add src/one/it.py\n", encoding="utf-8")
        hook.chmod(0o755)
        (self.dev / ".git/hooks/pre-merge-commit").write_bytes(hook.read_bytes())
        (self.dev / ".git/hooks/pre-merge-commit").chmod(0o755)
        self.assertIn("a hook of git changed the commit", self.ok("merge", self.one)["next_action"])
        self.assertEqual(self.said(), [])

    def test_a_conflict_that_git_remembers_is_one(self):
        for name in ("rerere.enabled", "rerere.autoupdate"):
            self.git(self.one, "config", name, "true")
        self.write(self.one, "src/one/more.py", "mine = 1\n")
        self.commit(self.one, "Mine")
        self.beside("one", "theirs = 1\n")
        self.git(self.one, "merge", "--no-edit", "dev", fails=True)
        self.write(self.one, "src/one/more.py", "both = 1\n")
        self.commit(self.one, "Both")
        self.git(self.one, "reset", "-q", "--hard", "HEAD~1")
        work._say_yes(self.one, "m1-one", "dev", self.head(self.one), words="Yes")
        self.assertEqual(list(self.ok("merge", self.one)["conflicts"]), ["src/one/more.py"])

    def test_a_commit_with_only_records_keeps_it(self):
        self.yes()
        self.write(self.one, NOTES, self.read(NOTES, self.one) + "\nTold.\n")
        self.commit(self.one, "Notes")
        self.assertEqual(self.said(), self.M1)
        self.write(self.one, "overlord/docs/reviews/M1.md", self.read("overlord/docs/reviews/M1.md", self.one) + "\nMore.\n")
        self.commit(self.one, "Review")
        self.assertEqual(self.said(), self.M1)

    def test_any_other_commit_ends_it(self):
        for name in ("src/one/it.py", "tests/one/test_it.py", "docs/specification.md", "README.md", "overlord/docs/modules/M1.md", "overlord/docs/design-record.md", "overlord/agent.md"):
            with self.subTest(name):
                self.yes()
                before = self.head(self.one)
                self.write(self.one, name, "# Other words\n")
                self.commit(self.one, "Change")
                self.assertEqual(self.said(), [])
                self.git(self.one, "revert", "--no-edit", "HEAD")  # nothing differs any more, and still nobody said yes to these commits
                self.assertEqual(self.said(), [])
                self.git(self.one, "reset", "-q", "--hard", before)
                self.assertEqual(self.said(), self.M1)

    def test_a_commit_written_anew_ends_it(self):
        self.yes()
        self.git(self.one, "commit", "-q", "--amend", "-m", "Other words")
        self.assertEqual(self.said(), [])

    def test_dev_brought_in_by_the_command_keeps_it_and_the_check_is_still_due(self):
        self.yes()
        self.beside()
        self.assertEqual(self.ok("merge", self.one)["merged"], "dev")
        self.assertEqual(self.said(), self.M1)
        r = self.ok("status", self.one)
        self.assertEqual((r["merge_check"]["may_merge"], r["merge_approved"][0]["words"]), (False, "Yes, merge it"))
        self.beside("three")
        self.write(self.one, NOTES, self.read(NOTES, self.one) + "\nTold.\n")
        self.commit(self.one, "Notes")
        self.ok("merge", self.one)  # again, after a commit with records
        self.assertEqual(self.said(), self.M1)

    def test_dev_brought_in_by_hand_ends_it(self):
        self.yes()
        self.beside()
        self.git(self.one, "merge", "-q", "--no-edit", "dev")
        self.assertEqual(self.said(), [])

    def test_a_conflict_ends_it(self):
        self.yes()
        self.beside("one", "theirs = 1\n")
        self.write(self.one, "src/one/more.py", "mine = 1\n")
        self.commit(self.one, "Mine")
        self.yes()
        r = self.ok("merge", self.one)
        self.assertEqual(list(r["conflicts"]), ["src/one/more.py"])
        self.write(self.one, "src/one/more.py", "both = 1\n")
        self.git(self.one, "add", "-A")
        self.assertIn("committed", self.ok("merge", self.one))
        self.assertEqual(self.said(), [])
        self.yes()
        self.assertEqual(self.said(), self.M1)

    def test_a_yes_said_before_a_conflict_is_none(self):
        self.write(self.one, "src/one/more.py", "mine = 1\n")
        self.commit(self.one, "Mine")
        self.beside("one", "theirs = 1\n")
        self.assertIn("ask again when it is put together", self.yes()["next_action"])
        self.write(self.one, "src/one/more.py", "both = 1\n")
        self.git(self.one, "add", "-A")
        self.ok("merge", self.one)
        self.assertEqual(self.said(), [])

    def test_the_command_brings_dev_in_first(self):
        self.beside()
        self.assertEqual(self.yes()["merged"], "dev")
        self.assertEqual(self.said(), self.M1)

    def test_into_main_it_is_for_exactly_that_commit(self):
        self.bring("M1")
        r = self.yes(self.dev)
        self.assertIn("Another commit on dev needs another yes", r["next_action"])
        self.assertEqual(self.said(self.dev), [("dev", "main", True)])
        self.write(self.dev, NOTES, self.read(NOTES) + "\nTold.\n")
        self.commit(self.dev, "Only notes")
        self.assertEqual(self.said(self.dev), [])
        self.yes(self.dev)
        self.git(self.dev, "switch", "-q", "main")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "dev")
        self.assertEqual(self.said(self.dev), [])

    def test_an_urgent_repair_goes_into_main(self):
        self.beside()
        self.git(self.dev, "switch", "-q", "-c", "fix-now", "main")
        self.write(self.dev, "src/shared.py", "A = 2\n")
        self.commit(self.dev, "Repair")
        self.yes(self.dev, receiver="main")
        self.assertEqual(self.said(self.dev), [("fix-now", "main", True)])  # and dev was not brought in
        self.assertNotEqual(self.git(self.dev, "merge-base", "fix-now", "dev"), self.git(self.dev, "rev-parse", "dev"))
        self.assertFalse((self.dev / "src/two/more.py").exists())

    def test_what_is_no_yes_to_a_merge_is_refused(self):
        two = self.branch("M2")
        self.refuses("M2 is not signed off yet", two, approved=True, markdown="Yes")
        self.refuses("belong to merge --approved", self.one, markdown="Yes")
        self.refuses("belong to merge --approved", self.one, receiver="main")
        self.refuses("into dev or main", self.one, approved=True, markdown="Yes", receiver="m2-two")
        self.refuses("into dev or main", self.dev, approved=True, markdown="Yes", receiver="dev")
        self.write(self.one, "src/one/it.py", "said = 1\n")
        self.refuses("^Commit src/one/it.py first", self.one, approved=True, markdown="Yes")
        self.bring("M1")
        self.git(self.one, "checkout", "-q", "--", ".")
        self.refuses("dev has everything of m1-one already", self.one, approved=True, markdown="Yes")
        self.assertEqual(self.said(), [])

    def test_old_ones_make_no_command_slower(self):
        self.yes()
        counts = []

        class Counted(subprocess.Popen):
            def __init__(self, *args, **more):
                counts[-1] += 1
                super().__init__(*args, **more)
        for more in (0, 50):
            with (self.dev / ".git/overlord-merges.txt").open("a", encoding="utf-8") as file:
                file.writelines(json.dumps({"branch": f"m{n}-old", "into": "dev", "head": self.head(self.one), "at": "2026-12-01 10:00"}) + "\n" for n in range(100, 100 + more))
            counts.append(0)
            with mock.patch.object(subprocess, "Popen", Counted):
                self.assertEqual(self.said(), self.M1)
        self.assertEqual(counts[0], counts[1])

    def test_only_the_server_has_it_already(self):
        self.yes()
        self.git(self.dev, "update-ref", "refs/remotes/origin/dev", "m1-one")
        self.assertEqual(self.said(), [])

    def test_a_line_cut_off_by_a_power_cut_loses_nothing_else(self):
        self.yes()
        with (self.dev / ".git/overlord-merges.txt").open("a", encoding="utf-8") as file:
            file.write('[1]\n"x"\n{"branch": "m1-one", "in')
        self.assertEqual(self.said(), self.M1)

    def test_the_setting_auto_is_no_entry(self):
        self.write(self.one, "overlord/_config/branches.json", '{"merge_into_dev": "auto"}')
        self.commit(self.one, "Setting")
        r = self.ok("status", self.one)
        self.assertNotIn("merge_approved", r)
        self.assertNotIn("After the user's yes", str(r))

    def test_the_command_line(self):
        run = lambda *words: json.loads(subprocess.run([sys.executable, "-B", "overlord/tooling/work.py", *words], cwd=self.one, capture_output=True, text=True, encoding="utf-8").stdout)  # noqa: E731
        run("merge", "--approved", "--markdown", "Yes")
        self.assertEqual(run("status")["merge_approved"][0]["words"], "Yes")
        self.assertIn("into dev or main", run("merge", "--approved", "--markdown", "Yes", "--into", "other")["error"])
        run("merge", "--cancel")
        self.assertNotIn("merge_approved", run("status"))


if __name__ == "__main__":
    unittest.main()
