"""How often work may fail before somebody else, or the user, takes over. Each project sets them in overlord/_config/limits.json."""
import json
from pathlib import Path
import re

import durable

FILE = "overlord/_config/limits.json"
# name: (default, lowest, highest, what it is)
LIMITS = {
    "builder_tries": (2, 1, 10, "failed tries of a task before the fixer takes over"),
    "fixer_patches": (3, 1, 10, "candidate patches that the fixer tries, each from the same start"),
    "fixer_rounds": (2, 1, 10, "failed rounds of the fixer on a task before the user decides"),
    "failed_hunts": (2, 1, 10, "failed quality checks of a module before fixing and checking again is weighed against going on; one fewer on the light path"),
    "max_hunts": (3, 1, 10, "quality checks that a module gets; when the last fails, what it found becomes a follow-up module"),
}
DEFAULTS = {name: default for name, (default, *_) in LIMITS.items()}


def _said(root):
    """What the file of a project says. ValueError when it is no JSON object, or names something that is no limit."""
    file = Path(root) / FILE
    if not file.is_file():
        return {}
    try:
        found = json.loads(file.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{FILE} is no valid JSON: {error}.") from None
    if not isinstance(found, dict):
        raise ValueError(f"{FILE} holds one object, such as {json.dumps(DEFAULTS)}.")
    if unknown := sorted(set(found) - set(LIMITS)):
        raise ValueError(f"{FILE} names {', '.join(unknown)}, which is no limit. The limits are {', '.join(LIMITS)}.")
    return found


def _checked(found):
    for name, value in found.items():
        _, low, high, what = LIMITS[name]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"{name} in {FILE} is {json.dumps(value)}. It is the number of {what}: a whole number from {low} to {high}.")
    return found


def read(root):
    """The limits of a project. What the file does not say has its default; a project without the file has them all."""
    return {**DEFAULTS, **_checked(_said(root))}


def shown(root):
    """{name: its value, default, smallest, largest and meaning}, for whoever offers them to the user."""
    chosen = read(root)
    return {name: {"value": chosen[name], "default": default, "smallest": low, "largest": high, "meaning": what} for name, (default, low, high, what) in LIMITS.items()}


def put(root, wanted, approved=False):
    """Set these limits, {name: number as text}. All of them or none; what else the file says stays. A wrong number in the file can be replaced so.
    A higher one lets work go on that would have stopped to ask the user, so it needs their yes."""
    for name, value in wanted.items():
        if name not in LIMITS:
            raise ValueError(f"There is no limit {name}. The limits are {', '.join(LIMITS)}.")
        _, low, high, what = LIMITS[name]
        if not re.fullmatch(r"[0-9]{1,9}", value) or not low <= int(value) <= high:
            raise ValueError(f"{name} cannot be {value}. It is the number of {what}: a whole number from {low} to {high}.")
    said = {**DEFAULTS, **_said(root)}
    higher = [f"{name} from {json.dumps(said[name])} to {value}" for name, value in wanted.items() if type(said[name]) is not int or int(value) > said[name]]
    if higher and not approved:
        raise ValueError(f"Only the user raises a limit, whatever is on auto: with it work goes on that would stop and ask them. Ask them about {', '.join(higher)}, and after their yes add --approved.")
    file = Path(root) / FILE
    if file.is_symlink():
        raise ValueError(f"{FILE} must be a regular file.")
    found = _checked({**_said(root), **{name: int(value) for name, value in wanted.items()}})
    durable.write(file, json.dumps(found, indent=2) + "\n")
