"""Give a project from before v0.7 the numbers RELEASE.MILESTONE.MODULE.FEATURE.TASK: 5.27 becomes 0.5.27."""
from pathlib import Path
import re

from project_files import git

EXPLAINED = """<!--
Item ID = RELEASE.MILESTONE.MODULE.FEATURE.TASK. Only `work.py gate` ticks a box and writes evidence fields.
RELEASE is 0 until the user says that everything in the outline is done. MILESTONE counts the finished milestones.
Module:  ### [ ] 0.0.N M<N> <title> | depends: <ids or none>
Feature: - [ ] 0.0.N.F F <title>
Task:      - [ ] 0.0.N.F.K T <title> | test: <path>
Evaluation:  - [ ] 0.0.N.F.K E <title> | report: <path>   (a comparison ending in a decision the user approves; no test:)
Optional module field: platforms: win32, linux   (sys.platform names; the module needs a passing check from each)
Evidence fields (written by the gate): gate: <id> | gate-<platform>: <id> | red: <id> green: <id> | decided: <date> | signoff: <date>
After a handoff, new modules start with the first two numbers of Version, for example 0.1.N after Version: 0.1.0.0.
Modules under one `## Milestone <name>` heading are tested together and share its number.
-->"""
# Records that speak about features by their number. Elsewhere three numbers are more often the version of a library.
RECORDS = re.compile(r"docs/(?:modules|reviews)/.+|docs/(?:roadmap|handoff-log|handoff|feedback|session-notes|established-session-notes)\.md|tooling/info\.md")


def _known(ids):
    return "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True)) or "(?!)"


def _rewrite(name, text, rm, releases):
    """The text of one document with the new numbers. Plain numbers that only look like a module stay as they are."""
    of = {kind: [i.id for i in rm.items.values() if i.kind == kind] for kind in ("module", "feature", "task")}
    if name.startswith("docs/checks/") or name == "docs/test-results.md":  # evidence: only its item and the heading, never the output of a test
        text = re.sub(rf'("item":\s*")({_known(rm.items)})(?=")', r"\g<1>0.\2", text)
        return re.sub(rf"^(# Checks for module )({_known(of['module'])})(?=\s*$)", r"\g<1>0.\2", text, count=1, flags=re.M)
    if name == "docs/roadmap.md":
        text = re.sub(r"<!--\r?\nItem ID = .*?-->", lambda _: EXPLAINED.replace("\n", "\r\n" if "\r\n" in text else "\n"), text, count=1, flags=re.S)
        text = re.sub(r"^Version: (\d+\.\d+\.\d+)\.\d+(?=\r?$)", r"Version: 0.\1", text, flags=re.M)
        modules = _known(of["module"])
        text = re.sub(rf"^(### \[[ xX]\] )({modules})(?= )", r"\g<1>0.\2", text, flags=re.M)
        text = re.sub(r"(?<= \| depends: )[^|\r\n]+", lambda m: re.sub(rf"(?<![\d.])({modules})(?![\d.])", r"0.\1", m[0]), text)
    edge, end = r"(?<![\w.])", r"(?!\w|\.\d)"
    text = re.sub(rf"{edge}(v?)({_known(of['module'])})\.0\.0{end}", r"\g<1>0.\2.0", text)  # the tag of a module
    text = re.sub(rf"{edge}(v?)({_known(of['task'])}){end}", r"\g<1>0.\2", text)
    if RECORDS.fullmatch(name):
        text = re.sub(rf"{edge}(v?)({_known(of['feature'])}){end}", r"\g<1>0.\2", text)
    said = rf"\bmodules? |--id[ =]|\b(?:checks|reviews)/"
    text = re.sub(rf"({said})({_known(of['module'])}){end}", r"\g<1>0.\2", text, flags=re.I)
    return re.sub(rf"(\breleases/v)({_known(releases)})(?![\w.]*\d)", r"\g<1>0.\2", text)


def renumber(path, rm, *, dry=False):
    """Convert the records of a project. Returns what changed and the tags that could follow. `path` is info.md."""
    if rm.numbered:
        raise ValueError("The roadmap has the new numbers already.")
    begun = [m.id for m in rm.modules() if "signoff" not in m.fields and (m.done or any(d.done for d in rm.descendants(m.id)))]
    if begun:
        raise ValueError(f"Module {begun[0]} is in progress. Sign it off first, then change the numbers.")
    workflow = path.parent.parent
    root, docs = workflow.parent, workflow / "docs"
    if not dry and git(root, "status", "--porcelain", "--", "overlord"):
        raise ValueError("Commit the changes in overlord/ first, so that the new numbers can be undone.")
    releases = [f.name[1:] for f in (docs / "releases").glob("v*") if re.fullmatch(r"v\d+", f.name)]
    skipped = {docs / "map", docs / "releases"}  # generated, and finished
    files = [f for f in sorted(docs.rglob("*.md")) if not skipped & set(f.parents) and not f.is_symlink()] + [path]
    write = {}
    for file in files:
        old = file.read_bytes().decode("utf-8")
        new = _rewrite(file.relative_to(workflow).as_posix(), old, rm, releases)
        if new != old:
            write[file] = new
    names = {docs / folder / f"{m.id}.md": docs / folder / f"0.{m.id}.md" for folder in ("checks", "reviews") for m in rm.modules()}
    names.update({docs / "releases" / f"v{r}": docs / "releases" / f"v0.{r}" for r in releases})
    names = {old: new for old, new in names.items() if old.exists()}
    taken = [new.relative_to(root).as_posix() for new in names.values() if new.exists()]
    if taken:
        raise ValueError(f"{taken[0]} exists already.")
    local = set((git(root, "tag", "--list") or "").split())
    result = {
        "modules": len(rm.modules()), "changed": [f.relative_to(root).as_posix() for f in write],
        "renamed": [[a.relative_to(root).as_posix(), b.relative_to(root).as_posix()] for a, b in names.items()],
        "tags": [[f"v{m.id}.0.0", f"v0.{m.id}.0"] for m in rm.modules() if f"v{m.id}.0.0" in local],
    }
    if not dry:
        for file, text in write.items():
            Path(file).write_bytes(text.encode("utf-8"))
        for old, new in names.items():
            old.rename(new)
    return result
