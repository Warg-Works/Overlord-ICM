"""Advance or resume Overlord intake using the cursor in info.md."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import time

sys.dont_write_bytecode = True  # no __pycache__ in the project

from apart import try_lock as _try_lock
import assignments
import decisions
import durable
import private
from project_files import begun, distrusted, left_out, of_home, span
import spec
from requirements_draft import parse_draft, render_draft


INFO_PATH = Path(__file__).with_name("info.md")
LOCAL = "overlord/.local"  # what matters only on this computer and for a while
MOVED = "OVERLORD-MOVED.md"  # in a folder where nobody goes on with the project, since it is in another one: see moving.py
ELSEWHERE = re.compile(r"\A# .+\n\n(.+)\n\n<!-- overlord:(moved|unfinished) (.+) -->\s*\Z")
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
SPEC_FILE = "docs/specification.md"
GONE = f"{SPEC_FILE} is missing, or the line {spec.MADE} near its top is. Bring {SPEC_FILE} back from git: it holds the requirements."
AGAIN = f"{GONE} Or make it again, with its requirements: work.py spec --level LEVEL."
ASK_LEVEL = (
    "Ask the user how thorough the specification should be (prototype, standard or technical) and whether they have a document already. "
    "Then run work.py spec --level LEVEL [--file THEIR_DOCUMENT], as step 1.2 says."
)
WRITE_SPEC = f"Interview the user and write every open section of part 1 in {SPEC_FILE}, then run work.py spec."
APPROVAL_ANSWERS = {"approve", "approved", "approve requirements", "looks good", "yes"}
REQUIREMENTS_CLARIFICATION = (
    "What specific actions should people be able to take, such as creating, viewing, or sharing content?"
)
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
    SCOPE_STEP: DRAFT_REVIEW_PROMPT,
    DESIGN_ENTRY_STEP: "Map the first version’s main user flows from the confirmed scope.",
}
STATUS_ANSWERS = {
    "New": ("new", "new project", "a new project"),
    "Established": (
        "established", "established project", "an established project",
        "existing", "existing project", "an existing project",
    ),
}
WORKED_ON = "Worked on"  # in info.md of projects that began with v0.17: how the user works on it, or blank until they said so
TEAM = {"alone": "Alone", "team": "In a team"}
ASK_TEAM = (
    "Ask this in the same call as your next question: “Do you work on this project alone or in a team?” Alone: Overlord's plan and records stay on this "
    "computer. In a team: they are committed with the project, so that everybody has the same plan. Then run work.py in_git --alone or --team."
)
SETUP_STEP = "2.7"
MAKE_GIT = ("add to .gitignore what is built, downloaded or secret, run `work.py first_commit`, which makes the repository and commits the project's files unless one holds a key, "
            "and tell the user in one line that every step can be undone now, on this computer only.")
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
    if step in (FIRST_REQUIREMENTS_STEP, SCOPE_STEP):
        result["handoff_prompt"] = action
    if step == SCOPE_STEP:
        result["draft_file"] = DRAFT_FILE
    return result


def team(text, info_path):
    """{"team": whether several people work on the project}, {"ask_team": the question} while nobody knows, or {} for a project from before v0.17.
    One whose commits hold Overlord from the start is not asked: that is what a team needs."""
    try:
        said = re.search(rf"^- {WORKED_ON}:[ \t]*(.*?)[ \t]*\r?$", text[slice(*_section(text, "### Project Info"))], re.M)
    except ValueError:
        said = None  # no such part, or two: whoever changes a field there says so
    if not said or not said[1] and _read_cursor(text, info_path)["step"] == "1.1":  # there the first question is what to build
        return {}
    return {"team": said[1] != TEAM["alone"]} if said[1] or not left_out(_root(info_path)) else {"ask_team": ASK_TEAM}


def no_place(root):
    """Why this folder can get no Git repository, or ""."""
    return ("Git is not installed" if not shutil.which("git") else
            "The project's folder is the home folder, and a Git repository would take in everything there" if Path.home().resolve().is_relative_to(root) else "")


def no_git(text, info_path, step=""):
    """{"no_git": what to do} for a project in no repository, in one without a commit, or in one that git refuses: a new one gets its own at the setup, one that was there
    before is asked about once. {} after a no, which stands in branches.json, and where another program keeps the versions."""
    root, step = _root(info_path), step or _read_cursor(text, info_path)["step"] or ""
    new = bool(re.search(r"^- \[[xX]\] New\b", text, re.M))
    if step in ("", "1.1"):
        return {}
    there = any((folder / ".git").is_file() or (folder / ".git/HEAD").exists() for folder in (root, *root.parents)) and not of_home(root)
    if there and (has := begun(root)) is not False or any((folder / kept).exists() for kept in (".hg", ".svn", ".jj") for folder in (root, *root.parents)):
        return {"no_git": why} if there and not has and (why := distrusted(root)) else {}
    if new and step < SETUP_STEP:
        return {}
    try:
        if json.loads((root / "overlord/_config/branches.json").read_text(encoding="utf-8")).get("git") is False:
            return {}
    except (OSError, ValueError, AttributeError):
        pass
    if why := no_place(root):
        return {"no_git": f"{why}. Tell the user in one line that nothing can be undone without a repository, and go on."} if step == SETUP_STEP else {}
    if there or new and step == SETUP_STEP:
        return {"no_git": f"This project's Git repository has no commit yet: {MAKE_GIT}" if there else f"This project has no Git repository of its own. As its setup says, {MAKE_GIT}"}
    return {"no_git":
            "This project has no Git repository of its own. Ask the user once, with your next question: “May I make a Git repository here? Then every step can be undone, and each module gets a "
            f"branch of its own.” Yes: {MAKE_GIT} No: write \"git\": false into overlord/_config/branches.json, and nobody asks again."}


def _root(info_path):
    return Path(info_path).resolve().parent.parent.parent


class Moved(ValueError):
    """The project is in another folder, `place`. The words are for whoever started here."""
    def __init__(self, words, place):
        super().__init__(words)
        self.place = place


def elsewhere(root):
    """(what OVERLORD-MOVED.md says, whether the project went away or this copy is not finished, the folder where the project is), or None."""
    try:
        found = ELSEWHERE.match((Path(root) / MOVED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found and (found[1], found[2], Path(found[3]))


def stay(info_path):
    """Refuse every command in a folder that the project left."""
    if found := elsewhere(_root(info_path)):
        raise Moved(found[0], found[2])


def failed(error):
    """What a command answers instead of its result."""
    status = "Moved" if isinstance(error, Moved) else "Running" if isinstance(error, BlockingIOError) else "Blocked"  # running: it only has to wait
    return {"status": status, "error": str(error), **({"moved_to": str(error.place)} if status == "Moved" else {})}


def _has_spec(text, info_path):
    """Whether the requirements belong into the specification: it is there, or the mark says that it should be."""
    return spec.exists(_root(info_path)) or spec.REQUIRED in text.splitlines()


def _shown(result, info_path, text):
    """Names the specification instead of the draft file in projects that have one."""
    if "draft_file" in result and _has_spec(text, info_path):
        result.update(draft_file=SPEC_FILE, **{key: result[key].replace(DRAFT_FILE, SPEC_FILE).replace(
            "Edit it or tell me what to change,", "Edit it and tell me, or tell me what to change,") for key in ("next_action", "handoff_prompt")})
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
        and step in (FIRST_REQUIREMENTS_STEP, SCOPE_STEP)
        and step_file == STEPS[step][0]
        and action == HANDOFFS[step]
    ):
        return _shown(_intake_result(step, action), info_path, text)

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


def _lock_path(path):
    """The lock of a file of the project, a file of its own: the other one is atomically replaced. It lies in the project, so that all who work in this
    folder find the same one, whatever their environment says, and each worktree has its own. Git, installs and updates leave its folder out."""
    path = Path(path).resolve()
    root = next((above for above in path.parents if any((above / name).is_file() for name in ("overlord/agent.md", "overlord/tooling/info.md"))), path.parent)
    folder = root / LOCAL
    try:
        folder.mkdir(exist_ok=True)
        if not (folder / ".gitignore").exists():
            durable.write(folder / ".gitignore", "*\n")
    except OSError:
        pass  # whoever needs to write there says so
    key = hashlib.sha256(os.fsencode(path.relative_to(root).as_posix())).hexdigest()
    return folder / f"{path.stem[:40]}-{key[:8]}.lock"


def _open_lock(file, read):
    """The open lock. Who may not write here can still take one that is there, and so see that somebody else has it. None: nobody ever took it."""
    try:
        return file.open("a+b")
    except OSError as error:
        if file.is_file():
            return file.open("rb")
        if read:
            return None
        raise OSError(f"Overlord cannot write in {file.parent.parent}, where it keeps its records: {error.strerror}.") from None


def _running_path(info_path):
    """Says which check holds the lock. Only meaningful while the lock is taken."""
    return _lock_path(info_path).with_suffix(".running.json")


@contextmanager
def _lock(info_path, *, wait=3, read=False):
    """Hold the project lock. With `read`, go on without it when someone else keeps it.

    Yields None while holding it, otherwise what the holder is running ({} when that is unknown).
    Files are replaced atomically, so reading without the lock sees whole files.
    """
    stay(info_path)
    handle = _open_lock(_lock_path(info_path), read)
    if handle is None:
        yield None
        return
    with handle:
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
        stay(info_path)  # who waited may have waited for the move
        try:
            _running_path(info_path).unlink(missing_ok=True)  # left behind by a check that was killed
        except OSError:
            pass  # no right to: it says something only while the lock is taken
        yield None


def running_note(running):
    if not running.get("command"):
        return ""
    item = f" for {running['item']}" if running.get("item") else ""
    last = f", its last run {running['last_run']}" if running.get("last_run") else ""
    far = f" So far {running['progress']}." if running.get("progress") else ""
    return (f"A check is running{item} since {running.get('started', 'a moment ago')}{last}: `{running['command']}`.{far} Nothing is blocked. "
            "Wait for it with `work.py wait`, then retry. If your reply has to end before that, end it with the `running` status line of agent.md.")


def _took(runs):
    """“took 2 minutes”. A run that failed may have ended early, so the last one that passed is named too."""
    if runs[-1]["passed"]:
        return f"took {span(runs[-1]['seconds'])}"
    passed = next((f", and the last that passed took {span(c['seconds'])}" for c in reversed(runs) if c["passed"]), "")
    return f"failed after {span(runs[-1]['seconds'])}{passed}"


@contextmanager
def _announce(info_path, command, item, runs=()):
    """Let other commands say what they are waiting for while a check runs, and how long the last of `runs` took: the earlier checks of the same command."""
    note = _running_path(info_path)
    running = {"command": command, "item": item, "started": time.strftime("%H:%M:%S"), **({"last_run": _took(runs)} if runs else {})}
    durable.write(note, json.dumps(running))
    try:
        yield running
    finally:
        note.unlink(missing_ok=True)


def _progress(info_path, running, text):
    """Say how far the check is, for whoever asks."""
    running["progress"] = text
    durable.write(_running_path(info_path), json.dumps(running))


def _atomic_write(path, text, exact=False):
    """Replace a file at once. New lines name the home folder `~`, except with `exact`: those are Overlord's own files."""
    path.stat()  # it exists
    if not exact:
        text = private.clean_new(text, path.read_bytes().decode("utf-8", errors="replace"))
    durable.write(path, text)


def _project_doc(info_path, name):
    workflow = info_path.parent.parent
    if info_path.parent.name != "tooling" or workflow.name != "overlord":
        raise ValueError("Expected info.md inside overlord/tooling.")
    doc = workflow / "docs" / name
    if doc.is_symlink() or not doc.is_file() or workflow not in doc.resolve().parents:
        raise ValueError(f"{name} is missing or outside the project.")
    return doc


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


def _scope_update(info_path, selected_ids, requirements):
    if not requirements:
        raise ValueError("Record at least one requirement before confirming scope.")

    selected = {item.strip().upper() for item in selected_ids}
    unknown = selected - requirements.keys()
    if unknown:
        raise ValueError("Unknown requirement IDs: " + ", ".join(sorted(unknown)))

    lines = ["## In Scope", ""]
    for identifier, requirement in requirements.items():
        if identifier in selected:
            lines.extend((
                f"- {identifier}: {requirement}",
                f"  - Acceptance check: Verify this in the delivered project: {requirement}",
            ))
    lines.extend(("", "## Deferred", ""))
    lines.extend([f"- {identifier}: {value}" for identifier, value in requirements.items() if identifier not in selected] or ["None."])
    return _scope_section(info_path, [*lines, ""])


def _scope_section(info_path, lines):
    """scope-and-acceptance.md with these lines as Overlord's part of it. What the user wrote around it stays."""
    doc = _project_doc(info_path, "scope-and-acceptance.md")
    text = doc.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    start = "<!-- overlord-scope:start -->"
    end = "<!-- overlord-scope:end -->"
    section = newline.join((start, *lines, end))
    if start in text or end in text:
        if text.count(start) != 1 or text.count(end) != 1 or text.index(start) >= text.index(end):
            raise ValueError("The managed scope section is malformed.")
        updated = text[:text.index(start)] + section + text[text.index(end) + len(end):]
    else:
        missing_breaks = 2 if not text.endswith(newline) else int(not text.endswith(newline * 2))
        updated = text + newline * missing_breaks + section + newline
    return doc, updated


def _id_floors(info_path):
    """Highest FR and NFR numbers already recorded, so a later release never reuses an ID."""
    floors, before = {}, " ".join(spec.finished(_root(info_path)))
    for category, prefix in (("functional", "FR"), ("nonfunctional", "NFR")):
        text = _project_doc(info_path, f"{category}-requirements.md").read_text(encoding="utf-8")
        floors[prefix] = max(map(int, re.findall(rf"\b{prefix}-(\d+)\b", f"{text} {before}", re.I)), default=0)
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
        _scope_update(info_path, draft.in_scope, {**draft.functional, **draft.nonfunctional}),
    )


def _added(info_path, functional, quality, text=None):
    """The specification with new requirements. An ID that any release had is never used again."""
    return spec.add(spec.read(spec.file(_root(info_path))) if text is None else text, functional, quality, _id_floors(info_path))


def _scope_rows(text):
    """{ID: (text, acceptance check, in scope)} of scope-and-acceptance.md in a project that began without a specification."""
    rows = {}
    inside, _, later = text.partition("## In Scope")[2].partition("## Deferred")
    for part, now in ((inside, True), (later, False)):
        for identifier, words, check in re.findall(r"^- (N?FR-\d+):[ \t]*(.+?)[ \t]*(?:\n[ \t]+- Acceptance check:[ \t]*(.+?)[ \t]*)?$", part, re.M):
            rows[identifier] = (words, "" if check.startswith("Verify this in the delivered project") else check, now)  # which says nothing
    return rows


SHOWN = re.compile(r"^<!-- overlord:shown (\w+) -->\n?", re.M)
ACCEPTED = re.compile(r"<!-- overlord:accepted(.*?)-->")


def _shown_digest(info_path, design=None):
    """A digest of what the user is asked to approve: the specification with its chapters and pictures, and the design (the record, and at 2.6 also the roadmap)."""
    design = _project_doc(info_path, "design-record.md").read_text(encoding="utf-8") if design is None else design
    return hashlib.sha256((spec.digest(_root(info_path)) + design.replace("\r\n", "\n")).encode("utf-8")).hexdigest()[:16]


def _show(text, info_path, design=None):
    """info.md with the mark of what the user is shown now. Each approval compares it with the files."""
    return SHOWN.sub("", text).rstrip("\n") + f"\n\n<!-- overlord:shown {_shown_digest(info_path, design)} -->\n"


def _was_shown(text, info_path, design=None):
    return bool(found := SHOWN.search(text)) and found[1] == _shown_digest(info_path, design)


def _accepted(doc):
    """What the user accepted, from the mark in a scope-and-acceptance.md: {ID: digest}, or None without a mark."""
    found = ACCEPTED.search(spec.read(doc)) if doc.is_file() else None
    return found and dict(re.findall(r"(N?FR-\d+)=(\w+)", found[1]))


def _unaccepted(info_path):
    """Why work that rests on the requirements or on a decision must wait for the user, or ""."""
    return " ".join(filter(None, [_changed_requirements(info_path), decisions.undecided(_root(info_path))]))


def _changed_requirements(info_path):
    root = _root(info_path)
    accepted = _accepted(root / "overlord/docs/scope-and-acceptance.md")
    if not spec.exists(root):
        return GONE if accepted is not None else ""
    try:
        now = spec.accepted(spec.read(spec.file(root)))
    except ValueError as error:
        return str(error)
    if now == accepted:
        return ""
    if accepted is None:
        said = "The user has not accepted section 3 of the specification yet. Run work.py spec, show it to them"
    else:
        changed = ", ".join(sorted({i for i, _ in now.items() ^ accepted.items()}))
        said = f"Section 3 of the specification differs from what the user accepted: {changed}. Run work.py spec, show them the old words (from git) and the new ones"
    return said + ", and after their yes run work.py spec --approved."


def _accept(info_path):
    """What the user accepted, as a digest of each requirement: their words stay in the specification alone."""
    marks = " ".join(f"{i}={digest}" for i, digest in spec.accepted(spec.read(spec.file(_root(info_path)))).items())
    return _scope_section(info_path, [f"The requirements are section 3 of `{SPEC_FILE}`, as it was accepted on {time.strftime('%Y-%m-%d %H:%M')}. Those of a finished release are in `{spec.FINISHED}`.",
                                      f"<!-- overlord:accepted {marks} -->"])


def resume(info_path=INFO_PATH):
    """Read the current intake question or the saved workflow handoff."""
    path = Path(info_path).resolve()
    stay(path)
    text = path.read_bytes().decode("utf-8")
    documents = [name for name, there in ((SPEC_FILE, _has_spec(text, path)), (f"docs/{spec.STYLE}.md", spec.exists(_root(path), spec.STYLE))) if there]
    return assignments.attach({**_read_cursor(text, path), "documents": documents, **team(text, path), **no_git(text, path)}, path)


def advance(
    answer, info_path=INFO_PATH, expected_step=None, requirements=(), *,
    name=None, audience=None, purpose=None, stack=None, constraints=(), skip_constraints=False,
    scope_all=False, in_scope=(), approve=False, replace_requirements=False, replace_constraints=False,
    source_brief=None,
):
    """Save one confirmed answer and return the next step."""
    answer, name, audience, purpose, stack, source_brief = private.deep((answer, name, audience, purpose, stack, source_brief))
    requirements, constraints = private.deep(requirements), private.deep(constraints)
    path = Path(info_path)
    if path.is_symlink():
        raise ValueError("info.md must be a regular file before updating intake.")
    path = path.resolve()
    with _lock(path):
        text = path.read_bytes().decode("utf-8")
        pending = assignments.attach(_read_cursor(text, path), path)
        step = pending["step"]
        collecting_requirements = step == FIRST_REQUIREMENTS_STEP and "handoff_prompt" in pending
        reviewing_draft = "draft_file" in pending
        root = _root(path)
        with_spec = spec.exists(root)
        needs_spec = spec.REQUIRED in text.splitlines()
        if needs_spec and step in ("1.1", BRIEF_STEP, FIRST_REQUIREMENTS_STEP) and (stranger := spec.stranger(root)) and _answer_label(answer, STATUS_ANSWERS) != "Established":
            return {**pending, "error": stranger}
        if reviewing_draft and pending["draft_file"] == SPEC_FILE and not with_spec:
            return {**pending, "error": AGAIN}
        if step == FIRST_REQUIREMENTS_STEP and pending["status"] == "Active" and (with_spec or needs_spec):
            collecting_requirements = True
        start, end = _section(text, "## Resume Cursor")
        later_release = _read_field(text[start:end], "Session type") == NEXT_RELEASE
        floors = _id_floors(path) if later_release else None
        answer = " ".join(answer.split())
        normalized_answer = answer.casefold().strip(" ,.?!;:")
        include_everything = scope_all or normalized_answer in ALL_SCOPE_ANSWERS
        confirmed = [value for value in map(_single_line, requirements or ()) if value]
        quality = [value for value in map(_single_line, constraints or ())
                   if value and value.casefold().strip(" ,.?!;:") not in NO_QUALITY_ANSWERS]
        if expected_step is not None and step != expected_step:
            return {**pending, "error": "The cursor moved. Use the saved step."}
        if (scope_all or in_scope) and not reviewing_draft:
            return {**pending, "error": "Scope is confirmed at Step 1.5."}
        if pending["question"] is None and not (collecting_requirements or reviewing_draft):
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
        if (constraints or skip_constraints) and not (brief or collecting_requirements or reviewing_draft):
            return {**pending, "error": "Quality constraints need an active project brief or requirements step."}
        if requirements and not (brief or collecting_requirements or reviewing_draft):
            return {**pending, "error": "Functional requirements need a project brief or an active requirements step."}
        if profile and not (brief or project_status == "New"):
            return {**pending, "error": "Project brief fields are only recorded for a new project."}

        fields = {}
        updates = []
        next_action = None
        if reviewing_draft:
            approved = approve or normalized_answer in APPROVAL_ANSWERS
            try:
                if approved and with_spec:
                    missing = spec.problems(root, parts=("what",))[0] or list(filter(None, [spec.unread(root, "what")]))
                    if missing:
                        return {**pending, "error": "The specification is not ready for approval: " + " ".join(missing[:8])}
                    if not _was_shown(text, path):
                        return {**pending, "error": "The specification was changed after the user saw it. Run work.py spec, say what changed, and ask for approval again."}
                    updates.append(_accept(path))
                    text = _complete_substeps(
                        _complete_step(text, 1), FIRST_REQUIREMENTS_STEP, NEXT_REQUIREMENTS_STEP, SCOPE_STEP,
                    )
                    label, next_step = "Approved part 1 of the specification.", DESIGN_ENTRY_STEP
                elif with_spec and (replace_requirements or replace_constraints or in_scope or include_everything):
                    return {**pending, "error": f"Change the requirements and “3.3 Not in this release” in {SPEC_FILE}, then ask for approval again."}
                elif with_spec and (confirmed or quality):
                    updates.append((spec.file(root), _added(path, confirmed, quality)))
                    label, next_step, next_action = "Added requirements to the specification.", FIRST_REQUIREMENTS_STEP, WRITE_SPEC
                elif approved:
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
        elif collecting_requirements and (with_spec or needs_spec):
            if not with_spec:
                return {**pending, "next_action": ASK_LEVEL, **({"error": "Make the specification first."} if confirmed or quality else {})}
            next_action = ASK_LEVEL if pending["next_action"] == ASK_LEVEL else WRITE_SPEC  # until the user has chosen it
            if not (confirmed or quality):
                return {**pending, "next_action": next_action}
            updates.append((spec.file(root), _added(path, confirmed, quality)))
            label, next_step = "Added requirements to the specification.", FIRST_REQUIREMENTS_STEP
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
            if project_status == "Established" and not with_spec:  # it may get one, when the user wants it
                text = text.replace(spec.REQUIRED, "").rstrip() + "\n"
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
            if with_spec or needs_spec:
                # What the user said already is kept, and the level is theirs to choose. It only grows.
                name = _read_field(text[slice(*_section(text, "### Project Info"))], "Project Name")
                document = spec.read(spec.file(root)) if with_spec else spec.grown("", spec.SPEC, "prototype", name)
                if confirmed or quality or not with_spec:
                    spec.inside(root, spec.file(root)).parent.mkdir(exist_ok=True)
                    spec.file(root).touch()
                    updates.append((spec.file(root), _added(path, confirmed, quality, document)))
                words = root / spec.BRIEF
                if source_brief and source_brief.strip() and not words.exists():
                    durable.write(spec.inside(root, words), source_brief.strip() + "\n")
                    spec.add_source(root, spec.SPEC, spec.BRIEF)
                next_action = WRITE_SPEC if with_spec else ASK_LEVEL
            elif confirmed:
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
                _atomic_write(update[0], spec.like(*update))
        _atomic_write(path, text)
        return assignments.attach({**_shown(result, path, text), **team(text, path), **no_git(text, path)}, path)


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
        result = {**_result(None, None, None, None, None), **failed(error)}
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        return 1
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
