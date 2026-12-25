"""v0.3: Windows launcher, timeouts, text sources, cargo targets, evaluations, platforms, check logs."""
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import work  # noqa: E402
import workspace  # noqa: E402
from ui_plan import visual_interface  # noqa: E402

FAIL, PASS = "raise SystemExit(1)\n", "pass\n"
LOOP = "overlord/3_development_loop/4_build_task/skills.md"
DESIGN = "overlord/2_architecture_and_planning/1_user_flows/skills.md"


REPORT = "# Store\n\n## Candidates\n\n## Workload\n\n## Measurements\n\n## Revisit when\n\n## Decision\n"


class Base(unittest.TestCase):
    tasks = "  - [ ] M1.1.1 T Adds two numbers | test: check_x.py\n"
    module = "### [ ] M1 Core | depends: none"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # on Windows the virus scanner still holds what a test ended
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.info = workspace.make_workspace(self.root)
        self.docs = self.root / "overlord" / "docs"
        (self.docs / "scope-and-acceptance.md").write_text(
            "# Scope and Acceptance\n\n## In Scope\n- FR-1: Add numbers\n## Deferred\n", encoding="utf-8")
        for name, body in {"main.py": "print(1 + 1)\n", "check_ok.py": PASS, "check_x.py": FAIL}.items():
            (self.root / name).write_text(body, encoding="utf-8")
        (self.docs / "roadmap.md").write_text(
            f"# Roadmap\n\nVersion: 0.0.0.0\n\n{self.module}\n- [ ] M1.1 F Add numbers\n{self.tasks}## Backlog\n",
            encoding="utf-8")
        workspace.set_cursor(self.info, "3.4", LOOP, "Continue.")

    def roadmap(self):
        return (self.docs / "roadmap.md").read_text(encoding="utf-8")

    def check(self, item, script="check_x.py", files=(), **more):
        return work.work("check", path=self.info, command=["python3", script],
                         files=[script, "main.py", *files], kind="behavior", item=item, **more)

    def gate(self, item, **more):
        return work.work("gate", path=self.info, item=item, **more)

    def records(self, name):
        return work._checks(self.info) if name is None else [
            json.loads(line[len("<!-- overlord-check "):-len(" -->")])
            for line in (self.docs / name).read_text(encoding="utf-8").splitlines()
            if line.startswith("<!-- overlord-check ")]


class Launcher(unittest.TestCase):
    STUB = r"C:\Users\me\AppData\Local\Microsoft\WindowsApps\python3.exe"

    def test_windows_store_stub_runs_this_interpreter(self):
        run = work._executable(["python3", "t.py"], windows=True, which=lambda name: self.STUB)
        self.assertEqual(run, [sys.executable, "t.py"])
        self.assertEqual(work._executable(["python", "t.py"], windows=True, which=lambda name: None)[0], sys.executable)

    def test_real_interpreters_and_other_commands_are_kept(self):
        real = lambda name: r"C:\Python314\python.exe"  # noqa: E731
        self.assertEqual(work._executable(["python", "t.py"], windows=True, which=real), ["python", "t.py"])
        self.assertEqual(work._executable(["python3", "t.py"], windows=False, which=lambda name: None), ["python3", "t.py"])
        self.assertEqual(work._executable(["cargo", "test"], windows=True, which=lambda name: None), ["cargo", "test"])


class Timeouts(Base):
    def test_timeout_is_never_red(self):
        (self.root / "check_x.py").write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
        r = self.check("M1.1.1", timeout_seconds=1)
        self.assertFalse(r["passed"])
        self.assertEqual(self.records("checks/M1.md")[-1]["error"], "timeout")
        (self.root / "check_x.py").write_text(PASS, encoding="utf-8")
        self.assertTrue(self.check("M1.1.1")["passed"])
        self.assertIn("no failing check", self.gate("M1.1.1")["error"])


class TextSources(Base):
    def run_cli(self, *args, stdin=None):
        done = subprocess.run([sys.executable, "-B", str(self.root / "overlord" / "tooling" / "work.py"), *args],
                              input=stdin, capture_output=True, cwd=self.root, timeout=60)
        return json.loads(done.stdout.decode("utf-8"))

    def setUp(self):
        super().setUp()
        workspace.set_cursor(self.info, "2.1", DESIGN, "Design.")

    def test_large_design_from_file(self):
        body = "Interface: nonvisual\n\n" + "A design line with “quotes” and — dashes.\n" * 5000
        self.assertGreater(len(body.encode("utf-8")), 200_000)
        (self.root / "design-draft.md").write_text(body, encoding="utf-8", newline="\n")
        r = self.run_cli("save_design", "--markdown-file", "design-draft.md", "--stack-need", "native")
        self.assertEqual((r.get("error"), r["step"]), (None, "2.6"), r)
        saved = (self.docs / "design-record.md").read_text(encoding="utf-8")
        self.assertEqual(saved, "# Design Record\n\n**Proposed stack:** Rust\n\n" + body.strip() + "\n")

    def test_design_from_stdin_is_utf8(self):
        r = self.run_cli("save_design", "--markdown-stdin", "--stack-need", "native",
                         stdin="Interface: nonvisual\n\nNaïve — “design”.\n".encode("utf-8"))
        self.assertEqual(r.get("error"), None, r)
        self.assertIn("Naïve — “design”.", (self.docs / "design-record.md").read_text(encoding="utf-8"))

    def test_two_sources_or_a_missing_file_are_refused(self):
        (self.root / "d.md").write_text("x", encoding="utf-8")
        r = self.run_cli("save_design", "--markdown", "inline", "--markdown-file", "d.md")
        self.assertIn("once", r["error"])
        self.assertIn("not a file", self.run_cli("save_design", "--markdown-file", "none.md")["error"])
        self.assertEqual((self.docs / "design-record.md").read_text(encoding="utf-8").strip(), "# Design Record")


class CargoTargets(Base):
    def target(self, command, cwd, files):
        tracked = [(self.root / f) for f in files]
        for f in tracked:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("", encoding="utf-8")
        work._check_target(command, self.root, (self.root / cwd).resolve(), files)

    def test_workspace_member_and_subcommands(self):
        files = ["Cargo.toml", "crates/core/tests/startup.rs"]
        for command in (["cargo", "test"], ["cargo", "test", "-p", "core", "--test", "startup"],
                        ["cargo", "bench"], ["cargo", "run", "--", "--headless"],
                        ["cargo", "nextest", "run"], ["cargo", "+stable", "test"]):
            self.target(command, "crates/core", files)
            self.target(command, ".", files)

    def test_other_subcommands_or_untracked_manifest_are_refused(self):
        for command, files in ((["cargo", "build"], ["Cargo.toml"]), (["cargo", "test"], ["src/lib.rs"]),
                               (["cargo", "nextest", "list"], ["Cargo.toml"])):
            with self.assertRaisesRegex(ValueError, "Cargo.toml"):
                self.target(command, ".", files)


class PageTargets(Base):
    def target(self, command, files):
        for f in files:
            (self.root / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / f).write_text("{}", encoding="utf-8")
        work._check_target(command, self.root, self.root, files)

    def test_a_runner_of_page_tests_is_a_check_by_its_own_name(self):
        files = ["e2e/a.spec.ts", "e2e/b.spec.ts", "playwright.config.ts", "package.json"]
        for head in ("npx playwright test", "npx.cmd playwright test", "npx --no-install playwright test --project=chromium", "node_modules/.bin/playwright test", "pnpm exec vitest run", "npx jest"):
            for named in (files[:1], files[:2], ["e2e"], []):
                self.target([*head.split(), *named], files)
        self.target(["npx", "playwright", "test", "e2e/a.spec.ts", "--config", "playwright.config.ts"], files)

    def test_only_options_that_leave_every_test_in_the_run(self):
        files = ["e2e/a.spec.ts", "playwright.config.ts", "vitest.config.ts", "package.json"]
        for head, options in (("npx playwright test", "--list|--last-failed|--only-changed|--grep=a|--grep a|--grep-invert b|-g a|--ui|--debug|--pass-with-no-tests|--update-snapshots|--retries=2|--retries 2|--shard=1/2|--help|--version|--output=src"),
                              ("npx playwright", "--version|--help"), ("npx vitest run", "--passWithNoTests|--changed|-t a|--testNamePattern=a|--watch|-w|-u|--help|--version|--ui"),
                              ("npx vitest", "--list|--watch"), ("npx jest", "--listTests|--showConfig|--clearCache|--passWithNoTests|--onlyChanged|-o|--onlyFailures|-t a|--watchAll|-u|--version|--help")):
            for option in options.split("|"):
                for named in ([], files[:1]):
                    with self.assertRaisesRegex(ValueError, f"Leave out {option.split()[0]}|Run playwright test", msg=(head, option)):
                        self.target([*head.split(), *option.split(), *named], files)
        with self.assertRaisesRegex(ValueError, "Leave out --list"):  # also as a file of the check
            self.target(["node_modules/.bin/playwright", "test", "--list"], [*files, "node_modules/.bin/playwright"])
        for head, words in (("npx jest", "-i|-w 4|-w=4|-w4|-w 50%|--forceExit"), ("npx playwright test", "-j 4|-j=4|-j4|-j 50%")):
            for word in words.split("|"):
                self.target([*head.split(), *word.split(), files[0]], files)
        for head, words in (("npx jest", "-w|-j 4"), ("npx vitest run", "-w 4|-i|-j 4|--forceExit"), ("npx playwright test", "-j|-w 4|-i|--forceExit")):  # -w watches there, or means nothing
            for word in words.split("|"):
                with self.assertRaisesRegex(ValueError, "Leave out -", msg=(head, word)):
                    self.target([*head.split(), *word.split(), files[0]], files)
        for head in ("npx playwright test --reporter=line --workers=1 --retries=0 --project=chromium --max-failures 1", "npx playwright test --reporter line --config playwright.config.ts --retries 0",
                     "npx vitest --run --reporter verbose -c vitest.config.ts", "npx vitest run --no-file-parallelism --coverage", "npx jest --ci --runInBand --maxWorkers 2 --"):
            for named in ([], files[:1]):
                self.target([*head.split(), *named], files)

    def test_a_script_of_the_project_takes_no_other_options(self):
        files = ["e2e/a.spec.ts", "vitest.config.ts", "package.json"]
        scripts = {"e2e": "npm run build && cross-env CI=1 playwright test", "test": "vitest run", "unit": "node_modules/.bin/jest", "own": "node check.js", "serve": "node serve.js playwright.html"}
        self.target(["npx", "playwright", "test"], [*files, "playwright.config.ts"])  # writes the files
        (self.root / "package.json").write_text(json.dumps({"scripts": scripts}), encoding="utf-8")
        target = lambda command: work._check_target(command.split(), self.root, self.root, files)  # noqa: E731
        for command in ("npm run e2e -- --list", "pnpm run e2e --list", "npm run e2e -- e2e/a.spec.ts -g a", "npm test -- --watch", "yarn run unit --listTests"):
            with self.assertRaisesRegex(ValueError, "Leave out -", msg=command):
                target(command)
        for command in ("npm run e2e", "npm run e2e --silent", "npm run e2e -- e2e/a.spec.ts --workers=1", "npm test -- --coverage", "npm run own -- --list", "npm run serve -- --port 1"):
            target(command)

    def test_what_is_no_run_of_these_tests_is_refused(self):
        self.target(["npx", "playwright", "test"], ["other/c.spec.ts", "playwright.config.ts"])
        for command, files in ((["npx", "playwright", "test", "other/c.spec.ts"], ["playwright.config.ts"]), (["npx", "playwright", "test"], ["e2e/a.spec.ts"]),
                               (["npx", "playwright", "install"], ["playwright.config.ts"]), (["npx", "cowsay", "e2e/a.spec.ts"], ["e2e/a.spec.ts"])):
            with self.assertRaises(ValueError, msg=command):
                self.target(command, files)


class BuildTargets(Base):
    PRESETS = ('{"workflowPresets": [{"name": "dev", "steps": [{"type": "configure"}, {"type": "build"}, {"type": "test"}]},'
               ' {"name": "only", "steps": [{"type": "build"}]}]}')

    def target(self, command, files, cwd="."):
        for f in files:
            (self.root / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / f).write_text({"CMakePresets.json": self.PRESETS, "Makefile": "all:\n\ntest: all\n\t./t\n"}.get(f, ""), encoding="utf-8")
        (self.root / cwd).mkdir(parents=True, exist_ok=True)
        work._check_target(command, self.root, (self.root / cwd).resolve(), files)

    def test_tools_that_build_and_test(self):
        for command, files in ((["mvn", "-q", "test"], ["pom.xml"]), (["./mvnw", "verify"], ["pom.xml"]), (["mvn", "test", "-Dtest=Orders"], ["pom.xml"]),
                               (["gradle", "test"], ["build.gradle"]), (["./gradlew", ":core:test", "--tests", "Orders"], ["settings.gradle.kts"]),
                               (["gradle", "integrationTest"], ["build.gradle.kts"]), (["cmake", "--workflow", "--preset", "dev"], ["CMakePresets.json"]),
                               (["cmake", "--workflow", "--preset=dev"], ["CMakePresets.json"]), (["make", "test"], ["Makefile"])):
            with self.subTest(command=command):
                self.target(command, files)
        self.target(["mvn", "test"], ["pom.xml"], "core")

    def test_tools_that_may_prove_nothing(self):
        for command, files in ((["mvn", "package"], ["pom.xml"]), (["mvn", "test", "-DskipTests"], ["pom.xml"]), (["mvn", "test"], ["src/A.java"]),
                               (["gradle", "build"], ["build.gradle"]), (["gradle", "check", "-x", "test"], ["build.gradle"]), (["./gradlew", "tasks"], ["build.gradle", "gradlew"]),
                               (["ctest"], ["CMakeLists.txt"]), (["cmake", "--build", "build"], ["CMakeLists.txt"]), (["cmake", "--workflow", "--preset", "only"], ["CMakePresets.json"]),
                               (["make", "check"], ["Makefile"]), (["make", "-n", "test"], ["Makefile"]), (["make", "test"], ["main.c"])):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.target(command, files)

    def test_success_without_a_test_is_no_evidence(self):
        def none(command, output=""):
            return bool(work._ran_no_test(command, self.root, time.time(), output))

        self.assertTrue(none(["cmake", "--workflow"], "No tests were found!!!"))
        self.assertFalse(none(["cmake", "--workflow"], "100% tests passed"))
        self.assertFalse(none(["make", "test"]))
        for command, report in ((["mvn", "test"], "core/target/surefire-reports/TEST-A.xml"), (["./gradlew", "test"], "app/build/test-results/test/TEST-A.xml")):
            file = self.root / report
            file.parent.mkdir(parents=True)
            self.assertTrue(none(command))
            file.write_text("<testsuite tests='0'/>", encoding="utf-8")
            self.assertTrue(none(command))
            file.write_text("<testsuite><testcase name='a'/></testsuite>", encoding="utf-8")
            self.assertFalse(none(command))
            os.utime(file, (1, 1))  # from an earlier run
            self.assertEqual(none(command), command[0] == "mvn")

    def test_windows_starts_command_files_by_their_full_name(self):
        npm = r"C:\\node\\npm.CMD"
        self.assertEqual(work._executable(["npm", "test"], windows=True, which=lambda name: npm), [npm, "test"])
        self.assertEqual(work._executable(["npm", "test"], windows=False, which=lambda name: npm), ["npm", "test"])
        (self.root / "gradlew.bat").write_text("", encoding="utf-8")
        self.assertEqual(work._executable(["./gradlew", "test"], self.root, windows=True, which=lambda name: None)[1:], ["test"])
        self.assertTrue(work._executable(["./gradlew", "test"], self.root, windows=True, which=lambda name: None)[0].endswith("gradlew.bat"))


class Evaluations(Base):
    tasks = "  - [ ] M1.1.1 E Compare stores | report: docs/decisions/store.md\n"

    def setUp(self):
        super().setUp()
        (self.root / "docs" / "decisions").mkdir(parents=True)
        (self.root / "docs" / "decisions" / "store.md").write_text(REPORT + "Use A.\n", encoding="utf-8")

    def ran(self):
        return self.check("M1.1.1", script="check_ok.py", files=["docs/decisions/store.md"])

    def test_gate_needs_report_check_then_approval(self):
        self.assertIn("Run the comparison", work.work("resume", path=self.info)["next_action"])
        self.assertIn("tracked docs/decisions/store.md", self.gate("M1.1.1", approved=True)["error"])
        self.assertTrue(self.check("M1.1.1", script="check_ok.py")["passed"])  # report not tracked
        self.assertIn("tracked docs/decisions/store.md", self.gate("M1.1.1", approved=True)["error"])
        r = self.ran()
        self.assertIn("approve decision M1.1.1", r["next_action"])
        self.assertIn("approval", self.gate("M1.1.1")["error"])
        self.assertIn("- [ ] M1.1.1", self.roadmap())
        r = self.gate("M1.1.1", approved=True)
        self.assertEqual((r.get("error"), r["step"], r["version"]), (None, "3.5", "0.0.0.0"), r)
        self.assertRegex(self.roadmap(), r"  - \[x\] M1\.1\.1 E Compare stores \| report: \S+ \| green: \w+ \| decided: \d{4}-")
        self.assertEqual(self.gate(None, verify=True)["problems"], [])

    def test_report_edited_after_the_check_blocks_the_gate(self):
        self.ran()
        (self.root / "docs" / "decisions" / "store.md").write_text(REPORT + "Use B.\n", encoding="utf-8")
        self.assertIn("changed", self.gate("M1.1.1", approved=True)["error"])
        self.assertIn("- [ ] M1.1.1", self.roadmap())

    def test_failing_check_does_not_count(self):
        self.check("M1.1.1", files=["docs/decisions/store.md"])  # check_x.py fails
        self.assertIn("no passing check", self.gate("M1.1.1", approved=True)["error"])

    def test_hand_ticked_evaluation_is_reported(self):
        (self.docs / "roadmap.md").write_text(self.roadmap().replace("- [ ] M1.1.1 E", "- [x] M1.1.1 E"), encoding="utf-8")
        self.assertIn("M1.1.1: decision evidence", self.gate(None, verify=True)["problems"][0])


class Hashing(Base):
    def test_line_endings_hash_alike_but_content_does_not(self):
        for name, data in {"lf.rs": b"fn a() {}\nfn b() {}\n", "crlf.rs": b"fn a() {}\r\nfn b() {}\r\n",
                           "other.rs": b"fn a() {}\nfn c() {}\n", "cr.rs": b"fn a() {}\rfn b() {}\r",
                           "a.bin": b"\0\r\n\0", "b.bin": b"\0\n\0"}.items():
            (self.root / name).write_bytes(data)
        h = work._hash_files(self.root, ["lf.rs", "crlf.rs", "other.rs", "cr.rs", "a.bin", "b.bin"])
        self.assertEqual(h["lf.rs"], h["crlf.rs"])
        self.assertEqual(len({h["lf.rs"], h["other.rs"], h["cr.rs"], h["a.bin"], h["b.bin"]}), 5)

    def test_checkout_with_other_line_endings_still_gates(self):
        (self.root / "main.py").write_bytes(b"print(1 + 1)\nprint(2)\n")
        self.assertFalse(self.check("M1.1.1")["passed"])
        (self.root / "check_x.py").write_text(PASS, encoding="utf-8")
        self.assertTrue(self.check("M1.1.1")["passed"])
        (self.root / "main.py").write_bytes(b"print(1 + 1)\r\nprint(2)\r\n")
        self.assertNotIn("error", self.gate("M1.1.1"))


class Platforms(Base):
    module = "### [ ] M1 Core | depends: none | platforms: here, elsewhere"

    def on(self, platform):
        self.addCleanup(setattr, work, "_platform", work._platform)
        work._platform = lambda: platform

    def test_module_needs_a_check_from_each_platform(self):
        self.on("here")
        self.assertFalse(self.check("M1.1.1")["passed"])
        (self.root / "check_x.py").write_text(PASS, encoding="utf-8")
        for item in ("M1.1.1", "M1.1"):
            self.assertTrue(self.check(item)["passed"])
            self.assertNotIn("error", self.gate(item))
        self.assertNotIn("error", work.work("hunt", path=self.info, item="M1", outcome="passed", markdown="No bugs found."))
        self.assertNotIn("error", work.work("document", path=self.info, item="M1", outcome="skipped", markdown="None."))
        r = self.check("M1")
        self.assertIn("on elsewhere", r["next_action"])
        self.assertIn("on elsewhere", self.gate("M1")["error"])
        self.on("elsewhere")
        self.assertEqual(self.check("M1")["next_action"], "Gate module M1.")
        self.assertEqual(self.records("checks/M1.md")[-1]["platform"], "elsewhere")
        self.assertNotIn("error", self.gate("M1"))
        self.assertRegex(self.roadmap(), r"### \[x\] M1 .* \| gate: \w+ \| gate-elsewhere: \w+")
        self.assertEqual(self.gate(None, verify=True)["problems"], [])
        workspace.inspect(self.info)
        r = self.gate("M1", signoff=True, approved=True)
        self.assertEqual((r.get("error"), r["step"]), (None, "4.1"), r)

    def test_signoff_rechecks_every_platform_gate(self):
        (self.root / "check_x.py").write_text(FAIL, encoding="utf-8")
        self.on("here")
        self.check("M1.1.1")
        (self.root / "check_x.py").write_text(PASS, encoding="utf-8")
        for item in ("M1.1.1", "M1.1"):
            self.check(item)
            self.gate(item)
        self.check("M1")
        self.on("elsewhere")
        self.check("M1")
        self.assertNotIn("error", self.gate("M1"))
        (self.root / "main.py").write_text("print(3)\n", encoding="utf-8")
        self.assertIn("Run check --id=M1, ", self.gate("M1", signoff=True, approved=True)["error"])


class CheckLogs(Base):
    def test_stage3_records_go_to_the_module_log(self):
        self.assertFalse(self.check("M1.1.1")["passed"])
        self.assertEqual(len(self.records("checks/M1.md")), 1)
        self.assertEqual(self.records("test-results.md"), [])
        self.assertTrue((self.docs / "checks" / "M1.md").read_text(encoding="utf-8").startswith("# Checks for module M1\n"))

    def test_v02_records_in_test_results_still_count(self):
        self.assertFalse(self.check("M1.1.1")["passed"])
        log = self.docs / "checks" / "M1.md"
        results = self.docs / "test-results.md"
        results.write_text(results.read_text(encoding="utf-8") + "\n" + log.read_text(encoding="utf-8").split("\n", 1)[1],
                           encoding="utf-8")
        log.unlink()
        (self.root / "check_x.py").write_text(PASS, encoding="utf-8")
        self.assertTrue(self.check("M1.1.1")["passed"])
        self.assertNotIn("error", self.gate("M1.1.1"))
        self.assertEqual(self.gate(None, verify=True)["problems"], [])

    def test_logs_read_in_module_order(self):
        folder = self.docs / "checks"
        folder.mkdir(exist_ok=True)
        for name in ("M10.md", "M2.md", "M11.md", "notes.md"):
            (folder / name).write_text(f'<!-- overlord-check {{"id":"{name}"}} -->\n', encoding="utf-8")
        self.assertEqual([c["id"] for c in work._checks(self.info)], ["M2.md", "M10.md", "M11.md"])

    def test_resume_and_roadmap_action_carry_the_slice(self):
        text = self.roadmap().replace("## Backlog", "### [ ] M2 Later | depends: M1\n- [ ] M2.1 F Other\n## Backlog")
        (self.docs / "roadmap.md").write_text(text, encoding="utf-8")
        for r in (work.work("resume", path=self.info), work.work("roadmap", path=self.info)):
            self.assertIn("  - [ ] M1.1.1 T Adds two numbers", r["roadmap_slice"])
            self.assertIn("### [ ] M2 Later", r["roadmap_slice"])
            self.assertNotIn("M2.1 F Other", r["roadmap_slice"])
        self.assertEqual(work.work("roadmap", path=self.info)["module"], "M1")


class NativeUi(unittest.TestCase):
    def test_native_ui_libraries_are_visual_unless_the_release_says_otherwise(self):
        for stack in ("Rust, egui", "Rust, RmlUi, Vulkan", "Rust, iced", "Rust, Slint", "C++, Dear ImGui"):
            self.assertTrue(visual_interface("Engine.", stack), stack)
            self.assertFalse(visual_interface("Interface: nonvisual\n\nEngine startup.", stack), stack)
        self.assertFalse(visual_interface("Engine.", "Rust, Vulkan, ash"))


if __name__ == "__main__":
    unittest.main()
