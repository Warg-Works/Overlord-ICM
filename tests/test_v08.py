"""v0.8: each section has its own approval, and tools find what an agent would have to notice."""
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import codemap  # noqa: E402
import intake  # noqa: E402
import roadmap  # noqa: E402
import status  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
import test_codemap  # noqa: E402
import test_readers  # noqa: E402
import test_release_cycle  # noqa: E402
import test_v07  # noqa: E402


class Depends(unittest.TestCase):
    def step(self, first, second="M1", **fields):
        more = "".join(f" | {k}: {v}" for k, v in fields.items())
        return roadmap.position(roadmap.Roadmap.parse(
            f"Version: 0.0.0.0\n\n### [{'x' if fields else ' '}] M1 A | depends: {first}{more}\n### [ ] M2 B | depends: {second}\n"), [])

    def test_a_wrong_one_is_named_before_the_module_is_planned(self):
        for first, words in (("M9", "no module"), ("M1", "itself"), ("M2", "comes later"), ("the renderer", "no module")):
            with self.subTest(first):
                step, item, action = self.step(first)
                self.assertEqual((step, item), ("3.1", "M1"))
                self.assertIn(words, action)
        self.assertIn("Plan module M1", self.step("none")[2])

    def test_finished_modules_are_left_alone(self):
        self.assertEqual(self.step("something old", gate="baseline", signoff="baseline")[1:], ("M2", "Plan module M2: add features and tasks."))


class Approvals(test_v07.Loop):
    def assign(self, *approvals):
        self.assertNotIn("error", work.work("assign", path=self.info, approvals=approvals))

    def ready(self):
        self.green()
        self.gate("M1.1.1")
        for item in ("M1.1", "M1"):
            self.check(item)
            done = self.gate(item)
        workspace.inspect(self.info)
        return done

    def test_an_automatic_module_can_still_be_looked_at_later(self):
        self.assign("3.7=auto")
        self.ready()
        now = work.work("resume", path=self.info)
        self.assertEqual((now["step"], now["assigned"]["approval"]), ("3.7", "auto"))
        self.assertIn("Sign module M1 off", now["next_action"])
        self.assertEqual(status.collect(self.info, now, work._roadmap(self.info)[1], "x")["waiting"], [])
        done = self.gate("M1", signoff=True)
        self.assertEqual((done.get("error"), done["step"], done["review_pending"], done["tag"]), (None, "4.1", ["M1"], "v0.0.1.0"))
        done = self.gate("M1", signoff=True, approved=True)
        self.assertNotIn("review_pending", done)

    def test_without_the_setting_the_user_is_needed(self):
        self.ready()
        self.assertIn("approval", self.gate("M1", signoff=True)["error"])
        self.assertIn("wait for signoff", work.work("resume", path=self.info)["next_action"])

    def test_the_user_can_ask_to_see_the_plan(self):
        self.assign("3-plan=user")
        now = work.work("resume", path=self.info)
        self.assertEqual((now["step"], now["item"]), ("3.3", "M1"))
        waiting = status.collect(self.info, now, work._roadmap(self.info)[1], "x")["waiting"]
        self.assertEqual([w["say"] for w in waiting], ["approve plan M1"])
        self.assertIn("approval", work.work("approve_plan", path=self.info, item="M1")["error"])
        now = work.work("approve_plan", path=self.info, item="M1", approved=True)
        self.assertEqual((now.get("error"), now["step"], now["item"]), (None, "3.4", "M1.1.1"))
        self.assertIn("| planned: 20", self.board().read_text(encoding="utf-8"))

    def test_a_module_in_progress_does_not_go_back_to_its_plan(self):
        self.green()
        self.assign("3-plan=user")
        self.assertEqual(work.work("resume", path=self.info)["step"], "3.4")


class Release(test_release_cycle.ReleaseCycle):
    test_v02_stops_after_handoff_and_next_release_reopens_intake = None
    test_next_release_needs_a_finished_release = test_retry_keeps_the_first_archive_and_one_mark = None
    test_two_full_cycles = None

    def test_the_user_approves_the_release_unless_it_is_automatic(self):
        self.build("M1", "check_x.py")
        for phase, markdown in (("testing", "All passed."), ("validation", "FR-1: observed.")):
            made = self.check()
            self.assertNotIn("error", self.do("checkpoint", phase=phase, outcome="passed", markdown=markdown, check_id=made["check_id"], files=["check_ok.py"]))
        made = self.check()
        hand_over = dict(phase="handoff", outcome="passed", markdown="Run python3 main.py.", check_id=made["check_id"], files=["check_ok.py"])
        self.assertIn("approve release", self.do("checkpoint", **hand_over)["error"])
        self.do("assign", approvals=["5=auto"])
        self.assertEqual(self.do("checkpoint", **hand_over)["status"], "Complete")


class Rules(test_codemap.Codemap):
    """The code against the layers that graph.md names."""
    LAYERS = "## Layers\n\n- **Window**: view\n- **Game**: world\n- **Basics**: game-core\n"

    def layers(self, text=LAYERS, exceptions=""):
        self.graph.write_text(f"# G\n\n{text}\n## Allowed exceptions\n\n{exceptions}\n", encoding="utf-8")
        return codemap.check_rules(self.info)

    def test_uses_go_down(self):
        self.assertEqual(self.layers(), [])
        turned = self.LAYERS.replace("Window**: view", "Window**: game-core").replace("Basics**: game-core", "Basics**: view")
        self.assertEqual(self.layers(turned), ["view uses game-core, which stands above it: Basics → Window", "view uses world, which stands above it: Basics → Game",
                                               "world uses game-core, which stands above it: Game → Window"])
        allowed = "- view → game-core: for now\n- `view` -> `world`: because\n- world → game-core:\n"
        self.assertEqual(self.layers(turned, allowed), ["world uses game-core, which stands above it: Game → Window"])  # the last one gives no reason
        self.assertEqual(self.layers(turned, f"<!--\n{allowed}-->"), self.layers(turned))

    def test_circles(self):
        self.write("crates/game-core/Cargo.toml", '[package]\nname = "game-core"\n[dependencies]\nview = { path = "../view" }\n')
        self.assertEqual(self.layers("## Layers\n"), ["In a circle: game-core, view, world"])
        self.assertIn("game-core", work.work("map", path=self.info)["map"]["broken_rules"][0])
        self.assertEqual(self.layers("## Layers\n", "- game-core → view: old plugin\n"), [])

    def test_the_gate_of_a_module_asks_for_it(self):
        self.write("crates/game-core/Cargo.toml", '[package]\nname = "game-core"\n[dependencies]\nview = { path = "../view" }\n')
        self.green()
        self.assertNotIn("error", self.gate("M1.1.1"))
        self.run_check("M1.1", ["check_x.py"])
        self.assertIn("broken_rules", self.gate("M1.1")["map"])  # a feature only says it
        self.run_check("M1", ["check_x.py"])
        self.assertIn("In a circle: game-core, view, world", self.gate("M1")["error"])
        self.graph.write_text(self.graph.read_text(encoding="utf-8").replace("\n## Allowed exceptions\n", "\n## Allowed exceptions\n\n- game-core → view: old plugin\n"), encoding="utf-8")
        self.assertNotIn("error", self.gate("M1"))


for name in dir(test_codemap.Codemap):  # only its project, not its tests again
    if name.startswith("test_"):
        setattr(Rules, name, None)


class Essential(unittest.TestCase):
    def test_what_is_implied_goes_and_a_big_component_is_quick(self):
        self.assertEqual(codemap.essential({("a", "b"), ("b", "c"), ("a", "c"), ("c", "d"), ("a", "d")}), [("a", "b"), ("b", "c"), ("c", "d")])
        self.assertEqual(codemap.essential({("a", "b"), ("b", "a")}), [("a", "b"), ("b", "a")])
        edges = {(n, n + step) for n in range(300) for step in (1, 2, 3, 5, 8) if n + step <= 300}
        began = time.perf_counter()
        self.assertEqual(codemap.essential(edges), sorted((n, n + 1) for n in range(300)))
        self.assertLess(time.perf_counter() - began, 5)


class Secrets(test_v07.Loop):
    def commit(self, text):
        self.repository()
        (self.root / "check_x.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        self.check("M1.1.1")
        (self.root / "check_x.py").write_text(text, encoding="utf-8")
        self.check("M1.1.1")
        return work.work("gate", path=self.info, item="M1.1.1", commit=True)

    def test_a_key_is_not_committed(self):
        value = "a1b2" * 6
        done = self.commit(f"# one\nAPI_TOKEN = '{value}'\n")
        self.assertIn("check_x.py:2", done["commit_error"])
        self.assertNotIn(value, str(done))
        self.assertEqual((done.get("error"), done["commit"]), (None, "M1.1.1: Adds two numbers"))  # the gate counts, the commit waits
        self.assertNotIn("a1b2", self.asked("log", "-p"))

    def test_a_made_up_one_is(self):
        self.assertIn("committed", self.commit(f"API_TOKEN = '{'a1b2' * 6}'  # {work.NO_SECRET}\n"))

    def test_what_counts_as_one(self):
        long = "x9" * 12
        for line in ("-----BEGIN RSA PRIVATE KEY-----", f'"password": "{long}"', f"let secret_key: &str = \"{long}\";", "ghp_" + "a1" * 18, f"client_secret => '{long}'"):
            with self.subTest(line):
                self.assertTrue(work.SECRETS.search(line))
        for line in ("token = os.environ['SERVICE_TOKEN_NAME_1']", 'password = "${DATABASE_PASSWORD_1}"', "token = next_token(text)", 'password = "short1"',
                     'TOKEN_KIND = "left parenthesis 1"', "-----BEGIN PUBLIC KEY-----", 'secret = "please-enter-your-password"'):
            with self.subTest(line):
                self.assertFalse(work.SECRETS.search(line))


class Database(test_readers.Reader):
    files = {
        "db/1.sql": "CREATE TABLE people (id int PRIMARY KEY, boss int REFERENCES people, wage real);\n"
                    "CREATE TABLE bills (id int PRIMARY KEY, person int NOT NULL REFERENCES people, paid_by int REFERENCES people, amount real NOT NULL, size real,\n"
                    "  seller int, CONSTRAINT s FOREIGN KEY (seller) REFERENCES people (id));\nCREATE INDEX by_person ON bills (person, id);\n",
        "db/ask.sql": "-- a NATURAL JOIN in words\nSELECT * FROM bills NATURAL JOIN people;\n",
        "shop.py": '"""Shop."""\nGOOD = "SELECT id FROM bills WHERE id = ?"\ndef find(name):\n    return f"SELECT id FROM people WHERE name = \'{name}\'"\n'
                   'NEXT = "SELECT MAX(id) + 1 FROM bills"  # overlord: fine\n',
    }

    def test_what_is_often_wrong(self):
        doubts = self.scan()["database"].doubts
        self.assertEqual([d.split(" ")[:2] for d in doubts], [["db/1.sql", "people.boss"], ["db/1.sql", "bills.paid_by"], ["db/1.sql", "bills.seller"],
                                                              ["db/1.sql", "bills.amount"], ["db/ask.sql:2", "NATURAL"], ["shop.py:4", "A"]])


class MySql(test_readers.Reader):
    files = {"mysql/1.sql": Database.files["db/1.sql"]}

    def test_it_has_an_index_for_each_reference_by_itself(self):
        self.assertEqual([d.split(" ")[1] for d in self.scan()["database"].doubts], ["bills.amount"])


class Design(test_release_cycle.ReleaseCycle):
    test_v02_stops_after_handoff_and_next_release_reopens_intake = None
    test_next_release_needs_a_finished_release = test_retry_keeps_the_first_archive_and_one_mark = None
    test_two_full_cycles = None

    def test_decisions_and_assumptions_are_asked_for(self):
        self.first_release()
        self.do("next_release")
        intake.advance("Subtract", self.info, "1.3", requirements=("Subtract numbers",), skip_constraints=True)
        self.do("assign", approvals=["1=auto", "2=auto"])
        self.assertIn("lets you approve", intake.resume(self.info)["next_action"])
        self.assertEqual(intake.advance("approve", self.info, "1.5", approve=True)["step"], "2.1")
        text = "Interface: nonvisual\n\nSubtract.\n\n## Decisions\n\nNone\n"
        saved = self.do("save_design", markdown=text, stack_needs=["script"])
        self.assertIn("Add Assumptions", saved["missing_headings"])
        saved = self.do("save_design", markdown=text + "\n## Assumptions\n\nNone\n")
        self.assertNotIn("missing_headings", saved)
        self.assertIn("lets you approve", saved["next_action"])
        roadmap_text = self.read("roadmap.md")
        self.write("roadmap.md", roadmap_text.replace("## Backlog", "### [ ] M2 Subtract | depends: M1\n## Backlog"))
        self.assertEqual(self.do("approve_design")["step"], "2.7")


if __name__ == "__main__":
    unittest.main()
