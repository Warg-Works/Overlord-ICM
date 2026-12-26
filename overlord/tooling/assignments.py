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
    "3.6-hunt": ("3.6 Quality check", ("3.6-review", "3-validate"), "user"),  # the user decides when the checks failed too often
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
    "hunter": ("3.6 quality check, 4.1", ("3.6-hunt", "4.1"), "new for each job"),
    "reviewer": ("3.4 disputes, 3.6 review, 4.3", ("3.4-dispute", "3.6-review", "4.3"), "new for each job"),
}
# One preset, chosen by the user on 2026-12-22: standard, the default. The other two are for people with only Claude or only ChatGPT.
# A short Claude name (opus, sonnet, fable) means the newest version; GPT names are full. All run through OpenCode.
# Bug Hunt Bench: GPT-6.2 Sol at max effort 54.7 of 105 for about $7 a run, against 49.0 at xhigh.
# `assign --owner preset=<name>` sets the roles to one of them.
PRESETS = {
    "standard": {"planner": "opus high", "designer": "gpt-6.3-astra high", "builder": "gpt-6.2-sol xhigh", "fixer": "opus high", "hunter": "gpt-6.2-sol max", "reviewer": "opus high", "writer": "sonnet medium"},
    "standard-claude": {"planner": "fable high", "designer": "fable high", "builder": "opus medium", "fixer": "opus high", "hunter": "fable high", "reviewer": "fable high", "writer": "sonnet high"},
    "standard-chatgpt": {"planner": "gpt-6.3-astra high", "designer": "gpt-6.3-astra high", "builder": "gpt-6.2-sol xhigh", "fixer": "gpt-6.3-astra high", "hunter": "gpt-6.3-astra high", "reviewer": "gpt-6.3-astra high", "writer": "gpt-6.2-sol high"},
}
# Names of earlier presets, as projects may have chosen them.
PRESET_NAMES = {**dict.fromkeys(("max", "low", "strongest", "cheapest", "recommended"), "standard"),
                **dict.fromkeys(("max-claude", "low-claude", "claude"), "standard-claude"),
                **dict.fromkeys(("max-chatgpt", "low-chatgpt", "chatgpt"), "standard-chatgpt")}
CLAUDE = re.compile(r"(?:claude-agent/)?(?:claude-)?(opus|sonnet|fable|haiku)(?:-[\d-]+)?(?:\[1m\])?", re.I)  # any name of a Claude model, with its short one
ROLE_OF = {key: role for role, (_, keys, _) in ROLES.items() for key in keys}
ROLE_HEAD = "| Role | Steps | Harness | Model | Session |"
# Rows of older tables that are gone, with who approved them. What the user chose there stays.
OLD_KEYS = {"2": "user", "3-validate": None, "4": None, "4-test": None, "4-validate": "auto"}
# How roadmap.position's 3.6 actions for the tester begin. The last two: before v0.25.0, as a cursor may still say it.
BY_TESTER = ("Do the quality check", "Do the access and data review", "Hunt for bugs", "Do the security pass")
CODE_ACTION = "Write least code"  # roadmap.position's 3.4 action once the task's red is recorded
ANY = {"harness": "any", "model": "", "effort": ""}
DECIDE = re.compile(r"Run the comparison|Ask the user to approve the decision|Approve the decision")
AUTO = {
    "1": "The user lets you approve the requirements. Read the draft once more, correct it, approve it as at “approve requirements”, and say what is in it.",
    "2.6": "The user lets you approve the design. Read it once more against the accepted scope, correct it, run approve_design without the approval flag, and say what was decided.",
}
HEAD = "| Key | Section | Harness | Model | Approval |"
# The second hunter stands in a line of text below the tables, and is no role: an Overlord before v0.24 stops at a table row that it does not know,
# and drops what a row has too many, but it leaves the text around the tables as it is. The app shows the roles, and would start one more for it.
SECOND = re.compile(r"^(Second hunter:)[ \t]*(.*?)[ \t]*(?=\r?$)", re.M)
SECOND_KEY = "second-hunter"  # its name in `assign --owner`
# Since v0.25.0 the texts say quality check for the hunt and tester for the hunter. The tables, the records and the app keep the older names, and `assign` takes both.
NEW_NAMES = {"tester": "hunter", "second-tester": SECOND_KEY, "3.6-quality": "3.6-hunt"}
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


def called(row):
    """What a row names, in the words that `assign` takes: "opencode opus high"."""
    return " ".join(filter(None, (row["harness"], row["model"], row["effort"])))


def named(row, the="the"):
    """What a sentence calls whoever a row names, also where assignments.md names no harness. `the`: "The" where it begins one."""
    return called(row) if row["harness"] != "any" else called({**row, "harness": ""}) if row["model"] else f"{the} model in use"


def row_of(words):
    """The other way round: {"harness", "model", "effort"} from "opencode opus high"."""
    harness, *words = words.split() or ["any"]
    return {"harness": harness.lower(), **dict(zip(("model", "effort"), _model(words)))}


def provider(row):
    """Who made the model that a row names, or "" when the name does not say it. A model that others pass on, such as openrouter/openai/gpt-5, has its maker before its name."""
    *makers, model = row["model"].lower().split("/")
    if model.startswith("claude") or CLAUDE.fullmatch(model) or not model and row["harness"] == "claude-code":
        return "anthropic"
    if re.match(r"gpt|codex|o\d", model) or not model and row["harness"] == "codex":
        return "openai"
    return makers[-1] if makers else ""


def alike(one, other):
    """Whether two rows name the same model, whatever the effort. Of two blank ones only the harness can tell."""
    first, second = one["model"].lower(), other["model"].lower()
    return fits(first, second) or fits(second, first) if first and second else first == second and one["harness"] == other["harness"]


def second_hunter(text):
    """Who hunts when the provider of the first hunter refuses the hunt or is at its limit, as `row_of`, or None. It is optional."""
    found = SECOND.search(text)
    row = row_of(found[2].replace("`", "")) if found else ANY
    return dict(row) if row["harness"] not in ("any", "none") and re.fullmatch(r"[a-z0-9][a-z0-9._-]*", row["harness"]) else None


def choices(text, tried):
    """Whom the user can choose from when nobody is left to hunt: models of other providers than those of `tried`, that the project's roles or a preset name."""
    out, named = {provider(row) for row in tried}, roles(text)
    rows = [named[role] for role in ("reviewer", "fixer", "planner", "designer", "builder")] + [row_of(f"opencode {models['hunter']}") for models in PRESETS.values()]
    found = []
    for row in rows:
        if provider(row) and provider(row) not in out and not any(alike(row, one) for one in [*found, *tried]):
            found.append(row)
    return [called(row) for row in found[:3]]


def _with_second(text, words):
    """The text with this second hunter, `none` for nobody."""
    row = row_of(words)
    if row["harness"] in ("any", "none"):
        words = "none"
    elif not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", row["harness"]) or not re.fullmatch(r"[\w./:@# \[\]-]*", row["model"]):
        raise ValueError(f"{SECOND_KEY} is a harness with a model, such as opencode opus high, or none, not: {words}")
    elif alike(row, first := lookup(parse(text), "3.6-hunt")) or provider(row) and provider(row) == provider(first):
        raise ValueError(f"The second tester takes over when the provider of the first one, {named(first)}, refuses the quality check or is at its limit. So it needs a model of another provider than {named(row)}. "
                         f"With --owner \"hunter={called(row)}\" that one does the quality check from now on.")
    else:
        words = called(row)
    if SECOND.search(text):
        return SECOND.sub(lambda found: f"{found[1]} {words}", text, count=1)
    end = "\r\n" if "\r\n" in text else "\n"
    return f"{text.rstrip()}{end}{end}Second hunter: {words}{end}"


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
    if SECOND_KEY in changes:  # after the others: the first hunter may change with it
        return _with_second(assign(text, {key: one for key, one in changes.items() if key != SECOND_KEY}, approvals), changes[SECOND_KEY])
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


def handoff(text, log, sender, receiver, step, next_action, notes, today, stopping=False, row=None):
    """Return (assignments, log) after passing the current step on. `notes` are done, next and watch. `row`: who does the step, when that is not in the table.
    When the user asked to stop, the sender may also hand the step on to itself, for its next session."""
    sender, receiver = sender.strip().lower(), receiver.strip().lower()
    rows, key = parse(text), key_for(step, next_action)
    if sender in SECTIONS or sender in OLD_KEYS:  # the key of a section: the harness that owns it
        sender = lookup(rows, sender)["harness"]
    row = row or lookup(rows, key)
    known = sorted({"claude-code", "codex", "opencode"} | {one["harness"] for one in (*rows.values(), row)} - {"any"})
    if sender and sender not in known:
        raise ValueError(f"--from takes your harness ({', '.join(known)}), or the key of a section that one of them owns, such as 2-arch.")
    owner = row["harness"]
    receiver = receiver or (owner if owner != "any" else sender if stopping else "")
    if not sender or not receiver or "any" in (sender, receiver):
        raise ValueError("Say who hands over and who goes on: --from and --to, each one word such as claude-code or codex.")
    # The same harness goes on in the session of the role that the step is assigned to.
    if sender == receiver and not stopping and owner != receiver:
        raise ValueError(f"{receiver} already has this step.")
    if owner not in ("any", receiver):
        # Both halves of building a task move together when they had the same owner, or it would come straight back.
        keys = [k for k in (("3.4-test", "3.4-code") if key in ("3.4-test", "3.4-code") else (key,)) if k == key or lookup(rows, k)["harness"] == owner]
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
        if action.startswith(BY_TESTER):
            return "3.6-hunt"
        return "3.6-review" if action.startswith("Review module") else "3.6-docs" if action.startswith("Document module") else "3.6-test"
    if step == "5.1":
        return "5-docs"
    if re.fullmatch(r"2\.[1-4]", step):
        return "2-arch"
    return step if step in SECTIONS else step.split(".")[0]


def lookup(rows, key):
    return {"key": key, **(rows.get(key) or {**ANY, "approval": SECTIONS.get(key, ("", "", None))[2] or "auto"})}


def said(info_path):
    """The assignments.md of a project, "" when it has none."""
    path = info_path.parent.parent / "_config" / "assignments.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def read(info_path):
    """The rows of a project. Raises ValueError on a bad row. No file: everything as by default."""
    text = said(info_path)
    return parse(text) if text else {}


def fits(model, wanted):
    """Whether `model` does for a step that names `wanted`: a blank name fits every model, a short Claude name such as opus every version of it."""
    found = CLAUDE.fullmatch(model)
    return wanted.lower() in ("", model.lower(), found[1].lower() if found else "")


def same_model(rows, key, following):
    """Whether the harness and the model of the section `key` do for `following` too. `any`, a blank model and a blank effort fit everyone."""
    one, other = ({field: lookup(rows, k)[field] for field in ANY} for k in (key, following))
    return other["harness"] == "any" or other["harness"] == one["harness"] and fits(one["model"], other["model"]) and other["effort"] in ("", one["effort"])


def goes_on(rows, key, following):
    """Whether the session that does the section `key` does `following` too. Where a harness is named, each role has a session of its own, also with the same model."""
    return lookup(rows, following)["harness"] == "any" or ROLE_OF.get(key) == ROLE_OF.get(following) and same_model(rows, key, following)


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
