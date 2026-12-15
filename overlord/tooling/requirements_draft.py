"""Read and revise the project's editable requirements and scope proposal."""

from dataclasses import dataclass
import re


FUNCTIONAL = "Functional Requirements"
NONFUNCTIONAL = "Nonfunctional Requirements"
DEFERRED = "Deferred"

HEADINGS = re.compile(r"^#{1,2}[ \t]+([^\r\n]+?)[ \t]*\r?$", re.M)
BULLET = re.compile(r"^(?:[-+*]|\d+[.)])[ \t]+(.*)$")
ITEM = re.compile(r"^(?:\*\*|`)?(N?FR-[1-9]\d*)(?:\*\*|`)?[ \t]*[:—–-][ \t]*(.*)$", re.I)
DEFERRED_ID = re.compile(r"^(?:\*\*|`)?(N?FR-[1-9]\d*)(?:\*\*|`)?(?:$|[ \t:—–-])", re.I)


@dataclass(frozen=True)
class RequirementsDraft:
    functional: dict[str, str]
    nonfunctional: dict[str, str]
    deferred: tuple[str, ...]

    @property
    def in_scope(self) -> tuple[str, ...]:
        return tuple(identifier for identifier in (*self.functional, *self.nonfunctional)
                     if identifier not in self.deferred)


def _sections(text):
    headings = list(HEADINGS.finditer(text))
    sections = {}
    for index, heading in enumerate(headings):
        name = heading[1].strip().casefold()
        if name not in (FUNCTIONAL.casefold(), NONFUNCTIONAL.casefold(), DEFERRED.casefold()):
            continue
        if name in sections:
            raise ValueError(f"Keep only one {heading[1]} section in the draft.")
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        sections[name] = (heading.end(), end)
    return sections


def _body(text, sections, name):
    span = sections.get(name.casefold())
    return text[slice(*span)] if span else ""


def _items(values, prefix, previous=None, floor=0):
    editing = previous is not None
    previous = previous or {}
    by_value = {value.casefold(): identifier for identifier, value in previous.items()}
    specifications = []
    used = set()
    seen_text = set()
    for value in values:
        line = " ".join(value.split())
        if not line or line.rstrip(".").casefold() in {"none", "none proposed"}:
            continue
        match = ITEM.match(line)
        if match:
            identifier, line = match[1].upper(), match[2]
            if not identifier.startswith(prefix + "-") or not line:
                raise ValueError(f"Give {identifier} a description in the {prefix} section.")
        else:
            key = line.casefold()
            if editing and key in seen_text:
                continue
            seen_text.add(key)
            identifier = by_value.get(key)
        if identifier:
            if identifier in used:
                raise ValueError(f"Keep only one entry for {identifier}.")
            used.add(identifier)
        specifications.append((identifier, line))
    next_id = max(max((int(identifier.split("-")[1]) for identifier in used | previous.keys()), default=0), floor) + 1
    items = {}
    for identifier, line in specifications:
        if identifier is None:
            identifier = f"{prefix}-{next_id}"
            next_id += 1
        items[identifier] = line
    return items


def _bullets(body):
    return (match[1] for line in body.splitlines() if (match := BULLET.match(line)))


def _draft_parts(text):
    sections = _sections(text)
    functional = _items(_bullets(_body(text, sections, FUNCTIONAL)), "FR")
    nonfunctional = _items(_bullets(_body(text, sections, NONFUNCTIONAL)), "NFR")
    deferred = []
    for value in _bullets(_body(text, sections, DEFERRED)):
        if value.strip().rstrip(".").casefold() == "none":
            continue
        match = DEFERRED_ID.match(value.strip())
        if not match:
            raise ValueError("Use a requirement ID such as FR-2 in the Deferred list.")
        identifier = match[1].upper()
        if identifier in deferred:
            raise ValueError(f"Keep only one deferred entry for {identifier}.")
        deferred.append(identifier)
    return RequirementsDraft(functional, nonfunctional, tuple(deferred))


def _check_ids(identifiers, known):
    unknown = set(identifiers) - set(known)
    if unknown:
        raise ValueError("Unknown requirement IDs: " + ", ".join(sorted(unknown)))


def parse_draft(text):
    """Return the user's current draft, including edits made directly in Markdown."""
    draft = _draft_parts(text)
    if not draft.functional:
        raise ValueError("Add at least one functional requirement to the draft.")
    _check_ids(draft.deferred, (*draft.functional, *draft.nonfunctional))
    if not draft.in_scope:
        raise ValueError("Keep at least one requirement in the first version.")
    return draft


def _replace_section(text, name, rows, empty):
    newline = "\r\n" if "\r\n" in text else "\n"
    span = _sections(text).get(name.casefold())
    body = newline.join(rows) or empty
    if span is None:
        return text.rstrip() + f"{newline}{newline}## {name}{newline}{newline}{body}{newline}"
    start, end = span
    old = text[start:end].splitlines()
    notes = [line for line in old if not BULLET.match(line)
             and line.strip().rstrip(".").casefold() not in {"none", "none proposed"}]
    notes = newline.join(notes).strip("\r\n")
    if notes:
        body += newline * 2 + notes
    return text[:start].rstrip("\r") + newline * 2 + body + newline * (2 if end < len(text) else 1) + text[end:]


def render_draft(text, *, requirements=None, constraints=None, in_scope=None,
                 append_requirements=False, append_constraints=False, include_all=False, source_brief=None,
                 floors=None):
    """Render supplied groups and preserve sections the user did not ask to change.

    `floors` gives the highest FR and NFR numbers of earlier releases; new IDs start above them.
    """
    floors = floors or {}
    before = _draft_parts(text)
    functional = before.functional if requirements is None else _items(
        requirements, "FR", before.functional, floors.get("FR", 0))
    nonfunctional = before.nonfunctional if constraints is None else _items(
        constraints, "NFR", before.nonfunctional, floors.get("NFR", 0))
    if append_requirements:
        functional = {**before.functional, **functional}
    if append_constraints:
        nonfunctional = {**before.nonfunctional, **nonfunctional}
    known = (*functional, *nonfunctional)
    if include_all:
        deferred = ()
    elif in_scope is None:
        deferred = tuple(identifier for identifier in before.deferred if identifier in known)
    else:
        selected = {value.strip().upper() for value in in_scope}
        _check_ids(selected, known)
        deferred = tuple(identifier for identifier in known if identifier not in selected)

    if requirements is not None or FUNCTIONAL.casefold() not in _sections(text):
        rows = [f"- {identifier}: {value}" for identifier, value in functional.items()]
        text = _replace_section(text, FUNCTIONAL, rows, "None proposed.")
    if constraints is not None or NONFUNCTIONAL.casefold() not in _sections(text):
        rows = [f"- {identifier}: {value}" for identifier, value in nonfunctional.items()]
        text = _replace_section(text, NONFUNCTIONAL, rows, "None proposed.")
    if deferred != before.deferred or DEFERRED.casefold() not in _sections(text):
        text = _replace_section(text, DEFERRED, [f"- {identifier}" for identifier in deferred], "None.")
    if source_brief and not re.search(r"^## Original Brief\s*$", text, re.M):
        newline = "\r\n" if "\r\n" in text else "\n"
        quote = newline.join("> " + line for line in source_brief.strip().splitlines())
        text = text.rstrip() + newline * 2 + "## Original Brief" + newline * 2 + quote + newline
    parse_draft(text)
    return text
