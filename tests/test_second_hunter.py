"""A hunt whose provider refuses, or is at its limit, goes to a second hunter of another provider, or the user says who hunts."""
from pathlib import Path
import re
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignments  # noqa: E402
import test_v09  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SHIPPED = (REPO / "overlord/_config/assignments.md").read_text(encoding="utf-8")
FIRST, SECOND = "opencode gpt-6.2-sol max", "opencode opus high"


class Table(unittest.TestCase):
    def test_the_second_hunter_stands_outside_the_tables(self):
        """An Overlord before v0.24 stops at a table row that it does not know, and writes the tables again without what it does not know."""
        text = assignments.assign(SHIPPED, {"hunter": FIRST, "second-hunter": SECOND})
        self.assertEqual(assignments.second_hunter(text), {"harness": "opencode", "model": "opus", "effort": "high"})
        self.assertEqual([line for line in text.splitlines() if "opus high" in line and not line.startswith("- ")], [f"Second hunter: {SECOND}"])
        self.assertEqual(set(assignments.roles(text)), set(assignments.ROLES))
        again = assignments._table(text, *assignments._rows(text))
        self.assertEqual(assignments.second_hunter(again), assignments.second_hunter(text))

    def test_it_is_optional_and_can_go_again(self):
        self.assertIsNone(assignments.second_hunter(SHIPPED))
        text = assignments.assign(SHIPPED, {"second-hunter": SECOND})
        self.assertEqual(assignments.assign(text, {"second-hunter": "none"}), SHIPPED)
        for end in ("\n", "\r\n"):
            old = SHIPPED.replace("\nSecond hunter: none\n", "").replace("\n", end)  # of a project from before v0.24
            self.assertIsNone(assignments.second_hunter(old))
            new = assignments.assign(old, {"second-hunter": SECOND})
            self.assertTrue(new.startswith(old.rstrip()) and new.endswith(f"{end}{end}Second hunter: {SECOND}{end}"))
            self.assertEqual(assignments.assign(new, {"second-hunter": "codex"}).count(end), new.count(end))

    def test_it_needs_another_provider(self):
        for first, second in ((FIRST, "opencode gpt-6.3-astra high"), (FIRST, "codex"), ("claude-code", "opencode opus high"), (SECOND, "claude-code claude-opus-5-6"), ("opencode acme/one", "opencode acme/two")):
            with self.subTest(first=first, second=second), self.assertRaisesRegex(ValueError, "another provider"):
                assignments.assign(SHIPPED, {"second-hunter": second, "hunter": first})
        for wrong in ("opencode gp*t", "op/en x"):
            with self.subTest(wrong), self.assertRaisesRegex(ValueError, "second-hunter is"):
                assignments.assign(SHIPPED, {"second-hunter": wrong})

    def test_a_model_that_somebody_else_passes_on_is_that_of_its_maker(self):
        for first, second in (("opencode openrouter/openai/gpt-6.2-sol", "opencode openrouter/anthropic/claude-opus-5-6"), ("opencode github-copilot/gpt-6.2-sol", "opencode github-copilot/claude-opus-5.6")):
            self.assertEqual(assignments.called(assignments.second_hunter(assignments.assign(SHIPPED, {"hunter": first, "second-hunter": second}))), second)
        with self.assertRaisesRegex(ValueError, 'another provider than codex. With --owner "hunter=codex" that one does the quality check from now on'):
            assignments.assign(SHIPPED, {"hunter": "opencode openrouter/openai/gpt-6.2-sol", "second-hunter": "codex"})

    def test_the_choices_are_models_of_other_providers(self):
        text = assignments.assign(SHIPPED, {"preset": "standard"})
        self.assertEqual(assignments.choices(text, [assignments.row_of(FIRST)]), ["opencode opus high", "opencode fable high"])
        self.assertEqual(assignments.choices(text, [assignments.row_of(SECOND)]), ["opencode gpt-6.3-astra high", "opencode gpt-6.2-sol xhigh"])


class Refused(test_v09.Fixing):
    features = test_v09.Hunt.features

    def setUp(self):
        super().setUp()
        self.features()

    def assign(self, *owners):
        result = work.work("assign", path=self.info, owners=owners)
        self.assertNotIn("error", result)
        return result

    def who(self, result):
        return result["assigned"]["role"], assignments.called(result["assigned"])

    def test_the_second_hunter_goes_on_in_a_fresh_session(self):
        said = self.assign(f"hunter={FIRST}", f"second-hunter={SECOND}")
        self.assertEqual(said["second_hunter"], {"harness": "opencode", "model": "opus", "effort": "high"})
        self.assertEqual((self.who(said), "instead" in said["assigned"]), (("hunter", FIRST), False))
        r = self.hunt("refused", "cyber_policy: This content was flagged.")
        self.assertNotIn("error", r)
        self.assertEqual((r["step"], r["assigned"]["key"], self.who(r), r["assigned"]["session"]), ("3.6", "3.6-hunt", ("hunter", SECOND), "new for each job"))
        self.assertRegex(r["assigned"]["instead"], rf"^the provider of {re.escape(FIRST)} refused the hunt on \d{{4}}-\d\d-\d\d$")
        self.assertIn(f"That is {SECOND} now, in a fresh session, as the provider of {FIRST} refused the quality check", r["next_action"])
        self.assertIn(f"not hunted by: {FIRST} (refused 20", self.roadmap())
        self.assertNotIn("hunts:", self.roadmap())  # it counts as none
        self.assertEqual(self.who(work.work("status", path=self.info)), ("hunter", SECOND))
        r = self.hunt("passed", "No bugs found.")
        self.assertEqual(r["assigned"]["key"], "3.6-docs")
        log = self.log("reviews/M1.md")
        self.assertRegex(log, rf"quality check, not done\n\nThe provider of {re.escape(FIRST)} refused the quality check on \S+\. It said: cyber_policy: This content was flagged\.")
        self.assertRegex(log, rf"quality check, passed\n\nTester: {re.escape(SECOND)}\. The provider of {re.escape(FIRST)} refused the quality check on \S+\.\n\nNo bugs found\.")

    def test_every_hunt_says_who_hunted_and_whether_the_same_model_made_the_module(self):
        self.assign(f"hunter={FIRST}", "planner=opencode opus high", "builder=opencode gpt-6.2-sol xhigh")
        self.hunt("failed", "main.py:1 is wrong")
        self.assertIn(f"quality check, failed\n\nTester: {FIRST}, in a fresh session, as the same model built the module.\n\nmain.py:1 is wrong", self.log("reviews/M1.md"))
        self.assign("second-hunter=claude-code claude-opus-5-6")
        self.add("- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n")
        self.build("M1.2.1", "M1.2")
        self.hunt("limit")
        self.hunt("passed", "No bugs found.")
        self.assertRegex(self.log("reviews/M1.md"), r"Tester: claude-code claude-opus-5-6, in a fresh session, as the same model planned the module\. The usage limit of opencode gpt-6.2-sol max was reached on \S+\.\n")

    def test_without_a_named_harness_nothing_is_said_about_the_hunter(self):
        self.hunt("passed", "No bugs found.")
        self.assertIn("quality check, passed\n\nNo bugs found.", self.log("reviews/M1.md"))

    def test_without_a_second_hunter_the_user_says_who_also_on_auto(self):
        self.assign("preset=standard")
        work.work("assign", path=self.info, approvals=["3.6-hunt=auto"])
        r = self.hunt("limit", "Try again on Friday.")
        self.assertEqual((r["step"], r["assigned"]["role"]), ("3.6", "builder"))  # whoever hunts may not be able to answer
        for words in ("Ask the user who hunts for bugs in module M1", f"the usage limit of {FIRST} was reached", f"opencode opus high, or opencode fable high, or waiting until the limit of {FIRST} ends and then work.py assign --owner \"hunter={FIRST}\".",
                      "in this folder", "work.py wait --id M1"):
            self.assertIn(words, r["next_action"])
        there = "Named on dev, a second tester is known in the folder of a module only after work.py merge there."
        self.assertNotIn(there, r["next_action"])
        self.write("overlord/_config/branches.json", '{"parallel_modules": true}')
        self.assertIn(f"Then resume. {there}", work.work("status", path=self.info)["next_action"])
        waits = work.work("wait", path=self.info, item="M1", markdown="Who hunts M1?")
        self.assertNotIn("error", waits)
        r = work.work("wait", path=self.info, item="M1", outcome="passed", markdown="Opus")
        self.assertIn("Ask the user who hunts", r["next_action"])
        r = self.assign(f"second-hunter={SECOND}")
        self.assertEqual((self.who(r), r["assigned"]["key"]), (("hunter", SECOND), "3.6-hunt"))

    def test_the_first_one_may_hunt_after_all_when_the_user_says_so(self):
        self.assign("preset=standard")
        self.hunt("limit")
        self.assertNotIn("not hunted by", self.hunt("passed", "No bugs found.").get("next_action"))
        self.assertNotIn("not hunted by", self.roadmap())
        self.assertRegex(self.log("reviews/M1.md"), rf"Tester: {re.escape(FIRST)}, in a fresh session, as the same model built the module\. The usage limit of {re.escape(FIRST)} was reached on ")

    def test_the_first_one_gets_the_hunt_back_when_its_limit_has_ended(self):
        self.assign("preset=standard")
        self.hunt("limit")
        table = (self.info.parent.parent / "_config/assignments.md").read_text(encoding="utf-8")
        r = self.assign(f"hunter={FIRST}")
        self.assertEqual((self.who(r), r["assigned"]["key"], "instead" in r["assigned"]), (("hunter", FIRST), "3.6-hunt", False))
        self.assertTrue(r["next_action"].startswith("Do the quality check of module M1"))
        self.assertNotIn("not hunted by", self.roadmap())
        self.assertEqual((self.info.parent.parent / "_config/assignments.md").read_text(encoding="utf-8"), table)

    def test_whom_the_user_names_hunts_also_with_the_provider_of_the_second_one(self):
        self.assign("preset=standard", f"second-hunter={SECOND}")
        self.hunt("refused", "It was flagged.")
        r = self.hunt("limit", "Try again on Friday.", sender=SECOND)
        self.assertIn(f'waiting until the limit of {SECOND} ends and then work.py assign --owner "second-hunter={SECOND}"', r["next_action"])
        for named in ("opencode fable high", SECOND):
            self.assertEqual(self.who(self.assign(f"second-hunter={named}")), ("hunter", named))
        self.assertIn(f"not hunted by: {FIRST} (refused", self.roadmap())
        self.assign("reviewer=codex")  # no word about who hunts
        self.assertIn(f"not hunted by: {FIRST} (refused", self.roadmap())
        self.assertEqual(self.who(self.assign("preset=standard-claude")), ("hunter", "opencode fable high"))

    def test_the_same_refusal_said_twice_is_no_word_about_the_second_one(self):
        self.assign("preset=standard", f"second-hunter={SECOND}")
        self.assertEqual(self.hunt("limit", sender=SECOND)["error"], f'{FIRST} does the quality check now. If that one cannot either, say so with --from "{FIRST}".')  # not its turn
        self.hunt("refused", "It was flagged.", sender=FIRST)
        for words in ("It was flagged.", "The filter of the provider."):  # the app and the agent say it in different words
            again = self.hunt("refused", words)
            self.assertEqual(again["error"], f'{FIRST} is noted already. {SECOND} does the quality check now. If that one cannot either, say so with --from "{SECOND}".')
            again = self.hunt("refused", words, sender=FIRST)
            self.assertEqual(("error" in again, again["not_noted"]), (False, f'{FIRST} is noted already. {SECOND} does the quality check now. If that one cannot either, say so with --from "{SECOND}".'))
            self.assertEqual(self.who(work.work("status", path=self.info)), ("hunter", SECOND))
        self.assertEqual(self.log("reviews/M1.md").count("quality check, not done"), 1)
        self.assertNotIn("not_noted", self.hunt("refused", sender=SECOND))
        self.assertIn("The user says who does the quality check now", self.hunt("limit")["error"])
        self.assertEqual(self.hunt("refused", sender=SECOND)["not_noted"], f"{SECOND} is noted already. The user says who does the quality check now: resume.")

    def test_an_answer_about_the_last_hunt_names_no_hunter(self):
        self.assign("preset=standard")
        self.hunt("failed", "main.py:1 is wrong")
        self.hunt("passed", "It was the test.")
        self.assertEqual(self.log("reviews/M1.md").count("Tester: "), 1)

    def test_nor_does_the_choice_of_a_follow_up_module_after_the_second_one_hunted(self):
        self.assign("preset=standard", f"second-hunter={SECOND}")
        self.write("overlord/_config/limits.json", '{"max_hunts": 1}')
        self.hunt("refused")
        self.hunt("failed", "main.py:1 is wrong")
        self.assertNotIn("error", self.hunt("passed", "The user wants it so.", approved=True))
        self.assertIn("leftovers: M2", self.roadmap())
        self.assertEqual(self.log("reviews/M1.md").count("Tester: "), 1)

    def test_where_nobody_is_named_the_review_names_no_hunter_after_a_refusal_either(self):
        self.hunt("refused")
        self.hunt("passed", "No bugs found.")
        self.assertNotIn("Tester: ", self.log("reviews/M1.md"))

    def test_a_refusal_while_a_fix_is_hunted_later_says_who_hunts_now(self):
        """In stage 4 and 5, and while another module is built, the hunt of a fix is no step of its own."""
        self.fixed()
        kept = self.info.read_bytes()
        for step in ("4.1", "5.1", "3.4"):
            with self.subTest(step):
                self.info.write_bytes(kept)
                if step == "3.4":
                    self.add("### [ ] M2 Other | depends: M1\n- [ ] M2.1 F X\n  - [ ] M2.1.1 T Y | test: check_y.py\n")
                workspace.set_cursor(self.info, step, f"overlord/{work.STEPS[step][0]}/skills.md", "Go on.")
                self.assign("second-hunter=none", f"hunter={FIRST}")
                self.assertIn("Ask the user who hunts for bugs in module M1", self.hunt("refused")["next_action"])
                self.assign(f"second-hunter={SECOND}", f"hunter={FIRST}")
                r = self.hunt("refused")
                self.assertIn(f"Do the quality check of module M1: run work.py quality --id M1 and give what it returns to the agent that does the check. That is {SECOND} now, in a fresh session, as the provider of {FIRST} refused", r["next_action"])
                self.assertEqual(r["step"][0], step[0])

    def fixed(self):
        """M1 is signed off, and a fix was added and built since."""
        self.hunt("passed", "No bugs found.")
        self.document()
        self.check("M1")
        self.gate("M1")
        self.review("passed")
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))
        self.add("- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n")
        self.build("M1.2.1", "M1.2")
        self.assign("preset=standard")

    def test_in_stage_4_and_5_the_check_comes_up_until_somebody_did_it(self):
        self.fixed()
        kept, board, table = self.info.read_bytes(), self.roadmap(), (self.root / "overlord/_config/assignments.md").read_bytes()
        said = lambda: (r := work.work("resume", path=self.info))["next_action"] + r["step"][0]  # noqa: E731
        for step in ("4.1", "5.1"):
            for new in (f"second-hunter={SECOND}", f"hunter={FIRST}"):  # another one, or the first again since its limit ended
                with self.subTest(step=step, new=new):
                    self.info.write_bytes(kept)
                    (self.docs / "roadmap.md").write_text(board, encoding="utf-8")
                    (self.root / "overlord/_config/assignments.md").write_bytes(table)
                    workspace.set_cursor(self.info, step, f"overlord/{work.STEPS[step][0]}/skills.md", "Go on.")
                    before = said()
                    self.assertNotIn("quality check", before)
                    self.hunt("limit")
                    self.assertIn("Ask the user who hunts for bugs in module M1", said())
                    self.assign(new)
                    self.assertIn("Do the quality check of module M1: run work.py quality --id M1", said())
                    self.assertEqual(said()[-1], step[0])
                    self.assertNotIn("error", self.hunt("passed", "No bugs found."))
                    self.assertEqual(said(), before)
                    self.assertNotIn("check due", self.roadmap())

    def test_a_model_without_a_harness_is_called_by_its_name(self):
        self.assertEqual([assignments.named(assignments.row_of(words)) for words in ("any", "any gpt-6.2-sol high", "codex", "opencode opus high")],
                         ["the model in use", "gpt-6.2-sol high", "codex", "opencode opus high"])
        self.assertEqual(assignments.named(assignments.row_of("any"), "The"), "The model in use")

    def test_a_refused_security_pass_is_no_other_hunt(self):
        self.assign("preset=standard", f"second-hunter={SECOND}")
        board = self.docs / "roadmap.md"
        board.write_text(self.roadmap().replace("### [ ] M1 ", "### [ ] M1 Passwords and "), encoding="utf-8")
        self.hunt("passed", "No bugs found.")
        self.document()
        r = self.hunt("refused")
        self.assertIn("Do the access and data review of module M1", r["next_action"])
        self.assertNotIn("work.py quality", r["next_action"])
        self.assertEqual(self.who(r), ("hunter", SECOND))

    def test_when_both_refuse_the_user_is_asked(self):
        self.assign("preset=standard", f"second-hunter={SECOND}")
        self.hunt("refused", "It was flagged.")
        r = self.hunt("refused", "I cannot help with that.", sender=SECOND)
        for words in ("Ask the user who hunts", f"the provider of {FIRST} refused", f"the provider of {SECOND} refused", "Offer a model of another provider"):
            self.assertIn(words, r["next_action"])

    def test_any_harness_can_have_a_second_hunter(self):
        self.assign("second-hunter=codex gpt-6.2-sol max")
        r = self.hunt("refused")
        self.assertEqual(self.who(r), ("hunter", "codex gpt-6.2-sol max"))
        self.assertIn("as the provider of the model in use refused", r["next_action"])
        self.assertEqual(self.hunt("refused")["error"], 'The model in use is noted already. codex gpt-6.2-sol max does the quality check now. If that one cannot either, say so with --from "codex gpt-6.2-sol max".')

    def test_where_nobody_is_named_the_question_speaks_of_the_model_in_use(self):
        r = self.hunt("limit")
        self.assertIn('or waiting until the limit of the model in use ends and then work.py assign --owner "hunter=any".', r["next_action"])
        self.assertTrue(self.assign("hunter=any")["next_action"].startswith("Do the quality check of module M1"))
        self.assertNotIn("not hunted by", self.roadmap())

    def test_the_words_belong_to_a_hunt(self):
        for action in ("review", "document"):
            with self.assertRaisesRegex(ValueError, "belongs to quality"):
                work.work(action, path=self.info, item="M1", outcome="refused", markdown="x")
        self.add("- [ ] M1.2 F More\n  - [ ] M1.2.1 T Z | test: check_x.py\n")
        self.assertIn("Open: M1.2", self.hunt("refused")["error"])

    def test_a_security_pass_goes_the_same_way(self):
        self.assign(f"hunter={FIRST}", f"second-hunter={SECOND}")
        said = work._hunting(self.info, work._roadmap(self.info)[1], "M1", "Do the access and data review of module M1.")
        self.assertEqual(said, "Do the access and data review of module M1.")
        self.hunt("refused")
        rm = work._roadmap(self.info)[1]
        self.assertIn(f"That is {SECOND} now", work.roadmap._asked(rm, "3.6", "M1", "Do the access and data review of module M1, which names “x”: write.")[2])

    def test_sessions(self):
        """Any session may say that the hunter cannot, and only once; the hunt itself belongs to a fresh one."""
        self.assign("preset=standard", f"second-hunter={SECOND}")
        def run(name, action, **more):
            with mock.patch.dict(os.environ, {"OVERLORD_SESSION": name}):
                return work.work(action, path=self.info, **more)
        run("hunter-1", "resume")
        first = run("hunter-1", "hunt", item="M1", outcome="refused")
        self.assertIn(f"Step 3.6 belongs to {SECOND} now, in a fresh session: run work.py handoff", first["next_action"])
        again = run("hunter-1", "hunt", item="M1", outcome="refused", markdown="Opus was refused.")  # it can mean the second one, and nobody else would notice
        self.assertEqual(("error" in again, again["not_noted"]), (False, f'{FIRST} is noted already. {SECOND} does the quality check now. If that one cannot either, say so with --from "{SECOND}".'))
        self.assertNotIn("not_noted", first)
        self.assertNotIn("Opus was refused", self.log("reviews/M1.md"))
        self.assertEqual(self.who(work.work("status", path=self.info)), ("hunter", SECOND))
        self.assertIn("belongs to", run("hunter-1", "hunt", item="M1", outcome="passed", markdown="No bugs.")["error"])
        table = (self.info.parent.parent / "_config/assignments.md").read_text(encoding="utf-8")
        handed = run("hunter-1", "handoff", sender="opencode")
        self.assertIn("opencode (opus, effort high)", handed["user_reply"])
        self.assertEqual((self.info.parent.parent / "_config/assignments.md").read_text(encoding="utf-8"), table)
        self.assertNotIn("belongs to", run("hunter-2", "resume")["next_action"])
        self.assertNotIn("error", run("hunter-2", "hunt", item="M1", outcome="passed", markdown="No bugs."))

    def test_a_second_hunter_of_another_harness_gets_the_step_and_may_write(self):
        self.assign("hunter=codex", "second-hunter=claude-code opus high")
        self.assertIn("belongs to codex", work.guard(self.info, "claude-code", ["tests/new.py"]))
        self.hunt("refused")
        self.assertEqual(work.guard(self.info, "claude-code", ["tests/new.py"]), "")
        handed = work.work("handoff", path=self.info, sender="codex")
        self.assertEqual((handed["handed_to"], handed["assignments"]["3.6-hunt"]["harness"]), ("claude-code", "codex"))

    def test_a_broken_table_stops_no_hunt(self):
        table = self.info.parent.parent / "_config/assignments.md"
        table.write_text(table.read_text(encoding="utf-8").replace("| `4.1` |", "| `4.9` |"), encoding="utf-8")
        self.assertNotIn("error", self.hunt("passed", "No bugs found."))


class Brief(test_v09.Fixing):
    features = test_v09.Hunt.features
    SECURITY = re.compile(r"secur|misuse|harmful|attack|filter|threat|\bhole\b", re.I)

    def test_an_ordinary_hunt_is_a_quality_check_and_has_no_words_of_security(self):
        self.features()
        given = self.hunt()["reviewer"]
        self.assertEqual(given["what"], "A quality check of the project that the user works on with Overlord. It is a step of its workflow, before this work is finished: find what does not work.")
        self.assertIsNone(self.SECURITY.search(str(given) + (self.root / given["read"]).read_text(encoding="utf-8")))

    def test_a_module_with_a_security_pass_is_told_so(self):
        board = self.docs / "roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("### [ ] M1 ", "### [ ] M1 Passwords and "), encoding="utf-8")
        self.features()
        self.assertIn("names “Passwords”, so please also review access control and input validation", self.hunt()["reviewer"]["security"])

    def test_the_step_names_the_command_and_nobody_rewords_a_hunt(self):
        step = (REPO / "overlord/3_development_loop/6_validate_module/skills.md").read_text(encoding="utf-8")
        for words in ("quality --id=<module> --outcome=refused` (or `limit`)", "Never reword the request", "only in a fresh session"):
            self.assertIn(words, step)
        agent = (REPO / "overlord/agent.md").read_text(encoding="utf-8")
        self.assertNotIn("retry once", agent)
        self.assertIn("filter refuses a request: never reword it", agent)


if __name__ == "__main__":
    unittest.main()
