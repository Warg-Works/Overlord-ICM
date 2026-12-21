"""How often work may fail before somebody else, or the user, takes over. Each project sets them in overlord/_config/limits.json."""
import json
from pathlib import Path

FILE = "overlord/_config/limits.json"
# name: (default, lowest, highest, what it is)
LIMITS = {
    "builder_tries": (2, 1, 10, "failed tries of a task before the fixer takes over"),
    "fixer_patches": (3, 1, 10, "candidate patches that the fixer tries, each from the same start"),
    "fixer_rounds": (2, 1, 10, "failed rounds of the fixer on a task before the user decides"),
    "failed_hunts": (2, 1, 10, "failed bug hunts of a module before fixing and hunting again is weighed against going on; one fewer on the light path"),
    "max_hunts": (3, 1, 10, "bug hunts that a module gets; when the last fails, what it found becomes a follow-up module"),
}
DEFAULTS = {name: default for name, (default, *_) in LIMITS.items()}


def read(root):
    """The limits of a project. What the file does not say has its default; a project without the file has them all."""
    file = Path(root) / FILE
    if not file.is_file():
        return dict(DEFAULTS)
    try:
        found = json.loads(file.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{FILE} is no valid JSON: {error}.") from None
    if not isinstance(found, dict):
        raise ValueError(f"{FILE} holds one object, such as {json.dumps(DEFAULTS)}.")
    if unknown := sorted(set(found) - set(LIMITS)):
        raise ValueError(f"{FILE} names {', '.join(unknown)}, which is no limit. The limits are {', '.join(LIMITS)}.")
    for name, value in found.items():
        _, low, high, what = LIMITS[name]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"{name} in {FILE} is {json.dumps(value)}. It is the number of {what}: a whole number from {low} to {high}.")
    return {**DEFAULTS, **found}
