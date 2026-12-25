"""The specification and the style guide of a project: made from a standard document, grown by level, and checked for gaps.

Both are plain Markdown in the project's own docs/ folder and need no Overlord to be read.
"""
from dataclasses import dataclass, field
from datetime import date
import hashlib
from itertools import groupby
import json
from math import log
from collections import Counter
from pathlib import Path
import re
from urllib.parse import unquote

import durable
import private

LEVELS = ("prototype", "standard", "technical")
SPEC, STYLE = "specification", "style-guide"
MADE = "<!-- overlord:standard-document -->"  # tells it from a file of the project with the same name
FORM = "<!-- overlord:form 3 -->"  # what a document is asked for: that of the version by which it was made, raised or reopened for a release. 2 is v0.14 (the tables and
FORMS = re.compile(r"<!-- overlord:form (\d+) -->")  # records below), 3 is v0.17 (at technical the proofs and the length)
LONGEST = 8000  # words of the main document at technical
PROOFS = "Part | Proof | Command, or why none"
TABLES = {2: "Goal | Today | Target | Measured", 5: "What breaks | What the user sees | Who tries again | How often | When it stops"}
RECORD = ("Offered by", "Used by", "Input", "Result", "Errors", "Time limit", "Repeated or late", "Older versions")
REQUIRED = "<!-- overlord:require-specification -->"  # in info.md of new projects, and of those that made a specification
PICTURE = "docs/style-guide.png"
NARROW = "docs/style-guide-narrow.png"
TOKENS = "docs/style-guide.tokens.json"
FINISHED = "docs/specification/finished.md"
BRIEF = "overlord/docs/brief.md"  # the first words of the user
AGAIN = "<!-- overlord-spec-review again -->"
UNDERLINED = re.compile(r"(?:\A|(?<=\n\n))(?![-*+>#|])(\S.*)\n(?:=+|--+)[ \t]*$", re.M)  # the other way to write a heading
HEADING = re.compile(r"^## (\d+)\. (.+?)[ \t]*$", re.M)
OTHER = re.compile(r"^## (?!\d+\. )", re.M)
NOTE = re.compile(r"<!-- (prototype|standard|technical): (.*?) -->\n?", re.S)
MARK = re.compile(r"<!-- write: .*?-->", re.S)  # still open
COMMENT = re.compile(r"<!--.*?-->", re.S)
ROW_LIKE = re.compile(r"^(?:(?:[-*+]|\d+[.)]|#{1,6})[ \t]+(?:\[.\][ \t]+)?(?:<[^>]*>)*|\|[ \t]*)[*_`[(]*(N?FR[-\u2010-\u2013 ]?\d[^\W_]*(?:\.\d+)*)"
                      r"|^(?:[ \t]+(?:[-*+]|\d+[.)])[ \t]+(?:\[.\][ \t]+)?)?[*_`[]*(N?FR-?\d[^\W_]*)[*_`]*(?::|[ \t]+[—–-][ \t])", re.I)
ROW = re.compile(r"^[-*+][ \t]+\*{0,2}(N?FR-[1-9]\d*)\b(?!\.\d):?\*{0,2}[ \t]*[:—–-]?[ \t]*(.*)$")
LATER = re.compile(r"^(?:[-*+]|\d+[.)])[ \t]+\*{0,2}(N?FR-[1-9]\d*)\b(?!\.\d)", re.M)
NAMED = re.compile(r"(?<![\w/-])N?FR-\d+")
UNSAID = re.compile(r"\bTBD\b|\bTODO:|\?\?\?")
LATE = re.compile(r"\bto be (?:decided|defined|determined)\b", re.I)
VAGUE = re.compile(r"\b(?:fast|quick(?:ly)?|slow|easy|easily|simple|intuitive|user-friendly|scalable|robust|secure|modern|efficient(?:ly)?|appropriate|as needed|etc)\b", re.I)
LINK = re.compile(r"\]\((?:<([^>#]*)(?:#([^>]*))?>|([^)#\s]*)(?:#([^)\s]*))?)[^)]*\)")
FAR = re.compile(r"[a-z][a-z+.-]*:", re.I)  # a link that leaves the project
CODE = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")
NAMED_LINK = r" {0,3}\[(?!\^)[^\]]+\]:[ \t]+<?(?=[^\s./#]*[./#]\S*[ \t]*(?:[\"'(].*)?$)"  # “[name]: path "title"”, and no footnote or note
HEX = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
NOTES = re.compile(r"(?:used?|for|where|notes?|why)\b", re.I)  # columns that are no theme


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
    origin: str = ""  # whose idea it was: "user ..." or "proposed ..."

    @property
    def proposed(self):
        return self.origin.lower().startswith("proposed")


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
    return MADE in text  # a file of the project's own may well have a Level line and numbered headings


def stranger(root, kind=SPEC):
    """What to say when a file of the project's own stands where the standard document belongs, or ""."""
    if exists(root, kind):
        return ""
    if not file(root, kind).is_file():
        there = [name for name in (PICTURE, NARROW) if kind == STYLE and (Path(root) / name).exists()]
        return f"There is a {there[0]} already, but no standard style guide. When it is the user's, ask them to let you rename it. When Overlord made it, delete it." if there else ""
    return (f"The project has a docs/{kind}.md without Overlord's line. When it is the standard document and only lost the line {MADE}, put it back below “Level:”. "
            f"When it is the project's own, ask the user to let you rename it, such as to docs/{kind}-original.md, then make the standard document from it: work.py {'spec' if kind == SPEC else 'style'} --level LEVEL --file docs/{kind}-original.md.")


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
    return _uncommented("\n".join(out))


def _uncommented(text):
    """The text with its comments blanked out. A “<!--” inside code begins none."""
    return COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), CODE.sub(lambda m: m[0].replace("<!--", "    "), text))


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


def form(text):
    """The number of what the document is asked for."""
    found = FORMS.search(text)
    return int(found[1]) if found else 1


def reopened(text):
    """The document with the line by which it is asked for what is asked today."""
    return FORMS.sub(FORM, text, count=1) if FORMS.search(text) else text.replace(MADE, f"{MADE}\n{FORM}", 1)


def grown(text, kind, to, name=""):
    """The document at a level: new sections come in, written ones stay as they are and say what the level adds."""
    if to not in LEVELS:
        raise ValueError(f"Choose a level: {', '.join(LEVELS)}.")
    head, standard = template(kind)
    if text:
        head, sections, rest = _split(text)
        before = level(text)
        if LEVELS.index(to) < LEVELS.index(before):
            raise ValueError(f"The document is at level {before} already, and nothing is taken out again. For a lower one change its “Level:” line yourself.")
        head = re.sub(r"^Level:.*$", f"Level: {to}", head, count=1, flags=re.M)
        head = reopened(head) if kind == SPEC and to != before else head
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
    lines = [line.strip() for line in _uncommented(body).splitlines()]
    heads = {n for n, line in enumerate(lines) if n + 1 < len(lines) and re.fullmatch(r"\|[-:| ]+\|", lines[n + 1])}
    return any(re.search(r"\w", line) and not line.startswith("#") and n not in heads for n, line in enumerate(lines))


def _part(body, title, must=True):
    """(begin, end) of the text under a ### heading, found by its words without its number."""
    seen = _hidden(body)
    start = re.search(rf"^###[ \t]+(?:[\d.]+[ \t]+)?{re.escape(title)}[ \t]*$", seen, re.M | re.I)
    if not start:
        if must:
            raise ValueError(f"Section 3 needs the heading “### {title}”, in exactly these words.")
        return 0, 0
    stop = re.search(r"^#{1,3} ", seen[start.end():], re.M)
    return start.end(), start.end() + stop.start() if stop else len(body)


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
            if extra := re.match(r"[ \t]*[-*+][ \t]+[*_]{0,2}(Check|Done|From(?=[*_]{0,2}:[*_]{0,2}[ \t]*(?i:user|proposed)\b))[*_]{0,2}:[*_]{0,2}[ \t]*(.*)$", seen[n]):
                part = extra[1].lower().replace("from", "origin")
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
    found, (begin, end) = {}, _part(section.body, "Not in this release")
    off, above = section.body[begin:end], section.body[:begin] + "\n" + section.body[end:]
    again = {r.id for r in _requirements_in(off)}  # 3.3 may name an ID with the reason
    for requirement in _requirements_in(section.body):
        if requirement.id not in found:
            found[requirement.id] = requirement
        elif requirement.id in again:
            again.discard(requirement.id)
        else:
            raise ValueError(f"{requirement.id} stands twice in section 3.")
    later = LATER.findall(_hidden(off))
    read_there = {r.id for r in _requirements_in(above)}
    unread = [i for line in _hidden(above).split("\n") if (m := ROW_LIKE.match(line)) and (i := m[1] or m[2]) not in read_there]
    if odd := [i for i in unread if not re.fullmatch(r"N?FR-[1-9]\d*", i)]:
        raise ValueError(f"Write the IDs {', '.join(odd[:5])} like FR-1 or NFR-12, with no zero in front and nothing behind the number.")
    if unread:
        raise ValueError(f"{', '.join(unread[:5])} cannot be read. Write each requirement as a row of its own: “- **{unread[0]}**: what it does”, with “  - Check: ...” below it. One that an earlier release finished is named in a sentence, not in a row.")
    if put := [m[1] or m[2] for line in _hidden(off).split("\n") if (m := ROW_LIKE.match(line)) and (m[1] or m[2]) not in later]:
        raise ValueError(f"Write {', '.join(put[:5])} under 3.3 as a row of its own: “- {put[0]}, since ...”. Or name it inside a sentence.")
    if unknown := sorted(set(later) - set(found)):
        raise ValueError(f"3.3 names {', '.join(unknown)}, which no list above has.")
    return found, later


def accessible(root):
    """Whether a requirement names a standard for accessibility: "yes", "later" when the user left it out of this release, or "".
    One that an earlier release finished goes on counting, since new screens must not break it."""
    found, later = requirements(read(file(root)))
    own = [i for i, r in {**finished(root), **found}.items() if for_everybody(f"{r.text} {r.check}")]
    return "yes" if any(i not in later for i in own) else "later" if own else ""


def for_everybody(words):
    """Whether a requirement names a standard for accessibility."""
    return bool(re.search(r"\bWCAG\b|\bEN 301 549\b|\bSection 508\b|accessibility\.md", words, re.I))


def accepted(text):
    """What the user agrees to: {ID: digest of the row} of all that is not put off."""
    found, later = requirements(text)
    return {i: hashlib.sha256(json.dumps([" ".join(part.split()) for part in (r.text, r.check, r.done)]).encode()).hexdigest()[:8]
            for i, r in sorted(found.items()) if i not in later}


def finished(root):
    """Requirements of earlier releases, which have a file of their own so that the document stays readable."""
    doc = Path(root) / FINISHED
    return {r.id: r for r in _requirements_in(read(doc))} if doc.is_file() else {}


def count(text):
    """The words of a text, without its comments and the lines of its tables."""
    return sum(bool(re.search(r"\w", word)) for word in _uncommented(text).split())


def too_long(root):
    """What to say when the main document of level technical is more than one sitting, or ""."""
    text = read(file(root))
    long = count(text)
    if level(text) != "technical" or long <= LONGEST:
        return ""
    sections = _split(text)[1]
    most = sorted(((count(s.body), n) for n, s in sections.items()), reverse=True)[:3]
    return (f"docs/specification.md has {long:,} words, and at technical at most {LONGEST:,}. The longest sections are {', '.join(f'{n} ({size:,})' for size, n in most)}. "
            "Move the detail of a part into its chapter, docs/specification/<subject>.md"
            + (", and the decisions into files of their own: work.py spec --decisions-to-files." if 11 in sections and re.search(r"^### D-\d+\b", sections[11].body, re.M) else "."))


def words(root, kind=SPEC):
    """How many words the document has, and those that it was made from."""
    every = lambda docs: sum(count(read(doc)) for doc in docs)  # noqa: E731
    return every([file(root, kind), *chapters(root, kind)]), every(path for name, path in originals(root, kind)[0].items() if name != BRIEF)


def in_scope(text):
    """The requirements of this release: not done before, and not put off."""
    found, later = requirements(text)
    return {i: r for i, r in found.items() if not r.done and i not in later}


def _quality(text, at, early, before=()):
    """What a machine can see is missing in the requirements and what hangs on them."""
    problems, hints = [], []
    try:
        found, later = requirements(text)
        now, own = in_scope(text), _split(text)[1][3].body
    except ValueError as error:
        return [str(error)], []
    if said := sorted((set(re.findall(r"N?FR-\d+", _hidden(own[slice(*_part(own, "Not in this release"))]))) & set(now)) - set(later)):
        hints.append(f"3.3 mentions {', '.join(said)} without a row of its own, so this stays in the release. When it has to wait, add “- {said[0]}, since ...”.")
    if strange := [i for i in dict.fromkeys(NAMED.findall(_hidden(own))) if i not in found and i not in before]:
        hints.append(f"Section 3 mentions {', '.join(strange)}, but no row defines it. Write a requirement as “- **{strange[0]}**: ...”.")
    if clash := [i for i, r in found.items() if not r.done and i in before]:
        problems.append(f"{clash[0]} stands in {FINISHED} already, from an earlier release. Give a new requirement an ID of its own. When it replaces the old one, delete the old row there.")
    if not any(i.startswith("FR-") for i in (now if early else found)):  # later all of them may be finished
        problems.append("3. Requirements: name at least one functional requirement for this release, such as “- **FR-1**: ...”.")
    for i, r in found.items():
        if r.done:
            continue
        bare = lambda words: re.sub(r"\W+", " ", words).strip().lower()  # noqa: E731
        if not r.check:
            problems.append(f"{i} has no “Check:” line. Write below it: “  - Check: ...”.")
        elif bare(r.check) == bare(r.text):
            problems.append(f"The check of {i} only repeats it. Name an input or a situation, and the result.")
        if (word := VAGUE.search(r.text)) and not re.search(r"\d", r.text + r.check):
            hints.append(f"{i} says “{word[0]}” without a number.")
    sections = _split(text)[1]
    doubts = sections[15].body if 15 in sections else ""
    for line in re.split(r"\n(?=-[ \t])", doubts[slice(*_part(doubts, "Open questions", must=False))].strip()):
        if re.match(r"-[ \t]+\*{0,2}Q-\d+", line) and not re.search(r"Decide\s+by[*_]{0,2}:[*_]{0,2}[ \t]*\n?[ \t]*\w", line):
            problems.append(f"15. {line.strip('- ')[:40]}…: say “Decide by:” with a module or a date.")
    if at != "prototype" and 6 in sections and _written(sections[6].body) and not re.search(r"(?:```|~~~)[ \t]*mermaid|!\[|<img", sections[6].body):
        problems.append("6. System overview has no diagram.")
    if at == "technical" and 14 in sections and _written(sections[14].body):
        if missing := [i for i in now if not re.search(rf"\b{i}\b", sections[14].body)]:
            problems.append(f"14. Verification has no required result for {', '.join(missing)}.")
    return problems, hints


def _unformed(number, body):
    """What the table or the records of a section lack, or ""."""
    if number in TABLES:
        names = TABLES[number].lower().split(" | ")
        for rows in _tables(body):
            head = [cell.lower() for cell in rows[0]]
            if head[0] == names[0] and set(names) <= set(head) and rows[1:] and all(re.search(r"\w", row[head.index(name)]) for row in rows[1:] for name in names):
                return ""
        return f" needs the table “{TABLES[number]}” with every cell filled. What nobody knows is “unknown”, never invented."
    seen = _hidden(body)
    records = list(re.finditer(r"^###+[ \t]+(?:[\d.]+[ \t]+)?Interface:[ \t]*(\S.*?)[ \t]*$", seen, re.M | re.I))
    if not records:
        return " needs a record “### Interface: <name>” for each interface (guides/specification.md, 6), or “### Interface: none” with the reason below it."
    for record in records:
        if re.match(r"none\b", record[1], re.I):
            continue
        after = re.search(r"^#", seen[record.end():], re.M)
        end = record.end() + after.start() if after else len(body)
        lines = list(re.finditer(rf"^[ \t]*[-*+][ \t]+[*_]{{0,2}}({'|'.join(RECORD)})[*_]{{0,2}}:", seen[:end], re.M | re.I))
        lines = [line for line in lines if line.start() > record.end()]
        said = {line[1].lower() for line, following in zip(lines, [*(one.start() for one in lines[1:]), end]) if re.search(r"[^\W_]", body[line.end():following])}
        if missing := [name for name in RECORD if name.lower() not in said]:
            return f": the interface “{record[1]}” does not say: {', '.join(missing)}."
    return ""


def _links_to(root, kind, chapter, body):
    return f"{kind}/{chapter.relative_to(file(root, kind).with_suffix('')).as_posix()}" in unquote(body)


def _with_chapters(root, kind, body):
    """A section with the chapters that it links to."""
    return "\n\n".join([body, *(read(doc) for doc in chapters(root, kind) if _links_to(root, kind, doc, body))])


def part_names(text):
    """The parts that a cell or a list names: “`api`, `cli` (Rust)” names api and cli."""
    plain = re.sub(r"\([^()]*\)|[`*]", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text))
    return [" ".join(name.split()).casefold() for name in plain.split(",") if name.strip()]


def parts(root):
    """{part: its row} from the tables of section 7 that begin with “Part”, or None when the project is not asked for proofs."""
    text = read(file(root)) if exists(root) else ""
    if form(text) < 3 or not re.search(r"^Level:[ \t]*technical[ \t]*$", text, re.M | re.I):
        return None
    section = _split(text)[1].get(7)
    return {name: row for rows in _tables(section.body if section else "") if rows[0][0].lower() == "part" for row in rows[1:] for name in part_names(row[0])}


def _command(root, said):
    """The one command in backticks in a cell, or "". A folder, or a file that no system runs, is none."""
    found = [m[0].strip("`").strip() for m in CODE.finditer(said)]
    runs = len(found) == 1 and not re.fullmatch(r"\S+\.(?!(?:sh|bash|py|ps1|bat|cmd|exe|js|mjs|ts|rb|pl)$)\w+|\S*[\\/]|(?:\./)?docs[\\/]\S*", found[0])
    return found[0] if runs and not (Path(root) / found[0]).is_dir() else ""


def _answers(root):
    """({part: [(its proof, its command)]}, {part: the proof that has no command}) from the table of section 14. “none” with a reason has the command ""."""
    section, found, bare = _split(read(file(root)))[1].get(14), {}, {}
    for rows in _tables(_with_chapters(root, SPEC, section.body) if section else "", str.strip):
        if [cell.lower() for cell in rows[0][:2]] != ["part", "proof"]:
            continue
        for names, proof, *more in rows[1:]:
            said, proof = more[0] if more else "", proof.strip("`* ")
            none = re.match(r"none\b", proof, re.I)
            command = "" if none or re.match(r"(?:no|not|without|normal|n/a)\b|\W*$", proof, re.I) else _command(root, said)
            for name in part_names(names):
                if command or none and re.search(r"\w", said + proof[4:]):
                    found.setdefault(name, []).append((proof, command))
                elif proof and not none:
                    bare[name] = proof
    return found, bare


def proofs(root):
    """{part: [(its proof, its command)]} for each answer in the table of section 14. “none” has the command ""."""
    return _answers(root)[0]


def unanswered(root):
    """What section 14 has to say about proofs and does not, or ""."""
    known = parts(root)
    if known is None:
        return ""
    if not known:
        return "7. Parts and interfaces needs the table that begins with “Part”, a row for each part."
    found, bare = _answers(root)
    if wrong := next((name for name in known if name in bare), None):
        return (f"14. Verification: {wrong} has the proof “{bare[wrong]}” without its one command in backticks, such as `cargo kani`. Put no other backticks into that cell. "
                "Where no proof is needed, write “none” with the reason.")
    if open_ones := [name for name in known if name not in found]:
        return (f"14. Verification needs the table “{PROOFS}” with an answer for each part of section 7: {', '.join(open_ones)}. “none” needs its reason "
                "(guides/specification.md, 1).")
    return ""


def about(root, names):
    """The chapters of these parts: those that their rows in section 7 link to, and those that have their name."""
    known = parts(root) or {}
    linked = " ".join(" ".join(known[name]) for name in names if name in known)
    return [doc for doc in chapters(root) if doc.stem.casefold() in {name.replace(" ", "-") for name in names} or _links_to(root, SPEC, doc, linked)]


def _cell(text):
    """A cell without the marks of code around all of it, and without a line that would end it."""
    return re.sub(r"^`([^`]*)`$", r"\1", text.strip().replace("|", "/"))


def _rows(text, change=_cell):
    return [[change(c) for c in line.strip().strip("|").split("|")] for line in text.splitlines()
            if line.lstrip().startswith("|") and not re.fullmatch(r"[|\-: ]+", line.strip())]


def contrast(one, two):
    """The contrast of two colors as WCAG defines it, from 1 to 21."""
    def light(color):
        parts = [int(color[n:n + 2], 16) / 255 for n in (1, 3, 5)]
        return sum(w * (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4) for w, p in zip((0.2126, 0.7152, 0.0722), parts))
    low, high = sorted((light(one), light(two)))
    return (high + 0.05) / (low + 0.05)


def _long(color):
    return color if len(color) > 4 else "#" + "".join(2 * c for c in color[1:])


def tokens(text):
    """The tables that begin with “Token”, in the format 2025.10 of the W3C's Design Tokens Community Group, and what is wrong in them."""
    sections, made, wrong = _split(text)[1], {}, []
    for number, section in sections.items():
        if MARK.search(section.body):
            continue
        kind = {2: "color", 3: "text", 4: "size", 9: "motion", 11: "color"}.get(number)
        for rows in _tables(section.body):
            if rows[0][0].lower() != "token" or not kind and "value" not in map(str.lower, rows[0]):
                continue  # such as a table that says which component uses which token
            head = [cell.lower() for cell in rows[0]]
            for row in rows[1:]:
                name, cells = row[0], dict(zip(head, row))
                if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
                    wrong.append(f"{number}. Write the token {name or '(none)'} in lower case with hyphens, such as text-muted.")
                    continue
                note = {"$description": cells["used for"]} if cells.get("used for") else {}
                if kind == "color":
                    for theme, cell in ((head[n], row[n]) for n in _themes(rows)):
                        if cell in ("", "-", "–", "—"):
                            continue
                        if not (color := HEX.fullmatch(cell.split()[0])) or re.search(r"\d ?%|alpha|opacity", cell, re.I):
                            wrong.append(f"{number}. {name} ({theme}): write the color as #12AB34, or as #12AB3480 when it lets light through.")
                            continue
                        color = _long(color[0])
                        value = {"colorSpace": "srgb", "components": [round(int(color[n:n + 2], 16) / 255, 4) for n in (1, 3, 5)], "hex": color[:7].lower()}
                        if len(color) == 9:
                            value["alpha"] = round(int(color[7:], 16) / 255, 4)
                        _put(made, ["color", theme], "color", name, value, note, wrong)
                elif kind == "text":
                    size, weight = _length(cells.get("size", "")), re.match(r"\d{3}", cells.get("weight", ""))
                    line = re.fullmatch(r"(\d+(?:\.\d+)?) ?(px|rem)?", cells.get("line height", ""))
                    spacing = _length(re.sub(r"^(?:[-–—]|normal|)$", "0", cells.get("letter spacing", ""), flags=re.I))
                    if not (size and size["value"] and weight and line and spacing and cells.get("typeface")) or line[2] not in (None, size["unit"]):
                        wrong.append(f"{number}. {name} needs a typeface, a weight such as 600, a size such as 14 px, a line height such as 20 px or 1.4, and, when it has one, a letter spacing such as -0.3 px.")
                        continue
                    faces = [face.strip(" \"'") for face in cells["typeface"].split(",")]
                    _put(made, ["text"], "typography", name, {
                        "fontFamily": faces if len(faces) > 1 else faces[0], "fontWeight": int(weight[0]), "fontSize": size, "letterSpacing": spacing,
                        "lineHeight": round(float(line[1]) / (size["value"] if line[2] else 1), 4)}, note, wrong)
                elif value := _length(cells.get("value", ""), "ms|s" if kind == "motion" else "px|rem"):
                    _put(made, [kind or "size"], "dimension" if kind != "motion" else "duration", name, value, note, wrong)
                else:
                    wrong.append(f"{number}. {name} needs a value such as {'120 ms' if kind == 'motion' else '8 px'}.")
        if number in (3, 4) and kind not in made and not any(said.startswith(f"{number}.") for said in wrong):
            wrong.append(f"{number}. {section.title} needs the table that begins with “Token”.")
    return made, wrong


def _length(text, units="px|rem"):
    """{"value": 8, "unit": "px"} of “8 px”, or None. Zero needs no unit."""
    found = re.fullmatch(rf"(-?\d+(?:\.\d+)?) ?({units})?", text.strip())
    if not found or (not found[2] and float(found[1])):
        return None
    return {"value": float(found[1]) if "." in found[1] else int(found[1]), "unit": found[2] or units.split("|")[0]}


def _put(made, path, kind, name, value, note, wrong):
    for part in path:
        made = made.setdefault(re.sub(r"\W+", "-", part).strip("-"), {})
    made["$type"] = kind
    if name in made:
        wrong.append(f"The token {name} stands twice under {' '.join(path)}.")
    made[name] = {"$value": value, **note}


def _token_file(root):
    """The file for code and design programs, made from the tables of the style guide and its chapters."""
    made = tokens(_whole(root))[0]
    made["$extensions"] = {"overlord": {"madeFrom": "style-guide.md"}}  # tells it from a file of the project's own
    return private.clean(json.dumps(made, indent=2, ensure_ascii=False)) + "\n"


def own_tokens(root):
    """Whether the token file was made here. Programs for design write files with the same name."""
    try:
        return isinstance(json.loads(read(Path(root) / TOKENS))["$extensions"]["overlord"]["madeFrom"], str)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def tokens_stale(root):
    """Whether the style guide says something else than the file that code takes its values from."""
    path = Path(root) / TOKENS
    return exists(root, STYLE) and own_tokens(root) and read(path) != _token_file(root)


def write_tokens(root):
    path = inside(root, Path(root) / TOKENS)
    if path.is_file() and not own_tokens(root):
        raise ValueError(f"{TOKENS} is a file of the project's own. Ask the user to let you give it another name; this one is made from the style guide.")
    durable.write(path, _token_file(root))


def _whole(root):
    """The style guide with the tables of its chapters in the sections that link to them."""
    head, sections, rest = _split(read(file(root, STYLE)))
    left = chapters(root, STYLE)
    for number in (2, 3, 4, 9, 11, *sections):  # the sections with tables of tokens first, each chapter once
        section = sections.get(number)
        for chapter in list(left) if section else ():
            if _links_to(root, STYLE, chapter, section.body):
                left.remove(chapter)
                section.body += "\n\n" + "\n".join(line for line in _hidden(read(chapter)).split("\n") if not re.match(r"##? ", line))
    return _joined(head, sections, rest)


def _tables(body, change=None):
    """The rows of every table in a text, each with its head."""
    blocks = [_rows("\n".join(lines), change or _cell) for is_table, lines in groupby(_hidden(body).split("\n"), lambda line: line.lstrip().startswith("|")) if is_table]
    return [[[cell.strip("*") for cell in row] + [""] * (len(rows[0]) - len(row)) for row in rows] for rows in blocks if rows]


def _themes(rows):
    """Which columns of a table of colors are themes, such as dark and light."""
    return [n for n, name in enumerate(rows[0]) if n and not NOTES.match(name) and (name.lower() in ("dark", "light") or any(HEX.match(row[n]) for row in rows[1:]))]


def _colors(text):
    """Pairs of the style guide that cannot be read well enough, or that name a token without a color."""
    section = _split(text)[1].get(2)
    if not section or MARK.search(section.body):
        return []
    tables = _tables(section.body)
    pairs = [row for rows in tables if rows[0][0].lower() == "foreground" for row in rows[1:]]
    colored = [rows for rows in tables if rows[0][0].lower() == "token"]
    if not any(rows[1:] for rows in colored) or not pairs:
        return ["2. Color needs the table that begins with “Token”, and under “Contrast pairs” the one that begins with “Foreground”."]
    themes, problems = {}, []
    for rows in colored:
        for row in rows[1:]:
            for n in _themes(rows):
                values = themes.setdefault(rows[0][n], {})
                if color := HEX.search(row[n]):
                    values[row[0].lower()] = _long(color[0])
    if not any(themes.values()):
        return ["2. Color: the tokens need values like #12AB34 in a column for each theme."]
    problems += [f"2. Color: the column {theme} has no value like #12AB34." for theme, values in themes.items() if not values]
    for row in pairs:
        if len(row) < 3 or not re.match(r"\d", row[2]):
            problems.append(f"2. The pair {' / '.join(row)} needs two tokens and the least contrast.")
            continue
        least = float(re.match(r"\d+(?:[.,]\d+)?", row[2])[0].replace(",", "."))
        if least < 3:
            problems.append(f"2. {row[0]} on {row[1]}: WCAG 2.2 asks for at least 3, and for 4.5 when it is text of usual size.")
        for theme, colors in themes.items():
            if missing := [name for name in row[:2] if name.lower() not in colors]:
                problems.append(f"2. {' and '.join(missing)} has no color like #12AB34 in the column {theme}.")
                continue
            front, back = (colors[name.lower()] for name in row[:2])
            if len(back) == 9:
                problems.append(f"2. {row[1]} ({theme}) lets through what lies under it. Name the color that comes out, or pair {row[0]} with the surface below.")
                continue
            has = contrast(_over(front, back), back)
            if has < least - 0.005:
                problems.append(f"2. {row[0]} on {row[1]} ({theme}) has a contrast of {has:.2f}, and needs {least:g}.")
    return problems


def _over(front, back):
    """The color that comes out when a color that lets light through lies on another."""
    if len(front) == 7:
        return front
    share = int(front[7:], 16) / 255
    return "#" + "".join(f"{round(int(front[n:n + 2], 16) * share + int(back[n:n + 2], 16) * (1 - share)):02X}" for n in (1, 3, 5))


def anchors(text):
    """(the names that GitHub gives to the headings, in their order; those set by hand)"""
    seen, names, count = UNDERLINED.sub(r"# \1", _hidden(text)), [], Counter()
    for heading in re.findall(r"^#{1,6}[ \t]+(.+?)[ \t#]*$", seen, re.M):
        name = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).lower()
        name = re.sub(r"[^\w\- ]", "", name).replace(" ", "-")
        names.append(f"{name}-{count[name]}" if count[name] else name)
        count[name] += 1
    return names, re.findall(r"<[a-z][^>]*?\s(?:id|name)=[\"']([^\"']+)", seen, re.I)


def _anchors(text):
    return {name for names in anchors(text) for name in names}


def belongs(root, name):
    """Whether a file is a part of the standard documents: the document, its chapters, the pictures in docs/ that they show, or the tokens."""
    if name == TOKENS:
        return own_tokens(root)
    here, kinds = (Path(root) / name).resolve(), [kind for kind in (SPEC, STYLE) if name.startswith("docs/") and exists(root, kind)]
    return any(name == f"docs/{kind}.md" or name.startswith(f"docs/{kind}/") and name.endswith(".md")
               or any(not FAR.match(picture) and aim(root, doc, picture) == here for doc in (file(root, kind), *chapters(root, kind)) for picture in pictures(doc)) for kind in kinds)


def aim(root, doc, link):
    """Where a link or a picture in a document leads. “/” at its start means the project's folder."""
    return ((Path(root) if link[:1] == "/" else doc.parent) / unquote(link).lstrip("/")).resolve()


def pictures(doc):
    """The names of all pictures that a document shows, wherever they stand in a line."""
    text = CODE.sub("", _hidden(read(doc)))
    return [(a or b or c) for a, b, c in re.findall(r"!\[[^\]]*\]\((?:<([^>\n]+)>|([^)\s]+))[^)\n]*\)|<img\b[^>]*?\bsrc=[\"']([^\"']+)", text, re.I)]


def chapters(root, kind=SPEC):
    """Long parts of the document in files of their own."""
    return sorted((Path(root) / "docs" / kind).glob("**/*.md"))


def problems(root, kind=SPEC, parts=("what", "how", "all"), design=False):
    """What is still missing in the document for its level, and what a second look should go to. `design`: while the design is written, its length counts too."""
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
            found.append(f"{name} is open: write it, then delete its note <!-- write: ... -->.")
        elif not _written(own.body):
            found.append(f"{name} is empty.")
        elif number != 15 and (word := UNSAID.search(_hidden(own.body))):
            found.append(f"{name} says “{word[0]}”. Decide it{', or make it an open question in 15' if kind == SPEC else ''}.")
        elif kind == SPEC and form(text) > 1 and at != "prototype" and number in (*TABLES, 7, 12) and (gap := _unformed(number, _with_chapters(root, kind, own.body))):
            found.append(name + gap)
        elif number != 15 and (word := LATE.search(_hidden(own.body))):
            hints.append(f"{name} says “{word[0]}”. If that is about this project, decide it{' or make it an open question in 15' if kind == SPEC else ''}.")
    for doc in chapters(root, kind) if "how" in parts else ():
        seen = read(doc)
        if doc != Path(root) / FINISHED and (open_mark := MARK.search(seen) or UNSAID.search(_hidden(seen))):
            found.append(f"The chapter {doc.name} is open: it still says “{open_mark[0][:40]}”.")
    for doc in (file(root, kind), *chapters(root, kind)):
        for link in LINK.findall(CODE.sub("", _hidden(read(doc)))):
            target, anchor = link[0] or link[2], link[1] or link[3]
            if FAR.match(target) or not (target or anchor):
                continue
            there = aim(root, doc, target) if target else doc
            if not there.exists() or (anchor and there.suffix == ".md" and unquote(anchor) not in _anchors(read(there))):
                found.append(f"The link to {target}{'#' + anchor if anchor else ''} in {doc.name} leads nowhere.")
    if kind == SPEC:
        more, vague = _quality(text, at, "how" not in parts, finished(root))
        hints += vague
        early = [p for p in more if not p.startswith(("6.", "14."))]
        found += more if "how" in parts else early
        if "how" in parts and not any(gap.startswith(("7.", "14.")) for gap in found) and (gap := unanswered(root)):
            found.append(gap)
        if "how" in parts and (long := too_long(root)):  # never in the middle of the work: from the next release or a change of level, until the second reader has read it
            binds = form(text) > 2 and (design or unread(root, "how"))
            (found if binds else hints).append(long + ("" if binds else " It binds from the next release or a change of level."))
    else:
        whole = _whole(root)
        found += _colors(whole) + tokens(whole)[1]
    if open_rows := [f"{row[0]}: {row[1]}" for row in sources(root, kind) if not re.match(r"\d|left out: *\S|\S+\.md\b", row[2], re.I)]:
        found.append(f"{len(open_rows)} parts of the user's own document have no place yet in overlord/docs/{kind}-sources.md: "
                     + "; ".join(open_rows[:5]) + ("; ..." if len(open_rows) > 5 else ""))
    hints += [f"{name} in overlord/docs/{kind}-sources.md lies outside of the project, so it is not read. Copy it into the project and name the copy there." for name in originals(root, kind)[1]]
    return found, hints


def sources_file(root, kind):
    return Path(root) / "overlord" / "docs" / f"{kind}-sources.md"


def sources(root, kind=SPEC):
    """[file, heading, where it is now] for each part of the documents that the user brought."""
    doc = sources_file(root, kind)
    return [(row + ["", "", ""])[:3] for row in _rows(read(doc))[1:]] if doc.is_file() else []


def originals(root, kind=SPEC):
    """The texts in that list by name, and the names that lie outside of the project: those are never opened."""
    paths = {row[0]: (Path(root) / row[0]).resolve() for row in sources(root, kind)}
    outside = [name for name, path in paths.items() if not path.is_relative_to(Path(root).resolve())]
    return {name: path for name, path in paths.items() if name not in outside and path.suffix.lower() in (".md", ".markdown", ".txt") and path.is_file()}, outside


def source(root, kind, name):
    """A document that the user brought, when it can be one."""
    path, doc = (Path(root) / name).resolve(), file(root, kind).resolve()
    if not path.is_file() or not path.is_relative_to(Path(root).resolve()):
        raise ValueError(f"Put the document into the project first: {name} is not a file in it.")
    if path == doc:
        raise ValueError(f"{name} is the standard document itself. Give your own one another name first.")
    if path.is_relative_to(doc.with_suffix("")):
        raise ValueError(f"{name} lies where the chapters of the standard document go. Ask the user to let you move it, such as to docs/.")
    return path


def add_source(root, kind, name):
    """List every part of a document that the user brought, so that nothing of it is lost. The document stays as it is."""
    root, path = Path(root).resolve(), source(root, kind, name)
    name = path.relative_to(root).as_posix()
    rows = sources(root, kind)
    if any(row[0] == name for row in rows):
        return
    headings = []
    if path.suffix.lower() in (".md", ".markdown"):
        text = UNDERLINED.sub(r"# \1", read(path))
        found = list(re.finditer(r"^#{1,3}[ \t]+(.+?)[ \t#]*$", _hidden(text), re.M))
        ends = [m.start() for m in found[1:]] + [len(text)]
        headings = [m[1] for m, end in zip(found, ends) if re.search(r"^(?!#)\s*\S", text[m.end():end], re.M)]  # not those with nothing under them
    whole = "the whole text" if path.suffix.lower() in (".md", ".markdown", ".txt") else "(add one row for each of its parts)"
    new = [f"| {name} | {_cell(heading)} |  |" for heading in headings or [whole]]
    doc = inside(root, sources_file(root, kind))
    if rows:  # whatever else stands in the list stays
        lines = read(doc).rstrip("\n").split("\n")
        at = max(n for n, line in enumerate(lines) if line.lstrip().startswith("|")) + 1
        lines[at:at] = new
    else:
        lines = ["# Where the parts of the original document are now", "",
                 f"The last column names the section of docs/{kind}.md, such as 3.1, the file of a chapter, or “left out: ” with the reason. "
                 "The original stays as it is.", "", "| Document | Part | Now in |", "|---|---|---|", *new]
    durable.write(doc, private.clean("\n".join(lines)) + "\n")


def _statements(text):
    """Every sentence, list item and cell of a table, with the heading above it, and its telling words."""
    heading, code = "", False
    for line in UNDERLINED.sub(r"# \1", _uncommented(text)).splitlines():
        if re.match(r"\s*(```|~~~)", line):
            code = not code
        elif found := re.match(r"#{1,6}[ \t]+(.+?)[ \t#]*$", line):
            heading = heading if code else found[1]
        elif not re.match(r"\s*(?:\|[-:| ]+\|\s*$|\[[^\]]+\]:)", line):
            plain = re.sub(r"!?\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])", r"\1", line)
            for part in re.split(r"(?<=[.!?;])\s+|(?<!\\)\|", plain):
                yield heading, part.strip(" \t-*>"), set(re.findall(r"[^\W\d_]{4,}|\d+(?:[.,]\d+)*", part.lower()))


def said_about(root, question, *more, least=0.3, most=3):
    """The lines of the specification, its decisions and the files `more` that share the most telling words with a question: one may answer it."""
    telling = lambda text: {word[:6] for word in re.findall(r"[^\W\d_]{3,}", text.lower())}  # its first letters: “tests” is “test...” too  # noqa: E731
    lines = [(f"{doc.relative_to(root).as_posix()}:{n}", line, telling(line)) for doc in (file(root), *chapters(root), *more) if doc.is_file()
             for n, line in enumerate(_hidden(read(doc)).splitlines(), 1) if line.strip()]
    often, asked = Counter(word for *_, words in lines for word in words), telling(question)
    worth = {word: log(len(lines) / often[word]) for word in asked if often[word]}
    found = [(sum(worth[word] for word in asked & words) / (1 + len(words) / 60), place, line) for place, line, words in lines if len(asked & words) > 1]
    enough = least * sum(sorted(worth.values())[-8:])  # a long question has much that no line answers
    return [f"{place}: {line.strip(' -*>|')[:300]}" for value, place, line in sorted(found, key=lambda one: -one[0])[:most] if value and value >= enough]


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
    for name, path in originals(root, kind)[0].items():
        skipped = {row[1] for row in sources(root, kind) if row[0] == name and re.match(r"left out: *\S", row[2], re.I)}
        for heading, part, words in _statements(read(path)) if "the whole text" not in skipped else ():
            if len(words) < 4 or _cell(heading) in skipped:
                continue
            seen = Counter(n for word in words for n in places.get(word, ()))
            if max(seen.values(), default=0) < least * len(words):
                gone.setdefault(heading, []).append(part)
    return gone


def twice(root, least=0.9, most=10):
    """Statements of a technical specification that stand nearly word for word in more than one place: [{words, in}]. A hint: which place is the home?"""
    if level(read(file(root))) != "technical":
        return []
    said = []
    for doc in (file(root), *chapters(root)):
        if doc.parent.name == "decisions" or doc == Path(root) / FINISHED:
            continue  # a decision says again what it decided, and a finished requirement what holds
        text = read(doc)
        if doc == file(root):
            text = "\n\n".join(f"## {s.number}. {s.title}\n\n{s.body}" for s in _split(text)[1].values() if s.number not in (11, 18))
        said += [(f"{doc.relative_to(root).as_posix()}: {heading}", part, words) for heading, part, words in _statements(_hidden(text)) if len(words) >= 8]
    often, rare, found = Counter(word for _, _, words in said for word in words), {}, {}
    for n, (place, part, words) in enumerate(said):
        ordered = sorted(words, key=lambda word: (often[word], word))[:len(words) - int(least * len(words)) + 1]  # two that are alike share one of these
        near = sorted({other for word in ordered for other in rare.get(word, ())})
        first = next((other for other in near if len(words & said[other][2]) >= least * max(len(words), len(said[other][2]))), None)
        if first is not None:
            found.setdefault(first, []).append(place)
            continue
        for word in ordered:
            rare.setdefault(word, []).append(n)
    return [{"words": said[n][1][:160], "in": [said[n][0], *places]} for n, places in list(found.items())[:most]] + ([{"more": len(found) - most}] if len(found) > most else [])


def add(text, functional=(), quality=(), floors=None):
    """Put requirements into section 3 with the next free IDs, or with their own as (ID, text, check). An empty check is still to be written."""
    head, sections, rest = _split(text)
    found, _ = requirements(text)
    for values, prefix, title in ((functional, "FR", "Functional requirements"), (quality, "NFR", "Quality requirements")):
        number = max([int(i.split("-")[1]) for i in found if i.startswith(prefix + "-")] + [(floors or {}).get(prefix, 0)])
        rows = []
        for value in values:
            identifier, value, check = value if isinstance(value, tuple) else ("", value, "")
            if identifier in found or any(r.text.casefold() == value.casefold() for r in found.values()):
                continue
            if not identifier:
                number += 1
                identifier = f"{prefix}-{number}"
            rows.append(f"- **{identifier}**: {value}\n  - Check: {check}".rstrip())
        if rows:
            sections[3].body = _under(sections[3].body, title, lambda old: "\n".join(filter(None, [old, *rows])))
    return _joined(head, sections, rest)


def _under(body, title, change):
    """The section with other text under one of its ### headings."""
    begin, end = _part(body, title)
    return body[:begin] + "\n\n" + change(body[begin:end].strip("\n")) + "\n\n" + body[end:].lstrip("\n")


def put_off(text, ids):
    """Name requirements under 3.3."""
    head, sections, rest = _split(text)
    sections[3].body = _under(sections[3].body, "Not in this release", lambda old: "\n".join(
        ([] if old.strip().rstrip(".").lower() == "none" else [old]) + [f"- {i}" for i in ids]))
    return _joined(head, sections, rest)


def _bare(text):
    """A text without its links and spaces, since links change when a row moves."""
    return " ".join(re.sub(r"\]\([^)]*\)", "]", text).split())


def relinked(text, moved):
    """The text with moved(target, anchor) for each link in the project, outside of code. The anchor begins with “#” or is empty."""
    def change(link):
        target, anchor = link[2], link[3] or ""
        return link[0] if FAR.match(target) or not (target or anchor) else link[1] + moved(target, anchor)
    out = []
    for line, seen in zip(text.split("\n"), _hidden(text).split("\n")):
        if line.strip() and not seen.strip():
            out.append(line)  # code
            continue
        at, new = 0, ""
        for code in [*CODE.finditer(line), None]:  # between the pieces of code in the line
            new += re.sub(rf"""(\]\(<?|\b(?:src|href)=["']|^{NAMED_LINK})([^)>#\s"']*)(#[^)>\s"']*)?""", change, line[at:code.start() if code else None]) + (code[0] if code else "")
            at = code.end() if code else at
        out.append(new)
    return "\n".join(out)


def _from_chapter(target, anchor):
    """A link of docs/ as it holds in docs/specification/."""
    target = target.removeprefix("./")
    return (target if target[:1] == "/" else target.removeprefix("specification/") if target.startswith("specification/") else f"../{target or 'specification.md'}") + anchor


def finish(text, ids, version, known=()):
    """The document without the requirements of a finished release, and their rows, each marked with the release."""
    head, sections, rest = _split(text)
    done = {i for i, r in requirements(text)[0].items() if r.done}
    lines, mine, taken = sections[3].body.split("\n"), [], set()
    for identifier, numbers in _requirement_lines(sections[3].body):
        if identifier in ids or identifier in done:
            taken.update(numbers)
            if identifier in known:  # moved before, by a run that was interrupted
                if _bare(requirements(text)[0][identifier].text) != _bare(known[identifier].text):
                    raise ValueError(f"{identifier} stands in {FINISHED} already, with other words. Keep what is true there, and give the other one a new ID.")
                continue
            mine += [lines[n] for n in numbers] + ([] if identifier in done else [f"  - Done: {version}"])
    if not taken:
        return text, ""
    sections[3].body = re.sub(r"\n{3,}", "\n\n", "\n".join(line for n, line in enumerate(lines) if n not in taken)).strip("\n")
    return with_finished(_joined(head, sections, rest)), relinked("\n".join(mine), _from_chapter)


def with_finished(text):
    """The document with a line in section 3 that says where its finished requirements are."""
    head, sections, rest = _split(text)
    if "finished.md" not in sections[3].body:
        sections[3].body = f"Finished requirements: [finished.md](specification/finished.md).\n\n{sections[3].body}"
    return _joined(head, sections, rest)


def _reviews(root):
    return Path(root) / "overlord" / "docs" / "specification-reviews.md"


def digest(root):
    """What the user reads: the document, its chapters and the pictures in the project that they show."""
    if not file(root).is_file():
        return ""
    docs = (file(root), *chapters(root))
    shown = sorted({place for doc in docs for picture in pictures(doc) if not FAR.match(picture)
                    and (place := aim(root, doc, picture.split("#")[0])).is_file() and place.is_relative_to(Path(root).resolve())})
    data = b"".join(doc.read_bytes().replace(b"\r\n", b"\n") for doc in docs) + b"".join(place.read_bytes() for place in shown)
    return hashlib.sha256(data).hexdigest()[:12]


def reviewed(root, part):
    """(outcome, whether the text is still the one that was read) of the last second reading since the release began or the level was raised."""
    doc = _reviews(root)
    text = read(doc).rpartition(AGAIN)[2] if doc.is_file() else ""
    found = re.findall(rf"^<!-- overlord-spec-review {part} (passed|failed|skipped) (\w+) -->$", text, re.M)
    return (found[-1][0], found[-1][1] == digest(root)) if found else ("", False)


def read_again(root):
    """What was read before counts no more: a new release began, or a higher level."""
    doc = _reviews(root)
    if doc.is_file() and not read(doc).rstrip().endswith(AGAIN):
        durable.write(inside(root, doc), f"{read(doc).rstrip()}\n\n{AGAIN}\n")


def record_review(root, part, outcome, markdown):
    doc = inside(root, _reviews(root))
    before = read(doc) if doc.is_file() else "# What the second reader found in the specification\n"
    markdown = private.clean(markdown)
    durable.write(doc, f"{before.rstrip()}\n\n## {date.today()}: {'what and why' if part == 'what' else 'the whole document'}, {outcome}\n\n"
                  f"{markdown.strip()}\n\n<!-- overlord-spec-review {part} {outcome} {digest(root)} -->\n")


def unread(root, part):
    """Why the document cannot go to the user yet, or "". A prototype needs no second reader."""
    if level(read(file(root))) == "prototype":
        return ""
    outcome, _ = reviewed(root, part)
    if outcome == "failed":
        return "The second reader found mistakes. Correct them and have the changes read: work.py spec --outcome passed --markdown-file FINDINGS."
    return "" if outcome else "No second reader has read the specification yet. Follow “The second reader” in overlord/guides/specification.md."
