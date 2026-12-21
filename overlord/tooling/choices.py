"""What Overlord chose without the user, where the approval of the section was auto, or risky and nothing dangerous. The user reads it later; status shows what is new since they last looked."""
from datetime import datetime
from pathlib import Path
import re

import durable

FILE = "overlord/docs/auto-choices.md"
HEAD = ("# Choices made on auto\n\nWhat Overlord chose without asking, because the approval of the section in "
        "overlord/_config/assignments.md was auto, or risky and nothing dangerous. Newest last.\n")
LINE = re.compile(r"^- (\d{4}-\d\d-\d\d \d\d:\d\d) · (\S+) · (\S+): (.*)$")
SEEN = "<!-- overlord:seen -->"


def note(root, section, item, what):
    """Record one choice."""
    file = Path(root) / FILE
    before = file.read_text(encoding="utf-8") if file.is_file() else HEAD
    before = before.rstrip()
    gap = "\n" if LINE.match(before.rsplit("\n", 1)[-1]) else "\n\n"  # entries stand together, under the heading or a mark
    durable.write(file, f"{before}{gap}- {datetime.now():%Y-%m-%d %H:%M} · {section} · {item}: {what}\n")


def new(root):
    """The choices since the user last looked: [{at, section, item, what}]."""
    file = Path(root) / FILE
    text = file.read_text(encoding="utf-8") if file.is_file() else ""
    rest = text.rsplit(SEEN, 1)[-1]
    return [dict(zip(("at", "section", "item", "what"), m.groups())) for line in rest.splitlines() if (m := LINE.match(line))]


def seen(root):
    """The user looked at them."""
    file = Path(root) / FILE
    if new(root):
        durable.write(file, f"{file.read_text(encoding='utf-8').rstrip()}\n\n{SEEN}\n")
