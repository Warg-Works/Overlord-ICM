"""The decisions of a project. They stand in two places, and both are read in every project: section 11 of the specification has entries, "### D-1 <title>"
(without a specification: "## Decisions" in the design record), and docs/specification/decisions/ has files, D-1.md, each with a line in section 11.
Nothing is decided from those lines.

An entry that a module made names it ("Module: M5."). Unless it says "Ask the user: no", it waits for the user's yes."""
from collections import Counter
from dataclasses import dataclass
from datetime import date
import hashlib
from itertools import groupby
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote

import durable
from project_files import project_files
import roadmap
import spec

RECORD = "overlord/docs/design-record.md"
LOG = "docs/specification/decisions"
FILE = re.compile(rf"{LOG}/(D-\d+)\.md")
LINE = re.compile(r"^( {0,3}[-*+][ \t]+)\[(D-\d+)\]\(specification/decisions/\2\.md\):")
# Any line, row or heading that begins with the link to one decision, and not with links to several.
LISTED = re.compile(r"^[ \t]*(?:[-*+][ \t]+|\d+[.)][ \t]+|\|[ \t]*|#{3,6}[ \t]+)[*_]{0,3}\[[^\]]*\]\(<?(?:\./)?specification/decisions/(D-\d+)\.md>?\)(?![^\[\]:|]{0,8}\[)")
REPLACES = re.compile(r", replaced by D-\d+(?:, D-\d+)*$")  # behind the title in such a line
ENTRY = re.compile(r"^###[ \t]+(D-\d+)\b[:.]?[ \t]*(.*?)[ \t]*$", re.M)
IDS = r"(D-\d+(?:(?:[ \t]*,[ \t]*|[ \t]+and[ \t]+)D-\d+)*)"
REPLACED = re.compile(rf"\bReplaced by:?[ \t]*{IDS}\.?")
AGREED = re.compile(r"^.*<!-- overlord:agreed (\w+) -->.*$", re.M)
PARTS = {"problem": r"\bProblem\b", "choice": r"\bChoice\b", "what was rejected, and why": r"\bRejected\b", "cost": r"\bCost\b", "when to look at it again": r"\bLook at it again\b"}


@dataclass
class Decision:
    id: str
    title: str
    body: str
    end: int  # where the entry ends in its document
    file: Path = None  # its own file, or None when it stands in the document
    log: bool = False  # whether that file begins with "# D-1 <title>": others are read too, but they may be the project's own and are not listed or numbered again

    @property
    def module(self):
        found = re.search(r"^[ \t]*(?:[-*][ \t]+)?\**Module\**:?\**[ \t]*(M\d+)\b", self.body, re.M)
        return found[1] if found else ""

    @property
    def replaces(self):
        return [i for m in re.finditer(rf"\bReplaces:?[ \t]*{IDS}", self.body) for i in re.findall(r"D-\d+", m[1])]

    @property
    def replaced_by(self):
        return [i for m in REPLACED.finditer(self.body) for i in re.findall(r"D-\d+", m[1])]

    @property
    def digest(self):
        """What a yes of the user holds for: the entry without what is added to it later."""
        said = REPLACED.sub("", AGREED.sub("", f"{self.title}\n{self.body}"))
        return hashlib.sha256(" ".join(said.split()).encode()).hexdigest()[:8]

    breaks: bool = False  # a milestone of the roadmap names it with "| breaks:": a release that changes what users have

    @property
    def section(self):
        """The section of assignments.md whose approval holds for it: the plan of its module, or the design."""
        return "3-plan" if self.module else "2.6"

    @property
    def dangerous(self):
        """What `risky` waits for: a break, or an entry about stored data, security, the network, money, deleting or a public interface."""
        return self.breaks or bool(roadmap.RISKY.search(f"{self.title}\n{self.body}"))

    @property
    def waits(self):
        """Whether the user still has to agree. An entry that does not say whether to ask them waits too, and one that a breaking release names always."""
        return bool((self.module or self.breaks) and not self.replaced_by and (self.breaks or not re.search(r"\bAsk the user\**:?\**[ \t]*no\b", self.body, re.I))
                    and self.digest not in AGREED.findall(self.body))

    @property
    def name(self):
        """Its title without links."""
        return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", self.title)

    @property
    def line(self):
        """Its line in section 11, when it has a file."""
        return f"- [{self.id}](specification/decisions/{self.id}.md): {self.name}" + (f", replaced by {', '.join(self.replaced_by)}" if self.replaced_by else "")

    @property
    def short(self):
        """One line for a brief or a summary."""
        choice = re.search(r"\bChoice\**:?\**[ \t]*(.+)", self.body)
        return f"{self.id} {self.title}" + (f" (replaces {', '.join(self.replaces)})" if self.replaces else "") + (f": {choice[1].strip()[:240]}" if choice else "")


def document(root):
    return spec.file(root) if spec.exists(root) else Path(root) / RECORD


def place(root):
    """What to call the place where a new decision goes."""
    if not spec.exists(root):
        return f"“## Decisions” in {RECORD}"
    return "section 11 of docs/specification.md" if re.search(r"^Level:[ \t]*prototype\b", spec.read(spec.file(root)), re.M | re.I) else f"{LOG}/ (one file each)"


def _section(text, heading):
    """(begin, end) of the part below this heading, or None."""
    seen = spec._hidden(text)
    found = re.search(rf"^## {heading}[^\n]*$", seen, re.M)
    if not found:
        return None
    following = re.compile(r"^## ", re.M).search(seen, found.end())
    return found.end(), following.start() if following else len(text)


def _entries(text, heading):
    bounds = _section(text, heading)
    if not bounds:
        return []
    begin, end = bounds
    heads = list(ENTRY.finditer(spec._hidden(text), begin, end))
    stops = [h.start() for h in heads[1:]] + [end]
    return [Decision(h[1], text[h.start(2):h.end(2)], text[h.end():stop].strip("\n"), h.end() + len(text[h.end():stop].rstrip())) for h, stop in zip(heads, stops)]


def _files(root):
    """The files of the log, in the order of their numbers."""
    return sorted((file for file in (Path(root) / LOG).glob("D-*.md") if FILE.fullmatch(f"{LOG}/{file.name}") and file.is_file()), key=lambda file: int(file.stem[2:]))


def _others(root):
    """[(name, number, Decision)] of the texts in that folder with another name that may be meant as a decision: they name a module as one does, or have nearly the
    name of one. A README, a template, a copy, or an old one that was replaced is none."""
    folder, known, found = Path(root) / LOG, {one.digest for one in read(root)}, []
    for file in sorted(folder.rglob("*")) if folder.is_dir() else ():
        inner = file.relative_to(folder)
        if FILE.fullmatch(f"{LOG}/{inner.as_posix()}") or any(part.startswith(".") for part in inner.parts) or file.suffix.lower() not in (".md", ".markdown", ".mdx", ".txt") or not file.is_file():
            continue
        try:
            one = parsed(text := spec.read(file), "")
        except OSError:  # one that the user may not read
            continue
        if one.replaced_by or one.digest in known or one.title.startswith("D-<"):
            continue
        if one.module or len(inner.parts) == 1 and re.match(r"D-\d", file.name):
            number = re.search(r"^#+[ \t]+D-(\d+)\b", spec._hidden(text), re.M) or re.match(r"D-(\d+)(?!\d)", file.stem, re.I)
            found.append((file.relative_to(root).as_posix(), number[1] if number else "", one))
    return found


def misnamed(root, module):
    """What to do about a decision of this module that waits for the user and that nobody would read for its name, or ""."""
    known = {(int(one.id[2:]), one.module) for one in read(root)}
    for name, number, one in _others(root):
        if one.module == module and one.waits and (int(number or 0), module) not in known:
            right = f"D-{number}" if number and int(number) not in dict(known) else following(root)
            return f"{name} is not read as a decision. Name it {LOG}/{right}.md, or move it out of that folder when it is none."
    return ""


def hints(root):
    """What `spec` says about the decisions, one line for each kind."""
    said, (inside, filed) = [stale(root)], ({int(one.id[2:]) for one in read(root) if bool(one.file) == own} for own in (False, True))
    if twice := sorted(inside & filed):
        said.append(f"{', '.join(f'D-{number}' for number in twice)} stand{'s' * (len(twice) == 1)} twice, in section 11 and in {LOG}/, with different words. Keep one, or give the later one the next free ID, {following(root)}.")
    if names := [name for name, _, _ in _others(root)]:
        said.append(f"{', '.join(names[:3])}{f' and {len(names) - 3} more' if len(names) > 3 else ''} {'is' if len(names) == 1 else 'are'} not read as {'a decision' if len(names) == 1 else 'decisions'}. "
                    f"One is named D-<number>.md and stands directly in {LOG}/.")
    return [one for one in said if one]


def parsed(text, name, file=None):
    """The decision in the text of a file. The name of the file is its ID."""
    head = re.search(r"^#[ \t]+(?:(D-\d+)\b[:.]?[ \t]*)?(.*?)[ \t]*$", spec._hidden(text), re.M)
    return Decision(name, text[slice(*head.span(2))] if head else "", text[head.end() if head else 0:].strip("\n"), len(text.rstrip()), file, bool(head and head[1] == name))


def read(root):
    """All decisions. One that stands in both places with the same words counts once: as the one that was agreed to, or else as the file."""
    doc = document(root)
    found = _entries(spec.read(doc), r"11\." if spec.exists(root) else r"Decisions\b") if doc.is_file() else []
    found += [parsed(spec.read(file), file.stem, file) for file in _files(root)]
    board = Path(root) / "overlord" / "docs" / "roadmap.md"
    breaking = set(re.findall(r"(?m)^## .*\| *breaks: *(D-\d+)", board.read_text(encoding="utf-8"))) if board.is_file() else set()
    for one in found:
        one.breaks = one.id in breaking
    same = lambda a, b: bool(a.file) != bool(b.file) and int(a.id[2:]) == int(b.id[2:]) and (a.digest, a.replaced_by) == (b.digest, b.replaced_by)  # noqa: E731
    return [one for one in found if not any(same(one, other) and (other.waits, not other.file) < (one.waits, not one.file) for other in found)]


def following(root):
    """The next free ID."""
    return f"D-{max((int(d.id[2:]) for d in read(root)), default=0) + 1}"


def lacking(root, entry):
    """What an entry that a module made does not say yet, or ""."""
    problems = []
    if missing := [name for name, word in PARTS.items() if not re.search(word, entry.body)]:
        problems.append(f"{entry.id} does not say: {', '.join(missing)}")
    if spec.exists(root):
        text = spec.read(document(root))
        bounds = _section(text, r"18\.")
        if not bounds or not re.search(rf"\b{entry.id}\b", text[slice(*bounds)]):
            problems.append(f"section 18 has no row that names {entry.id}")
    return "; ".join(problems)


def faults(root, judged):
    """Where the references between decisions do not fit, for those that a module in `judged` made or that such a one touches."""
    entries, problems = read(root), []
    by_id = {}
    for one in entries:
        by_id.setdefault(one.id, []).append(one)
    ours = lambda *ids: any(d.module in judged for i in ids for d in by_id.get(i, ()))  # noqa: E731
    for i, found in by_id.items():
        problems += [f"{LOG}/{i}.md does not begin with “# {i} <title>”" for one in found if one.file and not one.log and one.module in judged]
        if sum(not one.file for one in found) > 1 and ours(i):
            problems.append(f"{i} stands twice: give the later one the next free ID")
    for one in entries:
        for old in one.replaces:
            if ours(one.id, old) and old not in by_id:
                problems.append(f"{one.id} replaces {old}, which does not exist")
            elif ours(one.id, old) and not any(one.id in d.replaced_by for d in by_id[old]):
                problems.append(f"{one.id} replaces {old}, which does not say “Replaced by {one.id}”")
        for new in one.replaced_by:
            if ours(one.id, new) and new not in by_id:
                problems.append(f"{one.id} is replaced by {new}, which does not exist")
            elif ours(one.id, new) and not any(one.id in d.replaces for d in by_id[new]):
                problems.append(f"{one.id} is replaced by {new}, which does not say “Replaces {one.id}”")
    return problems


def undecided(root):
    """Why work has to wait for the user's yes to a decision, or ""."""
    waiting = list(dict.fromkeys(d.id for d in read(root) if d.waits))
    if not waiting:
        return ""
    return (f"{', '.join(waiting)} wait{'s' * (len(waiting) == 1)} for the user: it changes what they get, or is costly to undo. Run work.py spec, show them the "
            "entry and what it replaces, and after their yes run work.py spec --approved.")


def asks(one, approvals):
    """Whether this entry waits for the user, by the approval of its section: always with user, with risky when it is dangerous."""
    approval = approvals.get(one.section, "user")
    return one.waits and (approval == "user" or approval == "risky" and one.dangerous)


def settle(root, approvals):
    """Approve, as the agent, each entry that waits only for the agent: its section's approval does not ask. Returns [{id, section, approval}]."""
    free = [d for d in read(root) if d.waits and not asks(d, approvals)]
    if not free:
        return []
    for doc, text in _marked(root, free, lambda one: f"Approved by the agent on {date.today()} (approval of {one.section} is {approvals[one.section]}): its choice stands."):
        durable.write(doc, text)
    return [{"id": d.id, "section": d.section, "approval": approvals[d.section]} for d in free]


def agree(root):
    """[(document, text)] with the user's yes in each entry that waited for it."""
    return _marked(root, [d for d in read(root) if d.waits], lambda one: f"Agreed by the user on {date.today()}.")


def _marked(root, entries, words):
    """[(document, text)] with these words and the mark below each of the entries."""
    made = {}
    for one in sorted(entries, key=lambda d: -d.end):
        doc = one.file or document(root)
        text = made.get(doc) or spec.read(doc)
        made[doc] = f"{text[:one.end]}\n{words(one)} <!-- overlord:agreed {one.digest} -->{text[one.end:]}"
    return [(doc, spec.like(doc, text)) for doc, text in made.items()]


def listed(text, entries, merged=False):
    """The specification with a line in section 11 for each of these decisions, which have files, unless the section has it already in some form. What somebody wrote
    stays as it is and where it is: only the end of a line exactly as it is made here changes, when the decision is replaced. `merged`: two branches added such lines."""
    bounds, there = _section(text, r"11\."), {one.id for one in _entries(text, r"11\.")}
    entries = [one for one in entries if one.id not in there]
    if not bounds or not entries:
        return text
    raw, seen, by_id = text[slice(*bounds)].split("\n"), spec._hidden(text)[slice(*bounds)].split("\n"), {one.id: one for one in entries}
    made = lambda m, line: m[2] in by_id and REPLACES.sub("", line[m.end(1):].rstrip()) == REPLACES.sub("", by_id[m[2]].line[2:])  # noqa: E731
    lines, ends = list(raw), {}  # {line of the list: where what stands below it ends}
    for n, bare in enumerate(seen):
        if m := LINE.match(bare):
            if made(m, bare) and bare[m.end(1):].rstrip() != by_id[m[2]].line[2:]:
                lines[n] = m[1] + by_id[m[2]].line[2:]
            ends[n] = n + 1
            for later in range(n + 1, len(seen)):
                if raw[later].strip():
                    if not raw[later].startswith((" ", "\t")) or LINE.match(seen[later]):
                        break
                    ends[n] = later + 1
    number = {n: int(LINE.match(seen[n])[2][2:]) for n in ends}
    if merged:  # lines that follow each other, exactly as they are made: each once, in the order of their numbers
        plain, drop = [n for n in ends if ends[n] == n + 1 and lines[n].startswith("- ") and made(LINE.match(seen[n]), seen[n])], set()
        for _, run in groupby(enumerate(plain), lambda pair: pair[1] - pair[0]):
            run = [n for _, n in run]
            new = sorted({lines[n] for n in run}, key=lambda line: int(LINE.match(line)[2][2:]))
            for n, line in zip(run, [*new, *[None] * (len(run) - len(new))]):
                lines[n] = line
        drop = {n for n in plain if lines[n] is None}
        if drop or any(lines[n] != raw[n] for n in plain):
            return listed(text[:bounds[0]] + "\n".join(line for n, line in enumerate(lines) if n not in drop) + text[bounds[1]:], entries)
    have, put = {m[1] for bare in seen if (m := LISTED.match(bare))}, {}  # {where: [new lines]}
    for one in (one for one in entries if one.id not in have):
        before = [n for n in ends if number[n] < int(one.id[2:])]
        flat = [n for n in ends if not raw[n].startswith((" ", "\t"))]
        if ends:
            at = ends[before[-1]] if before else flat[0] if flat and flat[0] == min(ends) else ends[max(ends)]
            sign = raw[before[-1] if before else min(ends)].strip()[0]
            gap = [""] if before and any(not raw[n].strip() for n in range(before[-1], at)) and at not in put else []
            put.setdefault(at, []).extend([*gap, f"{sign} {one.line[2:]}"])
        else:  # the first ones, before the first heading in the section
            at = next((n for n, bare in enumerate(seen) if n and re.match(r"#{3,6}[ \t]", bare)), len(raw))
            while at > 1 and not raw[at - 1].strip():
                at -= 1
            put.setdefault(at, [""]).append(one.line)
    if len(raw) in put and not ends:
        put[len(raw)].append("")
    out = [line for n in range(len(lines) + 1) for line in [*put.get(n, []), *lines[n:n + 1]]]
    new = text[:bounds[0]] + "\n".join(out) + text[bounds[1]:]
    shown = {m[1] for bare in spec._hidden(new)[slice(*(_section(new, r"11\.") or (0, 0)))].split("\n") if (m := LISTED.match(bare))}
    return new if set(by_id) <= shown else text  # such as below a code block without an end: nobody would see them, and the next time they would come again


def stale(root):
    """One line about the lines in section 11 that do not say the title of their decision, or ""."""
    text, by_id = spec.read(document(root)), {one.id: one for one in read(root) if one.log}
    bounds = _section(text, r"11\.") or (0, 0)
    found = dict.fromkeys(f"{one.id} “{one.name}”" for line in spec._hidden(text)[slice(*bounds)].split("\n")
                          if (m := LINE.match(line)) and (one := by_id.get(m[2])) and one.name not in line)
    return f"In section 11 a line does not say the title of its decision: {', '.join(found)}. Correct it, unless somebody wrote it on purpose." if found else ""


def list_files(root):
    """Bring the lines of section 11 up to date with the files."""
    doc = document(root)
    if spec.exists(root) and (new := listed(old := spec.read(doc), [one for one in read(root) if one.log])) != old:
        durable.write(doc, spec.like(doc, new))


# What only notes what was once there, and names files by their digests.
NOT_CORRECTED = re.compile(r"overlord/docs/(?:checks/|map/|(?:test|validation)-results\.md)")
FURTHER = re.compile(r"(?:\n[ \t]*)+\n(?=(?:Sources?|Further reading)\b[^\n]*|(?![-*+>|#\s]|\d+[.)] )[^\n]*\]\(https?:)", re.I)


OTHER = re.compile(r"^#{1,3}[ \t]", re.M)


def _bounds(text):
    """[(begin, end)] of the entries in section 11, each without other headings below it and the last one without the sources. What has a mark below it stays with its entry."""
    entries, seen, found = _entries(text, r"11\."), spec._hidden(text), []
    ends = lambda at, end: at and not AGREED.search(text, at.start(), end) and not REPLACED.search(text, at.start(), end)  # noqa: E731
    section = _section(text, r"11\.")
    heads = [h.start() for h in ENTRY.finditer(seen, *section)] if entries else []
    for n, begin in enumerate(heads):
        end = heads[n + 1] if n + 1 < len(heads) else section[1]
        if ends(other := OTHER.search(seen, begin + 3, end), end):
            end = other.start()
        if n == len(heads) - 1 and (last := re.compile(PARTS["when to look at it again"]).search(seen, begin, end)) and ends(sources := FURTHER.search(text, last.end(), end), end):
            end = sources.start()
        found.append((begin, end))
    return found


def _words(text):
    """The words of a text without the marks of headings and approvals and without where its links lead: what a move may never change."""
    text = re.sub(r"overlord:agreed \w+|\b(?:src|href)=[\"'][^\"']*[\"']|^#+[ \t]+(D-\d+)\b[:.]?", r"\1", text, flags=re.M)
    return Counter(spec._bare(re.sub(rf"^({spec.NAMED_LINK})[^\s>]+", r"\1", text, flags=re.M)).split())


def _apart(old):
    """(entries of section 11, {file: its text}, what corrects the links of a text, the anchors that move, the bounds of the entries)"""
    entries = _entries(old, r"11\.")
    if twice := [i for i, n in Counter(one.id for one in entries).items() if n > 1]:
        raise ValueError(f"{twice[0]} stands twice in section 11. Give the later one the next free ID first.")
    here, names, where = "docs/specification.md", spec.anchors(old), {}  # {anchor in the document: (file, anchor there)}
    raw, bounds = {}, _bounds(old)
    for one, (begin, end) in zip(entries, bounds):
        head = ENTRY.match(old, begin)
        raw[one.id] = f"# {one.id} {one.title}".rstrip() + old[head.end():end].rstrip() + "\n"
        inside, first, by_hand = spec.anchors(raw[one.id]), *(len(part) for part in spec.anchors(old[:begin]))
        for n, there in enumerate(inside[0]):
            where[names[0][first + n]] = (one.id, f"#{there}" if n else "")
        where.update({name: (one.id, f"#{name}") for name in names[1][by_hand:by_hand + len(inside[1])]})

    def relink(text, was, now):
        """A text of the file `was` as it stands in the file `now`, with links to the entries' files."""
        def moved(target, anchor):
            aim = was if not target else posixpath.normpath(target[1:] if target[:1] == "/" else posixpath.join(posixpath.dirname(was), target))
            to = where.get(unquote(anchor[1:])) if unquote(aim) == here else None
            if not to and (was == now or target[:1] == "/"):
                return target + anchor
            aim, anchor = (f"{LOG}/{to[0]}.md", to[1]) if to else (aim, anchor)
            if target[:1] == "/":
                return f"/{aim}{anchor}"
            return ("" if aim == now and anchor else posixpath.relpath(aim, posixpath.dirname(now)) + "/" * (target[-1:] == "/")) + anchor
        return spec.relinked(text, moved)

    files = {}
    for one in entries:
        text = relink(raw[one.id], here, name := f"{LOG}/{one.id}.md")
        files[name] = text.replace(f"overlord:agreed {one.digest} ", f"overlord:agreed {parsed(text, one.id).digest} ")  # an older mark stays one that no longer holds
    return entries, files, relink, where, bounds


def filed(old):
    """{file: its text} for the entries in section 11 of this specification, as `to_files` moves them."""
    try:
        return _apart(old)[1]
    except ValueError:
        return {}


def to_files(root, dry_run=False):
    """Give each entry of section 11 a file of its own. Every word, mark and date stays, and the links to the entries are corrected."""
    root, doc = Path(root).resolve(), spec.file(Path(root).resolve())
    old = spec.read(doc)
    if spec.level(old) == "prototype":
        raise ValueError("A prototype keeps its decisions in section 11.")
    entries, files, relink, where, bounds = _apart(old)
    if not entries:
        return {"moved": [], "note": "Section 11 has no entries “### D-1 <title>” to move."}
    here, look, breaks = "docs/specification.md", [], {d.id for d in read(root) if d.breaks}
    for one, (name, text) in zip(entries, files.items()):
        made = parsed(text, one.id)
        made.breaks = one.breaks = one.id in breaks
        if (made.waits, made.module, made.replaces, made.replaced_by) != (one.waits, one.module, one.replaces, one.replaced_by):
            raise ValueError(f"{one.id} would not be the same in its file. Nothing was changed.")
        if (root / name).is_file() and spec.read(root / name) != text:
            raise ValueError(f"{name} exists already, with other words than {one.id} in section 11. Nothing was changed. Keep one of them, or give one the next free ID.")
        if re.search(r"\]\[[^\]]+\]|\[\^[^\]]+\]", seen := spec._hidden(text)):
            look.append(f"{one.id} has links by name or footnotes: what they point at has to stand in its file")
        if OTHER.search(seen, 1):
            look.append(f"{one.id} has a heading below it that may belong to the section")
    rest = "".join(old[a:b] for a, b in zip([0, *(end for _, end in bounds)], [*(begin for begin, _ in bounds), len(old)]))
    at = bounds[0][0]
    if _words(rest) + sum((_words(text) for text in files.values()), Counter()) != _words(old):
        raise ValueError("The entries could not be moved without a loss. Nothing was changed.")
    left = rest[at:_section(rest, r"11\.")[1]].strip()
    log = {one.id: one for one in (*filter(lambda one: one.log, read(root)), *(parsed(text, Path(name).stem) for name, text in files.items()))}
    log = sorted(log.values(), key=lambda one: int(one.id[2:]))
    listing = spec._hidden(rest)[slice(*_section(rest, r"11\."))].split("\n")
    lines = [] if any(map(LISTED.match, listing)) else ["\n".join(one.line for one in log)]
    new = relink(listed("\n\n".join([rest[:at].rstrip(), *lines, rest[at:].lstrip()]), log), here, here)
    corrected, named = {}, []
    before, after = spec.accepted(old), spec.accepted(new)
    for name in sorted({*project_files(root), *(file.relative_to(root).as_posix() for file in (root / "overlord/docs").rglob("*.md"))} - {here}):
        if NOT_CORRECTED.match(name) or name in files or not (root / name).is_file() or (root / name).stat().st_size > 2_000_000:
            continue
        text = spec.read(root / name)
        if name.endswith(".md"):
            text = changed = relink(text, name, name)
            if name == "overlord/docs/scope-and-acceptance.md":  # what the user accepted holds: only a link in it changed
                changed = re.sub(r"\b(N?FR-\d+)=(\w+)", lambda m: f"{m[1]}={after[m[1]]}" if before.get(m[1]) == m[2] else m[0], text)
            if changed != spec.read(root / name):
                corrected[name] = changed
        if any(f"specification.md#{anchor}" in unquote(text) for anchor in where):
            named.append(name)
    writes = {spec.inside(root, root / name): text for name, text in {**files, **corrected, here: new}.items()}  # the document last: a move that was interrupted runs again
    if not dry_run:
        read_before = [part for part in ("what", "how") if spec.reviewed(root, part)[1]]
        digest = spec.digest(root)
        (root / LOG).mkdir(parents=True, exist_ok=True)
        for file, text in writes.items():
            durable.write(file, spec.like(file if file.is_file() else doc, text))
        if read_before:  # the second reader read these words
            log = spec._reviews(root)
            durable.write(log, spec.like(log, spec.read(log).replace(f" {digest} -->", f" {spec.digest(root)} -->")))
    return {("would_move" if dry_run else "moved"): [f"{LOG}/{one.id}.md" for one in entries], "links_corrected": sorted(corrected),
            **({"stays_in_section_11": left[:300]} if left else {}), **({"still_named_in": named} if named else {}), **({"look_at": look} if look else {})}


def kept(text, template):
    """An empty design record for the next release, with the decisions of this one."""
    entries = _entries(text, r"Decisions\b")
    return template + ("\n## Decisions\n\n" + "\n\n".join(_whole(d) for d in entries) + "\n" if entries else "")


def carry(old, body):
    """A new design with the decisions of the old record that it does not have: an ID never disappears."""
    have = {d.id for d in _entries(body, r"Decisions\b")}
    missing = [_whole(d) for d in _entries(old, r"Decisions\b") if d.id not in have]
    if not missing:
        return body
    bounds = _section(body, r"Decisions\b")
    if not bounds:
        return f"{body.rstrip()}\n\n## Decisions\n\n" + "\n\n".join(missing)
    return "\n\n".join(filter(None, [body[:bounds[1]].rstrip(), *missing, body[bounds[1]:].strip()]))


def _whole(entry):
    return f"### {entry.id} {entry.title}\n{entry.body.rstrip()}"
