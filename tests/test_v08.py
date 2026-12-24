"""v0.8: each section has its own approval, and tools find what an agent would have to notice."""
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignments  # noqa: E402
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
        self.assertEqual((done.get("error"), done["step"], done["tag"]), (None, "4.1", "v0.1.0-1"))
        # @fault: each module that was signed off on auto stood on the card with an Approve button, as if the work waited for the user.
        self.assertNotIn("review_pending", done)
        self.assertNotIn("review_pending", work.work("resume", path=self.info))
        shown = lambda: [w["title"] for w in status.collect(self.info, work.work("resume", path=self.info), work._roadmap(self.info)[1], "x")["waiting"]]  # noqa: E731
        self.assertEqual(shown(), [])
        self.assign("3.7=user")  # who wants to approve modules again also sees those from before
        self.assertEqual((shown(), work.work("resume", path=self.info)["review_pending"]), (["Look at module Core"], ["M1"]))
        self.assign("3.7=auto")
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
        self.gate("M1.1.1")
        self.assign("3-plan=user")
        self.assertEqual(work.work("resume", path=self.info)["step"], "3.5")

    def test_no_check_or_gate_goes_around_the_plan(self):
        self.assign("3-plan=user")
        for done in (self.check("M1.1.1"), self.gate("M1.1.1")):
            self.assertIn("approve plan M1", done["error"])
        self.assertEqual(work.work("resume", path=self.info)["step"], "3.3")

    def test_two_rows_for_one_section_need_the_user(self):
        file = self.info.parent.parent / "_config" / "assignments.md"
        row = "| `3.7` | 3.7 Finished module | any | | user |"
        text = file.read_text(encoding="utf-8")
        self.assertIn(row, text)
        file.write_text(text.replace(row, f"{row}\n{row.replace('user', 'auto')}"), encoding="utf-8")
        self.assertEqual({key for key, who in assignments.approvals(self.info).items() if who == "user"}, {"1", "2.6", "3-plan", "3.4-decide", "3.4-fix", "3.4-dispute", "3.6-hunt", "3.7", "4.3", "5-docs", "5"})
        self.assertIn("approve plan M1", self.check("M1.1.1")["error"])
        self.assertIn("two rows for 3.7", work.work("resume", path=self.info)["assigned"]["error"])

    def test_a_reopened_feature_gives_no_version(self):
        self.ready()
        board = self.board()
        board.write_text(board.read_text(encoding="utf-8").replace("F Add numbers | gate:", "F Add numbers | counted: before | gate:"), encoding="utf-8")  # written before v0.13
        self.assertIn("Version: 0.0.0.0\n", board.read_text(encoding="utf-8"))
        board.write_text(board.read_text(encoding="utf-8").replace("## Backlog", "  - [ ] M1.1.2 T More | test: check_y.py\n## Backlog"), encoding="utf-8")
        self.gate("M1", reopen=True)
        for text in ("raise SystemExit(1)\n", "print('ok')\n"):
            (self.root / "check_y.py").write_text(text, encoding="utf-8")
            self.check("M1.1.2", script="check_y.py")
        self.assertNotIn("error", self.gate("M1.1.2"))
        work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "check_y.py"], kind="behavior", item="M1.1")
        self.assertEqual((self.gate("M1.1").get("error"), "Version: 0.0.0.0\n" in board.read_text(encoding="utf-8"), "counted" in board.read_text(encoding="utf-8").split("-->")[-1]),
                         (None, True, False))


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


class Cycles(test_release_cycle.ReleaseCycle):
    """What happens between and after releases."""
    test_v02_stops_after_handoff_and_next_release_reopens_intake = None
    test_next_release_needs_a_finished_release = test_retry_keeps_the_first_archive_and_one_mark = None
    test_two_full_cycles = None

    def second(self, module):
        self.do("next_release")
        intake.advance("Subtract", self.info, "1.3", requirements=("Subtract numbers",), skip_constraints=True)
        intake.advance("approve", self.info, "1.5", approve=True)
        self.do("save_design", markdown="Interface: nonvisual\n\nSECOND design.", stack_needs=["script"])
        self.write("roadmap.md", self.read("roadmap.md").replace(
            "## Backlog", f"### [ ] {module} Subtract | depends: M1\n- [ ] {module}.1 F S\n  - [ ] {module}.1.1 T S | test: check_y.py\n## Backlog"))
        self.assertNotIn("error", self.do("approve_design", approved=True))
        self.check(script="main.py", kind="startup")
        self.build(module, "check_y.py")
        self.finalize("FR-2")

    def test_a_release_under_an_old_heading_is_kept_too(self):
        self.write("roadmap.md", self.read("roadmap.md").replace("### [ ] M1 ", "## Milestone A Sums\n### [ ] M1 "))
        self.first_release()
        self.second("M2")
        self.assertIn("Version: 0.2.0\n", self.read("roadmap.md"))
        self.assertNotIn("error", self.do("next_release"))
        self.assertIn("SECOND design.", self.read("releases/v0.2.0/design-record.md"))
        self.assertNotIn("SECOND", self.read("releases/v0.1.0/design-record.md"))

    def test_nothing_is_cleared_when_the_archive_belongs_to_another_release(self):
        self.first_release()
        (self.docs / "releases" / "v0.1.0").mkdir(parents=True)
        self.write("releases/v0.1.0/design-record.md", "Another one.\n")
        self.assertIn("belongs to an earlier release", self.do("next_release")["error"])
        self.assertIn("FR-1: Add numbers", self.read("scope-and-acceptance.md"))

    def test_a_repair_in_stage_4_comes_first(self):
        self.assertEqual(self.build("M1", "check_x.py")["step"], "4.1")
        self.write("roadmap.md", self.read("roadmap.md").replace("## Backlog", "- [ ] M1.2 F Fix: bad\n  - [ ] M1.2.1 T X | test: check_y.py\n## Backlog"))
        now = self.do("resume")
        self.assertEqual((now["step"], now["item"]), ("3.4", "M1.2.1"))
        self.assertIn("current phase", self.do("checkpoint", phase="testing", outcome="passed", markdown="x")["error"])
        self.assertFalse(self.check("M1.2.1", "check_y.py")["passed"])
        (self.root / "check_y.py").write_text(test_release_cycle.PASS, encoding="utf-8")
        for item in ("M1.2.1", "M1.2"):
            self.check(item, "check_y.py")
            done = self.do("gate", item=item)
            self.assertNotIn("error", done)
        self.assertEqual(done["step"], "4.1")
        self.finalize("FR-1")

    def test_a_release_that_waits_is_shown(self):
        self.build("M1", "check_x.py")
        for phase, words in (("testing", "ok"), ("validation", "FR-1: ok")):
            self.do("checkpoint", phase=phase, outcome="passed", markdown=words, check_id=self.check()["check_id"], files=["check_ok.py"])
        check = self.check()["check_id"]
        doc, rm = work._roadmap(self.info)
        roadmap.wait(rm, "M1", "look", "The menu is gone: look/M1-before.png, look/M1-after.png", today="2026-12-24")
        doc.write_text(rm.render(), encoding="utf-8")
        for asks in (False, True):  # also when the user approved the release, or left it to the agent
            unseen = self.do("checkpoint", phase="handoff", outcome="passed", markdown="Run it", check_id=check, files=["check_ok.py"], approved=asks)
            self.assertIn("has not seen yet what changed in M1: The menu is gone", unseen["error"])
        self.assertNotIn("error", self.do("wait", item="M1", until="look", outcome="passed", markdown="Fine"))
        self.assertEqual(self.do("resume")["step"][0], "5")
        refused = self.do("checkpoint", phase="handoff", outcome="passed", markdown="Run it", check_id=check, files=["check_ok.py"])
        self.assertIn("approve release", refused["error"])
        self.assertIn("release waits", refused["notify"])
        now = self.do("resume")
        self.assertEqual([w["say"] for w in status.collect(self.info, now, work._roadmap(self.info)[1], "x")["waiting"]], ["approve release"])
        done = self.do("checkpoint", phase="handoff", outcome="passed", markdown="Run it", check_id=check, files=["check_ok.py"], approved=True)
        self.assertEqual((done.get("error"), done["status"]), (None, "Complete"))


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
        self.assertIn("In a circle: game-core, view, world", self.run_check("M1", ["check_x.py"])["error"])  # before the tests run
        self.graph.write_text(self.graph.read_text(encoding="utf-8").replace("\n## Allowed exceptions\n", "\n## Allowed exceptions\n\n- game-core → view: old plugin\n"), encoding="utf-8")
        self.run_check("M1", ["check_x.py"])
        self.assertNotIn("error", self.gate("M1"))


for name in dir(test_codemap.Codemap):  # only its project, not its tests again
    if name.startswith("test_"):
        setattr(Rules, name, None)


DRAW = """import pathlib, sys
folder = pathlib.Path('overlord/docs/pictures/M1.1')
for name, shade in {shades}.items():
    (folder / name).write_bytes(b'\\x89PNG\\r\\n\\x1a\\n' + shade)
"""


class Look(test_v07.Loop):
    """A feature that shows something passes only after somebody looked at what it shows now."""

    def setUp(self):
        super().setUp()
        self.board().write_text(self.board().read_text(encoding="utf-8").replace("M1.1 F Add numbers", "M1.1 F Add numbers | look: empty, Small window"), encoding="utf-8")
        self.green()
        self.gate("M1.1.1")

    def draw(self, shades=("a", "b")):
        names = dict(zip(("empty.png", "small-window.png"), (s.encode() for s in shades)))
        (self.root / "check_x.py").write_text(DRAW.replace("{shades}", repr(names)), encoding="utf-8")
        result = self.check("M1.1")
        self.assertTrue(result["passed"], result)

    def look(self, text="empty: fine\nsmall window: button cut off, repaired"):
        return work.work("look", path=self.info, item="M1.1", markdown=text)

    def test_the_whole_way(self):
        self.check("M1.1")
        self.assertIn("saved no new empty.png, small-window.png", self.gate("M1.1")["error"])
        self.assertIn("saved no empty.png", self.look()["error"])
        self.draw()
        self.assertIn("Look at the pictures of M1.1 first", self.gate("M1.1")["error"])
        self.assertIn("Write what you saw", self.look(" ")["error"])
        self.assertEqual(self.look()["looked"], "M1.1")
        done = self.gate("M1.1")
        self.assertEqual((done.get("error"), done["version"]), (None, "0.0.0.0"))  # a feature gives no version
        self.assertIn("button cut off, repaired", (self.board().parent / "checks" / "M1.md").read_text(encoding="utf-8"))
        self.assertEqual(self.gate(None, verify=True)["problems"], [])
        self.assertEqual((self.board().parent / "pictures" / ".gitignore").read_text(encoding="utf-8"), "*\n")
        shown = status._shown(self.board().parent, work._roadmap(self.info)[1], work._roadmap(self.info)[1].items["M1"])
        self.assertEqual(shown, [{"name": "Add numbers: empty", "src": "pictures/M1.1/empty.png"}, {"name": "Add numbers: Small window", "src": "pictures/M1.1/small-window.png"}])

    def test_new_pictures_need_another_look_and_equal_ones_do_not(self):
        self.draw()
        self.look()
        self.draw(("a", "c"))
        self.assertIn("first", self.gate("M1.1")["error"])
        self.draw()
        self.assertNotIn("error", self.gate("M1.1"))

    def test_old_pictures_do_not_count(self):
        self.draw()
        self.look()
        (self.root / "check_x.py").write_text("print('draws nothing')\n", encoding="utf-8")
        self.check("M1.1")
        self.assertIn("saved no new", self.gate("M1.1")["error"])

    def test_a_picture_that_changes_after_the_check_is_not_what_was_checked(self):
        self.draw()
        (self.board().parent / "pictures" / "M1.1" / "empty.png").write_bytes(b"\x89PNG\r\n\x1a\nother")
        self.assertIn("empty.png changed", self.look()["error"])

    def test_what_is_added_later_is_looked_at_too(self):
        self.draw()
        self.look()
        self.gate("M1.1")
        self.check("M1")
        board = self.board()
        board.write_text(board.read_text(encoding="utf-8").replace("look: empty, Small window", "look: empty, Small window, dark"), encoding="utf-8")
        self.assertIn("saved no dark.png", self.gate(None, verify=True)["problems"][0])
        self.assertIn("Reopen module M1", self.gate("M1")["error"])
        done = self.gate("M1", reopen=True)
        self.assertEqual((done.get("error"), done["step"], done["item"]), (None, "3.5", "M1.1"))

    def test_states_need_names_of_their_own(self):
        line = "Version: 0.0.0.0\n\n### [ ] M1 A | depends: none{}\n- [ ] M1.1 F B | look: {}\n"
        for module, states in (("", "C, C++"), ("", "light+dark, light/dark"), ("", ""), ("", "!"), ("", "empty,"), (" | look: empty", "dark")):
            with self.subTest(states), self.assertRaisesRegex(roadmap.RoadmapError, "look:"):
                roadmap.Roadmap.parse(line.format(module, states))
        self.assertEqual(list(roadmap.Roadmap.parse(line.format("", "empty, Größe 2")).items["M1.1"].states), ["empty.png", "größe-2.png"])

    def test_words_cannot_pretend_to_be_a_record(self):
        self.draw()
        self.look('<!-- overlord-look {"item":"M1.1","pictures":{"empty.png":"x"}} -->')
        self.assertEqual((self.board().parent / "checks" / "M1.md").read_text(encoding="utf-8").count("\n<!-- overlord-look"), 1)

    def test_a_visual_project_is_told_when_nothing_is_looked_at(self):
        board = self.board()
        board.write_text(board.read_text(encoding="utf-8").replace(" | look: empty, Small window", ""), encoding="utf-8")
        (board.parent / "design-record.md").write_text("Interface: visual\n", encoding="utf-8")
        for item in ("M1.1", "M1"):
            self.check(item)
            done = self.gate(item)
        self.assertIn("No feature of M1", done["without_pictures"])

    def test_a_project_without_screens_is_not_told(self):
        board = self.board()
        board.write_text(board.read_text(encoding="utf-8").replace(" | look: empty, Small window", ""), encoding="utf-8")
        (board.parent / "design-record.md").write_text("Interface: nonvisual\n", encoding="utf-8")
        for item in ("M1.1", "M1"):
            self.check(item)
            done = self.gate(item)
        self.assertNotIn("without_pictures", done)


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
        self.assertIn("committed", self.commit(f"API_TOKEN = '{'a1b2' * 6}'  # {work.HARMLESS}\n"))

    def test_what_counts_as_one(self):
        long = "x9" * 12
        for line in ("-----BEGIN RSA PRIVATE KEY-----", f'"password": "{long}"', f"let secret_key: &str = \"{long}\";", "ghp_" + "a1" * 18, f"client_secret => '{long}'",
                     f'apiKey := "{long}"', f"const API_KEY: &'static str = \"{long}\";", f'char api_key[] = "{long}";', f'#define API_KEY "{long}"',
                     'password = "aB3@kd92&Lm1xQw9z"', f'secret_field = "{long}"', f'export const apiKey: string = "{long}"', f'conn = "postgres://admin:{long}@db.example.com/x"'):
            with self.subTest(line):
                self.assertTrue(work._gives_access(line))
        for line in ("token = os.environ['SERVICE_TOKEN_NAME_1']", 'password = "${DATABASE_PASSWORD_1}"', "token = next_token(text)", 'password = "short1"',
                     'TOKEN_KIND = "left parenthesis 1"', "-----BEGIN PUBLIC KEY-----", '{"token_url": "https://oauth2.googleapis.com/token2"}', 'PASSWORD_RESET_URL = "/v1/account/password/reset"',
                     'secret_name = "projects/12/secrets/db"', 'credentials = "config/credentials-v2.json"', '"tokenizer": "cl100k_base_tokenizer"',
                     'def call(api_key: str, model="claude-3-5-sonnet-20241022"):', 'password_hasher = "pbkdf2_sha256_hasher"', "url = postgres://{user1}:{password_of_user1}@host",
                     'secret = "please-enter-your-password"'):
            with self.subTest(line):
                self.assertFalse(work._gives_access(line, True))


    def test_settings_need_no_quotes(self):
        long = "x9" * 12
        for line in (f"DB_PASSWORD={long}", f"  password: {long}", f"export API_KEY={long}  # real", f"spring.datasource.password={long}", "DB_PASSWORD=aB3@kd92&Lm1xQw9z"):
            with self.subTest(line):
                self.assertTrue(work._gives_access(line, True))
                self.assertFalse(work._gives_access(line))  # in code it is a variable
        self.repository()
        (self.root / "app.env").write_text(f"DB_PASSWORD={long}\n", encoding="utf-8")
        self.assertEqual(work._secrets(self.root, ["app.env"]), ["app.env:1"])
        (self.info.parent.parent / "_config" / "checks.json").write_text('{"no_secrets": ["app.env"]}', encoding="utf-8")
        self.assertEqual(work._secrets(self.root, ["app.env"]), [])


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


class Indexes(test_readers.Reader):
    files = {
        "db/1.sql": "CREATE TABLE a (id int PRIMARY KEY, height_feet real, feed_rate real, unit_price real);\nCREATE TABLE b (id int PRIMARY KEY, x int REFERENCES a, y int REFERENCES a);\n"
                    "CREATE TABLE b_new (id int PRIMARY KEY, x int REFERENCES a, y int REFERENCES a);\nCREATE INDEX i ON b_new (x);\nCREATE INDEX j ON b_new (y);\n"
                    "DROP TABLE b;\nALTER TABLE b_new RENAME TO b;\nALTER TABLE b RENAME COLUMN y TO z;\n",
        "app.py": 'db.execute("CREATE TABLE c (id int PRIMARY KEY, w int REFERENCES a(id))")\ndb.execute("CREATE INDEX IF NOT EXISTS k ON c (w)")\n',
    }

    def test_they_are_found_after_renames_and_in_code(self):
        self.assertEqual([d.split(" ")[1] for d in self.scan()["database"].doubts], ["a.unit_price"])


class OnlyNamed(test_readers.Reader):
    files = {"a.py": '"""A."""\nimport b\nclass A:\n    other: b.B\n',
             "b.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from a import A\nclass B:\n    owner: 'A'\n"}

    def test_a_type_that_is_only_named_is_no_use(self):
        self.assertEqual(self.uses("shop"), {"a.py": ["b.py"], "b.py": []})


class NamedAndUsed(test_readers.Reader):
    files = {"a.py": '"""A."""\nimport b\nclass A: pass\n',
             "b.py": "import typing\nif typing.TYPE_CHECKING:\n    from a import A\ndef make():\n    from a import A\n    return A()\n",
             "c.py": "from typing import TYPE_CHECKING\nif not TYPE_CHECKING:\n    from a import A\n"}

    def test_a_name_that_is_also_used_counts(self):
        self.assertEqual(self.uses("shop"), {"a.py": ["b.py"], "b.py": ["a.py"], "c.py": ["a.py"]})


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
        self.do("assign", approvals=["1=auto", "2.6=auto"])
        self.assertIn("lets you approve", intake.resume(self.info)["next_action"])
        self.assertEqual(intake.advance("approve", self.info, "1.5", approve=True)["step"], "2.1")
        text = "Interface: nonvisual\n\nSubtract.\n\n## Decisions\n\nNone\n"
        saved = self.do("save_design", markdown=text, stack_needs=["script"])
        self.assertIn("Add Patterns and Assumptions", saved["missing_headings"])
        saved = self.do("save_design", markdown=text + "\n## Assumptions\n\nNone\n\n## Patterns\n\nNone\n")
        self.assertNotIn("missing_headings", saved)
        self.assertIn("lets you approve", saved["next_action"])
        roadmap_text = self.read("roadmap.md")
        self.write("roadmap.md", roadmap_text.replace("## Backlog", "### [ ] M2 Subtract | depends: M1\n## Backlog"))
        self.assertEqual(self.do("approve_design")["step"], "2.7")


if __name__ == "__main__":
    unittest.main()
