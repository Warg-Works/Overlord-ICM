"""`auto` never waits and takes the recommended choice, `risky` waits only for what is dangerous, `user` always waits. Each section decides for what happens in it."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignments  # noqa: E402
import choices  # noqa: E402
import decisions  # noqa: E402
import roadmap  # noqa: E402
from roadmap import GateError, Roadmap  # noqa: E402
import status  # noqa: E402
import work  # noqa: E402
from test_v04 import V04  # noqa: E402

RECORD = ("# Design Record\n\n## Decisions\n\n### D-1 Auth tokens for the public API\n\nModule: M1.\nChoice: signed tokens.\n\n"
          "### D-2 Colors\n\nModule: M1.\nChoice: blue.\n\n### D-3 New file format\n\nChoice: a version line.\n")


class Decisions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "overlord/docs").mkdir(parents=True)
        (self.root / decisions.RECORD).write_text(RECORD, encoding="utf-8")
        (self.root / "overlord/docs/roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0\n\n## Milestone A One | breaks: D-3\n### [ ] M1 A | depends: none\n## Backlog\n", encoding="utf-8")

    def waiting(self):
        return [d.id for d in decisions.read(self.root) if d.waits]

    def test_each_value_of_the_section_that_wrote_them(self):
        for plan, design, settled, left in (("user", "user", [], ["D-1", "D-2", "D-3"]), ("risky", "user", ["D-2"], ["D-1", "D-3"]),
                                            ("auto", "user", ["D-1", "D-2"], ["D-3"]), ("auto", "auto", ["D-1", "D-2", "D-3"], [])):
            with self.subTest(plan=plan, design=design):
                (self.root / decisions.RECORD).write_text(RECORD, encoding="utf-8")
                done = decisions.settle(self.root, {"3-plan": plan, "2.6": design})
                self.assertEqual([one["id"] for one in done], settled)
                self.assertEqual(self.waiting(), left)
        text = (self.root / decisions.RECORD).read_text(encoding="utf-8")
        self.assertIn("Approved by the agent on ", text)
        self.assertIn("(approval of 3-plan is auto): its choice stands.", text)
        self.assertIn("(approval of 2.6 is auto): its choice stands.", text)
        self.assertEqual(decisions.settle(self.root, {"3-plan": "auto", "2.6": "auto"}), [])  # once


class Hunts(unittest.TestCase):
    BOARD = "# Roadmap\n\nVersion: 0.0.0\n\n### [ ] M1 {title} | depends: none\n- [x] M1.1 F X | gate: g\n  - [x] M1.1.1 T Y | test: t.py | red: a | green: b\n## Backlog\n"

    def capped(self, approval, title="Lists"):
        rm = Roadmap.parse(self.BOARD.format(title=title))
        rm.approvals = {"3.6-hunt": approval}
        rm.limits = {**roadmap.limits.DEFAULTS, "max_hunts": 10}  # the last hunt is test_leftovers
        for _ in range(2):
            roadmap.hunt(rm, "M1", "failed", today="2026-12-20")
        return rm

    def test_the_limit_follows_the_approval_of_the_hunt(self):
        for approval, title, waits in (("user", "Lists", True), ("risky", "Store the data", True), ("risky", "Lists", False), ("auto", "Store the data", False)):
            with self.subTest(approval=approval, title=title):
                rm = self.capped(approval, title)
                said = roadmap._unfixed(rm, rm.items["M1"])[2]
                if waits:
                    self.assertIn("Ask the user", said)
                    with self.assertRaises(GateError):
                        roadmap.hunt(rm, "M1", "failed", today="2026-12-20")
                    continue
                self.assertNotIn("Ask the user", said)
                self.assertIn(f"approval of 3.6-hunt is {approval}", said)
                self.assertIn("add a task for each defect that the last one found", said)  # the recommended choice
                self.assertEqual(roadmap.hunt(rm, "M1", "failed", today="2026-12-20"), f"went on after 2 failed quality checks, as the approval of 3.6-hunt is {approval}")


class Disputes(unittest.TestCase):
    def test_an_unclear_specification_follows_the_approval_of_the_dispute(self):
        board = "# Roadmap\n\nVersion: 0.0.0\n\n### [ ] M1 A | depends: none\n- [ ] M1.1 F X\n  - [ ] M1.1.1 T Y | test: t.py\n## Backlog\n"
        for approval, waits in (("user", True), ("auto", False)):
            with self.subTest(approval):
                rm = Roadmap.parse(board)
                rm.approvals = {"3.4-dispute": approval}
                roadmap.dispute(rm, "M1.1.1", None)
                roadmap.dispute(rm, "M1.1.1", "skipped")  # the reviewer: the specification is unclear
                said = roadmap._disputed(rm, rm.items["M1.1.1"], "user")[2]
                self.assertEqual(said.startswith("Ask the user"), waits)
                if waits:
                    with self.assertRaises(GateError):
                        roadmap.dispute(rm, "M1.1.1", "passed")
                    continue
                self.assertIn("the test stands", said)
                self.assertIn("approval of 3.4-dispute is auto", roadmap.dispute(rm, "M1.1.1", "passed"))
                self.assertNotIn("dispute", rm.items["M1.1.1"].fields)


class Approvals(unittest.TestCase):
    def test_the_hunt_and_the_fixer_can_wait_or_not(self):
        for key in ("3.6-hunt", "3.4-fix", "3.4-dispute"):
            self.assertEqual(assignments.SECTIONS[key][2], "user")  # as before: these stops waited for the user
            for word in ("user", "risky", "auto"):
                self.assertEqual(assignments._approval(key, word), word)
        with self.assertRaisesRegex(ValueError, "approval is user, risky or auto"):
            assignments._approval("2.6", "risky")


class Project(V04):
    def approve(self, key, word):
        self.assertNotIn("error", work.work("assign", path=self.info, approvals=[f"{key}={word}"]))

    def test_a_decision_on_auto_is_approved_and_listed(self):
        (self.root / decisions.RECORD).write_text(RECORD.replace("### D-3 New file format\n\nChoice: a version line.\n", ""), encoding="utf-8")
        said = work.work("resume", path=self.info)
        self.assertNotIn("D-1", said.get("next_action", ""))
        self.assertEqual([d.id for d in decisions.read(self.root) if d.waits], [])
        listed = status.collect(self.info, {}, None, "x")["auto_choices"]
        self.assertEqual([(c["section"], c["item"]) for c in listed], [("3-plan", "D-1"), ("3-plan", "D-2")])
        self.assertIn("approved by the agent", listed[0]["what"])
        work.work("status", path=self.info, seen=True)  # the user looked
        self.assertEqual(status.collect(self.info, {}, None, "x")["auto_choices"], [])
        self.assertIn("D-1", (self.root / choices.FILE).read_text(encoding="utf-8"))  # the record keeps them

    def test_a_decision_on_user_waits(self):
        self.approve("3-plan", "user")
        (self.root / decisions.RECORD).write_text(RECORD, encoding="utf-8")
        work.work("resume", path=self.info)
        self.assertEqual([d.id for d in decisions.read(self.root) if d.waits], ["D-1", "D-2"])

    def failing(self, times):
        for _ in range(times):
            self.assertFalse(self.check("M1.1.1")["passed"])
        return work.work("resume", path=self.info)["next_action"]

    def test_the_fixer_limit_follows_the_approval_of_the_fix(self):
        (self.root / "overlord/_config/limits.json").write_text('{"builder_tries": 1, "fixer_patches": 1, "fixer_rounds": 1}', encoding="utf-8")
        said = self.failing(3)
        self.assertIn("Ask the user", said)  # the default of 3.4-fix is user
        self.approve("3.4-fix", "auto")
        said = work.work("resume", path=self.info)["next_action"]
        self.assertNotIn("Ask the user", said)
        self.assertIn("approval of 3.4-fix is auto", said)
        done = self.gate("M1.1.1")  # the recommended choice, without the user
        self.assertEqual((done.get("error"), done["step"]), (None, "3.4"), done)
        self.assertEqual([c["item"] for c in status.collect(self.info, {}, None, "x")["auto_choices"]], ["M1.1.1"])


class Words(unittest.TestCase):
    def test_the_agent_knows_the_rule(self):
        agent = (Path(__file__).resolve().parents[1] / "overlord/agent.md").read_text(encoding="utf-8")
        self.assertIn("Under `auto` take the option you recommend", agent)
        for name in ("overlord/3_development_loop/6_validate_module/skills.md", "overlord/3_development_loop/4_build_task/skills.md"):
            self.assertNotIn("also when approvals are on auto", (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8"))

    def test_the_models_of_the_roles_are_never_the_agents_choice(self):
        agent = (Path(__file__).resolve().parents[1] / "overlord/agent.md").read_text(encoding="utf-8")
        stops = agent.partition("Some stops are no approval and wait under any setting:")[2].partition("\n")[0]
        self.assertIn("the tool and model of a role", stops)
        self.assertIn("change one, or take a step over, only when the user asked for it", agent)
        self.assertIn("Never do a step that is not yours, also when you do not see its model: a session may see only the models of its own provider", agent)
        self.assertIn("each role has a session of its own, also with the same model", agent)
        for old in ("cannot start the assigned model. `user`: ask", "hand the step to another harness or model", "ask once to take over"):
            self.assertNotIn(old, agent)


if __name__ == "__main__":
    unittest.main()
