"""Which harness and model owns each section, and who approves it, kept in overlord/_config/assignments.md."""
import re

# key: (its name, the row that had it before v0.8, who approves it by default). None: its tests decide, so there is nothing to approve.
SECTIONS = {
    "1": ("1 Requirements", "1", "user"),
    "2": ("2.1–2.6 Design and roadmap", "2", "user"),
    "2.7": ("2.7 Set up the project", "2", None),
    "3-plan": ("3.1–3.3 Plan the module", "3-plan", "auto"),
    "3.4-test": ("3.4 Write the test", "3.4-test", None),
    "3.4-code": ("3.4 Write the code", "3.4-code", None),
    "3.4-decide": ("3.4 Compare and decide", "3.4-test", "user"),
    "3.5": ("3.5 Test the feature", "3-validate", None),
    "3.6-test": ("3.6 Test the module", "3-validate", None),
    "3.6-review": ("3.6 Review with fresh eyes", "3-validate", None),
    "3.7": ("3.7 Finished module", "3.7", "user"),
    "4-test": ("4.1–4.2 Test the whole project", "4", None),
    "4-validate": ("4.3 Check the requirements", "4", "auto"),
    "5": ("5 Release and handoff", "5", "user"),
}
KEYS = tuple(SECTIONS)
OLD_KEYS = {old for _, old, _ in SECTIONS.values()} - SECTIONS.keys()
CODE_ACTION = "Write least code"  # roadmap.position's 3.4 action once the task's red is recorded
ANY = {"harness": "any", "model": "", "effort": ""}
DECIDE = re.compile(r"Run the comparison|Ask the user to approve the decision|Approve the decision")
AUTO = {
    "1": "The user lets you approve the requirements. Read the draft once more, correct it, approve it as at “approve requirements”, and say what is in it.",
    "2": "The user lets you approve the design. Read it once more against the accepted scope, correct it, run approve_design without the approval flag, and say what was decided.",
}
HEAD = "| Key | Section | Harness | Model | Approval |"
EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max", "ultra")  # the last word of a model cell


def _model(words):
    """("gpt-5", "high") from the words after the harness. `default` leaves the model to the harness."""
    words = list(words)
    effort = words.pop() if words and words[-1].lower() in EFFORTS else ""
    model = " ".join(words)
    return "" if model.lower() == "default" else model, effort.lower()


def parse(text):
    """Return {key: {"harness", "model", "effort", "approval"}}; a blank harness means any. Raise ValueError on a bad row."""
    rows = {}
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
        if len(cells) not in (4, 5):  # before v0.8 without the last one
            raise ValueError(f"assignments.md: rows need 5 cells ({HEAD.strip('| ')}) in: {line}")
        key, _, harness, model, approval = (*cells, "")[:5]
        if key == "Key" or set(key) <= set("-: "):
            continue
        harness = harness.lower() or "any"
        if key not in SECTIONS and key not in OLD_KEYS:
            raise ValueError(f"assignments.md: unknown key in: {line}")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", harness):
            raise ValueError(f"assignments.md: harness must be one word in: {line}")
        if key in rows:  # such as both sides of a merge conflict
            raise ValueError(f"assignments.md: two rows for {key}")
        rows[key] = {"harness": harness, **dict(zip(("model", "effort"), _model(model.split()))), "approval": _approval(key, approval)}
    return {key: rows[key] if key in rows else {**rows[old], "approval": default or "auto"}
            for key, (_, old, default) in SECTIONS.items() if key in rows or old in rows}


def _approval(key, word):
    """"user" or "auto". Only a section with something to approve can wait for the user."""
    default, word = SECTIONS.get(key, ("", "", None))[2], word.lower()
    if word not in ("", "user", "auto") or (word == "user" and not default):
        raise ValueError(f"assignments.md: approval is user or auto, and {key} " + ("has" if default else "is decided by its tests, so it has") + f" not: {word}")
    return word or default or "auto"


def _table(text, rows):
    """The text with the table of today, also when it had fewer rows or cells."""
    new = [HEAD, "|---|---|---|---|---|"] + [
        f"| `{key}` | {name} | {row['harness']} | {' '.join(filter(None, (row['model'], row['effort'])))} | {row['approval']} |".replace("|  |", "| |")
        for key, (name, _, default) in SECTIONS.items() for row in [rows.get(key) or {**ANY, "approval": default or "auto"}]]
    lines = text.replace("\r\n", "\n").split("\n")
    at = [n for n, line in enumerate(lines) if line.lstrip().startswith("|")]
    if not at:
        raise ValueError("assignments.md has no table.")
    lines[at[0]:at[-1] + 1] = new
    return "\n".join(lines).replace("\n", "\r\n" if "\r\n" in text else "\n")


def assign(text, changes, approvals=None):
    """Put each {key: "harness model effort"} and {key: "user" or "auto"} into the table.

    The harness alone keeps the model only when it stays the same.
    """
    if not changes and not approvals:
        return text
    rows = {key: dict(row) for key, row in parse(text).items()}
    unknown = sorted({*changes, *(approvals or {})} - SECTIONS.keys())
    if unknown:
        raise ValueError(f"Unknown key {unknown[0]}. Choose from {', '.join(KEYS)}.")
    for key, owner in changes.items():
        harness, *words = owner.split() or [""]
        harness = harness.lower()
        row = rows.setdefault(key, {**ANY, "approval": SECTIONS[key][2] or "auto"})
        if not harness or (harness == row["harness"] and not words):
            continue
        if words and harness == "any":
            raise ValueError("A model needs a harness that runs it.")
        model, effort = _model(words)
        if not re.fullmatch(r"[\w./:@# \[\]-]*", model):
            raise ValueError(f"This is no name of a model: {model}")
        row.update(harness=harness, model=model, effort=effort)
    for key, word in (approvals or {}).items():
        rows.setdefault(key, {**ANY})["approval"] = _approval(key, word)
    if rows == parse(text) and HEAD in text:
        return text
    text = _table(text, rows)
    parse(text)  # also refuses a harness that is not one word
    return text


def handoff(text, log, sender, receiver, step, next_action, notes, today):
    """Return (assignments, log) after passing the current step on. `notes` are done, next and watch."""
    sender, receiver = sender.strip().lower(), receiver.strip().lower()
    rows, key = parse(text), key_for(step, next_action)
    row = lookup(rows, key)
    owner = row["harness"]
    receiver = receiver or (owner if owner != "any" else "")
    if not sender or not receiver or "any" in (sender, receiver):
        raise ValueError("Say who hands over and who goes on: --from and --to, each one word such as claude-code or codex.")
    # The same harness goes on in a new session when the step names the model or effort to use.
    if sender == receiver and not (owner == receiver and (row["model"] or row["effort"])):
        raise ValueError(f"{receiver} already has this step.")
    if owner not in ("any", receiver):
        # Both halves of building a task move together when they had the same owner, or it would come straight back.
        keys = [k for k in (("3.4-test", "3.4-code") if key in ("3.4-test", "3.4-code") else (key,)) if lookup(rows, k)["harness"] == owner]
        text = assign(text, dict.fromkeys(keys, receiver))
    if not all(re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name) for name in (sender, receiver)):
        raise ValueError("A harness is one word, such as claude-code or codex.")
    done, following, watch = (" ".join((note or "").split()).replace("|", "/") for note in notes)
    line = f"| {today} | {sender} | {receiver} | {step} | {done} | {following or ' '.join((next_action or '').split()).replace('|', '/')} | {watch} |"
    newline = "\r\n" if "\r\n" in log else "\n"
    return text, log + ("" if log.endswith("\n") else newline) + line + newline, receiver


def key_for(step, next_action):
    """Map a cursor step (and what comes next in it) to its section."""
    if not step:
        return None
    action = next_action or ""
    if step == "3.4":
        return "3.4-decide" if DECIDE.match(action) else "3.4-code" if action.startswith(CODE_ACTION) else "3.4-test"
    if step in ("3.1", "3.2", "3.3"):
        return "3-plan"
    if step == "3.6":
        return "3.6-review" if action.startswith("Review module") else "3.6-test"
    if step in ("4.1", "4.2", "4.3"):
        return "4-validate" if step == "4.3" else "4-test"
    return step if step in SECTIONS else step.split(".")[0]


def lookup(rows, key):
    return {"key": key, **(rows.get(key) or {**ANY, "approval": SECTIONS.get(key, ("", "", None))[2] or "auto"})}


def read(info_path):
    """The rows of a project. Raises ValueError on a bad row. No file: everything as by default."""
    path = info_path.parent.parent / "_config" / "assignments.md"
    return parse(path.read_text(encoding="utf-8")) if path.is_file() else {}


def approvals(info_path):
    """{section: "user" or "auto"}. With a table that cannot be read, the user approves everything that can be approved."""
    try:
        rows = read(info_path)
    except ValueError:
        return {key: "user" if default else "auto" for key, (_, _, default) in SECTIONS.items()}
    return {key: lookup(rows, key)["approval"] for key in KEYS}


def attach(result, info_path):
    """Add "assigned" for the result's step; info_path is overlord/tooling/info.md. No file or a bad one means any."""
    key = key_for(result.get("step"), result.get("next_action"))
    if key is None:
        return result
    try:
        row = lookup(read(info_path), key)
    except ValueError as e:  # a config typo must not halt the workflow; show it instead
        return {**result, "assigned": {**lookup({}, key), "approval": approvals(info_path)[key], "error": str(e)}}
    if row["approval"] == "auto" and result.get("draft_file" if key == "1" else "design_file") and key in ("1", "2"):
        result = {**result, "next_action": AUTO[key]}
    return {**result, "assigned": row}
