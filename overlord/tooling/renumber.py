"""Give the work of a project from before v0.7.1 its own names, 5.27.9 becomes M27.9, and count its version from what is finished."""
import json
import re

import durable
import private
from project_files import git
from roadmap import FIX, Roadmap, letters
import versions as numbers
from unsaved import unsaved

EXPLAINED = """<!--
Work has names: milestones A to Z, then AA, AB; modules M1, M2; features M1.1; tasks M1.1.1. A name never changes and says nothing about the version.
Module:  ### [ ] M<N> <title> | depends: <names or none>
Feature: - [ ] M<N>.F F <title>
Task:      - [ ] M<N>.F.K T <title> | test: <path>
Evaluation:  - [ ] M<N>.F.K E <title> | report: <path>   (a comparison ending in a decision the user approves; no test:)
Optional feature field: look: empty, filled, dark, small window   (what the user sees; the check saves one picture of each, and the agent looks at them)
Module field, with a specification: covers: FR-1, NFR-2   (the requirements that it builds)
Module field, at technical: parts: jobs, api   (the parts of section 7 that it builds; their proofs have to pass)
Optional field of a feature or task: issue: 12   (the reported issue on GitHub that it takes care of; it is answered and closed after the merge into dev)
Optional module field: platforms: win32, linux   (sys.platform names; the module needs a passing check from each)
Modules tested together stand under one heading `## Milestone <letters> <title>`. The last one, the final checking of everything, is `## Milestone Omega <title>`.
All milestones stand here from the first design on. One whose turn has not come has only its heading and below it one line: what one can do when it is finished.
N goes on over milestones. A defect in a module that is signed off becomes a feature of that module, titled `F Fix: <problem>`.

Versions follow Semantic Versioning (semver.org). Each milestone is a release, MAJOR.MINOR.PATCH, given at its handoff. It raises MINOR,
PATCH with `| fixes` after its title (it only repairs), MAJOR with `| breaks: D-<n>` (that decision changes what users have, and waits for their yes; below 1.0.0 MINOR).
Omega is 1.0.0. `| release: <version>` is a version that the user chose. Each signed-off module, and each fix after a signoff, is a pre-release
of the release that it goes into: 0.4.0-1, 0.4.0-2, then 0.4.0. Version is the latest of them, Released the last release. Versions from before v0.13 stay as they are.
Only `work.py` ticks a box, writes evidence fields and changes the versions.
Evidence fields: gate: <id> | gate-<platform>: <id> | red: <id> green: <id> | decided: <date> | signoff: <date> | version: <its pre-release>
Written by `work.py wait`: waits: <user, outside or a name> since <date>: <why> | answer: <the question and what the user said> | merged: <date>
| unseen: <date>: <what changed for people, with both pictures; the release waits until the user saw it>. Several are parted by “ // ”.
A repair in the Backlog that the user agreed to ends with (agreed): it is done when everything else waits.
Also written by tools: planned: <date> | was: <its number before v0.7.1>
-->"""
# Records that speak about features by their number. Elsewhere three numbers are more often the version of a library.
RECORDS = re.compile(r"docs/(?:modules|reviews)/.+|docs/(?:roadmap|handoff-log|handoff|feedback|session-notes|established-session-notes)\.md|tooling/info\.md")


def _known(ids):
    return "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True)) or "(?!)"


def _names(rm):
    """{old ID: new name}. A module that only holds fixes of finished modules gives them back, so it counts as not begun."""
    names, modules = {}, {}
    for module in rm.modules():
        name = "M" + module.id.rpartition(".")[2]
        if name in modules:
            raise ValueError(f"{module.id} and {modules[name].id} would both become {name}. Give one of them another number first.")
        modules[name] = module
        names.update({i.id: name + i.id[len(module.id):] for i in [module, *rm.descendants(module.id)]})
    for module in modules.values():
        features = rm.children(module.id)
        targets = [modules.get(m[1]) if (m := re.match(r"(?:F )?Fix (M\d+)\b", f.title)) else None for f in features]
        if module.done or not all(t and "signoff" in t.fields for t in targets):
            continue
        for feature, target in zip(features, targets):
            taken = [int(n.split(".")[1]) for n in names.values() if re.match(rf"{names[target.id]}\.\d+$", n)]
            name = f"{names[target.id]}.{max(taken, default=0) + 1}"
            names.update({i.id: name + i.id[len(feature.id):] for i in [feature, *rm.descendants(feature.id)]})
    return names


def _roadmap_text(text, rm, names):
    """The roadmap with names, lettered milestones, and moved fixes below the module that they repair."""
    lines, home, at, number = text.replace("\r\n", "\n").split("\n"), {}, {i.line: i for i in rm.items.values()}, 0
    last = max((i.line for i in rm.modules()), default=0)
    out = []
    for n, line in enumerate(lines):
        item = at.get(n)
        if item:
            name = names[item.id]
            title = item.title.removeprefix(f"{name} ") if item.kind == "module" else item.title
            line = line.replace(f"{item.id} {item.title}", f"{name} {title}", 1)
            if item.kind == "module" and "signoff" not in item.fields and any(i.done and names[i.id].startswith(f"{name}.") for i in rm.descendants(item.id)):
                line += f" | was: {item.id}"  # earlier commits name it so
            line = re.sub(r"(?<= \| depends: )[^|]+", lambda m: re.sub(r"[\d.]+", lambda d: names.get(d[0], d[0]), m[0]), line)
            if item.kind != "module" and name.split(".")[0] != names[rm.module_of(item.id)]:
                home.setdefault(name.split(".")[0], []).append(line)
                continue
        elif (named := re.match(r"## Milestone\b[ :]*(.*)", line)) and not named[1].startswith("Omega"):
            inside = next((m for m in lines[n + 1:] if m.startswith(("## ", "### "))), "").startswith("### ")
            if inside or n > last:  # an empty one between others gets no letter
                number += 1
                title = named[1] if re.match(rf"{letters(number)}\b", named[1]) else f"{letters(number)} " + re.sub(r"^\d+\b[ :.–—-]*", "", named[1])
                line = f"## Milestone {title}".rstrip()
        out.append(line)
    for module, moved in home.items():
        start = next(n for n, line in enumerate(out) if re.match(rf"### \[.\] {module} ", line))
        end = next((n for n in range(start + 1, len(out)) if re.match(r"##", out[n])), len(out))
        while not out[end - 1].strip():
            end -= 1
        out[end:end] = moved
    text = re.sub(r"<!--\nItem ID = .*?-->", lambda _: EXPLAINED, "\n".join(out), count=1, flags=re.S)
    return re.sub(r"^Version: .*$", "Version: 0.0.0", text, count=1, flags=re.M)


def _count(rm, groups, handed, full=0):
    """Set the version of every finished module and of the project, as if all had been counted from the beginning.

    `groups` says for each module after how many releases and milestones it was built, which its old number began with.
    A module that comes before another group was handed over with its group, and the last ones too when `handed`:
    as full release number `full` if that is more than its old number says. A repair of a finished module counts after them all.
    """
    modules = rm.modules()
    rm.version = rm.released = "0.0.0"
    for item in rm.items.values():
        item.fields.pop("version", None)
    for module in (m for m in modules if "signoff" in m.fields):
        if module.fields["signoff"] == "baseline":  # it was there before Overlord
            rm.version = rm.released = numbers.highest(rm.released, f"{groups[module.id]}.0")
            continue
        release = numbers.following(f"{groups[module.id]}.0", top=numbers.highest(rm.version, rm.released))
        rest = modules[modules.index(module) + 1:]
        last = groups[rest[0].id] != groups[module.id] if rest else handed
        if last and not rest and full > numbers.parse(release)[0]:
            release = f"{full}.0.0"
        module.fields["version"] = rm._next(release)
        if last:
            rm.version = rm.released = release
    for fix in (f for m in modules if "signoff" in m.fields for f in rm.children(m.id) if f.done and "version" not in f.fields and FIX.match(f.title)):
        fix.fields["version"] = rm.count_fix()


def _rewrite(name, text, names, kinds, versions, releases):
    """The text of one document with the names. Plain numbers that only look like a module stay as they are."""
    new = lambda m: m[1] + names[m[2]]  # noqa: E731
    if name.startswith("docs/checks/") or name == "docs/test-results.md":  # evidence: only its items and the heading, never the output of a test
        text = re.sub(rf'("item":\s*")({_known(names)})(?=")', new, text)
        text = re.sub(r'"red":\s*\[[^\]]*\]', lambda m: re.sub(rf'(")({_known(names)})(?=")', new, m[0]), text)
        return re.sub(rf"^(# Checks for module )({_known(kinds['module'])})(?=\s*$)", new, text, count=1, flags=re.M)
    edge, end = r"(?<![\w.])", r"(?!\w|\.\d)"
    items = [*kinds["task"], *(kinds["feature"] if RECORDS.fullmatch(name) else ())]
    # In one pass, so that a new version is never taken for an old number.
    found = re.compile(rf"{edge}(?:(?P<tag>v?(?:{_known(versions)}))|v?(?P<item>{_known(items)})){end}"
                       rf"|(?P<said>\bmodules? |--id[ =]|\b(?:checks|reviews)/)(?P<module>{_known(kinds['module'])}){end}"
                       rf"|(?P<path>\breleases/v)(?P<release>{_known(releases)})(?![\w.]*\d)", re.I)

    def change(m):
        if m["tag"]:
            return ("v" if m["tag"][0] == "v" else "") + versions[m["tag"].lstrip("v")]
        if m["item"]:
            return names[m["item"]]
        return m["said"] + names[m["module"]] if m["said"] else f"{m['path']}0.{m['release']}"
    return found.sub(change, text)


def _evidence(docs, rm, names, read):
    """{log: text} where the checks of moved features stand in the log of their new module, after what it has. Order is part of the evidence."""
    logs = {}
    for module in rm.modules():
        moved = {i.id: rm.module_of(next(old for old, new in names.items() if new == names[i.id].split(".")[0]))
                 for i in rm.descendants(module.id) if names[i.id].split(".")[0] != names[module.id]}
        log = docs / "checks" / f"{module.id}.md"
        if not moved or not log.is_file():
            continue
        text = log.read_bytes().decode("utf-8").replace("\r\n", "\n")
        full = {record["id"]: record for record in read(text)}
        stay = []
        for part in re.split(r"(?m)^(?=- \*\*(?:Passed|Failed|Looked)\*\* · )", text):
            mark = re.search(r"(?m)^<!-- overlord-check (.+) -->$", part)
            record = full.get(json.loads(mark[1]).get("id")) if mark else None
            if record:  # in full, since the one that it builds on may go elsewhere
                part = part.replace(mark[1], json.dumps(private.record(record), separators=(",", ":"), ensure_ascii=False).replace("--", "\\u002d\\u002d"), 1)
            target = moved.get(record.get("item")) if record else None
            if target:
                home = docs / "checks" / f"{target}.md"
                before = logs.get(home) or (home.read_bytes().decode("utf-8").replace("\r\n", "\n") if home.is_file() else f"# Checks for module {target}\n")
                logs[home] = before.rstrip() + "\n\n" + part.strip() + "\n"
            else:
                stay.append(part)
        logs[log] = "".join(stay).rstrip() + "\n"
    return logs


def renumber(path, rm, read, *, dry=False, handed=False):
    """Convert the records of a project. Returns what changed and the tags that could follow. `path` is info.md.

    `read` returns the checks of a log, and `handed` says that everything finished was handed over.
    """
    if rm.named:
        raise ValueError("The work in the roadmap has its names already.")
    workflow = path.parent.parent
    root, docs = workflow.parent, workflow / "docs"
    if not dry and (changed := unsaved(root, "overlord/docs", "overlord/tooling/info.md")):  # nothing else is written here
        raise ValueError(f"Commit {', '.join(changed[:8])}{' and others' if len(changed) > 8 else ''} first, so that the new names can be undone.")
    names, modules = _names(rm), rm.modules()
    kinds = {kind: [i.id for i in rm.items.values() if i.kind == kind] for kind in ("module", "feature", "task")}
    short = modules[0].id.count(".") == 1  # from before v0.7, when the first number counted milestones
    board = docs / "roadmap.md"
    old_board = board.read_bytes().decode("utf-8")
    new = Roadmap.parse(_roadmap_text(old_board, rm, names))
    groups = {names[m.id]: f"0.{m.id.split('.')[0]}" if short else m.id.rpartition(".")[0] for m in modules}
    _count(new, groups, handed and all("signoff" in m.fields for m in modules), 0 if short else int((rm.version or "0").split(".")[0]))
    logs = _evidence(docs, rm, names, read)
    versions = {}
    for module in modules:
        version = new.items[names[module.id]].fields.get("version")
        for tag in (f"{module.id}.0.0", f"0.{module.id}.0") if short else (f"{module.id}.0",):
            if version:
                versions[tag] = version
    releases = [f.name[1:] for f in (docs / "releases").glob("v*") if re.fullmatch(r"v\d+", f.name)]
    skipped = {docs / "map", docs / "releases"}  # generated, and finished
    files = [f for f in sorted(docs.rglob("*.md")) if not skipped & set(f.parents) and not f.is_symlink() and f != board] + [path]
    nl = "\r\n" if "\r\n" in old_board else "\n"
    write = {board: new.render().replace("\n", nl)}
    for file in files:
        old = file.read_bytes().decode("utf-8")
        text = logs[file].replace("\n", "\r\n" if "\r\n" in old else "\n") if file in logs else old
        text = _rewrite(file.relative_to(workflow).as_posix(), text, names, kinds, versions, releases)
        if text != old:
            write[file] = text
    for file in logs.keys() - write.keys():  # a module that had no checks of its own until now
        if not file.exists():
            write[file] = _rewrite(file.relative_to(workflow).as_posix(), logs[file], names, kinds, versions, releases)
    moves = {docs / folder / f"{m.id}.md": docs / folder / f"{names[m.id]}.md" for folder in ("checks", "reviews") for m in modules}
    moves.update({docs / "releases" / f"v{r}": docs / "releases" / f"v0.{r}" for r in releases})
    moves = {old: to for old, to in moves.items() if old.exists() or old in write}
    taken = [to.relative_to(root).as_posix() for to in moves.values() if to.exists()]
    if taken:
        raise ValueError(f"{taken[0]} exists already.")
    local = set((git(root, "tag", "--list") or "").split())
    result = {
        "version": new.version, "modules": len(modules), "changed": [f.relative_to(root).as_posix() for f in write],
        "moved": [[old, name] for old, name in names.items() if name.split(".")[0] != names[rm.module_of(old)]],
        "renamed": [[a.relative_to(root).as_posix(), b.relative_to(root).as_posix()] for a, b in moves.items()],
        "tags": [[f"v{old}", f"v{to}"] for old, to in versions.items() if f"v{old}" in local and old != to],
    }
    if not dry:
        for file, text in write.items():
            durable.write(file, text)
        for old, to in moves.items():
            old.rename(to)
    return result
