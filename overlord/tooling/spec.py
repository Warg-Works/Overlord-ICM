"""The specification and the style guide of a project: made from a standard document, grown by level, and checked for gaps.

Both are plain Markdown in the project's own docs/ folder and need no Overlord to be read.
"""
from dataclasses import dataclass, field
from datetime import date
import hashlib
from collections import Counter
from pathlib import Path
import re
from urllib.parse import unquote

LEVELS = ("prototype", "standard", "technical")
SPEC, STYLE = "specification", "style-guide"
MADE = "<!-- overlord:standard-document -->"  # tells it from a file of the project with the same name
REQUIRED = "<!-- overlord:require-specification -->"  # in info.md of projects that began with v0.10 or later
PICTURE = "docs/style-guide.png"
FINISHED = "docs/specification/finished.md"
BRIEF = "overlord/docs/brief.md"  # the first words of the user
AGAIN = "<!-- overlord-spec-review again -->"
HEADING = re.compile(r"^## (\d+)\. (.+?)[ \t]*$", re.M)
OTHER = re.compile(r"^## (?!\d+\. )", re.M)
NOTE = re.compile(r"<!-- (prototype|standard|technical): (.*?) -->\n?", re.S)
MARK = re.compile(r"<!-- write: .*?-->", re.S)  # still open
COMMENT = re.compile(r"<!--.*?-->", re.S)
ROW_LIKE = re.compile(r"^-[ \t]+\*{0,2}(N?FR-?\d\w*)", re.I)
ROW = re.compile(r"^-[ \t]+\*{0,2}(N?FR-[1-9]\d*)\b:?\*{0,2}[ \t]*[:—–-]?[ \t]*(.*)$")
LATER = re.compile(r"^-[ \t]+\*{0,2}(N?FR-[1-9]\d*)\b", re.M)
UNSAID = re.compile(r"\bTBD\b|\bTODO:|\?\?\?")
LATE = re.compile(r"\bto be (?:decided|defined|determined)\b", re.I)
VAGUE = re.compile(r"\b(?:fast|quick(?:ly)?|slow|easy|easily|simple|intuitive|user-friendly|scalable|robust|secure|modern|efficient(?:ly)?|appropriate|as needed|etc)\b", re.I)
LINK = re.compile(r"\]\((?:<([^>#]*)(?:#([^>]*))?>|([^)#\s]*)(?:#([^)\s]*))?)[^)]*\)")
CODE = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")
HEX = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")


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


def read(path):
    """The text of a file, also from an older Windows program."""
    data = Path(path).read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace").replace("\r\n", "\n")
    try:
        return data.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace").replace("\r\n", "\n")


def like(path, text):
    """The text with the line ends that the file has."""
    windows = Path(path).is_file() and b"\r\n" in Path(path).read_bytes()
    return text.replace("\r\n", "\n").replace("\n", "\r\n") if windows else text


def inside(root, path):
    """The path, when no link or junction on the way leads out of its place."""
    place = Path(path).relative_to(root)
    if Path(path).resolve() != Path(root).resolve() / place:
        raise ValueError(f"{place.as_posix()} must be a regular file of the project, and its folders no links.")
    return Path(path)


def exists(root, kind=SPEC):
    """Whether the project has the standard document. A file of its own with the same name is none."""
    if not file(root, kind).is_file():
        return False
    text = read(file(root, kind))
    return MADE in text or bool(re.search(r"^Level:[ \t]*(?:prototype|standard|technical)[ \t]*$", text, re.M | re.I) and HEADING.search(text))


def stranger(root, kind=SPEC):
    """What to say when a file of the project's own stands where the standard document belongs, or ""."""
    if not file(root, kind).is_file() or exists(root, kind):
        return ""
    return (f"The project has a docs/{kind}.md of its own. Ask the user to let you rename it, such as to docs/{kind}-original.md, "
            f"then make the standard document from it: work.py {'spec' if kind == SPEC else 'style'} --level LEVEL --file docs/{kind}-original.md.")


def _hidden(text):
    """The text with code blocks and comments blanked out, so that nothing in them counts as a heading or a row."""
    fence, out = "", []
    for line in text.split("\n"):
        mark = re.match(r"\s*(`{3,}|~{3,})(.*)$", line)
        if fence:
            if mark and mark[1][0] == fence[0] and len(mark[1]) >= len(fence) and not mark[2].strip():
                fence = ""
            line = " " * len(line)
        elif mark and not (mark[1][0] == "`" and "`" in mark[2]):
            fence, line = mark[1], " " * len(line)
        out.append(line)
    return COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), "\n".join(out))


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
    """Whether something stands there besides headings, marks, lines and the heads of tables."""
    lines = [line.strip() for line in COMMENT.sub("", body).splitlines()]
    heads = {n for n, line in enumerate(lines) if n + 1 < len(lines) and re.fullmatch(r"\|[-:| ]+\|", lines[n + 1])}
    return any(re.search(r"\w", line) and not line.startswith("#") and n not in heads for n, line in enumerate(lines))


def _sub(body, title):
    """The text under a ### heading, found by its words without its number."""
    seen = _hidden(body)
    start = re.search(rf"^###[ \t]+(?:[\d.]+[ \t]+)?{re.escape(title)}[ \t]*$", seen, re.M | re.I)
    if not start:
        return ""
    stop = re.search(r"^#{1,3} ", seen[start.end():], re.M)
    return body[start.end():start.end() + stop.start() if stop else len(body)]


def _requirement_lines(body):
    """[(ID, numbers of its lines)] of every row with a text. A row goes on in indented lines, and in plain ones that follow it directly."""
    raw, found, going = body.split("\n"), [], False
    for n, line in enumerate(_hidden(body).split("\n")):
        row = ROW.match(line)
        if row and row[2].strip():
            found.append((row[1], [n]))
            going = True
        elif going and not raw[n].strip():
            following = next((later for later in raw[n + 1:] if later.strip()), "")
            going = bool(re.match(r"[ \t]+\S", following))
            if going:
                found[-1][1].append(n)
        elif going and (re.match(r"[ \t]+\S", raw[n]) or (line.strip() and not re.match(r"[-*+] |[#|>]|\d+[.)] ", line))):
            found[-1][1].append(n)  # also code inside the row
        else:
            going = False
    return found


def _requirements_in(body):
    """Every row of a text as a Requirement, in order."""
    raw, seen, found = body.split("\n"), _hidden(body).split("\n"), []
    for identifier, numbers in _requirement_lines(body):
        last, part = Requirement(identifier, ROW.match(raw[numbers[0]])[2].strip()), "text"
        for n in numbers[1:]:
            if extra := re.match(r"[ \t]*-[ \t]+\*{0,2}(Check|Done):\*{0,2}[ \t]*(.*)$", seen[n]):
                part = extra[1].lower()
                setattr(last, part, raw[n][extra.start(2):].strip())
            else:
                setattr(last, part, f"{getattr(last, part)} {raw[n].strip()}".strip())
        found.append(last)
    return found


def requirements(text):
    """{ID: Requirement} of section 3 in order, and the IDs that are not in this release."""
    section = _split(text)[1].get(3)
    if not section:
        raise ValueError("The specification has no section 3 with requirements.")
    found, off = {}, _sub(section.body, "Not in this release")
    again = {r.id for r in _requirements_in(off)}  # 3.3 may name an ID with the reason
    for requirement in _requirements_in(section.body):
        if requirement.id not in found:
            found[requirement.id] = requirement
        elif requirement.id in again:
            again.discard(requirement.id)
        else:
            raise ValueError(f"{requirement.id} stands twice in section 3.")
    odd = [m[1] for line in _hidden(section.body).split("\n") if (m := ROW_LIKE.match(line)) and not ROW.match(line)]
    if odd:
        raise ValueError(f"Write the IDs {', '.join(odd[:5])} like FR-1 or NFR-12, with no zero in front and nothing behind the number.")
    later = LATER.findall(off)
    if unknown := sorted(set(later) - set(found)):
        raise ValueError(f"3.3 names {', '.join(unknown)}, which no list above has.")
    return found, later


def finished(root):
    """Requirements of earlier releases, which have a file of their own so that the document stays readable."""
    doc = Path(root) / FINISHED
    return {r.id: r for r in _requirements_in(read(doc))} if doc.is_file() else {}


def words(root, kind=SPEC):
    """How many words the document has, and those that it was made from."""
    count = lambda docs: sum(len(COMMENT.sub("", read(doc)).split()) for doc in docs)  # noqa: E731
    old = {Path(root) / row[0] for row in sources(root, kind) if row[0] != BRIEF}
    return count([file(root, kind), *chapters(root, kind)]), count(p for p in old if p.suffix.lower() in (".md", ".markdown", ".txt") and p.is_file())


def in_scope(text):
    """The requirements of this release: not done before, and not put off."""
    found, later = requirements(text)
    return {i: r for i, r in found.items() if not r.done and i not in later}


def _quality(text, at, early):
    """What a machine can see is missing in the requirements and what hangs on them."""
    problems, hints = [], []
    try:
        found, _ = requirements(text)
        now = in_scope(text)
    except ValueError as error:
        return [str(error)], []
    if not any(i.startswith("FR-") for i in (now if early else found)):  # later all of them may be finished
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
    for line in re.split(r"\n(?=-[ \t])", _sub(sections[15].body if 15 in sections else "", "Open questions").strip()):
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
            if not re.match(r"(?:used?|for|where|notes?)\b", theme, re.I) and (color := HEX.search(cell)):
                color = color[0] if len(color[0]) == 7 else "#" + "".join(2 * c for c in color[0][1:])
                themes.setdefault(theme, {})[row[0].lower()] = color
    if not themes:
        return ["2. Color: the roles need values like #12AB34 in a column for each theme."]
    problems = [f"2. Color: the column {theme} has no value like #12AB34." for theme in roles[0][1:]
                if theme not in themes and not re.match(r"(?:used?|for|where|notes?)\b", theme, re.I)]
    for row in pairs[1:]:
        if len(row) < 3 or not re.match(r"\d", row[2]):
            problems.append(f"2. The pair {' / '.join(row)} needs a text role, a background role and the least contrast.")
            continue
        least = float(re.match(r"[\d.]+", row[2])[0].rstrip("."))
        for theme, colors in themes.items():
            if missing := [name for name in row[:2] if name.lower() not in colors]:
                problems.append(f"2. {' and '.join(missing)} has no color like #12AB34 in the column {theme}.")
            else:
                has = contrast(colors[row[0].lower()], colors[row[1].lower()])
                if has < least - 0.005:
                    problems.append(f"2. {row[0]} on {row[1]} ({theme}) has a contrast of {has:.2f}, and needs {least:g}.")
    return problems


def _anchors(text):
    """The names that GitHub gives to headings, and those set by hand."""
    seen, names, count = _hidden(text), set(), Counter()
    for heading in re.findall(r"^#{1,6}[ \t]+(.+?)[ \t#]*$", seen, re.M):
        name = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).lower()
        name = re.sub(r"[^\w\- ]", "", name).replace(" ", "-")
        names.add(f"{name}-{count[name]}" if count[name] else name)
        count[name] += 1
    return {*names, *re.findall(r"<a (?:id|name)=\"([^\"]+)\"", text)}


def chapters(root, kind=SPEC):
    """Long parts of the document in files of their own."""
    return sorted((Path(root) / "docs" / kind).glob("**/*.md"))


def problems(root, kind=SPEC, parts=("what", "how", "all")):
    """What is still missing in the document for its level, and what a second look should go to."""
    text = read(file(root, kind))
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
        elif number != 15 and (word := UNSAID.search(_hidden(own.body))):
            found.append(f"{name} says “{word[0]}”. Decide it, or make it an open question in 15.")
        elif number != 15 and (word := LATE.search(_hidden(own.body))):
            hints.append(f"{name} says “{word[0]}”. If that is about this project, decide it or make it an open question in 15.")
    for doc in (file(root, kind), *chapters(root, kind)):
        for parts in LINK.findall(CODE.sub("", _hidden(read(doc)))):
            target, anchor = parts[0] or parts[2], parts[1] or parts[3]
            if re.match(r"[a-z][a-z+.-]*:", target, re.I) or not (target or anchor):
                continue
            aim = doc.parent / unquote(target) if target else doc
            if not aim.exists() or (anchor and aim.suffix == ".md" and unquote(anchor) not in _anchors(read(aim))):
                found.append(f"The link to {target}{'#' + anchor if anchor else ''} in {doc.name} leads nowhere.")
    if kind == SPEC:
        more, vague = _quality(text, at, "how" not in parts)
        hints += vague
        early = [p for p in more if not p.startswith(("6.", "14."))]
        found += more if "how" in parts else early
    else:
        found += _colors(text)
    if open_rows := [f"{row[0]}: {row[1]}" for row in sources(root, kind) if not re.match(r"\d|left out: *\S|\S+\.md\b", row[2], re.I)]:
        found.append(f"{len(open_rows)} parts of the user's own document have no place yet in overlord/docs/{kind}-sources.md: "
                     + "; ".join(open_rows[:5]) + ("; ..." if len(open_rows) > 5 else ""))
    return found, hints


def _sources_file(root, kind):
    return Path(root) / "overlord" / "docs" / f"{kind}-sources.md"


def sources(root, kind=SPEC):
    """[file, heading, where it is now] for each part of the documents that the user brought."""
    doc = _sources_file(root, kind)
    return [(row + ["", "", ""])[:3] for row in _rows(read(doc))[1:]] if doc.is_file() else []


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
        text = read(path)
        found = list(re.finditer(r"^#{1,3}[ \t]+(.+?)[ \t#]*$", _hidden(text), re.M))
        ends = [m.start() for m in found[1:]] + [len(text)]
        headings = [m[1] for m, end in zip(found, ends) if re.search(r"^(?!#)\s*\S", text[m.end():end], re.M)]  # not those with nothing under them
    whole = "the whole text" if path.suffix.lower() in (".md", ".markdown", ".txt") else "(add one row for each of its parts)"
    new = [f"| {name} | {heading.replace('|', '/')} |  |" for heading in headings or [whole]]
    doc = inside(root, _sources_file(root, kind))
    if rows:  # whatever else stands in the list stays
        lines = read(doc).rstrip("\n").split("\n")
        at = max(n for n, line in enumerate(lines) if line.lstrip().startswith("|")) + 1
        lines[at:at] = new
    else:
        lines = ["# Where the parts of the original document are now", "",
                 f"The last column names the section of docs/{kind}.md, such as 3.1, the file of a chapter, or “left out: ” with the reason. "
                 "The original stays as it is.", "", "| Document | Part | Now in |", "|---|---|---|", *new]
    doc.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _statements(text):
    """Every sentence, list item and cell of a table, with the heading above it, and its telling words."""
    heading, code = "", False
    for line in COMMENT.sub("", text).splitlines():
        if re.match(r"\s*(```|~~~)", line):
            code = not code
        elif found := re.match(r"#{1,6}[ \t]+(.+?)[ \t#]*$", line):
            heading = heading if code else found[1]
        elif not re.match(r"\s*(?:\|[-:| ]+\|\s*$|\[[^\]]+\]:)", line):
            plain = re.sub(r"!?\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])", r"\1", line)
            for part in re.split(r"(?<=[.!?;])\s+|(?<!\\)\|", plain):
                yield heading, part.strip(" \t-*>"), set(re.findall(r"[^\W\d_]{4,}|\d+(?:[.,]\d+)*", part.lower()))


def lost(root, kind=SPEC, least=0.7):
    """Statements of the user's own documents that no place of the new one resembles, by heading: hints where something was lost."""
    places, new = {}, []
    for doc in (file(root, kind), *chapters(root, kind)):
        before = set()
        for _, _, words in _statements(read(doc)):
            if words:
                new.append(words | before)  # a statement may have become two
                before = words
    for n, words in enumerate(new):
        for word in words:
            places.setdefault(word, []).append(n)
    gone = {}
    for name in dict.fromkeys(row[0] for row in sources(root, kind)):
        path = Path(root) / name
        if path.suffix.lower() not in (".md", ".markdown", ".txt") or not path.is_file():
            continue
        skipped = {row[1] for row in sources(root, kind) if row[0] == name and re.match(r"left out: *\S", row[2], re.I)}
        for heading, part, words in _statements(read(path)):
            if len(words) < 4 or heading.replace("|", "/") in skipped:
                continue
            seen = Counter(n for word in words for n in places.get(word, ()))
            if max(seen.values(), default=0) < least * len(words):
                gone.setdefault(heading, []).append(part)
    return gone


def add(text, functional=(), quality=(), floors=None):
    """Put requirements into section 3 with the next free IDs, or with their own as (ID, text). Their checks are still to be written."""
    head, sections, rest = _split(text)
    found, _ = requirements(text)
    for values, prefix, title in ((functional, "FR", "Functional requirements"), (quality, "NFR", "Quality requirements")):
        number = max([int(i.split("-")[1]) for i in found if i.startswith(prefix + "-")] + [(floors or {}).get(prefix, 0)])
        rows = []
        for value in values:
            identifier, value = value if isinstance(value, tuple) else ("", value)
            if identifier in found or any(r.text.casefold() == value.casefold() for r in found.values()):
                continue
            if not identifier:
                number += 1
                identifier = f"{prefix}-{number}"
            rows.append(f"- **{identifier}**: {value}\n  - Check:")
        if rows:
            sections[3].body = _under(sections[3].body, title, lambda old: "\n".join(filter(None, [old, *rows])))
    return _joined(head, sections, rest)


def _under(body, title, change):
    """The section with other text under one of its ### headings."""
    start = re.search(rf"^###[ \t]+(?:[\d.]+[ \t]+)?{re.escape(title)}[ \t]*$", _hidden(body), re.M | re.I)
    if not start:
        raise ValueError(f"Section 3 needs the heading “{title}”.")
    old = _sub(body, title)
    return body[:start.end()] + "\n\n" + change(old.strip("\n")) + "\n\n" + body[start.end() + len(old):].lstrip("\n")


def put_off(text, ids):
    """Name requirements under 3.3."""
    head, sections, rest = _split(text)
    sections[3].body = _under(sections[3].body, "Not in this release", lambda old: "\n".join(
        ([] if old.strip().rstrip(".").lower() == "none" else [old]) + [f"- {i}" for i in ids]))
    return _joined(head, sections, rest)


def _from_chapter(rows):
    """The rows with links that hold in docs/specification/ instead of docs/."""
    def moved(link):
        begin, target, anchor = link[1], link[2], link[3] or ""
        if re.match(r"[a-z][a-z+.-]*:|/", target, re.I) or not (target or anchor):
            return link[0]
        target = target.removeprefix("./")
        return begin + (target.removeprefix("specification/") if target.startswith("specification/") else f"../{target or 'specification.md'}") + anchor
    out = []
    for line, seen in zip(rows.split("\n"), _hidden(rows).split("\n")):
        if line.strip() and not seen.strip():
            out.append(line)  # code
            continue
        at, new = 0, ""
        for code in [*CODE.finditer(line), None]:  # between the pieces of code in the line
            new += re.sub(r"(\]\(<?)([^)>#\s]*)(#[^)>\s]*)?", moved, line[at:code.start() if code else None]) + (code[0] if code else "")
            at = code.end() if code else at
        out.append(new)
    return "\n".join(out)


def finish(text, ids, version, known=()):
    """The document without the requirements of a finished release, and their rows, each marked with the release."""
    head, sections, rest = _split(text)
    done = {i for i, r in requirements(text)[0].items() if r.done}
    lines, mine, taken = sections[3].body.split("\n"), [], set()
    for identifier, numbers in _requirement_lines(sections[3].body):
        if identifier in ids or identifier in done:
            taken.update(numbers)
            if identifier in known:
                continue  # moved before, by a run that was interrupted
            mine += [lines[n] for n in numbers] + ([] if identifier in done else [f"  - Done: {version}"])
    if not taken:
        return text, ""
    sections[3].body = re.sub(r"\n{3,}", "\n\n", "\n".join(line for n, line in enumerate(lines) if n not in taken)).strip("\n")
    return _joined(head, sections, rest), _from_chapter("\n".join(mine))


def _reviews(root):
    return Path(root) / "overlord" / "docs" / "specification-reviews.md"


def digest(root):
    data = b"".join(doc.read_bytes().replace(b"\r\n", b"\n") for doc in (file(root), *chapters(root)))
    return hashlib.sha256(data).hexdigest()[:12]


def reviewed(root, part):
    """(outcome, whether the text is still the one that was read) of the last cold reading since the release began or the level was raised."""
    doc = _reviews(root)
    text = read(doc).rpartition(AGAIN)[2] if doc.is_file() else ""
    found = re.findall(rf"^<!-- overlord-spec-review {part} (passed|failed|skipped) (\w+) -->$", text, re.M)
    return (found[-1][0], found[-1][1] == digest(root)) if found else ("", False)


def read_again(root):
    """What was read before counts no more: a new release began, or a higher level."""
    doc = _reviews(root)
    if doc.is_file() and not read(doc).rstrip().endswith(AGAIN):
        inside(root, doc).write_text(f"{read(doc).rstrip()}\n\n{AGAIN}\n", encoding="utf-8", newline="\n")


def record_review(root, part, outcome, markdown):
    doc = inside(root, _reviews(root))
    before = read(doc) if doc.is_file() else "# Cold readings of the specification\n"
    doc.write_text(f"{before.rstrip()}\n\n## {date.today()}: {'what and why' if part == 'what' else 'the whole document'}, {outcome}\n\n"
                   f"{markdown.strip()}\n\n<!-- overlord-spec-review {part} {outcome} {digest(root)} -->\n", encoding="utf-8", newline="\n")


def unread(root, part):
    """Why the document cannot go to the user yet, or "". A prototype needs no second reader."""
    if level(read(file(root))) == "prototype":
        return ""
    outcome, _ = reviewed(root, part)
    if outcome == "failed":
        return "The cold reading found mistakes. Correct them and have the changes read: work.py spec --outcome passed."
    return "" if outcome else "Nobody read the specification with fresh eyes yet. Follow overlord/guides/specification.md, part 4."
