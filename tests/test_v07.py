"""Work has names, and versions count what is finished."""
from pathlib import Path
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import renumber  # noqa: E402
import roadmap  # noqa: E402
from roadmap import Roadmap, RoadmapError  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
import test_release_cycle  # noqa: E402
import test_v06  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
PLAN = """# Roadmap

Version: 0.4.0.0

## Milestone A Trade
### [ ] M1 Goods | depends: none
### [ ] M2 Orders | depends: M1
- [ ] M2.1 F Store
  - [ ] M2.1.1 T Keeps goods | test: check_x.py
## Milestone B Editor
### [ ] M3 Windows | depends: M2
"""


class Names(unittest.TestCase):
    def test_items_know_their_kind_and_module(self):
        rm = Roadmap.parse(PLAN)
        self.assertTrue(rm.named)
        self.assertEqual([i.kind for i in rm.items.values()], ["module", "module", "feature", "task", "module"])
        self.assertEqual([rm.module_of(i) for i in ("M2.1.1", "M2", "", None)], ["M2", "M2", "", ""])
        self.assertEqual(rm.render(), PLAN)

    def test_a_name_fits_its_place(self):
        for line in ("### [ ] M4.1 X | depends: none\n", "### [ ] 0.4 M4 X | depends: none\n", "- [ ] M3.1.1 F X\n", "  - [ ] M3.1 T X\n"):
            with self.subTest(line), self.assertRaisesRegex(RoadmapError, "does not fit|no parent|malformed"):
                Roadmap.parse(PLAN + line)

    def test_prose_about_a_module_is_no_item(self):
        self.assertEqual(len(Roadmap.parse(PLAN + "## Backlog\n- [ ] M2 needs a picture\n- M3.1 is slow\n").items), 5)

    def test_letters(self):
        self.assertEqual([roadmap.letters(n) for n in (1, 2, 26, 27, 28, 52, 53, 702, 703)], ["A", "B", "Z", "AA", "AB", "AZ", "BA", "ZZ", "AAA"])

    def test_milestones_have_the_letters_in_order(self):
        many = "# Roadmap\n\nVersion: 0.0.0.0\n\n" + "".join(
            f"## Milestone {roadmap.letters(n)} Part\n### [ ] M{n} X | depends: none\n" for n in range(1, 29))
        Roadmap.parse(PLAN).check_milestones()
        Roadmap.parse(many + "## Milestone Omega Check all\n### [ ] M29 Y | depends: none\n").check_milestones()
        for old, new in (("Milestone B", "Milestone C"), ("Milestone B", "Milestone 2"), ("Milestone A", "Milestone AA")):
            with self.subTest(new), self.assertRaisesRegex(RoadmapError, "starts with 'Milestone"):
                Roadmap.parse(PLAN.replace(old, new)).check_milestones()
        with self.assertRaisesRegex(RoadmapError, "comes last"):
            Roadmap.parse(PLAN.replace("Milestone A", "Milestone Omega").replace("Milestone B", "Milestone A")).check_milestones()

    def test_later_milestones_are_planned_without_modules(self):
        later = PLAN.rstrip("\n") + "\n\n## Milestone C World\n\nCross a large world.\nAnd come back.\n\n## Milestone Omega Check all\n<!-- not\nthis -->\n{}\n## Backlog\n\nAn idea.\n"
        rm = Roadmap.parse(later.format("Everything holds.\n"))
        rm.check_milestones()
        self.assertEqual(rm.planned(), [("Milestone C World", "Cross a large world. And come back."), ("Milestone Omega Check all", "Everything holds.")])
        self.assertEqual(len(rm.milestones()), 2)
        with self.assertRaisesRegex(RoadmapError, "one line below 'Milestone Omega"):
            Roadmap.parse(later.format("")).check_milestones()
        with self.assertRaisesRegex(RoadmapError, "starts with 'Milestone C"):
            Roadmap.parse(later.format("X.\n").replace("Milestone C", "Milestone D")).check_milestones()
        with self.assertRaisesRegex(RoadmapError, "comes last"):
            Roadmap.parse(later.format("X.\n").replace("Milestone C World", "Milestone Omega World")).check_milestones()

    def test_template_explains_them(self):
        self.assertIn(renumber.EXPLAINED, (REPO / "overlord/docs/roadmap.md").read_text(encoding="utf-8"))


class Versions(unittest.TestCase):
    """A version counts finished work by its size. The numbers after it begin again."""

    def sign(self, rm, *modules):
        found = []
        for module in modules:
            rm.items[module].fields["signoff"] = "2026-12-16"
            rm.count_module(rm.items[module])
            found.append(rm.version)
        return found

    def test_each_size_resets_what_is_smaller(self):
        rm = Roadmap.parse(PLAN)
        for size, version in (("feature", "0.4.0.1"), ("feature", "0.4.0.2"), ("module", "0.4.1.0"), ("feature", "0.4.1.1"),
                              ("milestone", "0.5.0.0"), ("feature", "0.5.0.1"), ("release", "1.0.0.0")):
            rm.count(size)
            self.assertEqual(rm.version, version)

    def test_the_last_module_counts_as_its_milestone(self):
        rm = Roadmap.parse(PLAN)
        self.assertEqual(self.sign(rm, "M1", "M2", "M3"), ["0.4.1.0", "0.5.0.0", "0.6.0.0"])
        self.assertEqual(rm.items["M2"].fields["version"], "0.5.0.0")

    def test_a_module_added_to_a_finished_milestone_counts_as_a_module(self):
        rm = Roadmap.parse(PLAN)
        self.sign(rm, "M1", "M2")
        rm = Roadmap.parse(rm.render().replace("## Milestone B", "### [ ] M4 More | depends: none\n## Milestone B"))
        self.assertEqual(self.sign(rm, "M4", "M3"), ["0.5.1.0", "0.6.0.0"])

    def test_omega_is_the_full_release(self):
        rm = Roadmap.parse(PLAN.replace("Milestone B Editor", "Milestone Omega Check everything"))
        self.assertEqual(self.sign(rm, "M1", "M2", "M3")[-1], "1.0.0.0")
        rm.finish()
        self.assertEqual(rm.version, "1.0.0.0")

    def test_a_handoff_counts_a_milestone_once(self):
        rm = Roadmap.parse(PLAN)
        self.sign(rm, "M1", "M2")
        rm.count("feature")  # a defect found while testing the whole
        rm.finish()
        self.assertEqual(rm.version, "0.5.0.1")
        rm = Roadmap.parse(re.sub(r"(?m)^## .*\n", "", PLAN))  # a small project without milestones
        self.sign(rm, "M1", "M2", "M3")
        self.assertEqual(rm.version, "0.4.3.0")
        rm.finish()
        rm.finish()
        self.assertEqual(rm.version, "0.5.0.0")


class Loop(test_v06.Loop):
    def finish(self):
        self.green()
        self.gate("M1.1.1")
        for item in ("M1.1", "M1"):
            self.check(item)
            self.gate(item)
        workspace.inspect(self.info)
        return self.gate("M1", signoff=True, approved=True)

    def board(self):
        return self.info.parent.parent / "docs" / "roadmap.md"


class FixAfterSignoff(Loop):
    """A defect found later becomes a feature of the module that has it, and the next module is not begun."""

    def test_the_module_is_repaired_and_stays_signed_off(self):
        done = self.finish()
        self.assertEqual((done["version"], done["tag"], done["step"]), ("0.0.1.0", "v0.0.1.0", "4.1"))
        new = "- [ ] M1.2 F Fix: forgets the last sum\n  - [ ] M1.2.1 T Keeps it | test: check_y.py\n### [ ] M2 Later | depends: M1\n"
        text = self.board().read_text(encoding="utf-8")
        self.board().write_text(text.replace("## Backlog", new + "## Backlog", 1) if "## Backlog" in text else text + new, encoding="utf-8")
        workspace.set_cursor(self.info, "3.1", "overlord/3_development_loop/skills.md", "x")
        now = work.work("resume", path=self.info)
        self.assertEqual((now["step"], now["item"]), ("3.4", "M1.2.1"))
        (self.root / "check_y.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        self.assertFalse(self.check("M1.2.1", script="check_y.py")["passed"])
        (self.root / "check_y.py").write_text("print('ok')\n", encoding="utf-8")
        self.check("M1.2.1", script="check_y.py")
        self.assertNotIn("error", self.gate("M1.2.1"))
        self.check("M1.2", script="check_y.py")
        done = self.gate("M1.2")
        self.assertEqual((done.get("error"), done["version"], done["step"], done["item"]), (None, "0.0.1.1", "3.1", "M2"))
        self.assertEqual(self.gate(None, verify=True)["problems"], [])

    def test_anything_else_stays_out_of_a_finished_module(self):
        self.finish()
        text = self.board().read_text(encoding="utf-8")
        self.board().write_text(text + "\n- [ ] M1.2 F More\n  - [ ] M1.2.1 T X | test: check_x.py\n### [ ] M2 Later | depends: M1\n", encoding="utf-8")
        workspace.set_cursor(self.info, "3.1", "overlord/3_development_loop/skills.md", "x")
        self.assertIn("outside the current module M2", self.gate("M1.2.1")["error"])


class Milestones(test_release_cycle.ReleaseCycle):
    """The end of a milestone whose modules stand under a heading."""
    test_v02_stops_after_handoff_and_next_release_reopens_intake = None
    test_next_release_needs_a_finished_release = test_retry_keeps_the_first_archive_and_one_mark = None
    test_two_full_cycles = None

    def to_next(self, heading):
        self.write("roadmap.md", self.read("roadmap.md").replace("### [ ] M1 ", f"## {heading}\n### [ ] M1 "))
        self.assertEqual(self.build("M1", "check_x.py")["step"], "4.1")
        return self.finalize("FR-1")

    def test_next_milestone(self):
        self.to_next("Milestone A Sums")
        self.assertIn("Version: 0.1.0.0\n", self.read("roadmap.md"))
        self.assertNotIn("error", self.do("next_release"))
        self.assertIn("FR-1", self.read("releases/v0.1/scope-and-acceptance.md"))
        self.assertIn("<!-- overlord-release 0.1 -->", self.read("test-results.md"))
        self.assertEqual(work._log_checks(self.read("test-results.md"), recent=True), [])  # no old check proves the next one

    def test_omega(self):
        self.to_next("Milestone Omega Check everything")
        self.assertIn("Version: 1.0.0.0\n", self.read("roadmap.md"))
        self.assertNotIn("error", self.do("next_release"))
        self.assertIn("FR-1", self.read("releases/v1.0/scope-and-acceptance.md"))


class Renumber(Loop):
    """A project from before v0.7.1 gets names. Its second module holds only a repair of the first."""

    def prepare(self, prefix="0."):
        self.finish()
        board = self.board()
        text = board.read_text(encoding="utf-8")
        new = "### [ ] M2 M2 Later | depends: M1\n- [ ] M2.1 F Fix M1: forgets\n  - [ ] M2.1.1 T Keeps it | test: check_y.py\n\n"
        board.write_text(text.replace("## Backlog", new + "## Backlog"), encoding="utf-8")
        workspace.set_cursor(self.info, "3.1", "overlord/3_development_loop/skills.md", "x")
        for content in ("raise SystemExit(1)\n", "print('ok')\n"):
            (self.root / "check_y.py").write_text(content, encoding="utf-8")
            self.check("M2.1.1", script="check_y.py")
        self.assertNotIn("error", self.gate("M2.1.1"))
        self.check("M2.1", script="check_y.py")
        self.assertNotIn("error", self.gate("M2.1"))
        docs = board.parent
        for file in [board, *(docs / "checks").glob("*.md"), *(docs / "reviews").glob("*.md")]:  # back to the old numbers
            old = re.sub(r"(?<![\w.])M(\d+(?:\.\d+)*) (?=M\d|[^M])|(?<![\w.])M(\d+(?:\.\d+)*)(?=[\"\n ])(?<!Fix M\d)",
                         lambda m: prefix + (m[1] or m[2]) + (" " if m[1] else ""), file.read_text(encoding="utf-8"))
            file.write_text(old.replace(f"Fix {prefix}1", "Fix M1").replace(f"{prefix}2 {prefix}2 ", f"{prefix}2 M2 ").replace(" | version: 0.0.1.0", ""), encoding="utf-8")
        text = re.sub(r"(?m)^Version: .*$", f"Version: {prefix}2.1" + (".1" if prefix == "0." else ""), board.read_text(encoding="utf-8"))
        text = text.replace("# Roadmap\n", "# Roadmap\n\n<!--\nItem ID = MASTER.MODULE\n-->\n", 1)
        board.write_text(text.replace(f"### [x] {prefix}1 ", f"## Milestone 1 Sums\n### [x] {prefix}1 ").replace(
            f"### [ ] {prefix}2 ", f"## Milestone 2 More\n### [ ] {prefix}2 "), encoding="utf-8")
        for file in [*(docs / "checks").glob("M*.md"), *(docs / "reviews").glob("M*.md")]:
            file.rename(file.with_name(prefix + file.name[1:]))
        (docs / "modules").mkdir(exist_ok=True)
        (docs / "modules" / "M1.md").write_text(f"# M1\n\n## {prefix}1.1 Feature\n\n- {prefix}1.1.1 Task. Step 3.4, engine {prefix}1, v1.0.1.1.1\n", encoding="utf-8")
        (docs / "design-record.md").write_text(f"Task {prefix}1.1.1 uses Tool v{prefix}1. See [checks](checks/{prefix}1.md), module {prefix}1, "
                                               f"v{prefix}1.0{'.0' if prefix == '0.' else ''} and v{prefix}2.1.1.\n", encoding="utf-8")
        (docs / "releases" / "v1").mkdir(parents=True)
        (docs / "releases" / "v1" / "handoff.md").write_text("Task 0.1.1.1\n", encoding="utf-8")
        return docs

    def test_old_numbers_stop_the_work(self):
        self.prepare()
        self.assertIn("renumber", work.work("resume", path=self.info)["next_action"])
        for done in (self.gate("0.2.1.1"), self.check("0.2.1.1"), work.work("review", path=self.info, item="0.1")):
            self.assertIn("renumber", done["error"])

    def test_records_move_and_the_evidence_still_holds(self):
        for prefix in ("0.", "0.0."):
            with self.subTest(prefix):
                self.tearDown()
                self.setUp()
                docs = self.prepare(prefix)
                output = f"\n- Passed\n<!-- note -->\n\n    Compiling x v{prefix}1.1.1 ({prefix}1.1), module {prefix}1\n"
                with (docs / "test-results.md").open("a", encoding="utf-8") as results:
                    results.write(output)
                before = {p: p.read_bytes() for p in docs.rglob("*.md")}
                self.assertEqual(self.gate(None, verify=True)["problems"], [])
                preview = work.work("renumber", path=self.info, dry=True)
                self.assertEqual({p: p.read_bytes() for p in docs.rglob("*.md")}, before)
                done = work.work("renumber", path=self.info)
                self.assertNotIn("error", done, done)
                self.assertEqual(preview["renumber"], done["renumber"])
                self.assertEqual((done["problems"], self.gate(None, verify=True)["problems"]), ([], []))
                board = self.board().read_text(encoding="utf-8")
                # One module that was its whole milestone, and one repair after it.
                self.assertIn("Version: 0.1.0.1\n", board)
                self.assertIn(renumber.EXPLAINED, board)
                self.assertRegex(board, r"## Milestone A Sums\n### \[x\] M1 .*version: 0\.1\.0\.0\n")
                self.assertRegex(board, r"- \[x\] M1\.2 F Fix M1: forgets .*\n  - \[x\] M1\.2\.1 T .*\n+(?:- .*\n|\n)*## Milestone B More\n### \[ \] M2 Later \| depends: M1\n")
                self.assertEqual(done["renumber"]["moved"], [[f"{prefix}2.1", "M1.2"], [f"{prefix}2.1.1", "M1.2.1"]])
                self.assertEqual((done["step"], done["item"]), ("3.1", "M2"))
                self.assertIn('"item":"M1.2.1"', (docs / "checks" / "M1.md").read_text(encoding="utf-8"))
                self.assertNotIn("overlord-check", (docs / "checks" / "M2.md").read_text(encoding="utf-8"))
                self.assertFalse((docs / "checks" / f"{prefix}1.md").exists())
                self.assertIn(output, (docs / "test-results.md").read_text(encoding="utf-8"))
                self.assertEqual((docs / "modules" / "M1.md").read_text(encoding="utf-8"),
                                 f"# M1\n\n## M1.1 Feature\n\n- M1.1.1 Task. Step 3.4, engine {prefix}1, v1.0.1.1.1\n")
                self.assertEqual((docs / "design-record.md").read_text(encoding="utf-8"),
                                 f"Task M1.1.1 uses Tool v{prefix}1. See [checks](checks/M1.md), module M1, v0.1.0.0 and M1.2.1.\n")
                self.assertEqual((docs / "releases" / "v0.1" / "handoff.md").read_text(encoding="utf-8"), "Task 0.1.1.1\n")
                self.assertIn("already", work.work("renumber", path=self.info)["error"])

    def test_a_repair_that_has_begun_can_be_finished(self):
        docs = self.prepare("0.0.")
        board = self.board()
        text = re.sub(r"- \[x\] (0\.0\.2\.1 F .*?) \| gate: \w+", r"- [ ] \1", board.read_text(encoding="utf-8"))
        board.write_text(text.replace("## Backlog", "  - [ ] 0.0.2.1.2 T And this | test: check_z.py\n## Backlog"), encoding="utf-8")
        done = work.work("renumber", path=self.info)
        self.assertEqual((done["step"], done["item"], done["problems"]), ("3.4", "M1.2.2", []))
        for content in ("raise SystemExit(1)\n", "print('ok')\n"):
            (self.root / "check_z.py").write_text(content, encoding="utf-8")
            self.check("M1.2.2", script="check_z.py")
        self.assertNotIn("error", self.gate("M1.2.2"))
        work.work("check", path=self.info, command=["python3", "check_z.py"], files=["check_y.py", "check_z.py"], kind="behavior", item="M1.2")
        self.assertNotIn("error", self.gate("M1.2"))
        self.assertEqual(self.gate(None, verify=True)["problems"], [])

    def test_a_repaired_module_without_checks_gets_those_of_its_repair(self):
        docs = self.prepare("0.0.")
        board = self.board()
        text = re.sub(r"(### \[x\] 0\.0\.1 .*?) \| gate.*", r"\1 | gate: baseline | signoff: baseline", board.read_text(encoding="utf-8"))
        board.write_text(re.sub(r"(?m)^ *- \[x\] 0\.0\.1\..*\n", "", text), encoding="utf-8")
        (docs / "checks" / "0.0.1.md").unlink()
        preview = work.work("renumber", path=self.info, dry=True)
        self.assertFalse((docs / "checks" / "M1.md").exists())
        done = work.work("renumber", path=self.info)
        self.assertEqual((done.get("error"), done["problems"], done["renumber"]), (None, [], preview["renumber"]))
        self.assertIn('"item":"M1.1.1"', (docs / "checks" / "M1.md").read_text(encoding="utf-8"))

    def test_a_full_release_stays_one(self):
        rm = roadmap.Roadmap.parse("Version: 0.0.0.0\n### [x] M1 X | depends: none | gate: a | signoff: d\n")
        renumber._count(rm, {"M1": "0.0"}, True, 0, full=1)
        self.assertEqual((rm.version, rm.items["M1"].fields["version"]), ("1.0.0.0", "1.0.0.0"))

    def test_old_numbers_say_what_was_handed_over(self):
        line = "### [x] {} M{} X | depends: none | gate: {} | signoff: {}\n"
        for ids, kind, handed, version in ((("0.0.1",), "d", True, "0.1.0.0"), (("0.0.1",), "d", False, "0.0.1.0"), (("0.0.1", "0.0.2", "0.1.3"), "d", False, "0.1.1.0"),
                                           (("1.4.1", "1.4.2"), "baseline", False, "1.4.0.0"), (("0.5",), "d", False, "0.0.1.0")):
            with self.subTest(ids=ids, handed=handed):
                rm = roadmap.Roadmap.parse("Version: 0.0.0.0\n" + "".join(line.format(i, n, kind, kind) for n, i in enumerate(ids, 1)))
                names = renumber._names(rm)
                short = ids[0].count(".") == 1
                groups = {names[i]: f"0.{i.split('.')[0]}" if short else i.rpartition(".")[0] for i in ids}
                new = roadmap.Roadmap.parse(renumber._roadmap_text(rm.render(), rm, names))
                renumber._count(new, groups, handed, 0)
                self.assertEqual(new.version, version)

    def test_every_milestone_gets_a_letter(self):
        names = ("Milestone 1 Core", "Milestone Polish", "Milestone 3: More", "Notes", "Milestone 7 Last")
        rm = roadmap.Roadmap.parse("Version: 0.0.0.0\n" + "".join(
            f"## {name}\n" + (f"### [ ] 0.0.{n} M{n} X | depends: none\n" if n < 4 else "") for n, name in enumerate(names, 1)))
        text = renumber._roadmap_text(rm.render(), rm, renumber._names(rm))
        self.assertEqual(re.findall(r"(?m)^## (.*)", text), ["Milestone A Core", "Milestone B Polish", "Milestone C More", "Notes", "Milestone D Last"])

    def test_tags_are_only_listed(self):
        self.prepare()
        self.repository()
        for tag in ("v0.1.0.0", "v0.0.1.0", "v0.2.0", "other"):
            subprocess.run(["git", "tag", tag], cwd=self.root, check=True)
        done = work.work("renumber", path=self.info)
        self.assertEqual(done["renumber"]["tags"], [["v0.0.1.0", "v0.1.0.0"]])  # the other one is right already
        self.assertEqual(self.asked("tag", "--list").split(), ["other", "v0.0.1.0", "v0.1.0.0", "v0.2.0"])

    def test_refused_with_open_changes(self):
        docs = self.prepare()
        self.repository()
        (docs / "design-record.md").write_text("changed", encoding="utf-8")
        said = work.work("renumber", path=self.info)["error"]
        self.assertRegex(said, r"Commit .*overlord/docs/design-record\.md")
        self.assertNotIn(".gitignore", said)
        self.assertTrue((docs / "checks" / "0.1.md").exists())

    def test_what_overlord_wrote_itself_is_no_open_change(self):
        docs = self.prepare()
        ignored, graph = docs / ".gitignore", self.root / "overlord/tooling/graph.md"
        ignored.write_text("# Mine\n/status.html\n/map/index.html\n", encoding="utf-8")  # as before v0.12
        self.repository()
        self.assertIn("renumber", self.check("0.2.1.1")["error"])  # also what an earlier command wrote
        self.assertIn("/time.md", ignored.read_text(encoding="utf-8"))
        self.assertIsNotNone(work.work("map", path=self.info).get("map"))
        self.assertIn("overlord:map", graph.read_text(encoding="utf-8"))
        with (self.root / "overlord/agent.md").open("a", encoding="utf-8") as other:
            other.write("\n")  # renumber does not touch it
        (docs / "step-brief.md").write_text("x\n", encoding="utf-8")
        done = work.work("renumber", path=self.info)
        self.assertEqual((done.get("error"), done["problems"]), (None, []))

    def test_the_first_call_after_an_update(self):
        docs = self.prepare()
        (docs / ".gitignore").write_text("/status.html\n/map/index.html\n", encoding="utf-8")
        self.repository()
        self.assertNotIn("error", work.work("renumber", path=self.info))

    def test_a_line_of_the_user_in_gitignore_is_an_open_change(self):
        docs = self.prepare()
        (docs / ".gitignore").write_text("/status.html\n", encoding="utf-8")
        self.repository()
        (docs / ".gitignore").write_text("/status.html\n/mine.md\n", encoding="utf-8")
        self.assertIn("overlord/docs/.gitignore", work.work("renumber", path=self.info)["error"])


if __name__ == "__main__":
    unittest.main()
