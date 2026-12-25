"""A project moves to another folder: one place goes on, the other one says where."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake  # noqa: E402
import moving  # noqa: E402
import test_merging  # noqa: E402
import update  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402

INFO = "overlord/tooling/info.md"


class Moving(test_merging.Worktrees):
    def prepare(self):
        self.write(self.dev, ".gitignore", "__pycache__/\nnode_modules/\n.env\n")
        self.write(self.dev, "package.json", "{}\n")

    def setUp(self):
        super().setUp()
        self.new = self.base / "other disk" / "Größe"
        self.module = self.base / "project-m1-one"

    def tool(self, root, script, *args):
        """What a command answers in this folder, as an agent runs it."""
        done = subprocess.run([sys.executable, "-B", f"overlord/tooling/{script}.py", *args], cwd=root, capture_output=True, encoding="utf-8")
        self.assertIn('"', done.stdout, done.stderr)
        return json.loads(done.stdout)

    def move(self, to=None, root=None, **more):
        return moving.move((root or self.dev) / INFO, str(to or self.new), **more)

    def refused(self, words, to=None, root=None):
        with self.assertRaisesRegex(ValueError, words):
            self.move(to, root)

    def listed(self, root):
        return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file() and ".local" not in f.parts}

    def test_everything_goes_along_and_the_old_folder_leads_there(self):
        self.git(self.dev, "worktree", "add", "-q", str(self.module), "-b", "m1-one", "dev")
        self.write(self.dev, "src/shared.py", "A = 2\n")
        self.git(self.dev, "stash")
        self.write(self.dev, "src/shared.py", "A = 3\n")
        self.write(self.dev, "src/staged.py", "B = 1\n")
        self.git(self.dev, "add", "src/staged.py")
        self.write(self.dev, ".env", "KEY=mine\n")
        self.write(self.dev, "node_modules/left/index.js", "again\n")
        self.write(self.module, "src/one/it.py", "open = 1\n")
        self.do("stop", self.dev)
        before, open_here, open_there = self.listed(self.dev), *(self.git(place, "status", "--porcelain") for place in (self.dev, self.module))

        shown = self.move(dry=True)
        self.assertEqual((shown["status"], shown["modules"], shown["only_here"]), ("Preview", [str(self.new.parent / "Größe-m1-one")], ["node_modules"]), shown)
        self.assertEqual((self.new.exists(), self.listed(self.dev)), (False, before))

        r = self.tool(self.dev, "work", "move", "--to", str(self.new))
        self.assertEqual((r["status"], r["moved_to"], r["only_here"]), ("Moved", str(self.new), ["node_modules"]), r)
        there = self.new.parent / "Größe-m1-one"
        # Nothing is lost, and nothing that is open was touched.
        self.assertEqual([self.git(place, "status", "--porcelain") for place in (self.new, there)], [open_here, open_there])
        self.assertEqual((self.new / ".env").read_text(encoding="utf-8"), "KEY=mine\n")
        self.assertIn("stash@{0}", self.git(self.new, "stash", "list"))
        self.assertFalse((self.new / "node_modules").exists())
        self.assertEqual({name: data for name, data in self.listed(self.dev).items() if name != intake.MOVED}, before)
        # The module's folder belongs to the new place, and its commits reach no other one.
        self.commit(there, "M1: went on")
        self.assertIn("M1: went on", self.git(self.new, "log", "-1", "--format=%s", "m1-one"))
        self.assertNotIn("M1: went on", self.git(self.dev, "log", "--format=%s", "m1-one"))
        self.assertEqual({Path(line[9:]).resolve() for line in self.git(self.new, "worktree", "list", "--porcelain").splitlines() if line.startswith("worktree ")}, {self.new, there})
        # Each old folder leads to its new one, whatever somebody starts there.
        for old, new in ((self.dev, self.new), (self.module, there)):
            for script, *args in (("work", "resume"), ("work", "handoff", "--from", "codex"), ("work", "wait"), ("work", "stop"), ("work", "status"), ("intake", "resume"),
                                  ("work", "move", "--to", str(self.base / "third"))):
                with self.subTest(old=old.name, command=args[0], script=script):
                    said = self.tool(old, script, *args)
                    self.assertEqual((said["status"], said["moved_to"]), ("Moved", str(new)), said)
                    self.assertIn("say resume", said["error"])
            self.assertIn("say resume", work.guard(old / INFO, "claude-code", [str(old / "src/shared.py")]))
            self.assertIn(new.name, (old / intake.MOVED).read_text(encoding="utf-8"))
            self.assertNotIn("moved_to", said := self.tool(new, "work", "resume"))
            self.assertNotIn("error", said)
            self.assertNotIn("stop", said)  # it was for the session in the old folder
        self.assertFalse((self.base / "third").exists())
        with self.assertRaisesRegex(ValueError, "say resume"):
            update.update(Path(__file__).resolve().parents[1], self.dev)

    def test_the_way_back_deletes_nothing(self):
        self.move()
        kept = self.listed(self.dev)
        self.refused("already", self.dev, self.new)
        self.assertEqual(self.listed(self.dev), kept)
        self.assertNotIn("moved_to", self.tool(self.new, "work", "resume"))

    def test_what_stops_it(self):
        self.write(self.base, "taken/notes.txt", "mine")
        self.refused(r"taken.* already.*taken.project", self.base / "taken")
        self.refused("already", self.base)
        for inside in (self.dev, self.dev / "inner"):
            self.refused("the project's own folder", inside)
        self.git(self.dev, "worktree", "add", "-q", str(self.module), "-b", "m1-one", "dev")
        self.refused("folder of one module", root=self.module)
        (self.new.parent / "Größe-m1-one").mkdir(parents=True)
        self.write(self.new.parent, "Größe-m1-one/x.txt", "mine")
        self.refused("Größe-m1-one .*already")
        shutil.rmtree(self.new.parent)
        self.git(self.dev, "worktree", "add", "-q", str(self.base / "mine"), "-b", "try", "dev")
        self.refused("mine.*git worktree remove")
        self.git(self.dev, "worktree", "remove", str(self.base / "mine"))
        self.assertEqual((self.new.parent.exists(), (self.dev / intake.MOVED).exists()), (False, False))
        with intake._lock(self.dev / INFO), self.assertRaises(BlockingIOError):
            self.move()

    def test_a_part_of_a_repository_does_not_move(self):
        part = self.dev / "part"
        shutil.copytree(self.dev / "overlord", part / "overlord")
        self.refused("repository", root=part)

    def test_an_empty_folder_and_a_project_without_git(self):
        plain = self.base / "plain"
        workspace.make_workspace(plain)
        self.new.mkdir(parents=True)
        self.assertEqual(self.move(root=plain)["status"], "Moved")
        self.assertNotIn("moved_to", self.tool(self.new, "intake", "resume"))
        self.assertIn("moved_to", self.tool(plain, "intake", "resume"))

    def test_what_goes_wrong_leaves_the_project_where_it_is(self):
        copy = shutil.copytree

        def breaks(*args, **more):
            copy(*args, **more)
            raise shutil.Error([("a", "b", "No space left on device")])

        def meanwhile(*args, **more):
            copy(*args, **more)
            self.write(self.dev, "src/late.py", "written = 'by somebody'\n")
        for wrong, words in ((breaks, "No space left"), (meanwhile, "src/late.py")):
            with self.subTest(words=words), mock.patch.object(moving.shutil, "copytree", wrong):
                self.refused(words)
                self.assertEqual((self.new.exists(), (self.dev / intake.MOVED).exists()), (False, False))
        with mock.patch.object(moving.shutil, "disk_usage", lambda place: mock.Mock(free=10)):
            self.refused("room")

    def test_a_copy_that_was_cut_off_leads_back_and_is_made_again(self):
        with mock.patch.object(moving.shutil, "copytree", side_effect=KeyboardInterrupt), mock.patch.object(moving.apart, "remove"), self.assertRaises(KeyboardInterrupt):
            self.move()
        shutil.copytree(self.dev / "overlord", self.new / "overlord")
        said = self.tool(self.new, "work", "resume")
        self.assertEqual((said["status"], said["moved_to"]), ("Moved", str(self.dev)), said)
        self.assertNotIn("moved_to", self.tool(self.dev, "work", "resume"))
        self.assertEqual((self.move(dry=True)["status"], (self.new / intake.MOVED).is_file()), ("Preview", True))
        self.assertEqual(self.move()["status"], "Moved")
        self.assertNotIn("moved_to", self.tool(self.new, "work", "resume"))


if __name__ == "__main__":
    unittest.main()
