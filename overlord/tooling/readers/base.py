"""What every reader shares: the model, comments and strings, and types written with angle brackets.

Readers know how people usually write a language, not the whole language. What they cannot read they leave out.
"""
from dataclasses import dataclass, field
import re


@dataclass
class Source:
    """A file as its page shows it. Names are relative to the component's source folder."""
    name: str
    about: str = ""
    items: list = field(default_factory=list)
    uses: list = field(default_factory=list)


@dataclass
class Type:
    name: str
    kind: str  # struct, class, enum, trait, interface, type, record, table or view
    file: str
    public: bool = True
    about: str = ""
    fields: list = field(default_factory=list)  # (name, short type), or (variant, "") in an enum
    functions: list = field(default_factory=list)
    holds: dict = field(default_factory=dict)  # type of the same component -> "many" or ""
    extends: list = field(default_factory=list)  # types of the same component
    implements: list = field(default_factory=list)
    outside: list = field(default_factory=list)  # links to other components, as "implements Module (core)"
    links: list = field(default_factory=list)  # from a reader: (relation, (path, name), many), sorted into the above


@dataclass
class Component:
    name: str
    path: str
    about: str
    uses: list
    libraries: list
    files: list
    tests: list
    types: list = field(default_factory=list)
    used_by: list = field(default_factory=list)
    layer: str = ""
    language: str = ""
    source: str = ""  # the folder that file names start from
    doubts: list = field(default_factory=list)  # places that are often wrong, such as "orders.sql:12: ..."


@dataclass
class File:
    """What a reader found in one file. Paths start at the project root."""
    path: str
    about: str = ""
    items: list = field(default_factory=list)
    uses: set = field(default_factory=set)
    libraries: set = field(default_factory=set)
    types: list = field(default_factory=list)
    missing: set = field(default_factory=set)  # (path, whether only a file of the project can be meant) of imports that lead nowhere


# Comments

LICENSE = re.compile(r"copyright|\(c\) *\d{4}|spdx|licen[cs]e|all rights reserved|permission is hereby|redistribution and use|"
                     r"warrant|you may (?:not )?(?:use|obtain)|merchantab", re.I)
DIRECTIVE = re.compile(r"eslint|prettier-|@ts-|@jsx|tslint|jshint|istanbul|go:\w|\+build|!/|-\*-|vim?:|clang-format|nolint|pylint|"
                       r"type: *ignore|noqa|\+\w+ (?:up|down|statement)|migrate:(?:up|down)|#?region\b|#?endregion\b|<reference|use (?:strict|client|server)", re.I)
TITLES = {"file", "fileoverview", "overview", "brief", "description", "desc", "module", "packagedocumentation"}


def shorten(text):
    """One line of at most 220 characters, cut at a sentence when it is long."""
    text = " ".join(text.split())
    if len(text) > 220:
        cut = text.rfind(". ", 0, 220)
        text = text[:cut + 1] if cut > 0 else text[:217].rstrip() + "..."
    return text


def prose(comment):
    """The first paragraph of a comment that says something: no license, no tool directives, no tags."""
    blocks, now, skip = [], [], False
    for line in [*comment.splitlines(), ""]:
        line = re.sub(r"^\s*(?:/\*+!?|\*+/|\*(?!\*)|//[/!]*|--+|#+(?!\w))?", "", line)
        line = re.sub(r"\s*\*+/\s*$", "", line).strip()
        tag = re.match(r"[@\\](\w+)\s*(.*)", line)
        if tag:
            skip = tag[1].lower() not in TITLES
            only_name = re.fullmatch(r"[\w./@-]+", tag[2]) and tag[1].lower() not in {"brief", "description", "desc"}
            line = "" if skip or only_name else tag[2]
        if not line or DIRECTIVE.match(line) or not re.search(r"\w", line):
            if now:
                blocks.append(" ".join(now))
            now, skip = [], skip and bool(line or tag)
        elif not skip:
            now.append(line)
    blocks = [re.sub(r"</?\w+[^>]*>", "", re.sub(r"\{@\w+ +([^}]*)\}", r"\1", b)) for b in blocks if not LICENSE.search(b)]
    blocks = [b for b in blocks if not re.search(r"[;{}]$|=>|^(?:const|let|var|import|return|if) ", b)]  # code that is switched off
    return shorten(re.sub(r":$", ".", blocks[0])) if blocks else ""


def comment_above(text, code, at):
    """The comment right above position `at`. `code` is the masked text, where comments are blank."""
    start = len(code[:at].rstrip())
    start = text.find("\n", start, at) if start else 0  # a comment behind the last statement belongs to that one
    above = text[max(start, 0):at].rstrip()
    return prose(re.split(r"\n[ \t]*\n", above)[-1]) if start >= 0 and above else ""


def comment_on_top(text, code):
    """The comment that opens the file, also below a #! line, a header guard, a `package` line or 'use client'."""
    opening = re.compile(r"#(?:!|ifndef|ifdef|endif|define|pragma)[^\n]*\n|['\"][^'\"\n]*['\"];?[ \t]*\n|package[^;\n]*;")
    at, more = 0, True
    while more:
        end = at + len(code[at:]) - len(code[at:].lstrip())
        parts = re.split(r"\n[ \t]*\n", text[at:end])
        if re.compile(r"#\s*(?:if|undef|else)\b").match(code, end) and not opening.match(code, end):
            parts.pop()  # it explains the condition
        for part in parts:  # the first comment that says something
            if about := prose(part):
                return about
        more = opening.match(code, end)
        at = more.end() if more else end
    return ""


# Masking: the same text with comments and the inside of strings blank, so that offsets still fit.

def _blank(text):
    return re.sub(r"[^\n]", " ", text)


def _template(text, at, inside=0):
    """The end of the `template ${literal}` that starts at `at`."""
    at += 1
    while at < len(text):
        if text[at] == "\\":
            at += 2
        elif text[at] == "`":
            return at + 1
        elif text.startswith("${", at):
            depth, at = 1, at + 2
            while at < len(text) and depth:
                if text[at] == "`" and inside < 20:
                    at = _template(text, at, inside + 1)
                    continue
                depth += (text[at] == "{") - (text[at] == "}")
                at += 1
        else:
            at += 1
    return len(text)


STYLES = {  # what can start something to blank
    "js": re.compile(r"//|/\*|[\"'`/]"),
    "go": re.compile(r"//|/\*|[\"'`]"),
    "java": re.compile(r'//|/\*|"""|["\']'),
    "c": re.compile(r'//|/\*|R"|["\']'),
    "sql": re.compile(r"--|/\*|'|\$\w*\$"),
}
REGEX = re.compile(r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")


def mask(text, style):
    out, at = [], 0
    for _ in iter(int, 1):
        match = STYLES[style].search(text, at)
        if not match:
            break
        begin, token = match.start(), match[0]
        out.append(text[at:begin])
        end = None
        if token in {"//", "--"}:
            end = text.find("\n", begin)
            end = len(text) if end < 0 else end
            out.append(_blank(text[begin:end]))
            at = end
            continue
        if token == "/*":
            end = text.find("*/", begin + 2)
            end = len(text) if end < 0 else end + 2
            out.append(_blank(text[begin:end]))
            at = end
            continue
        if token == "`":
            end = _template(text, begin) if style == "js" else (text.find("`", begin + 1) + 1 or len(text))
        elif token == '"""' or token.startswith("$"):
            end = text.find(token, begin + len(token))
            end = len(text) if end < 0 else end + len(token)
        elif token == 'R"':
            raw = re.compile(r'R"([^\s()\\]{0,16})\(.*?\)\1"', re.S).match(text, begin)
            end = raw.end() if raw else None
        elif token == "/":
            before = text[:begin].rstrip()[-1:]
            word = re.search(r"\b(?:return|case|typeof)\s*$", text[max(0, begin - 12):begin])
            found = REGEX.match(text, begin) if not before or before in "(,=:[!&|?{};+-*%~^" or word else None
            end = found.end() if found else None
        elif style == "sql":
            end = re.compile(r"'(?:''|[^'])*'?").match(text, begin).end()
        elif not (token == "'" and text[begin - 1:begin].isalnum() and style in {"c", "js"}):  # 1'000 and don't
            closed = re.compile(token + r"(?:\\.|[^\\\n" + token + "])*" + token, re.S).match(text, begin)
            end = closed.end() if closed else None
        if end is None:
            out.append(token)
            at = begin + len(token)
        else:
            out.append(text[begin] + _blank(text[begin + 1:end - 1]) + (text[end - 1] if end - begin > 1 else ""))
            at = end
    return "".join([*out, text[at:]])


# Brackets

SHUT = {"(": ")", "[": "]", "{": "}", "<": ">"}


def pairs(code):
    """Where each ( [ { closes. What never closes ends with the text."""
    open_at, found = {"(": [], "[": [], "{": []}, {}
    opener = {")": "(", "]": "[", "}": "{"}
    for match in re.finditer(r"[()\[\]{}]", code):
        char = match[0]
        if char in open_at:
            open_at[char].append(match.start())
        elif open_at[opener[char]]:
            found[open_at[opener[char]].pop()] = match.start()
    for left in open_at.values():
        found.update(dict.fromkeys(left, len(code)))
    return found


def statements(code, closes, start=0, end=None):
    """(start, head end, body start, body end) of everything that ends with ; or {...} between start and end.

    The body offsets are None after a semicolon.
    """
    at = head = start
    end = len(code) if end is None else end
    stop = re.compile(r"[()\[{};]")
    while match := stop.search(code, at, end):
        here = match.start()
        if match[0] in "([":
            at = min(closes.get(here, end), end) + 1
        elif match[0] == "{":
            shut = min(closes.get(here, end), end)
            yield head, here, here + 1, shut
            at = head = shut + 1
        elif match[0] == ";":
            yield head, here, None, None
            at = head = here + 1
        else:
            at = here + 1
            head = at if match[0] == "}" else head


def pieces(text, separator=",", angles=True):
    """`text` split at separators outside any brackets. Without `angles`, < and > only compare."""
    out, depth, start = [], 0, 0
    flat = re.sub(r"[-=]>" if angles else r"[<>]", lambda m: "\0" * len(m[0]), text)  # arrows are no brackets
    for n, char in enumerate(flat):
        depth += (char in SHUT) - (char in SHUT.values())
        if char == separator and depth <= 0:
            out.append(text[start:n])
            start = n + 1
    return [p.strip() for p in [*out, text[start:]] if p.strip()]


# Types

def listed(short):
    return f"list of {short}" if " " in short else short + "[]"


def optional(short):
    return short if short.endswith("?") else short + "?"


def angle_type(text, lists, tables, wrappers, optionals=frozenset(), noise=r"", many=False):
    """A short form of a type such as List<Good>, and the (name, in a collection) of every type it holds."""
    text = re.sub(noise, " ", text).strip() if noise else text.strip()
    again = lambda part, more=many: angle_type(part, lists, tables, wrappers, optionals, noise, more)  # noqa: E731
    if text.endswith("]") and "[" in text:
        short, held = again(text[:text.rindex("[")], True)
        return listed(short), held
    match = re.match(r"((?:\w+(?:::|\.))*)(\w+)\s*(?:<(.*)>)?", text, re.S)
    if not match:
        return "other", []
    name, inside = match[2], pieces(match[3] or "")
    if inside and name in lists:
        short, held = again(inside[0], True)
        return listed(short), held
    if len(inside) > 1 and name in tables:
        key, value = again(inside[0], True), again(inside[1], True)
        return f"{key[0]} to {value[0]}", key[1] + value[1]
    if inside and name in optionals:
        short, held = again(inside[0])
        return optional(short), held
    if inside and name in wrappers:
        return again(inside[0])
    return name, [(name, many)] + [h for p in inside for h in again(p)[1]]


def common(paths):
    """The deepest folder that holds all paths."""
    folders = [p.split("/")[:-1] for p in paths]
    shared = []
    for parts in zip(*folders):
        if len(set(parts)) > 1:
            break
        shared.append(parts[0])
    return "/".join(shared)
