"""Reads database schemas: SQL files in the order they run, and CREATE TABLE statements inside code.

Migrations are applied one after another, so a page shows the tables as they are now.
"""
import re

from .base import Component, Source, Type, comment_above, comment_on_top, listed, mask, optional, pieces, shorten

SUFFIXES = (".sql", ".ddl", ".psql", ".pgsql", ".sqlite")
PART = r'(?:"[^"\n]+"|`[^`\n]+`|\[[^\]\n]+\]|\w+)'
NAME = rf"({PART}(?:\s*\.\s*{PART})*)"
MAYBE = r"(?:IF\s+(?:NOT\s+)?EXISTS\s+)?"
CREATE = re.compile(r"\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:GLOBAL|LOCAL|TEMP|TEMPORARY|UNLOGGED|VIRTUAL|MATERIALIZED|RECURSIVE|FOREIGN|UNIQUE|CONSTRAINT)\s+)*"
                    rf"(TABLE|VIEW|TYPE|DOMAIN|FUNCTION|PROCEDURE|TRIGGER)\s+{MAYBE}{NAME}", re.I)
ALTER = re.compile(rf"\s*ALTER\s+TABLE\s+{MAYBE}(?:ONLY\s+)?{NAME}\s*(.*)", re.I | re.S)
DROP = re.compile(rf"\s*DROP\s+(?:MATERIALIZED\s+)?(?:TABLE|VIEW|TYPE)\s+{MAYBE}([^;]+)", re.I)
REFERS = re.compile(rf"\bREFERENCES\s+{NAME}", re.I)
READS = re.compile(rf"\b(?:FROM|JOIN)\s+(?:ONLY\s+)?{NAME}", re.I)
QUERY = re.compile(rf"\b(?:FROM|JOIN|INSERT\s+(?:OR\s+\w+\s+)?INTO|REPLACE\s+INTO|UPDATE|DELETE\s+FROM)\s+(?:ONLY\s+)?{NAME}")
RULE = re.compile(r"(?:CONSTRAINT|PRIMARY\s+KEY|FOREIGN\s+KEY|UNIQUE|CHECK|EXCLUDE|LIKE|INDEX|KEY|FULLTEXT|PERIOD)\b(?!\s+\w+\s*(?:,|$))", re.I)
TYPED = re.compile(r"\s*(?!(?:NOT|NULL|PRIMARY|UNIQUE|DEFAULT|CHECK|REFERENCES|COLLATE|GENERATED|CONSTRAINT|AS)\b)"
                   rf"({PART}(?:\s*\.\s*{PART})?(?:\s+(?:varying|precision|unsigned|with(?:out)?\s+time\s+zone))*)\s*(?:\([^)]*\))?"
                   r"(\s+with(?:out)?\s+time\s+zone)?\s*((?:\[\s*\d*\s*\])+|ARRAY\b)?", re.I)
BACK = re.compile(r"^--\s*(?:\+goose\s+Down|\+migrate\s+Down|migrate:down|\+micrate\s+Down|rollback\b)|^--+\s*down\s*$", re.I | re.M)
SORTING = re.compile(r"(?:migrations?|sql|schemas?|db|databases?|tables|views|seeds?|seeders|queries|up|versions|functions|triggers|"
                     r"postgres(?:ql)?|pg|sqlite3?|mysql|mariadb|h2|hsqldb|mssql|sqlserver|oracle|init|src|resources|main|v?\d.*)$", re.I)
EMBEDDED = re.compile(rf"\bCREATE\s+(?:VIRTUAL\s+)?TABLE\s+{MAYBE}{NAME}\s*(?:USING\s+\w+\s*)?\(")
INDEX = re.compile(rf"\s*CREATE\s+(?:UNIQUE\s+)?INDEX\b.*?\bON\s+(?:ONLY\s+)?{NAME}\s*(?:USING\s+\w+\s*)?\(\s*({PART})", re.I | re.S)
MONEY = re.compile(r"(?:^|_)(?:(?:price|amount|cost|balance|salary|fee|tax)s?(?=_(?:due|paid|total|net|gross|usd|eur)$|$)|total_(?:due|paid)$|(?:sub)?total$)", re.I)
WORDS = r"(?:SELECT\b[^\"'`]*\bFROM|INSERT\s+INTO|UPDATE\b[^\"'`]*\bSET|DELETE\s+FROM)\b"  # the beginning of a query
# What is often wrong in queries, in SQL files and in code alike. A template with a tag, such as sql`...`, is safe.
DOUBTS = (
    (re.compile(r"\bNATURAL\s+(?:(?:LEFT|RIGHT|FULL|INNER)\s+)?(?:OUTER\s+)?JOIN\b"), "NATURAL JOIN changes its meaning when a column is added. Name the columns."),
    (re.compile(r"\bMAX\s*\([^()]*\)\s*\+\s*1\b"), "The highest number plus 1 is given twice when two do it at once. Let the database count."),
    (re.compile(rf"\b[fF][rR]?(?:\"\"\"|\"|\x27\x27\x27)\s*{WORDS}[^\"]*?(?<!\{{)\{{(?!\{{)|\b[fF][rR]?'\s*{WORDS}[^'\n]*?(?<!\{{)\{{(?!\{{)"
                rf"|(?<![\w)\]])`\s*{WORDS}[^`]*\$\{{|\bformat!\(\s*r?#?\"\s*{WORDS}[^\"]*\{{"
                rf"|\"\s*{WORDS}[^\"\n]*\"\s*\+\s*[A-Za-z_]|'\s*{WORDS}[^'\n]*'\s*\+\s*[A-Za-z_]"),
     "A query is put together from text. Pass the values as parameters."),
)
FINE = "overlord: fine"  # in a comment on the same line
DIALECTS = (
    ("PostgreSQL", r"\b(?:BIG|SMALL)?SERIAL\b|\bJSONB\b|\bTIMESTAMPTZ\b|\bCREATE\s+(?:EXTENSION|TYPE|DOMAIN|POLICY|SCHEMA)\b|\$\w*\$|::\w|\bBYTEA\b|\bPLPGSQL\b|\bgen_random_uuid\b"),
    ("SQLite", r"\bAUTOINCREMENT\b|\bWITHOUT\s+ROWID\b|\bPRAGMA\s|\bVIRTUAL\s+TABLE\b|\)\s*STRICT\b|\bINSERT\s+OR\s+(?:REPLACE|IGNORE)\b"),
    ("H2", r"(?!)"),
    ("MySQL", r"\bAUTO_INCREMENT\b|\bENGINE\s*="),
)


def _parts(name):
    return tuple(p.strip('"`[]') for p in re.findall(PART, name))


def _order(path):
    """Migrations run by number: 2_users.sql before 10_orders.sql."""
    return [[(0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in re.split(r"(\d+)", part) if p]
            for part in path.split("/")]


class _Schema:
    """The tables, views and types that are left after running every statement in order."""

    def __init__(self):
        self.types, self.links = {}, {}  # (schema, name) -> Type; -> {column or number: name it refers to}
        self.indexed = set()  # (table, column) that an index begins with, in small letters

    def find(self, parts):
        """The key of a name that may leave out its schema."""
        key = (parts[-2] if len(parts) > 1 else "", parts[-1])
        if key in self.types:
            return key
        same = [k for k in self.types if k[1].lower() == key[1].lower() and (not key[0] or not k[0] or k[0] == key[0])]
        return same[0] if same else None

    def _add(self, name, kind, path, about):
        parts = _parts(name)
        key = (parts[-2] if len(parts) > 1 else "", parts[-1])
        known = self.find(parts)
        if known:
            return known, None
        self.types[key] = Type(parts[-1], kind, path, True, "" if about.lower() == parts[-1].lower() else about)
        self.links[key] = {}
        return key, self.types[key]

    def _column(self, key, part):
        """Adds one column or table rule."""
        made, links = self.types[key], self.links[key]
        target = REFERS.search(part)
        rule = RULE.match(part)
        if rule:
            columns = re.search(r"\bFOREIGN\s+KEY\s*(?:\w+\s*)?\(([^)]*)\)", part, re.I)
            if target:
                links[(_parts(columns[1]) or ("",))[0] if columns else len(links)] = _parts(target[1])
            if first := re.search(rf"\b(?:PRIMARY\s+KEY|UNIQUE|KEY|INDEX)\s*(?:KEY\s*|INDEX\s*)?(?:{PART}\s*)?\(\s*({PART})",
                                   re.sub(r"\bFOREIGN\s+KEY\b", "", part, flags=re.I), re.I):
                self.indexed.add((key[1].lower(), _parts(first[1])[0].lower()))
            if keys := re.search(r"\bPRIMARY\s+KEY\s*(?:\w+\s*)?\(([^)]*)\)", part, re.I):
                made.fields = [(n, t.rstrip("?") + " key" if n in _parts(keys[1]) and not t.endswith("key") else t) for n, t in made.fields]
            return
        name = re.match(PART, part)
        if not name:
            return
        title, rest = name[0].strip('"`[]'), part[name.end():]
        typed = TYPED.match(rest)
        short = ""
        if typed:
            kind = _parts(typed[1])[-1] if "." in typed[1] or '"' in typed[1] else " ".join(typed[1].split())
            zone = f"{typed[1]} {typed[2] or ''}".lower()
            short = "timestamptz" if "timestamp" in zone and " with time zone" in zone else kind.lower() if kind.isupper() else kind
            short = {"character varying": "varchar", "double precision": "double"}.get(short.lower(), short)
            if re.search(r"\s+with(?:out)?\s+time\s+zone", short, re.I):
                short = short.split()[0].lower()
            links[title, "type"] = _parts(typed[1])
            short = listed(short) if typed[3] else short
        is_key = re.search(r"\bPRIMARY\s+KEY\b", rest, re.I)
        if is_key or re.search(r"\bUNIQUE\b", rest, re.I):
            self.indexed.add((key[1].lower(), title.lower()))
        needed = is_key or re.search(r"\bNOT\s+NULL\b|\bGENERATED\b|\bSERIAL\b|\bBIGSERIAL\b", rest, re.I)
        short = f"{short} key".strip() if is_key else short if needed or not short else optional(short)
        made.fields.append((title, short))
        if target:
            links[title] = _parts(target[1])

    def run(self, path, text):
        """Applies the statements of one file. Returns the names of what it creates or changes."""
        undo = BACK.search(text)
        text = text[:undo.start()] if undo else text
        code, names, start = mask(text, "sql"), [], 0
        for end in [*(m.start() for m in re.finditer(";", code)), len(code)]:
            part, at, start = code[start:end], start, end + 1
            if create := CREATE.match(part):
                kind, name = create[1].upper(), create[2]
                at += len(part) - len(part.lstrip())
                names.append(_parts(name)[-1])
                if kind in {"TABLE", "VIEW", "TYPE"}:
                    self._create(kind, name, part[create.end():], text[at:end], path, comment_above(text, code, at))
            elif index := INDEX.match(part):
                self.indexed.add((_parts(index[1])[-1].lower(), _parts(index[2])[0].lower()))
            elif alter := ALTER.match(part):
                key = self.find(_parts(alter[1]))
                if key:
                    names.append(self.types[key].name)
                    self._alter(key, alter[2])
            elif drop := DROP.match(part):
                for name in pieces(re.sub(r"\b(?:CASCADE|RESTRICT)\b", "", drop[1], flags=re.I)):
                    if _parts(name) and (key := self.find(_parts(name))):
                        del self.types[key], self.links[key]
                        self.indexed = {one for one in self.indexed if one[0] != key[1].lower()}
            elif comment := re.match(rf"\s*COMMENT\s+ON\s+(?:TABLE|VIEW|TYPE)\s+{NAME}\s+IS\s+'", part, re.I):
                key, said = self.find(_parts(comment[1])), re.search(r"\bIS\s+'((?:''|[^'])*)'", text[at:end], re.I)
                if key and said:
                    self.types[key].about = shorten(said[1].replace("''", "'"))
        # Query files for tools such as sqlc name their queries in comments.
        return list(dict.fromkeys(names + re.findall(r"^--\s*name:\s*:?(\w+)", text, re.M)))

    def _create(self, kind, name, rest, text, path, about):
        if kind == "TABLE":
            key, made = self._add(name, "table", path, about)
            opening = rest.find("(")
            if not made or opening < 0:
                return
            inner = rest[opening + 1:rest.rfind(")")]
            for part in pieces(inner, angles=False):
                if not re.match(r"\w+\s*=", part):  # options of a virtual table
                    self._column(key, part)
        elif kind == "VIEW":
            key, made = self._add(name, "view", path, about)
            key = key if made else self.find(_parts(name))
            self.links[key] = {n: _parts(m[1]) for n, m in enumerate(READS.finditer(rest))}
        else:
            values = re.match(r"\s*AS\s+ENUM\s*\(", rest, re.I)
            key, made = self._add(name, "enum" if values else "type", path, about)
            if made and values:
                made.fields = [(v, "") for v in re.findall(r"'((?:''|[^'])*)'", text)]
            elif made and (opening := rest.find("(")) >= 0:
                for part in pieces(rest[opening + 1:rest.rfind(")")], angles=False):
                    self._column(key, part + " NOT NULL")

    def _alter(self, key, rest):
        made, links = self.types[key], self.links[key]
        if moved := re.match(rf"RENAME\s+TO\s+({PART})", rest, re.I):
            new = (key[0], moved[1].strip('"`[]'))
            made.name = new[1]
            self.types[new], self.links[new] = self.types.pop(key), self.links.pop(key)
            self.indexed = {(new[1].lower() if table == key[1].lower() else table, column) for table, column in self.indexed}
            for others in self.links.values():
                others.update({k: (*v[:-1], new[1]) for k, v in others.items() if v[-1] == key[1]})
            return
        if moved := re.match(rf"RENAME\s+(?:COLUMN\s+)?({PART})\s+TO\s+({PART})", rest, re.I):
            old, new = (moved[n].strip('"`[]') for n in (1, 2))
            made.fields = [(new if n == old else n, t) for n, t in made.fields]
            self.indexed = {(table, new.lower() if (table, column) == (key[1].lower(), old.lower()) else column) for table, column in self.indexed}
            for before, after in ((old, new), ((old, "type"), (new, "type"))):
                if before in links:
                    links[after] = links.pop(before)
            return
        for part in pieces(rest, angles=False):
            if added := re.match(rf"ADD\s+(?:COLUMN\s+)?{MAYBE}(.*)", part, re.I | re.S):
                if not any(n == (_parts(added[1]) or ("",))[0] for n, _ in made.fields):
                    self._column(key, added[1].strip().removeprefix("(").removesuffix(")") if added[1].startswith("(") else added[1])
            elif dropped := re.match(rf"DROP\s+(?:COLUMN\s+)?(?!CONSTRAINT\b){MAYBE}({PART})", part, re.I):
                gone = dropped[1].strip('"`[]')
                made.fields = [f for f in made.fields if f[0] != gone]
                links.pop(gone, None), links.pop((gone, "type"), None)
            elif changed := re.match(rf"ALTER\s+(?:COLUMN\s+)?({PART})\s+(.*)", part, re.I | re.S):
                name, what = changed[1].strip('"`[]'), changed[2]
                typed = re.match(r"(?:SET\s+DATA\s+)?TYPE\s+(.*)", what, re.I | re.S)
                for n, (title, short) in enumerate(made.fields):
                    if title != name:
                        continue
                    if re.match(r"SET\s+NOT\s+NULL", what, re.I):
                        made.fields[n] = (title, short.rstrip("?"))
                    elif re.match(r"DROP\s+NOT\s+NULL", what, re.I) and short:
                        made.fields[n] = (title, optional(short))
                    elif typed:
                        kept = made.fields[:]
                        self._column(key, f"{changed[1]} {typed[1]}" + ("" if short.endswith("?") else " NOT NULL"))
                        made.fields, new = kept, made.fields[-1]
                        made.fields[n] = new

    def doubts(self, dialect):
        """Columns that are often a mistake, as [(file, what)]. MySQL makes an index for each foreign key by itself."""
        found = []
        for key, made in self.types.items():
            if made.kind != "table":
                continue
            if "MySQL" not in dialect:
                found += [(made.file, f"{made.name}.{column} refers to another table and has no index, so deleting there and joining read everything.")
                          for column in self.links[key] if isinstance(column, str) and column and (key[1].lower(), column.lower()) not in self.indexed]
            found += [(made.file, f"{made.name}.{column} holds money as {kind.rstrip('?')}, which cannot keep cents exactly.")
                      for column, kind in made.fields if MONEY.search(column) and re.match(r"(?:real|float\d*|double)\b", kind, re.I)]
        return found

    def finished(self):
        """The types with their links in place."""
        doubled = {name for _, name in self.types if sum(k[1] == name for k in self.types) > 1}
        for (schema, name), made in self.types.items():
            made.name = f"{schema}_{name}" if schema and name in doubled else made.name
        for key, made in self.types.items():
            for parts in self.links[key].values():
                other = self.find(parts)
                if other and other != key:
                    made.holds[self.types[other].name] = ""
        return list(self.types.values())


def _query_doubts(path, text):
    """What is often wrong in the queries of one file, as [(file:line, what)]."""
    found = []
    code = mask(text, "sql") if path.endswith(SUFFIXES) else text
    for sign, what in DOUBTS:
        for match in sign.finditer(code):
            at = text.count("\n", 0, match.start())
            line = text.splitlines()[at]
            if FINE not in line and not re.match(r"\s*(?://|#|\*|--)", line):
                found.append((f"{path}:{at + 1}", what))
    return found


def _home(path):
    """The folder that a schema belongs to: services/shop for services/shop/db/migrations/1_first.sql."""
    parts = path.split("/")[:-1]
    while parts and SORTING.match(parts[-1]):
        parts.pop()
    return "/".join(parts)


def scan(project, paths, components, taken):
    """One component for each database of the project. Notes which components use it."""
    groups, places = {}, {}
    for path in sorted(paths, key=_order):
        if not re.search(r"(?:^|[._/-])(?:down|rollback|undo)\.\w+$|(?:^|/)(?:down|U\d[^/]*)(?:/|$)", path):
            groups.setdefault(_home(path), []).append(path)
    for component in components:
        for file in component.files:
            path = "/".join(p for p in (component.source, file.name) if p)
            places[path] = component
    schemas = {}
    for home, members in groups.items():
        schema, files = _Schema(), []
        for path in members:
            text = project.text(path)
            about, names = comment_on_top(text, mask(text, "sql")), schema.run(path, text)
            files.append((path, "" if about in names else about, names))
        schemas[home] = schema, files
    if len(schemas) > 1:  # folders without any table, such as loose queries, belong to the first one that has some
        for home in [h for h, (schema, _) in schemas.items() if not schema.types]:
            if target := next((h for h, (schema, _) in schemas.items() if schema.types), None):
                schemas[target][1].extend(schemas.pop(home)[1])

    inside = {}
    for path, component in places.items():
        text = project.text(path)
        broken = 0
        for match in EMBEDDED.finditer(text) if "CREATE" in text else ():
            end, depth = match.end(), 1
            while end < min(len(text), match.end() + 20000) and depth and broken < 5:
                depth += (text[end] == "(") - (text[end] == ")")
                end += 1
            broken += bool(depth)
            if depth or any(schema.find(_parts(match[1])) for schema, _ in schemas.values()):
                continue
            inside.setdefault(component.path, {}).setdefault(path, []).append(_readable(text[match.start():end]))
    for home, found in inside.items():
        schema, files = schemas.get(home) or (_Schema(), [])
        for path, created in found.items():
            files.append((path, "Creates tables from code.", schema.run(path, ";\n".join(created))))
        schemas[home] = schema, files

    for path in places:  # code that makes its tables often makes their indexes in another string
        for match in INDEX.finditer(project.text(path)) if "INDEX" in project.text(path) else ():
            for schema, _ in schemas.values():
                schema.indexed.add((_parts(match[1])[-1].lower(), _parts(match[2])[0].lower()))

    made = []
    for home, (schema, files) in sorted(schemas.items()):
        types = schema.finished()
        doubts = schema.doubts(_dialect([(path, project.text(path)) for path, *_ in files]))
        if not types and not any(names for *_, names in files):
            continue
        name = "database" if len(schemas) == 1 or not home else home.rpartition("/")[2] + "-database"
        while name.lower() in taken:
            name += "-2"
        taken.add(name.lower())
        folders = [path.split("/")[:-1] for path, *_ in files]
        base = "/".join(p[0] for p in _while_same(zip(*folders)))
        inner = lambda path, base=base: path[len(base) + 1:] if base else path  # noqa: E731
        where = {t.name: t.file for t in types}
        sources = []
        for path, about, names in files:
            uses = {where[other] for t in types if t.file == path for other in t.holds} - {path}
            sources.append(Source(inner(path), about, names, sorted(map(inner, uses))))
        for kind in types:
            kind.file = inner(kind.file)
        tables = sum(t.kind == "table" for t in types)
        dialect = _dialect([(path, project.text(path)) for path, *_ in files])
        about = f"The {dialect + ' ' if dialect != 'SQL' else ''}database: {tables} table{'' if tables == 1 else 's'}" + (
            f" and {n} view{'' if n == 1 else 's'}" if (n := sum(t.kind == "view" for t in types)) else "") + "."
        component = Component(name, base or ".", about, set(), set(), sources, [], types, source=base, language=dialect)
        made.append(component)
        for path, *_ in files:
            doubts += [] if path in places else _query_doubts(path, project.text(path))
        known, scripts = {k[1].lower() for k in schema.types}, {path.rpartition("/")[2] for path, *_ in files if path not in places}
        for path, user in places.items():
            text = project.text(path)
            if any(_parts(m[1])[-1].lower() in known for m in QUERY.finditer(text)) or any(s in text for s in scripts) or (
                    path in inside.get(home, {})):
                user.uses = {*user.uses, name}
                doubts += _query_doubts(path, text)
        component.doubts = [f"{where} {what}" for where, what in doubts]
    return made


def _dialect(files):
    """The databases that the files are written for, by folder name or else by what only one of them knows."""
    found = []
    for path, text in files:
        named = next((title for title, *_ in DIALECTS if re.search(rf"(?:^|[/_.-]){title[:6]}", path, re.I)), None)
        title = named or next((title for title, sign in DIALECTS if re.search(sign, text, re.I)), None)
        if title and title not in found and (named or not found):
            found.append(title)
    return " and ".join([", ".join(found[:-1]), found[-1]] if len(found) > 1 else found) or "SQL"


def _while_same(columns):
    for column in columns:
        if len(set(column)) > 1:
            return
        yield column


def _readable(text):
    """SQL from a string in code, without what the language around it adds."""
    text = re.sub(r"[\"'`]\s*(?:\+|\.|\\|,)?\s*\n\s*(?:\+\s*)?[rbuf]{0,2}[\"'`]", "\n", text)  # "a " \n "b"
    return re.sub(r"\\n|\\\n|\\(?=\")", " ", text)
