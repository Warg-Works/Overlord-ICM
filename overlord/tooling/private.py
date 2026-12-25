"""Keeps the user's home folder, and with it their name, out of what Overlord writes into a project: `~` stands for it.

Only the folder is replaced, and the name in pytest's temporary ones (`pytest-of-NAME`). The bare name is left alone, since a short one would garble ordinary words.
"""
from functools import lru_cache
import os
from pathlib import Path
import re

SEP = r"(?:[\\/]|%5C|%5c|%2F|%2f)+"  # also escaped, as in JSON, and percent-encoded, as in a URL
# A path that begins with a separator begins here, and is no later part of another path. Behind a JSON escape such as \n,
# a flag such as -I, the colour code of a terminal, an encoded sign or the prefixes of a URL it begins as well.
LEFT = (r"(?:(?<![\w.\-~\\/})])|(?<=\\[nrtbf])|(?<=[\s\"'\[,]-[A-Za-z])|(?<=\[\dm)|(?<=[\[;]\d\dm)|(?<=;\dm)|(?<=%[0-9A-Fa-f]{2})"
        r"|(?<=@fs)|(?<=file://localhost))(?!(?<=[A-Za-z]:)//[^/])")
# The name ends here: C:\Users\name2 and C:\Users\name.old are other folders.
RIGHT = r"(?![\w\-~+@]|\.\w|%(?:20|[C-Fc-f][0-9A-Fa-f])|\\u(?!00[0-7])[0-9A-Fa-f]{4})"
SHARED = {"public", "shared", "default", "all users"}


def _parse(path):
    """(drive, folders) of C:\\a\\b, C:/a/b, /mnt/c/a/b or, on Windows, /c/a/b. The drive of /a/b is "". None for anything too short to
    be the home of one user, such as / or /root."""
    path = (path or "").replace("\\", "/").rstrip("/")
    found = re.match(r"([A-Za-z]):(/.+)$|/(?:mnt|cygdrive|host_mnt)/([A-Za-z])(/.+)$", path) or (os.name == "nt" and re.match(r"()()/([A-Za-z])(/.+)$", path))
    drive, rest = ((found[1] or found[3]).lower(), found[2] or found[4]) if found else ("", path)
    folders = tuple(part for part in rest.split("/") if part)
    return (drive, folders) if rest.startswith("/") and len(folders) > (0 if drive else 1) else None


@lru_cache(maxsize=32)
def _short(drive, folders, temps):
    """The 8.3 names that Windows may use for these folders, such as NAME~1, or the folders themselves."""
    if os.name == "nt" and drive:
        import ctypes
        room = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(f"{drive}:\\" + "\\".join(folders), room, 1024) and (found := _parse(room.value)) and len(found[1]) == len(folders):
            return found[1]
    for place in temps:  # often in the short form
        found = _parse(place)
        if found and found[0] == drive and len(found[1]) >= len(folders):
            *above, name = found[1][:len(folders)]
            if "~" in name and [a.lower() for a in above] == [a.lower() for a in folders[:-1]] and name[:2].lower() == folders[-1][:2].lower():
                return (*above, name)
    return folders


def _homes():
    """The user's home folders: the one of this system, and the one this project is in, which differs in WSL, a sandbox or on another disk."""
    env = os.environ.get
    return _known((os.path.expanduser("~"), env("USERPROFILE"), env("HOME"), (env("HOMEDRIVE") or "") + (env("HOMEPATH") or "")))


@lru_cache(maxsize=8)
def _known(places):
    places = list(places)
    places += [os.path.realpath(places[0])] if os.path.isdir(places[0]) else []
    found = list(filter(None, map(_parse, places)))
    if (own := _parse(str(Path(__file__).resolve()))) and own[1][0].lower() in ("users", "home") and len(own[1]) > 2 and own[1][1].lower() not in SHARED:
        found.append((own[0], own[1][:2]))
    drive, above = (own[0], own[1][:-4]) if own else ("", ())  # the folders above this project, which may lie on another disk
    found += [(drive, above[:n + 2]) for n, name in enumerate(above[:-1]) if above[n + 1].lower() not in SHARED
              and (n and name.lower() in ("users", "home") or name == "media" and above[:n] in ((), ("run",)))]  # /Volumes/DISK/Users/NAME, /run/media/NAME
    return tuple({(drive, tuple(f.lower() if drive else f for f in folders)): (drive, folders) for drive, folders in reversed(found)}.values())[::-1]


def _sign(sign):
    """One character of a folder's name, in each way it may be written."""
    if sign.isascii() and (sign.isalnum() or sign in "_-"):
        return sign
    ways = [re.escape(sign), "".join(f"(?:%{b:02X}|%{b:02x})" for b in sign.encode("utf-8"))]
    if sign == " ":
        ways += [r"\\+ ", r"\+"]
    if not sign.isascii():
        raw = sign.encode("utf-16-be").hex()
        ways.append("".join(rf"\\+u(?i:{raw[n:n + 4]})" for n in range(0, len(raw), 4)))
    return f"(?:{'|'.join(ways)})"


def _temps():
    return os.environ.get("TEMP"), os.environ.get("TMP")


def _pattern(drive, folders):
    """A regular expression for a folder in each form that programs print it, without what may follow."""
    both = zip(folders, _short(drive, folders, _temps()))
    path = SEP.join("(?:" + "|".join("".join(map(_sign, name)) for name in dict.fromkeys(pair)) + ")" for pair in both)
    if not drive:
        return LEFT + SEP + (f"(?i:{path})" if folders[0] == "Users" else path)  # macOS does not mind the case either
    forms = [f"{drive}(?::|%3A){SEP}{path}", f"{LEFT}{SEP}(?:(?:mnt|cygdrive|host_mnt){SEP})?{drive}{SEP}{path}"]
    if len(folders) > 1:
        forms.append(f"{LEFT}(?<![A-Za-z]:)(?<!%3A){SEP}{path}")  # without its drive
    return f"(?i:{'|'.join(forms)})"


def _hints(drive, folders):
    """What text must hold before it is worth a closer look: a plain part of the folder's last name."""
    return [max(re.findall(r"[a-z0-9]+", name.partition("~")[0].lower()) or [""], key=len) for name in (folders[-1], _short(drive, folders, _temps())[-1])]


@lru_cache(maxsize=8)
def _made(homes, _temps):  # the folders for temporary files are in the key, since the short names come from there
    homes = sorted(homes, key=lambda home: -len(home[1]))
    names = "|".join({"".join(map(_sign, folders[-1])) for _, folders in homes})
    return re.compile(f"(?:{'|'.join(_pattern(*home) for home in homes)}|(?<=pytest-of-)(?:{names})){RIGHT}") if homes else None, tuple({h for home in homes for h in _hints(*home)})


def _find(text):
    """The pattern for the home folders, or None when the text cannot hold one."""
    pattern, hints = _made(tuple(_homes()), _temps())
    low = text.lower()
    return pattern if pattern and any(hint in low for hint in hints) else None


def count(text):
    """How often the home folder stands in the text."""
    pattern = _find(text)
    return sum(1 for _ in pattern.finditer(text)) if pattern else 0


def clean(text):
    """The text with ~ for the home folder."""
    pattern = _find(text)
    return pattern.sub(lambda m: "//~" if m[0].startswith("///") else "~", text) if pattern else text


def clean_new(text, old):
    """Like `clean`, but lines that the file has already stay as they are: what was written earlier is only changed by `work.py redact`."""
    if clean(text) == text:
        return text
    have = set(old.splitlines())
    return "".join(line if line.rstrip("\r\n") in have else clean(line) for line in text.splitlines(keepends=True))


def deep(value):
    """`clean` for every text in lists and dictionaries."""
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {deep(key): deep(one) for key, one in value.items()}
    return [deep(one) for one in value] if isinstance(value, (list, tuple)) else value


@lru_cache(maxsize=8)
def _project(root):
    found = _parse(root)
    return re.compile(rf"(?:file:/*)?(?:{_pattern(*found)})(?:(?P<more>{SEP})(?=[\w.@(\[$])|{RIGHT})") if found else None


def relative(text, root):
    """Output of a program for a record: paths inside the project relative to it, and ~ for the home folder. Not for a command, which may run
    in another folder."""
    pattern = _project(str(root))
    return clean(pattern.sub(lambda m: "" if m["more"] else ".", text) if pattern else text)


def record(evidence):
    """The evidence of a check as it is written. `home` names the words of its command where ~ stands for the home folder, so that a ~ which
    the command really had stays one."""
    made, given = deep(evidence), evidence.get("command")
    if isinstance(given, list):
        home = sorted({*(evidence.get("home") or []), *(n for n, word in enumerate(given) if made["command"][n] != word)})
        made.update({"home": home} if home else {})
    if evidence.get("parts"):
        made["parts"] = [record(part) for part in evidence["parts"]]
    return made


def restore(evidence):
    """The evidence with the command as it runs on this computer."""
    if evidence.get("home") and isinstance(evidence.get("command"), list):
        evidence["command"] = [_full(word) if n in evidence["home"] else word for n, word in enumerate(evidence["command"])]
    for part in evidence.get("parts") or []:
        restore(part)
    return evidence


def same(one, other):
    """Whether two commands are the same, however each writes the home folder."""
    return list(one or []) == list(other or []) or deep(list(one or [])) == deep(list(other or []))


def _full(word):
    """The word of a command with the home folder for ~, with the separators that follow it. Of several homes the one that holds this project comes
    first, and it alone for a file of the project: a folder that the project left may still have the same one."""
    homes, project = _homes(), Path(__file__).resolve().parents[2]
    own = _parse(str(project)) or ("", ())
    low = lambda drive, folders: (drive, tuple(name.lower() if drive else name for name in folders))  # noqa: E731
    holds = [home for home in sorted(homes, key=lambda home: -len(home[1])) if low(own[0], own[1][:len(home[1])]) == low(*home)]

    def spell(match):
        rest = match[1]

        def path(home):
            sign = "\\\\" if rest.startswith("\\\\") else "\\" if home[0] and not rest.startswith("/") else "/"
            return (f"{home[0].upper()}:" if home[0] else "") + sign + sign.join(home[1]) + rest
        found = [path(home) for home in dict.fromkeys([*holds, *homes])] if len(homes) > 1 else []
        return next((one for one in found if os.path.exists(one) or Path(one).is_relative_to(project)), path(homes[0]) if homes else f"~{rest}")
    return re.sub(r"(?:(?<![\w~])(?<!pytest-of-)|(?<=-[A-Za-z]))~((?:[\\/][^\s\"';,)]*)?)(?![\w~])", spell, word)
