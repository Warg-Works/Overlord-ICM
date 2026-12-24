"""A module that leaves the design says so: the answer is recorded each time, a decision entry carries it, and the user decides what
changes what they get."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import roadmap  # noqa: E402
import test_release_cycle  # noqa: E402
import test_v04  # noqa: E402
import test_v12  # noqa: E402
import work  # noqa: E402
from workspace import set_cursor  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
ENTRY = ("### {id} {title}\nModule: {module}.{replaces} Ask the user: {ask}.\n- Problem: the plan forgot it.\n- Choice: one file for all.\n"
         "- Rejected, and why: many files, slower.\n- Cost: a day.\n- Look at it again when: files pass 1 GB.\n")


def entry(id, module="M1", ask="no", replaces="", title="One file"):
    return ENTRY.format(id=id, title=title, module=module, ask=ask, replaces=f" Replaces {replaces}." if replaces else "")


class Asked:
    """Turns the question on, which tests/__init__.py turns off for the tests of older versions. The plans wait for the user, so their decisions do too."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, roadmap, "ASK_DEVIATIONS", roadmap.ASK_DEVIATIONS)
        roadmap.ASK_DEVIATIONS = True
        work.work("assign", path=self.info, approvals=["3-plan=user"])
        self.assertNotIn("error", work.work("approve_plan", path=self.info, item="M1", approved=True))

    def deviate(self, outcome=None, markdown="", item="M1"):
        return work.work("deviate", path=self.info, item=item, outcome=outcome, markdown=markdown)

    def now(self):
        return work.work("resume", path=self.info)

    def field(self):
        return work._roadmap(self.info)[1].items["M1"].fields.get("deviates")


class Specified(Asked, test_v12.SpecifiedModule):
    def setUp(self):
        super().setUp()
        self.write_test("# @spec FR-1, NFR-1\n")
        self.assertNotIn("error", work.work("spec", path=self.info, outcome="passed", markdown="Read."))  # by a second reader, as before the design

    def decide(self, *entries, history=True):
        """Put entries into section 11 and rows for them into section 18."""
        text = self.doc.read_text(encoding="utf-8")
        text = text.replace("\n## 12. ", "\n" + "\n".join(entries) + "\n## 12. ", 1) if "\n## 12. " in text else re.sub(
            r"(\n## 11\. .*?)(?=\n## )", lambda m: m[1].rstrip() + "\n\n" + "\n".join(entries), text, count=1, flags=re.S)
        if history:
            text = text.rstrip() + "".join(f"\n| 2026-12-19 | {i} | M1 |" for e in entries for i in re.findall(r"^### (D-\d+)", e, re.M)) + "\n"
        self.doc.write_text(text, encoding="utf-8")

    def red(self):
        return work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")

    def test_the_question_comes_before_the_tests_and_none_is_an_answer_too(self):
        now = self.now()
        self.assertEqual((now["step"], now["item"], now["assigned"]["role"]), ("3.1", "M1", "planner"))
        self.assertIn("Say whether module M1 needs something", now["next_action"])
        self.assertIn("deviate --id M1 --outcome passed", now["next_action"])
        self.assertIn("Say whether module M1", work.work("gate", path=self.info, item="M1.1.1")["error"])
        self.assertTrue(self.deviate("passed")["next_action"].startswith("Write a failing test for M1.1.1"))
        self.assertEqual(self.field(), "none")

    def test_a_small_one_goes_on_with_its_entry_and_is_listed_for_the_user(self):
        self.decide(entry("D-21"))
        self.assertTrue(self.deviate("passed")["next_action"].startswith("Write a failing test"))
        self.assertEqual(self.field(), "D-21")
        self.assertEqual(work._unaccepted(self.info), "")
        listed = work._own_decisions(self.info, "M1")
        self.assertEqual(listed, ["D-21 One file: one file for all."])

    def test_an_entry_that_lacks_something_is_refused(self):
        self.decide(entry("D-21").replace("- Cost: a day.\n", ""), history=False)
        said = self.deviate("passed")["error"]
        self.assertIn("D-21 does not say: cost", said)
        self.assertIn("section 18 has no row that names D-21", said)
        self.assertIsNone(self.field())

    def test_what_the_user_gets_waits_for_their_yes_when_the_plan_does(self):
        work.work("assign", path=self.info, approvals=["1=auto", "3.7=auto"])
        for ask in ("yes, another file format", ""):  # in doubt it waits
            with self.subTest(ask=ask):
                self.setUp()
                self.decide(entry("D-21", ask=ask) if ask else entry("D-21").replace(" Ask the user: no.", ""))
                now = self.deviate("passed")
                self.assertEqual(now["step"], "3.1")
                self.assertTrue(now["next_action"].startswith("Ask the user about D-21"), now["next_action"])
                self.assertIn("D-21", work.work("gate", path=self.info, item="M1.1.1")["error"])
                self.assertIn("not shown", work.work("spec", path=self.info, approved=True)["error"])
                shown = work.work("spec", path=self.info)
                self.assertIn("D-21 waits for the user", shown["requirements_changed"])
                self.assertIn("- Choice: one file for all.", shown["decisions"][0])
                r = work.work("spec", path=self.info, approved=True)
                self.assertTrue(r.get("requirements_accepted"), r)
                self.assertTrue(self.now()["next_action"].startswith("Write a failing test"))
                self.assertIn("Agreed by the user on ", self.doc.read_text(encoding="utf-8"))

    def test_a_module_that_waits_for_the_yes_goes_on_with_it(self):
        self.decide(entry("D-21", ask="yes"))
        self.assertIn("Ask the user about D-21", self.deviate("passed")["next_action"])
        self.assertTrue(work.work("wait", path=self.info, item="M1", markdown="One file?")["blocked"])
        work.work("spec", path=self.info)
        said = work.work("spec", path=self.info, approved=True)
        self.assertEqual((said.get("requirements_accepted"), said.get("waiting")), (True, None))
        self.assertTrue(self.now()["next_action"].startswith("Write a failing test"))

    def test_an_answer_about_a_module_is_said_until_the_module_is_done(self):
        work.work("wait", path=self.info, item="M1", markdown="With tax?")
        work.work("wait", path=self.info, item="M1", outcome="passed", markdown="Yes")
        self.assertTrue(self.now()["next_action"].endswith("What M1 waited for is there: With tax? “Yes”."))
        said = self.deviate("passed")
        self.assertEqual(said["item"], "M1.1.1")
        self.assertTrue(said["next_action"].endswith("What M1 waited for is there: With tax? “Yes”."), said["next_action"])

    def test_a_yes_holds_for_what_was_shown_and_survives_being_replaced(self):
        self.decide(entry("D-21", ask="yes"))
        self.deviate("passed")
        work.work("spec", path=self.info)
        self.assertTrue(work.work("spec", path=self.info, approved=True).get("requirements_accepted"))
        agreed = self.doc.read_text(encoding="utf-8")
        self.doc.write_text(agreed.replace("### D-21 One file\n", "### D-21 One file\nReplaced by D-30.\n"), encoding="utf-8")
        self.assertEqual(work._unaccepted(self.info), "")
        self.doc.write_text(agreed.replace("one file for all", "two files"), encoding="utf-8")
        self.assertIn("D-21", work._unaccepted(self.info))

    def test_found_later_the_planner_writes_it_before_the_work_goes_on(self):
        self.deviate("passed")
        self.red()
        self.assertTrue(self.now()["next_action"].startswith("Write least code"))
        self.assertIn("Say with --markdown", self.deviate()["error"])
        now = self.deviate(markdown="The interface of D-2 cannot carry sizes.")
        self.assertEqual((now["step"], now["assigned"]["role"]), ("3.1", "planner"))
        self.assertIn("Write the deviation of module M1 as D-2", now["next_action"])
        self.assertIn("The interface of D-2", (self.root / "overlord/docs/reviews/M1.md").read_text(encoding="utf-8"))
        self.assertIn("Write the deviation", work.work("gate", path=self.info, item="M1.1.1")["error"])
        self.assertIn("Write the deviation", work._brief(self.info, now))
        self.assertIn("no new entry", self.deviate("passed")["error"])
        self.decide(entry("D-21"))
        self.assertTrue(self.deviate("passed")["next_action"].startswith("Write least code"))
        self.deviate(markdown="Again.")
        self.assertIn("Say with --markdown", self.deviate("skipped")["error"])
        self.assertTrue(self.deviate("skipped", "The document says it in section 7.")["next_action"].startswith("Write least code"))
        self.assertEqual(self.field(), "D-21")

    def test_an_entry_that_nobody_declared_is_noticed(self):
        self.deviate("passed")
        self.decide(entry("D-21"))
        self.assertIn("D-21", self.now()["next_action"])
        self.assertEqual(self.now()["step"], "3.1")

    def test_the_briefs_and_the_reviewer_get_the_decisions_that_touch_the_module(self):
        self.decide(entry("D-7", module="M9", title="Old way") + "Replaced by D-21.\n", entry("D-8", module="M9", title="Elsewhere"),
                    entry("D-9", module="M9", title="For FR-1"), entry("D-21", replaces="D-7"))
        self.deviate("passed")
        self.red()
        brief = work._brief(self.info, {"step": "3.4", "status": "Active", "next_action": "Write least code to make M1.1.1 pass"})
        part = brief.partition("## Decisions that touch M1")[2].partition("\n## ")[0]
        self.assertIn("- D-21 One file (replaces D-7): one file for all.", part)
        self.assertIn("D-9", part)
        self.assertNotIn("D-8", part)
        self.assertNotIn("- D-7", part)
        self.assertIn("D-21", " ".join(work.work("review", path=self.info, item="M1")["reviewer"]["decisions"]))

    def test_verify_checks_the_references(self):
        self.deviate("passed")
        self.red()
        for entries, says in (((entry("D-7", module="M9"), entry("D-21", replaces="D-7")), "D-21 replaces D-7, which does not say “Replaced by D-21”"),
                              ((entry("D-21", replaces="D-70"),), "D-21 replaces D-70, which does not exist"),
                              ((entry("D-21") + "Replaced by D-22.\n", entry("D-22", module="M9")), "D-21 is replaced by D-22, which does not say “Replaces D-21”"),
                              ((entry("D-21"), entry("D-21")), "D-21 stands twice")):
            with self.subTest(says):
                before = self.doc.read_text(encoding="utf-8")
                self.decide(*entries)
                self.assertIn(says, " ".join(work.work("gate", path=self.info, verify=True)["problems"]))
                self.doc.write_text(before, encoding="utf-8")
        self.decide(entry("D-7", module="M9") + "Replaced by D-21.\n", entry("D-21", replaces="D-7"))
        self.deviate("passed")
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])

    def test_a_module_under_way_when_the_project_updated_is_not_judged(self):
        self.red()
        log = self.root / "overlord/docs/checks/M1.md"
        log.write_text(re.sub(r'"overlord":"[\d.]+"', '"overlord":"0.12.24"', log.read_text(encoding="utf-8")), encoding="utf-8")
        self.assertTrue(self.now()["next_action"].startswith("Write least code"))
        self.decide(entry("D-21"), entry("D-21"))
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])

    def test_on_the_light_path_the_entry_is_not_checked_but_the_yes_is_needed(self):
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("| covers:", "| path: light | covers:"), encoding="utf-8")
        self.assertIn("Say whether module M1", self.now()["next_action"])
        self.decide("### D-21 One file\nModule: M1. Ask the user: no.\nChoice: one file.\n", history=False)
        self.assertNotIn("error", self.deviate("passed"))
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("Ask the user: no", "Ask the user: yes"), encoding="utf-8")
        self.assertTrue(self.now()["next_action"].startswith("Ask the user about D-21"))


class Older(Asked, test_v04.V04):
    """A project without a specification: its decisions stand in the design record."""

    def setUp(self):
        super().setUp()
        self.record = self.docs / "design-record.md"

    def test_the_same_entries_in_the_design_record(self):
        self.assertIn("design record", self.now()["next_action"])
        self.record.write_text("# Design Record\n\nInterface: nonvisual\n\n## Risks\n\nNone.\n", encoding="utf-8")
        self.deviate(markdown="Needs a cache.")
        self.assertIn("## Decisions", self.now()["next_action"])
        self.record.write_text(self.record.read_text(encoding="utf-8") + "\n## Decisions\n\n" + entry("D-1", ask="yes") + "\n## Security\n\nNone.\n", encoding="utf-8")
        self.assertTrue(self.deviate("passed")["next_action"].startswith("Ask the user about D-1"))
        self.assertIn("not shown", work.work("spec", path=self.info, approved=True)["error"])
        self.assertIn("D-1 waits for the user", work.work("spec", path=self.info)["requirements_changed"])
        self.assertTrue(work.work("spec", path=self.info, approved=True)["requirements_accepted"])
        self.assertTrue(self.now()["next_action"].startswith("Write a failing test"))
        self.assertIn("There is no docs/specification.md", work.work("spec", path=self.info)["error"])

    def test_signoff_waits_too(self):
        self.record.write_text("# Design Record\n\n## Decisions\n\n" + entry("D-1", ask="yes"), encoding="utf-8")
        self.assertIn("D-1", work.work("gate", path=self.info, item="M1", signoff=True, approved=True)["error"])


class Releases(test_release_cycle.ReleaseCycle):
    def test_decisions_survive_the_next_release_and_a_new_design(self):
        kept = entry("D-1").replace("Module: M1. ", "")
        self.write("design-record.md", "# Design Record\n\nThe first design.\n\n## Decisions\n\nNone before.\n\n" + kept + "\n## Risks\n\nNone.\n")
        self.first_release()
        complete = self.info.read_text(encoding="utf-8")
        self.assertNotIn("error", self.do("next_release"))
        now = self.read("design-record.md")
        self.assertIn(kept.strip(), now)
        self.assertNotIn("The first design", now)
        self.assertNotIn("## Risks", now)
        self.info.write_text(complete, encoding="utf-8")  # the cursor write was lost
        self.assertNotIn("error", self.do("next_release"))
        self.assertEqual(self.read("design-record.md"), now)
        set_cursor(self.info, "2.1", "overlord/2_architecture_and_planning/1_user_flows/skills.md", "Go on.", session="Next Release")
        self.write("scope-and-acceptance.md", "# Scope and Acceptance\n\n## In Scope\n- FR-2: Subtract\n## Deferred\n")
        self.assertNotIn("error", self.do("save_design", markdown="Interface: nonvisual\n\n## Decisions\n\n### D-2 New\nChoice: a.\n\n## Risks\n\nNone.", stack_needs=["script"]))
        saved = self.read("design-record.md")
        self.assertIn(kept.strip(), saved)
        self.assertLess(saved.index("### D-2"), saved.index("## Risks"))
        self.assertLess(saved.index("### D-1"), saved.index("## Risks"))


class Texts(unittest.TestCase):
    def test_the_steps_say_it(self):
        read = lambda name: " ".join((REPO / "overlord" / name).read_text(encoding="utf-8").split())  # noqa: E731
        plan = read("3_development_loop/1_finalize_module_plan/skills.md")
        for words in ("every time", "specification.md#5-while-it-is-being-built", "deviate --id"):
            self.assertIn(words, plan)
        guide = read("guides/specification.md")
        for words in ("Ask the user: yes", "Ask the user: no", "In doubt", "Replaces D-7", "Replaced by D-21", "section 18"):
            self.assertIn(words, guide)
        for name in ("4_build_task", "6_validate_module/review", "7_user_check"):
            self.assertIn("deviat", read(f"3_development_loop/{name}/skills.md"), name)


for case in (Specified, Older, Releases):
    for name in {n for base in case.__mro__[1:] for n in vars(base) if n.startswith("test")} - set(vars(case)):
        setattr(case, name, None)
del case

if __name__ == "__main__":
    unittest.main()
