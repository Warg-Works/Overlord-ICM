"""Settles Overlord's own records when two branches come together: the roadmap with its version, the cursor, logs and decisions.

Git compares lines. These records have items, fields and entries, so each is put together from the last common version and both sides.
What is no record of Overlord's is never touched: a conflict there stays one."""
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import subprocess

import codemap
import decisions
import durable
import intake
from project_files import git, left_out
import roadmap
from roadmap import ITEM, Roadmap
import spec

BOARD, INFO, GRAPH = "overlord/docs/roadmap.md", "overlord/tooling/info.md", "overlord/tooling/graph.md"
DESIGN, SPECIFICATION = decisions.RECORD, spec.file("").as_posix()
PAGES = re.compile(r"overlord/docs/map/[^/]+")  # made again afterwards
# Both sides add to these, and neither changes what stands there.
LOGS = re.compile(r"overlord/docs/(?:(?:checks|reviews|security)/[^/]+\.md|(?:session-notes|established-session-notes|handoff-log|feedback|flaky|issues|model-notes|auto-choices|"
                  r"test-results|validation-results|specification-reviews|cleaned)\.md|\.gitignore)")
# Git is meant to leave these out. The first ones are made again, and the time log is not.
ANEW, TIME = [f"overlord/docs/{name}" for name in ("status.html", "map/index.html", "step-brief.md", "pipeline-state.json")], "overlord/docs/time.md"
CURSOR, GROWING = "## Resume Cursor", re.compile(r"## (?:11\.|18\.|Decisions\b|Backlog\b|Log\b)")


def is_record(name):
    return name in (BOARD, INFO, GRAPH, DESIGN, SPECIFICATION) or bool(PAGES.fullmatch(name) or LOGS.fullmatch(name) or decisions.FILE.fullmatch(name))


def is_own_record(name):
    """Whether Overlord writes this file for itself. The project's documents, the plans and the decisions are none of these."""
    return name in (BOARD, INFO, GRAPH, TIME, *ANEW, "overlord/docs/handoff.md") or bool(PAGES.fullmatch(name) or LOGS.fullmatch(name))


def _lines(text):
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _changes(base, side):
    return [(a, b, side[c:d]) for tag, a, b, c, d in SequenceMatcher(None, base, side, autojunk=False).get_opcodes() if tag != "equal"]


def three_way(base, first, second, *, both=False):
    """(text, whether a conflict is left in it). With `both`, what the sides added at the same place stands there one after the other."""
    if first == second or second == base:
        return first, False
    if first == base:
        return second, False
    base, one, two = (_lines(text) for text in (base, first, second))
    left, right = _changes(base, one), _changes(base, two)
    out, at, conflict = [], 0, False
    while left or right:
        begin = min(side[0][0] for side in (left, right) if side)
        end, mine, theirs = begin, [], []
        while True:  # all changes that touch each other
            for side, taken in ((left, mine), (right, theirs)):
                while side and (side[0][0] < end or side[0][0] == begin or side[0][0] == side[0][1] == end and (mine or theirs)):
                    taken.append(side.pop(0))
                    end = max(end, taken[-1][1])
            if not any(side and side[0][0] < end for side in (left, right)):
                break
        out += base[at:begin]
        at = end

        def result(taken, begin=begin, end=end):
            lines, here = [], begin
            for a, b, new in taken:
                lines += base[here:a] + new
                here = b
            return lines + base[here:end]
        a, b = result(mine), result(theirs)
        old = base[begin:end]
        if not theirs or a == b:
            out += a
        elif not mine:
            out += b
        elif both and all("".join(part).startswith("".join(old)) for part in (a, b)):
            if a and not a[-1].endswith("\n"):
                a[-1] += "\n"
            out += a + b[len(old):]
        else:
            conflict = True
            out += ["<<<<<<< this first\n", *_ended(a), "=======\n", *_ended(b), ">>>>>>> and this\n"]
    return "".join(out + base[at:]), conflict


def _ended(lines):
    return [*lines[:-1], lines[-1].rstrip("\n") + "\n"] if lines else []


def _parts(text, modules=False):
    """The text in order as {name: part}: what stands below each "## " heading, and in the roadmap each module."""
    found, name = {}, ""
    for line, seen in zip(_lines(text), _lines(spec._hidden(text))):
        head = re.match(r"## .*\S", seen) or modules and re.match(r"### \[.\] (M\d+)\b", seen)
        if head:
            name = head[1] if head.re.groups else head[0]
            while name in found:
                name += " "
        found[name] = found.get(name, "") + line
    return found


def _by_parts(base, first, second, merge, modules=False):
    """(text, names of the parts that conflict)"""
    old, one, two = (_parts(text, modules) for text in (base, first, second))
    order = [name.rstrip("\n") for name in three_way(*("".join(f"{name}\n" for name in side) for side in (old, one, two)), both=True)[0].splitlines()]
    out, faults = [], []
    for name in dict.fromkeys([*(n for n in order if not n.startswith(("<<<<<<<", "=======", ">>>>>>>"))), *(n for n in one if n not in old), *(n for n in two if n not in old)]):
        sides = [side.get(name, "") for side in (old, one, two)]
        text, conflict = merge(name, *sides)
        if out and text and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(text)
        if conflict:
            faults.append(name.strip() or "the beginning")
    for name in old:  # one side took a part away that the other changed
        if (name in one) != (name in two) and (kept := one.get(name, two.get(name))) != old[name]:
            out.append(f"<<<<<<< one side changed this\n{kept}=======\n>>>>>>> and the other took it away\n")
            faults.append(name.strip())
    return "".join(out), faults


def _item(line):
    m = ITEM.match(line.rstrip("\n"))
    if not m:
        return None
    title, *fields = m["rest"].split(" | ")
    return m["prefix"], m["id"], {"": m["mark"] != " ", " title": title, **dict(f.partition(": ")[::2] for f in fields)}


def _same_items(base, first, second):
    """The three texts of a module, with each item that all of them have already put together field by field where that is clear."""
    old, one, two = ({i[1]: i for line in text.splitlines() if (i := _item(line))} for text in (base, first, second))
    lines = {}
    for name in old.keys() & one.keys() & two.keys():
        was, a, b = old[name][2], one[name][2], two[name][2]
        made = {}
        for key in dict.fromkeys([*a, *b]):
            values = was.get(key), a.get(key), b.get(key)
            if values[1] != values[2] and values[0] not in values[1:]:
                break
            value = values[2] if values[1] == values[0] else values[1]
            if value is not None:
                made[key] = value
        else:
            rest = [f"{k}: {v}" for k, v in made.items() if k not in ("", " title")]
            lines[name] = f"{old[name][0]}[{'x' if made[''] else ' '}] {name} " + " | ".join([made[" title"], *rest])
    put = lambda text: "".join(lines[i[1]] + "\n" if (i := _item(line)) and i[1] in lines else line for line in text.splitlines(keepends=True))  # noqa: E731
    return put(base), put(first), put(second)


def boards(base, first, second):
    """(the roadmap of both sides, the names of the parts that conflict). `first` is the side whose modules were there earlier."""
    def merge(name, old, one, two):
        if name.startswith("## ") or not name:
            return three_way(old, one, two, both=bool(GROWING.match(name)))
        new = [{i[1] for line in text.splitlines() if (i := _item(line))} for text in (old, one, two)]
        return three_way(*_same_items(old, one, two), both=not (new[1] & new[2]) - new[0])

    was = re.search(r"(?m)^Version: .*$", base)
    flat = [re.sub(r"(?m)^Released: .*\n", "", re.sub(r"(?m)^Version: .*$", was[0], text, count=1) if was else text) for text in (base, first, second)]
    text, faults = _by_parts(*flat, merge, modules=True)
    if not faults:
        rm = Roadmap.parse(text)
        roadmap.recount(rm, *(Roadmap.parse(side) for side in (base, first, second)))
        text = rm.render()
    return text, faults


def cursors(base, first, second, ours):
    """(info.md of both sides, conflicts). The cursor is the one of this branch."""
    cursor = _parts(ours).get(CURSOR, "")
    text, faults = _by_parts(*(intake.SHOWN.sub("", side) for side in (base, first, second)),
                             lambda name, *sides: (cursor, False) if name == CURSOR else three_way(*sides, both=bool(GROWING.match(name))))
    shown = intake.SHOWN.search(ours)
    return (text.rstrip("\n") + f"\n\n{shown[0].rstrip()}\n" if shown else text), faults


def graphs(base, first, second):
    """graph.md without the overview of the components, which is made again."""
    def bare(text):
        a, b = text.find(codemap.START), text.find(codemap.END)
        return text[:a] + codemap.START + "\n" + text[b:] if 0 <= a < b else text.rstrip() + f"\n\n{codemap.START}\n{codemap.END}\n"
    return _by_parts(bare(base), bare(first), bare(second), lambda name, *sides: three_way(*sides))


def documents(base, first, second):
    """The specification or the design record: both sides may add decisions and rows of the history."""
    return _by_parts(base, first, second, lambda name, *sides: three_way(*sides, both=bool(GROWING.match(name))))


def again(base, first, second, taken=()):
    """{ID: new ID} for decisions that both sides made under the same ID. The side that comes later gives way. `taken`: further IDs that are not free."""
    old, one, two = ({d.id: d for d in side} for side in (base, first, second))
    clash = [i for i in two if i in one and i not in old and (one[i].title, one[i].body) != (two[i].title, two[i].body)]
    free = max((int(i[2:]) for i in {*old, *one, *two, *taken}), default=0)
    return {i: f"D-{free + n}" for n, i in enumerate(sorted(clash, key=lambda i: int(i[2:])), 1)}


def renamed(text, names, heading="", own=False):
    """The text with the new IDs. A yes of the user goes on holding for its entry, also in the file of a decision (`own`)."""
    if not names:
        return text
    change = lambda words: re.sub(r"\bD-\d+\b", lambda m: names.get(m[0], m[0]), words)  # noqa: E731
    new = change(text)
    if heading or own:
        entries = (lambda words: [decisions.parsed(words, "")]) if own else lambda words: decisions._entries(words, heading)
        for before, after in zip(entries(text), entries(new)):
            new = new.replace(f"overlord:agreed {before.digest} ", f"overlord:agreed {after.digest} ")
    return new


MARKS = re.compile(r"^(?:<{7}|>{7}) ", re.M)


def _changed(root, base, side):
    return set((git(root, "diff", "--name-only", "--no-renames", "--relative", "-z", base, side) or "").split("\0")) - {""}


def of_this_computer(root):
    """{file: bytes} of what git is meant to leave out."""
    return {name: (root / name).read_bytes() for name in (*ANEW, TIME) if (root / name).is_file()}


def times(*logs):
    """The time log with the lines of all, each piece of work once and up to its latest end."""
    seen = {}
    for start, end, what in re.findall(r"^- (\S+) (\S+) (.+)$", "\n".join(logs), re.M):
        seen[start, what] = max(end, seen.get((start, what), ""))
    return re.split(r"^- ", next(filter(None, logs), ""), maxsplit=1, flags=re.M)[0] + "".join(f"- {start} {end} {what}\n" for (start, what), end in sorted(seen.items()))


def _leave_out(root, base, head, other, kept):
    """An older project can have in git what is meant to stay out, and it would conflict in every merge. What is made again goes out of git and stays in
    this folder as it was before the merge (`kept`, else as it is now). The time log stays in git with the lines of all, unless one side took it out."""
    was, mine, theirs = (set((git(root, "ls-tree", "--name-only", side, "--", *ANEW, TIME) or "").splitlines()) for side in (base, head, other))
    here = of_this_computer(root) if kept is None else kept
    words = lambda data: data.decode("utf-8", errors="replace").replace("\r\n", "\n")  # noqa: E731
    show = lambda side, name: git(root, "show", f"{side}:./{name}") or ""  # noqa: E731
    out = [name for name in ANEW if name in mine | theirs]
    if TIME in mine | theirs:
        durable.write(root / TIME, times(*(text.replace("\r\n", "\n") for text in (show(head, TIME), show(other, TIME), words(here.get(TIME, b""))))))
        if TIME in was - (mine & theirs):
            out.append(TIME)
        else:
            subprocess.run(["git", "add", "--force", "--", TIME], cwd=root, stdin=subprocess.DEVNULL, capture_output=True)
    if out:
        subprocess.run(["git", "rm", "--cached", "--quiet", "--force", "--ignore-unmatch", "--", *out], cwd=root, stdin=subprocess.DEVNULL, capture_output=True)
    for name in set(out) - {TIME}:
        own = here.get(name, b"")
        if own := show(head, name).encode("utf-8") if not own or MARKS.search(words(own)) else own:
            durable.write(root / name, own)
        else:
            (root / name).unlink(missing_ok=True)


def settle(root, head, other, *, head_first=False, kept=None):
    """Put the records of a merge in progress together and stage them. `head` and `other` are the commits that come together; the one that is
    not `first` gives way where both counted or numbered the same. Returns what was done."""
    base = (git(root, "merge-base", head, other) or "").split()
    if not base:
        raise ValueError("The two branches have no commit in common.")
    base, (first, second) = base[0], ((head, other) if head_first else (other, head))
    text = lambda side, name: (git(root, "show", f"{side}:./{name}") or "").replace("\r\n", "\n")  # noqa: E731
    ones, twos = _changed(root, base, first), _changed(root, base, second)
    standard = all(spec.MADE in text(side, SPECIFICATION) for side in (first, second))
    place, heading = (SPECIFICATION, r"11\.") if standard else (DESIGN, r"Decisions\b")
    changed = [{name for name in side if name == place or decisions.FILE.fullmatch(name)} for side in (ones, twos)]

    def logged(side, name):
        """The decision in a file as a commit has it, or None for a file of the project's own. One that neither side changed is the same in all, and only its ID counts."""
        if found := decisions.FILE.fullmatch(name):
            one = decisions.parsed(text(side, name) if name in changed[0] | changed[1] else f"# {found[1]}", found[1])
            return one if one.log else None

    def made(side):
        files = (git(root, "ls-tree", "--name-only", "-z", side, "--", f"{decisions.LOG}/") or "").split("\0")
        return decisions._entries(text(side, place), heading) + list(filter(None, (logged(side, name) for name in files)))
    names = again(*map(made, (base, first, second)), [file.stem for file in decisions._files(root)]) if all(changed) else {}
    faults, settled = {}, []
    before = decisions.filed(text(base, SPECIFICATION)) if standard else {}  # what the entries of section 11 are in files, where both sides moved them

    def put(name, new):
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        durable.write(file, spec.like(file, new))
        settled.append(name)

    moved = {name: f"{decisions.LOG}/{names[one.id]}.md" for name in twos if (one := logged(second, name)) and one.id in names}
    for name, new in moved.items():  # the later side's decision goes on under its new ID, and the file belongs to the first one
        if theirs := text(second, name):
            put(new, renamed(theirs, names, own=True))
            if mine := text(first, name):
                put(name, mine)
            else:
                subprocess.run(["git", "rm", "--quiet", "--force", "--ignore-unmatch", "--", name], cwd=root, stdin=subprocess.DEVNULL, capture_output=True)
    for name in sorted(ones & twos - moved.keys() | ({BOARD} if BOARD in ones | twos else set())):
        sides = [text(base, name) or before.get(name, ""), text(first, name), text(second, name)]
        if not is_record(name) or name == SPECIFICATION and not standard or decisions.FILE.fullmatch(name) and not (logged(first, name) and logged(second, name)):
            continue
        if PAGES.fullmatch(name):
            if mine := text(head, name):
                put(name, mine)
            else:
                subprocess.run(["git", "rm", "--quiet", "--force", "--ignore-unmatch", "--", name], cwd=root, stdin=subprocess.DEVNULL, capture_output=True)
            continue
        if not all(sides[1:]):
            continue  # one side deleted it: git says so
        sides[2] = renamed(sides[2], names, heading if name == place else "", own=bool(decisions.FILE.fullmatch(name)))
        if name == BOARD:
            new, wrong = boards(*sides)
        elif name == INFO:
            new, wrong = cursors(*sides, text(head, name))
        elif name == GRAPH:
            new, wrong = graphs(*sides)
        elif name in (DESIGN, SPECIFICATION):
            new, wrong = documents(*sides)
        else:
            new, conflict = three_way(*sides, both=True)
            wrong = ["a line that both changed"] if conflict else []
        put(name, new)
        if wrong:
            faults[name] = wrong
    if names:
        for name in sorted(twos - ones - moved.keys()):
            if name.endswith(".md") and (root / name).is_file() and (new := renamed(old := spec.read(root / name), names, own=bool(decisions.FILE.fullmatch(name)))) != old:
                put(name, new)
    if standard and SPECIFICATION in settled and SPECIFICATION not in faults and (own := [d for d in decisions.read(root) if d.log]):
        put(SPECIFICATION, decisions.listed(spec.read(root / SPECIFICATION), own, merged=True))
    if staged := [name for name in settled if name not in faults]:
        subprocess.run(["git", "add", "--", *staged], cwd=root, stdin=subprocess.DEVNULL, capture_output=True)
    _leave_out(root, base, head, other, kept)
    named = re.compile(rf"\b(?:{'|'.join(names) or '(?!)'})\b")
    rest = twos - set(settled)
    if names and left_out(root):  # its records are in no commit, and can name a decision of either side
        rest |= {file.relative_to(root).as_posix() for file in (root / "overlord/docs").rglob("*.md")}
    also = [name for name in sorted(rest) if names and (root / name).is_file() and (root / name).stat().st_size < 1_000_000 and named.search(spec.read(root / name))]
    return {**({"new_ids": names} if names else {}), **({"still_named_in": also} if also else {}), **({"faults": faults} if faults else {})}


def conflicts(root, left=()):
    """{file: why} for what still has to be put together by hand. `left`: the files in which `settle` left a conflict."""
    open_ones = (git(root, "diff", "--name-only", "--diff-filter=U", "--relative", "-z") or "").split("\0")
    found = {name: "git could not merge it" for name in open_ones if name}
    for name in dict.fromkeys((BOARD, INFO, GRAPH, DESIGN, SPECIFICATION, *left)):
        if (root / name).is_file() and MARKS.search(spec.read(root / name)):
            found[name] = "both sides changed the same words"
    return found


def once(root, key, do):
    """What `do` returns, which runs once for each merge: somebody may have corrected its result by hand since."""
    note = Path(root) / (git(root, "rev-parse", "--git-path", "overlord-merge") or "").strip()
    try:
        seen = json.loads(note.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    if seen.get("merge") != key:
        seen = {"merge": key, "done": do()}
        durable.write(note, json.dumps(seen))
    return seen["done"]
