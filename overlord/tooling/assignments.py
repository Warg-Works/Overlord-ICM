"""Which harness and model owns each step, kept in overlord/_config/assignments.md."""
import re

KEYS = ("1", "2", "3-plan", "3.4-test", "3.4-code", "3-validate", "3.7", "4", "5")
CODE_ACTION = "Write least code"  # roadmap.position's 3.4 action once the task's red is recorded
ANY = {"harness": "any", "model": ""}


def parse(text):
    """Return {key: {"harness", "model"}}; a blank harness means any. Raise ValueError on a bad row."""
    rows = {}
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 4:
            raise ValueError(f"assignments.md: rows need 4 cells (Key | Steps | Harness | Model) in: {line}")
        key, _, harness, model = cells
        if key == "Key" or set(key) <= set("-: "):
            continue
        harness = harness.lower() or "any"
        if key not in KEYS:
            raise ValueError(f"assignments.md: unknown key in: {line}")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", harness):
            raise ValueError(f"assignments.md: harness must be one word in: {line}")
        rows[key] = {"harness": harness, "model": model}
    return rows


def assign(text, changes):
    """Put each {key: harness} into the table. The model goes when the harness changes, since it belongs to it."""
    unknown = sorted(changes.keys() - set(KEYS))
    if unknown:
        raise ValueError(f"Unknown key {unknown[0]}. Choose from {', '.join(KEYS)}.")
    now, left = parse(text), dict(changes)

    def change(match):
        harness = left.pop(match[2], None)
        same = harness is None or harness == now[match[2]]["harness"]
        return match[0] if same else f"{match[1]} {harness} | |"
    text = re.sub(r"^([ \t]*\|[ \t]*`?([^|`\s]+)`?[ \t]*\|[^|\n]*\|)[^|\n]*\|[^|\n]*\|[ \t]*(?=\r?$)",
                  lambda match: change(match) if match[2] in KEYS else match[0], text, flags=re.M)
    if left:
        raise ValueError(f"assignments.md has no row for {', '.join(sorted(left))}.")
    parse(text)  # also refuses a harness that is not one word
    return text


def handoff(text, log, sender, receiver, step, next_action, notes, today):
    """Return (assignments, log) after passing the current step on. `notes` are done, next and watch."""
    sender, receiver = sender.strip().lower(), receiver.strip().lower()
    rows, key = parse(text), key_for(step, next_action)
    owner = lookup(rows, key)["harness"]
    receiver = receiver or (owner if owner != "any" else "")
    if not sender or not receiver or "any" in (sender, receiver):
        raise ValueError("Say who hands over and who goes on: --from and --to, each one word such as claude-code or codex.")
    if sender == receiver:
        raise ValueError(f"{receiver} already has this step.")
    if owner not in ("any", receiver):
        # Both halves of building a task move together when they had the same owner, or it would come straight back.
        keys = [k for k in (("3.4-test", "3.4-code") if key.startswith("3.4") else (key,)) if lookup(rows, k)["harness"] == owner]
        text = assign(text, dict.fromkeys(keys, receiver))
    if not all(re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name) for name in (sender, receiver)):
        raise ValueError("A harness is one word, such as claude-code or codex.")
    done, following, watch = (" ".join((note or "").split()).replace("|", "/") for note in notes)
    row = f"| {today} | {sender} | {receiver} | {step} | {done} | {following or ' '.join((next_action or '').split()).replace('|', '/')} | {watch} |"
    newline = "\r\n" if "\r\n" in log else "\n"
    return text, log + ("" if log.endswith("\n") else newline) + row + newline, receiver


def key_for(step, next_action):
    """Map a cursor step (and 3.4's next action) to its assignment key."""
    if not step:
        return None
    if step == "3.4":
        return "3.4-code" if (next_action or "").startswith(CODE_ACTION) else "3.4-test"
    if step in ("3.1", "3.2", "3.3"):
        return "3-plan"
    if step in ("3.5", "3.6"):
        return "3-validate"
    return step if step == "3.7" else step.split(".")[0]


def lookup(rows, key):
    return {"key": key, **rows.get(key, ANY)}


def attach(result, info_path):
    """Add "assigned" for the result's step; info_path is overlord/tooling/info.md. No file or a bad one means any."""
    key = key_for(result.get("step"), result.get("next_action"))
    if key is None:
        return result
    path = info_path.parent.parent / "_config" / "assignments.md"
    try:
        rows = parse(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError as e:  # a config typo must not halt the workflow; show it instead
        return {**result, "assigned": {**lookup({}, key), "error": str(e)}}
    return {**result, "assigned": lookup(rows, key)}
