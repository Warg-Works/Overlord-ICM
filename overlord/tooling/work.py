"""Save Overlord design and later workflow checkpoints in the project."""

import argparse
import hashlib
from datetime import date
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote, unquote
from uuid import uuid4

from intake import (
    BRIEF_FIELDS, FIRST_REQUIREMENTS_STEP, HANDOFFS, INFO_PATH, NEXT_RELEASE, _atomic_write, _complete_step, _complete_substeps,
    _edit_section, _field_changes, _lock, _project_doc, _read_cursor, _read_field,
    _section,
)
from intake import STEPS as INTAKE_STEPS
import assignments
import roadmap
from roadmap import Roadmap, RoadmapError
from ui_plan import PLAN, REVIEW_LINK, REVIEW_STAMP, review_digest, visual_interface


DESIGN_REVIEW_STEP = "2.6"
SETUP_STEP = "2.7"
CHECK_GATE = "<!-- overlord:require-checks -->"
CHECK_EVIDENCE = r"^<!-- overlord-check (.+) -->$"
CHECK_TIMEOUT = 25
CHECK_TIMEOUT_MAX = 300
CHECK_TIMEOUT_CEILING = 86400
CHECK_CONFIG = "overlord/_config/checks.json"
RELEASE_MARK = r"^<!-- overlord-release (\d+) -->$"
CHECKED_SESSIONS = ("New Project", NEXT_RELEASE)
# Reset to these when a new release starts; the previous copies move to docs/releases/v<MASTER>/.
RELEASE_DOCS = {
    "requirements-and-scope.md": (
        "# Requirements and Scope\n\n- [Functional Requirements](functional-requirements.md)\n"
        "- [Nonfunctional Requirements](nonfunctional-requirements.md)\n"
        "- [Scope and Acceptance](scope-and-acceptance.md)\n"
    ),
    "scope-and-acceptance.md": "# Scope and Acceptance\n",
    "validation-results.md": "# Validation Results\n",
    "handoff.md": "# Handoff\n",
}
CHECK_EXCERPT_LENGTH = 1800
STACK_PREFIX = "**Proposed stack:** "
DESIGN_REVIEW = "Review overlord/docs/design-record.md. Request changes or reply 'approve design'."
DESIGN_READ = (
    "Use the chosen or proposed stack. Write the user flows, architecture, and build plan "
    "from confirmed scope. For a visual interface, finish the 2.5 plan and preview first. "
    "Then call overlord_work save_design."
)
PROPOSE_STACK = (
    "Select the relevant keys from stack_defaults. Call overlord_work with action "
    "propose_stack and stack_needs, then continue Design."
)
LOOP_FOLDERS = (
    "1_finalize_module_plan", "2_features", "3_tasks", "4_build_task",
    "5_validate_feature", "6_validate_module", "7_user_check",
)
STEPS = {
    "2.6": ("2_architecture_and_planning/6_roadmap", DESIGN_REVIEW),
    "2.7": (
        "2_architecture_and_planning/7_set_up_project",
        "Build the launch entry point. Pass a bounded startup check with overlord_check, kind startup, to start Stage 3.",
    ),
    **{f"3.{n}": (f"3_development_loop/{name}", "") for n, name in enumerate(LOOP_FOLDERS, 1)},
    "4.1": (
        "4_finalization/1_full_test_suite",
        "Read Stage 4. Run the full behavioral suite with overlord_check, then checkpoint testing with check_id.",
    ),
    "4.2": (
        "4_finalization/2_fix_and_retest",
        "Fix the failure, rerun the same command with overlord_check, then checkpoint testing.",
    ),
    "4.3": (
        "4_finalization/3_validate_against_scope",
        "Exercise the accepted user scenarios with overlord_check. Record each criterion and checkpoint validation with the current check_id.",
    ),
    "5.1": (
        "5_handoff_and_deployment/1_prepare_deliverable",
        "Verify the documented local run with overlord_check. Checkpoint handoff with its check_id, run instructions, and limits.",
    ),
}
# phase: (stage, next step on pass, doc, substeps completed on pass, completes stage)
PHASES = {
    "testing": ("4", "4.3", "test-results.md", ("4.1", "4.2"), False),
    "validation": ("4", "5.1", "validation-results.md", ("4.3",), True),
    "handoff": ("5", None, "handoff.md", ("5.1", "5.2", "5.3"), True),
}
FAILED_STEP = {"testing": "4.2", "validation": "4.3", "handoff": "5.1"}


def _move(text, step, decision, action=None):
    location, default = STEPS[step] if step else (None, "Workflow complete.")
    return _edit_section(text, "## Resume Cursor", _field_changes({
        "Current step and substep": step or "5.3",
        "Step file": f"overlord/{location}/skills.md" if location else "",
        "Status": "Active" if step else "Complete",
        "Last confirmed decision": decision,
        "Next action": action or default,
    }))


def _roadmap(path):
    doc = _project_doc(path, "roadmap.md")
    return doc, Roadmap.parse(doc.read_text(encoding="utf-8"))


def _current_module(rm, checks):
    """ID of the module the loop is on, or "" once every module is signed off."""
    return ".".join((roadmap.position(rm, checks)[1] or "").split(".")[:2])


def _in_module(item, module):
    return bool(module) and (item == module or item.startswith(module + "."))


def _module_logs(path):
    """Per-module Stage 3 check logs (docs/checks/<module id>.md) in module order."""
    folder = path.parent.parent / "docs" / "checks"
    if folder.is_symlink() or not folder.is_dir():
        return []
    logs = [f for f in folder.glob("*.md")
            if re.fullmatch(r"\d+\.\d+", f.stem) and f.is_file() and not f.is_symlink()]
    return sorted(logs, key=lambda f: tuple(map(int, f.stem.split("."))))


def _module_log(path, module):
    """The check log of one module, created on first use."""
    workflow = path.parent.parent
    folder = workflow / "docs" / "checks"
    if folder.is_symlink() or workflow not in folder.resolve().parents:
        raise ValueError("overlord/docs/checks must be a regular folder inside the project.")
    folder.mkdir(exist_ok=True)
    log = folder / f"{module}.md"
    if log.is_symlink():
        raise ValueError(f"checks/{module}.md must be a regular file.")
    if not log.exists():
        log.write_text(f"# Checks for module {module}\n", encoding="utf-8")
    return log


def _checks(path, *, recent=False):
    """Every check record that has an id, oldest first within each module.

    test-results.md comes first (setup, Stages 4 and 5, and v0.2 Stage 3 records), then each
    per-module log. `recent` drops test-results.md records from before the current release.
    """
    text = _project_doc(path, "test-results.md").read_text(encoding="utf-8")
    if recent:
        text = re.split(RELEASE_MARK, text, flags=re.M)[-1]
    checks = []
    for source in [text] + [log.read_text(encoding="utf-8") for log in _module_logs(path)]:
        for raw in re.findall(CHECK_EVIDENCE, source, re.M):
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and entry.get("id"):
                checks.append(entry)
    return checks


def _check_limits(path):
    """(default, maximum) check timeout in seconds, from overlord/_config/checks.json when present."""
    config = path.parent.parent / "_config" / "checks.json"
    default, maximum = CHECK_TIMEOUT, CHECK_TIMEOUT_MAX
    if config.is_file():
        try:
            data = json.loads(config.read_text(encoding="utf-8"))
            default = data.get("default_timeout_seconds", default)
            maximum = data.get("max_timeout_seconds", maximum)
        except (AttributeError, json.JSONDecodeError):
            raise ValueError(f"{CHECK_CONFIG} must be a JSON object.") from None
        if not (type(default) is int and type(maximum) is int and 1 <= default <= maximum <= CHECK_TIMEOUT_CEILING):
            raise ValueError(f"In {CHECK_CONFIG} use whole seconds with 1 <= default_timeout_seconds "
                             f"<= max_timeout_seconds <= {CHECK_TIMEOUT_CEILING}.")
    return default, maximum


def _session(text):
    start, end = _section(text, "## Resume Cursor")
    return _read_field(text[start:end], "Session type")


def _phase(step):
    # Testing (4.1/4.2) and validation (4.3) each need their own check evidence.
    return step if step == "4.3" else step.split(".")[0]


def _scope(path):
    text = _project_doc(path, "scope-and-acceptance.md").read_text(encoding="utf-8")
    selected = text.partition("## In Scope")[2].partition("## Deferred")[0].strip()
    if not selected or not re.search(r"^- [A-Z]+-\d+:", selected, re.M):
        raise ValueError("Approve requirements and first-version scope before starting design.")
    return selected


def _stack_defaults(path):
    return json.loads(path.with_name("stack-defaults.json").read_text(encoding="utf-8"))


def _propose_stack(path, needs):
    defaults = _stack_defaults(path)
    if any(need not in defaults for need in needs):
        raise ValueError("Choose stack_needs from " + ", ".join(defaults) + ".")
    return ", ".join(dict.fromkeys(
        technology for need, technologies in defaults.items() if need in needs
        for technology in technologies
    ))


def _design(path):
    return _project_doc(path, "design-record.md")


def _design_body(markdown):
    body = markdown.strip()
    title, _, rest = body.partition("\n")
    return rest.strip() if title.strip() == "# Design Record" else body


def _launch_conflict(markdown):
    """Reject direct launch commands that demonstrably disagree with the design."""
    labels = re.findall(r"(?im)^\s*(?:[-*]\s*)?\**(entry point|working directory|launch command)\**:\**[ \t]*`?([^`\n]+)", markdown)
    fields = {key.lower(): value.strip() for key, value in labels}
    if not fields.get("entry point") or not fields.get("launch command"):
        return None
    entry = PurePosixPath(fields["entry point"])
    cwd = PurePosixPath(fields.get("working directory", "."))
    try:
        args = shlex.split(fields["launch command"])
    except ValueError:
        return "Use balanced quotes in the launch command."
    if len(args) < 2:
        return None
    if args[0] == "cd" and cwd != PurePosixPath(".") and PurePosixPath(args[1]) == cwd:
        return "The command already runs in the working directory. Remove the repeated cd and name the actual launcher."
    runner = PurePosixPath(args[0]).name
    direct = {"python": ".py", "python3": ".py", "ruby": ".rb", "php": ".php", "bash": ".sh", "sh": ".sh"}
    expected = None
    if runner in direct and args[1].endswith(direct[runner]):
        expected = cwd / args[1]
    elif args[:3] in (["python", "-m", "uvicorn"], ["python3", "-m", "uvicorn"]) or runner == "uvicorn":
        target = args[1] if runner == "uvicorn" else (args[3] if len(args) > 3 else "")
        if re.fullmatch(r"[\w.]+:\w+", target) and "--app-dir" not in args:
            module = target.partition(":")[0].replace(".", "/")
            if entry != cwd / module / "__init__.py":
                expected = cwd / (module + ".py")
    if expected and entry != expected and ".." not in expected.parts and not expected.is_absolute():
        if expected.relative_to(cwd) == entry:
            return f"The command already names {entry} relative to the workspace. Set Working directory: `.` and keep the same command."
        return f"The command launches {expected} from {cwd}, but Entry point names {entry}. Use one matching path and command."
    return None


def _design_parts(markdown):
    body = _design_body(markdown)
    first, _, rest = body.partition("\n")
    if first.startswith(STACK_PREFIX):
        return rest.strip(), first.removeprefix(STACK_PREFIX).strip()
    return body, ""


def _design_text(body, proposed):
    parts = ["# Design Record"]
    if proposed:
        parts.append(STACK_PREFIX + proposed)
    if body:
        parts.append(body)
    return "\n\n".join(parts) + "\n"


def _project_fields(text):
    start, end = _section(text, "### Project Info")
    return {field: _read_field(text[start:end], label) for field, label in BRIEF_FIELDS.items()}


def _requires_checks(text):
    return CHECK_GATE in text.splitlines() and _session(text) in CHECKED_SESSIONS


def _pending(text, path, *, include_context=False):
    result = _read_cursor(text, path)
    step = result["step"]
    if result["next_action"]:
        result["next_action"] = result["next_action"].replace("overlord_work check", "overlord_check")
    if step == DESIGN_REVIEW_STEP and result["next_action"] == DESIGN_REVIEW:
        result["design_file"] = "overlord/docs/design-record.md"
        if include_context:
            body, stack = _design_parts(_design(path).read_text(encoding="utf-8"))
            if REVIEW_STAMP.search(body):
                result["ui_plan_file"] = f"overlord/docs/{PLAN}"
            if stack and not _project_fields(text)["stack"]:
                result["proposed_stack"] = stack
    elif step and re.fullmatch(r"2\.[1-6]", step) and result["status"] == "Active":
        result["next_action"] = DESIGN_READ
        if include_context:
            result["project"] = _project_fields(text)
            if not result["project"]["stack"]:
                _, proposed = _design_parts(_design(path).read_text(encoding="utf-8"))
                if proposed:
                    result["proposed_stack"] = proposed
                else:
                    result["stack_defaults"] = _stack_defaults(path)
                    result["next_action"] = PROPOSE_STACK
            result["confirmed_scope"] = _scope(path)
    elif step == SETUP_STEP and result["status"] == "Active":
        stack = _project_fields(text)["stack"]
        if stack:
            result["confirmed_stack"] = stack
        if include_context and _requires_checks(text):
            result["project_brief"] = _project_fields(text)
            result["design_record"] = _design_parts(_design(path).read_text(encoding="utf-8"))[0]
            scope_text = _project_doc(path, "scope-and-acceptance.md").read_text(encoding="utf-8")
            accepted = scope_text.partition("## In Scope")[2].partition("## Deferred")[0]
            result["accepted_criteria"] = re.findall(r"^- ([A-Z]+-\d+: [^\n]+)", accepted, re.M)
    if step and step.startswith("3.") and result["status"] == "Active":
        # Inside Stage 3 the roadmap, not the saved cursor, says which loop step applies.
        rm = _roadmap(path)[1]
        step, item, action = roadmap.position(rm, _checks(path))
        result.update(step=step, step_file=f"overlord/{STEPS[step][0]}/skills.md",
                      next_action=action, item=item, version=rm.version)
        if include_context:
            # The current module in full and one line per other module: enough to work from.
            result["roadmap_slice"] = rm.slice(".".join((item or "").split(".")[:2]))
    if step and (step == SETUP_STEP or step[0] in "345") and result["status"] == "Active":
        if _requires_checks(text):
            result["verification_required"] = True
        if include_context:
            if step == "4.3" and _requires_checks(text):
                try:
                    result["accepted_scope"] = _scope(path)
                except (FileNotFoundError, ValueError):
                    result["scope_file"] = "overlord/docs/scope-and-acceptance.md"
            latest = _latest_check(path, step)
            if latest:
                result["latest_check"] = {
                    "check_id": latest["id"], "command": latest["command"],
                    "cwd": latest["cwd"], "exit_code": latest["exit_code"],
                    "kind": latest["kind"], "passed": latest["passed"],
                    "files": list(latest["files"]), "timeout_seconds": latest.get("timeout_seconds", CHECK_TIMEOUT),
                }
                if not latest["passed"]:
                    result["latest_check"]["output"] = latest.get("output_tail", "")
                    if step[0] != "3":  # a red check is expected in the loop; position() already says what's next
                        result["next_action"] = "Fix the latest failure, then rerun latest_check with overlord_check."
            elif step[0] in "45":
                prior = _latest_check(path, {"4": "3", "4.3": "4.1", "5": "4.3"}[_phase(step)])
                if prior and prior["passed"] and prior["kind"] == "behavior":
                    result["suggested_check"] = {
                        "command": prior["command"], "cwd": prior["cwd"], "kind": prior["kind"],
                        "files": list(prior["files"]), "timeout_seconds": prior.get("timeout_seconds", CHECK_TIMEOUT),
                    }
    result.pop("question", None)
    return assignments.attach(result, path)


def _files(path, values):
    root = path.parent.parent.parent
    resolved = []
    for value in values:
        relative = PurePosixPath(value)
        if (
            not relative.parts or relative.is_absolute() or ".." in relative.parts or "\\" in value
            or relative.parts[0] in {"overlord", ".git", ".opencode", ".agents", ".claude"}
        ):
            raise ValueError("List existing workspace-relative deliverable files.")
        candidate = (root / relative).resolve()
        if not candidate.is_file() or not candidate.is_relative_to(root):
            raise ValueError(f"Deliverable file is missing or outside the workspace: {value}")
        resolved.append(relative.as_posix())
    return list(dict.fromkeys(resolved))


def _record(text, note):
    # A retry after a record write should not duplicate the same evidence.
    trimmed = text.rstrip()
    return text if trimmed.endswith("\n\n" + note) else trimmed + "\n\n" + note + "\n"


def _hash_files(root, files, normalize=True):
    """SHA-256 per file. Text hashes with CRLF read as LF, so one commit hashes alike on every platform."""
    hashes = {}
    for relative in files:
        data = (root / relative).read_bytes()
        if normalize and b"\0" not in data[:8192]:
            data = data.replace(b"\r\n", b"\n")
        hashes[relative] = hashlib.sha256(data).hexdigest()
    return hashes


def _unchanged(path, check):
    """Whether the files a check recorded still hash the same (v0.2 records hashed raw bytes)."""
    hashes = (check or {}).get("files") or {}
    root = path.parent.parent.parent
    return _hash_files(root, _files(path, hashes), normalize=check.get("hash") == "lf") == hashes if hashes else True


def _platform():
    """The system a check ran on, as roadmap `platforms:` names it."""
    return sys.platform


def _executable(command, *, windows=os.name == "nt", which=shutil.which):
    """On Windows a bare python3 can resolve to the Store stub: run this interpreter instead."""
    if windows and re.fullmatch(r"python(?:3(?:\.\d+)?)?(?:\.exe)?", command[0], re.I):
        found = which(command[0])
        if not found or "windowsapps" in str(found).lower():
            return [sys.executable, *command[1:]]
    return command


def _manifest(name, root, directory, tracked):
    """Whether a tracked manifest sits in the check directory or a parent inside the workspace."""
    for folder in (directory, *directory.parents):
        if (folder / name).resolve() in tracked:
            return True
        if folder == root:
            break
    return False


def _check_directory(root, cwd):
    relative = PurePosixPath(cwd)
    if relative.is_absolute() or ".." in relative.parts or "\\" in cwd:
        raise ValueError("Use a workspace-relative check cwd.")
    directory = (root / relative).resolve()
    if not directory.is_relative_to(root) or not directory.is_dir():
        raise ValueError("The check cwd must be an existing workspace directory.")
    return directory


def _pytest_targets(args, root, directory, tracked):
    # Accept selectors and ordinary run options. Collection, help and version
    # commands can exit zero without running a single test.
    targets = []
    options = True
    args = iter(args)
    for arg in args:
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-"):
            if arg in {"-k", "-m", "--maxfail", "--tb"}:
                if not next(args, ""):
                    return False
            elif not (
                re.fullmatch(r"-[qvxs]+|-r[a-zA-Z]+", arg)
                or arg in {"--disable-warnings", "--no-header", "--no-summary", "--showlocals"}
                or re.fullmatch(r"--(?:maxfail=\d+|tb=(?:auto|long|short|line|native|no))", arg)
            ):
                return False
        else:
            targets.append(arg)

    discoverable = {p for p in tracked if p.match("test_*.py") or p.match("*_test.py")}
    for target in targets or ["."]:
        file, node, _ = target.partition("::")
        if not file:
            return False
        path = (directory / file).resolve()
        if not path.is_relative_to(root):
            return False
        if path.is_dir():
            if node or not any(p.is_relative_to(path) for p in discoverable):
                return False
        elif path.suffix != ".py" or path not in tracked:
            return False
    return True


def _check_target(command, root, directory, files):
    executable, *args = command
    runner = Path(executable).name
    tracked = {(root / file).resolve() for file in files}

    if ("/" in executable or "\\" in executable) and (directory / executable).resolve() in tracked:
        return
    if runner in {"npm", "pnpm", "yarn", "bun"} and (directory / "package.json").resolve() in tracked:
        manifest = json.loads((directory / "package.json").read_text(encoding="utf-8"))
        script = args[1] if len(args) > 1 and args[0] == "run" else "test" if args[:1] == ["test"] else ""
        if script in manifest.get("scripts", {}):
            return
    if runner in {"cargo", "cargo.exe"}:
        cargo = args[1:] if args[:1] and args[0].startswith("+") else args
        if ((cargo[:1] in (["test"], ["bench"], ["run"]) or cargo[:2] == ["nextest", "run"])
                and _manifest("Cargo.toml", root, directory, tracked)):
            return
        raise ValueError("Run cargo test, bench, run or nextest run and include the crate's or "
                         "workspace's Cargo.toml in files.")
    if runner == "go" and args[:1] == ["test"] and (directory / "go.mod").resolve() in tracked:
        return
    python = re.fullmatch(r"python(?:3(?:\.\d+)?)?", runner)
    if runner == "pytest" or (python and args[:2] == ["-m", "pytest"]):
        if executable != runner:
            installed = shutil.which(runner)
            if not installed or (directory / executable).resolve() != Path(installed).resolve():
                raise ValueError("Activate the test environment and use its pytest or Python runner.")
        if _pytest_targets(args if runner == "pytest" else args[2:], root, directory, tracked):
            return
        raise ValueError("Run pytest on tracked test files or a directory containing them. Use ordinary test-run options.")

    if runner == "node" and args[:1] == ["--test"]:
        args = args[1:]
    if python and args[:2] == ["-m", "unittest"]:
        args = args[2:]
    if not (args and args[0] and not args[0].startswith("-")):
        raise ValueError("Run an existing workspace check script and include its path in files.")
    if (runner in {"node", "bun", "ruby", "perl", "php", "sh", "bash"} or python) and (directory / args[0]).resolve() in tracked:
        return
    raise ValueError("Run an existing workspace check script and include its path in files.")


def _run_check(text, path, saved, command, cwd, files, kind, timeout_seconds=None, item=None):
    step = saved["step"]
    module = None
    if not step or not (step == SETUP_STEP or step[0] in "345"):
        raise ValueError("Run checks during project setup (2.7) or Stages 3 to 5.")
    if kind not in {"startup", "behavior"} or not command or not all(command):
        raise ValueError("Give command as argv and kind as startup or behavior.")
    if item and step[0] != "3":
        raise ValueError("Pass --id only during the development loop (Stage 3).")
    if step[0] == "3":
        rm = _roadmap(path)[1]
        module = _current_module(rm, _checks(path))
        if not item or item not in rm.items or not _in_module(item, module):
            raise ValueError(f"Pass --id with a roadmap item of module {module}.")
        if kind != "behavior":
            raise ValueError("Use kind behavior for development loop checks.")
    default, maximum = _check_limits(path)
    if timeout_seconds is None:
        timeout_seconds = default
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= maximum:
        raise ValueError(f"Choose a check timeout between 1 and {maximum} seconds. For a longer check, "
                         f"raise max_timeout_seconds in {CHECK_CONFIG}.")
    if not files:
        raise ValueError("List the check script and checked source files.")
    root = path.parent.parent.parent
    directory = _check_directory(root, cwd)
    _check_target(command, root, directory, files)
    before = _hash_files(root, files)
    exit_code = None
    detail = error = ""
    with tempfile.TemporaryFile() as output:
        try:
            process = subprocess.run(
                _executable(command), cwd=directory, timeout=timeout_seconds,
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            )
            exit_code = process.returncode
        except subprocess.TimeoutExpired:
            detail, error = f"Check timed out after {timeout_seconds} seconds.", "timeout"
        except OSError as failure:
            detail, error = str(failure), "oserror"
        size = output.tell()
        output.seek(0)
        if size <= 3500:
            captured = output.read()
        else:
            head = output.read(2200)
            output.seek(-1300, 2)
            captured = head + b"\n... output omitted ...\n" + output.read()
        tail = captured.decode("utf-8", errors="replace").strip()
    if before != _hash_files(root, files):
        detail, error = "Checked files changed during execution. Rerun with stable source and test files.", "changed"
    passed = exit_code == 0 and not detail
    output_text = "\n".join(filter(None, (detail, tail)))
    excerpt = "".join(char for char in output_text if char in "\n\t" or char.isprintable())
    if len(excerpt) > CHECK_EXCERPT_LENGTH:
        half = (CHECK_EXCERPT_LENGTH - 26) // 2
        excerpt = excerpt[:half] + "\n... output omitted ...\n" + excerpt[-half:]
    evidence = {
        "id": uuid4().hex[:12], "step": step, "kind": kind, "exit_code": exit_code,
        "passed": passed, "command": command, "cwd": directory.relative_to(root).as_posix(),
        "files": before, "output_tail": excerpt, "timeout_seconds": timeout_seconds,
        "item": item, "error": error or None, "platform": _platform(), "hash": "lf",
    }
    # Stage 3 evidence lives with its module so no single log grows with the whole project.
    test_doc = _module_log(path, module) if module else _project_doc(path, "test-results.md")
    formatted = shlex.join(command)
    status = "Passed" if passed else "Failed"
    metadata = json.dumps(evidence, separators=(",", ":")).replace("--", r"\u002d\u002d")
    note = (
        f"- **{status}** · {kind} · {evidence['id']} · exit {exit_code} · "
        f"cwd `{evidence['cwd']}` · `{formatted}`\n"
        f"<!-- overlord-check {metadata} -->"
    )
    if not passed and excerpt:
        # Indentation keeps tool output literal and outside the evidence marker format.
        note += "\n\n" + "\n".join(f"    {line}" for line in excerpt.splitlines())
    _atomic_write(test_doc, _record(test_doc.read_text(encoding="utf-8"), note))
    if passed and kind == "startup" and step == SETUP_STEP:
        # The project is set up: version 0.0.0.0, and the roadmap picks the first loop step.
        doc, rm = _roadmap(path)
        if (roadmap._vt(rm.version) or (0,))[0] == 0:  # a later release keeps its version
            rm.version = "0.0.0.0"
        loop_step, _, action = roadmap.position(rm, _checks(path))
        _atomic_write(doc, rm.render())
        text = _complete_substeps(_complete_step(text, 2), *(f"2.{i}" for i in range(1, 8)))
        updated = _move(text, loop_step, f"Startup check {evidence['id']} passed; project set up.", action)
        _atomic_write(path, updated)
        return {**_pending(updated, path, include_context=True), "check_id": evidence["id"], "passed": True,
                "exit_code": exit_code, "cwd": evidence["cwd"], "command": command, "output": output_text}
    if step[0] == "3":
        # Move the whole cursor so resume and step guidance follow the roadmap, not just Next action.
        loop_step, _, next_action = roadmap.position(_roadmap(path)[1], _checks(path))
        updated = _move(text, loop_step, f"Check {evidence['id']} {status.lower()} for {item}.", next_action)
        saved = _pending(updated, path)
    else:
        if passed and kind == "startup" and step[0] == "4":
            next_action = "Run a behavior check before completing this phase."
        elif passed:
            next_action = f"Use check_id {evidence['id']} in the checkpoint for the current work."
        else:
            next_action = "Read the first failure and its enclosing block. Repair the complete block, then rerun this check."
        updated = _edit_section(text, "## Resume Cursor", _field_changes({"Next action": next_action}))
    _atomic_write(path, updated)
    return {
        **saved, "check_id": evidence["id"], "passed": passed, "exit_code": exit_code,
        "cwd": evidence["cwd"], "command": command, "output": output_text,
        "next_action": next_action,
    }


def _latest_check(path, step, *, exact=False):
    for entry in reversed(_checks(path, recent=True)):
        check_step = entry.get("step")
        if exact and check_step != step:
            continue
        fields = {"id", "command", "cwd", "exit_code", "kind", "passed", "files"}
        if isinstance(check_step, str) and _phase(check_step) == _phase(step) and fields <= entry.keys():
            return entry
    return None


def _verified_check(path, check_id, step, covered_files, *, behavior, passed=True):
    if not check_id:
        raise ValueError("Run overlord_check and pass its check_id to this checkpoint.")
    evidence = _latest_check(path, step)
    if evidence and evidence["id"] != check_id:
        evidence = None
    if not evidence or evidence.get("passed") is not passed:
        needed = "passing" if passed else "failed"
        raise ValueError(f"Use the latest {needed} check_id from overlord_check in this phase.")
    if behavior and evidence["kind"] != "behavior":
        raise ValueError("Run a behavior check on the working project. A startup check is insufficient here.")
    hashes = evidence["files"]
    if any(relative not in hashes for relative in covered_files):
        raise ValueError("Include the checkpoint's changed files in the check's files.")
    if not _unchanged(path, evidence):
        raise ValueError("Checked files changed. Rerun the check before checkpointing.")
    return evidence


def _handoff_details(path, note, evidence):
    command = shlex.join(evidence["command"])
    note += f"\n\nVerified from `{evidence['cwd']}` with `{command}`."
    setup = _latest_check(path, SETUP_STEP, exact=True)
    if not (setup and setup["kind"] == "startup" and setup["passed"] is True
            and setup["exit_code"] == 0 and isinstance(setup["files"], dict)):
        return note
    root = path.parent.parent.parent
    for name in setup["files"]:
        doc = PurePosixPath(name)
        if doc.suffix.lower() not in {".md", ".markdown", ".rst", ".txt"}:
            continue
        if not re.search(r"(?:^|[ _-])(?:run|launch|setup|start|quickstart|getting[ _-]started)(?:[ _-]|$)", doc.stem, re.I):
            continue
        try:
            relative, = _files(path, [name])
            if (root / relative).resolve() != root / relative:
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        target = "../../" + relative
        if not re.search(r"\]\(<?" + re.escape(target) + r"(?=[>#)\s])", unquote(note)):
            note += f" [Launch instructions]({quote(target)})"
        break
    return note


def _reviewed_criteria(path, markdown, check_id):
    scope = _project_doc(path, "scope-and-acceptance.md").read_text(encoding="utf-8")
    accepted = scope.partition("## In Scope")[2].partition("## Deferred")[0]
    rows = re.findall(r"^- ([A-Z]+-\d+):[ \t]*(.+)$", accepted, re.M)
    review = _project_doc(path, "validation-results.md").read_text(encoding="utf-8")
    evidence = markdown + ("\n" + review if check_id and check_id in review else "")
    cited = set(re.findall(r"\b[A-Z]+-\d+\b", evidence))
    missing = [f"{identifier}: {criterion}" for identifier, criterion in rows if identifier not in cited]
    if missing:
        raise ValueError("Give the observed result for each accepted criterion. Still missing:\n" + "\n".join(missing))


def _checkpoint(text, path, phase, markdown, files, outcome):
    number, next_step, filename, substeps, completes = PHASES[phase]
    records = []
    if phase != "handoff" and outcome not in {"passed", "failed"}:
        raise ValueError("Give the real check outcome as passed or failed.")
    if outcome == "failed":
        next_step = FAILED_STEP[phase]
        message = f"{phase.capitalize()} needs fixes; details recorded."
    else:
        text = _complete_substeps(_complete_step(text, number) if completes else text, *substeps)
        message = f"{phase.capitalize()} recorded."
        if phase == "handoff":
            doc, rm = _roadmap(path)
            # From module IDs (first part = MASTER), not Version:, so a retried handoff can't bump twice.
            rm.version = f"{max((int(m.id.partition('.')[0]) for m in rm.modules()), default=0) + 1}.0.0.0"
            records.append((doc, rm.render()))

    if files:
        markdown += "\n\nFiles: " + ", ".join(files)
    doc = _project_doc(path, filename)
    heading = f"## {date.today()}" + (f" — {outcome.capitalize()}" if outcome else "")
    records.insert(0, (doc, _record(doc.read_text(encoding="utf-8"), heading + "\n\n" + markdown)))
    return _move(text, next_step, message), records


def _next_release(text, path):
    """Archive the finished release's scope and results, then reopen intake at requirements."""
    rm = _roadmap(path)[1]
    master = (roadmap._vt(rm.version) or (0,))[0]
    if master < 1:
        raise ValueError("Start the next release after the first handoff has passed.")
    archive = path.parent.parent / "docs" / "releases" / f"v{master}"
    if archive.is_symlink() or path.parent.parent not in archive.resolve().parents:
        raise ValueError("overlord/docs/releases must be a regular folder inside the project.")
    archive.mkdir(parents=True, exist_ok=True)
    records = []
    for name, template in RELEASE_DOCS.items():
        doc = _project_doc(path, name)
        saved = archive / name
        if not saved.exists():  # a retry keeps the first archive
            saved.write_bytes(doc.read_bytes())
        records.append((doc, template))
    results = _project_doc(path, "test-results.md")
    # Checks before this mark belong to the finished release and cannot back a new checkpoint.
    records.append((results, _record(results.read_text(encoding="utf-8"), f"<!-- overlord-release {master} -->")))
    start, end = _section(text, "### Step Checklist")
    text = text[:start] + re.sub(r"^([ \t]*- )\[[xX]\]", r"\1[ ]", text[start:end], flags=re.M) + text[end:]
    text = _complete_substeps(text, "1.1", "1.2")
    text = _edit_section(text, "## Resume Cursor", _field_changes({
        "Session type": NEXT_RELEASE,
        "Current step and substep": FIRST_REQUIREMENTS_STEP,
        "Step file": INTAKE_STEPS[FIRST_REQUIREMENTS_STEP][0],
        "Status": "Active",
        "Last confirmed decision": f"Release v{master} handed off; its scope is in overlord/docs/releases/v{master}/.",
        "Next action": HANDOFFS[FIRST_REQUIREMENTS_STEP],
    }))
    return text, records


def work(
    action, *, path=INFO_PATH, markdown="", stack_needs=(), phase=None, files=(),
    outcome=None, approved=False, command=(), cwd=".", kind=None, check_id=None,
    timeout_seconds=None, pin_evidence=False, item=None, signoff=False, reopen=False, verify=False,
):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("info.md must be a regular file.")
    path = path.resolve()
    with _lock(path):
        text = path.read_text(encoding="utf-8")
        saved = _pending(text, path, include_context=action == "resume")
        step = saved["step"]
        if action == "resume":
            return saved

        def refused(message):
            # The next action still points to the real cursor after a stale call.
            return {**saved, "error": message}

        if action == "roadmap":
            try:
                rm = _roadmap(path)[1]
                module = _current_module(rm, _checks(path)) if rm.modules() else ""
            except (OSError, ValueError) as error:
                return refused(str(error))
            return {**saved, "version": rm.version, "module": module, "roadmap_slice": rm.slice(module)}
        if action == "gate" and verify:  # read-only, so it also audits a finished project
            try:
                return {**saved, "problems": roadmap.verify(_roadmap(path)[1], _checks(path))}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "next_release":
            if saved["status"] != "Complete":
                return refused("Start the next release after handoff. This workflow is not complete.")
            try:
                updated, records = _next_release(text, path)
            except (OSError, ValueError) as error:
                return refused(str(error))
            for record in records:
                _atomic_write(*record)
            _atomic_write(path, updated)
            return _pending(updated, path)
        if saved["status"] != "Active":
            return refused("An active workflow is required.")
        if action == "check":
            try:
                return _run_check(text, path, saved, command, cwd, _files(path, files), kind, timeout_seconds, item)
            except (OSError, ValueError) as error:
                return refused(str(error))

        if action == "propose_stack":
            if not step or not re.fullmatch(r"2\.[1-6]", step) or saved.get("design_file"):
                return refused("Propose a stack during Design before saving it for review.")
            _scope(path)
            confirmed = _project_fields(text)["stack"]
            if confirmed:
                return {**saved, "confirmed_stack": confirmed}
            if not stack_needs:
                return refused(PROPOSE_STACK)
            try:
                proposed = _propose_stack(path, stack_needs)
            except ValueError as error:
                return refused(str(error))
            doc = _design(path)
            body, _ = _design_parts(doc.read_text(encoding="utf-8"))
            _atomic_write(doc, _design_text(body, proposed))
            return {**saved, "proposed_stack": proposed}

        if action == "save_design":
            if not step or not re.fullmatch(r"2\.[1-6]", step):
                return refused("Save design only during the design step.")
            _scope(path)
            doc = _design(path)
            body, _ = _design_parts(markdown)
            if not body:
                return refused("Pass the full design Markdown as markdown.")
            if conflict := _launch_conflict(body):
                return refused(conflict)
            proposed = ""
            if not _project_fields(text)["stack"]:
                if stack_needs:
                    try:
                        proposed = _propose_stack(path, stack_needs)
                    except ValueError as error:
                        return refused(str(error))
                else:
                    _, proposed = _design_parts(doc.read_text(encoding="utf-8"))
                if not proposed:
                    defaults = _stack_defaults(path)
                    return refused("Send stack_needs with the applicable keys: " + ", ".join(defaults) + ".")
            body = REVIEW_STAMP.sub("", body).strip()
            visual = visual_interface(body, proposed or _project_fields(text)["stack"])
            if visual:
                try:
                    stamp = review_digest(doc.parent)
                except (OSError, ValueError) as error:
                    return refused(str(error))
                if REVIEW_LINK not in body:
                    body += f"\n\n{REVIEW_LINK}"
                body += f"\n\n<!-- overlord:ui-review {stamp} -->"
            decision = "Visual design drafted for review." if visual else "Design drafted for review."
            updated = _move(text, DESIGN_REVIEW_STEP, decision)
            records = [(doc, _design_text(body, proposed))]
        elif action == "approve_design":
            if step != DESIGN_REVIEW_STEP or saved["next_action"] != DESIGN_REVIEW:
                return refused("Save the design before seeking approval.")
            if not approved:
                return refused("Wait for the user's explicit 'approve design' reply.")
            doc = _design(path)
            body, proposed = _design_parts(doc.read_text(encoding="utf-8"))
            if not body:
                return refused("The design record is empty. Save it for review.")
            if conflict := _launch_conflict(body):
                return refused(conflict)
            stamp = REVIEW_STAMP.search(body)
            start, end = _section(text, "## Resume Cursor")
            visual_draft = _read_field(text[start:end], "Last confirmed decision") == "Visual design drafted for review."
            if stamp or visual_draft:
                try:
                    current = review_digest(doc.parent)
                except (OSError, ValueError) as error:
                    return refused(str(error))
                if not stamp or stamp[1] != current or REVIEW_LINK not in body:
                    return refused("The UI/UX review files changed. Save the design again and ask for fresh approval.")
            _scope(path)
            try:
                rm = _roadmap(path)[1]
                if not rm.modules():
                    raise RoadmapError("The roadmap has no modules. Add at least one module before approval.")
                if _session(text) == NEXT_RELEASE:
                    master = (roadmap._vt(rm.version) or (0,))[0]
                    planned = [m.id for m in rm.modules() if "signoff" not in m.fields]
                    if not planned:
                        raise RoadmapError("Add this release's modules to the roadmap before approval.")
                    wrong = [m for m in planned if int(m.partition(".")[0]) != master]
                    if wrong:
                        raise RoadmapError(f"Modules of this release start with {master}. Renumber "
                                           f"{', '.join(wrong)} as {master}.N before approval.")
            except (OSError, ValueError) as error:
                return refused(str(error))
            if proposed and not _project_fields(text)["stack"]:
                text = _edit_section(text, "### Project Info", _field_changes({
                    "Tech Stack": proposed,
                }))
            if _session(text) in CHECKED_SESSIONS and CHECK_GATE not in text.splitlines():
                text = _record(text, CHECK_GATE)
            updated, records = _move(text, SETUP_STEP, "User approved the design and plan."), []
        elif action == "checkpoint":
            if phase not in PHASES:
                return refused("Choose testing, validation, or handoff.")
            if not step or step[0] != PHASES[phase][0] or (phase == "validation") != (step == "4.3"):
                return refused("Checkpoint the current phase before moving on.")
            if not markdown.strip():
                return refused("Pass the phase evidence as markdown.")
            try:
                covered = _files(path, files)
                evidence = None
                if pin_evidence or _requires_checks(text):
                    if phase == "handoff" and outcome not in {"passed", "failed"}:
                        raise ValueError("Give the handoff outcome as passed or failed.")
                    passed = outcome == "passed"
                    if passed or pin_evidence:
                        evidence = _verified_check(path, check_id, step, covered,
                                                   behavior=passed and phase != "handoff", passed=passed)
                if phase == "validation" and outcome == "passed" and _requires_checks(text):
                    _reviewed_criteria(path, markdown, check_id)
                note = markdown.strip().replace("<!-- overlord-check ", "&lt;!-- overlord-check ")
                if phase == "handoff" and outcome == "passed" and evidence:
                    note = _handoff_details(path, note, evidence)
                if check_id:
                    note += f"\n\nCheck: {check_id}"
                updated, records = _checkpoint(text, path, phase, note, covered, outcome)
            except (OSError, ValueError) as error:
                return refused(str(error))
        elif action == "gate":
            try:
                doc, rm = _roadmap(path)
                checks = _checks(path)
                if not step.startswith("3."):
                    return refused("Gate roadmap items during the development loop (Stage 3).")
                if not item:
                    return refused("Pass --id with a roadmap item.")
                module = _current_module(rm, checks)
                if item in rm.items and not _in_module(item, module):
                    return refused(f"{item} is outside the current module {module or '(all signed off)'}.")
                if signoff and item in rm.items:
                    bad = roadmap.verify(rm, checks, [rm.items[item]] + rm.descendants(item))
                    if bad:
                        return refused(f"{item} refused, {bad[0]}")
                    gates = [v for k, v in rm.items[item].fields.items() if roadmap.GATE_FIELD.match(k)]
                    if not all(_unchanged(path, c) for c in checks if c["id"] in gates):
                        return refused("Checked files changed. Rerun the module check before signoff.")
                green = roadmap.gate(rm, item, checks, today=str(date.today()),
                                     signoff=signoff, approved=approved, reopen=reopen)
                if green and not _unchanged(path, green):
                    return refused("Checked files changed. Rerun the check before gating.")
                next_step, _, next_action = roadmap.position(rm, checks)
                if next_step == "4.1":  # the last module was signed off
                    text, next_action = _complete_step(text, 3), None
                verb = "Signed off" if signoff else "Reopened" if reopen else "Gated"
                updated, records = _move(text, next_step, f"{verb} {item}.", next_action), [(doc, rm.render())]
            except (OSError, ValueError) as error:  # GateError and RoadmapError are ValueErrors
                return refused(str(error))
        else:
            return refused("Choose resume, roadmap, propose_stack, save_design, approve_design, check, "
                           "checkpoint, gate, or next_release.")

        # Record evidence before moving the cursor. Each update can be safely retried.
        for record in records:
            _atomic_write(*record)
        _atomic_write(path, updated)
        result = _pending(updated, path, include_context=action in {"save_design", "approve_design"})
        return {**result, "version": rm.version} if action == "gate" else result


def _markdown(args):
    """The design or checkpoint text from exactly one of --markdown, --markdown-file, --markdown-stdin."""
    if sum((bool(args.markdown), bool(args.markdown_file), args.markdown_stdin)) > 1:
        raise ValueError("Give the text once: --markdown, --markdown-file or --markdown-stdin.")
    if args.markdown_stdin:
        return sys.stdin.buffer.read().decode("utf-8")
    if args.markdown_file:
        source = INFO_PATH.resolve().parent.parent.parent / args.markdown_file
        if not source.is_file():
            raise ValueError(f"--markdown-file is not a file: {args.markdown_file}")
        return source.read_bytes().decode("utf-8")
    return args.markdown


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows consoles and pipes default to a legacy code page
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=(
        "resume", "roadmap", "propose_stack", "save_design", "approve_design", "check", "checkpoint", "gate",
        "next_release"))
    parser.add_argument("--markdown", default="")
    parser.add_argument("--markdown-file", help="Read the text from this file (workspace-relative or absolute). "
                        "Use it for anything longer than a few lines.")
    parser.add_argument("--markdown-stdin", action="store_true", help="Read the text from stdin as UTF-8.")
    parser.add_argument(
        "--stack-need", action="append", default=[],
        help="An applicable key from stack-defaults.json. Repeat for each need.",
    )
    parser.add_argument("--phase", choices=PHASES)
    parser.add_argument("--file", action="append", default=[])
    parser.add_argument("--outcome", choices=("passed", "failed"))
    parser.add_argument("--approved", action="store_true",
                        help="Only after the user's explicit approval: design, module signoff, or an evaluation decision.")
    parser.add_argument("--command", action="append", default=[], help="One check argv item. Repeat for each item.")
    parser.add_argument("--cwd", default=".", help="Workspace-relative check working directory.")
    parser.add_argument("--kind", choices=("startup", "behavior"))
    parser.add_argument("--timeout", type=int, help="Check runtime in seconds. Default and maximum come from "
                        f"{CHECK_CONFIG} (25 and 300 when absent).")
    parser.add_argument("--check-id")
    parser.add_argument("--pin-evidence", action="store_true", help="Require current check evidence matching the checkpoint outcome.")
    parser.add_argument("--id", help="Roadmap item ID for check and gate.")
    parser.add_argument("--signoff", action="store_true", help="With gate: sign off a gated module (needs --approved).")
    parser.add_argument("--reopen", action="store_true", help="With gate: reopen a gated module after feedback.")
    parser.add_argument("--verify", action="store_true", help="With gate: report ticked items whose evidence fails.")
    args = parser.parse_args()
    try:
        result = work(
            args.action, markdown=_markdown(args), stack_needs=args.stack_need, phase=args.phase,
            files=args.file, outcome=args.outcome, approved=args.approved,
            command=args.command, cwd=args.cwd, kind=args.kind, check_id=args.check_id,
            timeout_seconds=args.timeout, pin_evidence=args.pin_evidence,
            item=args.id, signoff=args.signoff, reopen=args.reopen, verify=args.verify,
        )
    except (OSError, ValueError) as error:
        result = {"status": "Blocked", "error": str(error)}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
