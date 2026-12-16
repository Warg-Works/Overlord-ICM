"""Reads C and C++."""
import posixpath
import re

from .base import File, Type, angle_type, comment_above, comment_on_top, listed, mask, pairs, pieces, statements

HEADERS = (".h", ".hpp", ".hh", ".hxx", ".inl", ".ipp")
SUFFIXES = (*HEADERS, ".c", ".cpp", ".cc", ".cxx", ".m", ".mm")
SHORT = "c"
PACKAGES = False
DOCS = ()
ENTRIES = ("main.cpp", "main.cc", "main.c")
LISTS = {"vector", "list", "set", "unordered_set", "deque", "array", "span", "queue", "stack", "forward_list", "multiset",
         "initializer_list", "QList", "QVector", "TArray", "TSet"}
TABLES = {"map", "unordered_map", "multimap", "unordered_multimap", "flat_map", "QMap", "QHash", "TMap"}
WRAPPERS = {"unique_ptr", "shared_ptr", "weak_ptr", "reference_wrapper", "atomic", "TSharedPtr", "TUniquePtr", "TObjectPtr", "QPointer"}
NOISE = (r"\b(?:const|constexpr|constinit|volatile|static|mutable|inline|extern|struct|class|enum|union|typename|unsigned|signed|register|"
         r"restrict|virtual|explicit|friend)\b|\[\[.*?\]\]|[*&]")
TYPE = re.compile(r"(?<![\w<,])(class|struct|union|enum(?:\s+(?:class|struct))?)\b\s*(?:\[\[[^\]]*\]\]\s*|\w+\s*\([^)]*\)\s*|[A-Z][A-Z0-9_]+\s+(?=\w))*"
                  r"(\w+)?\s*(?:final\s*)?(?::(?!:)\s*(.*))?$", re.S)
SPACE = re.compile(r"^\s*(?:inline\s+)?namespace\b[\w\s:]*$|^\s*extern\s*\"[^\"]*\"\s*$")
SHOWN = re.compile(r"\b(public|protected|private)\s*(?:\w+\s*)?:(?!:)")


def language(paths):
    plain = all(p.endswith((".c", ".h")) for p in paths)
    return "C" if plain and any(p.endswith(".c") for p in paths) else "C++"


def is_manifest(project, path):
    """A CMake file that starts a project. One per folder is common, and folders split a project well enough."""
    return path.rpartition("/")[2] in {"CMakeLists.txt", "meson.build"} and bool(
        re.search(r"^\s*project\s*\(", project.text(path), re.M | re.I))


def manifest(project, path):
    text = project.text(path)
    name = re.search(r"^\s*project\s*\(\s*[\"']?([\w.+-]+)", text, re.M | re.I)
    about = re.search(r"\bDESCRIPTION\s+\"([^\"]+)\"", text)
    return name[1] if name else "", about[1] if about else ""


def _type(text, many=False):
    return angle_type(text, LISTS, TABLES, WRAPPERS, {"optional", "TOptional"}, NOISE, many)


def _prepared(text):
    """The masked text without preprocessor lines, and the names that #define gives."""
    code, names = mask(text, "c"), []

    def drop(match):
        defined = re.match(r"[ \t]*#[ \t]*define[ \t]+(\w+)", match[0])
        if defined:
            names.append(defined[1])
        return re.sub(r"[^\n]", " ", match[0])

    return re.sub(r"^[ \t]*#(?:[^\n\\]|\\.|\\\n)*", drop, code, flags=re.M), names


class _Reader:
    def __init__(self, project, paths):
        self.project, self.paths, self.files = project, set(paths), {p: File(p) for p in paths}
        self.ends = {}  # last part of a path -> paths
        for path in paths:
            self.ends.setdefault(path.rpartition("/")[2], []).append(path)

    def include(self, path, wanted):
        """The file of the project that an #include means."""
        near = posixpath.normpath(posixpath.join(path.rpartition("/")[0], wanted))
        if near in self.paths:
            return near
        wanted = posixpath.normpath(wanted).lstrip("./")
        found = [p for p in self.ends.get(wanted.rpartition("/")[2], []) if p == wanted or p.endswith("/" + wanted)]
        return max(found, key=lambda p: (len(posixpath.commonprefix([p, path])), -len(p), p), default=None)

    def read(self):
        raw, methods = {}, {}
        for path, file in self.files.items():
            text = self.project.text(path)
            for quote, wanted in re.findall(r"^[ \t]*#[ \t]*(?:include|import)[ \t]*([<\"])([^>\"\n]+)", text, re.M):
                home = self.include(path, wanted)
                if home and home != path:
                    file.uses.add(home)
                elif not home and "/" in wanted and quote == "<" and not wanted.startswith(("sys/", "bits/", "netinet/", "arpa/")):
                    file.libraries.add(wanted.partition("/")[0])
            code, defined = _prepared(text)
            file.about = comment_on_top(text, mask(text, "c"))
            guard = re.compile(r"_?_?" + re.sub(r"\W", "_", path.rpartition("/")[2]) + r"_*$|\w*_(?:H|HPP|HH|INCLUDED|GUARD)_*$", re.I)
            self.defined = [n for n in defined if path.endswith(HEADERS) and not guard.match(n)]
            raw[path], names = [], []
            self._scope(path, text, code, pairs(code), 0, len(code), raw[path], names, methods)
            file.types = [made for made, _ in raw[path]]
            names += [n for n in self.defined if not n.startswith("_")][:8]
            file.items = list(dict.fromkeys(names))
        listed_in = {path: set(file.items) for path, file in self.files.items()}
        for path, file in self.files.items():  # what a header announces is listed there only
            if not path.endswith(HEADERS):
                announced = {name for other in file.uses if other.endswith(HEADERS) for name in listed_in[other]}
                file.items = [name for name in file.items if name not in announced]
        for path, found in raw.items():
            near = self._reach(path)
            homes = {}
            for other in near:
                for made in self.files[other].types:
                    homes.setdefault(made.name, (other, made.name))
            for made, links in found:
                made.links = [(relation, homes[name], many) for relation, name, many in links if name in homes]
        return self.files

    def _reach(self, path):
        """The file and everything that it includes, nearest first."""
        seen, todo = [path], [path]
        for current in todo:
            for other in sorted(self.files[current].uses):
                if other not in seen:
                    seen.append(other)
                    todo.append(other)
        return seen

    def _scope(self, path, text, code, closes, start, end, raw, names, methods):
        header = path.endswith(HEADERS)
        typedef = None  # `typedef struct {...} Name;` gives its name after the body
        for at, stop, inner, last in statements(code, closes, start, end):
            head = code[at:stop]
            if typedef:
                made, typedef = typedef, None
                if name := re.match(r"\s*\**\s*(\w+)", head):
                    if not made[0].name:
                        made[0].name = name[1]
                    names.append(made[0].name)
                if made[0].name:
                    raw.append(made)
                if inner is None:
                    continue
            if inner is not None and SPACE.match(head):
                self._scope(path, text, code, closes, inner, last, raw, names, methods)
                continue
            plain = re.sub(r"^\s*(?:template\s*<(?:[^<>]|<[^<>]*>)*>\s*)+", " ", head)
            # API(char *) name(...) gives the result inside a macro.
            plain = re.sub(r"^(\s*(?:\w+\s+)*)[A-Z][A-Z0-9_]+\s*\(([^()]*)\)\s*(?=[\w*]+\s*\()", r"\1 \2 ", plain)
            kind = TYPE.search(plain) if "(" not in re.sub(r"\w+\s*\([^)]*\)\s*(?=\w+\s*(?:final\s*)?(?::|$))", "", plain) and "=" not in plain else None
            if inner is not None and kind:
                place = at + len(head) - len(head.lstrip())
                made = self._type(path, kind, code, closes, inner, last, comment_above(text, code, place))
                if re.match(r"\s*typedef\b", head):
                    typedef = made
                elif made[0].name:
                    raw.append(made)
                    names.append(made[0].name)
                continue
            called = re.search(r"([\w:~]+)\s*\(", plain)
            if called and "=" not in plain[:called.start()] and not re.match(r"\s*(?:typedef|using|return|if|for|while|switch|static_assert)\b", plain):
                name = called[1]
                if "::" not in name and re.search(r"\w[\s*&>]+$", plain[:called.start()]) and (
                        inner is not None or header) and not re.search(r"\bstatic\b(?!\s+inline)", plain[:called.start()]):
                    names.append(name)
            elif alias := re.match(r"\s*using\s+(\w+)\s*=|\s*typedef\b.*?(\w+)\s*$", plain, re.S):
                names.append(alias[1] or alias[2])
        if typedef and typedef[0].name:
            raw.append(typedef)

    def _type(self, path, kind, code, closes, start, end, about):
        word = "enum" if kind[1].startswith("enum") else kind[1]
        made, links = Type(kind[2] or "", word, path, path.endswith(HEADERS), about), []
        if word == "enum":
            made.fields = [(m[1], "") for p in pieces(code[start:end], angles=False) if (m := re.match(r"(\w+)", p))]
            return made, links
        for part in pieces(kind[3] or ""):
            short, held = _type(re.sub(r"\b(?:public|protected|private)\b", "", part))
            links += [("extends", *h) for h in held[:1]]
        shown, abstract, concrete = word != "class", 0, 0
        for at, stop, inner, _ in statements(code, closes, start, end):
            part = code[at:stop]
            labels = list(SHOWN.finditer(part))
            if labels:
                shown, part = labels[-1][1] == "public", part[labels[-1].end():]
            part = re.sub(r"^\s*(?:template\s*<(?:[^<>]|<[^<>]*>)*>\s*)+", " ", part).strip()
            if not part or re.match(r"(?:using|typedef|friend|static_assert)\b|.*\boperator\b|(?:class|struct|union|enum(?:\s+class)?)\s+\w+$", part, re.S) or (inner is not None and TYPE.search(part) and "(" not in part):
                continue
            # `Type name GUARDED_BY(lock)` is a field, and the macro says nothing about a function either.
            part = re.sub(r"((?:\w[\s*&>]+\w+(?:\s*\[[^\]]*\])?|\)[\s\w]*))\s+[A-Z][A-Z0-9_]{2,}\s*\([^()]*\)", r"\1", part)
            called = re.search(r"(~?\w+)\s*\(", part.partition("=")[0])
            pointer = re.match(r"([^(]*)\(\s*(?:\w+\s+)*\*\s*(\w+)\s*(?:\[[^\]]*\]\s*)?\)\s*\(", part, re.S)
            if pointer:  # int (*read)(void *)
                made.fields.append((pointer[2], "function"))
            elif called:
                name = called[1]
                if re.search(r"=\s*0\s*$", part):
                    abstract += 1
                elif name not in {made.name, "~" + made.name}:
                    concrete += 1
                if shown and name not in {made.name, "~" + made.name} and name not in made.functions and (
                        not re.fullmatch(r"[A-Z][A-Z0-9_]+", name)):  # a macro such as Q_OBJECT(...)
                    made.functions.append(name)
            elif not re.match(r"static\b", part):
                first, *more = pieces(part)
                field = re.match(r"(.*?[\s*&>])(\w+)\s*(\[.*?)?\s*(?::\s*\w+\s*)?(?:=.*)?$", first, re.S)
                if field:
                    short, held = _type(field[1], bool(field[3]))
                    made.fields.append((field[2], listed(short) if field[3] else short))
                    made.fields += [(n[1], short) for other in more if (n := re.match(r"[\s*&]*(\w+)", other))]
                    links += [("holds", *h) for h in held]
        if abstract and not concrete and not made.fields:
            made.kind = "interface"
        return made, links


def read(project, paths, units):
    return _Reader(project, paths).read()
