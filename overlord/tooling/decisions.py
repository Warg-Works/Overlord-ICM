"""The decisions of a project, "### D-1 <title>": in section 11 of the specification, or without one under "## Decisions" in the design record.

An entry that a module made names it ("Module: M5."). Unless it says "Ask the user: no", it waits for the user's yes."""
from dataclasses import dataclass
from datetime import date
import hashlib
from pathlib import Path
import re

import durable
import roadmap
import spec

RECORD = "overlord/docs/design-record.md"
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
    def short(self):
        """One line for a brief or a summary."""
        choice = re.search(r"\bChoice\**:?\**[ \t]*(.+)", self.body)
        return f"{self.id} {self.title}" + (f" (replaces {', '.join(self.replaces)})" if self.replaces else "") + (f": {choice[1].strip()[:240]}" if choice else "")


def document(root):
    return spec.file(root) if spec.exists(root) else Path(root) / RECORD


def place(root):
    """What to call the part of the document that holds the decisions."""
    return "section 11 of docs/specification.md" if spec.exists(root) else f"“## Decisions” in {RECORD}"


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


def read(root):
    doc = document(root)
    found = _entries(spec.read(doc), r"11\." if spec.exists(root) else r"Decisions\b") if doc.is_file() else []
    board = Path(root) / "overlord" / "docs" / "roadmap.md"
    breaking = set(re.findall(r"(?m)^## .*\| *breaks: *(D-\d+)", board.read_text(encoding="utf-8"))) if board.is_file() else set()
    for one in found:
        one.breaks = one.id in breaking
    return found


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
        if len(found) > 1 and ours(i):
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
    waiting = [d.id for d in read(root) if d.waits]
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
    doc = document(root)
    text = spec.read(doc)
    for one in sorted(free, key=lambda d: -d.end):
        text = (f"{text[:one.end]}\nApproved by the agent on {date.today()} (approval of {one.section} is {approvals[one.section]}): its choice stands. "
                f"<!-- overlord:agreed {one.digest} -->{text[one.end:]}")
    durable.write(doc, spec.like(doc, text))
    return [{"id": d.id, "section": d.section, "approval": approvals[d.section]} for d in free]


def agree(root):
    """(document, text) with the user's yes in each entry that waited for it."""
    doc = document(root)
    text = spec.read(doc)
    for one in sorted((d for d in read(root) if d.waits), key=lambda d: -d.end):
        text = f"{text[:one.end]}\nAgreed by the user on {date.today()}. <!-- overlord:agreed {one.digest} -->{text[one.end:]}"
    return doc, spec.like(doc, text)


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
