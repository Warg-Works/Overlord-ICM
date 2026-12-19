"""Reads Python with Python's own parser."""
import ast
import re
import sys

from .base import File, Type, listed, optional, prose, shorten

SUFFIXES = (".py", ".pyi")
SHORT = "py"
PACKAGES = False
DOCS = ("__init__.py",)
ENTRIES = ("__main__.py", "main.py", "app.py")
LISTS = {"list", "List", "set", "Set", "frozenset", "FrozenSet", "Sequence", "Iterable", "Iterator", "Collection", "deque",
         "tuple", "Tuple", "AsyncIterator", "Generator", "QuerySet"}
TABLES = {"dict", "Dict", "Mapping", "MutableMapping", "defaultdict", "OrderedDict"}
WRAPPERS = {"Final", "ClassVar", "Annotated", "Required", "NotRequired", "ReadOnly", "Awaitable", "Mapped", "InitVar", "type", "Type"}
RELATIONS = {"ForeignKey", "OneToOneField", "ManyToManyField", "relationship"}
ENUMS = {"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "TextChoices", "IntegerChoices"}


def language(_):
    return "Python"


def is_manifest(project, path):
    return path.rpartition("/")[2] in {"pyproject.toml", "setup.py", "setup.cfg"}


def manifest(project, path):
    text = project.text(path)
    found = lambda key: re.search(rf"^\s*{key}\s*=\s*([\"'])(.+?)\1|^{key}\s*=\s*()([^\"'\n]+)$", text, re.M)  # noqa: E731
    name, about = found("name"), found("description")
    return (name[2] or name[4] or "").strip() if name else "", shorten((about[2] or about[4] or "")) if about else ""


def _name(node):
    """The last name of `a.b.C`, `C(...)` or `C[...]`."""
    while isinstance(node, (ast.Call, ast.Subscript)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def _type(node, many=False):
    """A short form of an annotation, and the (dotted name, in a collection) of every type it holds."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            try:
                return _type(ast.parse(node.value.strip(), mode="eval").body, many)
            except SyntaxError:
                return "other", []
        return "None" if node.value is None else "other", []
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        parts = [_type(node.left, many), _type(node.right, many)]
        held = [h for p in parts for h in p[1]]
        names = [p[0] for p in parts if p[0] != "None"]
        short = " or ".join(names)
        return (optional(short) if len(names) < 2 else short), held
    if isinstance(node, ast.Subscript):
        name = _name(node.value)
        inside = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if name in LISTS:
            short, held = _type(inside[0], True)
            return listed(short), held
        if name in TABLES and len(inside) > 1:
            key, value = _type(inside[0], True), _type(inside[1], True)
            return f"{key[0]} to {value[0]}", key[1] + value[1]
        if name == "Optional":
            short, held = _type(inside[0], many)
            return optional(short), held
        if name == "Union":
            parts = [_type(p, many) for p in inside]
            names = [p[0] for p in parts if p[0] != "None"]
            short = " or ".join(names)
            return short if len(names) == len(parts) else optional(short), [h for p in parts for h in p[1]]
        if name in WRAPPERS:
            return _type(inside[0], many)
        if name == "Literal":
            return "fixed values", []
        if name == "Callable":
            return "function", []
        short, held = _type(node.value, many)
        return short, held + [h for p in inside for h in _type(p, many)[1]]
    if isinstance(node, (ast.Name, ast.Attribute)):
        return _name(node), [(ast.unparse(node), many)]
    return "other", []


def _module_names(path, packages, roots):
    """Every dotted name under which this file could be imported."""
    parts = path.rsplit(".", 1)[0].split("/")
    if parts[-1] == "__init__":
        parts.pop()
    top = len(path.split("/")) - 1  # the folder above the outermost package that holds the file
    while top and "/".join(path.split("/")[:top]) in packages:
        top -= 1
    starts = {top, len(path.split("/")) - 1}
    starts |= {len(r.split("/")) if r else 0 for r in roots if not r or path.startswith(r + "/")}
    return {".".join(parts[n:]) for n in starts if parts[n:]}


class _Reader:
    def __init__(self, project, paths, units):
        self.project, self.trees, self.files = project, {}, {}
        packages = {p.rpartition("/")[0] for p in paths if p.endswith("/__init__.py")}
        roots = {"", *units, *(f"{u}/src" if u else "src" for u in {"", *units})}
        self.modules = {}
        for path in paths:
            text = project.text(path)
            try:
                tree = ast.parse(text)
            except (SyntaxError, ValueError):
                tree = None  # shown without details
            self.trees[path], self.files[path] = tree, File(path)
            for name in _module_names(path, packages, roots):
                self.modules.setdefault(name, []).append(path)
        self.only_named = {}  # {path: names that stand below if TYPE_CHECKING}
        self.names = {path: self._imports(path) for path in paths}
        self.tops = {path: {n.name for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))}
                     if tree else set() for path, tree in self.trees.items()}

    def module(self, path, dotted):
        """The file that `dotted` means when `path` imports it: the one with the most folders in common."""
        near = lambda other: sum(a == b for a, b in zip(path.split("/"), other.split("/")))  # noqa: E731
        return max(sorted(self.modules.get(dotted, [])), key=near, default=None)

    def _imports(self, path):
        """{local name: (file, name in that file or "")}, and notes which files and libraries are used."""
        found, file, tree = {}, self.files[path], self.trees[path]
        # Imports below `if TYPE_CHECKING:` never run. They name types, and often exist to avoid a circle.
        named = {id(inner) for node in ast.walk(tree) if isinstance(node, ast.If) and re.fullmatch(r"(?:\w+\.)?TYPE_CHECKING", ast.unparse(node.test))
                 for child in node.body for inner in ast.walk(child)} if tree else ()
        real = set()
        for node in ast.walk(tree) if tree else ():
            uses = set() if id(node) in named else file.uses
            if isinstance(node, (ast.Import, ast.ImportFrom)) and id(node) not in named:
                real.update(alias.asname or alias.name for alias in node.names)
            if isinstance(node, ast.Import):
                for alias in node.names:
                    home = self.module(path, alias.name)
                    if home:
                        uses.add(home)
                        found[alias.asname or alias.name] = (home, "")
                    else:
                        self._library(file, alias.name)
                        self._missing(file, alias.name)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    folder = path.split("/")[:-node.level]
                    base = "/".join([*folder, *base.split(".")] if base else folder)
                    inner = lambda name, base=base: next(  # noqa: E731
                        (p for p in (f"{base}/{name}".strip("/") + ".py", f"{base}/{name}/__init__.py".strip("/")) if p in self.files), None)
                    home = next((p for p in (base + ".py", f"{base}/__init__.py".strip("/")) if p in self.files), None)
                else:
                    inner = lambda name, base=base: self.module(path, f"{base}.{name}")  # noqa: E731
                    home = self.module(path, base)
                for alias in node.names:
                    target = inner(alias.name)
                    if target:
                        uses.add(target)
                        found[alias.asname or alias.name] = (target, "")
                    elif home:
                        found[alias.asname or alias.name] = (home, alias.name)
                    elif not node.level:
                        self._library(file, base)
                        self._missing(file, base)
                    else:
                        file.missing.add((base, True))
                    if not target:  # a name in the module, unless a file of that name was deleted
                        file.missing.add((f"{base if node.level else base.replace('.', '/')}/{alias.name}", False))
        self.only_named[path] = found.keys() - real
        return found

    def _missing(self, file, dotted):
        """Notes an import that leads nowhere. `a.b` can only mean a file of the project when the project has a package `a`."""
        top, _, rest = dotted.partition(".")
        home = next((paths[0] for name, paths in self.modules.items() if name.startswith(top + ".")), "") if rest and top not in getattr(sys, "stdlib_module_names", ()) else ""
        folder = home[:home.rfind(f"/{top}/") + 1] if f"/{top}/" in home else ""
        file.missing.add((folder + dotted.replace(".", "/"), bool(home)))

    @staticmethod
    def _library(file, dotted):
        top = dotted.partition(".")[0]
        if top and top not in getattr(sys, "stdlib_module_names", ()):  # Python 3.10 and newer know them
            file.libraries.add(top)

    def origin(self, path, name, depth=0):
        """Where a name that `path` knows is defined, through packages that only pass it on."""
        first, _, rest = name.partition(".")
        if not rest and name in self.tops.get(path, ()):
            return path, name
        known = self.names.get(path, {})
        for size in range(name.count("."), 0, -1):  # import a.b; a.b.C
            head = ".".join(name.split(".")[:size])
            if head in known and not known[head][1]:
                return self.origin(known[head][0], name[len(head) + 1:], depth + 1) if depth < 5 else None
        if first in known and not rest and depth < 5:
            home, title = known[first]
            return self.origin(home, title, depth + 1) if title and home != path else None
        return None

    def read(self):
        for path, tree in self.trees.items():
            file = self.files[path]
            for name, (home, title) in self.names[path].items():
                if title and name not in self.only_named.get(path, ()):  # from package import name: link to the file that defines the name
                    file.uses.add((self.origin(home, title) or (home,))[0])
            if not tree:
                continue
            comment = re.match(r"(?:\s*#[^\n]*\n)+", self.project.text(path))
            file.about = shorten((ast.get_docstring(tree) or "").split("\n\n")[0]) or (prose(comment[0]) if comment else "")
            names = []
            for node in tree.body:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    names.append(node.name)
                elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    names += [t.id for t in targets if isinstance(t, ast.Name) and re.fullmatch(r"[A-Z][A-Z0-9_]+", t.id)]
            names = list(dict.fromkeys(names))
            file.items = [n for n in names if not n.startswith("_")] or names
            file.types = [self._class(path, node) for node in tree.body if isinstance(node, ast.ClassDef)]
        return self.files

    def _class(self, path, node):
        bases = [_name(b) for b in node.bases]
        kind = ("enum" if ENUMS & set(bases) else "interface" if {"Protocol", "ABC"} & set(bases)
                or any(k.arg == "metaclass" and _name(k.value) == "ABCMeta" for k in node.keywords) else "class")
        made = Type(node.name, kind, path, not node.name.startswith("_"), shorten((ast.get_docstring(node) or "").split("\n\n")[0]))
        fields = {}

        def keep(name, short, held=()):
            found = [("holds", target, many) for title, many in held if (target := self.origin(path, title))]
            if not name.startswith("_") or found:  # an internal field matters when it links to another type
                fields.setdefault(name.lstrip("_") or name, short)
                made.links.extend(found)

        def value(of, known):
            """What a field gets: a typed parameter or a new object."""
            if isinstance(of, ast.Name) and of.id in known:
                return known[of.id]
            if isinstance(of, ast.BoolOp):
                return value(of.values[0], known)
            if isinstance(of, ast.Call) and _name(of)[:1].isupper():
                return _type(of.func)
            if isinstance(of, (ast.List, ast.ListComp, ast.Set, ast.Tuple)):
                return "list", []
            if isinstance(of, (ast.Dict, ast.DictComp)):
                return "table", []
            if isinstance(of, ast.Constant) and of.value is not None:
                return type(of.value).__name__, []
            return "", []

        for part in node.body:
            if isinstance(part, ast.AnnAssign) and isinstance(part.target, ast.Name):
                keep(part.target.id, *_type(part.annotation))
            elif isinstance(part, ast.Assign) and isinstance(part.targets[0], ast.Name):
                title, of = part.targets[0].id, part.value
                if kind == "enum":
                    keep(title, "")
                elif title == "__tablename__" or title.startswith("__"):
                    continue
                elif isinstance(of, ast.Call):  # models: name = CharField(...), owner = ForeignKey(User)
                    called, held = _name(of), []
                    for argument in of.args[:2] if called in RELATIONS or called in {"Column", "mapped_column"} else []:
                        target = _name(argument) or (argument.value if isinstance(argument, ast.Constant) else "")
                        if isinstance(target, str) and target[:1].isupper() and called in RELATIONS:
                            held.append((target.rpartition(".")[2], called == "ManyToManyField"))
                    short = _name(of.args[0]) if called in {"Column", "mapped_column"} and of.args else held[0][0] if held else called
                    keep(title, short or called, held)
                elif not title.isupper():
                    keep(title, *value(of, {}))
            elif isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if part.name == "__init__":
                    known = {a.arg: _type(a.annotation) for a in [*part.args.args, *part.args.kwonlyargs] if a.annotation}
                    for line in ast.walk(part):
                        target = line.targets[0] if isinstance(line, ast.Assign) else line.target if isinstance(line, ast.AnnAssign) else None
                        if isinstance(target, ast.Attribute) and _name(target.value) == "self":
                            keep(target.attr, *(_type(line.annotation) if isinstance(line, ast.AnnAssign) else value(line.value, known)))
                elif not part.name.startswith("_") and part.name not in made.functions:
                    made.functions.append(part.name)
        made.fields = list(fields.items())
        for base in node.bases:
            target = self.origin(path, ast.unparse(base).partition("[")[0])
            if target:
                made.links.append(("extends", target, False))
        return made


def read(project, paths, units):
    return _Reader(project, paths, units).read()
