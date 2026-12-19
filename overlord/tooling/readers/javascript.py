"""Reads JavaScript and TypeScript, with JSX."""
import json
import posixpath
import re

from .base import File, Type, comment_above, comment_on_top, listed, mask, optional, pairs, pieces, shorten

SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
SHORT = "js"
PACKAGES = False
DOCS = tuple(f"index{suffix}" for suffix in SUFFIXES)
ENTRIES = tuple(f"{name}{suffix}" for name in ("main", "App", "app", "server") for suffix in SUFFIXES)
ENDINGS = ("", *SUFFIXES, ".d.ts", *(f"/index{s}" for s in SUFFIXES))
LISTS = {"Array", "ReadonlyArray", "Set", "ReadonlySet", "WeakSet", "Iterable", "AsyncIterable"}
TABLES = {"Map", "ReadonlyMap", "Record", "WeakMap"}
WRAPPERS = {"Promise", "Readonly", "Partial", "Required", "Awaited", "NonNullable", "Pick", "Omit", "Ref", "RefObject",
            "MutableRefObject", "Observable", "Signal"}
PLAIN = {"string", "number", "boolean", "bigint", "symbol", "object", "any", "unknown", "never", "void", "null", "undefined", "Date", "Error"}
WORD = r"[A-Za-z_$][\w$]*"
MODIFIERS = r"(?:(?:public|private|protected|static|readonly|declare|abstract|override|async|accessor|get|set)\s+(?=[\w$#\[*\"']))*"


def language(paths):
    return "TypeScript" if any(p.endswith((".ts", ".tsx", ".mts", ".cts")) for p in paths) else "JavaScript"


def is_manifest(project, path):
    return path.rpartition("/")[2] == "package.json"


def _json(text):
    """JSON that may hold comments and trailing commas, as tsconfig.json does."""
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or "", text, flags=re.S)
    try:
        data = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def manifest(project, path):
    data = _json(project.text(path))
    name, about = data.get("name"), data.get("description")
    return name if isinstance(name, str) else "", shorten(about) if isinstance(about, str) else ""


def _type(text, many=False):
    """A short form of a type, and the (first name, full name, in a collection) of every type it holds."""
    text = re.sub(r"^\s*(?:(?:readonly|keyof|typeof|infer|unique)\s+|[|&]\s*)+", "", text).strip()
    if re.match(r"(?:abstract\s+|new\s*)*(?:<[^>]*>\s*)?\([^)]*\)\s*=>|asserts\b|\w+\s+is\b", text, re.S):
        return "function", []
    parts = pieces(text, "|")
    if len(parts) > 1:
        real = [p for p in parts if p not in {"null", "undefined"}]
        if all(re.match(r"[\"'`\d-]", p) for p in real):
            short, held = "fixed values", []
        else:
            read = [_type(p, many) for p in real]
            names = list(dict.fromkeys(r[0] for r in read))
            short = " or ".join(names[:3]) + (" or more" if len(names) > 3 else "")
            held = [h for r in read for h in r[1]]
        return (short if len(real) == len(parts) else optional(short)), held
    parts = pieces(text, "&")
    if len(parts) > 1:
        read = [_type(p, many) for p in parts]
        return read[0][0], [h for r in read for h in r[1]]
    if text.endswith("[]"):
        short, held = _type(text[:-2], True)
        return listed(short), held
    if text.startswith("(") and text.endswith(")"):
        return _type(text[1:-1], many)
    if text.startswith("["):
        read = [_type(re.sub(r"^" + WORD + r"\??\s*:", "", p), many) for p in pieces(text[1:text.rfind("]")])]
        return " and ".join(r[0] for r in read) or "list", [h for r in read for h in r[1]]
    if text.startswith("{"):
        inner = pieces(text[1:text.rfind("}")].replace(";", ",").replace("\n", ","))
        return "object", [h for p in inner for h in _type(p.partition(":")[2], many)[1]]
    if re.match(r"[\"'`\d]", text):
        return "fixed value", []
    match = re.match(r"((?:" + WORD + r"\.)*)(" + WORD + r")\s*(?:<(.*)>)?", text, re.S)
    if not match:
        return "other", []
    name, inside = match[2], pieces(match[3] or "")
    if inside and name in LISTS:
        short, held = _type(inside[0], True)
        return listed(short), held
    if len(inside) > 1 and name in TABLES:
        key, value = _type(inside[0], True), _type(inside[1], True)
        return f"{key[0]} to {value[0]}", key[1] + value[1]
    if inside and name in WRAPPERS:
        return _type(inside[0], many)
    own = [] if name in PLAIN else [(match[1].partition(".")[0] or name, name, many)]
    return name, own + [h for p in inside for h in _type(p, many)[1]]


def _members(code, start, end):
    """(start, end) of each member: they end with ; or , or at the end of a line that nothing continues."""
    open_now, head, before = [], start, ""  # before: the last sign of the member so far
    for n in range(start, end):
        char, outer = code[n], open_now[-1:] in ([], ["<"])
        if char in "([{" or (char == "<" and outer and re.match(r"[\w$]", code[n - 1:n])):
            open_now.append(char)
        elif char in ")]}":
            while open_now and open_now.pop() == "<":
                pass
        elif char == ">" and open_now[-1:] == ["<"] and code[n - 1:n] != "=":
            open_now.pop()
        if not open_now and before and (char in ";," or char == "\n" and before not in "|&=:<(" and _next(code, n + 1, end) not in tuple("|&=.?:{") or (
                char == "}" and "(" in code[head:n] and "=" not in code[head:n].partition("(")[0])):  # the end of a method
            yield head, n + (char == "}")
            head, before = n + 1, ""
        elif char in ";," and not open_now:
            head = n + 1
        elif not char.isspace():
            before = char
    if before:
        yield head, end


def _next(code, at, end):
    """The next sign that is no space."""
    found = re.compile(r"\S").search(code, at, end)
    return found[0] if found else ""


def _statement_end(code, at):
    """The end of the `type X = ...` whose right side starts at `at`."""
    return next(_members(code, at, min(len(code), at + 20000)), (at, at))[1]


def _closing(text):
    """The end of the parameter list that `text` starts inside."""
    depth = 1
    for n, char in enumerate(text):
        depth += (char in "([{") - (char in ")]}")
        if depth == 0:
            return n
    return len(text)


class _Reader:
    def __init__(self, project, paths, units):
        self.project, self.files = project, {p: File(p) for p in paths}
        self.code = {p: mask(project.text(p), "js") for p in paths}
        self.packages, self.aliases = {}, {}
        for folder, path in units.items():
            name = manifest(project, path)[0]
            if name:
                self.packages[name] = folder
        for path in project.files:
            if re.search(r"(?:^|/)[tj]sconfig(?:\.\w+)?\.json$", path):
                self._read_aliases(path)
        self.names, self.exports, self.defaults = {}, {p: {} for p in paths}, {}

    def _read_aliases(self, path):
        options = _json(self.project.text(path)).get("compilerOptions")
        options = options if isinstance(options, dict) else {}
        folder, named = path.rpartition("/")[0], options.get("paths")
        base = posixpath.normpath(posixpath.join(folder, str(options.get("baseUrl") or ".")))
        found = self.aliases.setdefault(folder, [])
        for alias, targets in named.items() if isinstance(named, dict) else ():
            for target in targets if isinstance(targets, list) else ():
                found.append((alias, posixpath.normpath(posixpath.join(base, str(target)))))
        if options.get("baseUrl"):
            found.append(("*", posixpath.join(base, "*")))

    def _file(self, name):
        name = posixpath.normpath(name)
        if name.startswith("../"):
            return None
        name = "" if name == "." else name
        for ending in ENDINGS:
            if (name + ending).lstrip("/") in self.files:
                return (name + ending).lstrip("/")
        stem = re.sub(r"\.[mc]?jsx?$", "", name)  # TypeScript writes ./store.js for store.ts
        return self._file(stem) if stem != name else None

    def resolve(self, path, wanted):
        """The file that an import means, or None for a library."""
        if wanted.startswith("."):
            return self._file(posixpath.join(path.rpartition("/")[0], wanted))
        for home in sorted(self.aliases, key=len, reverse=True):
            if home and not path.startswith(home + "/"):
                continue
            for alias, target in self.aliases[home]:
                start, star, end = alias.partition("*")
                if wanted == alias or (star and wanted.startswith(start) and wanted.endswith(end)):
                    middle = wanted[len(start):len(wanted) - len(end)] if star else ""
                    if found := self._file(target.replace("*", middle)):
                        return found
        if wanted.startswith(("@/", "~/")):  # the usual alias, when it is set in a bundler's settings
            for unit in sorted({*self.packages.values(), ""}, key=len, reverse=True):
                for source in ("src/", "", "app/") if not unit or path.startswith(unit + "/") else ():
                    if found := self._file(posixpath.join(unit, source + wanted[2:])):
                        return found
        for name in sorted(self.packages, key=len, reverse=True):
            if wanted == name or wanted.startswith(name + "/"):
                rest, unit = wanted[len(name) + 1:], self.packages[name]
                for source in ("src/", "", "lib/"):
                    if found := self._file(posixpath.join(unit, source + (rest or "index"))):
                        return found
                data = _json(self.project.text(posixpath.join(unit, "package.json")))
                return self._file(posixpath.join(unit, str(data.get("types") or data.get("main") or "index")))
        return None

    def _links(self, path):
        """What a file imports: {local name: (file, name there, "*" or "default")}."""
        text, code, found, file = self.project.text(path), self.code[path], {}, self.files[path]
        quoted = r"([\"'])([^\"'\n]*)[\"']"

        def target(match, group):
            wanted = text[match.start(group):match.end(group)]
            home = self.resolve(path, wanted)
            if home:
                file.uses.add(home)
            elif wanted.startswith("."):
                file.missing.add((posixpath.normpath(posixpath.join(path.rpartition("/")[0], wanted)), True))
            elif re.match(r"@?[\w]", wanted) and not wanted.startswith(("node:", "http")):
                file.libraries.add("/".join(wanted.split("/")[:2 if wanted[0] == "@" else 1]))
            return home

        for match in re.finditer(r"^[ \t]*(import|export)\b([\w$*{},\s]*?)\bfrom\b\s*" + quoted, code, re.M):
            home, names = target(match, 4), re.sub(r"^\s*type\s+(?=[\w${*])", "", match[2]).strip()
            if not home:
                continue
            inner, renamed = re.search(r"\{(.*?)\}", names, re.S), []
            for part in pieces(inner[1]) if inner else []:
                words = re.sub(r"^type\s+", "", part).split()
                renamed.append((words[0], words[-1]))
            outside = re.sub(r"\{.*?\}", "", names, flags=re.S)
            if match[1] == "export":
                self.exports[path].update({local: (home, name) for name, local in renamed})
                if "*" in outside:
                    self.exports[path].setdefault("*", []).append(home)
                continue
            found.update({local: (home, name) for name, local in renamed})
            for part in pieces(outside):
                star = re.match(r"\*\s*as\s+(" + WORD + ")", part)
                found[star[1] if star else part] = (home, "*" if star else "default")
        for match in re.finditer(r"(?:^[ \t]*import\s*|\bimport\s*\(\s*)" + quoted, code, re.M):
            target(match, 2)
        for match in re.finditer(r"(?:\b(?:const|let|var)\s+(\{[^}]*\}|" + WORD + r")\s*=\s*)?\brequire\s*\(\s*" + quoted, code):
            home = target(match, 3)
            for part in pieces(match[1].strip("{}")) if home and match[1] else []:
                words = re.split(r"\s*:\s*", part)
                found[words[-1]] = (home, words[0] if match[1].startswith("{") else "default")
        return found

    def origin(self, path, name, has, depth=0):
        """The (file, name) that defines an exported name, also through files that only pass it on."""
        if depth > 6 or path not in self.files:
            return None
        if name == "default" and self.defaults.get(path):
            name = self.defaults[path]
        if has(path, name):
            return path, name
        known = self.exports[path].get(name) if name != "*" else None
        known = known or self.names[path].get(name)
        if known and known[1] != "*":
            return self.origin(*known, has, depth + 1)
        return next((f for home in self.exports[path].get("*", []) if (f := self.origin(home, name, has, depth + 1))), None)

    def read(self):
        raw = {}
        for path, file in self.files.items():
            text, code = self.project.text(path), self.code[path]
            self.names[path] = self._links(path)
            file.about = comment_on_top(text, code)
            file.items = self._items(path, code)
            raw[path] = list(self._types(path, text, code))
            file.types = [made for made, _ in raw[path]]
        own = {path: {t.name for t in file.types} for path, file in self.files.items()}
        is_type = lambda path, name: name in own[path]  # noqa: E731
        is_item = lambda path, name: name in self.files[path].items and name not in self.exports[path]  # noqa: E731
        for path, found in raw.items():
            for made, links in found:
                for relation, first, name, many in links:
                    home, title = self.names[path].get(first, (path, name))
                    if target := self.origin(home, name if title == "*" else title, is_type):
                        made.links.append((relation, target, many))
        for path, file in self.files.items():  # past an index file to the files that define the names
            through = {}
            for home, name in self.names[path].values():
                found = self.origin(home, name, is_item) if name != "*" else None
                through.setdefault(home, set()).add(found[0] if found else home)
            for home, targets in through.items():
                file.uses |= targets
                if home not in targets:
                    file.uses.discard(home)
        return self.files

    def _items(self, path, code):
        names = []
        for match in re.finditer(r"^export\b[ \t]*(default\b[ \t]*)?(?:declare\b[ \t]*)?(?:(?:async|abstract)\b[ \t]*)*"
                                 r"(?:(?:function\b[ \t]*\*?|class|const[ \t]+enum|const|let|var|interface|type|enum|namespace)(?![\w$])[ \t]*)?"
                                 r"(" + WORD + ")?", code, re.M):
            name = match[2] if match[2] not in {"from", "as", "new", "extends", "true", "false", "null"} else None
            if match[1]:
                self.defaults[path] = name or ""
            if name:
                names.append(name)
        for match in re.finditer(r"^export\s+(?:type\s+)?\{([^}]*)\}(?!\s*from)", code, re.M):
            for part in pieces(match[1]):
                words = re.sub(r"^type\s+", "", part).split()
                if words[-1] == "default":
                    self.defaults[path] = words[0]
                names.append(words[0] if words[-1] == "default" else words[-1])
        for match in re.finditer(r"^(?:module\.)?exports(?:\.(" + WORD + r")\s*=|\s*=\s*\{([^}]*)\}|\s*=\s*(" + WORD + "))", code, re.M):
            if match[2] is None:
                names.append(match[1] or match[3])
            else:
                names += [word[0] for p in pieces(match[2]) if (word := re.match(WORD, p))]
        if not names and not self.exports[path]:
            names = re.findall(r"^(?:async\s+)?(?:function\s*\*?|class|const|let|var|interface|type|enum)\s+(" + WORD + ")", code, re.M)
        return list(dict.fromkeys(n for n in names if n not in {"new", "function", "class", "async"}))

    def _types(self, path, text, code):
        """Each type with its unresolved links: (relation, first name, name, many)."""
        closes, exported = pairs(code), set(self.files[path].items)
        for match in re.finditer(r"^[ \t]{0,4}(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?(?:const\s+)?"
                                 r"(class|interface|enum|type)\s+(?!extends\b|implements\b)(" + WORD + r")\s*(?=[<{=\w])", code, re.M):
            kind, name, at = match[1], match[2], match.end()
            if code[at:at + 1] == "<":  # type parameters
                depth = 0
                while at < len(code):
                    depth += (code[at] == "<") - (code[at] == ">" and code[at - 1] != "=")
                    at += 1
                    if depth == 0:
                        break
            made, links = Type(name, kind, path, name in exported, comment_above(text, code, match.start())), []
            if kind == "type":
                start = re.compile(r"\s*=\s*").match(code, at)
                if start and self._alias(made, links, text, code, closes, start.end()):
                    yield made, links
                continue
            opening = code.find("{", at)
            if opening < 0 or ";" in code[at:opening]:
                continue
            end = closes.get(opening, len(code))
            for relation, names in re.findall(r"\b(extends|implements)\s+(.*?)(?=\bimplements\b|$)", code[at:opening], re.S):
                links += [(relation, *held[0]) for part in pieces(names) if (held := _type(part)[1])]
            if kind == "enum":
                made.fields = [(m[1], "") for p in pieces(code[opening + 1:end], angles=False) if (m := re.match(r"(" + WORD + ")", p))]
            else:
                self._body(made, links, code, opening + 1, end, kind == "class")
            yield made, links

    def _alias(self, made, links, text, code, closes, at):
        """Fills in `type X = ...`. False when it only renames something simple."""
        end = _statement_end(code, at)
        options = pieces(code[at:end], "|")
        if len(options) > 1 and all(re.match(r"[\"']", p) for p in options):
            made.kind = "enum"
            made.fields = [(v, "") for v in re.findall(r"[\"']([\w -]+)[\"']", text[at:end])]
            return True
        if len(options) > 1:
            links += [("holds", *h) for h in _type(code[at:end])[1]]
            return bool(links)
        bodies, begin = False, at
        for part in pieces(code[at:end], "&"):  # type Props = Base & { more: string }
            begin = code.index(part, begin)
            if part.startswith("{"):
                bodies = True
                self._body(made, links, code, begin + 1, min(closes.get(begin, end), end))
            else:
                links += [("holds", *h) for h in _type(part)[1]]
            begin += len(part)
        return bodies or bool(links)

    def _body(self, made, links, code, start, end, is_class=False):
        fields = {}

        def keep(name, maybe, annotation, value=""):
            new = re.match(r"\s*new\s+(" + WORD + r"(?:<.*>)?)", value or "", re.S)
            short, held = _type(annotation if annotation.strip() else new[1]) if annotation.strip() or new else ("", [])
            fields.setdefault(name.lstrip("#"), optional(short) if maybe and short else short)
            links.extend(("holds", *h) for h in held)

        for a, b in _members(code, start, end):
            part = re.sub(r"^\s*(?:@" + WORD + r"(?:\.\w+)*(?:\([^)]*\))?\s*)+", "", code[a:b]).strip()
            hidden = bool(re.match(r"(?:static\s+)?(?:private|protected)\b|#", part))
            part = re.sub(r"^" + MODIFIERS, "", part)
            method = re.match(r"\*?\s*(#?" + WORD + r")\s*\??\s*(?:<[^(]*>)?\(", part)
            if method and method[1] == "constructor":
                inner = part[method.end():]
                stop = _closing(inner)
                for parameter in pieces(inner[:stop]):  # constructor(private store: Store)
                    declared = re.match(r"(?:(?:private|public|protected|readonly|override)\s+)+(" + WORD + r")(\?)?\s*:\s*(.+)", parameter, re.S)
                    if declared:
                        keep(declared[1], declared[2], re.split(r"=(?!>)", declared[3])[0])
                for name, new in re.findall(r"\bthis\.(#?" + WORD + r")\s*=(?!=)\s*(new\s+" + WORD + ")?", inner[stop:]):
                    if name.lstrip("#") not in fields:
                        keep(name, "", "", new)
            elif method:
                if not hidden and method[1] not in made.functions:
                    made.functions.append(method[1])
            elif named := re.match(r"[\"']?(#?" + WORD + r")[\"']?\s*([?!])?\s*(?::((?:[^=]|=>)*))?(?:=(?!>)(.*))?$", part, re.S):
                if is_class and re.match(r"\s*(?:async\s*)?(?:\([^)]*\)|" + WORD + r")\s*(?::[^=]*)?=>", named[4] or ""):
                    if not hidden:
                        made.functions.append(named[1])  # save = () => {...}
                else:
                    keep(named[1], named[2] == "?", named[3] or "", named[4] or "")
        made.fields += [f for f in fields.items() if f not in made.fields]


def read(project, paths, units):
    return _Reader(project, paths, units).read()
