"""Which harness and model owns each section, and who approves it, kept in overlord/_config/assignments.md."""
import re

# key: (its name, the rows that had it before v0.9 and v0.8, newest first, who approves it by default). None: there is nothing to approve in it.
SECTIONS = {
    "1": ("1 Requirements", (), "user"),
    "2-arch": ("2.1–2.4 Architecture and interfaces", ("2",), None),
    "2.5": ("2.5 Style guide: colors, type, shared parts", ("2",), None),
    "2.6": ("2.6 Roadmap, and the whole design", ("2",), "user"),
    "2.7": ("2.7 Set up the project", ("2",), None),
    "3-plan": ("3.1–3.3 Plan the module", (), "auto"),
    "3-ui": ("3.2 UX and UI of the module", ("3-plan",), None),
    "3.4-test": ("3.4 Write the test", (), None),
    "3.4-code": ("3.4 Write the code", (), None),
    "3.4-decide": ("3.4 Compare and decide", ("3.4-test",), "user"),
    "3.4-fix": ("3.4 Fix after the builder's tries", (), "user"),  # the user decides when the fixer's rounds failed
    "3.4-dispute": ("3.4 Decide whether a test is wrong", (), "user"),  # the user decides when the specification is unclear
    "3.5": ("3.5 Test the feature", ("3-validate",), None),
    "3.6-hunt": ("3.6 Hunt for bugs", ("3.6-review", "3-validate"), "user"),  # the user decides when the hunts failed too often
    "3.6-docs": ("3.6 Write the documentation", ("3.4-code",), None),
    "3.6-test": ("3.6 Test the module", ("3-validate",), None),
    "3.6-review": ("3.6 Review with fresh eyes", ("3-validate",), None),
    "3.7": ("3.7 Finished module", (), "user"),
    "3-tidy": ("3.8 Tidy up the milestone", ("3.4-code",), None),
    "4.1": ("4.1 Test the whole project", ("4-test", "4"), None),
    "4.2": ("4.2 Repair what fails", ("4-test", "4"), None),
    "4.3": ("4.3 Check the requirements", ("4-validate", "4"), "auto"),
    "5-docs": ("5.1 README, changelog, release notes and handoff", ("5",), "user"),  # the release is approved here
    "5": ("5 Release and handoff", (), "user"),
}
KEYS = tuple(SECTIONS)
# Who does what: one model for each role, and each section belongs to a role. A section's own row only overrides it.
ROLES = {
    "planner": ("1, 2.1–2.4, 2.6, 3.1–3.3, 3.4 tests, 5", ("1", "2-arch", "2.6", "3-plan", "3.4-test", "5"), "continues; new at each milestone"),
    "designer": ("2.5, 3.2", ("2.5", "3-ui"), "new for each job"),
    "builder": ("2.7, 3.4 code and decide, 3.5, 3.6 test, 3.7, 3.8", ("2.7", "3.4-code", "3.4-decide", "3.5", "3.6-test", "3.7", "3-tidy"), "one for each module"),
    "writer": ("3.6 docs, 5.1 README, changelog, release notes and handoff", ("3.6-docs", "5-docs"), "continues; new at each milestone"),
    "fixer": ("3.4 fix after the builder's tries, 4.2", ("3.4-fix", "4.2"), "new for each job"),
    "hunter": ("3.6 hunt, 4.1", ("3.6-hunt", "4.1"), "new for each job"),
    "reviewer": ("3.4 disputes, 3.6 review, 4.3", ("3.4-dispute", "3.6-review", "4.3"), "new for each job"),
}
# Models for each role, chosen by the user on 2026-12-19 from the Artificial Analysis general and coding indexes and Bug Hunt Bench
# (as of 2026-12-16), Overlord's demo runs and the research report: review across models finds more, and effort above high gains little
# in bug hunts. The user chose standard's hunter, fixer, reviewer and writer on 2026-12-22 (the rest of it on 2026-12-20). Basis: Bug Hunt Bench
# as of 2026-12-22 at high effort, of 105: GPT-6.3 Astra 59.7, Opus 5.6 52.7, GPT-6.2 Sol 49.7, Sol at about a fifth of Astra's cost.
# Three levels, max, standard and low, each for both providers, only Claude or only ChatGPT; all run through OpenCode.
# `assign --owner preset=<name>` sets the roles to one of them; standard is the default.
PRESETS = {
    "max": {"planner": "claude-fable-5-2 high", "designer": "gpt-6.3-astra high", "builder": "claude-opus-5-6 xhigh", "fixer": "gpt-6.3-astra high", "hunter": "gpt-6.3-astra high", "reviewer": "claude-fable-5-2 high", "writer": "gpt-6.2-sol high"},
    "max-claude": {"planner": "claude-fable-5-2 high", "designer": "claude-fable-5-2 high", "builder": "claude-opus-5-6 xhigh", "fixer": "claude-opus-5-6 high", "hunter": "claude-fable-5-2 high", "reviewer": "claude-fable-5-2 high", "writer": "claude-sonnet-5-6 high"},
    "max-chatgpt": {"planner": "gpt-6.3-astra high", "designer": "gpt-6.3-astra high", "builder": "gpt-6.2-sol xhigh", "fixer": "gpt-6.3-astra xhigh", "hunter": "gpt-6.3-astra high", "reviewer": "gpt-6.3-astra high", "writer": "gpt-6.2-sol high"},
    "standard": {"planner": "claude-fable-5-2 high", "designer": "gpt-6.3-astra high", "builder": "gpt-6.2-sol xhigh", "fixer": "gpt-6.3-astra high", "hunter": "gpt-6.2-sol xhigh", "reviewer": "claude-opus-5-6 high", "writer": "claude-sonnet-5-6 medium"},
    "standard-claude": {"planner": "claude-fable-5-2 high", "designer": "claude-fable-5-2 high", "builder": "claude-opus-5-6 medium", "fixer": "claude-opus-5-6 high", "hunter": "claude-fable-5-2 high", "reviewer": "claude-fable-5-2 high", "writer": "claude-sonnet-5-6 high"},
    "standard-chatgpt": {"planner": "gpt-6.3-astra high", "designer": "gpt-6.3-astra high", "builder": "gpt-6.2-sol xhigh", "fixer": "gpt-6.3-astra high", "hunter": "gpt-6.3-astra high", "reviewer": "gpt-6.3-astra high", "writer": "gpt-6.2-sol high"},
    "low": {"planner": "gpt-6.2-sol high", "designer": "gpt-6.2-sol medium", "builder": "gpt-6.2-sol high", "fixer": "gpt-6.2-sol xhigh", "hunter": "gpt-6.2-sol high", "reviewer": "claude-sonnet-5-6 high", "writer": "gpt-6.2-sol medium"},
    "low-claude": {"planner": "claude-sonnet-5-6 high", "designer": "claude-sonnet-5-6 medium", "builder": "claude-sonnet-5-6 high", "fixer": "claude-opus-5-6 medium", "hunter": "claude-sonnet-5-6 high", "reviewer": "claude-sonnet-5-6 high", "writer": "claude-sonnet-5-6 medium"},
    "low-chatgpt": {"planner": "gpt-6.2-sol high", "designer": "gpt-6.2-sol medium", "builder": "gpt-6.2-sol high", "fixer": "gpt-6.2-sol xhigh", "hunter": "gpt-6.2-sol high", "reviewer": "gpt-6.2-sol high", "writer": "gpt-6.2-sol medium"},
}
# Names of earlier presets, as projects may have chosen them.
PRESET_NAMES = {"recommended": "standard", "claude": "standard-claude", "chatgpt": "standard-chatgpt", "strongest": "max", "cheapest": "low"}
ROLE_OF = {key: role for role, (_, keys, _) in ROLES.items() for key in keys}
ROLE_HEAD = "| Role | Steps | Harness | Model | Session |"
# Rows of older tables that are gone, with who approved them. What the user chose there stays.
OLD_KEYS = {"2": "user", "3-validate": None, "4": None, "4-test": None, "4-validate": "auto"}
CODE_ACTION = "Write least code"  # roadmap.position's 3.4 action once the task's red is recorded
ANY = {"harness": "any", "model": "", "effort": ""}
DECIDE = re.compile(r"Run the comparison|Ask the user to approve the decision|Approve the decision")
AUTO = {
    "1": "The user lets you approve the requirements. Read the draft once more, correct it, approve it as at “approve requirements”, and say what is in it.",
    "2.6": "The user lets you approve the design. Read it once more against the accepted scope, correct it, run approve_design without the approval flag, and say what was decided.",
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
    """Return {key: {"harness", "model", "effort", "approval", "role", "session"}}: a section's own row where it names a harness,
    otherwise its role's. A blank harness means any. Raise ValueError on a bad row."""
    rows, roles = _rows(text)
    found = {}
    for key, (_, _, default) in SECTIONS.items():
        row, role = rows.get(key), roles[ROLE_OF[key]]
        if row and (row["harness"] != "any" or row["model"] or row["effort"]):
            found[key] = row
        elif row or role["harness"] != "any":
            found[key] = {**(row or {"approval": default or "auto"}), **role}
    return found


def roles(text):
    """{role: {"harness", "model", "effort"}}: the table of roles, or for a table from before v0.12.8 the owner most of its sections had."""
    return _rows(text)[1]


def _rows(text):
    rows, named = _sections(text), {}
    for line in text.splitlines():
        cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and cells[0].lower() in ROLES:
            harness = cells[2].lower() or "any" if len(cells) > 2 else "any"
            if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", harness):
                raise ValueError(f"assignments.md: harness must be one word in: {line}")
            named[cells[0].lower()] = {"harness": harness, **dict(zip(("model", "effort"), _model((cells[3] if len(cells) > 3 else "").split())))}
    if not named:  # an older table: each role does what most of its sections had
        for role, (_, keys, _) in ROLES.items():
            owners = [tuple(rows[k][f] for f in ANY) for k in keys if k in rows and rows[k]["harness"] != "any"]
            named[role] = dict(zip(ANY, max(owners, key=owners.count))) if owners else dict(ANY)
        # What its role now says, a section no longer needs to say itself.
        rows = {k: {**row, **(dict(ANY) if all(row[f] == named[ROLE_OF[k]][f] for f in ANY) else {})} for k, row in rows.items()}
    return rows, {role: named.get(role, dict(ANY)) for role in ROLES}


def _sections(text):
    rows = {}
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
        if cells[0].lower() in ROLES or cells[0] == "Role":
            continue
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
    found = {}
    for key, (_, olds, default) in SECTIONS.items():
        old = next((old for old in olds if old in rows), None)
        if key in rows:
            found[key] = rows[key]
        elif old:
            # Who approves it goes along only from a row that decided the same: 2 for the whole design, 4-validate for the requirements.
            found[key] = {**rows[old], "approval": rows[old]["approval"] if default and OLD_KEYS.get(old) else default or "auto"}
    return found


MODULE_APPROVALS = ("3-plan", "3.4-decide", "3.4-dispute", "3.4-fix", "3.6-hunt", "3.7")  # what `risky` can decide: a module names something risky or not


def _approval(key, word):
    """"user", "auto" or "risky" (the user only for modules that name something risky). Only a section with something to approve can wait for the user."""
    default, word = SECTIONS[key][2] if key in SECTIONS else OLD_KEYS[key], word.lower()
    if word not in ("", "user", "auto", "risky") or (word in ("user", "risky") and not default) or (word == "risky" and key not in MODULE_APPROVALS):
        raise ValueError(f"assignments.md: approval is user, risky or auto, and {key} " + ("has" if default else "is decided by its tests, so it has") + f" not: {word}")
    return word or default or "auto"


def _table(text, rows, named):
    """The text with the tables of today, also when it had fewer rows, cells or tables. `rows` are the sections' own rows."""
    owner = lambda row: " ".join(filter(None, (row["model"], row["effort"])))  # noqa: E731
    new = [ROLE_HEAD, "|---|---|---|---|---|"] + [f"| `{role}` | {steps} | {named[role]['harness']} | {owner(named[role])} | {session} |".replace("|  |", "| |")
                                                for role, (steps, _, session) in ROLES.items()]
    new += ["", "A section follows its role while its row says `any` and no model; a harness or model there is for that section alone.", "",
            HEAD, "|---|---|---|---|---|"] + [
        f"| `{key}` | {name} | {row['harness']} | {owner(row)} | {row['approval']} |".replace("|  |", "| |")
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
    if "preset" in changes:  # the roles of a preset, and what else is named after it
        name = changes["preset"].strip().lower()
        name = PRESET_NAMES.get(name, name)
        if name not in PRESETS:
            raise ValueError(f"Unknown preset {name}. Choose {', '.join(PRESETS)}.")
        changes = {**{role: "opencode " + model for role, model in PRESETS[name].items()}, **{k: v for k, v in changes.items() if k != "preset"}}
    own, named = _rows(text)
    rows, named = {key: dict(row) for key, row in own.items()}, {role: dict(row) for role, row in named.items()}
    unknown = sorted({*changes, *(approvals or {})} - SECTIONS.keys() - ROLES.keys())
    if unknown or set(approvals or {}) & ROLES.keys():
        raise ValueError(f"Unknown key {(unknown or sorted(approvals))[0]}. Choose a role ({', '.join(ROLES)}) or a section ({', '.join(KEYS)}); approvals belong to sections.")
    for key, owner in changes.items():
        harness, *words = owner.split() or [""]
        harness = harness.lower()
        row = named[key] if key in ROLES else rows.setdefault(key, {**ANY, "approval": SECTIONS[key][2] or "auto"})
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
    if (rows, named) == (own, roles(text)) and HEAD in text and ROLE_HEAD in text:
        return text
    text = _table(text, rows, named)
    parse(text)  # also refuses a harness that is not one word
    return text


def handoff(text, log, sender, receiver, step, next_action, notes, today, stopping=False):
    """Return (assignments, log) after passing the current step on. `notes` are done, next and watch.
    When the user asked to stop, the sender may also hand the step on to itself, for its next session."""
    sender, receiver = sender.strip().lower(), receiver.strip().lower()
    rows, key = parse(text), key_for(step, next_action)
    if sender in SECTIONS or sender in OLD_KEYS:  # the key of a section: the harness that owns it
        sender = lookup(rows, sender)["harness"]
    known = sorted({"claude-code", "codex", "opencode"} | {one["harness"] for one in rows.values()} - {"any"})
    if sender and sender not in known:
        raise ValueError(f"--from takes your harness ({', '.join(known)}), or the key of a section that one of them owns, such as 2-arch.")
    row = lookup(rows, key)
    owner, fresh = row["harness"], ROLES.get(ROLE_OF.get(key, ""), ("", "", ""))[2].startswith("new")
    receiver = receiver or (owner if owner != "any" else sender if stopping else "")
    if not sender or not receiver or "any" in (sender, receiver):
        raise ValueError("Say who hands over and who goes on: --from and --to, each one word such as claude-code or codex.")
    # The same harness goes on in a new session when the step names the model or effort to use.
    # The same harness goes on in a new session when the step is its own: for a role that starts fresh, or with its own model or effort.
    if sender == receiver and not stopping and not (owner == receiver and (fresh or row["model"] or row["effort"])):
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
        return ("3.4-decide" if DECIDE.match(action) else "3.4-code" if action.startswith(CODE_ACTION) else "3.4-fix" if action.startswith("Fix ")
                else "3.4-dispute" if action.startswith(("Decide the dispute", "Ask the user about the test")) else "3.4-test")
    if step in ("3.1", "3.2", "3.3"):
        return "3-ui" if action.startswith("Design the UX and UI") else "3-plan"
    if step == "3.8":
        return "3-tidy"
    if step == "3.6":
        starts = {"Review module": "3.6-review", "Hunt for bugs": "3.6-hunt", "Do the security pass": "3.6-hunt", "Document module": "3.6-docs"}
        return next((key for start, key in starts.items() if action.startswith(start)), "3.6-test")
    if step == "5.1":
        return "5-docs"
    if re.fullmatch(r"2\.[1-4]", step):
        return "2-arch"
    return step if step in SECTIONS else step.split(".")[0]


def lookup(rows, key):
    return {"key": key, **(rows.get(key) or {**ANY, "approval": SECTIONS.get(key, ("", "", None))[2] or "auto"})}


def read(info_path):
    """The rows of a project. Raises ValueError on a bad row. No file: everything as by default."""
    path = info_path.parent.parent / "_config" / "assignments.md"
    return parse(path.read_text(encoding="utf-8")) if path.is_file() else {}


def goes_on(rows, key, following):
    """Whether whoever does the section `key` can do `following` too. `any`, a blank model and a blank effort fit everyone."""
    one, other = ({field: lookup(rows, k)[field] for field in ANY} for k in (key, following))
    return other["harness"] == "any" or all(other[field] in ("", one[field]) for field in ANY)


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
    if row["approval"] == "risky":  # the step says which it came to for this module
        row = {**row, "approval": "user" if re.search(r"wait for signoff|approve the plan|Ask the user", result.get("next_action") or "") else "auto"}
    if row["approval"] == "auto" and result.get("draft_file" if key == "1" else "design_file") and key in ("1", "2.6"):
        result = {**result, "next_action": AUTO[key]}
    return {**result, "assigned": {**row, **({"role": ROLE_OF[key], "session": ROLES[ROLE_OF[key]][2]} if key in ROLE_OF else {})}}
