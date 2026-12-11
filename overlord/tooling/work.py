"""Save Overlord design and later workflow checkpoints in the project."""

import argparse
import hashlib
from datetime import date
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import tempfile
from urllib.parse import quote, unquote
from uuid import uuid4

from intake import (
    BRIEF_FIELDS, INFO_PATH, _atomic_write, _complete_step, _complete_substeps,
    _edit_section, _field_changes, _lock, _project_doc, _read_cursor, _read_field,
    _section, _single_line,
)
from ui_plan import PLAN, REVIEW_LINK, REVIEW_STAMP, review_digest, visual_interface


DESIGN_REVIEW_STEP = "4.7"
CHECK_GATE = "<!-- overlord:require-checks -->"
CHECK_EVIDENCE = r"^<!-- overlord-check (.+) -->$"
CHECK_TIMEOUT = 25
CHECK_EXCERPT_LENGTH = 1800
STACK_PREFIX = "**Proposed stack:** "
DESIGN_REVIEW = "Review overlord/docs/design-record.md. Request changes or reply 'approve design'."
DESIGN_READ = (
    "Use the chosen or proposed stack. Write the user flows, architecture, and build plan "
    "from confirmed scope. For a visual interface, finish the 4.6 plan and preview first. "
    "Then call overlord_work save_design."
)
PROPOSE_STACK = (
    "Select the relevant keys from stack_defaults. Call overlord_work with action "
    "propose_stack and stack_needs, then continue Design."
)
STEPS = {
    "4.7": ("4_design/7_implementation_plan", DESIGN_REVIEW),
    "5.1": (
        "5_implementation/1_set_up_project",
        "Build the launch entry point. Pass a bounded startup check with overlord_check, kind startup, to start 5.2.",
    ),
    "5.2": (
        "5_implementation/2_build_in_pieces",
        "Build the next complete flow. Run its behavior test with overlord_check, then checkpoint the slice with check_id.",
    ),
    "6.1": (
        "6_testing/1_run_checks",
        "Read Step 6. Run the full behavioral suite with overlord_check, then checkpoint testing with check_id.",
    ),
    "6.2": (
        "6_testing/2_fix_and_retest",
        "Fix the failure, rerun the same command with overlord_check, then checkpoint testing.",
    ),
    "7.1": (
        "7_validation/1_walk_through_scenarios",
        "Exercise the accepted user scenarios with overlord_check. Record each criterion and checkpoint validation with the current check_id.",
    ),
    "8.1": (
        "8_release_and_handoff/1_prepare_deliverable",
        "Verify the documented local run with overlord_check. Checkpoint handoff with its check_id, run instructions, and limits.",
    ),
}
PHASES = {
    "implementation": ("5", "6.1", None),
    "testing": ("6", "7.1", "test-results.md"),
    "validation": ("7", "8.1", "validation-results.md"),
    "handoff": ("8", None, "handoff.md"),
}


def _move(text, step, decision):
    location, action = STEPS[step] if step else (None, "Workflow complete.")
    return _edit_section(text, "## Resume Cursor", _field_changes({
        "Current step and substep": step or "8.3",
        "Step file": f"overlord/{location}/skills.md" if location else "",
        "Status": "Active" if step else "Complete",
        "Last confirmed decision": decision,
        "Next action": action,
    }))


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
    if CHECK_GATE not in text.splitlines():
        return False
    start, end = _section(text, "## Resume Cursor")
    return _read_field(text[start:end], "Session type") == "New Project"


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
    elif step and step.startswith("4.") and result["status"] == "Active":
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
    elif step and step.startswith("5.") and result["status"] == "Active":
        stack = _project_fields(text)["stack"]
        if stack:
            result["confirmed_stack"] = stack
        if include_context and _requires_checks(text):
            result["project_brief"] = _project_fields(text)
            result["design_record"] = _design_parts(_design(path).read_text(encoding="utf-8"))[0]
            scope_text = _project_doc(path, "scope-and-acceptance.md").read_text(encoding="utf-8")
            accepted = scope_text.partition("## In Scope")[2].partition("## Deferred")[0]
            result["accepted_criteria"] = re.findall(r"^- ([A-Z]+-\d+: [^\n]+)", accepted, re.M)
            log = text.partition("\n## Log\n")[2]
            result["completed_slices"] = re.findall(r"^\*\*[^\n]+? · Step 5 Implementation · (.+?)\*\*$", log, re.M)
    if step and step.split(".")[0] in {"5", "6", "7", "8"} and result["status"] == "Active":
        if _requires_checks(text):
            result["verification_required"] = True
        if include_context:
            if step.startswith("7.") and _requires_checks(text):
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
                    result["next_action"] = "Fix the latest failure, then rerun latest_check with overlord_check."
            elif step[0] in "678":
                prior = _latest_check(path, str(int(step[0]) - 1))
                if prior and prior["passed"] and prior["kind"] == "behavior":
                    result["suggested_check"] = {
                        "command": prior["command"], "cwd": prior["cwd"], "kind": prior["kind"],
                        "files": list(prior["files"]), "timeout_seconds": prior.get("timeout_seconds", CHECK_TIMEOUT),
                    }
    result.pop("question", None)
    return result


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


def _hash_files(root, files):
    hashes = {}
    for relative in files:
        with (root / relative).open("rb") as handle:
            digest = hashlib.sha256()
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
            hashes[relative] = digest.hexdigest()
    return hashes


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
    if runner == "cargo" and args[:1] == ["test"] and (directory / "Cargo.toml").resolve() in tracked:
        return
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


def _run_check(text, path, saved, command, cwd, files, kind, timeout_seconds=CHECK_TIMEOUT):
    step = saved["step"]
    if not step or step.split(".")[0] not in {"5", "6", "7", "8"}:
        raise ValueError("Run checks during Implementation, Testing, Validation, or Handoff.")
    if kind not in {"startup", "behavior"} or not command or not all(command):
        raise ValueError("Give command as argv and kind as startup or behavior.")
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 300:
        raise ValueError("Choose a check timeout between 1 and 300 seconds.")
    if not files:
        raise ValueError("List the check script and checked source files.")
    root = path.parent.parent.parent
    directory = _check_directory(root, cwd)
    _check_target(command, root, directory, files)
    before = _hash_files(root, files)
    exit_code = None
    detail = ""
    with tempfile.TemporaryFile() as output:
        try:
            process = subprocess.run(
                command, cwd=directory, timeout=timeout_seconds,
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            )
            exit_code = process.returncode
        except subprocess.TimeoutExpired:
            detail = f"Check timed out after {timeout_seconds} seconds."
        except OSError as error:
            detail = str(error)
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
        detail = "Checked files changed during execution. Rerun with stable source and test files."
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
    }
    test_doc = _project_doc(path, "test-results.md")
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
    if passed and kind == "startup" and step == "5.1" and _requires_checks(text):
        # This check already holds the setup paths, exit status, and hashes.
        note = f"Startup passed from `{evidence['cwd']}` with `{formatted}`.\n\nCheck: {evidence['id']}"
        updated, _ = _checkpoint(text, path, "implementation", note, files, None, slice_name="Setup", final=False)
        _atomic_write(path, updated)
        return {**_pending(updated, path, include_context=True), "check_id": evidence["id"], "passed": True,
                "exit_code": exit_code, "cwd": evidence["cwd"], "command": command, "output": output_text}
    if passed and kind == "startup" and step.startswith("5."):
        next_action = "Run a behavior check next, or checkpoint this setup slice with final:false."
    elif passed and kind == "startup" and step.split(".")[0] in {"6", "7"}:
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
    text = _project_doc(path, "test-results.md").read_text(encoding="utf-8")
    phase = step.split(".")[0]
    for raw in reversed(re.findall(CHECK_EVIDENCE, text, re.M)):
        try:
            entry = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        check_step = entry.get("step")
        if exact and check_step != step:
            continue
        fields = {"id", "command", "cwd", "exit_code", "kind", "passed", "files"}
        if isinstance(check_step, str) and check_step.split(".")[0] == phase and fields <= entry.keys():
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
    root = path.parent.parent.parent
    if _hash_files(root, _files(path, hashes)) != hashes:
        raise ValueError("Checked files changed. Rerun the check before checkpointing.")
    return evidence


def _handoff_details(path, note, evidence):
    command = shlex.join(evidence["command"])
    note += f"\n\nVerified from `{evidence['cwd']}` with `{command}`."
    setup = _latest_check(path, "5.1", exact=True)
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


def _checkpoint(text, path, phase, markdown, files, outcome, *, slice_name="", final=True):
    number, next_step, filename = PHASES[phase]
    if phase == "implementation" and not files:
        raise ValueError("List the project files built during implementation.")
    if phase == "implementation" and not final:
        if not slice_name.strip():
            raise ValueError("Give the implementation slice a short name.")
        text = _complete_substeps(text, "5.1")
        next_step = "5.2"
        message = "Implementation slice recorded."
    elif phase in {"testing", "validation"} and outcome not in {"passed", "failed"}:
        raise ValueError("Give the real check outcome as passed or failed.")
    elif phase in {"testing", "validation", "handoff"} and outcome == "failed":
        next_step = {"testing": "6.2", "validation": "7.1", "handoff": "8.1"}[phase]
        message = f"{phase.capitalize()} needs fixes; details recorded."
    else:
        completed = tuple(f"{number}.{index}" for index in range(1, 4))
        text = _complete_substeps(_complete_step(text, number), *completed)
        message = f"{phase.capitalize()} recorded."

    if files:
        markdown += "\n\nFiles: " + ", ".join(files)
    if filename:
        doc = _project_doc(path, filename)
        heading = f"## {date.today()}" + (f" — {outcome.capitalize()}" if outcome else "")
        record = (doc, _record(doc.read_text(encoding="utf-8"), heading + "\n\n" + markdown))
    else:
        # Quote model-authored notes so they cannot alter the cursor's headings.
        quoted = "\n".join(f"> {line}".rstrip() for line in markdown.splitlines())
        heading = "Step 5 Implementation"
        if slice_name.strip():
            heading += " · " + _single_line(slice_name)
        text = _record(text, f"**{date.today()} · {heading}**\n\n{quoted}")
        record = None
    return _move(text, next_step, message), record


def work(
    action, *, path=INFO_PATH, markdown="", stack_needs=(), phase=None, files=(),
    outcome=None, approved=False, command=(), cwd=".", kind=None, check_id=None,
    slice_name="", final=True, timeout_seconds=CHECK_TIMEOUT, pin_evidence=False,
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

        if saved["status"] != "Active":
            return refused("An active workflow is required.")
        if action == "check":
            try:
                return _run_check(text, path, saved, command, cwd, _files(path, files), kind, timeout_seconds)
            except (OSError, ValueError) as error:
                return refused(str(error))

        if action == "propose_stack":
            if not step or not re.fullmatch(r"4\.[1-7]", step) or saved.get("design_file"):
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
            if not step or not re.fullmatch(r"4\.[1-7]", step):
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
            record = doc, _design_text(body, proposed)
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
            if proposed and not _project_fields(text)["stack"]:
                text = _edit_section(text, "### Project Info", _field_changes({
                    "Tech Stack": proposed,
                }))
            text = _complete_substeps(_complete_step(text, 4), *(f"4.{i}" for i in range(1, 8)))
            start, end = _section(text, "## Resume Cursor")
            if _read_field(text[start:end], "Session type") == "New Project":
                text = _record(text, CHECK_GATE)
            updated, record = _move(text, "5.1", "User approved the design and plan."), None
        elif action == "checkpoint":
            if phase not in PHASES:
                return refused("Choose implementation, testing, validation, or handoff.")
            if not step or step.split(".")[0] != PHASES[phase][0]:
                return refused("Checkpoint the current phase before moving on.")
            if not markdown.strip():
                return refused("Pass the phase evidence as markdown.")
            try:
                covered = _files(path, files)
                evidence = None
                if pin_evidence or _requires_checks(text):
                    if phase == "handoff" and outcome not in {"passed", "failed"}:
                        raise ValueError("Give the handoff outcome as passed or failed.")
                    passed = phase == "implementation" or outcome == "passed"
                    if passed or pin_evidence:
                        needs_behavior = phase in {"testing", "validation"} or (phase == "implementation" and final)
                        evidence = _verified_check(path, check_id, step, covered, behavior=passed and needs_behavior, passed=passed)
                        if phase == "implementation" and not final and f"> Check: {check_id}" in text.splitlines():
                            return {**saved, "already_recorded": True}
                if phase == "validation" and outcome == "passed" and _requires_checks(text):
                    _reviewed_criteria(path, markdown, check_id)
                note = markdown.strip().replace("<!-- overlord-check ", "&lt;!-- overlord-check ")
                if phase == "handoff" and outcome == "passed" and evidence:
                    note = _handoff_details(path, note, evidence)
                if check_id:
                    note += f"\n\nCheck: {check_id}"
                updated, record = _checkpoint(
                    text, path, phase, note, covered, outcome, slice_name=slice_name, final=final,
                )
            except (OSError, ValueError) as error:
                return refused(str(error))
        else:
            return refused("Choose resume, propose_stack, save_design, approve_design, check, or checkpoint.")

        # Record evidence before moving the cursor. Each update can be safely retried.
        if record:
            _atomic_write(*record)
        _atomic_write(path, updated)
        return _pending(updated, path, include_context=action in {"save_design", "approve_design"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("resume", "propose_stack", "save_design", "approve_design", "check", "checkpoint"))
    parser.add_argument("--markdown", default="")
    parser.add_argument(
        "--stack-need", action="append", default=[],
        help="An applicable key from stack-defaults.json. Repeat for each need.",
    )
    parser.add_argument("--phase", choices=PHASES)
    parser.add_argument("--file", action="append", default=[])
    parser.add_argument("--outcome", choices=("passed", "failed"))
    parser.add_argument("--approved", action="store_true")
    parser.add_argument("--command", action="append", default=[], help="One check argv item. Repeat for each item.")
    parser.add_argument("--cwd", default=".", help="Workspace-relative check working directory.")
    parser.add_argument("--kind", choices=("startup", "behavior"))
    parser.add_argument("--timeout", type=int, default=CHECK_TIMEOUT, help="Check runtime in seconds, up to 300.")
    parser.add_argument("--check-id")
    parser.add_argument("--pin-evidence", action="store_true", help="Require current check evidence matching the checkpoint outcome.")
    parser.add_argument("--slice", default="")
    parser.add_argument("--partial", action="store_true", help="Checkpoint a slice and stay in Implementation.")
    args = parser.parse_args()
    try:
        result = work(
            args.action, markdown=args.markdown, stack_needs=args.stack_need, phase=args.phase,
            files=args.file, outcome=args.outcome, approved=args.approved,
            command=args.command, cwd=args.cwd, kind=args.kind, check_id=args.check_id,
            slice_name=args.slice, final=not args.partial, timeout_seconds=args.timeout, pin_evidence=args.pin_evidence,
        )
    except (OSError, ValueError) as error:
        result = {"status": "Blocked", "error": str(error)}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
