"""Advance or resume Overlord intake using the cursor in info.md."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile
import time

import assignments
from requirements_draft import parse_draft, render_draft


INFO_PATH = Path(__file__).with_name("info.md")
BRIEF_STEP = "1.2"
FIRST_REQUIREMENTS_STEP = "1.3"
NEXT_REQUIREMENTS_STEP = "1.4"
SCOPE_STEP = "1.5"
DESIGN_ENTRY_STEP = "2.1"
NEXT_RELEASE = "Next Release"  # session type set by `work.py next_release`
DRAFT_FILE = "overlord/docs/requirements-and-scope.md"
DRAFT_REVIEW_PROMPT = (
    "Review overlord/docs/requirements-and-scope.md. Edit it or tell me what to change, then say “approve requirements”."
)
APPROVAL_ANSWERS = {"approve", "approved", "approve requirements", "looks good", "yes"}
REQUIREMENTS_CLARIFICATION = (
    "What specific actions should people be able to take, such as creating, viewing, or sharing content?"
)
QUALITY_PROMPT = "Any special needs, like mobile support, accessibility, or privacy? Say “none” if there are none."
QUALITY_FOLLOWUP = "Features saved. " + QUALITY_PROMPT
SCOPE_PROMPT = "Should the first version include everything we listed, or should anything wait?"
ALL_SCOPE_ANSWERS = {"all", "all of them", "everything", "yes", "include everything"}
NO_QUALITY_ANSWERS = {"none", "no", "no constraints", "no specific constraints"}
STEPS = {
    "1.1": (
        "overlord/1_intake/1_determine_project_status/skills.md",
        "What are you trying to build today?",
    ),
    BRIEF_STEP: (
        "overlord/1_intake/2_project_brief/skills.md",
        "What should the project do?",
    ),
    "established": ("overlord/1_intake/established/skills.md", None),
    FIRST_REQUIREMENTS_STEP: (
        "overlord/1_intake/3_functional_requirements/skills.md",
        None,
    ),
    NEXT_REQUIREMENTS_STEP: (
        "overlord/1_intake/4_nonfunctional_requirements/skills.md",
        None,
    ),
    SCOPE_STEP: (
        "overlord/1_intake/5_confirm_scope/skills.md",
        None,
    ),
    DESIGN_ENTRY_STEP: (
        "overlord/2_architecture_and_planning/1_user_flows/skills.md",
        None,
    ),
}
HANDOFFS = {
    "established": "Open Established Project Intake.",
    FIRST_REQUIREMENTS_STEP: "What does it need to be able to do?",
    NEXT_REQUIREMENTS_STEP: QUALITY_PROMPT,
    SCOPE_STEP: SCOPE_PROMPT,
    DESIGN_ENTRY_STEP: "Map the first version’s main user flows from the confirmed scope.",
}
STATUS_ANSWERS = {
    "New": ("new", "new project", "a new project"),
    "Established": (
        "established", "established project", "an established project",
        "existing", "existing project", "an existing project",
    ),
}
BRIEF_FIELDS = {
    "name": "Project Name",
    "audience": "Audience",
    "purpose": "Project Purpose",
    "stack": "Tech Stack",
}


def _section(text, heading):
    matches = list(re.finditer(r"^" + re.escape(heading) + r"[ \t]*\r?$", text, re.M))
    if len(matches) != 1:
        raise ValueError(f"Expected one {heading.lstrip('# ')} heading in info.md.")
    start = matches[0].end()
    boundary = re.compile(r"^#{1,6}[ \t]", re.M).search(text, start)
    return start, boundary.start() if boundary else len(text)


def _read_field(section, label):
    pattern = r"^- " + re.escape(label) + r":[ \t]*([^\r\n]*)"
    values = re.findall(pattern, section, re.M)
    if len(values) != 1:
        raise ValueError(f"Expected one {label} field in info.md.")
    return values[0].strip()


def _edit_section(text, heading, changes):
    start, end = _section(text, heading)
    section = text[start:end]
    for pattern, replacement in changes:
        section, count = re.subn(pattern, lambda _: replacement, section, flags=re.M)
        if count != 1:
            raise ValueError(f"Unexpected layout under {heading.lstrip('# ')} in info.md.")
    return text[:start] + section + text[end:]


def _field_changes(values):
    return [
        (r"^- " + re.escape(label) + r":[^\r\n]*", f"- {label}: {value}".rstrip())
        for label, value in values.items()
    ]


def _set_checks(text, heading, choices, selected):
    return _edit_section(text, heading, [
        (r"^- \[[ xX]\] " + re.escape(choice) + r"[ \t]*(?=\r?$)",
         f"- [{'x' if choice == selected else ' '}] {choice}")
        for choice in choices
    ])


def _complete_step(text, step):
    return _edit_section(text, "### Step Checklist", [
        (rf"^- \[[ xX]\](?= \[(?:Step|Stage) {step}:)", "- [x]"),
    ])


def _complete_substeps(text, *steps):
    start, end = _section(text, "### Step Checklist")
    checklist = text[start:end]
    for step in steps:
        pattern = rf"^([ \t]*- )\[[ xX]\](?= \[{re.escape(step)}[: ])"
        checklist = re.sub(pattern, r"\1[x]", checklist, flags=re.M)
    return text[:start] + checklist + text[end:]


def _result(step, step_file, question, action, status):
    return {
        "step": step,
        "step_file": step_file,
        "question": question,
        "next_action": action,
        "status": status,
    }


def _intake_result(step, action=None):
    step_file, question = STEPS[step]
    action = action or question or HANDOFFS[step]
    result = _result(step, step_file, question, action, "Active")
    if step in (FIRST_REQUIREMENTS_STEP, NEXT_REQUIREMENTS_STEP, SCOPE_STEP):
        result["handoff_prompt"] = action
    if step == SCOPE_STEP and action == DRAFT_REVIEW_PROMPT:
        result["draft_file"] = DRAFT_FILE
    return result


def _read_cursor(text, info_path):
    start, end = _section(text, "## Resume Cursor")
    section = text[start:end]
    current = _read_field(section, "Current step and substep")
    step_file = _read_field(section, "Step file")
    status = _read_field(section, "Status")
    action = _read_field(section, "Next action")
    if not any((current, step_file, status, action)):
        return _intake_result("1.1")

    if status not in ("Active", "Blocked", "Complete"):
        raise ValueError("Invalid status in the Resume Cursor.")
    if status == "Complete" and not step_file:
        return _result(current or None, None, None, action or None, status)
    path = PurePosixPath(step_file)
    resume_file = "overlord/1_intake/established/resume/skills.md"
    if (
        path.parts[:1] != ("overlord",)
        or path.name != "skills.md"
        or path.as_posix() == resume_file
        or ".." in path.parts
        or "\\" in step_file
        or not current
        or (status != "Complete" and not action)
    ):
        raise ValueError("Invalid or incomplete step in the Resume Cursor.")

    step_file = path.as_posix()
    identifier = re.match(r"^(?:Step +)?(\d+(?:\.\d+)*)(?:\b|$)", current, re.I)
    step = identifier[1] if identifier else current.split(maxsplit=1)[0].rstrip(".:")
    if status != "Complete" and info_path.parent.name == "tooling" and info_path.parent.parent.name == "overlord":
        workflow = info_path.parent.parent
        target = (workflow.parent / step_file).resolve()
        if workflow not in target.parents or not target.is_file():
            raise ValueError("The saved step file is missing or outside the Overlord workflow.")

    if (
        status == "Active"
        and step in (FIRST_REQUIREMENTS_STEP, NEXT_REQUIREMENTS_STEP, SCOPE_STEP)
        and step_file == STEPS[step][0]
    ):
        prompt = action
        if step == SCOPE_STEP and prompt == DRAFT_REVIEW_PROMPT.replace("approve requirements", "approve"):
            prompt = DRAFT_REVIEW_PROMPT
        if (
            prompt == HANDOFFS[step]
            or (step == SCOPE_STEP and prompt == DRAFT_REVIEW_PROMPT)
            or (step == NEXT_REQUIREMENTS_STEP and prompt == QUALITY_FOLLOWUP)
        ):
            return _intake_result(step, prompt)

    question = None
    if step in STEPS:
        expected_file, pending = STEPS[step]
        if pending and step_file != expected_file:
            raise ValueError("Step file does not match the Resume Cursor.")
        elif status == "Active":
            question = pending
    return _result(step, step_file, question, action or None, status)


def _answer_label(answer, labels):
    normalized = answer.casefold().strip(" ,.?!;:")
    return next((label for label, aliases in labels.items() if normalized in aliases), None)


def _single_line(answer):
    # Keep user text on its field line and prevent inline HTML or Markdown links.
    line = " ".join(answer.replace("\x00", " ").split())
    return re.sub(r"([\\\[\]<>`])", r"\\\1", line)


def _lock_path(info_path):
    # A separate lock stays valid when info.md is atomically replaced.
    key = hashlib.sha256(os.fsencode(info_path)).hexdigest()
    return Path(tempfile.gettempdir()) / f"overlord-intake-{key}.lock"


def _running_path(info_path):
    """Says which check holds the lock. Only meaningful while the lock is taken."""
    return _lock_path(info_path).with_suffix(".running.json")


def _try_lock(handle):
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


@contextmanager
def _lock(info_path, *, wait=3, read=False):
    """Hold the project lock. With `read`, go on without it when someone else keeps it.

    Yields None while holding it, otherwise what the holder is running ({} when that is unknown).
    Files are replaced atomically, so reading without the lock sees whole files.
    """
    with _lock_path(info_path).open("a+b") as handle:
        deadline = time.monotonic() + (min(wait, 0.5) if read else wait)
        while not _try_lock(handle):
            if time.monotonic() < deadline:
                time.sleep(0.05)
                continue
            try:
                running = json.loads(_running_path(info_path).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                running = {}
            if not read:
                raise BlockingIOError(running_note(running) or "Another Overlord command is running in this project. "
                                                               "Retry in a moment.")
            yield running
            return
        _running_path(info_path).unlink(missing_ok=True)  # left behind by a check that was killed
        yield None


def running_note(running):
    if not running.get("command"):
        return ""
    item = f" for {running['item']}" if running.get("item") else ""
    return (f"A check is running{item} since {running.get('started', 'a moment ago')}: `{running['command']}`. "
            "Wait for it to finish, then retry.")


@contextmanager
def _announce(info_path, command, item):
    """Let other commands say what they are waiting for while a check runs."""
    note = _running_path(info_path)
    note.write_text(json.dumps({"command": command, "item": item, "started": time.strftime("%H:%M:%S")}),
                    encoding="utf-8")
    try:
        yield
    finally:
        note.unlink(missing_ok=True)


def _atomic_write(path, text):
    mode = stat.S_IMODE(path.stat().st_mode)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(text.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            temporary.chmod(mode)
            for attempt in range(60):
                try:
                    temporary.replace(path)
                    break
                except PermissionError:  # Windows refuses while another process reads the file
                    if os.name != "nt" or attempt == 59:
                        raise
                    time.sleep(0.05)
        finally:
            temporary.unlink(missing_ok=True)


def _project_doc(info_path, name):
    workflow = info_path.parent.parent
    if info_path.parent.name != "tooling" or workflow.name != "overlord":
        raise ValueError("Expected info.md inside overlord/tooling.")
    doc = workflow / "docs" / name
    if doc.is_symlink() or not doc.is_file() or workflow not in doc.resolve().parents:
        raise ValueError(f"{name} is missing or outside the project.")
    return doc


def _requirements_update(info_path, requirements, category="functional"):
    if not requirements:
        return None
    doc = _project_doc(info_path, f"{category}-requirements.md")

    text = doc.read_bytes().decode("utf-8")
    prefix = "FR" if category == "functional" else "NFR"
    ids = re.findall(rf"\b{prefix}-(\d+)\b", text, re.I)
    bodies = re.findall(
        rf"^[-*][ \t]+\*{{0,2}}{prefix}-\d+\*{{0,2}}[ \t]*[:—–-][ \t]*([^\r\n]*)",
        text, re.M | re.I,
    )
    recorded = {value.strip().casefold() for value in bodies}
    next_id = max(map(int, ids), default=0) + 1
    additions = []
    for requirement in requirements:
        key = requirement.casefold()
        if key not in recorded:
            additions.append(f"- {prefix}-{next_id}: {requirement}")
            recorded.add(key)
            next_id += 1
    if not additions:
        return None
    newline = "\r\n" if "\r\n" in text else "\n"
    separator = "" if text.endswith(newline) else newline
    if text and not ids and not text.endswith(newline + newline):
        separator += newline
    return doc, text + separator + newline.join(additions) + newline


def _recorded_requirements(text, prefix):
    pattern = rf"^[-*][ \t]+\*{{0,2}}({prefix}-\d+)\*{{0,2}}[ \t]*[:—–-][ \t]*(.+)$"
    requirements = {}
    for identifier, requirement in re.findall(pattern, text, re.M | re.I):
        identifier, requirement = identifier.upper(), requirement.strip()
        if requirement:
            if identifier in requirements and requirements[identifier] != requirement:
                raise ValueError(f"Conflicting text for {identifier}.")
            requirements[identifier] = requirement
    return requirements


def _scope_update(info_path, include_everything, selected_ids, requirements=None):
    if requirements is None:
        requirements = {}
        for category, prefix in (("functional", "FR"), ("nonfunctional", "NFR")):
            source = _project_doc(info_path, f"{category}-requirements.md").read_text(encoding="utf-8")
            requirements.update(_recorded_requirements(source, prefix))
    if not requirements:
        raise ValueError("Record at least one requirement before confirming scope.")

    selected = {item.strip().upper() for item in selected_ids}
    unknown = selected - requirements.keys()
    if unknown:
        raise ValueError("Unknown requirement IDs: " + ", ".join(sorted(unknown)))
    if include_everything:
        selected = requirements.keys()

    doc = _project_doc(info_path, "scope-and-acceptance.md")
    text = doc.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    start = "<!-- overlord-scope:start -->"
    end = "<!-- overlord-scope:end -->"
    lines = [start, "## In Scope", ""]
    for identifier, requirement in requirements.items():
        if identifier in selected:
            lines.extend((
                f"- {identifier}: {requirement}",
                f"  - Acceptance check: Verify this in the delivered project: {requirement}",
            ))
    lines.extend(("", "## Deferred", ""))
    lines.extend([f"- {identifier}: {value}" for identifier, value in requirements.items() if identifier not in selected] or ["None."])
    lines.extend(("", end))
    section = newline.join(lines)
    if start in text or end in text:
        if text.count(start) != 1 or text.count(end) != 1 or text.index(start) >= text.index(end):
            raise ValueError("The managed scope section is malformed.")
        updated = text[:text.index(start)] + section + text[text.index(end) + len(end):]
    else:
        missing_breaks = 2 if not text.endswith(newline) else int(not text.endswith(newline * 2))
        updated = text + newline * missing_breaks + section + newline
    return (doc, updated) if updated != text else None


def _id_floors(info_path):
    """Highest FR and NFR numbers already recorded, so a later release never reuses an ID."""
    floors = {}
    for category, prefix in (("functional", "FR"), ("nonfunctional", "NFR")):
        text = _project_doc(info_path, f"{category}-requirements.md").read_text(encoding="utf-8")
        floors[prefix] = max(map(int, re.findall(rf"\b{prefix}-(\d+)\b", text, re.I)), default=0)
    return floors


def _draft_update(info_path, *, requirements=None, constraints=None, in_scope=None,
                  append_requirements=False, append_constraints=False, include_all=False, source_brief=None,
                  floors=None):
    doc = _project_doc(info_path, "requirements-and-scope.md")
    current = doc.read_bytes().decode("utf-8")
    updated = render_draft(current, requirements=requirements, constraints=constraints, in_scope=in_scope,
                           append_requirements=append_requirements, append_constraints=append_constraints,
                           include_all=include_all, source_brief=source_brief, floors=floors)
    return (doc, updated) if updated != current else None


def _approved_requirement_update(info_path, category, prefix, items):
    doc = _project_doc(info_path, f"{category}-requirements.md")
    current = doc.read_bytes().decode("utf-8")
    existing = _recorded_requirements(current, prefix)
    additions = []
    for identifier, requirement in items.items():
        if identifier in existing:
            if existing[identifier] != requirement:
                raise ValueError(f"{identifier} already records different text. Use a new ID in the review file.")
        else:
            additions.append(f"- {identifier}: {requirement}")
    if not additions:
        return None
    newline = "\r\n" if "\r\n" in current else "\n"
    breaks = 0 if current.endswith(newline * 2) else 1 if current.endswith(newline) else 2
    return doc, current + newline * breaks + newline.join(additions) + newline


def _approved_draft_updates(info_path):
    doc = _project_doc(info_path, "requirements-and-scope.md")
    draft = parse_draft(doc.read_text(encoding="utf-8"))
    return (
        _approved_requirement_update(info_path, "functional", "FR", draft.functional),
        _approved_requirement_update(info_path, "nonfunctional", "NFR", draft.nonfunctional),
        _scope_update(info_path, False, draft.in_scope, {**draft.functional, **draft.nonfunctional}),
    )


def resume(info_path=INFO_PATH):
    """Read the current intake question or the saved workflow handoff."""
    path = Path(info_path).resolve()
    return assignments.attach(_read_cursor(path.read_bytes().decode("utf-8"), path), path)


def advance(
    answer, info_path=INFO_PATH, expected_step=None, requirements=(), *,
    name=None, audience=None, purpose=None, stack=None, constraints=(), skip_constraints=False,
    scope_all=False, in_scope=(), approve=False, replace_requirements=False, replace_constraints=False,
    source_brief=None,
):
    """Save one confirmed answer and return the next step."""
    path = Path(info_path)
    if path.is_symlink():
        raise ValueError("info.md must be a regular file before updating intake.")
    path = path.resolve()
    with _lock(path):
        text = path.read_bytes().decode("utf-8")
        pending = _read_cursor(text, path)
        step = pending["step"]
        collecting_requirements = step == FIRST_REQUIREMENTS_STEP and "handoff_prompt" in pending
        collecting_quality = step == NEXT_REQUIREMENTS_STEP and "handoff_prompt" in pending
        collecting_scope = step == SCOPE_STEP and "handoff_prompt" in pending
        reviewing_draft = "draft_file" in pending
        start, end = _section(text, "## Resume Cursor")
        later_release = _read_field(text[start:end], "Session type") == NEXT_RELEASE
        floors = _id_floors(path) if later_release else None
        answer = " ".join(answer.split())
        normalized_answer = answer.casefold().strip(" ,.?!;:")
        include_everything = scope_all or normalized_answer in ALL_SCOPE_ANSWERS
        confirmed = [value for value in map(_single_line, requirements or ()) if value]
        submitted_quality = [value for value in map(_single_line, constraints or ()) if value]
        quality = [value for value in submitted_quality if value.casefold().strip(" ,.?!;:") not in NO_QUALITY_ANSWERS]
        skip_quality = (
            skip_constraints or answer.casefold().strip(" ,.?!;:") in NO_QUALITY_ANSWERS
            or bool(submitted_quality and not quality)
        )
        # A client may still have the functional step selected after the quality question opened.
        late_functional = (
            collecting_quality and expected_step == FIRST_REQUIREMENTS_STEP
            and confirmed and not constraints and not skip_quality
        )
        # A client can label a quality answer with its intended destination.
        early_scope = collecting_quality and expected_step == SCOPE_STEP and (quality or skip_quality)
        early_design = (
            collecting_scope and not reviewing_draft and expected_step == DESIGN_ENTRY_STEP
            and (include_everything or in_scope)
        )
        if expected_step is not None and step != expected_step and not (late_functional or early_scope or early_design):
            return {**pending, "error": "The cursor moved. Use the saved step."}
        if (scope_all or in_scope) and not collecting_scope:
            return {**pending, "error": "Scope is confirmed at Step 1.5."}
        if pending["question"] is None and not (collecting_requirements or collecting_quality or collecting_scope):
            return {**pending, "error": "Intake is not awaiting an answer."}
        project_status = _answer_label(answer, STATUS_ANSWERS) if step == "1.1" else None
        profile = {}
        profile_values = {"name": name, "audience": audience, "purpose": purpose, "stack": stack}
        for key, value in profile_values.items():
            if value and (normalized := _single_line(value)):
                profile[BRIEF_FIELDS[key]] = normalized
        brief = step == BRIEF_STEP or (project_status == "New" and "Project Purpose" in profile)
        if (approve or replace_requirements or replace_constraints) and not reviewing_draft:
            return {**pending, "error": "The requirements draft is not awaiting review."}
        if (constraints or skip_constraints) and not (
            brief or collecting_requirements or collecting_quality or collecting_scope
        ):
            return {**pending, "error": "Quality constraints need an active project brief or requirements step."}
        if requirements and not (brief or collecting_requirements or collecting_quality or collecting_scope):
            return {**pending, "error": "Functional requirements need a project brief or an active requirements step."}
        if profile and not (brief or project_status == "New"):
            return {**pending, "error": "Project brief fields are only recorded for a new project."}

        fields = {}
        updates = []
        next_action = None
        if reviewing_draft:
            approved = approve or normalized_answer in APPROVAL_ANSWERS
            try:
                if approved:
                    if replace_requirements or replace_constraints or in_scope:
                        return {**pending, "error": "Save revisions and review them before approving."}
                    updates.extend(_approved_draft_updates(path))
                    text = _complete_substeps(
                        _complete_step(text, 1), FIRST_REQUIREMENTS_STEP, NEXT_REQUIREMENTS_STEP, SCOPE_STEP,
                    )
                    label = "Approved requirements and first-version scope."
                    next_step = DESIGN_ENTRY_STEP
                elif confirmed or quality or replace_requirements or replace_constraints or in_scope or include_everything:
                    updates.append(_draft_update(
                        path,
                        requirements=confirmed if confirmed or replace_requirements else None,
                        constraints=quality if quality or replace_constraints else None,
                        in_scope=in_scope or None,
                        append_requirements=not replace_requirements,
                        append_constraints=not replace_constraints, include_all=include_everything,
                        floors=floors,
                    ))
                    label = "Revised the requirements draft."
                    next_step, next_action = SCOPE_STEP, DRAFT_REVIEW_PROMPT
                else:
                    return pending
            except ValueError as error:
                return {**pending, "error": str(error)}
        elif collecting_scope:
            if not (include_everything or in_scope):
                if constraints or skip_constraints:
                    return {**pending, "error": "Choose all requirements or select the IDs for this release."}
                return pending
            try:
                updates.append(_scope_update(path, include_everything, in_scope or ()))
            except ValueError as error:
                return {**pending, "error": str(error)}
            text = _complete_substeps(_complete_step(text, 1), SCOPE_STEP)
            label = "Confirmed the first version’s scope."
            next_step = DESIGN_ENTRY_STEP
        elif collecting_quality:
            if not (confirmed or quality or skip_quality):
                return pending
            functional_update = _requirements_update(path, confirmed)
            updates.append(functional_update)
            if quality or skip_quality:
                updates.append(_requirements_update(path, quality, "nonfunctional"))
                text = _complete_substeps(text, NEXT_REQUIREMENTS_STEP)
                next_step = SCOPE_STEP
                label = "Recorded quality requirements." if quality else "No specific quality constraints."
            else:
                if functional_update is None and pending["next_action"] == QUALITY_FOLLOWUP:
                    return pending
                next_step, next_action = NEXT_REQUIREMENTS_STEP, QUALITY_FOLLOWUP
                label = "Recorded additional functional requirements."
        elif collecting_requirements:
            if not confirmed:
                return {
                    **pending,
                    "next_action": REQUIREMENTS_CLARIFICATION,
                    "handoff_prompt": REQUIREMENTS_CLARIFICATION,
                }
            updates.append(_draft_update(path, requirements=confirmed, constraints=quality, source_brief=source_brief,
                                         floors=floors))
            text = _complete_substeps(text, FIRST_REQUIREMENTS_STEP, NEXT_REQUIREMENTS_STEP)
            label = "Drafted requirements and scope for review."
            next_step, next_action = SCOPE_STEP, DRAFT_REVIEW_PROMPT
        elif step == "1.1":
            if project_status is None:
                return {**pending, "error": "Choose New or Established."}
            text = _set_checks(text, "### Project Status", STATUS_ANSWERS, project_status)
            fields["Session type"] = f"{project_status} Project"
            text = _complete_substeps(text, "1.1")
            label = project_status
            next_step = "established"
            if project_status == "New":
                text = _complete_substeps(text, "1.2")
                if profile and not brief:
                    text = _edit_section(text, "### Project Info", _field_changes(profile))
                next_step = BRIEF_STEP

        if brief:
            start, end = _section(text, "### Project Info")
            saved_purpose = _read_field(text[start:end], "Project Purpose")
            if not profile.get("Project Purpose") and not saved_purpose:
                description = _single_line(answer)
                if not description:
                    return {**pending, "error": "Describe what you are trying to build."}
                profile["Project Purpose"] = description

            text = _edit_section(text, "### Project Info", _field_changes(profile))
            text = _complete_substeps(text, BRIEF_STEP)
            label = "Recorded the project brief."
            next_step = FIRST_REQUIREMENTS_STEP
            if confirmed:
                updates.append(_draft_update(path, requirements=confirmed, constraints=quality, source_brief=source_brief))
                text = _complete_substeps(text, FIRST_REQUIREMENTS_STEP, NEXT_REQUIREMENTS_STEP)
                label = "Recorded the project brief and drafted requirements for review."
                next_step, next_action = SCOPE_STEP, DRAFT_REVIEW_PROMPT

        result = _intake_result(next_step, next_action)
        fields.update({
            "Current step and substep": result["step"],
            "Step file": result["step_file"],
            "Status": result["status"],
            "Last confirmed decision": label,
            "Next action": result["next_action"],
        })
        text = _edit_section(text, "## Resume Cursor", _field_changes(fields))
        # Recording precedes the cursor write so a retry can deduplicate completed writes.
        for update in updates:
            if update:
                _atomic_write(*update)
        _atomic_write(path, text)
        return result


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows consoles and pipes default to a legacy code page
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("resume")
    command = commands.add_parser("advance")
    command.add_argument("--step", help="Expected current step ID")
    command.add_argument("--requirement", action="append", help="A confirmed functional requirement")
    command.add_argument("--constraint", action="append", help="A confirmed quality constraint")
    command.add_argument("--skip-constraints", action="store_true", help="Confirm there are no specific constraints")
    command.add_argument("--scope-all", action="store_true", help="Include all requirements in the first version")
    command.add_argument("--in-scope", action="append", help="A requirement ID to include in the first version")
    command.add_argument("--approve", action="store_true", help="Approve the current requirements draft")
    command.add_argument("--replace-requirements", action="store_true", help="Replace the draft’s functional group")
    command.add_argument("--replace-constraints", action="store_true", help="Replace the draft’s quality group")
    for field, label in BRIEF_FIELDS.items():
        command.add_argument(f"--{field}", help=f"Project brief field: {label}")
    command.add_argument("--source-brief-stdin", action="store_true", help="Save the original brief from stdin in the draft")
    command.add_argument("--stdin", action="store_true", help="Read one answer from stdin")
    command.add_argument("answer", nargs="?")
    args = parser.parse_args()
    if args.command == "advance" and args.stdin == (args.answer is not None):
        parser.error("advance takes one answer or --stdin")
    if args.command == "advance" and args.stdin and args.source_brief_stdin:
        parser.error("stdin can supply the answer or the original brief, not both")
    try:
        if args.command == "resume":
            result = resume()
        else:
            answer = sys.stdin.read() if args.stdin else args.answer
            result = advance(
                answer, expected_step=args.step, requirements=args.requirement,
                source_brief=sys.stdin.read() if args.source_brief_stdin else None,
                constraints=args.constraint, skip_constraints=args.skip_constraints,
                scope_all=args.scope_all, in_scope=args.in_scope, approve=args.approve,
                replace_requirements=args.replace_requirements, replace_constraints=args.replace_constraints,
                **{field: getattr(args, field) for field in BRIEF_FIELDS},
            )
    except (OSError, ValueError) as error:
        result = _result(None, None, None, None, "Blocked")
        result["error"] = str(error)
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        return 1
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
