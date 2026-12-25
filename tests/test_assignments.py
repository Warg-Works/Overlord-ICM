import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignments  # noqa: E402
import work  # noqa: E402
import roadmap  # noqa: E402
import workspace  # noqa: E402

TABLE = """# Assignments

| Key | Steps | Harness | Model |
|---|---|---|---|
| `2` | Architecture | claude-code | opus |
| `3.4-test` | Write test | Claude-Code | |
| `3.4-code` | Least code | codex | gpt-5 |
| `4` | Finalization | | |
"""


class Assignments(unittest.TestCase):
    def test_parse_reads_rows_and_lowercases_harness(self):
        rows = assignments.parse(TABLE)
        self.assertEqual(rows["2.6"], {"harness": "claude-code", "model": "opus", "effort": "", "approval": "user"})
        self.assertEqual(rows["3.4-test"], {"harness": "claude-code", "model": "", "effort": "", "approval": "auto"})
        self.assertNotIn("Key", rows)

    def test_parse_refuses_unknown_key_and_bad_harness(self):
        with self.assertRaisesRegex(ValueError, "3.9"):
            assignments.parse("| `3.9` | x | any | |\n")
        with self.assertRaisesRegex(ValueError, "codex gpt"):
            assignments.parse("| `4` | x | codex gpt | |\n")

    def test_parse_refuses_misshaped_rows_and_strips_backticks(self):
        with self.assertRaisesRegex(ValueError, "Notes"):
            assignments.parse("| Key | Section | Harness | Model | Approval | Notes |\n")
        self.assertEqual(assignments.parse("| `5` | x | `codex` | `gpt-5` |\n")["5"], {"harness": "codex", "model": "gpt-5", "effort": "", "approval": "user"})

    def test_an_old_table_keeps_its_owners_and_grows(self):
        old = TABLE + "| `3-validate` | Validate | codex | gpt-5 high |\n"
        rows = assignments.parse(old)
        self.assertEqual([rows[k]["harness"] for k in ("2-arch", "2.5", "2.7", "3.5", "3.6-hunt", "3.6-test", "3.6-review", "4.1", "4.2", "3.4-decide")],
                         ["claude-code"] * 3 + ["codex"] * 4 + ["codex", "any", "claude-code"])  # 4.1 follows its role, the hunter: codex like 3.6-hunt
        self.assertEqual(assignments.assign(old, {}), old)  # looking changes nothing
        new = assignments.assign(old + "\nMy own note.\n", {"3.6-review": "opencode"}, {"3.7": "auto"})
        self.assertIn(assignments.HEAD, new)
        self.assertTrue(new.startswith("# Assignments\n") and new.endswith("\nMy own note.\n"))
        self.assertNotIn("3-validate", new)
        rows = assignments.parse(new)
        self.assertEqual((rows["3.6-review"]["harness"], rows["3.6-test"]["effort"], rows["3.7"]["approval"], rows["2.5"]["model"]),
                         ("opencode", "high", "auto", "opus"))

    def test_a_table_of_v08_keeps_who_approves(self):
        for who in ("user", "auto"):
            with self.subTest(who):
                rows = assignments.parse(f"| `2` | x | codex | a high | {who} |\n| `3.6-review` | x | opencode | b | auto |\n"
                                         f"| `4-test` | x | codex | c | auto |\n| `4-validate` | x | codex | d | {who} |\n")
                self.assertEqual({k: r["approval"] for k, r in rows.items() if k in ("2-arch", "2.5", "2.6", "2.7", "3.6-hunt", "3.6-review", "4.1", "4.2", "4.3")},
                                 {"2-arch": "auto", "2.5": "auto", "2.6": who, "2.7": "auto", "3.6-hunt": "user", "3.6-review": "auto",
                                  "4.1": "auto", "4.2": "auto", "4.3": who})
                self.assertEqual([rows[k]["model"] for k in ("2.5", "3.6-hunt", "4.2", "4.3")], ["a", "b", "c", "d"])

    def test_only_what_can_wait_can_need_the_user(self):
        for bad in ({"3.4-code": "user"}, {"3.7": "maybe"}, {"9": "auto"}, {"2.7": "user"}):
            with self.subTest(bad), self.assertRaises(ValueError):
                assignments.assign(TABLE, {}, bad)
        self.assertEqual(assignments.parse(assignments.assign(TABLE, {}, {"3-plan": "user"}))["3-plan"]["approval"], "user")

    def test_a_broken_table_turns_no_approval_off(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "_config"; cfg.mkdir()
            (cfg / "assignments.md").write_text("| `3.7` | x | any | | auto |\n| `4` | x | a b | |\n", encoding="utf-8")
            self.assertEqual(assignments.approvals(Path(d) / "tooling" / "info.md")["3.7"], "user")

    def test_attach_falls_back_to_any_on_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "_config"; cfg.mkdir()
            (cfg / "assignments.md").write_text("| `4` | x | codex gpt | |\n", encoding="utf-8")
            r = assignments.attach({"step": "4.1"}, Path(d) / "tooling" / "info.md")["assigned"]
        self.assertEqual((r["key"], r["harness"]), ("4.1", "any"))
        self.assertIn("one word", r["error"])

    def test_key_for_steps(self):
        cases = {("1.3", ""): "1", ("2.1", ""): "2-arch", ("2.4", ""): "2-arch", ("2.5", ""): "2.5", ("2.6", ""): "2.6", ("2.7", ""): "2.7", ("3.1", ""): "3-plan", ("3.2", "Design the UX and UI of module M1"): "3-ui", ("3.6", "Document module M1"): "3.6-docs", ("3.3", ""): "3-plan",
                 ("3.4", "Write a failing test for M1.1.1"): "3.4-test",
                 ("3.4", "Write least code to make M1.1.1 pass"): "3.4-code",
                 ("3.4", "Run the comparison for M1.1.1"): "3.4-decide",
                 ("3.5", ""): "3.5", ("3.6", "Run the module's tests"): "3.6-test", ("3.6", "Hunt for bugs in module M1"): "3.6-hunt", ("3.6", "Do the quality check of module M1"): "3.6-hunt", ("3.6", "Do the access and data review of module M1"): "3.6-hunt", ("3.6", "Do the security pass of module M1"): "3.6-hunt", ("3.6", "Review module M1 with"): "3.6-review", ("3.7", ""): "3.7",
                 ("4.1", ""): "4.1", ("4.2", ""): "4.2", ("4.3", ""): "4.3", ("5.1", ""): "5-docs", ("5.3", ""): "5"}
        for (step, action), key in cases.items():
            self.assertEqual(assignments.key_for(step, action), key, step)
        self.assertIsNone(assignments.key_for(None, ""))

    def test_lookup_defaults_to_any(self):
        rows = assignments.parse(TABLE)
        self.assertEqual(assignments.lookup(rows, "3.4-code"), {"key": "3.4-code", "harness": "codex", "model": "gpt-5", "effort": "", "approval": "auto"})
        self.assertEqual(assignments.lookup(rows, "5"), {"key": "5", "harness": "claude-code", "model": "opus", "effort": "", "approval": "user"})  # as the planner
        self.assertEqual(assignments.lookup({}, "5"), {"key": "5", "harness": "any", "model": "", "effort": "", "approval": "user"})

    def test_shipped_template_is_all_any(self):
        text = (Path(__file__).resolve().parents[1] / "overlord" / "_config" / "assignments.md").read_text(encoding="utf-8")
        rows = assignments.parse(text)
        self.assertEqual(set(rows), set(assignments.KEYS))
        self.assertTrue(all(r["harness"] == "any" and not r["model"] + r["effort"] for r in rows.values()))
        self.assertEqual([k for k, r in rows.items() if r["approval"] == "user"], ["1", "2.6", "3.4-decide", "3.4-fix", "3.4-dispute", "3.6-hunt", "3.7", "5-docs", "5"])
        self.assertEqual(assignments._table(text, *assignments._rows(text)), text)



class PassingOn(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.info = workspace.make_workspace(Path(tmp.name))
        self.table = self.info.parent.parent / "_config" / "assignments.md"
        self.log = self.info.parent.parent / "docs" / "handoff-log.md"
        (self.log.parent / "roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 A | depends: none\n- [ ] M1.1 F B\n"
                                                    "  - [ ] M1.1.1 T C | test: tests/test_c.py\n", encoding="utf-8")
        self.cursor("3.4", "Go.")

    def cursor(self, step, action, **more):
        workspace.set_cursor(self.info, step, "overlord/3_development_loop/4_build_task/skills.md", action, **more)

    def run_(self, action, **options):
        return work.work(action, path=self.info, **options)

    def rows(self):
        return [line for line in self.log.read_text(encoding="utf-8").splitlines() if line.startswith("| 2")]

    def test_assign_changes_only_the_named_rows(self):
        before = self.table.read_text(encoding="utf-8")
        result = self.run_("assign", owners=["3-plan=Claude-Code", "3.4-code=codex"])
        self.assertEqual(tuple(result["assignments"][k]["harness"] for k in ("3-plan", "3.4-code", "4.1")), ("claude-code", "codex", "any"))
        changed = [a for a, b in zip(before.splitlines(), self.table.read_text(encoding="utf-8").splitlines()) if a != b]
        self.assertEqual(len(changed), 2)
        self.assertEqual(self.run_("assign")["assignments"], result["assignments"])

    def test_assign_refuses_and_changes_nothing(self):
        before = self.table.read_bytes()
        for bad in (["9=codex"], ["2.5=any gpt-5 high"], ["2.5=codex gp*t"], ["2.5"], ["2.5="], ["2.5=co|dex"], ["2.5=codex", "x=codex"]):
            with self.subTest(bad):
                self.assertIn("error", self.run_("assign", owners=bad))
                self.assertEqual(self.table.read_bytes(), before)

    def test_a_model_goes_with_its_harness(self):
        self.assertIn("| codex | gpt-5 |", assignments.assign(TABLE, {"3.4-code": "codex"}))
        self.assertEqual(assignments.parse(assignments.assign(TABLE, {"3.4-code": "opencode"}))["3.4-code"]["model"], "")
        windows = TABLE.replace("\n", "\r\n")
        changed = assignments.assign(windows, {"2.5": "codex"})
        self.assertEqual(changed.count("\r\n"), changed.count("\n"))

    def test_model_and_effort_come_with_the_harness(self):
        cases = {"codex gpt-5 high": ("codex", "gpt-5", "high"), "opencode some/model-2": ("opencode", "some/model-2", ""),
                 "codex HIGH": ("codex", "", "high"), "opencode claude-agent/opus high": ("opencode", "claude-agent/opus", "high"), "codex default": ("codex", "", ""), "claude-code opus[1m] max": ("claude-code", "opus[1m]", "max")}
        for owner, (harness, model, effort) in cases.items():
            with self.subTest(owner):
                result = self.run_("assign", owners=["3.4-test=" + owner])
                self.assertEqual(result["assigned"], {"key": "3.4-test", "harness": harness, "model": model, "effort": effort, "approval": "auto",
                                                      "role": "planner", "session": "continues; new at each milestone"})
        self.assertEqual(self.run_("assign", owners=["3.4-test=claude-code"])["assigned"]["model"], "opus[1m]")
        self.assertEqual(self.run_("assign", owners=["3.4-test=codex"])["assigned"]["model"], "")

    def test_the_same_harness_goes_on_with_another_model(self):
        code = assignments.assign(self.table.read_text(encoding="utf-8"), {"3.4-code": "codex"})
        with self.assertRaisesRegex(ValueError, "already"):  # it is no step of theirs
            assignments.handoff(code, "", "claude-code", "claude-code", "3.4", "Write least code to make M1.1.1 pass", ("", "", ""), "2026-12-19")
        self.run_("assign", owners=["3.4-test=claude-code sonnet medium"])
        result = self.run_("handoff", sender="claude-code")
        self.assertIn("claude-code (sonnet, effort medium)", result["user_reply"])
        self.assertEqual((len(self.rows()), result["assigned"]["model"]), (1, "sonnet"))

    def test_roles_own_their_steps_and_a_fresh_role_starts_a_new_session(self):
        before = self.table.read_text(encoding="utf-8")
        result = self.run_("assign", owners=["builder=codex gpt-5 high", "3.6-docs=claude-code"])
        own = result["assignments"]
        self.assertEqual({k: (own[k]["harness"], own[k]["model"], own[k]["effort"]) for k in ("3.4-code", "3.5", "3.7", "3.6-docs", "3.6-review")},
                         {"3.4-code": ("codex", "gpt-5", "high"), "3.5": ("codex", "gpt-5", "high"), "3.7": ("codex", "gpt-5", "high"),
                          "3.6-docs": ("claude-code", "", ""), "3.6-review": ("any", "", "")})
        text = self.table.read_text(encoding="utf-8")
        self.assertIn("| `builder` | 2.7, 3.4 code and decide, 3.5, 3.6 test, 3.7, 3.8 | codex | gpt-5 high | one for each module |", text)
        self.assertIn("| `3.5` | 3.5 Test the feature | any | | auto |", text)  # it follows its role
        self.assertEqual(len([a for a, b in zip(before.splitlines(), text.splitlines()) if a != b]), 2)
        self.assertIn("approvals belong to sections", self.run_("assign", approvals=["builder=auto"])["error"])
        # The tests of 3.4 are the planner's, which goes on in its own session. A reviewer starts a new one, also on the same harness.
        self.run_("assign", owners=["planner=claude-code", "reviewer=claude-code"])
        self.assertIn("Say resume there in the session of the planner, or in a new one.", self.run_("handoff", sender="claude-code")["user_reply"])
        text = self.table.read_text(encoding="utf-8")
        self.assertEqual(assignments.handoff(text, "", "claude-code", "", "3.6", "Review module M1", ("", "", ""), "2026-12-19")[2], "claude-code")
        self.assertEqual((assignments.ROLE_OF["3.6-review"], assignments.ROLES["reviewer"][2]), ("reviewer", "new for each job"))

    def test_a_preset_sets_every_role(self):
        rows = self.run_("assign", owners=["preset=standard", "hunter=codex"])["assignments"]
        self.assertEqual([(rows[k]["harness"], rows[k]["model"], rows[k]["effort"]) for k in ("3-plan", "2.5", "3.4-code", "3.4-fix", "3.6-hunt", "3.6-review")],
                         [("opencode", "opus", "high"), ("opencode", "gpt-6.3-astra", "high"), ("opencode", "gpt-6.2-sol", "xhigh"),
                          ("opencode", "opus", "high"), ("codex", "", ""), ("opencode", "opus", "high")])
        self.assertEqual(self.run_("assign", owners=["preset=standard-claude"])["assignments"]["3.4-code"]["model"], "opus")
        self.assertIn("Unknown preset", self.run_("assign", owners=["preset=fast"])["error"])

    def test_the_presets(self):
        want = {
            "standard": ("opus high", "gpt-6.3-astra high", "gpt-6.2-sol xhigh", "opus high", "gpt-6.2-sol max", "opus high", "sonnet medium"),
            "standard-claude": ("fable high", "fable high", "opus medium", "opus high", "fable high", "fable high", "sonnet high"),
            "standard-chatgpt": ("gpt-6.3-astra high", "gpt-6.3-astra high", "gpt-6.2-sol xhigh", "gpt-6.3-astra high", "gpt-6.3-astra high", "gpt-6.3-astra high", "gpt-6.2-sol high")}
        self.assertEqual(set(assignments.PRESETS), set(want))
        for name, models in want.items():
            self.run_("assign", owners=[f"preset={name}"])
            roles = assignments.roles(self.table.read_text(encoding="utf-8"))
            self.assertEqual({role: " ".join((row["harness"], row["model"], row["effort"])) for role, row in roles.items()},
                             dict(zip(("planner", "designer", "builder", "fixer", "hunter", "reviewer", "writer"), ("opencode " + m for m in models))), name)

    def test_earlier_names_of_presets(self):
        for now, names in {"standard": ("max", "low", "strongest", "cheapest", "recommended"), "standard-claude": ("max-claude", "low-claude", "claude"),
                           "standard-chatgpt": ("max-chatgpt", "low-chatgpt", "chatgpt")}.items():
            want = assignments.assign(TABLE, {"preset": now})
            for name in names:
                self.assertEqual(assignments.assign(TABLE, {"preset": name}), want, name)

    def test_a_short_claude_name_fits_every_version(self):
        for model, wanted, fits in (("claude-opus-5-6", "opus", True), ("claude-agent/opus", "opus", True), ("opus[1m]", "opus", True), ("opus", "opus", True),
                                    ("opus", "claude-opus-5-5", False), ("claude-opus-5-6", "claude-opus-5-5", False), ("claude-sonnet-5-6", "opus", False),
                                    ("gpt-6.2-sol", "opus", False), ("gpt-6.2-sol", "gpt-6.3-astra", False), ("", "opus", False), ("opus", "", True)):
            self.assertEqual(assignments.fits(model, wanted), fits, (model, wanted))
        rows = assignments.parse(assignments.assign(TABLE, {"3.4-code": "opencode claude-opus-5-6 high", "3.5": "opencode opus high"}))
        self.assertTrue(assignments.goes_on(rows, "3.4-code", "3.5"))
        self.assertFalse(assignments.goes_on(rows, "3.5", "3.4-code"))  # that one names its version

    def test_a_table_from_before_roles_gives_each_role_what_most_of_its_sections_had(self):
        old = "| Key | Section | Harness | Model | Approval |\n|---|---|---|---|---|\n" + "".join(
            f"| `{k}` | x | {h} | | auto |\n" for k, h in (("3.4-code", "codex"), ("3.5", "codex"), ("3.7", "claude-code"), ("3.6-review", "opencode")))
        self.assertEqual(assignments.roles(old)["builder"]["harness"], "codex")
        new = assignments.assign(old, {"hunter": "opencode"})
        self.assertIn("| `builder` | 2.7, 3.4 code and decide, 3.5, 3.6 test, 3.7, 3.8 | codex | |", new)
        self.assertIn("| `3.5` | 3.5 Test the feature | any | | auto |", new)  # now said by its role
        self.assertIn("| `3.7` | 3.7 Finished module | claude-code | | auto |", new)  # what differs stays with the section
        rows = assignments.parse(new)
        self.assertEqual([rows[k]["harness"] for k in ("3.4-code", "3.5", "3.7", "3.6-review", "2.7", "4.1")], ["codex", "codex", "claude-code", "opencode", "codex", "opencode"])

    def test_status_returns_the_dashboard_and_the_last_session(self):
        self.addCleanup(lambda: work._last_path(self.info).unlink(missing_ok=True))
        def command(*args, **env):
            done = subprocess.run([sys.executable, str(self.info.parent / "work.py"), *args], capture_output=True, encoding="utf-8",
                                  env={**{k: v for k, v in os.environ.items() if k != "OVERLORD_SESSION"}, **env})
            return json.loads(done.stdout)
        first = command("status")
        self.assertNotIn("last_command", first)
        self.assertEqual(first["dashboard"]["milestones"][0]["modules"][0]["id"], "M1")
        command("resume", OVERLORD_SESSION="app-1")
        command("assign", OVERLORD_SESSION="only looks")
        last = command("status", OVERLORD_SESSION="only looks")["last_command"]
        self.assertEqual((last["session"], last["action"]), ("app-1", "resume"))
        self.assertLess(abs(time.time() - last["at"]), 60)
        command("roadmap")
        self.assertEqual(command("status")["last_command"]["session"], "")

    def test_handoff_goes_to_the_owner_and_writes_one_row(self):
        self.run_("assign", owners=["3.4-test=codex"])
        result = self.run_("handoff", sender="claude-code", notes=("Planned | M1\nin one go", "", "Mind x"))
        self.assertEqual(result["handed_to"], "codex")
        self.assertIn("3.4 → codex", result["user_reply"])
        self.assertEqual([c.strip() for c in self.rows()[-1].split("|")[2:8]],
                         ["claude-code", "codex", "3.4", "Planned / M1 in one go", "Write a failing test for M1.1.1 at tests/test_c.py and run check. " + roadmap.PLANNER_TESTS, "Mind x"])

    def test_handing_to_someone_else_gives_them_the_step(self):
        self.run_("assign", owners=["3.4-test=codex", "3.4-code=codex"])
        owned = self.run_("handoff", sender="codex", receiver="claude-code")["assignments"]
        self.assertEqual(tuple(owned[k]["harness"] for k in ("3.4-test", "3.4-code", "3-plan")), ("claude-code", "claude-code", "any"))

    def test_a_step_that_anyone_may_do_stays_open(self):
        self.assertEqual(self.run_("handoff", sender="codex", receiver="opencode")["assignments"]["3.4-test"]["harness"], "any")

    def test_a_section_key_hands_over_as_the_harness_that_owns_it(self):
        self.run_("assign", owners=["2-arch=claude-code"])
        self.assertEqual(self.run_("handoff", sender="2-arch", receiver="codex")["handed_to"], "codex")
        self.assertEqual(self.rows()[-1].split("|")[2].strip(), "claude-code")
        before = self.log.read_bytes()
        for sender in ("planner", "2.5"):  # neither a harness, nor a section that a harness owns
            with self.subTest(sender):
                error = self.run_("handoff", sender=sender, receiver="codex")["error"]
                self.assertIn("claude-code, codex, opencode", error)
                self.assertEqual(self.log.read_bytes(), before)

    def test_handoff_refuses_and_writes_nothing(self):
        before = self.table.read_bytes(), self.log.read_bytes()
        for options in ({}, {"sender": "codex"}, {"receiver": "codex"}, {"sender": "codex", "receiver": "codex"},
                        {"sender": "codex", "receiver": "a b"}, {"sender": "a|b", "receiver": "codex"}):
            with self.subTest(options):
                self.assertIn("error", self.run_("handoff", **options))
                self.assertEqual((self.table.read_bytes(), self.log.read_bytes()), before)
        self.cursor("3.4", "Go.", status="Complete")
        self.assertIn("error", self.run_("handoff", sender="codex", receiver="claude-code"))
        self.assertEqual(self.log.read_bytes(), before[1])


if __name__ == "__main__":
    unittest.main()
