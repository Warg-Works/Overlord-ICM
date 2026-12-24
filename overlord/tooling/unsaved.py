"""Which changes nobody has committed yet. What Overlord writes again by itself is none: no command refuses because of it."""
import re

import codemap
import durable
from project_files import git

# Locks, pages, lists and logs that git ignores, or that a command makes again. A page that somebody wrote into the map is not one of them.
MADE = re.compile(r"overlord/docs/(?:map/index\.html|(?:affected|pictures)/.+|status\.html|time\.md|step-brief\.md|pipeline-state\.json)|overlord/\.local/.+")
PAGE = re.compile(r"overlord/docs/map/[^/]+\.md")
IGNORED, GRAPH = "overlord/docs/.gitignore", "overlord/tooling/graph.md"
# What belongs to this computer, or changes with every command: these lines .gitignore gets in an older project.
LINES = ("/status.html", "/map/index.html", "/time.md", "/step-brief.md", "/pipeline-state.json", "/cleaned.md", "/issues.json")


def last_commit(root, name):
    """The text of a file in the last commit, or None."""
    return git(root, "show", f"HEAD:./{name}")


def _without_map(text):
    start, end = text.find(codemap.START), text.find(codemap.END)
    return (text[:start] + text[end + len(codemap.END):] if 0 <= start < end else text).replace("\r\n", "\n").rstrip()


def by_itself(root, name):
    """Whether this file holds nothing that the last commit lacks, except what Overlord wrote by itself."""
    file = root / name
    if MADE.fullmatch(name) or name.endswith(durable.SUFFIX):  # what a power cut left of a write
        return True
    rest = {IGNORED: lambda text: [line for line in text.splitlines() if line not in LINES], GRAPH: _without_map}.get(name)
    text = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else None
    if PAGE.fullmatch(name):
        return ((last_commit(root, name) if text is None else text) or "").startswith(codemap.GENERATED)
    before = last_commit(root, name) if rest and text is not None else None
    before = "" if before is None and rest and name == IGNORED and text is not None else before  # it had none
    return before is not None and rest(before) == rest(text)


def unsaved(root, *places, new=True):
    """The files below these places that differ from the last commit, without Overlord's own changes. `new`: also those that git does not know."""
    listed = git(root, "status", "--porcelain", "-z", "--no-renames", f"--untracked-files={'all' if new else 'no'}", "--", *places) or ""
    prefix = (git(root, "rev-parse", "--show-prefix") or "").strip()
    return [name for entry in listed.split("\0") if entry and not by_itself(root, name := entry[3:].removeprefix(prefix))]
