"""Which harness and model owns each step, read from overlord/_config/assignments.md."""
import re

KEYS = ("1", "2", "3-plan", "3.4-test", "3.4-code", "3-validate", "3.7", "4", "5")
CODE_ACTION = "Write least code"  # roadmap.position's 3.4 action once the task's red is recorded
ROW = re.compile(r"^\|\s*`?([^`|]+?)`?\s*\|[^|]*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*$")
ANY = {"harness": "any", "model": ""}


def parse(text):
    """Return {key: {"harness", "model"}}; a blank harness means any. Raise ValueError on a bad row."""
    rows = {}
    for line in text.splitlines():
        m = ROW.match(line)
        if not m or m[1] == "Key" or set(m[1]) <= set("-: "):
            continue
        key, harness, model = m[1], m[2].lower() or "any", m[3]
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
    """Add "assigned" for the result's step; info_path is overlord/tooling/info.md. No file means any."""
    key = key_for(result.get("step"), result.get("next_action"))
    if key is None:
        return result
    path = info_path.parent.parent / "_config" / "assignments.md"
    rows = parse(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return {**result, "assigned": lookup(rows, key)}
