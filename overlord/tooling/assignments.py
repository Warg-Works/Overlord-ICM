"""Which harness and model owns each step, read from overlord/_config/assignments.md."""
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
