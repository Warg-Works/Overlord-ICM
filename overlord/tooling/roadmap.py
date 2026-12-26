"""Pure parse/render/position logic for overlord/docs/roadmap.md (no I/O)."""
import itertools
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

import assignments
import batch
import limits
import versions

# Work has names, M27, M27.9 and M27.9.1. Plain numbers are the IDs of projects from before v0.7.1, which only `renumber` changes.
ITEM = re.compile(r"^(?P<prefix>### |- |  - )\[(?P<mark>[ xX])\] (?P<id>(?<=^### \[.\] )M\d+|M\d+(?:\.\d+){1,2}|\d+(?:\.\d+){1,4}) (?P<rest>.*)$")
VERSION = re.compile(r"^Version: (\d+\.\d+\.\d+(?:\.\d+|-\d+)?)$")
RELEASED = re.compile(r"^Released: (\d+\.\d+\.\d+)$")
# Item- or Version-shaped lines that must match ITEM/VERSION; un-numbered backlog lines stay prose.
SUSPECT = re.compile(r"^\s*[-*] \[.\]\s*(?:\d|M\d+\.\d)|^#+ \[.\]\s*(?:\d|M\d)|^Version:|^Released:")
# What a milestone heading may say after its title: the kind of release that it is, and a version that the user chose.
HEADING = re.compile(r"(?:fixes|breaks: D-\d+|release: \d+\.\d+\.\d+)")
GATE_FIELD = re.compile(r"gate(?:-.+)?$")
WAITS = re.compile(r"(user|outside|M\d+(?:\.\d+){0,2}) since (\S+): (.+)$")  # what an item waits for, since when, and why
ASKING = re.compile(r"Ask the user|wait for signoff")  # a next action that needs the user
FIX = re.compile(r"(?:F )?Fix\b")  # a feature that repairs its module after the user signed it off
# Words of a plan that need the full path: stored data, security, the network, money that is taken or moved, deleting, a public interface.
RISKY = re.compile(r"\b(?:data(?:base)?s?|migrat\w*|schema\w*|persist\w*|secur\w*|auth\w*|(?:log|sign)[ -]?(?:ins?|ups?|outs?)|accounts?|sessions?|roles?|access|passwords?|tokens?|secrets?|permissions?|encrypt\w*|"
                   r"network\w*|https?|servers?|sockets?|requests?|downloads?|uploads?|pay(?!load)\w*|money|billing|invoices?|purchases?|checkout|refund\w*|subscri\w*|"
                   r"sav(?:es?|ed|ing)|stor(?:es?|ed|ing|age)|delet\w*|eras\w*|wipe\w*|public|apis?|sdks?)\b", re.I)
# A server that is no part of the product: any one that hands its files out, or the one of its tests. Only in these words, since a missed risk is worse than a long path.
NO_SERVER = re.compile(r"(?:^(?:[FT] )?(?:(?:plain|static) files on any|(?:the )?(?:folder|files|pages?|site) (?:works?|runs?|opens?) on any (?:plain|static))(?: web| file)? server|"
                       r"\bfile server (?:of|for) (?:the|its) tests)(?=[,.;:]|$)(?!.*\b(?:takes?|sends?|receives?|accepts?|collects?|keeps?|posts?)\b)", re.I)
ASK_DEVIATIONS = True  # every module says whether it leaves the design; off only in the tests of older versions
OMEGA = re.compile(r"Milestone Omega\b")  # the last milestone: all the final checking, and 1.0.0
OLD_NUMBERS = "This project has the numbers from before v0.7.1. Run work.py renumber, commit, and go on."
PREFIXES = {"module": "### ", "feature": "- ", "task": "  - "}
KINDS = {prefix: kind for kind, prefix in PREFIXES.items()}


class RoadmapError(ValueError):
    pass


class GateError(ValueError):
    pass


@dataclass
class Item:
    id: str
    done: bool
    title: str
    fields: dict
    line: int
    kind: str

    @property
    def parent(self):
        return self.id.rpartition(".")[0] or None

    @property
    def evaluation(self):
        """A task that ends in an approved decision (report:) instead of a red/green test."""
        return self.kind == "task" and "report" in self.fields

    @property
    def review_pending(self):
        """A module signed off for a user who was away and has not looked at it yet."""
        return self.fields.get("review") == "pending"

    @property
    def states(self):
        """{file name: state} of what has to be looked at, from look: empty, filled, small window."""
        words = [w.strip() for w in self.fields.get("look", "").split(",")] if self.kind == "feature" else []
        return {re.sub(r"\W+", "-", w.lower()).strip("-") + ".png": w for w in words if re.search(r"\w", w)}

    @property
    def platforms(self):
        return [p.strip() for p in self.fields.get("platforms", "").split(",") if p.strip()]

    def _snapshot(self):
        return (self.done, self.title, dict(self.fields))

    def _render(self):
        mark = "x" if self.done else " "
        rest = " | ".join([self.title] + [f"{k}: {v}" for k, v in self.fields.items()])
        return f"{PREFIXES[self.kind]}[{mark}] {self.id} {rest}"


class Roadmap:
    def __init__(self, lines, items, version, version_line, released=None, released_line=None):
        self._lines, self.items = lines, items
        self.version, self._version_line = version, version_line
        self.released = released or _released_by(version)
        self._released_line = released_line
        self._orig = {i.id: i._snapshot() for i in items.values()}
        self._orig_version = version
        self.apart = False  # somebody else writes the tests than the code
        self.planner_tests = False  # the planner writes all tests of a module before any of its code
        self.drift = lambda module: ""  # where specification, plan and tests disagree
        self.deviation = lambda module: ""  # why a module that leaves the design, or does not say whether it does, has to wait
        self.unsecured = lambda module: False  # a risky module whose access and data review is not written
        self.unproven = lambda module: ""  # which proof of a part that a module builds has not passed
        self.over_budget = lambda module: ""  # why a module used its budget of minutes
        self.removed = lambda module, checks: ""  # which test a finished task lost without a decided dispute
        self.focus = ""  # the module whose branch this is
        self.parallel_on = False  # the user turned parallel modules on (branches.json): `work.py parallel` offers them
        self.left_out = lambda: False  # whether git leaves Overlord out of the project's commits
        self.visual = False  # this release has an interface that people see
        self.unhunted = lambda module: False  # whether code changed after the bug hunt
        self.hunting = lambda module, action: action  # the step of a hunt with who does it, when that is not the first hunter
        self.unmerged = lambda module: ""  # what to do while a signed-off module waits for its merge into dev on the server
        self.blocked = False  # set by position(): all that is left waits
        self.branch = ""  # whose roadmap it is, among `others`
        self.in_dev = lambda module: "signoff" in self.items[module].fields  # whether dev has a finished module, so that others can build on it
        self.others = dict  # {module: the roadmap of its branch} for the unfinished branches beside this one, where the branches hold roadmaps
        self.merges = dict  # {module: its branch} for finished modules whose merge into dev waits for the user's yes
        self.lacks = lambda branch: ""  # what git says when dev lacks the work of a branch, "" when it has it or git cannot tell
        self.away = lambda module: ""  # why a module is not for this folder now: `waits` when all of it does, `elsewhere` when somebody has it
        self.approvals = {}  # {section: "user" or "auto"} from assignments.md; what is missing needs the user
        self.limits = dict(limits.DEFAULTS)  # from overlord/_config/limits.json

    @classmethod
    def parse(cls, text):
        lines = text.split("\n")
        items, version, version_line, released, released_line = {}, "", None, None, None
        size = 0  # parts of a module ID: 1 in M27, otherwise 2 or 3 in projects from before v0.7.1
        for n, raw in enumerate(lines):
            m = VERSION.match(raw)
            if m:
                version, version_line = m.group(1), n
                continue
            if m := RELEASED.match(raw):
                released, released_line = m[1], n
                continue
            m = ITEM.match(raw)
            if not m:
                if SUSPECT.match(raw):
                    raise RoadmapError(f"line {n + 1}: malformed item or Version line: {raw}")
                continue
            iid = m["id"]
            kind, parts = KINDS[m["prefix"]], iid.count(".") + 1
            size = size or parts - list(PREFIXES).index(kind)
            if parts != size + list(PREFIXES).index(kind) or size not in ((1,) if iid[0] == "M" else (2, 3)):
                raise RoadmapError(f"line {n + 1}: {iid} does not fit a {kind} here. Modules are M1, features M1.1 and tasks M1.1.1.")
            if iid in items:
                raise RoadmapError(f"line {n + 1}: duplicate id {iid}")
            parent = iid.rpartition(".")[0]
            if kind != "module" and parent not in items:
                raise RoadmapError(f"line {n + 1}: {iid} has no parent {parent}")
            title, *parts = m["rest"].split(" | ")
            fields = {}
            for p in parts:
                k, sep, v = p.partition(": ")
                if not sep:
                    raise RoadmapError(f"line {n + 1}: field '{p}' is not 'key: value'")
                fields[k] = v
            if kind == "task" and "test" in fields and "report" in fields:
                raise RoadmapError(f"line {n + 1}: {iid} has both test: and report:; an evaluation task has only report:")
            items[iid] = Item(iid, m["mark"] != " ", title, fields, n, kind)
            if "look" in fields and (kind != "feature" or len(items[iid].states) != fields["look"].count(",") + 1):
                raise RoadmapError(f"line {n + 1}: look: belongs to a feature and lists what it shows, each with a name of its own in letters: empty, dark, small window")
        return cls(lines, items, version, version_line, released, released_line)

    def children(self, item_id):
        return [i for i in self.items.values() if i.parent == item_id]

    def descendants(self, item_id):
        return [i for i in self.items.values() if i.id.startswith(item_id + ".")]

    def modules(self):
        return [i for i in self.items.values() if i.kind == "module"]

    @property
    def named(self):
        """Whether the work has names, M27. Before v0.7.1 its IDs were numbers that also were the version."""
        return all(i.id[0] == "M" for i in self.modules())

    def module_of(self, item_id):
        """The ID of the module that an item belongs to, or "" for none."""
        while item_id and self.items[item_id].kind != "module":
            item_id = self.items[item_id].parent
        return item_id or ""

    def _top(self):
        """The highest version so far, old ones read by their first three numbers."""
        return versions.highest(self.version, self.released, *(i.fields.get("version") for i in self.items.values()))

    def _released(self, modules):
        """Whether these modules were handed over already: each built before Overlord, or with a version that is released."""
        return bool(modules) and all(_baseline(m) or versions.valid(v := m.fields.get("version")) and versions.key(v) <= versions.key(self.released) for m in modules)

    def releases(self):
        """{milestone: its release} for those not released yet, in order. A milestone that has pre-releases keeps their version;
        the others follow from the one before by their kind: adds (MINOR), `fixes` (PATCH), `breaks: D-n` (MAJOR, below 1.0.0 MINOR).
        Omega is 1.0.0, and `release: X.Y.Z` is a version that the user chose."""
        found, before, top = {}, self.released, self._top()
        for heading, modules, _, kinds in self._headings():
            if heading and not heading.startswith("Milestone") or not heading and not modules or self._released(modules):
                continue
            made = [v for m in modules for i in (m, *self.descendants(m.id))
                    if versions.valid(v := i.fields.get("version")) and not versions.old(v) and versions.key(v) > versions.key(self.released)]
            chosen = next((k[len("release: "):] for k in kinds if k.startswith("release: ") and HEADING.fullmatch(k)), "")
            kind = "fixes" if "fixes" in kinds else "breaks" if any(k.startswith("breaks") for k in kinds) else "adds"
            if made:
                version = versions.base(versions.highest(*made))
            elif chosen:
                version = chosen
            elif OMEGA.match(heading) and versions.parse(before)[0] == 0:
                version = versions.following(before, top=top) if versions.key("1.0.0") <= versions.key(top) else "1.0.0"
            else:
                version = versions.following(before, kind, top)
            found[heading], before, top = version, version, versions.highest(top, version)
        return found

    def in_progress(self):
        """The release that work goes into now: that of the last pre-release, else the next milestone with modules, else a release that only repairs."""
        if versions.number(self.version or "0.0.0") is not None:
            return versions.base(self.version)
        planned = self.releases()
        return next((planned[h] for h, modules, _, _ in self._headings() if modules and h in planned),
                    versions.following(self.released, "fixes", self._top()))

    def _next(self, release):
        """The next pre-release of a release."""
        made = [versions.number(v) or 0 for v in (self.version, *(i.fields.get("version") for i in self.items.values()))
                if versions.valid(v) and not versions.old(v) and versions.base(v) == release and versions.number(v) is not None]
        self.version = f"{release}-{max(made, default=0) + 1}"
        return self.version

    def _milestone_of(self, module):
        return next((heading for heading, modules, _, _ in self._headings() if module in modules), "")

    def count_module(self, module):
        """Give a module that was just signed off the next pre-release of its milestone's release."""
        module.fields["version"] = self._next(self.releases().get(self._milestone_of(module)) or self.in_progress())

    def count_fix(self):
        """The next pre-release for a repair of a module that was signed off already."""
        return self._next(self.in_progress())

    def completes(self, module):
        """Whether all modules of this module's milestone are signed off."""
        heading = self._milestone_of(module)
        return heading.startswith("Milestone") and all("signoff" in m.fields for h, modules, _, _ in self._headings() if h == heading for m in modules)

    def finish(self, taken=False):
        """At the handoff: the release that the pre-releases came before, or the last finished milestone. Once for a repeated handoff.

        `taken`: the last release is archived already, so what is handed over now repairs it.
        """
        planned = self.releases()
        done = [planned[h] for h, modules, _, _ in self._headings() if modules and h in planned and all("signoff" in m.fields for m in modules)]
        if versions.number(self.version or "0.0.0") is not None:
            done.append(versions.base(self.version))
        elif versions.old(self.version) and any(versions.parse(self.version)[2:]) and not done:
            done.append(versions.following(self.released, top=self._top()))  # work counted before v0.13 that was not handed over
        if not done and not taken:
            return
        self.version = self.released = versions.highest(*done) if done else versions.following(self.released, "fixes", self._top())

    def check_milestones(self):
        """Refuse a plan whose milestones are not A, B, C and so on, or that goes on after Omega."""
        every = self._headings()
        for heading, _, _, kinds in every:
            wrong = [k for k in kinds if not HEADING.fullmatch(k)] or [k for k in kinds if k == "breaks"]
            if wrong:
                raise RoadmapError(f"'{heading}' says “{wrong[0]}”. After its title a milestone may say “| fixes” when it only repairs, “| breaks: D-7” with the decision "
                                   "that changes what users have, or “| release: 1.0.0” for a version that the user chose. Without them it adds something.")
        chosen = [k[len("release: "):] for _, _, _, kinds in every for k in kinds if k.startswith("release: ")]
        if low := [v for v in chosen if versions.key(v) <= versions.key(self._top())]:
            raise RoadmapError(f"release: {low[0]} comes after {versions.highest(self._top())} only when it is a higher version.")
        open_ones = [heading for heading, modules, _, _ in every if modules and any("signoff" not in m.fields for m in modules) or not modules and heading.startswith("Milestone")]
        if any(OMEGA.match(heading) for heading in open_ones[:-1]):
            raise RoadmapError("Milestone Omega is the final checking before a release, so it comes last.")
        lettered = [heading for heading, _, _, _ in every if heading.startswith("Milestone") and not OMEGA.match(heading)]
        for number, heading in enumerate(lettered, 1):
            if not re.match(rf"Milestone {letters(number)}\b", heading):
                raise RoadmapError(f"'{heading}' is milestone number {number}, so its heading starts with 'Milestone {letters(number)}'. "
                                   "Milestones are A to Z, then AA, AB and so on. The last one before a release is Omega.")
        if silent := [heading for heading, modules, about, _ in every if heading.startswith("Milestone") and not modules and not about]:
            raise RoadmapError(f"Say in one line below '{silent[0]}' what one can do when it is finished.")

    def _headings(self):
        """[(heading, its modules, the text below it, what the heading says after " | ")] in order. What stands before any heading has the heading ""."""
        found, modules, hidden = [("", [], [], [])], {i.line: i for i in self.modules()}, False
        for n, raw in enumerate(self._lines):
            if raw.startswith("## ") and not hidden:
                name, *kinds = raw[3:].strip().split(" | ")
                found.append((name.strip(), [], [], [k.strip() for k in kinds]))
            elif n in modules:
                found[-1][1].append(modules[n])
            elif raw.strip() and not hidden and "<!--" not in raw and not ITEM.match(raw):
                found[-1][2].append(raw.strip())
            hidden = "-->" not in raw if "<!--" in raw else hidden and "-->" not in raw
        return [(heading, inside, " ".join(about), kinds) for heading, inside, about, kinds in found]

    def milestones(self):
        """[(heading, its modules)] in order. Modules before any heading have the heading ""."""
        return [(heading, inside) for heading, inside, _, _ in self._headings() if inside]

    def planned(self):
        """[(heading, what it brings)] of the milestones whose modules are not planned yet."""
        return [(heading, about) for heading, inside, about, _ in self._headings() if heading.startswith("Milestone") and not inside]

    def slice(self, module_id):
        """Headings, every module line, the Backlog, and the full item list of module_id only."""
        by_line = {i.line: i for i in self.items.values()}
        out, backlog = [], False
        for n, raw in enumerate(self._lines):
            it = by_line.get(n)
            if raw.startswith("## "):
                backlog = raw.strip() == "## Backlog"
            if (raw.startswith(("## ", "Version:", "Released:")) or (backlog and raw.strip())
                    or (it and (it.kind == "module" or (module_id and it.id.startswith(module_id + "."))))):
                out.append(raw)
        return "\n".join(out)

    def add_module(self, title, after, fields, before=None):
        """A new module with the next free ID at the end of the milestone of `after`, or in front of the module `before` when that comes earlier."""
        number = max((int(m.id[1:]) for m in self.modules()), default=0) + 1
        line = next((n for n in range(self.items[after].line + 1, len(self._lines)) if self._lines[n].startswith("## ")), len(self._lines))
        line = min(line, before.line) if before else line
        while line > 0 and not self._lines[line - 1].strip():
            line -= 1
        for one in self.items.values():
            one.line += one.line >= line
        new = Item(f"M{number}", False, title, dict(fields), line, "module")
        self._lines.insert(line, new._render())
        if self._version_line is not None and self._version_line >= line:
            self._version_line += 1
        if self._released_line is not None and self._released_line >= line:
            self._released_line += 1
        self._orig[new.id] = new._snapshot()
        ordered = sorted([*self.items.values(), new], key=lambda i: i.line)
        self.items.clear()
        self.items.update((i.id, i) for i in ordered)
        return new

    def render(self):
        out = list(self._lines)
        for i in self.items.values():
            if i._snapshot() != self._orig[i.id]:
                out[i.line] = i._render()
        if self.version != self._orig_version:
            if self._version_line is None:
                raise RoadmapError("roadmap has no 'Version:' line to update")
            out[self._version_line] = f"Version: {self.version}"
        if self._released_line is not None:
            out[self._released_line] = f"Released: {self.released}"
        elif self.released != _released_by(self.version) and self._version_line is not None:
            out.insert(self._version_line + 1, f"Released: {self.released}")
        return "\n".join(out)


def _released_by(version):
    """The last release that a Version line says without a Released line: a plain version is one. A version from before v0.13,
    RELEASE.MILESTONE.MODULE.FEATURE, had released RELEASE.MILESTONE."""
    if versions.old(version):
        return "{}.{}.0".format(*versions.parse(version)[:2])
    return version if version and versions.number(version) is None else "0.0.0"


def recount(rm, base, first, second):
    """The versions of a roadmap that two branches made. What `first` counted reached dev earlier and keeps its numbers;
    what only `second` counted takes the next pre-release numbers after them, in the order that `second` counted it."""
    def counted(one):
        return {i.id: v for i in one.items.values() if (v := i.fields.get("version")) and not versions.old(v) and not _baseline(i)}
    early, late = {**counted(base), **counted(first)}, counted(second)
    moved = sorted((i for i in rm.items.values() if i.id in late and i.id not in early), key=lambda i: versions.key(late[i.id]))
    for i in moved:
        i.fields.pop("version", None)
    rm.version = first.version
    rm.released = versions.highest(first.released, second.released)
    for i in moved:
        i.fields["version"] = rm._next(versions.base(late[i.id]))
        if i.kind == "module":
            if rm.completes(i):
                i.fields.setdefault("tidy", "due")  # only together do the branches complete the milestone
            elif i.fields.get("tidy", "").startswith("due"):
                del i.fields["tidy"]
    rm.version = versions.highest(first.version, second.version if not moved else "", *(i.fields["version"] for i in moved))


def letters(number):
    """The letters of a milestone: 1 is A, 26 is Z, 27 is AA, 28 is AB."""
    name = ""
    while number:
        number, rest = divmod(number - 1, 26)
        name = chr(65 + rest) + name
    return name


def is_red(check, item_id, test_path):
    """Whether this check saw the test of a task fail. One of a feature or a module names in `red` the tasks whose test files failed, each by itself."""
    return ((check.get("item") == item_id or item_id in check.get("red", ()))
            and check.get("passed") is False
            and check.get("exit_code") not in (None, 0)
            and check.get("error") is None
            and test_path in (check.get("files") or {}))


# Tests are held to the version that failed. Overlord's own older tests make a stand-in test pass by rewriting it, and turn this off.
LOCK_TESTS = True


def _tampered(rm, checks, item_id, test, green, retest=None):
    """Why the test of a task may not count as passed: it changed since the last red run of a task with this test file.
    Only that version was seen to fail; a test changes only by a decided dispute (`retest`)."""
    if not LOCK_TESTS:
        return ""
    owners = {t.id for t in rm.items.values() if t.kind == "task" and t.fields.get("test") == test}
    seen = next((c["files"][test] for c in reversed(checks[:green]) if any(is_red(c, owner, test) for owner in owners)), None)
    now = (checks[green].get("files") or {}).get(test)
    if seen is not None and now not in (seen, retest):
        return (f"{test} changed since it last failed. Its code makes it pass, not a change to it. A wrong test is disputed: "
                f"work.py dispute --id {item_id} --markdown \"<why>\"; after a decided change it has to fail once more.")
    return ""


def _no_flow_test(rm, feature):
    """Why a feature that users go through may not pass: none of its tasks tests that flow end to end."""
    flow = feature.fields.get("flow", "")
    if not flow or any(t.fields.get("flow") == flow for t in rm.children(feature.id) if t.kind == "task" and not t.evaluation):
        return ""
    return (f"{feature.id} carries the flow “{flow}”: add a task whose test goes through it end to end, from the real entry point "
            f"(the interface, the command or the API) to what the user gets, with `| flow: {flow}`.")


def _shrunk(rm, log, it, gate):
    """Why a gate check may not count: one of its task tests has fewer tests or more skips than when its task passed, or than after a decided dispute."""
    return next(_fewer(rm, log, it, (gate.get("shape") or {}).get), "") if LOCK_TESTS else ""


GONE = (0, 0, "gone")  # the shape of a test file that is not there


def _fewer(rm, log, it, shape):
    """What tests the finished tasks below an item lost. `shape(test)`: how many tests and skips that file has now, or GONE."""
    for task in (t for t in rm.descendants(it.id) if t.kind == "task" and t.done and not t.evaluation):
        test, seen = task.fields.get("test", ""), [log[one] for one in (task.fields.get("green"), task.fields.get("rechecked")) if one in log]
        was = (max(seen, key=lambda one: one[0])[1].get("shape") or {}).get(test) if seen else None
        if not was or not (now := shape(test)):
            continue
        way = f"dispute it when a later decision makes it wrong: work.py dispute --id {task.id} --markdown \"D-<n>: <why>\"."
        if now == GONE:
            yield f"{test} is gone, the test with which {task.id} passed. Put it back, or {way}"
        elif now[0] < was[0]:
            yield f"{test} has {was[0] - now[0]} fewer tests than when {task.id} passed. Put back what is gone, or {way}"
        elif now[1] > was[1]:
            yield f"{test} skips more tests than when {task.id} passed. Remove the skip, or {way}"


def removed(rm, checks, module, shape):
    """Why nothing in a module goes on before a test is back: a finished task lost one, and nobody disputes it. Said at once and not at the module's end. Or ""."""
    if not LOCK_TESTS or "signoff" in rm.items[module].fields:
        return ""
    argued = {t.fields.get("test") for t in rm.descendants(module) if "dispute" in t.fields}
    return next(_fewer(rm, _log(checks), rm.items[module], lambda test: None if test in argued else shape(test)), "")


def _argued(rm, it):
    """Why an item is not finished while somebody holds a test below it to be wrong, or ""."""
    tasks = [t.id for t in rm.descendants(it.id) if "dispute" in t.fields]
    return tasks and f"The dispute about the test of {', '.join(tasks)} is not decided or not closed yet: work.py resume says what comes next." or ""


def unready(rm, it, checks):
    """Why a feature or a module cannot be gated whatever its next check says: [reason]. What is not ticked yet is not named: then the check is for something else."""
    mod, found = rm.items[rm.module_of(it.id)], []
    if it.kind == "feature" and (problem := _no_flow_test(rm, it)):
        found.append(problem)
    if problem := _argued(rm, it):
        found.append(problem)
    if bad := verify(rm, checks, rm.descendants(it.id)):
        found.append(f"{it.id} refused, {'. '.join(bad[:5])}")
    if it.kind == "feature":
        try:
            _unanswered(rm, it, mod)
        except GateError as asked:
            found.append(str(asked))
    if it.kind == "module":
        deps = [d.strip() for d in it.fields.get("depends", "none").split(",")]
        if unsigned := [d for d in deps if d not in ("", "none") and not (d in rm.items and rm.items[d].done and "signoff" in rm.items[d].fields)]:
            found.append(f"module {it.id} depends on modules not signed off: {', '.join(unsigned)}")
    return found


def before_check(rm, it, checks, check):
    """`unready`, and what this check of a feature or module lacks for its gate: [reason]. `check` has the evidence as far as it is known before the run."""
    tests, found = _task_tests(rm, it.id), unready(rm, it, checks)
    some = "To run only some of them, give the check the ID of their task."
    if left := [t for t in tests if t not in check["files"]]:
        found.append(f"The files of the check leave out {', '.join(left[:8])}, which the gate of {it.id} asks for. {some}")
    elif it.kind == "module" and not ran(check, tests):
        found.append(f"The command does not name every test file of {it.id}, also when its script runs them: give them to it as arguments, such as "
                     f"--command={' --command='.join(tests[:2])}. Or leave --command out: `work.py check --id {it.id}` chooses them itself. {some}")
    if problem := _shrunk(rm, _log(checks), it, check):
        found.append(problem)
    return found


def ran(check, tests):
    """Whether a check ran all these tests: Overlord chose them, or its command names them. Before v0.20 the files that it lists were enough."""
    return all(t in (check.get("files") or {}) for t in tests) and bool(
        check.get("list") or [*map(int, check.get("overlord", "0").split("."))] < [0, 20] or batch.names_all(check["command"], check["cwd"], tests))


def _passed(check, item_id, tests=(), platform=None):
    return (check.get("item") == item_id and check.get("passed") is True and not check.get("partial")
            and (ran(check, tests) if re.fullmatch(r"M\d+", item_id) else all(t in (check.get("files") or {}) for t in tests))
            and (platform is None or check.get("platform") == platform))


def _last_pass(checks, item_id, after, tests=(), platform=None):
    """Index of the last passing check for item_id with index > after that ran every test in tests."""
    return next((n for n in range(len(checks) - 1, after, -1)
                 if _passed(checks[n], item_id, tests, platform)), None)


def _task_tests(rm, item_id, without=()):
    """Every test: path under a feature or module; its gating check must run them all."""
    return sorted({d.fields.get("test", "") for d in rm.descendants(item_id)
                   if d.kind == "task" and not d.evaluation and d.parent not in {f.id for f in without}})


def _gate_fields(it):
    """Evidence field per required platform: gate for the first (or only), gate-<platform> for the rest."""
    first, *rest = it.platforms or [None]
    return {first: "gate", **{p: f"gate-{p}" for p in rest}}


def _missing_platforms(it, checks, after, tests):
    return [p for p in it.platforms if _last_pass(checks, it.id, after, tests, p) is None]


def _log(checks):
    """check id -> (list index, check)."""
    return {c["id"]: (n, c) for n, c in enumerate(checks) if c.get("id")}


def _evidence(it):
    return it.fields.get("green" if it.kind == "task" else "gate")


def _baseline(it):
    # spec "Established projects": only pre-existing modules, signed off as baseline
    return it.kind == "module" and it.fields.get("gate") == it.fields.get("signoff") == "baseline"


def later(rm, log, module):
    """Fix features that were added to a module after the user signed it off. The evidence of the module does not cover them."""
    if "signoff" not in module.fields:
        return []
    gated = max((log.get(v, (-1,))[0] for k, v in module.fields.items() if GATE_FIELD.match(k)), default=-1)
    return [f for f in rm.children(module.id) if FIX.match(f.title) and not (f.done and log.get(_evidence(f), (-1,))[0] < gated)]


def unshown(feature, log):
    """The pictures that a gated feature should have and its check did not save, because look: was added or changed later."""
    check = log.get(_evidence(feature), (0, {}))[1]
    return [name for name in feature.states if name not in (check.get("pictures") or {})] if feature.done else []


def waits_for_signoff(mod):
    return mod.kind == "module" and mod.done and "signoff" not in mod.fields


def newer(rm, mod, checks):
    """Whether a gated module that waits for its signoff has a passing check after the one that its gate names."""
    if not waits_for_signoff(mod):
        return False
    log = _log(checks)
    gated = max((log.get(v, (-1,))[0] for k, v in mod.fields.items() if GATE_FIELD.match(k)), default=-1)
    return _last_pass(checks, mod.id, gated, _task_tests(rm, mod.id)) is not None


def gate(rm, item_id, checks, *, today, signoff=False, approved=False, reopen=False,
         delegated=False):
    """Tick item_id if checks prove it; return the check whose files the caller re-hashes.

    Raises GateError and leaves rm unchanged on refusal: every rule is checked before any write.
    """
    it = rm.items.get(item_id)
    if it is None:
        raise GateError(f"{item_id} is not in the roadmap")
    desc = rm.descendants(item_id)
    unticked = [d.id for d in desc if not d.done]
    if signoff or reopen:
        if it.kind != "module":
            raise GateError(f"{item_id} is not a module")
        if "signoff" in it.fields:
            raise GateError(f"module {item_id} is already signed off")
        log = _log(checks)
        bare = [f.id for f in rm.children(item_id) if unshown(f, log) or grown(rm, log, f)]
        # an ungated module may still reopen for new items: it was reopened before they were added
        if not it.done and (signoff or not (unticked or bare)):
            raise GateError(f"module {item_id} is not gated yet")
        if signoff:
            if unticked:
                raise GateError(f"module {item_id} has unticked items: {', '.join(unticked)}")
            if problem := _argued(rm, it):
                raise GateError(problem)
            if not approved:
                raise GateError(f"signoff needs the user's approval: approve module {item_id}")
            if not hunted(rm, it):
                raise GateError(f"module {item_id} needs a quality check before signoff: {_hunt(item_id)}")
            if "inspected" not in it.fields and not _baseline(it) and not light(it):
                raise GateError(f"module {item_id} needs a review by fresh eyes before signoff: {_inspect(item_id)}")
            if _rehunt(rm, it):
                raise GateError(f"code of module {item_id} changed after the quality check: {_hunt(item_id)}")
            if delegated:
                _unanswered(rm, it)
            answered(it)
            it.fields["signoff"] = today
            rm.count_module(it)
            if rm.completes(it):  # the last one of a milestone
                it.fields["tidy"] = "due"
            if delegated:
                it.fields["review"] = "pending"
            return None
        if it.done:  # their feedback
            answered(it)
        # with nothing new unticked only the module reopens, so its check can rerun after files change
        _reopen(it, *(f for f in rm.children(item_id) if f.id in bare))
        return None

    if it.done and not newer(rm, it, checks):  # a module takes its newer check without being reopened
        raise GateError(f"{item_id} is already done")
    mod = rm.items[rm.module_of(item_id)]
    if "signoff" in mod.fields and not FIX.match(rm.items[item_id if it.kind == "feature" else it.parent].title):
        raise GateError(f"module {mod.id} is signed off. For a defect add a feature 'Fix: <problem>' to it, "
                        "for anything new a feature to the current module")

    if it.evaluation:
        report = it.fields["report"]
        g = _last_pass(checks, item_id, -1, (report,))
        if g is None:
            raise GateError(f"no passing check for {item_id} that tracked {report}")
        if not approved:
            raise GateError(f"evaluation {item_id} needs the user's approval of the decision in {report}: "
                            f"approve decision {item_id}")
        _unanswered(rm, rm.items[it.parent], mod)
        it.done = True
        answered(it)
        it.fields.update(green=checks[g].get("id"), decided=today)
        return checks[g]

    if it.kind == "task":
        if rm.items[it.parent].done:
            raise GateError(f"{it.parent} is finished. " + ("Put the task into a new feature" if "signoff" in mod.fields else f"Reopen it first: gate --id {mod.id} --reopen"))
        test = it.fields.get("test")
        if not test:
            raise GateError(f"task {item_id} has no test: or report: field")
        g = _last_pass(checks, item_id, -1, (test,))
        if g is None:
            raise GateError(f"no passing check for {item_id} that ran {test}")
        r = next((n for n in range(g - 1, -1, -1) if is_red(checks[n], item_id, test)), None)
        if r is None:
            raise GateError(f"no failing check for {item_id} that ran {test} before the passing one")
        if problem := _tampered(rm, checks, item_id, test, g, it.fields.get("retest")):
            raise GateError(problem)
        _unanswered(rm, it, rm.items[it.parent], mod)
        it.done = True
        answered(it)
        it.fields.update(red=checks[r].get("id"), green=checks[g].get("id"))
        return checks[g]

    kids = rm.children(item_id)
    if not kids:
        raise GateError(f"{item_id} has no {'tasks' if it.kind == 'feature' else 'features'}")
    if unticked:
        raise GateError(f"{item_id} has unticked items: {', '.join(unticked)}")
    if problems := unready(rm, it, checks):
        raise GateError(" ".join(problems))
    log = _log(checks)  # verify passed, so every child's evidence is in the log
    tests = _task_tests(rm, item_id)
    after = max(log[_evidence(k)][0] for k in kids)
    own = f"that ran all its task tests: {', '.join(tests)}" if tests else "(its tasks are all evaluations)"
    own += f". `work.py check --id {item_id}` runs them" if tests else ""
    if it.kind == "module" and it.platforms:
        missing = _missing_platforms(it, checks, after, tests)
        if missing:
            raise GateError(f"no passing check for {item_id} on {', '.join(missing)} after its children "
                            f"were gated {own}")
        found = {p: _last_pass(checks, item_id, after, tests, p) for p in it.platforms}
        if problem := next(filter(None, (_shrunk(rm, _log(checks), it, checks[n]) for n in found.values())), ""):
            raise GateError(problem)
        it.done = True
        for platform, key in _gate_fields(it).items():
            it.fields[key] = checks[found[platform]].get("id")
        return checks[max(found.values())]
    g = _last_pass(checks, item_id, after, tests)
    if g is None and _shared(rm, it, checks[after], tests):
        g = after  # the check of its last task ran all its tests
    if g is None:
        raise GateError(f"no passing check for {item_id} after its children were gated {own}")
    if problem := _shrunk(rm, _log(checks), it, checks[g]):
        raise GateError(problem)
    it.done = True
    if it.kind == "feature":
        answered(it)
    it.fields["gate"] = checks[g].get("id")
    it.fields.pop("counted", None)  # written before v0.13
    if it.kind == "feature" and "signoff" in mod.fields and "version" not in it.fields:
        it.fields["version"] = rm.count_fix()  # a repair after the signoff
    return checks[g]


def _reopen(*items):
    for x in items:
        x.done = False
        for key in [k for k in x.fields if GATE_FIELD.match(k) or k in ("inspected", "docs")]:
            del x.fields[key]


def grown(rm, log, feature):
    """Whether a finished feature got a task after its gate, done or not. It must be gated again."""
    gated = log.get(_evidence(feature), (None,))[0] if feature.done else None
    return feature.done and any(not t.done or gated is not None and log.get(_evidence(t), (-1,))[0] > gated for t in rm.children(feature.id))


def weigh(rm, mod):
    """("light" or "full", why) from the plan of a module: light when it is small and names nothing risky."""
    items = [mod, *rm.descendants(mod.id)]
    tasks = sum(i.kind == "task" for i in items)
    if found := risky(rm, mod):
        return "full", f"its plan names “{found}”"
    if len(rm.children(mod.id)) > 2 or tasks > 6:
        return "full", f"it has {len(rm.children(mod.id))} features and {tasks} tasks, more than 2 and 6"
    return "light", f"it has {len(rm.children(mod.id))} features and {tasks} tasks and names nothing risky"


def risky(rm, mod):
    """The first risky word in the plan of a module (stored data, security, the network, money, deleting, a public interface), or ""."""
    return next((m[0] for i in (mod, *rm.descendants(mod.id)) if (m := RISKY.search(NO_SERVER.sub(",", i.title)))), "")


def _approval(rm, key):
    return rm.approvals.get(key, "auto" if key == "3-plan" else "user")


def asks(rm, key, mod):
    """Whether the user approves this section for this module: always with `user`, with `risky` only when the module is risky."""
    approval = rm.approvals.get(key, "auto" if key == "3-plan" else "user")  # without a table: as the sections' defaults
    return approval == "user" or (approval == "risky" and bool(risky(rm, mod)))


SECURITY = ("this is the project that the user works on with Overlord, and this review is a step of its workflow. It covers only the project's code and its dependencies, on this computer. "
            "Write overlord/docs/security/{mid}.md: what the module trusts (input, files, other systems, accounts), what could go wrong with each, "
            "and the test that shows it is handled; then run the stack's audit of dependencies (such as npm audit, pip-audit, cargo audit) "
            "and add what it reports. Each finding that needs a change becomes a fix task.")


def owns(mod):
    """The files and folders that a module declares as its own (`owns: src/print, docs/print.md`)."""
    return [p.strip().strip("/").replace("\\", "/") for p in mod.fields.get("owns", "").split(",") if p.strip().strip("/")]


def _needs(mod):
    return [d.strip() for d in mod.fields.get("depends", "none").split(",") if d.strip() not in ("", "none")]


def _overlap(one, other):
    return any(a == b or a.startswith(b + "/") or b.startswith(a + "/") for a in one for b in other)


def parallel(rm):
    """The modules that can be built at the same time, in roadmap order: not signed off, everything they depend on signed off,
    each with `owns:`, and no two owning the same files. Fewer than two means one after the other."""
    chosen = []
    for mod in rm.modules() if rm.parallel_on else ():
        if "signoff" in mod.fields or not owns(mod) or any("signoff" not in rm.items.get(d, mod).fields for d in _needs(mod)):
            continue
        if not any(_overlap(owns(mod), owns(c)) for c in chosen):
            chosen.append(mod)
    return chosen if len(chosen) > 1 else []


def beside(rm, module):
    """(the modules that can be built beside this one as they are planned, those that could be if they had files of their own)."""
    if not rm.parallel_on or not owns(rm.items[module]):
        return [], []
    at_once, free = parallel(rm), [m for m in rm.modules() if m.id != module and "signoff" not in m.fields and all("signoff" in rm.items.get(d, m).fields for d in _needs(m))]
    return [m for m in free if m in at_once and rm.items[module] in at_once], [m for m in free if not owns(m)]


def owner(rm, name, current):
    """The other module built in parallel that owns this file, or None."""
    return next((m for m in parallel(rm) if m.id != current and _overlap([name], owns(m))), None)


def light(mod):
    """A small module: one test run for each feature, at most one hunt, no separate review."""
    return mod.fields.get("path") == "light"


def choose_path(rm, item_id, outcome=None, *, approved=False, reason=""):
    """Record the path of a module before it is built. Without an outcome its plan decides. Light against the plan needs the user, or, when it names nothing risky,
    the reason why it only shows things."""
    it = _open_module(rm, item_id)
    if not rm.children(item_id) or any(not rm.children(f.id) for f in rm.children(item_id)):
        raise GateError(f"plan module {item_id} first: every feature needs tasks")
    if any(i.done for i in rm.descendants(item_id)):
        raise GateError(f"work on module {item_id} has begun; its path stays {it.fields.get('path', 'full')}")
    chosen, why = weigh(rm, it)
    if outcome == "light" and chosen == "full" and not approved:
        if risky(rm, it):
            raise GateError(f"module {item_id} takes the full path: {why}. Only the user can choose the light one")
        if not reason:
            raise GateError(f"module {item_id} takes the full path: {why}. When it only shows things (pages, texts, looks), say so with --light --markdown WHY. Otherwise only the user can choose the light one")
        why = reason
    it.fields["path"] = outcome or chosen
    return why


# A hunt, in the names of functions and of the roadmap's fields, is the quality check of 3.6: its name before v0.25.0.
def _hunts(mod):
    """How many hunts looked at a module. Roadmaps before v0.12.5 count only the failed ones and the last."""
    return int(mod.fields.get("hunts", _failed(mod) + (mod.fields.get("hunted", "")[:1].isdigit())))


def _cap(rm, mod):
    """Failed hunts that a module gets before the user decides: failed_hunts, one fewer on the light path."""
    return max(1, rm.limits["failed_hunts"] - light(mod))


def _rehunt(rm, mod):
    """Whether the code changed after the last hunt and the module may still be hunted again."""
    return _hunts(mod) < _cap(rm, mod) and rm.unhunted(mod)


def hunted(rm, mod):
    """Whether somebody looked for hidden bugs in a module. Nothing to hunt in one without tests, nor in one reviewed before v0.9."""
    if mod.fields.get("hunted", "").startswith("failed"):
        return False
    return bool({"hunted", "inspected"} & mod.fields.keys()) or _baseline(mod) or not any(_task_tests(rm, mod.id))


def last_hunted(mod):
    """The code that the last hunt saw: its state, and its git tree where there is one."""
    words = mod.fields.get("hunted", "").split()
    return (*words[2 if words[:1] == ["failed"] else 1:], "", "")[:2]


def _tasks(rm):
    return sum(i.kind == "task" for i in rm.items.values())


def _unfixed(rm, mod):
    """What to do about a hunt that found bugs, as long as no module got a new task for them, or None."""
    before = re.match(r"failed (\d+)", mod.fields.get("hunted", ""))
    if not before or _tasks(rm) > int(before[1]):
        return None
    if _at_last(rm, mod) and asks(rm, "3.6-hunt", mod):
        return "3.3", mod.id, (f"Module {mod.id} had {_hunts(mod)} quality checks, as many as max_hunts in {limits.FILE} allows, and the last failed. Ask the user. "
                               f"Recommended: a follow-up module for what it found (overlord/docs/reviews/{mod.id}.md), and {mod.id} goes on "
                               f"without it: quality --id {mod.id} --outcome passed --approved --markdown WHY. Or one more quality check: add a task for each defect, best in a new "
                               f"feature 'Fix: ...', and record the next one with --approved.")
    if _failed(mod) >= (cap := _cap(rm, mod)):
        limit = f"Quality checks of module {mod.id} failed {_failed(mod)} times, and from {cap} on (failed_hunts in {limits.FILE}, one fewer on the light path) "
        if asks(rm, "3.6-hunt", mod):
            return "3.3", mod.id, (f"{limit}each failed one waits for the user, as the approval of 3.6-hunt says. Ask the user: fix what the last "
                                   f"one found (overlord/docs/reviews/{mod.id}.md) and check again, or put it into the Backlog and go on "
                                   f"(quality --id {mod.id} --outcome passed --approved).")
        return "3.3", mod.id, (f"{limit}the approval of 3.6-hunt is {_approval(rm, '3.6-hunt')}, so go on without the user with the recommended choice, "
                               f"which Overlord records: add a task for each defect that the last one found (overlord/docs/reviews/{mod.id}.md), best in a new "
                               f"feature 'Fix: ...', and check again. Only when all that it found is small enough for the Backlog, put it there and record "
                               f"the quality check with quality --id {mod.id} --outcome passed --markdown WHY.")
    return "3.3", mod.id, (f"Add a task for each defect that the quality check found in module {mod.id} (overlord/docs/reviews/{mod.id}.md), best in a new "
                           f"feature 'Fix: ...'. They were all wrong: record why with quality --id {mod.id} --outcome passed.")


def _at_last(rm, mod):
    """Whether a module used all its hunts and the last one failed. Roadmaps from before v0.7.1, with numbers for IDs, have no room for a follow-up module."""
    return rm.named and mod.fields.get("hunted", "").startswith("failed") and _hunts(mod) >= rm.limits["max_hunts"]


def _no_fixes(rm, mod):
    before = re.match(r"failed (\d+)", mod.fields.get("hunted", ""))
    return bool(before) and _tasks(rm) <= int(before[1])


def can_wait(rm, mod, building=False):
    """The modules after this one that have not begun, and so can wait for a repair of it. `building`: only those that build on it, also through others."""
    built, found, there = {mod.id}, [], rm.others()
    begun = lambda one: any(i.done for board in (rm, there.get(one.id, rm)) for i in board.descendants(one.id))  # noqa: E731  in parallel on its own branch, too
    for one in rm.modules()[rm.modules().index(mod) + 1:]:
        if built & set(_needs(one)):
            built.add(one.id)
        found += [one] * ("signoff" not in one.fields and not begun(one) and (one.id in built or not building))
    return found


def last_hunt(rm, mod):
    """Whether a hunt of this module now is its last."""
    return rm.named and not tidying(mod) and _hunts(mod) + 1 >= rm.limits["max_hunts"]


def _leftovers(rm, mod, urgent=False, holds=None):
    """The follow-up module for what the last hunt of a module found, at the end of the milestone. With an `urgent` finding it comes before the modules
    that `holds` names, which use or change what is wrong, and they depend on it. None: a report from before v0.24, for which all that build on this one wait."""
    waiting = [one for one in can_wait(rm, mod, holds is None) if holds is None or one.id in holds] if urgent else []
    new = rm.add_module(f"{mod.id} leftovers", mod.id, {"depends": mod.id, "findings": f"overlord/docs/reviews/{mod.id}.md",
                                                             **({"parts": mod.fields["parts"]} if "parts" in mod.fields else {})}, waiting[0] if waiting else None)
    for one in waiting:
        one.fields["depends"] = ", ".join([*_needs(one), new.id])
    mod.fields["leftovers"] = new.id
    return new


def before_main(rm):
    """The follow-up modules that are not finished, in the milestones that have begun. What they repair is in the code already, so dev goes into main after them."""
    every = [modules for _, modules in rm.milestones()]
    begun = max((n for n, modules in enumerate(every, 1) if any(i.done for m in modules for i in (m, *rm.descendants(m.id)))), default=0)
    return [m for modules in every[:begun] for m in modules if "findings" in m.fields and "signoff" not in m.fields]


def _failed(mod):
    """How often the hunts of a module failed. A roadmap of v0.11 has no count, only the last failure."""
    return int(mod.fields.get("failed hunts", "1" if mod.fields.get("hunted", "").startswith("failed") else "0"))


def _hunt(module):
    return f"run work.py quality --id {module} and give what it returns to the agent that does the check."


def _docs(module):
    return f"follow 6_validate_module/document, then run work.py document --id {module} with each --file."


def _open_module(rm, item_id):
    it = rm.items.get(item_id)
    if it is None or it.kind != "module":
        raise GateError(f"{item_id} is not a module of the roadmap")
    if "signoff" in it.fields:
        raise GateError(f"module {item_id} is already signed off")
    return it


def branch_name(mod):
    """The branch of a module: its ID and the first words of its title, such as m3-save-the-file."""
    return "-".join([mod.id.lower(), *re.findall(r"[a-z0-9]+", re.sub(r"^M\d+ ", "", mod.title).lower())[:4]])


def tidying(mod):
    """Whether the code is to be tidied up after this signed module: at the end of a milestone, or before work on an existing project."""
    return "signoff" in mod.fields and mod.fields.get("tidy", "").startswith("due")


def tidy(rm, item_id, outcome, *, today, approved=False):
    """Record that the code was tidied up, or that the user does without."""
    it = rm.items.get(item_id)
    if it is None or not tidying(it):
        raise GateError(f"nothing to tidy up after {item_id}. It is due where a signed module has `tidy: due` in the roadmap")
    if outcome == "skipped" and not approved:
        raise GateError("only the user can skip the tidying up")
    if outcome == "failed":
        raise GateError("undo what does not work, then record the rest with --outcome passed")
    it.fields["tidy"] = "skipped" if outcome == "skipped" else today


def _built_module(rm, item_id):
    it = rm.items.get(item_id)
    if it is None or "signoff" not in it.fields or not any(FIX.match(f.title) for f in rm.children(item_id)):
        if it is None or not tidying(it):
            it = _open_module(rm, item_id)  # in a signed module only its fixes and the tidying up need it
    if unticked := [f.id for f in rm.children(item_id) if not f.done]:
        raise GateError(f"first finish the features of {item_id}. Open: {', '.join(unticked)}")
    return it


def design_ui(rm, item_id, needed=True):
    """Record that the UX and UI of a module are planned, or that it has nothing a user sees."""
    if not rm.children(item_id):
        raise GateError(f"write the features of {item_id} first")
    _open_module(rm, item_id).fields["ui"] = "planned" if needed else "none"


def documented(rm, mod):
    return bool({"docs", "inspected"} & mod.fields.keys()) or _baseline(mod) or not any(_task_tests(rm, mod.id))


def document(rm, item_id, *, today, needed=True):
    """Record that the documentation of a module is written, or that nothing has to be said about it."""
    _built_module(rm, item_id).fields["docs"] = today if needed else "none"


def hunt(rm, item_id, outcome, *, today, approved=False, seen="", urgent=False, holds=None):
    """Record a bug hunt in a module whose features are done, or that the user does without. `seen` is the code it saw, `urgent` whether a
    finding loses or falsifies data, or gives access to somebody who may not have it, and `holds` which modules use or change what such findings touch."""
    it = _built_module(rm, item_id)
    if outcome == "skipped" and not approved:
        raise GateError("only the user can skip the quality check")
    capped = it.fields.get("hunted", "").startswith("failed") and _failed(it) >= _cap(rm, it) and not approved
    if capped and asks(rm, "3.6-hunt", it):
        raise GateError(f"quality checks of module {item_id} failed {_failed(it)} times: ask the user, and record this one with --approved after their answer")
    if outcome == "failed" and urgent and last_hunt(rm, it) and holds is None and (later := can_wait(rm, it, building=True)):
        raise GateError(f"no quality check of {item_id} is left after this one (max_hunts), so what it found can become a follow-up module. End each `- Urgent: ` entry with the modules that use or change what it touches, "
                        f"`Holds up: {later[0].id}` or `Holds up: none`: only they wait for the repair. These build on {item_id}: {', '.join(f'{m.id} {m.title}' for m in later)}")
    if unknown := [name for name in holds or () if name not in rm.items]:
        raise GateError(f"`Holds up:` names {', '.join(unknown)}, which is no module of the roadmap")
    choice = f"went on after {_failed(it)} failed quality checks, as the approval of 3.6-hunt is {_approval(rm, '3.6-hunt')}" if capped else ""
    if approved:  # their answer to this very question
        answered(it)
    if outcome == "failed" and tidying(it):
        return  # what does not work is undone, and the rest is hunted again
    if outcome == "passed" and approved and _at_last(rm, it) and _no_fixes(rm, it):  # the user chose the follow-up module
        _leftovers(rm, it, urgent, holds)
        it.fields["hunted"] = f"{today} {seen}".strip()
        return ""
    if outcome != "skipped" and not tidying(it):
        it.fields["hunts"] = str(_hunts(it) + 1)
    if outcome == "failed" and rm.named and _hunts(it) >= rm.limits["max_hunts"] and _approval(rm, "3.6-hunt") != "user":
        it.fields["failed hunts"] = str(_failed(it) + 1)
        new = _leftovers(rm, it, urgent, holds)
        waiting = [m.id for m in rm.modules() if new.id in _needs(m)]
        order = f" before {', '.join(waiting)}, which {'uses' if len(waiting) == 1 else 'use'} what it touches" if waiting else ", to be done before its milestone goes into main"
        if "signoff" not in it.fields:
            it.done = False  # its tests run once more at the gate
            for key in [k for k in it.fields if GATE_FIELD.match(k)]:
                del it.fields[key]
        it.fields["hunted"] = f"{today} {seen}".strip()
        return (f"{_hunts(it)} quality checks, as many as max_hunts allows, and the last failed: what it found went into the follow-up module {new.id} {new.title}{order}, "
                f"and {item_id} goes on, as the approval of 3.6-hunt is {_approval(rm, '3.6-hunt')}")
    if outcome == "failed":
        if "signoff" not in it.fields:
            _reopen(it)
        it.fields["failed hunts"] = str(_failed(it) + 1)  # counted before `hunted` says failed
        it.fields["hunted"] = f"failed {_tasks(rm)} {seen}".strip()  # the next hunt is due when there are more tasks
    else:
        it.fields["hunted"] = "skipped" if outcome == "skipped" else f"{today} {seen}".strip()
    return choice


def _inspect(module):
    return f"run work.py review --id {module} and give what it returns to an agent that did not build the module."


def inspect(rm, item_id, outcome, *, today, approved=False, seen=""):
    """Record that somebody who did not build a gated module has reviewed it, or that the user does without. `seen` is the git tree of the code they read."""
    it = rm.items.get(item_id)
    if it is None or it.kind != "module":
        raise GateError(f"{item_id} is not a module of the roadmap")
    if not it.done or "signoff" in it.fields:
        raise GateError(f"module {item_id} is {'already signed off' if it.done else 'not gated yet'}")
    if not hunted(rm, it):
        raise GateError(f"do the quality check of module {item_id} before the review: {_hunt(item_id)}")
    if not documented(rm, it):
        raise GateError(f"write the documentation of module {item_id} before the review: {_docs(item_id)}")
    if outcome == "skipped" and not approved:
        raise GateError("only the user can skip the review")
    it.fields.pop("inspected", None)  # a failed review also takes back an earlier one
    if outcome != "failed":
        it.fields["inspected"] = "skipped" if outcome == "skipped" else f"{today} {seen}".strip()


def review(rm, item_id, *, today, approved=False):
    """Record that the user looked at a module that was signed off while they were away."""
    if not approved:
        raise GateError(f"review needs the user's approval: approve module {item_id}")
    fields = rm.items[item_id].fields
    del fields["review"]
    fields["reviewed"] = today


def verify(rm, checks, items=None):
    """One message per item (all, or `items`) whose tick or evidence doesn't hold up."""
    log = _log(checks)
    msgs = []
    for it in rm.items.values() if items is None else items:
        f, problems, shared = it.fields, [], False
        if "signoff" in f and not it.done:
            problems.append("signoff on an unticked item")
        if it.done and it.evaluation:
            g = log.get(f.get("green"))
            if not (g and _passed(g[1], it.id, (f["report"],)) and f.get("decided")):
                problems.append("decision evidence missing or does not match the check log")
        elif it.done and it.kind == "task":
            test = f.get("test", "")
            r, g = log.get(f.get("red")), log.get(f.get("green"))
            if not (r and g and r[0] < g[0] and is_red(r[1], it.id, test) and _passed(g[1], it.id, (test,))):
                problems.append("red/green evidence missing or does not match the check log")
            elif "overlord" in g[1] and (problem := _tampered(rm, checks, it.id, test, g[0], f.get("retest"))):
                problems.append(problem)  # a task that passed before v0.12.12 recorded no version and keeps the rules it passed under
        elif it.done:
            fixes = later(rm, log, it) if it.kind == "module" else []
            kids = [k for k in rm.children(it.id) if k not in fixes]
            if any(not k.done for k in kids):
                problems.append("ticked with unticked children")
            tests = _task_tests(rm, it.id, fixes)
            for platform, key in ({None: "gate"} if it.kind != "module" or _baseline(it) else _gate_fields(it)).items():
                c = log.get(f.get(key))
                where = f" for {platform}" if platform else ""
                if _baseline(it):
                    pass
                elif not (c and (_passed(c[1], it.id, tests, platform) or (shared := _shared(rm, it, c[1], tests)))):
                    problems.append(f"gate evidence{where} missing or does not match the check log")
                elif any(log.get(_evidence(k), (-1,))[0] >= c[0] + shared for k in kids if k.done):
                    problems.append(f"gate check{where} is not after every child's evidence")
                elif problem := _shrunk(rm, log, it, c[1]):
                    problems.append(problem)
            if problem := _no_flow_test(rm, it) if it.kind == "feature" else "":
                problems.append(problem)
            if it.kind == "feature" and (bare := unshown(it, log)):
                problems.append(f"its check saved no {', '.join(bare)}. Reopen module {it.parent}, then check and gate the feature again")
        if problems:
            msgs.append(f"{it.id}: {'; '.join(problems)}")
    return msgs


def _shared(rm, feature, check, tests):
    """Whether a feature on the light path is proven by the passing check of one of its tasks that ran all its tests."""
    return (feature.kind == "feature" and light(rm.items[rm.module_of(feature.id)]) and not check.get("partial")
            and check.get("item") in {t.id for t in rm.children(feature.id)} and _passed(check, check["item"], tests))


def _depends(rm, mod):
    """What is wrong with the modules that this one waits for, or "". Said before it is planned, not after it is built."""
    order = list(rm.modules())
    for name in (d.strip() for d in mod.fields.get("depends", "none").split(",")):
        other = rm.items.get(name)
        if name in ("", "none") or (other in order and "signoff" in other.fields):
            continue
        if other not in order:
            return f"{mod.id} depends on {name}, which is no module of the roadmap"
        if order.index(other) >= order.index(mod):
            return f"{mod.id} depends on {name}, which " + ("is the module itself" if other is mod else "comes later. Put it first, or drop the dependency")
    return ""


def unplanned(rm, mod):
    """Whether the user still has to accept the plan of this module. Where work was finished already, they changed the setting later."""
    return (asks(rm, "3-plan", mod) and not {"planned", "signoff"} & mod.fields.keys()
            and not any(i.done for i in rm.descendants(mod.id)))


def approve_plan(rm, item_id, *, today, approved=False):
    """Record that the user accepted the features and tasks of a module before it is built."""
    it = rm.items.get(item_id)
    if it is None or it.kind != "module" or "signoff" in it.fields:
        raise GateError(f"{item_id} is no module that is still to be built")
    if not rm.children(item_id) or not all(rm.children(f.id) for f in rm.children(item_id)):
        raise GateError(f"module {item_id} is not planned yet: every feature needs tasks")
    if not approved:
        raise GateError(f"the plan needs the user's approval: approve plan {item_id}")
    answered(it)
    it.fields["planned"] = today


def _disputed(rm, task, argued):
    """The step of a task whose test somebody holds to be wrong."""
    where = f"overlord/docs/reviews/{rm.module_of(task.id)}.md"
    return "3.4", task.id, {
        "open": f"Decide the dispute about the test of {task.id} ({where}) from the specification{' and the later decision that it names' * task.done}: test right (dispute --outcome passed), "
                "test wrong (--outcome failed) or the specification unclear (--outcome skipped). You wrote neither the test nor the code.",
        "test": f"Change the test of {task.id} as the reviewer decided ({where}), run check, then close the dispute: dispute --id {task.id} --outcome passed.",
        "user": f"Ask the user about the test of {task.id}: the specification is unclear ({where}). After their answer: dispute --id {task.id} "
                "--outcome passed (the test stands) or failed (it changes), with --approved.",
    }[argued] if argued != "user" or asks(rm, "3.4-dispute", rm.items[rm.module_of(task.id)]) else (
        f"The specification is unclear about the test of {task.id} ({where}), and the approval of 3.4-dispute is {_approval(rm, '3.4-dispute')}: go on without the user "
        f"with the recommended choice, which Overlord records: the test stands, as the planner wrote it from the criteria. Write the question into the open "
        f"questions of the specification, then run dispute --id {task.id} --outcome passed --markdown WHY.")


def dispute(rm, item_id, outcome, *, approved=False, test_hash="", checks=()):
    """Hold the test of a task to be wrong, or decide about it. The builder never changes a test; it opens a dispute (no outcome).
    The test of a finished task can be wrong by a later decision. The task stays ticked when the changed test passes, and is open again when it fails.
    Returns what was chosen without the user, or ""."""
    choice = ""
    it = rm.items.get(item_id)
    if it is None or it.kind != "task" or it.evaluation:
        raise GateError(f"{item_id} is no task with a test")
    mod, feature = rm.items[rm.module_of(item_id)], rm.items[it.parent]
    if it.done and feature.done and "signoff" in mod.fields:
        raise GateError(f"module {mod.id} is signed off, so nobody has to dispute its tests: change them in the module that makes them wrong")
    now = it.fields.get("dispute", "")
    if outcome is None:
        if now:
            raise GateError(f"the test of {item_id} is already disputed")
        it.fields["dispute"] = "open"
    elif now == "user" and not approved and asks(rm, "3.4-dispute", rm.items[rm.module_of(item_id)]):
        raise GateError("only the user decides this one: record their answer with --approved")
    elif not now:
        raise GateError(f"nobody disputes the test of {item_id}")
    elif outcome == "skipped":
        it.fields["dispute"] = "user"
    elif outcome == "failed" and now != "test":
        it.fields["dispute"] = "test"
        if it.done and mod.done:
            _reopen(mod)  # its check ran the old test
    else:
        if now == "test" and outcome == "passed" and it.done:
            test, has = it.fields["test"], lambda c: (c.get("files") or {}).get(test)  # noqa: E731
            before = [has(c) for c in checks if c.get("id") in (it.fields.get("green"), it.fields.get("rechecked"))]
            last = next((c for c in reversed(checks) if c.get("item") == item_id and has(c) == test_hash != "" and (is_red(c, item_id, test) or _passed(c, item_id, (test,)))), None)
            if not last or test_hash in before[-1:]:
                raise GateError(f"change the test of {item_id} as decided, and run work.py check --id {item_id} with it first")
            if not last["passed"]:
                it.done = False  # now the code has to follow
                _reopen(*(one for one in (feature, mod) if one.done))
            for one in rm.descendants(mod.id):
                if one.fields.get("test") == test and one.done:
                    one.fields["rechecked"] = last["id"]  # the others in this file lost the same tests
        if now == "user" and not approved:
            choice = f"the test stood although the specification is unclear, as the approval of 3.4-dispute is {_approval(rm, '3.4-dispute')}"
        if now == "test" and outcome == "passed" and test_hash:
            it.fields["retest"] = test_hash  # the test as changed by the decision
        del it.fields["dispute"]  # the test stands, or it was changed as decided
    if now == "user":
        answered(it)
    return choice


def counted(rm, item_id, checks, now):
    """How many tests there were before a dispute changed them and how many there are now, or "" when it changed none."""
    it = rm.items.get(item_id)
    if it is None or it.fields.get("dispute") != "test":
        return ""
    test, held = it.fields["test"], [it.fields.get("rechecked"), it.fields.get("green")]
    own = [c for c in checks if c.get("item") == item_id and test in (c.get("shape") or {})]
    before = next((c for one in held for c in own if one and c.get("id") == one), None) or next((c for c in reversed(own) if c["files"].get(test) == it.fields.get("retest")), None) or next(iter(own), None)
    return f"{test} had {before['shape'][test][0]} tests and has {now[0]} now." if before else ""


PLANNER_TESTS = "The planner writes the module's tests from its criteria before any code."


def _write_test(task, note="", *also):
    """The step for the first of the tasks whose test was not seen to fail. `also`: (the item that holds them all, those that follow)."""
    together = f" With the tests of the others written too, one check with --id {also[0]} that names all their files records them together." if also and also[1] else ""
    return "3.4", task.id, f"Write a failing test for {task.id} at {task.fields.get('test') or 'a test: path'} and run check.{note and ' ' + note}{together}"


def _build(rm, checks, features, held=()):
    """The step for the first of these features that is not done, or None. What is `held` waits, and with a decision all that comes after it in its feature."""
    if argued := next((t for f in features for t in rm.children(f.id) if t.done and "dispute" in t.fields and not _below(held, t)), None):
        return _disputed(rm, argued, argued.fields["dispute"])
    for f in features:
        if f.done or _below(held, f):
            continue
        tasks = rm.children(f.id)
        if not tasks:
            return "3.3", f.id, f"Add tasks with test paths for feature {f.id}."
        if rm.apart:  # all tests of the feature first, so that the work passes once for each feature and not twice for each task
            ready = itertools.takewhile(lambda t: t.done or not t.evaluation, tasks)  # a decision comes before the tests that depend on it
            if bare := [t for t in ready if not t.done and not _below(held, t) and not any(is_red(c, t.id, t.fields.get("test", "")) for c in checks)]:
                return _write_test(bare[0], "", f.id, bare[1:])
        for t in tasks:
            if t.done:
                continue
            if _below(held, t):
                if t.evaluation:
                    break
                continue
            if t.evaluation:
                report = t.fields["report"]
                if any(_passed(c, t.id, (report,)) for c in checks) and not asks(rm, "3.4-decide", rm.items[rm.module_of(t.id)]):
                    return "3.4", t.id, f"Approve the decision in {report}, as the user lets you do: gate {t.id}, and tell them what was decided."
                if any(_passed(c, t.id, (report,)) for c in checks):
                    return "3.4", t.id, (f"Ask the user to approve the decision in {report}. "
                                         f"After 'approve decision {t.id}', gate {t.id} with approval.")
                return "3.4", t.id, (f"Run the comparison for {t.id}, write {report}, "
                                     f"then run check with {report} in files.")
            path, argued = t.fields.get("test", ""), t.fields.get("dispute", "")
            if argued:
                return _disputed(rm, t, argued)
            if any(is_red(c, t.id, path) for c in checks):
                if stopped := fixes_stopped(rm, t, checks):
                    return "3.4", t.id, stopped
                tries = _failures(t, checks) - 1  # the first failure is the red run
                if tries >= rm.limits["builder_tries"]:
                    return "3.4", t.id, (f"Fix {t.id}: {tries} tries to make its test pass failed. Start fresh with the step brief (the test, its output, the diff), "
                                         f"make the test pass without changing it: try up to {rm.limits['fixer_patches']} candidate patches, each from the same start "
                                         f"({'a git stash' if rm.left_out() else 'a git stash or worktree'}), run check on each and keep the first that passes. Then gate it.")
                return "3.4", t.id, f"Write least code to make {t.id} pass, then run check, then gate it."
            return _write_test(t)
        if any(not t.done for t in tasks):
            continue  # they wait
        if light(rm.items[rm.module_of(f.id)]):
            return "3.5", f.id, f"Gate feature {f.id}. On the light path the check of its last task counts when it ran all its tests; otherwise run `work.py check --id {f.id}`, then gate it."
        return "3.5", f.id, f"Run feature {f.id} tests with `work.py check --id {f.id}`, then gate it."
    return None


def _failures(task, checks):
    return sum((c.get("item") == task.id or task.id in c.get("red", ())) and c.get("passed") is False and not c.get("partial") for c in checks)


def fixes_stopped(rm, task, checks):
    """What to tell the user when the fixer's rounds on a task failed, or "". Each round tries fixer_patches patches.
    After the user lets it go on, each further round that fails waits for them again."""
    failed, chosen = _failures(task, checks), rm.limits
    start = int(task.fields["asked"]) if "asked" in task.fields else chosen["builder_tries"] + 1 + chosen["fixer_patches"] * (chosen["fixer_rounds"] - 1)
    if failed < start + chosen["fixer_patches"]:
        return ""
    rounds = chosen["fixer_rounds"] if "asked" not in task.fields else 1
    failed = f"the fixer failed {rounds} round{'s' * (rounds != 1)} on {task.id} ({failed} failed checks; fixer_rounds and fixer_patches in {limits.FILE})"
    if asks(rm, "3.4-fix", rm.items[rm.module_of(task.id)]):
        return (f"Ask the user: {failed}, and the approval of 3.4-fix waits for them. They can dispute the test, report a deviation, "
                f"take the task over, or let the fixer try once more: then gate --id {task.id} --approved.")
    return (f"The approval of 3.4-fix is {_approval(rm, '3.4-fix')}, so go on without the user: {failed}. Take the recommended choice, which Overlord records: "
            f"when the test may be wrong and nobody disputed it yet, dispute it (work.py dispute --id {task.id}); otherwise give the fixer another round: gate --id {task.id}.")


def go_on(rm, task, checks):
    """The user lets the fixer try another round on a task whose rounds failed."""
    if not fixes_stopped(rm, task, checks):
        raise GateError(f"the fixer has not used up its rounds on {task.id}")
    answered(task)
    task.fields["asked"] = str(_failures(task, checks))


# Waiting: `| waits: user since 2026-12-24: <the question>` on a module, a feature or a task. The rest goes on meanwhile.

def _below(ids, item):
    """Whether an item is one of these or a part of one."""
    return any(item.id == i or item.id.startswith(i + ".") for i in ids)


def _entries(it):
    """[(what an item waits for, since when, why)] as the roadmap has them, also what is over."""
    return [found.groups() for one in it.fields.get("waits", "").split(" // ") if (found := WAITS.match(one))]


def _keep(it, entries):
    it.fields.pop("waits", None)
    if entries:
        it.fields["waits"] = " // ".join(f"{until} since {since}: {why}" for until, since, why in entries)


def _there(rm, until):
    """Whether what somebody waits for is there: an item is done, a module is in dev, or it is no item any more."""
    other = rm.items.get(until)
    return until not in ("user", "outside") if not other else other.done if other.kind != "module" else rm.in_dev(until)


def open_waits(rm, it):
    """[(what an item waits for, since when, why)] without what is over, a question to the user first."""
    if it.done and it.kind != "module" or "signoff" in it.fields and rm.in_dev(it.id):
        return []
    return sorted((one for one in _entries(it) if not _there(rm, one[0])), key=lambda one: one[0] != "user")


def waits(rm, it):
    """The first of them, or None when the item waits for nothing any more."""
    return next(iter(open_waits(rm, it)), None)


def arrived(rm, item_id):
    """The module that an item, or what it is a part of, waited for and that is in dev now, or ""."""
    held = [i for i in rm.items.values() if _below([i.id], rm.items[item_id]) and not waits(rm, i)]
    return next((until for i in held for until, *_ in _entries(i) if re.fullmatch(r"M\d+", until)), "")


def _over(rm, it):
    """Whether an item can go on after it waited."""
    return bool({"waits", "answer"} & it.fields.keys()) and "signoff" not in it.fields and (it.kind == "module" or not it.done) and not waits(rm, it)


def _unanswered(rm, *items):
    """Nothing is finished while a question about it is open."""
    for it in items:
        if asked := next((why for until, _, why in open_waits(rm, it) if until == "user"), ""):
            raise GateError(f"{it.id} waits for the user: “{asked}”. When they answered: work.py wait --id {it.id} --outcome passed --markdown \"<their answer>\"")


def _needed(rm, item_id):
    """What has to come before an item can be finished: what it, its parts and what it is a part of wait for, and the modules that its module builds on."""
    it, mod = rm.items[item_id], rm.items[rm.module_of(item_id)]
    near = [i for i in rm.items.values() if _below([it.id], i) or _below([i.id], it)]
    return {until for i in near for until, *_ in open_waits(rm, i) if until in rm.items} | {d for d in _needs(mod) if d in rm.items and not rm.in_dev(d)}


def _unseen(it):
    """[(since when, what)] of the changes that people see in this module and the user has not looked at yet."""
    return [tuple(one.split(": ", 1)) for one in it.fields.get("unseen", "").split(" // ") if ": " in one]


def unseen(rm):
    """What the release has to wait for, and nothing else does, or ""."""
    found = [f"what changed in {m.id}: {what.rstrip('.')}" for m in rm.modules() for _, what in _unseen(m)]
    return (f"The user has not seen yet {'; '.join(found)}. Show them the pictures in overlord/docs/look/, and write what they say with "
            "work.py wait --id <module> --for look --outcome passed --markdown \"<their words>\", with --file and a picture of each change when there are several.") if found else ""


def _look(rm, item_id, what, today, outcome, files):
    """Note that a module changes something that people see, or what the user said when they looked."""
    if item_id not in rm.items:
        raise GateError(f"{item_id} is not in the roadmap")
    mod = rm.items[rm.module_of(item_id)]
    if not what:
        raise GateError("say with --markdown " + ("what the user said" if outcome else "what changes, and both pictures"))
    if outcome:
        if outcome != "passed" or not (noted := _unseen(mod)):
            raise GateError(f"nothing in {mod.id} waits for a look of the user" if outcome == "passed" else "a wait ends with --outcome passed")
        names = {"look/" + re.split(r"[\\/]", one)[-1] for one in files}
        left = [(since, one) for since, one in noted if names and not any(name in one for name in names)]
        if len(left) == len(noted) if names else len(noted) > 1:
            raise GateError(f"{'none of them has this picture. ' if names else ''}{mod.id} has {len(noted)} change{'s' * (len(noted) > 1)} that the user has not seen: "
                            f"{' // '.join(one for _, one in noted)}. Name with --file a picture of each one that they looked at")
        mod.fields.pop("unseen")
        if left:
            mod.fields["unseen"] = " // ".join(map(": ".join, left))
    elif what not in [one for _, one in _unseen(mod)]:
        mod.fields["unseen"] = " // ".join(filter(None, (mod.fields.get("unseen"), f"{today}: {what}")))


def wait(rm, item_id, until, why, *, today, outcome=None, files=()):
    """Let an item wait for the `user`, for something `outside` or for another item. `passed`: it is over, and `why` says what the user answered.
    `merged`: their word that a finished module is in dev, where git cannot tell. `look`: only the release waits, until the user saw what changed."""
    it, why = rm.items.get(item_id), " ".join(why.replace("|", "/").split()).replace(" // ", " / ")
    if until == "look":
        return _look(rm, item_id, why, today, outcome, files)
    why = why[:300]
    if it is None or it.done and it.kind != "module":
        raise GateError(f"{item_id} is {'done' if it else 'not in the roadmap'}")
    entries, branch = _entries(it), rm.merges().get(item_id) if "signoff" in it.fields else None
    if outcome == "merged":
        if not branch:
            raise GateError(f"no merge of {item_id} waits for the user")
        if lacks := rm.lacks(branch):
            raise GateError(lacks)
        _keep(it, [])
        it.fields.pop("answer", None)
        it.fields["merged"] = today
        return
    if outcome:
        now = [one for one in entries if one in open_waits(rm, it)]
        if branch and not any(one[0] == "user" for one in now):
            now.append(("user", today, f"Merge {branch} into dev"))
        asked = [one for one in now if one[0] in ("user", "outside")]
        chosen = [one for one in now if one[0] == until] if until else asked if len(asked) == 1 else [] if asked else [one for one in entries if one not in now] or now
        if outcome != "passed" or not chosen:
            raise GateError(f"{item_id} waits for {' and '.join(one[0] for one in asked)}: say with --for which of them is over" if len(asked) > 1 and not until
                            else f"{item_id} waits for nothing" + f" from {until}" * bool(until) if outcome == "passed" else "a wait ends with --outcome passed")
        if chosen[0][0] == "user" and not why:
            raise GateError("say with --markdown what the user answered")
        _keep(it, [one for one in entries if one not in chosen])
        if chosen[0][0] in ("user", "outside"):
            it.fields["answer"] = " // ".join(filter(None, (it.fields.get("answer"), f"{chosen[0][2]} “{why or 'it is there'}”")))
        return
    if not why:
        raise GateError("say with --markdown what it waits for, as a question when it is for the user")
    until = until or "user"
    if until not in ("user", "outside"):
        if until not in rm.items:
            raise GateError(f"--for takes user, outside, look, or a module, feature or task of the roadmap, and {until} is none")
        if _below([item_id], rm.items[until]) or _below([until], it):
            raise GateError(f"{item_id} cannot wait for {until}, which is a part of it or holds it")
        if _there(rm, until):
            raise GateError(f"{item_id} need not wait: {until} is {'in dev' if rm.items[until].kind == 'module' else 'done'}")
        seen, following = set(), {until}
        while following:  # what it waits for must not wait for it
            seen |= following
            following = {one for name in following for one in _needed(rm, name)} - seen
        if any(_below([item_id], rm.items[name]) or _below([name], it) for name in seen):
            raise GateError(f"{item_id} cannot wait for {until}, which waits for it")
    if "signoff" in it.fields:
        it.fields.pop("answer", None)  # it was no yes to the merge
    before = next((one for one in entries if one[0] == until), None)
    if before and why not in before[2]:
        entries[entries.index(before)] = until, before[1], f"{before[2]} {why}"  # one answer has to say both
    elif not before:
        entries.append((until, today, why))
    _keep(it, entries)


def answered(it):
    """The command that a question waited for has run, or the item is done."""
    it.fields.pop("answer", None)
    told(it)


def told(it):
    """The user said what was asked. An answer from before stays."""
    _keep(it, [] if it.done and it.kind != "module" else [one for one in _entries(it) if one[0] != "user"])


def title(it):
    """The title of an item for people: old roadmaps have its ID in it, and features and tasks a letter."""
    return re.sub(r"^(?:M\d+|[FTE]) +", "", it.title)


def waited(rm, module):
    """Whether something in a module waits, or can go on after it did."""
    return any({"waits", "answer"} & i.fields.keys() for i in (rm.items[module], *rm.descendants(module)))


def _everywhere(rm):
    """[(the roadmap that says so, the item)] on this branch and on those of other unfinished modules."""
    there = rm.others()
    return [(rm, i) for i in rm.items.values() if rm.module_of(i.id) not in there] + [(one, i) for module, one in there.items() for i in (one.items[module], *one.descendants(module))]


def _all_waiting(rm):
    """[(the roadmap that says so, the item, what it waits for, since when, why)]"""
    return [(one, i, *found) for one, i in _everywhere(rm) for found in open_waits(one, i)]


def waiting(rm):
    """What waits, for whoever shows it. A finished module can wait for the user's yes to its merge, and a change that people see for their look at it."""
    found = _all_waiting(rm)
    for module, branch in rm.merges().items():
        one = rm.others().get(module, rm)
        if module not in {i.id for _, i, *_ in found} and "answer" not in one.items[module].fields:
            found.append((one, one.items[module], "user", one.items[module].fields["signoff"], f"Merge {branch} into dev"))
    found += [(one, i, "look", since, what) for one, i in _everywhere(rm) for since, what in _unseen(i)]
    return [{"item": i.id, "title": title(i), "for": until, "since": since, "why": why, **({"branch": one.branch} if one is not rm else {})}
            for one, i, until, since, why in found]


def idle(rm, module):
    """Whether everything that is left to build of a module waits."""
    still, mod = [i.id for i in rm.items.values() if waits(rm, i)], rm.items[module]
    left = [i for i in rm.descendants(module) if not i.done and not (i.kind == "feature" and rm.children(i.id))]
    return "signoff" not in mod.fields and (_below(still, mod) or bool(left) and all(_below(still, i) for i in left))


def _busy(rm, checks, held):
    """Whether somebody is in the middle of a task: in one of the modules the last check was of an open one that does not wait."""
    seen = set()
    for check in reversed(checks):
        it = rm.items.get(check.get("item"))
        if it and (module := rm.module_of(it.id)) not in seen:
            seen.add(module)
            if it.kind == "task" and not it.done and not _below(held, it):
                return True
    return False


def agreed(rm):
    """The first repair in the Backlog that the user agreed to: a reported issue that they took, or a line with “(agreed)”. An issue whose line
    names a module, `#12 “…” (M8)`, waits for that one."""
    inside = False
    for raw in rm._lines:
        inside = raw.strip() == "## Backlog" if raw.startswith("## ") else inside
        plain = re.sub("“[^”]*”", "", raw)  # the words of whoever reported it
        if inside and (found := re.match(r"- (#\d+) (?!.*\bM\d)", plain)):
            return found[1]
        if inside and raw.startswith("- ") and "(agreed)" in plain:
            return f"“{raw[2:].strip()}”"
    return ""


def lacking(rm, mod):
    """The modules that this one builds on and dev does not have yet. What is signed off on its own branch is there."""
    return [d for d in _needs(mod) if d in rm.items and not (mod.id == rm.focus and "signoff" in rm.items[d].fields or rm.in_dev(d))]


def _look_again(rm, mod):
    """The step for a module that waited for another one, which is there now."""
    over = [one for one in _entries(mod) if one not in open_waits(rm, mod)]
    return "3.1", mod.id, (f"{' and '.join(one[0] for one in over)} {'is' if len(over) == 1 else 'are'} {'done' if '.' in over[0][0] else 'in dev'} now. "
                           f"Look at module {mod.id} again: {'. '.join(one[2].rstrip('.') for one in over)}. "
                           f"Correct its plan where it no longer fits, then run work.py wait --id {mod.id} --outcome passed.")


def _plan_ahead(rm, mod, lacks):
    """The step for a module that builds on one which is still being built: its plan, and what has to be looked at again then. No test and no code."""
    mid, feats = mod.id, rm.children(mod.id)
    needs = f"{' and '.join(lacks)}, which {'is' if len(lacks) == 1 else 'are'} not in dev yet"
    mark = f"run work.py wait --id {mid} --for {lacks[0]} --markdown \"<what the plan takes from {lacks[0]}, to look at again then>\"."
    if feats and all(rm.children(f.id) for f in feats):
        return "3.1", mid, f"The plan of module {mid} stands, and it depends on {needs}: {mark}"
    if rm.visual and feats and "ui" not in mod.fields:
        return "3.2", mid, _design(mid)
    return "3.1", mid, f"Plan module {mid} ahead: add features{', then its UX and UI, then tasks' if rm.visual and not feats else ' and tasks'}, and no test or code, as it depends on {needs}. Then {mark}"


def plans_ahead(rm, held=()):
    """[(module, the modules it lacks)] whose plan can be made now, because what they build on is being built and lacks nothing itself."""
    begun = lambda d: rm.items[d].done or d in rm.others() or any(i.done for i in rm.descendants(d))  # noqa: E731
    return [(m, lacks) for m in rm.modules() if "signoff" not in m.fields and not _below(held, m) and not any(i.done for i in rm.descendants(m.id))
            and not _depends(rm, m) and (lacks := lacking(rm, m)) and all(begun(d) and not lacking(rm, rm.items[d]) for d in lacks)]


def _design(mid):
    return (f"Design the UX and UI of module {mid}: follow 2_features/ux_and_ui, then run work.py module_ui --id {mid}. "
            "Nothing in it that a user sees: the same with --outcome skipped and the reason.")


def _repair(rm, checks, log, mod, held=()):
    """The step in a module that is signed off: its fixes and the tidying up. None when nothing is due, or its fixes wait."""
    mid = mod.id
    if fixes := [f for f in later(rm, log, mod) if not f.done]:
        return _build(rm, checks, fixes, held)
    if found := _unfixed(rm, mod):
        return found
    if mod.fields.get("hunted", "").startswith("failed"):
        return "3.6", mid, f"Do the quality check of module {mid} again, only for its fixes: {_hunt(mid)}"
    if tidying(mod):
        return "3.8", mid, f"Tidy up what was built up to {mid}. Begin with tidy --id {mid}, before any change."
    return None


def _start_from(rm, mod):
    """What a follow-up module is planned from, or "". When the module before it was a follow-up too, one more repair for each case would leave the next one."""
    if "findings" not in mod.fields:
        return ""
    last = rm.items.get(PurePosixPath(mod.fields["findings"]).stem)
    said = f" Start from what the last quality check of {last.id if last else mod.fields['depends']} found and left: {mod.fields['findings']}."
    if last is None or "findings" not in last.fields:
        return said
    return (f"{said} {last.id} was itself made for what a quality check left: {last.fields['findings']}. If both are about the same question, look first for the rule behind them, "
            f"which is missing or wrong, and plan no repair of single cases: let a fresh sub-agent that has not seen your plan name it from both files, the specification and the code. "
            f"Write it into {mod.id}.md, and where the specification says something else, deviate --id {mod.id}.")


def _develop(rm, checks, log, mod, held=()):
    """The step in a module that is not signed off, or None when all that is left of it waits."""
    mid, feats = mod.id, rm.children(mod.id)
    if mid == rm.focus and (there := [d for d in _needs(mod) if d in rm.items and "signoff" not in rm.items[d].fields and rm.in_dev(d)]):
        return "3.1", mid, f"Run work.py merge first: {' and '.join(there)}, which module {mid} depends on, {'is' if len(there) == 1 else 'are'} in dev now."
    wrong = _depends(rm, mod)
    if wrong:
        return "3.1", mid, f"Correct the roadmap first: {wrong}."
    if "waits" in mod.fields and _over(rm, mod):
        return _look_again(rm, mod)
    own = [f for f in feats if not FIX.match(f.title)]
    if rm.visual and own and not mod.done and "ui" not in mod.fields and not any(rm.children(f.id) for f in own):
        return "3.2", mid, _design(mid)
    if not feats or not any(rm.children(f.id) for f in feats):
        return "3.1", mid, f"Plan module {mid}: add features" + (", then its UX and UI, then tasks." if rm.visual and not own else " and tasks.") + _start_from(rm, mod)
    if why := rm.deviation(mid):
        return "3.1", mid, why
    if unplanned(rm, mod):
        bare = next((f for f in feats if not rm.children(f.id)), None)
        if bare:
            return "3.3", bare.id, f"Add tasks with test paths for feature {bare.id}."
        return "3.3", mid, f"Ask the user to approve the plan of module {mid}. After 'approve plan {mid}', run approve_plan with its name and approval."
    if all(f.done and FIX.match(f.title) for f in feats) and not mod.done and not re.search(r"\bfix", mod.title, re.I):
        return "3.1", mid, f"Plan module {mid}. So far it only has fixes of earlier modules: add its own features and tasks."
    if not mod.done and (spent := rm.over_budget(mid)):
        return "3.3", mid, (f"{spent}. Ask the user whether to go on. If they do, raise “budget:” in the heading of {mid} "
                            "in the roadmap to the minutes they give, or remove it.")
    if lost := rm.removed(mid, checks):
        return "3.4", mid, lost
    new = next((f for f in feats if grown(rm, log, f)), None)
    if new:
        return "3.3", mid, f"Feature {new.id} was finished and has a new task. Reopen it: gate --id {mid} --reopen."
    if rm.planner_tests and not any(t.done for t in rm.descendants(mid) if t.kind == "task"):
        bare = [t for f in feats for t in rm.children(f.id) if not t.evaluation and not _below(held, t) and not any(is_red(c, t.id, t.fields.get("test", "")) for c in checks)]
        if bare:
            return _write_test(bare[0], PLANNER_TESTS, mid, bare[1:])
        if drift := rm.drift(mid):
            return "3.4", mid, f"Make module {mid} agree before any code: {drift}."
    found = _build(rm, checks, feats, held)
    if found:
        return found
    if any(not f.done for f in feats):
        return None
    if found := _unfixed(rm, mod):
        return found
    if not hunted(rm, mod):
        return "3.6", mid, f"Do the quality check of module {mid}: {_hunt(mid)}"
    if not documented(rm, mod):
        return "3.6", mid, f"Document module {mid}: {_docs(mid)}"
    if not mod.done and (word := risky(rm, mod)) and rm.unsecured(mid):
        return "3.6", mid, f"Do the access and data review of module {mid}, which names “{word}”: " + SECURITY.format(mid=mid)
    if not mod.done and (why := rm.unproven(mid)):
        return "3.6", mid, why
    if not mod.done:
        after = max((log.get(_evidence(f), (-1,))[0] for f in feats), default=-1)
        missing = _missing_platforms(mod, checks, after, _task_tests(rm, mid))
        last = next((c for c in reversed(checks) if c.get("item") == mid), {})
        run = (f"Repair what the last check of {mid} found red, without a question: no limit on quality checks counts here. Then run"
               if last.get("passed") is False and last.get("exit_code") and last.get("error") in (None, "beside") else "Run")
        if mod.platforms and not missing:
            return "3.6", mid, f"Gate module {mid}."
        if len(mod.platforms) == 1:
            return "3.6", mid, f"{run} `work.py check --id {mid}` on {missing[0]}, then gate module {mid}."
        if mod.platforms:
            carry = "copy overlord/ to the other machine and back, as git leaves it out" if rm.left_out() else "commit the roadmap and check logs before switching machines"
            return "3.6", mid, f"{run} `work.py check --id {mid}` on {', '.join(missing)} ({carry}), then gate module {mid}."
        return "3.6", mid, f"{run} `work.py check --id {mid}`, then gate module {mid}."
    if "inspected" not in mod.fields and not light(mod):
        return "3.6", mid, f"Review module {mid} with fresh eyes: {_inspect(mid)}"
    if _rehunt(rm, mod):
        return "3.6", mid, f"Do the quality check of module {mid} again, only for what changed since the last one: {_hunt(mid)}"
    if not asks(rm, "3.7", mod):
        return "3.7", mid, f"Sign module {mid} off, as the user lets you do. Then tell them what was built and how to try it."
    return "3.7", mid, f"Summarize module {mid} for the user and wait for signoff."


def _asked(rm, step, item, action):
    """A step, with the answer that came for it, or how the work goes on while a question is open."""
    it = rm.items.get(item)
    if it and action.startswith(assignments.BY_TESTER):
        action = rm.hunting(rm.module_of(item), action)
    if held := next((i for i in (it, rm.items.get(it.parent), rm.items[rm.module_of(item)]) if i and "answer" in i.fields and "signoff" not in i.fields), None) if it else None:
        return step, item, f"{action} What {held.id} waited for is there: {held.fields['answer']}."
    if it and ASKING.search(action):
        action += f" Then run work.py wait --id {item} --markdown \"<the question>\": it names what can be done until they answer."
    return step, item, action


def _stuck(rm, checks, log, scope):
    """What is said when all that is left waits. A question to the user comes first: they may be there now."""
    ids = {m.id for m in scope}
    said = lambda why: why + "." * (why[-1:] not in ".?!")  # noqa: E731
    listed = sorted((one for one in _all_waiting(rm) if one[0].module_of(one[1].id) in ids), key=lambda one: one[2] != "user")
    if listed and listed[0][2] == "user":
        there, it, _, since, why = listed[0]
        mod = there.items[there.module_of(it.id)]
        step, item, action = "3.1", "", ""
        if there is rm:
            step, item, action = ("3.7", "", "") if it is mod and "signoff" in mod.fields else (_repair if "signoff" in mod.fields else _develop)(rm, checks, log, mod) or ("3.4", "", "")
        if item != it.id or not ASKING.search(action):
            action = f"Ask the user again about {it.id}{'' if there is rm else f', on the branch of {mod.id}'}: {said(why)}"
        return step, it.id if there is rm else mod.id, f"{action} They were asked on {since}, and nothing else can be done until they answer."
    mod = next((m for m in scope if "signoff" not in m.fields), scope[0])
    if merges := rm.merges():
        return "3.7" if "signoff" in mod.fields else "3.1", mod.id, (
            f"Nothing else can be done until {' and '.join(merges.values())} {'is' if len(merges) == 1 else 'are'} in dev. Ask the user whether to merge (Branches in overlord/agent.md). "
            f"Their answer: work.py wait --id {next(iter(merges))} --outcome passed. When it is merged and git cannot tell: --outcome merged.")
    if listed:
        there, it, until, since, why = listed[0]
        return "3.1", it.id if there is rm else there.module_of(it.id), f"Nothing can be done now: {it.id} waits since {since} for {'something outside' if until == 'outside' else until}: {said(why)}"
    if not (lacks := lacking(rm, mod)):
        return "3.1", mod.id, f"Nothing can be done here now: what is left of module {mod.id} is built on another branch."
    return "3.1", mod.id, (f"Nothing can be done here now: module {mod.id} depends on {' and '.join(lacks)}, not in dev yet. Finish that on a branch of its own "
                           "and merge it into dev. Then run work.py merge here.")


def position(rm, checks):
    """(step, item_id, next_action) of the next work that waits for nothing: in the module of this branch, or the first without signoff; then in another
    whose dependencies are in dev; then the plan of one whose dependencies are being built; then a repair that the user agreed to.
    With nothing left `rm.blocked` is set, and the result is the first thing that waits."""
    mods = rm.modules()
    if not mods:
        raise RoadmapError("roadmap has no modules")
    rm.blocked, log = False, _log(checks)
    focus = rm.items.get(rm.focus)
    alone = focus and owns(focus)  # it was planned to be built beside others: their repairs and the tidying up are not for this branch either
    begun = focus and "signoff" not in focus.fields  # the other open modules have branches of their own
    mine = [m for m in mods if m is focus or not alone and not (begun and "signoff" not in m.fields)]
    rest = [m for m in mods if begun and not alone and m is not focus and "signoff" not in m.fields]
    items = [i for m in (*mine, *rest) for i in (m, *rm.descendants(m.id))]
    held, over = [i.id for i in items if "signoff" not in i.fields and waits(rm, i)], [i.id for i in items if _over(rm, i)]
    first = next((m for m in mine if "signoff" not in m.fields), None)

    def look(held, back=False):
        """What can be built in the modules. `back`: what waited on another branch, or in another module, comes first."""
        for mod in rest if back else ():
            there = rm.others().get(mod.id, rm)
            parts = [there.items[mod.id], *there.descendants(mod.id)]
            ready = [i for i in parts if _over(there, i)]
            if ready and (any("answer" in i.fields for i in ready) or any(i.done for i in parts)):
                if there is not rm:
                    return "3.1", mod.id, f"{ready[0].id} can go on, on the branch of {mod.id}: what it waited for is there."
                if found := _develop(rm, checks, log, mod, held):
                    return _asked(rm, *found)
        for mod, branch in rm.merges().items() if back else ():
            if said := rm.others().get(mod, rm).items[mod].fields.get("answer"):
                return "3.7", mod, (f"What {branch} waited for is there: {said}. When that is a yes to the merge: go to {branch}, run work.py merge --approved --markdown \"<their words>\" and bring it into dev now "
                                    f"(overlord/guides/merging.md). Otherwise let {mod} wait again.")
        signed = None
        for mod in (*mine, *rest):
            if "signoff" in mod.fields:
                signed, found = mod, _repair(rm, checks, log, mod, held)
                if found and found[0] == "3.8" and mod.fields["tidy"] == "due":  # not begun, and the whole milestone has to be in dev
                    found = None if rm.merges() else ("3.7", mod.id, wait) if (wait := rm.unmerged(mod.id)) else found
            else:
                away = rm.away(mod.id) if mod is not focus else ""
                if _below(held, mod) or away == "waits" or away and mod is not first:
                    continue
                if signed and not waits(rm, signed) and (wait := rm.unmerged(signed.id)):
                    return "3.1", mod.id, wait
                found = _develop(rm, checks, log, mod, held) if _depends(rm, mod) or not lacking(rm, mod) else None
            if found:
                return _asked(rm, *found)
        return None

    # What can go on again comes back when the task in progress is done, or when that waits for it.
    if found := (look(held + over) if _busy(rm, checks, held + over) else None) or look(held, back=True):
        return found
    if first is None and not held:
        if alone and any("signoff" not in m.fields or tidying(m) or not all(f.done for f in rm.children(m.id)) for m in mods if m is not focus):
            rm.blocked = focus.id in rm.merges()
            return "3.7", focus.id, f"Module {focus.id} is signed off, and this branch builds nothing else. " + (
                f"Ask the user whether {rm.merges()[focus.id]} may go into dev (Branches in overlord/agent.md)." if rm.blocked else
                "Run work.py merge, then bring the branch into dev with a pull request.")
        if wait := rm.unmerged(mods[-1].id):
            return "3.7", mods[-1].id, wait
        if not rm.merges():
            return "4.1", None, "All modules signed off: start stage 4."
    for mod, lacks in plans_ahead(rm, held):
        if mod is focus or not alone and not rm.away(mod.id):
            return _look_again(rm, mod) if "waits" in mod.fields else _plan_ahead(rm, mod, lacks)
    if not alone and (line := agreed(rm)):
        return "3.1", None, (f"The user agreed to a repair in the Backlog: {line}. Add it as a feature “F Fix: <problem>” with its tasks to the module that it repairs, "
                             "and take its line out. An issue that is no repair gets the module that will do it at the end of its line, such as (M8).")
    rm.blocked = True
    return _stuck(rm, checks, log, [*mine, *rest])
