"""Versions follow Semantic Versioning: a finished milestone is a release, each signed-off module before it a numbered pre-release."""
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import decisions  # noqa: E402
import roadmap  # noqa: E402
from roadmap import Roadmap, RoadmapError  # noqa: E402
import versions  # noqa: E402

PLAN = """# Roadmap

Version: 0.3.0
Released: 0.3.0

## Milestone A Trade{a}
### [ ] M1 Goods | depends: none
### [ ] M2 Orders | depends: M1
## Milestone B Editor{b}
### [ ] M3 Windows | depends: M2
## Milestone C Later{c}

What comes later.

## Backlog
"""


def plan(a="", b="", c="", **more):
    return Roadmap.parse(PLAN.format(a=a, b=b, c=c, **more))


def sign(rm, *modules):
    found = []
    for module in modules:
        rm.items[module].fields["signoff"] = "2026-12-20"
        rm.count_module(rm.items[module])
        found.append(rm.items[module].fields["version"])
    return found


class Order(unittest.TestCase):
    def test_semantic_versioning_with_the_old_versions_read_as_three_numbers(self):
        ordered = ["0.0.0.6", "0.1.0", "0.3.0.0", "0.3.6.2", "0.4.0-1", "0.4.0-2", "0.4.0-10", "0.4.0", "0.4.1-1", "0.4.1", "0.5.0", "1.0.0-1", "1.0.0"]
        self.assertEqual(sorted(reversed(ordered), key=versions.key), ordered)
        self.assertEqual(versions.key("0.3.6.2"), versions.key("0.3.6"))

    def test_other_forms_of_the_same_version(self):
        self.assertEqual([versions.python(v) for v in ("0.4.0-7", "0.4.0")], ["0.4.0.dev7", "0.4.0"])
        self.assertEqual([versions.windows(v) for v in ("0.4.0-7", "0.4.0")], ["0.4.0.7", "0.4.0.65535"])


class Releases(unittest.TestCase):
    def test_each_milestone_knows_its_version_when_it_is_planned(self):
        self.assertEqual(plan().releases(), {"Milestone A Trade": "0.4.0", "Milestone B Editor": "0.5.0", "Milestone C Later": "0.6.0"})
        self.assertEqual(plan(b=" | fixes").releases()["Milestone B Editor"], "0.4.1")
        self.assertEqual(plan(b=" | breaks: D-3").releases()["Milestone B Editor"], "0.5.0")  # below 1.0.0 a break raises MINOR
        rm = Roadmap.parse(PLAN.format(a="", b=" | breaks: D-3", c="").replace("0.3.0", "1.2.3"))
        self.assertEqual(rm.releases(), {"Milestone A Trade": "1.3.0", "Milestone B Editor": "2.0.0", "Milestone C Later": "2.1.0"})
        self.assertEqual(plan(c=" | release: 2.0.0").releases()["Milestone C Later"], "2.0.0")

    def test_omega_is_one_and_earlier_when_the_user_says_so(self):
        rm = Roadmap.parse(PLAN.format(a="", b="", c="").replace("Milestone C Later", "Milestone Omega Check everything"))
        self.assertEqual(rm.releases()["Milestone Omega Check everything"], "1.0.0")
        self.assertEqual(plan(b=" | release: 1.0.0").releases(), {"Milestone A Trade": "0.4.0", "Milestone B Editor": "1.0.0", "Milestone C Later": "1.1.0"})

    def test_what_a_heading_may_say(self):
        for wrong in (" | breaks", " | soon", " | release: 0.2.0", " | release: 1.0"):
            with self.subTest(wrong), self.assertRaises(RoadmapError):
                plan(b=wrong).check_milestones()
        plan(b=" | breaks: D-3 | release: 1.0.0").check_milestones()

    def test_a_breaking_release_is_a_decision_that_waits_for_the_user(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "overlord/docs").mkdir(parents=True)
            (root / "overlord/docs/roadmap.md").write_text(PLAN.format(a="", b=" | breaks: D-2", c=""), encoding="utf-8")
            (root / "overlord/docs/design-record.md").write_text("# Design Record\n\n## Decisions\n\n### D-1 Files\n\nAsk the user: no\n\n### D-2 New format\n\nAsk the user: no\n", encoding="utf-8")
            self.assertEqual([d.id for d in decisions.read(root) if d.waits], ["D-2"])
            self.assertIn("D-2", decisions.undecided(root))


class PreReleases(unittest.TestCase):
    def test_each_module_is_a_numbered_pre_release_of_its_milestone(self):
        rm = plan()
        self.assertEqual(sign(rm, "M1"), ["0.4.0-1"])
        self.assertFalse(rm.completes(rm.items["M1"]))
        self.assertEqual(sign(rm, "M2"), ["0.4.0-2"])
        self.assertEqual((rm.version, rm.released), ("0.4.0-2", "0.3.0"))
        self.assertTrue(rm.completes(rm.items["M2"]))
        self.assertEqual(sign(rm, "M3"), ["0.5.0-1"])  # the next milestone, before the handoff
        rm.finish()
        self.assertEqual((rm.version, rm.released), ("0.5.0", "0.5.0"))
        self.assertIn("Released: 0.5.0\n", rm.render())

    def test_a_handoff_gives_the_plain_version_once(self):
        rm = plan()
        sign(rm, "M1", "M2")
        rm.finish()
        rm.finish()
        self.assertEqual((rm.version, rm.released), ("0.4.0", "0.4.0"))
        rm.finish(taken=True)  # handed over again after its records were archived: a fix
        self.assertEqual(rm.version, "0.4.1")

    def test_features_give_no_version(self):
        rm = Roadmap.parse(PLAN.format(a="", b="", c="").replace("### [ ] M2", "- [ ] M1.1 F Store\n  - [ ] M1.1.1 T Keeps | test: t.py\n### [ ] M2"))
        rm.items["M1.1.1"].done = True
        rm.items["M1.1"].done = True
        rm.items["M1.1.1"].fields.update(red="a", green="b")
        rm.items["M1.1"].fields["gate"] = "b"
        rm.items["M1"].done = True
        self.assertEqual(rm.version, "0.3.0")

    def test_a_fix_before_and_after_the_release(self):
        rm = plan()
        sign(rm, "M1")
        self.assertEqual(rm.count_fix(), "0.4.0-2")  # the release in progress
        sign(rm, "M2")
        self.assertEqual(rm.version, "0.4.0-3")
        rm.finish()
        self.assertEqual(rm.count_fix(), "0.5.0-1")  # milestone B is next and has a module
        rm = plan()
        sign(rm, "M1", "M2")
        rm.finish()
        rm = Roadmap.parse(rm.render().replace("### [ ] M3 Windows | depends: M2\n", ""))
        self.assertEqual(rm.count_fix(), "0.4.1-1")  # nothing else is planned: a release that only repairs
        rm.finish()
        self.assertEqual(rm.version, "0.4.1")


class Migration(unittest.TestCase):
    """Old versions stay as they are written; what comes now sorts after them."""
    WENT_ON = ("# Roadmap\n\nVersion: 0.3.6.2\n\n## Milestone A One\n### [x] M1 A | depends: none | gate: g | signoff: d | version: 0.1.0.0\n"
               "## Milestone B Two\n### [x] M2 B | depends: none | gate: g | signoff: d | version: 0.2.0.0\n"
               "## Milestone C Three\n### [x] M3 C | depends: none | gate: g | signoff: d | version: 0.3.0.0\n"
               "## Milestone D Four\n### [x] M4 D | depends: none | gate: g | signoff: d | version: 0.3.1.0\n"
               "### [x] M5 E | depends: none | gate: g | signoff: d | version: 0.3.6.0\n### [ ] M6 F | depends: none\n- [x] M6.1 F Half | gate: g\n"
               "## Milestone E Five\n\nLater.\n\n## Backlog\n")

    def test_a_project_that_released_and_went_on(self):
        rm = Roadmap.parse(self.WENT_ON)
        self.assertEqual((rm.version, rm.released), ("0.3.6.2", "0.3.0"))
        self.assertEqual(rm.render(), self.WENT_ON)  # nothing is rewritten until a new version comes
        self.assertEqual(rm.releases(), {"Milestone D Four": "0.4.0", "Milestone E Five": "0.5.0"})
        self.assertEqual(sign(rm, "M6"), ["0.4.0-1"])
        self.assertGreater(versions.key(rm.version), versions.key("0.3.6.9"))
        self.assertIn("Version: 0.4.0-1\nReleased: 0.3.0\n", rm.render())
        self.assertIn("version: 0.3.6.0", rm.render())
        rm.finish()
        self.assertEqual(rm.version, "0.4.0")

    def test_projects_that_released_nothing_yet(self):
        unreleased = Roadmap.parse("# Roadmap\n\nVersion: 0.0.0.6\n\n## Milestone A Core\n### [ ] M1 A | depends: none\n- [x] M1.1 F X | gate: g\n## Backlog\n")
        self.assertEqual((unreleased.released, sign(unreleased, "M1")), ("0.0.0", ["0.1.0-1"]))
        third = Roadmap.parse("# Roadmap\n\nVersion: 0.0.2.1\n\n## Milestone A Parts\n### [x] M1 A | depends: none | gate: g | signoff: d | version: 0.0.1.0\n"
                               "### [x] M2 B | depends: none | gate: g | signoff: d | version: 0.0.2.0\n### [ ] M3 C | depends: none\n## Backlog\n")
        self.assertEqual(sign(third, "M3"), ["0.1.0-1"])
        self.assertTrue(third.completes(third.items["M3"]))
        bare = Roadmap.parse("# Roadmap\n\nVersion: 0.0.3.0\n\n### [x] M1 A | depends: none | gate: g | signoff: d | version: 0.0.3.0\n## Backlog\n")
        bare.finish()  # a project without milestones, handed over after the update
        self.assertEqual(bare.version, "0.1.0")
        counted = Roadmap.parse("# Roadmap\n\nVersion: 0.2.1.3\n\n### [ ] M4 A | depends: none\n## Backlog\n")
        counted.finish()  # work that the old versions counted, handed over without a module signed off since
        self.assertEqual((counted.version, counted.released), ("0.3.0", "0.3.0"))

    def test_a_finished_milestone_that_waits_for_its_handoff(self):
        rm = Roadmap.parse("# Roadmap\n\nVersion: 0.4.0.0\n\n## Milestone D Four\n### [x] M4 D | depends: none | gate: g | signoff: d | version: 0.4.0.0\n## Milestone E\n\nLater.\n")
        rm.finish()
        self.assertEqual((rm.version, rm.released), ("0.4.0.0", "0.4.0"))  # it was 0.4.0 already
        self.assertEqual(rm.releases(), {"Milestone E": "0.5.0"})

    def test_a_release_that_only_repairs_still_sorts_after_the_old_versions(self):
        rm = Roadmap.parse(self.WENT_ON.replace("## Milestone D Four", "## Milestone D Four | fixes"))
        self.assertEqual(rm.releases()["Milestone D Four"], "0.3.7")


class Merged(unittest.TestCase):
    """Two branches each signed off a module of the same milestone: who reaches dev first keeps its number."""

    def test_the_later_one_takes_the_next_number(self):
        base = plan(b="").render()
        first, second = Roadmap.parse(base), Roadmap.parse(base)
        sign(first, "M1")
        sign(second, "M3")
        rm = Roadmap.parse(second.render())
        rm.items["M1"].fields.update(first.items["M1"].fields)
        roadmap.recount(rm, Roadmap.parse(base), first, second)
        self.assertEqual((rm.items["M1"].fields["version"], rm.items["M3"].fields["version"], rm.version), ("0.4.0-1", "0.5.0-1", "0.5.0-1"))
        second = Roadmap.parse(base)
        sign(second, "M2")
        rm = Roadmap.parse(second.render())
        rm.items["M1"].fields.update(first.items["M1"].fields)
        roadmap.recount(rm, Roadmap.parse(base), first, second)
        self.assertEqual((rm.items["M1"].fields["version"], rm.items["M2"].fields["version"], rm.version), ("0.4.0-1", "0.4.0-2", "0.4.0-2"))


if __name__ == "__main__":
    unittest.main()
