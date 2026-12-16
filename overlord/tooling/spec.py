"""The specification and the style guide of a project: made from a standard document, grown by level, and checked for gaps.

Both are plain Markdown in the project's own docs/ folder and need no Overlord to be read.
"""
from dataclasses import dataclass, field
from datetime import date
import hashlib
from pathlib import Path
import re
from urllib.parse import unquote

LEVELS = ("prototype", "standard", "technical")
SPEC, STYLE = "specification", "style-guide"
REQUIRED = "<!-- overlord:require-specification -->"  # in info.md of projects that began with v0.10 or later
PICTURE = "docs/style-guide.png"
HEADING = re.compile(r"^## (\d+)\. (.+?)[ \t]*$", re.M)
OTHER = re.compile(r"^## (?!\d+\. )", re.M)
NOTE = re.compile(r"<!-- (prototype|standard|technical): (.*?) -->\n?", re.S)
MARK = re.compile(r"<!-- write: .*?-->", re.S)  # still open
COMMENT = re.compile(r"<!--.*?-->", re.S)
ROW = re.compile(r"^-[ \t]+\*{0,2}(N?FR-[1-9]\d*)\b:?\*{0,2}[ \t]*[:—–-]?[ \t]*(.*)$")
LATER = re.compile(r"^-[ \t]+\*{0,2}(N?FR-[1-9]\d*)\b", re.M)
UNSAID = re.compile(r"\bTBD\b|\bTODO:|\?\?\?|\bto be (?:decided|defined|determined)\b", re.I)
VAGUE = re.compile(r"\b(?:fast|quick(?:ly)?|slow|easy|easily|simple|intuitive|user-friendly|scalable|robust|secure|modern|efficient(?:ly)?|appropriate|as needed|etc)\b", re.I)
LINK = re.compile(r"\]\(<?([^)>#\s]+)[^)]*\)")
HEX = re.compile(r"#[0-9a-fA-F]{6}\b")


@dataclass
class Section:
    number: int
    title: str
    body: str
    level: str = "prototype"
    part: str = "what"
    notes: dict = field(default_factory=dict)


@dataclass
class Requirement:
    id: str
    text: str
    check: str = ""
    done: str = ""


def file(root, kind=SPEC):
    return Path(root) / "docs" / f"{kind}.md"


def exists(root, kind=SPEC):
    return file(root, kind).is_file()


def _hidden(text):
    """The text with code blocks and comments blanked out, so that nothing in them counts as a heading or a row."""
    blank = lambda m: re.sub(r"[^\n]", " ", m[0])  # noqa: E731
    return re.sub(r"^(```|~~~).*?^\1[ \t]*$", blank, COMMENT.sub(blank, text), flags=re.M | re.S)


def _split(text):
    """What stands before section 1, the numbered sections, and what follows them."""
    seen = _hidden(text)
    found = list(HEADING.finditer(seen))
    if not found:
        return text, {}, ""
    after = OTHER.search(seen, found[0].end())
    # An unnumbered section between two numbered ones belongs to the one before it.
    end = after.start() if after and after.start() > found[-1].start() else len(text)
    sections = {}
    for n, heading in enumerate(found):
        stop = found[n + 1].start() if n + 1 < len(found) else end
        number = int(heading[1])
        if number in sections:
            raise ValueError(f"Keep only one section {number}.")
        sections[number] = Section(number, heading[2], text[heading.end():stop].strip("\n"))
    return text[:found[0].start()], sections, text[end:]


def template(kind):
    """The standard document: its head and its sections."""
    text = (Path(__file__).resolve().parent.parent / "templates" / f"{kind}.md").read_text(encoding="utf-8")
    head, sections, _ = _split(text)
    for section in sections.values():
        section.level = re.search(r"<!-- level: (\w+)", section.body)[1]
        section.part = (re.search(r"part: (\w+) -->", section.body) or [0, "all"])[1]
        section.notes = {level: " ".join(note.split()) for level, note in NOTE.findall(section.body)}
        section.body = re.sub(r"<!-- level: .*?-->\n?", "", NOTE.sub("", section.body)).strip("\n")
    return head, sections


def level(text):
    found = re.search(r"^Level:[ \t]*(\w+)[ \t]*$", text, re.M)
    if not found or found[1].lower() not in LEVELS:
        raise ValueError("The document needs a line “Level: prototype”, “Level: standard” or “Level: technical”.")
    return found[1].lower()


def _upto(name):
    return LEVELS[:LEVELS.index(name) + 1]


def _joined(head, sections, rest):
    return "\n\n".join([head.strip("\n"), *(f"## {s.number}. {s.title}\n\n{s.body}".rstrip("\n") for s in sorted(sections.values(), key=lambda s: s.number)),
                        *([rest.strip("\n")] if rest.strip() else [])]) + "\n"


def grown(text, kind, to, name=""):
    """The document at a level: new sections come in, written ones stay as they are and say what the level adds."""
    if to not in LEVELS:
        raise ValueError(f"Choose a level: {', '.join(LEVELS)}.")
    head, standard = template(kind)
    if text:
        head, sections, rest = _split(text)
        before = level(text)
        if LEVELS.index(to) < LEVELS.index(before):
            raise ValueError(f"The document is at level {before} already. Nothing is taken out again.")
        head = re.sub(r"^Level:.*$", f"Level: {to}", head, count=1, flags=re.M)
    else:
        sections, rest, before = {}, "", ""
        head = head.replace("<name>", name or "Project").replace("<level>", to)
    for number, section in standard.items():
        if section.level not in _upto(to):
            continue
        if number in sections:
            new = [section.notes[at] for at in _upto(to) if at in section.notes and before and at not in _upto(before)]
        else:
            new = [section.notes[at] for at in _upto(to) if at in section.notes]
            sections[number] = Section(number, section.title, section.body)
        if new:
            own = sections[number]
            own.body = f"<!-- write: {' '.join(new)} -->\n\n{own.body}".rstrip()
    return _joined(head, sections, rest)


def _written(body):
    """Whether something stands there besides headings, marks and the heads of tables."""
    lines = [line.strip() for line in COMMENT.sub("", body).splitlines()]
    heads = {n for n, line in enumerate(lines) if n + 1 < len(lines) and re.fullmatch(r"\|[-:| ]+\|", lines[n + 1])}
    return any(line and not line.startswith("#") and not re.fullmatch(r"\|[-:| ]+\|", line) and n not in heads for n, line in enumerate(lines))


def _sub(body, title):
    """The text under a ### heading, found by its words without its number."""
    seen = _hidden(body)
    start = re.search(rf"^###[ \t]+(?:[\d.]+[ \t]+)?{re.escape(title)}[ \t]*$", seen, re.M | re.I)
    if not start:
        return ""
    stop = re.search(r"^#{1,3} ", seen[start.end():], re.M)
    return body[start.end():start.end() + stop.start() if stop else len(body)]


def requirements(text):
    """{ID: Requirement} of section 3 in order, and the IDs that are not in this release."""
    section = _split(text)[1].get(3)
    if not section:
        raise ValueError("The specification has no section 3 with requirements.")
    found, last, part = {}, None, ""
    for line in _hidden(section.body).splitlines():
        if line.startswith("#"):
            last = None
            continue
        if row := ROW.match(line):
            if row[1] in found or not row[2].strip():
                # In 3.3 an ID stands without its text, so only a second text is a mistake.
                last = None
                if row[1] in found and row[2].strip() and row[1] not in LATER.findall(_sub(section.body, "Not in this release")):
                    raise ValueError(f"{row[1]} stands twice in section 3.")
                continue
            last = found[row[1]] = Requirement(row[1], row[2].strip())
            part = "text"
        elif last and (extra := re.match(r"[ \t]+-[ \t]+\*{0,2}(Check|Done):\*{0,2}[ \t]*(.*)$", line)):
            part = extra[1].lower()
            setattr(last, part, extra[2].strip())
        elif last and re.match(r"[ \t]+\S", line):
            setattr(last, part, f"{getattr(last, part)} {line.strip()}".strip())
        elif line.strip():
            last = None
    later = LATER.findall(_sub(section.body, "Not in this release"))
    if unknown := sorted(set(later) - set(found)):
        raise ValueError(f"3.3 names {', '.join(unknown)}, which no list above has.")
    return found, later


def in_scope(text):
    """The requirements of this release: not done before, and not put off."""
    found, later = requirements(text)
    return {i: r for i, r in found.items() if not r.done and i not in later}


def _quality(text, at):
    """What a machine can see is missing in the requirements and what hangs on them."""
    problems, hints = [], []
    try:
        found, _ = requirements(text)
        now = in_scope(text)
    except ValueError as error:
        return [str(error)], []
    if not any(i.startswith("FR-") for i in now):
        problems.append("3. Requirements: name at least one functional requirement for this release, such as “- **FR-1**: ...”.")
    for i, r in found.items():
        if r.done:
            continue
        bare = lambda words: re.sub(r"\W+", " ", words).strip().lower()  # noqa: E731
        if not r.check:
            problems.append(f"{i} has no “Check:” line.")
        elif bare(r.check) == bare(r.text):
            problems.append(f"The check of {i} only repeats it. Name an input or a situation, and the result.")
        if (word := VAGUE.search(r.text)) and not re.search(r"\d", r.text + r.check):
            hints.append(f"{i} says “{word[0]}” without a number.")
    sections = _split(text)[1]
    for line in _sub(sections[15].body if 15 in sections else "", "Open questions").splitlines():
        if re.match(r"-[ \t]+\*{0,2}Q-\d+", line) and not re.search(r"Decide by:[ \t]*\w", line):
            problems.append(f"15. {line.strip('- ')[:40]}…: say “Decide by:” with a module or a date.")
    if at != "prototype" and 6 in sections and _written(sections[6].body) and not re.search(r"```mermaid|!\[", sections[6].body):
        problems.append("6. System overview has no diagram.")
    if at == "technical" and 14 in sections and _written(sections[14].body):
        if missing := [i for i in now if not re.search(rf"\b{i}\b", sections[14].body)]:
            problems.append(f"14. Verification has no required result for {', '.join(missing)}.")
    return problems, hints


def _rows(text):
    return [[c.strip().strip("`") for c in line.strip().strip("|").split("|")] for line in text.splitlines()
            if line.lstrip().startswith("|") and not re.fullmatch(r"[|\-: ]+", line.strip())]


def contrast(one, two):
    """The contrast of two colors as WCAG defines it, from 1 to 21."""
    def light(color):
        parts = [int(color[n:n + 2], 16) / 255 for n in (1, 3, 5)]
        return sum(w * (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4) for w, p in zip((0.2126, 0.7152, 0.0722), parts))
    low, high = sorted((light(one), light(two)))
    return (high + 0.05) / (low + 0.05)


def _colors(text):
    """Pairs of the style guide that cannot be read well enough, or that name a role without a color."""
    section = _split(text)[1].get(2)
    if not section or MARK.search(section.body):
        return []
    roles, pairs = _rows(_sub(section.body, "Roles")), _rows(_sub(section.body, "Readable pairs"))
    if len(roles) < 2 or len(pairs) < 2:
        return ["2. Color needs rows under “Roles” and under “Readable pairs”."]
    themes = {}
    for row in roles[1:]:
        for theme, cell in zip(roles[0][1:], row[1:]):
            if color := HEX.search(cell):
                themes.setdefault(theme, {})[row[0].lower()] = color[0]
    problems = []
    for row in pairs[1:]:
        if len(row) < 3 or not re.match(r"\d", row[2]):
            problems.append(f"2. The pair {' / '.join(row)} needs a text role, a background role and the least contrast.")
            continue
        least, seen = float(re.match(r"[\d.]+", row[2])[0].rstrip(".")), False
        for theme, colors in themes.items():
            if row[0].lower() in colors and row[1].lower() in colors:
                seen, has = True, contrast(colors[row[0].lower()], colors[row[1].lower()])
                if has < least - 0.005:
                    problems.append(f"2. {row[0]} on {row[1]} ({theme}) has a contrast of {has:.2f}, and needs {least:g}.")
        if not seen:
            problems.append(f"2. No theme has colors for both {row[0]} and {row[1]}.")
    return problems


def chapters(root, kind=SPEC):
    """Long parts of the document in files of their own."""
    return sorted((Path(root) / "docs" / kind).glob("**/*.md"))


def problems(root, kind=SPEC, parts=("what", "how", "all")):
    """What is still missing in the document for its level, and what a second look should go to."""
    text = file(root, kind).read_text(encoding="utf-8")
    try:
        at = level(text)
        _, sections, _ = _split(text)
    except ValueError as error:
        return [str(error)], []
    standard = template(kind)[1]
    found, hints = [], []
    for number, section in standard.items():
        if section.level not in _upto(at) or section.part not in parts:
            continue
        own, name = sections.get(number), f"{number}. {section.title}"
        if not own:
            found.append(f"{name} is missing.")
        elif MARK.search(own.body):
            found.append(f"{name} is open: its mark is still there.")
        elif not _written(own.body):
            found.append(f"{name} is empty.")
        elif word := UNSAID.search(_hidden(own.body)):
            found.append(f"{name} says “{word[0]}”. Decide it, or make it an open question in 15.")
    for doc in (file(root, kind), *chapters(root, kind)):
        for target in LINK.findall(_hidden(doc.read_text(encoding="utf-8"))):
            if not re.match(r"[a-z][a-z+.-]*:", target, re.I) and not (doc.parent / unquote(target)).exists():
                found.append(f"The link to {target} in {doc.name} leads nowhere.")
    if kind == SPEC:
        more, hints = _quality(text, at)
        early = [p for p in more if not p.startswith(("6.", "14."))]
        found += more if "how" in parts else early
    else:
        found += _colors(text)
    if open_rows := [f"{row[0]}: {row[1]}" for row in sources(root, kind) if not re.match(r"\d|left out: *\S", row[2], re.I)]:
        found.append(f"{len(open_rows)} parts of the user's own document have no place yet in overlord/docs/{kind}-sources.md: "
                     + "; ".join(open_rows[:5]) + ("; ..." if len(open_rows) > 5 else ""))
    return found, hints


def _sources_file(root, kind):
    return Path(root) / "overlord" / "docs" / f"{kind}-sources.md"


def sources(root, kind=SPEC):
    """[file, heading, where it is now] for each part of the documents that the user brought."""
    doc = _sources_file(root, kind)
    return [(row + ["", "", ""])[:3] for row in _rows(doc.read_text(encoding="utf-8"))[1:]] if doc.is_file() else []


def add_source(root, kind, name):
    """List every part of a document that the user brought, so that nothing of it is lost. The document stays as it is."""
    root = Path(root).resolve()
    path = (root / name).resolve()
    if not path.is_file() or (root not in path.parents):
        raise ValueError(f"Put the document into the project first: {name} is not a file in it.")
    name = path.relative_to(root).as_posix()
    if path == file(root, kind).resolve():
        raise ValueError(f"{name} is the standard document itself. Give your own one another name first.")
    rows = sources(root, kind)
    if any(row[0] == name for row in rows):
        return
    headings = []
    if path.suffix.lower() in (".md", ".markdown"):
        headings = re.findall(r"^#{1,3}[ \t]+(.+?)[ \t#]*$", _hidden(path.read_text(encoding="utf-8")), re.M)
    rows += [[name, heading.replace("|", "/"), ""] for heading in headings or ["(add one row for each of its parts)"]]
    _sources_file(root, kind).write_text(
        f"# Where the parts of the original document are now\n\nThe last column names the section of docs/{kind}.md, such as 3.1, or “left out: ” with the reason. "
        "The original stays as it is.\n\n| Document | Part | Now in |\n|---|---|---|\n"
        + "".join(f"| {' | '.join(row)} |\n" for row in rows), encoding="utf-8", newline="\n")


def lost(root, kind=SPEC):
    """Numbers and names in code marks of the user's own documents that the new one does not have: hints where something was lost."""
    new = " ".join(doc.read_text(encoding="utf-8") for doc in (file(root, kind), *chapters(root, kind)))
    words = re.compile(r"`[^`\n]{2,60}`|\d+(?:[.,]\d+)*(?:[ \u00a0]?(?:ms|px|GB|MB|KB|FPS|Hz|%|s|km²|km|m)\b)?")
    has, missing = {w.strip("`").replace("\u00a0", " ") for w in words.findall(new)}, {}
    for name in dict.fromkeys(row[0] for row in sources(root, kind)):
        path = Path(root) / name
        if path.suffix.lower() not in (".md", ".markdown", ".txt") or not path.is_file():
            continue
        for line in re.sub(r"\]\([^)]*\)|https?://\S+", "]", path.read_text(encoding="utf-8")).splitlines():
            if line.startswith(("#", "```", "[")):
                continue
            for word in words.findall(line):
                word = word.strip("`").replace("\u00a0", " ")
                if len(word) > 1 and word not in has and word not in new:
                    missing.setdefault(word, name)
    return list(missing)


def add(text, functional=(), quality=(), floors=None):
    """Put requirements into section 3 with the next free IDs. Their checks are still to be written."""
    head, sections, rest = _split(text)
    found, _ = requirements(text)
    for values, prefix, title in ((functional, "FR", "Functional requirements"), (quality, "NFR", "Quality requirements")):
        number = max([int(i.split("-")[1]) for i in found if i.startswith(prefix + "-")] + [(floors or {}).get(prefix, 0)])
        rows = []
        for value in values:
            if any(r.text.casefold() == value.casefold() for r in found.values()):
                continue
            number += 1
            rows.append(f"- **{prefix}-{number}**: {value}\n  - Check:")
        if not rows:
            continue
        body = sections[3].body
        old = _sub(body, title)
        if not re.search(rf"^###[ \t]+(?:[\d.]+[ \t]+)?{title}[ \t]*$", body, re.M | re.I):
            raise ValueError(f"Section 3 needs the heading “{title}”.")
        at = re.search(rf"^###[ \t]+(?:[\d.]+[ \t]+)?{title}[ \t]*$", body, re.M | re.I).end()
        sections[3].body = body[:at] + "\n\n" + "\n".join(filter(None, [old.strip("\n"), *rows])) + "\n\n" + body[at + len(old):].lstrip("\n")
    return _joined(head, sections, rest)


def finish(text, ids, version):
    """Mark the requirements of a release as done, so that the next one begins with what is new."""
    lines, out, mine = text.split("\n"), [], False
    done = {i for i, r in requirements(text)[0].items() if r.done}

    def close():
        at = len(out)
        while at and not out[at - 1].strip():
            at -= 1
        out.insert(at, f"  - Done: {version}")

    for line in lines:
        row = ROW.match(line)
        if mine and (row or not re.match(r"[ \t]+\S", line)):
            close()
            mine = False
        out.append(line)
        if row and row[2].strip() and row[1] in ids and row[1] not in done:
            mine = True
    if mine:
        close()
    return "\n".join(out)


def _reviews(root):
    return Path(root) / "overlord" / "docs" / "specification-reviews.md"


def digest(root):
    data = b"".join(doc.read_bytes().replace(b"\r\n", b"\n") for doc in (file(root), *chapters(root)))
    return hashlib.sha256(data).hexdigest()[:12]


def reviewed(root, part):
    """(outcome, whether the text is still the one that was read) of the last cold reading of this part."""
    doc = _reviews(root)
    found = re.findall(rf"^<!-- overlord-spec-review {part} (passed|failed|skipped) (\w+) -->$", doc.read_text(encoding="utf-8"), re.M) if doc.is_file() else []
    return (found[-1][0], found[-1][1] == digest(root)) if found else ("", False)


def record_review(root, part, outcome, markdown):
    doc = _reviews(root)
    before = doc.read_text(encoding="utf-8") if doc.is_file() else "# Cold readings of the specification\n"
    doc.write_text(f"{before.rstrip()}\n\n## {date.today()}: {'what and why' if part == 'what' else 'the whole document'}, {outcome}\n\n"
                   f"{markdown.strip()}\n\n<!-- overlord-spec-review {part} {outcome} {digest(root)} -->\n", encoding="utf-8", newline="\n")


def unread(root, part):
    """Why the document cannot go to the user yet, or "". A prototype needs no second reader."""
    if level(file(root).read_text(encoding="utf-8")) == "prototype":
        return ""
    outcome, _ = reviewed(root, part)
    if outcome == "failed":
        return "The cold reading found mistakes. Correct them and have the changes read: work.py spec --outcome passed."
    return "" if outcome else "Nobody read the specification with fresh eyes yet. Follow overlord/guides/specification.md, part 4."
