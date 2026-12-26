"""Save Overlord design and later workflow checkpoints in the project."""

import argparse
import contextlib
import functools
import hashlib
from datetime import date, datetime
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, unquote
from uuid import uuid4
import webbrowser

sys.dont_write_bytecode = True  # no __pycache__ in the project

from intake import (
    AGAIN, ASK_LEVEL, BRIEF_FIELDS, BRIEF_STEP, DRAFT_REVIEW_PROMPT, FIRST_REQUIREMENTS_STEP, GONE, HANDOFFS, INFO_PATH, NEXT_RELEASE, NEXT_REQUIREMENTS_STEP, SCOPE_STEP, SETUP_STEP, TEAM, WORKED_ON, WRITE_SPEC,
    _accept, _accepted, _announce, _atomic_write, _complete_step, _complete_substeps, _scope_rows, _show, _unaccepted, _was_shown, elsewhere, failed, stay,
    _edit_section, _field_changes, _lock, _project_doc, _read_cursor, _read_field, _lock_path, _progress, _root, _section, running_note, no_git as _no_git, no_place, team as _team,
)
from intake import STEPS as INTAKE_STEPS
import affected
import apart
import durable
import assignments
import batch
import choices
import cleanup
import codemap
import decisions
import issues
import lean
import limits
import links
import merging
import moving
import notify
import pipeline
import planted
import private
import project_files
from project_files import CHECK_CONFIG, CITE, WORKFLOW_ROOTS, code_state as _code_state, begun, content_hash as _content_hash, distrusted, git as _git, is_overlord as _is_overlord, left_out as _out_of_git, of_home, open_submodules as _open_submodules, pattern as _pattern, project_files as _project_files, run as _run, source_tree as _source_tree
import renumber
from requirements_draft import _draft_parts
import roadmap
from roadmap import Roadmap, RoadmapError
import spec
import status
from ui_plan import PLAN, REVIEW_STAMP, STYLE_LINK, check_directions, chosen as _chosen, directions, review_digest, review_link, visual_interface
import unsaved
import update
import versions


DESIGN_REVIEW_STEP = "2.6"
CHECK_GATE = "<!-- overlord:require-checks -->"
CHECK_EVIDENCE = r"^<!-- overlord-check (.+) -->$"
BRANCH_CONFIG = "overlord/_config/branches.json"
PARALLEL_OFF = ("Modules cannot be built in parallel while git leaves Overlord out: each needs a worktree, which holds only what is in git. "
                "`work.py in_git --on` puts Overlord into git.")
LOG_MARKS = r"^<!-- overlord-(?:check (.+)|release ([\d.]+)) -->$"
CHECKED_SESSIONS = ("New Project", NEXT_RELEASE)
# Reset to these when a new milestone starts; the previous copies move to docs/releases/v<version>/.
RELEASE_DOCS = {
    "requirements-and-scope.md": (
        "# Requirements and Scope\n\n- [Functional Requirements](functional-requirements.md)\n"
        "- [Nonfunctional Requirements](nonfunctional-requirements.md)\n"
        "- [Scope and Acceptance](scope-and-acceptance.md)\n"
    ),
    "scope-and-acceptance.md": "# Scope and Acceptance\n",
    "validation-results.md": "# Validation Results\n",
    "handoff.md": "# Handoff\n",
    "design-record.md": "# Design Record\n",
}
CHECK_EXCERPT_LENGTH = 1800
STACK_PREFIX = "**Proposed stack:** "
DESIGN_REVIEW = "Review overlord/docs/design-record.md. Request changes or reply 'approve design'."
DESIGN_READ = (
    "Use the chosen or proposed stack. Write the user flows, architecture, and build plan "
    "from confirmed scope. For a visual interface, finish the 2.5 plan and preview first. "
    "Then call overlord_work save_design."
)
SPEC_STYLE = " When this release builds screens, finish the style guide, from one of two directions that you draw first (2.5)."
SPEC_READ = f"Write the open sections of part 2 in docs/specification.md (work.py spec names them).{SPEC_STYLE} Then call overlord_work save_design."
SECTION_3 = "Section 3 differs from what the user accepted. The design approval accepts it: show the change with the design."
PROPOSE_STACK = (
    "Select the relevant keys from stack_defaults. Call overlord_work with action "
    "propose_stack and stack_needs, then continue Design."
)
LOOP_FOLDERS = (
    "1_finalize_module_plan", "2_features", "3_tasks", "4_build_task",
    "5_validate_feature", "6_validate_module", "7_user_check", "8_tidy_up",
)
DESIGN_FOLDERS = ("1_user_flows", "2_high_level_architecture", "3_modules_and_interfaces", "4_api_and_schemas", "5_ui_and_ux", "6_roadmap")
DESIGN_STEPS = tuple(f"2.{n}" for n in range(1, 7))
DESIGN_GOES_ON = "Go on with the design here. What is decided so far is in overlord/docs/design-record.md."
STEPS = {
    **{step: (f"2_architecture_and_planning/{name}", DESIGN_GOES_ON) for step, name in zip(DESIGN_STEPS, DESIGN_FOLDERS)},
    "2.6": ("2_architecture_and_planning/6_roadmap", DESIGN_REVIEW),
    "2.7": (
        "2_architecture_and_planning/7_set_up_project",
        "Build the launch entry point. Pass a bounded startup check with overlord_check, kind startup, to start Stage 3.",
    ),
    **{f"3.{n}": (f"3_development_loop/{name}", "") for n, name in enumerate(LOOP_FOLDERS, 1)},
    "4.1": (
        "4_finalization/1_full_test_suite",
        "Read Stage 4. Run the full behavioral suite with overlord_check, then checkpoint testing with check_id.",
    ),
    "4.2": (
        "4_finalization/2_fix_and_retest",
        "Fix the failure, rerun the same command with overlord_check, then checkpoint testing.",
    ),
    "4.3": (
        "4_finalization/3_validate_against_scope",
        "Exercise the accepted user scenarios with overlord_check. Record each criterion and checkpoint validation with the current check_id.",
    ),
    "5.1": (
        "5_handoff_and_deployment/1_prepare_deliverable",
        "Verify the documented local run with overlord_check. Checkpoint handoff with its check_id, run instructions, and limits.",
    ),
}
# phase: (stage, next step on pass, doc, substeps completed on pass, completes stage)
PHASES = {
    "testing": ("4", "4.3", "test-results.md", ("4.1", "4.2"), False),
    "validation": ("4", "5.1", "validation-results.md", ("4.3",), True),
    "handoff": ("5", None, "handoff.md", ("5.1", "5.2", "5.3"), True),
}
FAILED_STEP = {"testing": "4.2", "validation": "4.3", "handoff": "5.1"}


def _move(text, step, decision, action=None):
    location, default = STEPS[step] if step else (None, "Workflow complete.")
    return _edit_section(text, "## Resume Cursor", _field_changes({
        "Current step and substep": step or "5.3",
        "Step file": f"overlord/{location}/skills.md" if location else "",
        "Status": "Active" if step else "Complete",
        "Last confirmed decision": decision,
        "Next action": action or default,
    }))


def _roadmap(path):
    doc = _project_doc(path, "roadmap.md")
    rm = Roadmap.parse(doc.read_text(encoding="utf-8"))
    rm.approvals = assignments.approvals(path)
    rm.limits = limits.read(path.parent.parent.parent)
    rm.planner_tests = True  # the planner writes a module's tests before any of its code, also as the same model
    try:
        rows = assignments.read(path)
        rm.apart = not assignments.goes_on(rows, "3.4-test", "3.4-code")
    except ValueError:
        pass  # a broken table is shown with the step
    root = path.parent.parent.parent
    rm.unhunted = lambda module: _unhunted(root, rm, module)
    rm.hunting = lambda module, action: _hunting(path, rm, module, action)
    rm.unmerged = lambda module: _unmerged(root, module)
    rm.drift = lambda module: _drift(path, rm, module)
    rm.deviation = lambda module: _deviation(path, rm, module)
    rm.unsecured = lambda module: _unsecured(path, module)
    rm.unproven = lambda module: _unproven(path, rm, module)
    rm.over_budget = lambda module: _over_budget(path, rm, module)
    rm.removed = lambda module, checks: lost if (lost := _removed(root, rm, module, checks)) and not (_lines(root) and _own_module(root) != module) else ""  # another branch has other tests; git is asked last, for it is slow
    rm.left_out = lambda: _out_of_git(root)
    rm.parallel_on = _wants_parallel(root) and not rm.left_out()
    if (own := _own_module(root)) in rm.items:
        rm.focus = own  # a module's branch builds that module, whatever else is open
    _look_beside(path, rm)
    try:
        design = _design(path).read_text(encoding="utf-8")
        rm.visual = visual_interface(design, _project_fields(path.read_text(encoding="utf-8"))["stack"] or "")
    except (OSError, ValueError, KeyError):
        pass  # without a design nobody can tell
    return doc, rm


OF_MODULE = re.compile(r"m(\d+)(?!\d)(?!-fix|-tidy)", re.I)  # a branch on which a module is built


@functools.lru_cache(maxsize=None)
def _beside(root):
    """What git knows of the branches of modules, asked once for each command: ({module: (its branch, the other folder that it is open in)},
    {module: its branch} of those with commits that dev lacks, the modules that dev itself says are signed off, the modules that only the server has a branch of)."""
    if not (lines := _lines(root)):
        return {}, {}, set(), set()
    there, (now, _, dev, _, known) = {}, lines
    for line in (_git(root, "for-each-ref", "--format=%(HEAD)%00%(refname:short)%00%(worktreepath)", "refs/heads") or "").splitlines():
        here, name, place = line.split("\0")
        if here != "*" and (found := OF_MODULE.match(name)):
            there[f"M{found[1]}"] = name, place if place and (Path(place) / ".git").exists() else ""
    names = {**{module: name for module, (name, _) in there.items()}, **({f"M{found[1]}": now} if (found := OF_MODULE.match(now)) else {})}
    server = {f"M{found[1]}" for name in known if (found := OF_MODULE.match(name))} - names.keys()
    if not names:
        return there, {}, set(), server
    copies = _copies_of_dev(root)
    lacks = [set((_git(root, "for-each-ref", "--format=%(refname:short)", f"--no-merged={one}", "refs/heads") or "").split()) for one in copies]
    signed = set() if _out_of_git(root) else {m.id for one in copies for m in _board(root, one).modules() if "signoff" in m.fields}
    return there, {module: name for module, name in names.items() if lacks and all(name in one for one in lacks)}, signed, server


@functools.lru_cache(maxsize=None)
def _loose(root, module):
    """The branch of a finished module while dev lacks its work, or ""."""
    _, lacks, signed, _ = _beside(root)
    return "" if module in signed or module not in lacks or _went_in(root, lacks[module], _lines(root)[2]) else lacks[module]


def _forget():
    """Git may say something else now."""
    global _soon
    _soon = None
    for kept in (_beside, _loose, _unmerged, _on_github):
        kept.cache_clear()


def _board(root, branch, place=None):
    """The roadmap of a branch: as it stands in the folder where it is open, or as last committed. An empty one when it has none, or a broken one."""
    try:
        return Roadmap.parse((place / merging.BOARD).read_text(encoding="utf-8") if place else (_git(root, "show", f"{branch}:./{merging.BOARD}") or "").replace("\r\n", "\n"))
    except (OSError, ValueError):
        return Roadmap.parse("")


def _look_beside(path, rm):
    """Tell a roadmap about the other modules: which are in dev, which wait on a branch of their own, and which somebody else has."""
    root = _root(path)

    def loose(module):
        """The branch of a finished module that still has to go into dev, or "". One from before v0.21 counts as merged, and so does one of which the user said so."""
        return "" if "merged" in rm.items[module].fields or not _begun_since(path, module, (0, 21, 0)) else _loose(root, module)

    @functools.lru_cache(maxsize=None)
    def others():
        there, lacks, signed, _ = _beside(root)
        found, within = {}, ""
        for module, (name, place) in {} if not there or _out_of_git(root) else there.items():
            if module in rm.items and module not in signed and module != rm.focus and (place or lacks.get(module) == name):
                within = within or (_git(root, "rev-parse", "--show-prefix") or "").strip() or "."
                one = _board(root, name, Path(place) / within if place else None)
                if module in one.items:
                    one.in_dev, one.branch, found[module] = rm.in_dev, name, one
        return found

    def away(module):
        if module in others() and ("signoff" in others()[module].items[module].fields or roadmap.idle(others()[module], module)):
            return "waits"
        there, _, signed, server = _beside(root)
        return "elsewhere" if module in signed or module in server or there.get(module, ("", ""))[1] else ""

    def merges():
        """Those that wait for the user: their yes, or their word that it is done when nothing here can tell."""
        asks = lambda name: not _branch_settings(root)[0] or not _remote(root) or _on_github(root, name, _tip(root, name), _lines(root)[2])[1]  # noqa: E731
        return {module: name for module in _beside(root)[1] if module in rm.items and "signoff" in others().get(module, rm).items[module].fields
                and (name := loose(module)) and asks(name)}

    def lacks(branch):
        dev = _lines(root)[2]
        # What came into dev since can be this work, squashed, and changed again by a later module: then the user knows better than git.
        return (f"Git shows that {dev} lacks work of {branch}: merge it, or bring {dev} up to date (git fetch). A branch whose work nobody needs can be deleted."
                if not any(_holds(root, one, branch) is not False or _git(root, "rev-list", "-n1", one, f"^refs/heads/{branch}") for one in _copies_of_dev(root)) else "")

    rm.in_dev = lambda module: module in _beside(root)[2] or module in rm.items and "signoff" in rm.items[module].fields and not loose(module)
    rm.others, rm.away, rm.merges, rm.lacks = others, away, merges, lacks


def _wants_parallel(root):
    try:
        return json.loads((root / BRANCH_CONFIG).read_text(encoding="utf-8")).get("parallel_modules") is True
    except (OSError, ValueError, AttributeError):
        return False


def _in_git(root):
    """Whether the project's commits hold Overlord, and why no modules are built in parallel although the user turned that on."""
    out = _out_of_git(root)
    return {"overlord_in_git": not out, **({"parallel_off": PARALLEL_OFF} if out and _wants_parallel(root) else {})}


def _current_module(rm, checks):
    """ID of the module the loop is on, or "" once every module is signed off."""
    return rm.module_of(roadmap.position(rm, checks)[1])


def _workable(rm, checks, item):
    """The module that `item` has to be in to be checked and gated now: the current one, or its own when that is the module of this branch,
    or waits and no branch says otherwise."""
    own = rm.module_of(item) if item in rm.items else ""
    return own if own and (own == rm.focus or not rm.focus and roadmap.waited(rm, own)) else _current_module(rm, checks)


def _astray(root, rm, item, step):
    """Why nothing of an item is checked or gated here, or "": this is the branch of another module."""
    own = rm.module_of(item) if item in rm.items else ""
    return _branch(root, rm, item, step) if own and rm.focus and own != rm.focus else ""


def _on_its_branch(root, rm, item):
    """Where to go for an item whose module waits on a branch of its own, or ""."""
    own = rm.module_of(item) if item in rm.items else ""
    if not own or own == rm.focus or not (own in rm.others() or rm.focus and roadmap.waited(rm, own)):
        return ""
    there = rm.others()[own].branch if own in rm.others() else _made_for(own.lower(), (_lines(root) or ("",) * 3 + (set(),))[3], set())
    place = _elsewhere(root, rm.items[own])
    keep = "" if own in rm.others() else f" `work.py wait --id {item} --outcome passed --markdown \"<their answer>\"` keeps an answer of the user until then."
    return f"{own} waits on its own branch. Finish the task that you are on and commit it, then " + (
        f"go on in {cleanup._short(root, Path(place))}." if place else f"`git switch {there or own.lower()}` and run this there.") + keep


def _in_module(item, module):
    return bool(module) and (item == module or item.startswith(module + "."))


def _module_logs(path):
    """Per-module Stage 3 check logs (docs/checks/<module id>.md) in module order."""
    folder = path.parent.parent / "docs" / "checks"
    if folder.is_symlink() or not folder.is_dir():
        return []
    logs = [f for f in folder.glob("*.md")
            if re.fullmatch(r"M\d+|\d+(?:\.\d+){1,2}", f.stem) and f.is_file() and not f.is_symlink()]
    return sorted(logs, key=lambda f: tuple(map(int, f.stem.lstrip("M").split("."))))


def _module_log(path, module, kind="checks", title="Checks for module"):
    """The check log of one module, or another of its logs, created on first use."""
    workflow = path.parent.parent
    folder = workflow / "docs" / kind
    if folder.is_symlink() or workflow not in folder.resolve().parents:
        raise ValueError(f"overlord/docs/{kind} must be a regular folder inside the project.")
    folder.mkdir(exist_ok=True)
    log = folder / f"{module}.md"
    if log.is_symlink():
        raise ValueError(f"{kind}/{module}.md must be a regular file.")
    if not log.exists():
        durable.write(log, f"# {title} {module}\n")
    return log


def _log_checks(text, *, recent=False):
    """The records of one log in order, each with its full file list.

    A record may hold only what differs from an earlier one, its `base`. Without that base it is left out:
    an incomplete record is no evidence. `recent` drops records from before the last release mark.
    """
    found, known = [], {}
    for raw, release in re.findall(LOG_MARKS, text, re.M):
        if release:
            found = [] if recent else found
            continue
        try:
            entry = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        if "base" in entry:
            base, dropped = known.get(entry.pop("base")), entry.pop("dropped", [])
            if not base or not isinstance(entry.get("files"), dict):
                continue
            entry["files"] = {**{n: h for n, h in base["files"].items() if n not in dropped}, **entry["files"]}
        if isinstance(entry.get("files"), dict):
            known[entry["id"]] = entry
        found.append(private.restore(entry))
    return found


def _packed(evidence, earlier):
    """`evidence` with only the hashes that differ from the most similar earlier record of its log."""
    files, best = evidence["files"], None
    for record in earlier:
        old = record.get("files")
        if not isinstance(old, dict) or record.get("hash") != evidence.get("hash"):
            continue
        changed = {name: digest for name, digest in files.items() if old.get(name) != digest}
        dropped = [name for name in old if name not in files]
        if best is None or len(changed) + len(dropped) <= len(best[1]) + len(best[2]):
            best = record["id"], changed, dropped
    if best is None or len(best[1]) + len(best[2]) >= len(files):
        return evidence
    return {**evidence, "base": best[0], "files": best[1], "dropped": best[2]}


def _metadata(evidence):
    return json.dumps(private.record(evidence), separators=(",", ":")).replace("--", r"\u002d\u002d")


def _alike(one, other, recent=False):
    """Whether two texts of a log hold the same records, however they write the home folder."""
    return [list(map(_metadata, _log_checks(text, recent=recent))) for text in (one, other)]


def _redact(path, text, dry):
    """Put ~ for the home folder in the records a project has already. Returns {file: how often}, and the settings that hold it and stay."""
    workflow, root = path.parent.parent, _root(path)
    docs, files, left = workflow / "docs", {}, []
    design, board, plan = (docs / name for name in ("design-record.md", "roadmap.md", PLAN))
    joined = lambda: spec.read(design) + spec.read(board)  # noqa: E731
    shown = [given for given in (None, joined) if spec.exists(root) and design.is_file() and board.is_file() and _was_shown(text, path, given and given())]
    stamp = REVIEW_STAMP.search(spec.read(design)) if design.is_file() and plan.is_file() else None
    stamped = stamp and _stamp(docs) == stamp[1]

    def flagged(match):  # the command of a check says where its ~ is the home folder
        try:
            entry = json.loads(match[1])
        except json.JSONDecodeError:
            return match[0]
        return f"<!-- overlord-check {_metadata(entry)} -->" if isinstance(entry, dict) else match[0]

    for file in [*sorted(docs.rglob("*")), path.with_name("graph.md"), workflow / "_config" / "assignments.md", path]:
        if not file.is_file() or file.is_symlink() or not file.resolve().is_relative_to(root):
            continue
        try:
            old = file.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue  # a picture
        if "\0" in old or not (found := private.count(old)):
            continue
        name = file.relative_to(root).as_posix()
        new = private.clean(re.sub(CHECK_EVIDENCE.replace("$", r"(?=\r?$)"), flagged, old, flags=re.M))
        before, after = _alike(old.replace("\r\n", "\n"), new.replace("\r\n", "\n"))
        if before != after:
            left.append(name)
            continue
        files[name] = found
        if not dry:
            _atomic_write(file, new, exact=True)
    if not dry:
        if stamped and _stamp(docs) != stamp[1]:
            _atomic_write(design, spec.like(design, spec.read(design).replace(stamp[1], _stamp(docs))))
        if shown:
            _atomic_write(path, spec.like(path, _show(path.read_text(encoding="utf-8"), path, shown[0] and shown[0]())))
    left += [file.relative_to(root).as_posix() for file in sorted((workflow / "_config").glob("*.json")) if private.count(spec.read(file))]
    return {"files": files, **({"left_alone": left} if left else {}), **({} if _out_of_git(root) else {"history": "Git's history still holds the old text. Only rewriting the history removes it there, "
            "which changes every commit since. The user decides about that."})}


def _stamp(docs):
    try:
        return review_digest(docs)
    except (OSError, ValueError):
        return ""


def _compact(path):
    """Store the records of every log as _packed would have. A log whose records would differ stays as it is."""
    before = after = 0
    kept = []
    for log in [_project_doc(path, "test-results.md"), *_module_logs(path)]:
        text = log.read_text(encoding="utf-8")
        full, earlier = {record["id"]: record for record in _log_checks(text)}, []

        def pack(match):
            try:
                record = full.get(json.loads(match[1]).get("id"))
            except (AttributeError, json.JSONDecodeError):
                record = None
            if not record or not isinstance(record.get("files"), dict):
                return match[0]
            packed = _packed(record, earlier)
            earlier.append(record)
            return f"<!-- overlord-check {_metadata(packed)} -->"

        shorter = re.sub(CHECK_EVIDENCE, pack, text, flags=re.M)
        before += len(text.encode("utf-8"))
        if any(one != other for one, other in (_alike(shorter, text), _alike(shorter, text, recent=True))):
            kept.append(log.name)
            shorter = text
        elif len(shorter) < len(text):
            _atomic_write(log, shorter)
        after += len(min(text, shorter, key=len).encode("utf-8"))
    return {"bytes_before": before, "bytes_after": after, **({"left_alone": kept} if kept else {})}


def _checks(path, *, recent=False, timed=False):
    """Every check record that has an id, oldest first, whatever log it is in: test-results.md (setup, Stages 4 and 5) or that of a module.
    `recent` drops test-results.md records from before the current release. `timed`: [(when it ended, record)]."""
    logs = [_log_checks(_project_doc(path, "test-results.md").read_text(encoding="utf-8"), recent=recent), *(_log_checks(log.read_text(encoding="utf-8")) for log in _module_logs(path))]
    if sum(map(bool, logs)) < 2 and not timed:
        return [c for log in logs for c in log]
    ended = lambda c: c.get("at") or c.get("finished_at_ns", 0) / 1e9  # noqa: E731: the second is of a project that repaired v0.25.0 itself
    when, rows = _commit_times(_root(path), {c["commit"] for log in logs for c in log if c.get("commit") and not ended(c)}), []
    for log in logs:
        last = 0  # a log is in order itself
        for c in log:
            last = max(last, ended(c) or when.get(c.get("commit"), 0))
            rows.append((last, c))
    rows.sort(key=lambda row: row[0])
    return rows if timed else [c for _, c in rows]


def _now(path):
    """The time for a new check: after every other one, also when a clock was wrong, here or on the computer that they come from."""
    newest = max((at for at, _ in _checks(path, timed=True)), default=0)
    return round(max(time.time(), newest + 0.01), 2)


_times = {}


def _commit_times(root, commits):
    """{commit: when it was made}, as far as git still has them. A check from before v0.26.0 names no time, but the commit on which it ran."""
    asked = sorted(one for one in commits if (root, one) not in _times)
    for at in range(0, len(asked), 500):
        part = asked[at:at + 500]
        found = dict(reversed(line.split()) for line in (_git(root, "rev-list", "--no-walk=unsorted", "--timestamp", "--ignore-missing", *part) or "").splitlines())
        _times.update({(root, one): next((int(when) for name, when in found.items() if name.startswith(one)), 0) for one in part})
    return {one: _times[root, one] for one in commits}


def _limits(path, seconds):
    """(time limit, silence that ends a run), in seconds or None. A limit that the caller gives is the only one. A wrong setting is said here, before anything runs."""
    project_files.share(_root(path))
    project_files.records(_root(path), strict=True)
    if seconds is None:
        return None, project_files.silence(_root(path))
    if type(seconds) is not int or seconds < 1:
        raise ValueError("--timeout is a whole number of seconds from 1. Without it a run has no time limit.")
    return seconds, None


def _session(text):
    start, end = _section(text, "## Resume Cursor")
    return _read_field(text[start:end], "Session type")


def _phase(step):
    # Testing (4.1/4.2) and validation (4.3) each need their own check evidence.
    return step if step == "4.3" else step.split(".")[0]


def _in_scope(path):
    """The requirements of this release, a row each: section 3 of the specification, or the accepted scope of a project without one."""
    if spec.exists(_root(path)):
        return "\n".join(f"- {i}: {r.text}\n  - Check: {r.check}" for i, r in spec.in_scope(spec.read(spec.file(_root(path)))).items())
    return _project_doc(path, "scope-and-acceptance.md").read_text(encoding="utf-8").partition("## In Scope")[2].partition("## Deferred")[0].strip()


def _scope(path):
    selected = _in_scope(path)
    if not re.search(r"^- [A-Z]+-\d+:", selected, re.M):
        raise ValueError("Approve requirements and first-version scope before starting design.")
    return selected


def _stack_defaults(path):
    return json.loads(path.with_name("stack-defaults.json").read_text(encoding="utf-8"))


def _propose_stack(path, needs):
    defaults = _stack_defaults(path)
    if any(need not in defaults for need in needs):
        raise ValueError("Choose stack_needs from " + ", ".join(defaults) + ".")
    return ", ".join(dict.fromkeys(
        technology for need, technologies in defaults.items() if need in needs
        for technology in technologies
    ))


def _design(path):
    return _project_doc(path, "design-record.md")


def _design_body(markdown):
    body = markdown.strip()
    title, _, rest = body.partition("\n")
    return rest.strip() if title.strip() == "# Design Record" else body


def _launch_conflict(markdown):
    """Reject direct launch commands that demonstrably disagree with the design."""
    labels = re.findall(r"(?im)^\s*(?:[-*]\s*)?\**(entry point|working directory|launch command)\**:\**[ \t]*`?([^`\n]+)", markdown)
    fields = {key.lower(): value.strip() for key, value in labels}
    if not fields.get("entry point") or not fields.get("launch command"):
        return None
    entry = PurePosixPath(fields["entry point"])
    cwd = PurePosixPath(fields.get("working directory", "."))
    try:
        args = shlex.split(fields["launch command"])
    except ValueError:
        return "Use balanced quotes in the launch command."
    if len(args) < 2:
        return None
    if args[0] == "cd" and cwd != PurePosixPath(".") and PurePosixPath(args[1]) == cwd:
        return "The command already runs in the working directory. Remove the repeated cd and name the actual launcher."
    runner = PurePosixPath(args[0]).name
    direct = {"python": ".py", "python3": ".py", "ruby": ".rb", "php": ".php", "bash": ".sh", "sh": ".sh"}
    expected = None
    if runner in direct and args[1].endswith(direct[runner]):
        expected = cwd / args[1]
    elif args[:3] in (["python", "-m", "uvicorn"], ["python3", "-m", "uvicorn"]) or runner == "uvicorn":
        target = args[1] if runner == "uvicorn" else (args[3] if len(args) > 3 else "")
        if re.fullmatch(r"[\w.]+:\w+", target) and "--app-dir" not in args:
            module = target.partition(":")[0].replace(".", "/")
            if entry != cwd / module / "__init__.py":
                expected = cwd / (module + ".py")
    if expected and entry != expected and ".." not in expected.parts and not expected.is_absolute() and expected.parts[0] != "~":
        if expected.relative_to(cwd) == entry:
            return f"The command already names {entry} relative to the workspace. Set Working directory: `.` and keep the same command."
        return f"The command launches {expected} from {cwd}, but Entry point names {entry}. Use one matching path and command."
    return None


def _design_parts(markdown):
    body = _design_body(markdown)
    first, _, rest = body.partition("\n")
    if first.startswith(STACK_PREFIX):
        return rest.strip(), first.removeprefix(STACK_PREFIX).strip()
    return body, ""


def _design_text(body, proposed):
    parts = ["# Design Record"]
    if proposed:
        parts.append(STACK_PREFIX + proposed)
    if body:
        parts.append(body)
    return "\n\n".join(parts) + "\n"


def _project_fields(text):
    start, end = _section(text, "### Project Info")
    return {field: _read_field(text[start:end], label) for field, label in BRIEF_FIELDS.items()}


def _requires_checks(text):
    return CHECK_GATE in text.splitlines() and _session(text) in CHECKED_SESSIONS


def _pending(text, path, *, include_context=False):
    result = _read_cursor(text, path)
    step = result["step"]
    if result["next_action"]:
        result["next_action"] = result["next_action"].replace("overlord_work check", "overlord_check")
    if step == DESIGN_REVIEW_STEP and result["next_action"] == DESIGN_REVIEW:
        result["design_file"] = "overlord/docs/design-record.md"
        if spec.exists(_root(path)):
            result["specification"] = spec.file("").as_posix()
            result["next_action"] = DESIGN_REVIEW.replace("overlord/", "docs/specification.md, overlord/docs/roadmap.md and overlord/", 1)
        if include_context:
            body, stack = _design_parts(_design(path).read_text(encoding="utf-8"))
            if REVIEW_STAMP.search(body):
                result["ui_plan_file"] = "docs/style-guide.md" if STYLE_LINK in body else f"overlord/docs/{PLAN}"
                if STYLE_LINK in body:
                    result["look_files"] = [f"overlord/docs/look/{one.name}" for one in directions(_design(path).parent, body)]
            if stack and not _project_fields(text)["stack"]:
                result["proposed_stack"] = stack
    elif step in DESIGN_STEPS and result["status"] == "Active":
        read, goes_on = (SPEC_READ, SPEC_READ) if spec.exists(_root(path)) else (DESIGN_READ, DESIGN_GOES_ON + " Then call overlord_work save_design.")
        result["next_action"] = read if step == "2.1" else goes_on
        if following := _next_owner(path, step):
            result["next_action"] = result["next_action"].rpartition(" Then ")[0].replace(SPEC_STYLE, "" if following <= "2.5" else SPEC_STYLE) + (
                f" {_belongs(path, step, following)}: finish what comes before it, save it with "
                f"`work.py design_step --step {following} --markdown-file PATH`, and hand over.{_why_not_stay(path, step, following)}")
        if include_context:
            result["project"] = _project_fields(text)
            if not result["project"]["stack"]:
                _, proposed = _design_parts(_design(path).read_text(encoding="utf-8"))
                if proposed:
                    result["proposed_stack"] = proposed
                else:
                    result["stack_defaults"] = _stack_defaults(path)
                    result["next_action"] = PROPOSE_STACK
    elif step == SETUP_STEP and result["status"] == "Active":
        stack = _project_fields(text)["stack"]
        if stack:
            result["confirmed_stack"] = stack
        if include_context and _requires_checks(text):
            result["project_brief"] = _project_fields(text)
            result["design_record"] = _design_parts(_design(path).read_text(encoding="utf-8"))[0]
    if include_context and result["status"] == "Active" and step in (*DESIGN_STEPS, SETUP_STEP, "4.3"):
        try:
            result["accepted_scope"] = _in_scope(path)
        except (OSError, ValueError) as error:
            result["accepted_scope"] = str(error)
    if step and step[0] in "45" and result["status"] == "Active":
        # A repair that was added to a finished module comes before the rest of the release.
        try:
            rm = _roadmap(path)[1]
            found, item, _ = roadmap.position(rm, _checks(path))
            if looks := [one for one in roadmap.waiting(rm) if one["for"] == "look"]:
                result["waiting"] = looks
                if step[0] == "5":
                    result["next_action"] = f"{result['next_action'] or ''} Before anything goes live: {roadmap.unseen(rm)}"
            step = found if rm.named and item and "signoff" in rm.items[rm.module_of(item)].fields else step
            if step[0] in "45" and (due := next((m.id for m in rm.modules() if CHECK_DUE in m.fields), "")):  # it is no step of its own here, and the stage says nothing of it
                result["next_action"] = _hunting(path, rm, due, _check_again(due))
        except (OSError, ValueError):
            pass  # the step itself reports a broken roadmap
    if step and step.startswith("3.") and result["status"] == "Active":
        # Inside Stage 3 the roadmap, not the saved cursor, says which loop step applies.
        rm = _roadmap(path)[1]
        step, item, action = roadmap.position(rm, _checks(path))
        result.update(step=step, step_file=f"overlord/{STEPS[step][0]}/skills.md",
                      next_action=action if rm.named else roadmap.OLD_NUMBERS, item=item, version=rm.version)
        root, module = _root(path), rm.module_of(item)
        if rm.named and item and not rm.blocked and (place := _elsewhere(root, rm.items[module])):  # no item: every module is signed off
            result.update(_built_elsewhere(root, rm, module, place))
        elif item and module == rm.focus and (there := roadmap.arrived(rm, item)) and _ahead(root, _lines(root)[2]):
            result["next_action"] = f"Run work.py merge first: {there} is in dev, and this branch lacks it. Then: {result['next_action']}"
        if rm.blocked:
            result["blocked"] = True
            if home := _home(root):
                result.update(go_on_in=home, next_action=f"{result['next_action']} Other work may be left in {cleanup._short(root, Path(home))}: say resume there.")
        elif not (item == module and module in rm.merges()) and (advice := _branch(root, rm, item, step)):
            result["branch"] = advice
        if listed := roadmap.waiting(rm):
            result["waiting"] = listed
        if include_context:
            # The current module in full and one line per other module: enough to work from.
            result["roadmap_slice"] = rm.slice(rm.module_of(item))
            if found := _covered(path, rm, rm.module_of(item)):
                result["requirements"] = found
            if step == "3.7" and (made := _own_decisions(path, rm.module_of(item))):
                result["deviations"] = made  # for the summary
            try:
                if spec.tokens_stale(_root(path)):
                    result["tokens_note"] = (
                        f"docs/style-guide.md and {spec.TOKENS} differ. A value that somebody changed in the second goes into the first. Then run work.py style, before code uses the values.")
            except ValueError as error:
                result["tokens_note"] = f"docs/style-guide.md cannot be read: {error}"
    if step and (step == SETUP_STEP or step[0] in "345") and result["status"] == "Active":
        if _requires_checks(text):
            result["verification_required"] = True
        if include_context and (note := _unaccepted(path)):
            result["requirements_note"] = note
        if include_context:
            latest = _latest_check(path, step)
            if latest:
                result["latest_check"] = {
                    "check_id": latest["id"], "command": latest["command"],
                    "cwd": latest["cwd"], "exit_code": latest["exit_code"],
                    "kind": latest["kind"], "passed": latest["passed"],
                    "files": latest.get("inputs") or list(latest["files"]), **_own_limit(latest),
                }
                if not latest["passed"]:
                    result["latest_check"]["output"] = latest.get("output_tail", "")
                    if step[0] != "3":  # a red check is expected in the loop; position() already says what's next
                        result["next_action"] = "Fix the latest failure, then rerun latest_check with overlord_check."
            elif step[0] in "45":
                prior = _latest_check(path, {"4.3": "4.1", "5": "4.3"}[_phase(step)]) if _phase(step) != "4" else None  # the modules ran only their own tests
                if prior and prior["passed"] and prior["kind"] == "behavior":
                    result["suggested_check"] = {
                        "command": prior["command"], "cwd": prior["cwd"], "kind": prior["kind"],
                        "files": prior.get("inputs") or list(prior["files"]), **_own_limit(prior),
                    }
    result.pop("question", None)
    if due := _update_due(path, result):
        for held in ("branch", "blocked", "go_on_in"):  # the update is done first, and the next resume says them again
            result.pop(held, None)
        result.update(update_due=due, next_action=due)
    return result if "built_in" in result else _assigned(path, result)


def _own_limit(check):
    """The limit that the caller gave a check, for its repetition. `timeout_seconds` in records from before v0.14.1 was mostly Overlord's own and counts no more."""
    return {"timeout_seconds": check["timeout"]} if check.get("timeout") else {}


def _covers(module):
    return [i.strip().upper() for i in module.fields.get("covers", "").split(",") if i.strip() and i.strip().lower() != "none"]


def _covered(path, rm, module):
    """The requirements that a module has to meet, with their checks, from the specification."""
    root = _root(path)
    if not module or not spec.exists(root):
        return []
    try:
        now, later = spec.requirements(spec.read(spec.file(root)))
    except ValueError as error:
        return [str(error)]
    known = {i: r for i, r in {**spec.finished(root), **now}.items() if i not in later}
    return [f"{i}: {known[i].text} Check: {known[i].check}" + (" (An agent proposed it: it never overrules what the user has or said.)" if known[i].proposed else "")
            for i in _covers(rm.items[module]) if i in known]


NOT_CODE = ("overlord/", "docs/", ".opencode/", ".claude/", ".agents/", "node_modules/", ".git/")
SOURCE = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".rs", ".go", ".java", ".kt", ".kts", ".swift", ".c", ".h",
          ".cc", ".cpp", ".hpp", ".cxx", ".cs", ".fs", ".rb", ".php", ".lua", ".dart", ".scala", ".zig", ".ex", ".exs", ".erl", ".hs", ".ml",
          ".m", ".mm", ".sh", ".ps1", ".sql", ".html", ".css", ".scss", ".gd", ".glsl", ".hlsl", ".wgsl"}
CITES_SINCE = (0, 12, 12)  # modules that began before keep the rules they began with


def _overlord_version(path):
    """(0, 12, 12) from the greeting in agent.md, or (0,)."""
    try:
        found = re.search(r"Overlord v(\d+)\.(\d+)\.(\d+)", (path.parent.parent / "agent.md").read_text(encoding="utf-8"))
    except OSError:
        return (0,)
    return tuple(map(int, found.groups())) if found else (0,)


def _unsecured(path, module):
    """Whether a module still needs its access and data review: none written, and the module began on v0.12.16 or later."""
    report = path.parent.parent / "docs" / "security" / f"{module}.md"
    if report.is_file() and report.read_text(encoding="utf-8").strip():
        return False
    return _begun_since(path, module, (0, 12, 16))


def _pipeline_problem(path, when=None, again=""):
    """Why the work may not pass: a step of the project's pipeline fails. "" when it passes or there is none. A module gate runs only the
    quick module steps; Stage 4 and a tidying up that the user skips run all. Steps whose inputs did not change since they passed are not run again, and with the same `again` only the
    test files that failed."""
    try:
        if not pipeline.steps(_root(path)):
            return ""
        with _announce(path, "python3 overlord/tooling/pipeline.py", None) as running:
            result = pipeline.run(_root(path), when=when, again=again, say=lambda text: _progress(path, running, text))
    except (OSError, ValueError) as error:
        return f"The pipeline cannot run: {error}"
    failed = next((s for s in result["steps"] if s["result"] == "failed"), None)
    if not failed:
        return ""
    why, shown = failed.get("error"), failed.get("output")
    return (f"The pipeline failed at {failed['name']}{f' ({why})' if why else ''}. Repair it, and try it with python3 overlord/tooling/pipeline.py."
            + (f" The end of its output:\n{shown}" if shown else ""))


@functools.lru_cache(maxsize=None)
def _tool_version(runner):
    """What `<runner> --version` prints first, or "": evidence names the tools it ran with. Only known runners: a project's
    own script is never started just to ask it."""
    if not re.fullmatch(r"(?:python[\d.]*|py|node|npm|npx|pnpm|yarn|bun|deno|cargo|go|dotnet|java|mvn|gradle|pytest|ruby|php|cmake|ctest|make)(?:\.exe|\.cmd|\.bat)?",
                        Path(runner).name.lower()):
        return ""
    try:
        done = subprocess.run([runner, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (done.stdout or done.stderr).strip().splitlines()[0][:80] if done.returncode == 0 and (done.stdout or done.stderr).strip() else ""


def _cites_apply(path, module):
    """Whether a module is held to citing requirements: its first check ran on v0.12.12 or later, or it has none yet.
    A module that was under way when the project updated goes on as it began."""
    return _begun_since(path, module, CITES_SINCE)


def _begun_since(path, module, version):
    """Whether a module's first check ran on this version of Overlord or a later one, or it has no check yet."""
    first = next((c for c in _checks(path) if c.get("item") == module or str(c.get("item", "")).startswith(module + ".")), None)
    if first is None:
        return True
    return tuple(int(n) for n in str(first.get("overlord", "0")).split(".") if n.isdigit()) >= version


def _cited(root, names):
    """{requirement ID: [files]} for each `@spec FR-1` (or `@spec FR-1, NFR-2`) in these files."""
    found = {}
    for name in names:
        file = root / name
        try:
            if file.is_file() and file.stat().st_size < 1_000_000:
                for listed in CITE.findall(file.read_text(encoding="utf-8", errors="replace")):
                    for i in re.split(r"[ \t]*,[ \t]*", listed):
                        found.setdefault(i.upper(), []).append(name)
        except OSError:
            continue
    return found


def _known(root):
    """Requirement IDs of the specification, this release's and finished ones, or None without a specification."""
    if not spec.exists(root):
        return None
    return {**spec.finished(root), **spec.requirements(spec.read(spec.file(root)))[0]}


def _drift(path, rm, module):
    """Where the specification, the module's plan and its tests disagree, before any of its code: "" when they agree."""
    root = _root(path)
    known = _known(root)
    if known is None or module not in rm.items or not _cites_apply(path, module):
        return ""
    covers, problems = _covers(rm.items[module]), []
    if unknown := [i for i in covers if i not in known]:
        problems.append(f"the specification has no {', '.join(unknown)}, which {module} covers")
    plan = path.parent.parent / "docs" / "modules" / f"{module}.md"
    if plan.is_file() and (unnamed := [i for i in covers if not re.search(rf"\b{i}\b", plan.read_text(encoding="utf-8"))]):
        problems.append(f"{module}.md does not name {', '.join(unnamed)}")
    tests = sorted({t.fields["test"] for t in rm.descendants(module) if t.kind == "task" and t.fields.get("test")})
    cited = _cited(root, tests)
    waits = any(roadmap.waits(rm, i) for i in rm.descendants(module))  # its tests may not be written yet: then the gate of the module asks
    if (uncited := [i for i in covers if i not in cited]) and not waits:
        problems.append(f"no test of {module} cites {', '.join(uncited)}: put “@spec {uncited[0]}” in the test that checks it")
    if wrong := sorted({f"{name} cites {i}" for i, names in cited.items() if i not in known for name in names}):
        problems.append(f"{', '.join(wrong)}, which the specification does not have")
    if (built := spec.parts(root)) is not None and _begun_since(path, module, (0, 17, 0)):
        if "parts" not in rm.items[module].fields:
            problems.append(f"the heading of {module} in the roadmap does not say which parts of section 7 it builds: add “| parts: {next(iter(built), 'core')}”, or “| parts: none”")
        elif strange := [name for name in _parts(rm.items[module]) if name not in built]:
            problems.append(f"section 7 has no part {', '.join(strange)}, which {module} builds")
        elif why := _unproven(path, rm, module, models=True) or spec.unanswered(root):
            problems.append(why.rstrip("."))
    return "; ".join(problems)


def _parts(module):
    """The parts of section 7 that a module builds, from “| parts: jobs, api” in its heading."""
    return [name for name in spec.part_names(module.fields.get("parts", "")) if name != "none"]


def _proof_words(command):
    """The words of a command in section 14. Quotes hold words together, and a backslash is part of a path, as on Windows."""
    words = shlex.shlex(command, posix=True, punctuation_chars=False)
    words.whitespace_split, words.escape, words.commenters = True, "", ""
    try:
        return list(words)
    except ValueError:
        return [command]


# {what names the tool: (whether it is made before the code, the files that it reads)}
PROVERS = {r"\bTLA\b|\btla2tools|\bPlusCal\b|\bTLC\b": (True, (".tla", ".cfg")), r"\bKani\b": (False, (".rs",)), r"\bLean\b|\blake\b": (False, (".lean",))}


def _prover(proof, words):
    return next((of for name, of in PROVERS.items() if re.search(name, f"{proof} {' '.join(words)}", re.I)), (False, ()))


def _model(root, directory, words):
    """The files of a model: those that the command names, else all of docs/specification/models/, each with its .cfg and the modules beside it that it names."""
    named = [file for word in words[1:] for file in (directory / word, directory / f"{word}.tla") if file.suffix in (".tla", ".cfg") and file.is_file()]
    todo, found = named or sorted((root / "docs/specification/models").rglob("*.tla")), []
    while todo:
        if (file := todo.pop(0).resolve()) in found or not file.is_file() or not file.is_relative_to(root):
            continue
        found.append(file)
        if file.suffix == ".tla":
            names = re.findall(r"\w+", " ".join(re.findall(r"\bEXTENDS\b[\w\s,]+|\bINSTANCE\s+\w+", file.read_text(encoding="utf-8", errors="replace"))))
            todo += [file.with_suffix(".cfg"), *(file.with_name(f"{name}.tla") for name in names)]
    return [file.relative_to(root).as_posix() for file in found]


def _proven(path, rm, module, proof, words, directory):
    """The files that the evidence of a proof has to hold: those that its command names, and of a model its own, of any other proof the code that the checks
    of the module name, for Kani only what is written in Rust. Harnesses and Lean's own files belong to it too."""
    root = _root(path)
    named = [file.relative_to(root).as_posix() for word in words[1:] if (file := (directory / word).resolve()).is_file() and file.is_relative_to(root)]
    early, kinds = _prover(proof, words)
    if early:
        needed = _model(root, directory, words)
    else:
        last = {c["item"]: c for c in _checks(path) if module and c.get("item") and _in_module(c["item"], module) and c.get("passed") and not c.get("partial")
                and not private.same(c.get("command"), words)}
        needed = sorted({n for c in last.values() for n in c["files"] if PurePosixPath(n).suffix.lower() in SOURCE and not _is_test(rm, n) and (root / n).is_file()})
        needed = [n for n in needed if n.endswith(".rs")] if ".rs" in kinds else needed
        needed += [n for n in _project_files(root) if kinds and n.endswith(kinds) and (root / n).is_relative_to(directory)
                   and (".rs" not in kinds or b"kani::proof" in (root / n).read_bytes())]
    return [n for n in dict.fromkeys(named + needed) if n.partition("/")[0] not in WORKFLOW_ROOTS]


def _unproven(path, rm, module, models=False):
    """What to run while a proof that section 14 chose for a part of this module has not passed on the files as they are, or "". `models`: only
    those that are made before the code."""
    root = _root(path)
    if not (mine := _parts(rm.items[module])) or spec.parts(root) is None:
        return ""
    chosen, checks = spec.proofs(root), None
    for part, proof, command in ((part, *one) for part in mine for one in chosen.get(part, ())):
        words = _proof_words(command)
        early, kinds = _prover(proof, words)
        if not command or models and not early:
            continue
        checks = checks or _checks(path)
        last = next((c for c in reversed(checks) if private.same(c.get("command"), words) and not c.get("partial")), None)
        needed = _proven(path, rm, module, proof, words, root / (last or {}).get("cwd", "."))
        if last and last.get("passed"):
            changed = _changed(path, last)
            if early and needed:  # its evidence may name code too, which it does not read
                changed = [n for n in changed if n in needed or n.endswith(kinds) and not (root / n).is_file()]
            left = [n for n in needed if n not in last["files"]]
            if not changed and not left:
                continue
            why = f"is older than {_few(changed)}" if changed else f"leaves out {_few(left)}"
        else:
            why = "failed" if last else "has not run"
        some = " ".join(f"--file={shlex.quote(n)}" for n in needed[:12])
        rest = f", and with --file the other {len(needed) - 12} of the module's code files" if len(needed) > 12 else "" if needed else " with --file for the files that it reads"
        return f"The proof of {part} ({proof}) {why}. Run work.py check --id {module} --kind behavior {' '.join(f'--command={shlex.quote(word)}' for word in words)} {some}".rstrip() + f"{rest}."
    return ""


def _deviation(path, rm, module):
    """Why no code of a module may be written yet: it does not say whether it leaves the design, the entry of a deviation is missing, or
    the user has not agreed. "" when the work can go on."""
    mod, root = rm.items[module], _root(path)
    if odd := decisions.misnamed(root, module):
        return odd
    said = mod.fields.get("deviates", "")
    if not said:
        if not roadmap.ASK_DEVIATIONS or not _begun_since(path, module, (0, 12, 25)):
            return ""
        return (f"Say whether module {module} needs something that the design does not cover, or that contradicts the specification, the design record or a "
                f"decision (3.1). No: run work.py deviate --id {module} --outcome passed. Yes: first write it into {decisions.place(root)} as {decisions.following(root)}, then run the same.")
    if said.startswith("open"):
        return (f"Write the deviation of module {module} as {decisions.following(root)} into {decisions.place(root)} (3.1), correct what it changes, then run work.py "
                f"deviate --id {module} --outcome passed. What was found is in overlord/docs/reviews/{module}.md.")
    entries = [d for d in decisions.read(root) if d.module == module]
    named = set(re.findall(r"D-\d+", said))
    if odd := sorted(named ^ {d.id for d in entries}):
        return (f"The roadmap and the decisions differ about {', '.join(odd)} of module {module}. Correct the decisions, then run work.py deviate "
                f"--id {module} --outcome passed.")
    if not roadmap.light(mod) and (lacking := "; ".join(filter(None, (decisions.lacking(root, d) for d in entries)))):
        return f"Complete the deviation of module {module}: {lacking}."
    if waiting := dict.fromkeys(d.id for d in entries if d.waits):
        return f"Ask the user about {', '.join(waiting)} of module {module}. {decisions.undecided(root)}"
    return ""


def _deviate(path, rm, module, outcome, markdown):
    """Record whether a module leaves the design: without an outcome what somebody found, `passed` when all of it has its entries (or there
    is nothing), `skipped` when what was found is no deviation."""
    mod, root = rm.items.get(module), _root(path)
    if mod is None or mod.kind != "module" or "signoff" in mod.fields:
        raise ValueError("Pass --id with a module that is not signed off.")
    before = mod.fields.get("deviates", "")
    known = re.findall(r"D-\d+", before)
    if outcome not in (None, "passed", "skipped"):
        raise ValueError("deviate takes no outcome for something new, passed when its entry is written or there is nothing, and skipped when it is no deviation.")
    if odd := decisions.misnamed(root, module):
        raise ValueError(odd)
    if outcome != "passed" and not markdown.strip():
        raise ValueError("Say with --markdown what the design does not cover or what contradicts it." if not outcome else "Say with --markdown why it is no deviation.")
    if outcome is None:
        mod.fields["deviates"] = ", ".join(["open", *known])
    elif outcome == "skipped":
        if not before.startswith("open"):
            raise ValueError(f"Nobody reported a deviation of {module}.")
        mod.fields["deviates"] = ", ".join(known) or "none"
    else:
        entries = [d for d in decisions.read(root) if d.module == module]
        if before.startswith("open") and not {d.id for d in entries} - set(known):
            raise ValueError(f"There is no new entry with “Module: {module}” yet. It goes into {decisions.place(root)}. If it is no deviation after all: --outcome skipped --markdown WHY.")
        if not roadmap.light(mod) and (lacking := "; ".join(filter(None, (decisions.lacking(root, d) for d in entries)))):
            raise ValueError(lacking + ".")
        mod.fields["deviates"] = ", ".join(dict.fromkeys(d.id for d in entries)) or "none"
    if markdown.strip():
        _review_log(path, module, "deviation, " + ("no deviation after all" if outcome == "skipped" else "recorded" if outcome else "reported"), markdown)


def _own_decisions(path, module):
    """One line for each decision that a module made."""
    return [d.short for d in decisions.read(_root(path)) if d.module == module and not d.replaced_by]


def _touching(path, rm, module):
    """One line for each decision that counts for a module: its own, and those that name it or a requirement that it covers."""
    words = [module, *_covers(rm.items[module])]
    others = [d.short for d in decisions.read(_root(path)) if d.module != module and not d.replaced_by
              and any(re.search(rf"\b{re.escape(word)}\b", f"{d.title}\n{d.body}") for word in words)]
    return (_own_decisions(path, module) + others)[:12]


def _unlinked(path, rm):
    """Faults in the references between decisions, of modules that began on v0.12.25 or later."""
    made = {d.module for d in decisions.read(_root(path))} & rm.items.keys()
    return decisions.faults(_root(path), {module for module in made if _begun_since(path, module, (0, 12, 25))}) if made else []


def _uncited(path, rm, module):
    """Everything for which a module may not pass: code that builds one of its functional requirements does not cite it, or a citation resolves nowhere."""
    root = _root(path)
    known = _known(root)
    if known is None or module not in rm.items or not _cites_apply(path, module):
        return ""
    tests = {t.fields.get("test") for t in rm.items.values() if t.kind == "task"}
    files = [n for n in _project_files(root) if not n.startswith(NOT_CODE) and (PurePosixPath(n).suffix.lower() in SOURCE or n in tests)]
    in_code, problems = _cited(root, [n for n in files if n not in tests]), []
    if missing := [i for i in _covers(rm.items[module]) if i.startswith("FR-") and i not in in_code]:
        problems.append(f"No code cites {', '.join(missing)}. Put “@spec {missing[0]}” in a comment beside the code that builds it, "
                        f"so that a search for {missing[0]} finds it.")
    in_tests = _cited(root, [t.fields["test"] for t in rm.descendants(module) if t.fields.get("test")])
    if (missing := [i for i in _covers(rm.items[module]) if i not in in_tests]) and _begun_since(path, module, (0, 21, 0)):
        problems.append(f"No test of {module} cites {', '.join(missing)}: put “@spec {missing[0]}” in the test that checks it.")
    if wrong := sorted({f"{name} cites {i}" for i, names in {**in_code, **_cited(root, [n for n in files if n in tests])}.items()
                        if i not in known for name in names}):
        problems.append(f"{', '.join(wrong[:5])}, which the specification does not have. Correct the ID.")
    return " ".join(problems)


def _uncovered(path, rm, still="open "):
    """Why the modules do not add up to the requirements of this release, or "". With `still=""` a finished module counts too."""
    if not spec.exists(_root(path)):
        return ""
    text = spec.read(spec.file(_root(path)))
    known, named = {**spec.finished(_root(path)), **spec.requirements(text)[0]}, {i: m.id for m in rm.modules() for i in _covers(m)}
    if unknown := [f"{i} in {named[i]}" for i in named if i not in known]:
        return f"The specification does not have {', '.join(unknown)}."
    planned = {i for m in rm.modules() if not (still and "signoff" in m.fields) for i in _covers(m)}
    if missing := [i for i in spec.in_scope(text) if i not in planned]:
        return f"No {still}module covers {', '.join(missing)}. Add “| covers: {missing[0]}” to the heading of the module that builds it, with commas between several."
    return ""


def _taken_over(made, rows):
    """The specification with the rows of an older scope-and-acceptance.md."""
    for prefix, group in (("FR-", "functional"), ("NFR-", "quality")):
        made = spec.add(made, **{group: [(i, words, check) for i, (words, check, _) in rows.items() if i.startswith(prefix)]})
    later = [i for i, row in rows.items() if not row[2] and i in spec.requirements(made)[0]]
    return spec.put_off(made, later) if later else made


def _left_out(root, rm):
    """Which milestones of the specification the roadmap does not name, or ""."""
    section = spec._split(spec.read(spec.file(root)))[1].get(16)
    letters = re.compile(r"(?:Milestone )?([A-Z]{1,2}|Omega)\b")
    named = {m[1] for heading, _ in (*rm.milestones(), *rm.planned()) if (m := letters.match(heading))}
    missing = [row[0] for rows in spec._tables(section.body) for row in rows[1:] if (m := letters.match(row[0])) and m[1] not in named] if section else []
    return (f"The roadmap does not have {', '.join(missing)} from section 16 of the specification. Begin each row there with the letter of its milestone, and give each a heading in the roadmap, such as "
            "“## Milestone B Tickets”, with one line about what one can do when it is finished. Its modules follow when its turn comes.") if missing else ""


NOT_SHOWN = "Nothing was accepted: the user was not shown section 3 and the decisions as they are now. Show them, and after their yes run the same command again."


def _waiting_entries(root):
    """The decisions that wait for the user, in full, with those that they replace."""
    entries = decisions.read(root)
    shown = [i for d in entries if d.waits for i in (d.id, *d.replaces)]
    return [f"### {d.id} {d.title}\n{d.body}" for d in entries if d.id in shown]


def _documents(text, path, kind, to, files, outcome, markdown, approved):
    """Make, grow, check or record the reading of the specification or the style guide. Returns the new info.md and what to show."""
    root, step = _root(path), _read_cursor(text, path)["step"] or ""
    doc = spec.file(root, kind)
    early = kind == spec.SPEC and step.startswith("1.")
    if stranger := spec.stranger(root, kind):
        raise ValueError(stranger)
    spec.inside(root, doc)
    if kind == spec.SPEC and not spec.exists(root) and not (to or files or outcome) and (wait := decisions.undecided(root)):  # in the design record
        shown = {"decisions": _waiting_entries(root), "document": decisions.RECORD}
        if approved and _was_shown(text, path):
            for record in decisions.agree(root):
                _atomic_write(*record)
            return text, {"requirements_accepted": True, "document": decisions.RECORD}
        return _show(text, path), {**shown, "requirements_changed": wait, **({"error": NOT_SHOWN} if approved else {})}
    if not doc.is_file() and not to:
        ask = "" if kind == spec.STYLE or spec.REQUIRED in text.splitlines() else "Ask the user whether they want one. If not, go on without it. If they do: "
        raise ValueError(f"There is no {doc.relative_to(root).as_posix()} yet. {ask}Choose its level: --level {', '.join(spec.LEVELS)}.")
    shown = {}
    if to:
        for name in files:  # before anything is written
            spec.source(root, kind, name)
        before = spec.read(doc) if doc.is_file() else ""
        made = spec.grown(before, kind, to, _project_fields(text)["name"])
        if early and not before:  # what was drafted before the project had a specification
            draft = _draft_parts(_project_doc(path, "requirements-and-scope.md").read_text(encoding="utf-8"))
            made = spec.add(made, *([(i, words, "") for i, words in rows.items()] for rows in (draft.functional, draft.nonfunctional)))
            made = spec.put_off(made, draft.deferred) if draft.deferred else made
        elif kind == spec.SPEC and not before:  # and what was accepted before
            made = _taken_over(made, _scope_rows(spec.read(_project_doc(path, "scope-and-acceptance.md"))))
        if kind == spec.SPEC and not before:  # and what earlier releases finished, and the last one put off
            known, rows, last = spec.finished(root), {}, {}
            now = {**known, **spec.requirements(made)[0]}
            for old in sorted(root.glob("overlord/docs/releases/*/scope-and-acceptance.md"), key=lambda doc: [int(n) for n in re.findall(r"\d+", doc.parent.name)]):
                last = {i: row for i, row in _scope_rows(spec.read(old)).items() if i not in now}
                rows.update({i: f"- **{i}**: {words}" + (f"\n  - Check: {check}" if check else "") + f"\n  - Done: {old.parent.name}" for i, (words, check, ready) in last.items() if ready})
            made = _taken_over(made, {i: row for i, row in last.items() if i not in rows})
            if rows and not known:
                _atomic_write(*_finish(root, "\n".join(rows.values())))
            made = spec.with_finished(made) if known or rows else made
        if before and kind == spec.SPEC and spec.level(before) != to:
            spec.read_again(root)
        doc.parent.mkdir(exist_ok=True)
        _made(doc)
        _atomic_write(doc, spec.like(doc, made) if before else made)
        if kind == spec.SPEC and spec.REQUIRED not in text.splitlines():
            text = text.rstrip() + f"\n\n{spec.REQUIRED}\n"
    for name in files:
        spec.add_source(root, kind, name)
    part = "what" if early else "how"
    missing, hints = spec.problems(root, kind, ("what",) if early else ("what", "how", "all"))
    if outcome:
        if kind != spec.SPEC:
            raise ValueError("Only the specification has a second reader. The user looks at the style guide.")
        if outcome == "skipped" and not approved:
            raise ValueError("Only the user can leave the second reader out: --approved.")
        if not markdown.strip():
            raise ValueError("Pass what the reader found and what you did about it, or why there was no reader, with --markdown or --markdown-file.")
        if missing:
            raise ValueError("First write what is open, then let somebody read it: " + " ".join(missing[:5]))
        spec.record_review(root, part, outcome, markdown)
    if kind == spec.SPEC and missing and approved and not outcome and not early:
        shown["error"] = "Nothing was accepted: the document is not complete. " + missing[0]
    if kind == spec.SPEC and not missing:
        now, known = spec.read(doc), _accepted(_project_doc(path, "scope-and-acceptance.md")) or {}
        fresh = {i: r for i, r in spec.in_scope(now).items() if spec.accepted(now).get(i) != known.get(i)}  # what the user has not agreed to yet
        if ideas := [f"{i}: {r.text}" for i, r in fresh.items() if r.proposed]:
            shown["proposed"] = ideas
        if silent := [i for i, r in fresh.items() if not r.origin]:
            hints.append(f"{', '.join(silent[:8])} do not say whose idea they were. Write below each: “  - From: user” for what the user said or brought, or “  - From: proposed”.")
        if step == "established" and (gap := _uncovered(path, _roadmap(path)[1], still="")):  # its modules come with the route that the user chooses
            if approved and not outcome:
                raise ValueError(gap)
        elif not early and (wait := _unaccepted(path)):
            if step[:1] == "2" and step != SETUP_STEP:
                shown["requirements_changed"] = SECTION_3
            elif approved and not outcome and _was_shown(text, path):
                rm = _roadmap(path)[1]
                if gap := spec.unread(root, part) or _uncovered(path, rm, still=""):
                    raise ValueError(gap)
                _atomic_write(*_accept(path))
                for record in decisions.agree(root):
                    _atomic_write(*record)
                shown["requirements_accepted"] = True
                if step[:1] in ("4", "5"):  # what changed is built and checked before the release goes on
                    at, _, action = roadmap.position(rm, _checks(path))
                    text = _move(text, at, "The user accepted changed requirements.", action if at != "4.1" else None)
            else:
                text, shown["requirements_changed"] = _show(text, path), wait
                if entries := _waiting_entries(root):
                    shown["decisions"] = entries
                if approved and not outcome:
                    shown["error"] = NOT_SHOWN
        if spec.reviewed(root, part) == ("passed", False):
            hints.append("The text was changed after the second reader read it. Let them read larger changes again.")
        if not spec.accessible(root) and not re.search(r"^Interface:[ \t]*nonvisual", _design(path).read_text(encoding="utf-8"), re.M | re.I):
            hints.append("No requirement names a standard for accessibility. When people see a screen, propose the one in overlord/guides/accessibility.md.")
    unread = "" if kind != spec.SPEC or missing else spec.unread(root, part)
    shown.update(document=doc.relative_to(root).as_posix(), level=spec.level(spec.read(doc)), open=missing or [unread] if missing or unread else [])
    if kind == spec.SPEC and not early:
        hints += decisions.hints(root)
        if again := spec.twice(root):
            shown["said_twice"] = again
    if hints:
        shown["hints"] = hints
    if kind == spec.STYLE and not missing:
        spec.write_tokens(root)
        shown["tokens"] = spec.TOKENS
    if spec.sources(root, kind) and not missing and (gone := spec.lost(root, kind)):
        shown["not_found_again"] = {heading: [part[:160] for part in parts[:6]] + ([f"... and {len(parts) - 6} more"] if len(parts) > 6 else [])
                                    for heading, parts in list(gone.items())[:25]}
        if len(gone) > 25:
            shown["not_found_again"]["..."] = [f"{len(gone) - 25} more headings: {', '.join(list(gone)[25:])}"]
    if spec.sources(root, kind):
        now, before = spec.words(root, kind)
        shown["words"] = {"now": now, "before": before}
        if before and not missing and now > max(1.4 * before, before + 1000):
            shown["words"]["note"] = "Much longer than what it was made from. Look for what stands in two places, and leave one."
    if kind == spec.SPEC and step in (BRIEF_STEP, FIRST_REQUIREMENTS_STEP, SCOPE_STEP):
        ask = not to and _read_cursor(text, path)["next_action"] == ASK_LEVEL  # only the user chooses the level
        ready = not shown["open"] and step != BRIEF_STEP and not ask
        if step != BRIEF_STEP:
            text = _edit_section(_complete_substeps(_show(text, path) if ready else text, *([FIRST_REQUIREMENTS_STEP, NEXT_REQUIREMENTS_STEP] if ready else [])), "## Resume Cursor", _field_changes({
                "Current step and substep": SCOPE_STEP if ready else FIRST_REQUIREMENTS_STEP,
                "Step file": INTAKE_STEPS[SCOPE_STEP if ready else FIRST_REQUIREMENTS_STEP][0],
                "Last confirmed decision": "Part 1 of the specification is ready for review." if ready else "The specification is being written.",
                "Next action": DRAFT_REVIEW_PROMPT if ready else ASK_LEVEL if ask else WRITE_SPEC,
            }))
    return text, shown


UNSEEN = " A session may see only the models of its own provider, so not seeing that model is no reason to stay."


def _belongs(path, step, following):
    """Whose step of the design comes next."""
    own, key = (assignments.key_for(one, "") for one in (step, following))
    return f"Step {following} belongs to " + (f"the {assignments.ROLE_OF[key]}, in a session of its own" if assignments.same_model(assignments.read(path), own, key) else "another model")


def _why_not_stay(path, step, following):
    return "" if assignments.same_model(assignments.read(path), *(assignments.key_for(one, "") for one in (step, following))) else UNSEEN


def _next_owner(path, step, nonvisual=False):
    """The first later step of the design that another role, harness, model or effort does, or "" when one session does the rest."""
    try:
        rows = assignments.read(path)
    except ValueError:
        return ""
    own = assignments.key_for(step, "")
    for later in DESIGN_STEPS[DESIGN_STEPS.index(step) + 1:]:
        if not (nonvisual and later == "2.5") and not assignments.goes_on(rows, own, assignments.key_for(later, "")):
            return later
    return ""


def _files(path, values, every=False):
    """Workspace-relative files for names, folders (every project file below) and patterns such as src/**/*.py. `every`: also Overlord's own."""
    root = path.parent.parent.parent
    resolved, project = [], None
    for value in values:
        relative = PurePosixPath(value)
        if (
            not relative.parts or relative.is_absolute() or ".." in relative.parts or "\\" in value
            or relative.parts[0] in WORKFLOW_ROOTS and not every
        ):
            raise ValueError("List existing workspace-relative deliverable files.")
        name = relative.as_posix()
        candidate = root / relative
        is_pattern = not candidate.exists() and re.search(r"[*?[]", value)
        if not is_pattern and not candidate.resolve().is_relative_to(root):
            raise ValueError(f"Deliverable file is missing or outside the workspace: {value}")
        if candidate.is_file():
            resolved.append(name)
            continue
        if not is_pattern and not candidate.is_dir():
            raise ValueError(f"Deliverable file is missing or outside the workspace: {value}")
        project = _project_files(root, every) if project is None else project
        matches = _pattern(name).match if is_pattern else lambda n: n.startswith(name + "/")  # noqa: B023
        found = [n for n in project if matches(n) and (root / n).resolve().is_relative_to(root)]
        if not found:
            raise ValueError(f"No project files match {value}. Ignored and build files do not count.")
        resolved += found
    return list(dict.fromkeys(resolved))


def _record(text, note):
    # A retry after a record write should not duplicate the same evidence.
    trimmed, note = text.rstrip(), private.clean(note)
    return text if trimmed.endswith("\n\n" + note) else trimmed + "\n\n" + note + "\n"


TEST_DEFINITION = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+test|^[ \t]*(?:it|test)[ \t]*\(|^[ \t]*#\[test\]|^[ \t]*@Test\b"
                             r"|^[ \t]*func[ \t]+Test", re.M)
TEST_SKIP = re.compile(r"\bskip\w*[ \t]*\(|@?(?:unittest|pytest\.mark)\.(?:skip|xfail)|\.(?:skip|only|todo)[ \t]*\(|\bx(?:it|test|describe)[ \t]*\("
                       r"|@(?:Ignore|Disabled)\b|#\[ignore\]|\bt\.Skip")


def _shape(file):
    """How many tests and skips a test file holds, by the usual words of its runner."""
    try:
        text = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [0, 0]
    return [len(TEST_DEFINITION.findall(text)), len(TEST_SKIP.findall(text))]


def _removed(root, rm, module, checks):
    """What test a finished task of this module lost without a decided dispute, or ""."""
    return roadmap.removed(rm, checks, module, lambda test: _shape(root / test) if (root / test).is_file() else roadmap.GONE)


def _hash_files(root, files):
    return {relative: _content_hash(root / relative) for relative in files}


def _same_code(root, check, name):
    """Whether a file differs from what the check recorded in comments and blank lines alone, as far as git still has its text of then."""
    if not check["files"].get(name) or not (root / name).is_file():
        return False
    for commit in dict.fromkeys((check.get("commit"), "HEAD")):
        old = (_git(root, "show", f"{commit}:./{name}") or "").replace("\r\n", "\n") if commit else ""
        if hashlib.sha256(old.encode("utf-8")).hexdigest() == check["files"][name]:
            return project_files.same_code(name, old.lstrip("\ufeff"), spec.read(root / name))
    return False


def _by_name(check):
    """The files that a check got by their own name, not with a folder or a pattern. These are never records."""
    return {PurePosixPath(n).as_posix() for n in check.get("inputs") or check.get("files") or ()}


def _changed(path, check):
    """Files that differ from what the check recorded in more than comments, including ones added to its folders since."""
    hashes = (check or {}).get("files") or {}
    if not hashes:
        return []
    root = path.parent.parent.parent
    names = dict.fromkeys(n for n in hashes if (root / n).is_file())
    if check.get("inputs"):
        try:
            names.update(dict.fromkeys(_files(path, check["inputs"])))
        except ValueError:
            pass  # a whole folder is gone: its files are missing below
    now, record, named = _hash_files(root, _files(path, names)), project_files.records(root), _by_name(check)
    return sorted(n for n in {*hashes, *now} if hashes.get(n) != now.get(n) and (n in named or not record(n)) and not _same_code(root, check, n))


def _few(names):
    return ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")


def _stale(changed, then):
    return f"Checked files changed: {_few(changed)}. Rerun {then}."


def _platform():
    """The system a check ran on, as roadmap `platforms:` names it."""
    return sys.platform


def _executable(command, directory=None, *, windows=os.name == "nt", which=shutil.which):
    """On Windows a bare python3 can resolve to the Store stub: run this interpreter instead.

    Windows starts npm, mvn and gradle only by the full name of their .cmd or .bat file.
    """
    if windows and directory and Path(command[0]).name in {"mvnw", "gradlew"}:
        for suffix in (".cmd", ".bat"):
            if (wrapper := (directory / command[0]).with_suffix(suffix)).is_file():
                return [str(wrapper), *command[1:]]
    if windows and not re.search(r"[/\\]|\.\w+$", command[0]):
        found = which(command[0])
        if found and str(found).lower().endswith((".cmd", ".bat")):
            return [str(found), *command[1:]]
    if windows and re.fullmatch(r"python(?:3(?:\.\d+)?)?(?:\.exe)?", command[0], re.I):
        found = which(command[0])
        if not found or "windowsapps" in str(found).lower():
            return [sys.executable, *command[1:]]
    return command


def _manifest(name, root, directory, tracked):
    """Whether a tracked manifest sits in the check directory or a parent inside the workspace."""
    for folder in (directory, *directory.parents):
        if (folder / name).resolve() in tracked:
            return True
        if folder == root:
            break
    return False


def _check_directory(root, cwd):
    relative = PurePosixPath(cwd)
    if relative.is_absolute() or ".." in relative.parts or "\\" in cwd:
        raise ValueError("Use a workspace-relative check cwd.")
    directory = (root / relative).resolve()
    if not directory.is_relative_to(root) or not directory.is_dir():
        raise ValueError("The check cwd must be an existing workspace directory.")
    return directory


def _pytest_targets(args, root, directory, tracked):
    # Accept selectors and ordinary run options. Collection, help and version
    # commands can exit zero without running a single test.
    targets = []
    options = True
    args = iter(args)
    for arg in args:
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-"):
            if arg in {"-k", "-m", "--maxfail", "--tb"}:
                if not next(args, ""):
                    return False
            elif not (
                re.fullmatch(r"-[qvxs]+|-r[a-zA-Z]+", arg)
                or arg in {"--disable-warnings", "--no-header", "--no-summary", "--showlocals"}
                or re.fullmatch(r"--(?:maxfail=\d+|tb=(?:auto|long|short|line|native|no))", arg)
            ):
                return False
        else:
            targets.append(arg)

    discoverable = {p for p in tracked if p.match("test_*.py") or p.match("*_test.py")}
    for target in targets or ["."]:
        file, node, _ = target.partition("::")
        if not file:
            return False
        path = (directory / file).resolve()
        if not path.is_relative_to(root):
            return False
        if path.is_dir():
            if node or not any(p.is_relative_to(path) for p in discoverable):
                return False
        elif path.suffix != ".py" or path not in tracked:
            return False
    return True


def _build_target(runner, args, root, directory, tracked):
    """Whether a Java, C or C++ build tool really builds and runs tests here. None for other commands."""
    has = lambda *names: any(_manifest(name, root, directory, tracked) for name in names)  # noqa: E731
    if runner in {"mvn", "mvnw"}:
        if {"test", "verify", "integration-test"} & set(args) and not re.search(r"skipTests|maven\.test\.skip", " ".join(args)) and has("pom.xml"):
            return True
        raise ValueError("Run mvn test or mvn verify without skipping tests, and include pom.xml in files.")
    if runner in {"gradle", "gradlew"}:
        if (any(re.search(r"(?:^|:)(?:check|\w*[tT]est)$", a) for a in args) and not {"-x", "-m", "--dry-run", "--exclude-task"} & set(args)
                and has("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")):
            return True
        raise ValueError("Run gradle test or gradle check without leaving tasks out, and include the build.gradle or settings.gradle in files.")
    if runner == "cmake" and "--workflow" in args:
        presets = (directory / "CMakePresets.json").resolve()
        name = next((a.partition("=")[2] or args[n + 1] for n, a in enumerate(args)
                     if a.startswith("--preset=") or a == "--preset" and n + 1 < len(args)), "")
        if presets in tracked:
            flows = json.loads(presets.read_text(encoding="utf-8")).get("workflowPresets", [])
            steps = [s.get("type") for f in flows if f.get("name") == name for s in f.get("steps", [])]
            if "build" in steps and "test" in steps:
                return True
        raise ValueError("Run cmake --workflow --preset <name> for a workflow with build and test steps, and include CMakePresets.json in files.")
    if runner in {"cmake", "ctest"}:
        raise ValueError("ctest passes on an old build and when it finds no tests. Run cmake --workflow --preset <name> with build and "
                         "test steps, or a script in files that builds and then runs ctest --no-tests=error.")
    if runner == "make":
        makefile = next((f for n in ("GNUmakefile", "makefile", "Makefile") if (f := (directory / n).resolve()) in tracked), None)
        if (len(args) == 1 and args[0] in {"test", "check"} and makefile
                and re.search(rf"^{args[0]}\s*:", makefile.read_text(encoding="utf-8", errors="replace"), re.M)):
            return True
        raise ValueError("Run make test or make check, a target of the Makefile, and include the Makefile in files.")
    return None


# What a check may tell Playwright, vitest and jest: no option that lists, picks, watches or writes, forgives a failure, or lets a run without tests pass.
WITH_VALUE = "config|project|reporters?|workers|maxWorkers|max-failures|timeout|testTimeout"
WHOLE_RUN = re.compile(rf"--|-x|--(?:run|ci|runInBand|runTestsByPath|no-file-parallelism|headed|quiet|silent|verbose|(?:no-)?colors?|coverage|forbid-only|bail(?:=\d+)?|retr(?:ies|y)=0|(?:{WITH_VALUE})=.+)")
SHORT = {"jest": r"-i|--forceExit|-w[= ]?\d+%?", "playwright": r"-j[= ]?\d+%?"}  # in vitest -w watches


def _page_target(command, directory, tracked):
    """Whether Playwright, vitest or jest runs tracked test files here, all tests in them. None for other commands."""
    at = next((n for n in range(1, len(command) + 1) if batch.known_runner(command[:n]) in ("playwright", "vitest", "jest")), 0)
    if not at:
        return None
    known, words = batch.known_runner(command[:at]), [*command[at:]]
    if known == "playwright" and words[:1] != ["test"]:
        raise ValueError("Run playwright test. Nothing else of Playwright is a check.")
    words = words[1:] if words[:1] == [{"playwright": "test", "vitest": "run"}.get(known)] else words
    named, wrong = [], [word for word in command[1:at - 1] if word.startswith("-") and word not in ("--no-install", "--yes", "-y")]
    while words:
        word = re.sub("^-c$", "--config", words.pop(0))
        if word in ("-w", "-j") and words and re.fullmatch(r"\d+%?", words[0]):
            word += f" {words.pop(0)}"
        if words and re.fullmatch(f"--(?:{WITH_VALUE}|retries|retry)", word):
            word += f"={words.pop(0)}"
        if not word.startswith("-") and (directory / word).exists():
            named.append((directory / word).resolve())
        elif not WHOLE_RUN.fullmatch(word) and not re.fullmatch(SHORT.get(known, "-x"), word):
            wrong.append(word)
    if wrong:
        raise ValueError(f"Leave out {', '.join(wrong)}: a check runs every test of the files that it names. Beside them it may have --config, --project, --reporter, --workers and --retries=0.")
    if named and all(any(file.is_relative_to(place) for file in tracked) for place in named) or not named and any(
            re.match(rf"(?:{known}|vite)\.config\.|package\.json$", file.name) and file.parent == directory for file in tracked):
        return True
    raise ValueError(f"Run {known} on tracked test files or a folder of them, or without any and with its config file in files.")


def _ran_no_test(command, directory, started, output):
    """Why a passing Java, C or C++ run proves nothing: these tools succeed when there is no test at all."""
    tool = re.sub(r"\.(?:cmd|bat|exe)$", "", Path(command[0]).name, flags=re.I)
    if tool == "cargo" and "kani" in command:
        return "Kani found no proof harness." if re.search(r"No proof harnesses", output, re.I) else ""
    if tool in {"cmake", "ctest"}:
        return "No tests were found. Add them with add_test and enable_testing." if "No tests were found" in output else ""
    reports = {"mvn": ("surefire-reports", "failsafe-reports"), "gradle": ("test-results",)}.get(tool.replace("mvnw", "mvn").replace("gradlew", "gradle"))
    if not reports:
        return ""
    for folder, folders, names in os.walk(directory):
        folders[:] = [f for f in folders if not f.startswith(".") and f != "node_modules"]
        if not set(reports) & set(Path(folder).relative_to(directory).parts):
            continue
        for name in names:
            report = Path(folder) / name
            # Maven leaves old reports behind. Gradle removes them, and keeps those of a run that is up to date.
            if name.endswith(".xml") and (tool.startswith("gradle") or report.stat().st_mtime >= started - 1) and b"<testcase" in report.read_bytes():
                return ""
    return f"{tool} succeeded without running a test."


def _check_target(command, root, directory, files):
    executable, *args = affected.plain(command)
    runner = Path(executable).name
    tracked = {(root / file).resolve() for file in files}
    tool = re.sub(r"\.(?:cmd|bat|exe)$", "", runner, flags=re.I)

    if _build_target(tool, args, root, directory, tracked) or _page_target(command, directory, tracked):
        return

    if ("/" in executable or "\\" in executable) and (directory / executable).resolve() in tracked:
        return
    if runner in {"npm", "pnpm", "yarn", "bun"} and (directory / "package.json").resolve() in tracked:
        manifest = json.loads((directory / "package.json").read_text(encoding="utf-8"))
        script = args[1] if len(args) > 1 and args[0] == "run" else "test" if args[:1] == ["test"] else ""
        if script in manifest.get("scripts", {}):
            more = args[args.index("--") + 1:] if "--" in args else [] if runner == "npm" else args[1 + (args[0] == "run"):]  # npm keeps the options before -- for itself
            said = re.search(r"(?:^|[\s/])(playwright|vitest|jest)(?=\s|$)", re.split(r"&&|\|\||;", manifest["scripts"][script])[-1])
            if more and said:  # they go to the last command of the script
                _page_target([said[1], *(["test"] if said[1] == "playwright" else []), *more], directory, tracked)
            return
    if runner in {"cargo", "cargo.exe"}:
        cargo = args[1:] if args[:1] and args[0].startswith("+") else args
        if ((cargo[:1] in (["test"], ["bench"], ["run"]) or cargo[:2] == ["nextest", "run"])
                and _manifest("Cargo.toml", root, directory, tracked)):
            return
        raise ValueError("Run cargo test, bench, run or nextest run and include the crate's or "
                         "workspace's Cargo.toml in files.")
    if runner == "go" and args[:1] == ["test"] and (directory / "go.mod").resolve() in tracked:
        return
    python = re.fullmatch(r"python(?:3(?:\.\d+)?)?(?:\.exe)?", runner)
    if runner == "pytest" or (python and args[:2] == ["-m", "pytest"]):
        if executable != runner:
            installed = shutil.which(runner)
            if not installed or (directory / executable).resolve() != Path(installed).resolve():
                raise ValueError("Activate the test environment and use its pytest or Python runner.")
        if _pytest_targets(args if runner == "pytest" else args[2:], root, directory, tracked):
            return
        raise ValueError("Run pytest on tracked test files or a directory containing them. Use ordinary test-run options.")

    if runner == "node" and args[:1] == ["--test"]:
        args = args[1:]
    if python and args[:2] == ["-m", "unittest"]:
        args = args[2:]
    if not (args and args[0] and not args[0].startswith("-")):
        raise ValueError("Run an existing workspace check script and include its path in files.")
    if (runner in {"node", "bun", "ruby", "perl", "php", "sh", "bash"} or python) and (directory / args[0]).resolve() in tracked:
        return
    raise ValueError("Run an existing workspace check script and include its path in files.")


# Pictures of the running program, which a test of a feature takes and the agent looks at.

PICTURES = "overlord/docs/pictures"
LOOKED = r"^<!-- overlord-look (.+) -->$"


def _pictures(path, item, before=None):
    """{name: hash} of the pictures of a feature. With `before`, {name: time} from _saved, only those saved after it."""
    folder = path.parent.parent / "docs" / "pictures" / item
    if not folder.is_dir() or folder.parent.is_symlink() or folder.is_symlink():
        return {}
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest()[:16] for f in sorted(folder.glob("*.png"))
            if f.is_file() and not f.is_symlink() and (before is None or f.stat().st_mtime_ns != before.get(f.name)) and f.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"}


def _make_room(path, item):
    """Make the folder for the pictures of a feature, which git ignores. Returns when each picture in it was saved."""
    folder = path.parent.parent / "docs" / "pictures"
    if folder.is_symlink():
        raise ValueError(f"{PICTURES} must be a regular folder inside the project.")
    (folder / item).mkdir(parents=True, exist_ok=True)
    if not (folder / ".gitignore").exists():
        durable.write(folder / ".gitignore", "*\n")
    return {f.name: f.stat().st_mtime_ns for f in (folder / item).glob("*.png") if f.is_file()}


def _unseen(path, feature, check):
    """Why a feature that shows something cannot pass yet, or ""."""
    made, states = check.get("pictures") or {}, feature.states
    if missing := [name for name in states if name not in made]:
        return (f"The check of {feature.id} saved no new {', '.join(missing)} in {PICTURES}/{feature.id}/. A test that it runs has to take them from the "
                "running program. See 3_development_loop/5_validate_feature/pictures/skills.md.")
    log = path.parent.parent / "docs" / "checks" / f"{feature.id.split('.')[0]}.md"
    seen = [json.loads(raw) for raw in re.findall(LOOKED, log.read_text(encoding="utf-8"), re.M)] if log.is_file() else []
    if any(one["item"] == feature.id and all(one["pictures"].get(name) == made[name] for name in states) for one in seen):
        return ""
    return (f"Look at the pictures of {feature.id} first: {', '.join(f'{PICTURES}/{feature.id}/{name}' for name in states)}. Open each one, repair what is "
            "wrong, then run look with --id and --markdown-file. See 3_development_loop/5_validate_feature/pictures/skills.md.")


def _look(path, rm, item, markdown):
    """Record what was seen in the pictures that the last passing check of a feature took."""
    feature = rm.items.get(item)
    if feature is None or not feature.states:
        raise ValueError(f"{item} is no feature with a look: field in the roadmap.")
    if not markdown.strip():
        raise ValueError("Write what you saw in each picture, and pass it with --markdown-file.")
    check = next((c for c in reversed(_checks(path)) if c.get("item") == item and c["passed"]), {})
    made, now = check.get("pictures") or {}, _pictures(path, item)
    if missing := [name for name in feature.states if name not in made]:
        raise ValueError(f"The last passing check of {item} saved no {', '.join(missing)}. Run a check with the test that takes them.")
    if changed := [name for name in feature.states if now.get(name) != made[name]]:
        raise ValueError(f"{', '.join(changed)} changed after the check. Run the check again, and look at the new ones.")
    log = _module_log(path, item.split(".")[0])
    mark = json.dumps({"item": item, "pictures": {name: made[name] for name in feature.states}}, separators=(",", ":"))
    said = markdown.strip().replace("<!-- overlord-", "&lt;!-- overlord-")
    _atomic_write(log, _record(log.read_text(encoding="utf-8"), f"- **Looked** · {item} · {date.today()}\n<!-- overlord-look {mark} -->\n\n{said}"))


# What test runners print for a test that failed: unittest, pytest, node --test, cargo test, jest and vitest.
FAILED_TEST = re.compile(r"^(?:(?:FAIL|ERROR): \S+ \(([\w.]+)\)|FAILED (\S+::\S+?)(?: - .*)?|not ok \d+ - (\S.*?)(?: # .*)?|test (\S+) \.\.\. FAILED|\s*FAIL\s+(\S+).*)\s*$", re.M)
FLAKY = "overlord/docs/flaky.md"


# node --test: the spec reporter marks a failed test "✖ name (1.2ms)", its TAP reporter "not ok 1 - name".
NODE_FAILED = re.compile(r"^[ \t]*(?:✖|not ok \d+ -)[ \t]+(\S.*?)(?:[ \t]+\(\d[\d.]*m?s\))?(?:[ \t]+#.*)?[ \t]*$", re.M)


def _failed_tests(output, command=()):
    """The tests that a runner names as failed, at most 50. For node --test their names, else what the runner names."""
    if affected.runner(command) == "node":
        names = [m[1] for m in NODE_FAILED.finditer(output) if m[1].rstrip(":") != "failing tests"]
        return list(dict.fromkeys(names))[:50]
    return list(dict.fromkeys(next(g for g in m.groups() if g) for m in FAILED_TEST.finditer(output)))[:50]


def _only(command, failed):
    """The command that runs only these failed tests, never more than `command` ran, or None.
    None when no failed test is known: a bare runner would find and run every test of the project."""
    runner = affected.runner(command)
    if not failed or not runner:
        return None
    if runner == "node":  # the same files and options, narrowed to the failed names
        names = "|".join(re.sub(r"[.*+?^${}()|[\]\\/]", lambda m: "\\" + m[0], name) for name in failed)
        kept = [a for a in command[1:] if not a.startswith("--test-name-pattern")]
        return [command[0], *kept[:kept.index("--test") + 1], f"--test-name-pattern=^(?:{names})$", *kept[kept.index("--test") + 1:]]
    # unittest and pytest take the failed tests' own IDs; the original paths and options go, which can only make the run smaller.
    start = 1 if Path(command[0]).name.lower() in ("pytest", "pytest.exe") else command.index("-m") + 2
    return [*command[:start], *failed]


def _ends(output, size, change=lambda part: part):
    """The output of a program, or its beginning and its end. `change` sees more than is kept, so that no path is cut before it."""
    output.seek(0)
    if size <= 60000:
        head = tail = change(output.read().decode("utf-8", errors="replace"))
        if len(head) <= 3500:
            return head.strip()
    else:
        head = change(output.read(30000).decode("utf-8", errors="replace"))[:-2000]
        output.seek(-30000, 2)
        tail = change(output.read().decode("utf-8", errors="replace"))[2000:]
    return f"{head[:2200]}\n... output omitted ...\n{tail[-1300:]}".strip()


def _proof_of(path, command):
    """The name of the proof in section 14 of the specification that is made with this command, or None."""
    root = _root(path)
    return next((proof for of in spec.proofs(root).values() for proof, one in of if one and private.same(command, _proof_words(one))), None) if spec.parts(root) else None


def _barred(path, text, rm, module):
    """[why] a module cannot pass its gate that no run of its tests changes."""
    risky = roadmap.risky(rm, rm.items[module]) and _unsecured(path, module)
    return [why for why in (_against_architecture(path, text), _uncited(path, rm, module), rm.unproven(module),
                            risky and f"Module {module} names something risky: do its access and data review first: {roadmap.SECURITY.format(mid=module)}") if why]


def _in_vain(path, text, rm, item, checks, check):
    """Why `gate` would refuse this check of a feature or module whatever its tests say, or "": all of it at once, before a run that can take long."""
    it, root = rm.items[item], _root(path)
    if it.kind == "task" or _proof_of(path, check["command"]) or any(not d.done for d in rm.descendants(item)):
        return ""
    module, tests = rm.items[rm.module_of(item)], roadmap._task_tests(rm, item)
    if "signoff" in it.fields or it.done and it.kind == "feature" or "after" in (check["list"] or {}):
        return ""  # not for a gate
    if it.kind == "module" and not (roadmap.hunted(rm, it) and roadmap.documented(rm, it)):
        return ""  # what the hunter wants to see
    if it.kind == "module" and not roadmap.ran(check, tests):
        if roadmap._last_pass(checks, item, -1, tests) is not None:
            return ""  # the test of a repair
        named = lambda c, test: any(batch.names_all(one["command"], one["cwd"], [test]) for one in c.get("parts") or [c])  # noqa: E731
        if any(links.NAMED.search(n) and named(check, n) and not any(c.get("passed") and named(c, n) for c in checks) for n in check["files"]):
            return ""  # it shows how a test runs that no check has run yet
    problems = roadmap.before_check(rm, it, checks, {**check, "shape": {n: _shape(root / n) for n in tests}})
    if why := rm.deviation(module.id):
        problems.append(why)
    if it.kind == "module":
        problems += _barred(path, text, rm, item)
    if not problems and it.kind == "module" and (failed := _pipeline_problem(path, "module")):
        problems.append(failed)
    return f"Nothing ran: whatever the tests say, {item} could not pass its gate. {' '.join(problems)}" if problems else ""


def _is_proof(path, module, command, directory, files):
    """Whether section 14 of the specification names this command as a proof. Its evidence has to hold the files that it stands for."""
    root, proof = _root(path), _proof_of(path, command)
    if proof is None:
        return False
    if left := [n for n in _proven(path, _roadmap(path)[1], module, proof, command, directory) if n not in files]:
        raise ValueError(f"The proof reads {_few(left)}: include {'it' if len(left) == 1 else 'them'} in files.")
    if (kinds := _prover(proof, command)[1]) and not any(n.endswith(kinds) for n in files):
        raise ValueError(f"The evidence of this proof names no file that {proof} reads: include the {kinds[0]} files that it proves.")
    return True


OWN = ["work.py", "check"]  # the command of a check whose tests Overlord chose, when they need several


def _neighbours(root, rm, module, checks, command, where):
    """What a test command names beside the tests of a module that is being built: test files that the project had before it, and folders with such. None when it
    names nothing and would run all. `where` it runs can be a copy of the project."""
    known = next((n for n in range(len(command), 0, -1) if batch.known_runner(command[:n])), 0)
    words, unclear = _tests_in(command, known) if known else ([], True)
    if not words:
        return [] if unclear else None
    checked, fork = [c for c in checks if _in_module(c.get("item") or "", module)], _fork(root, module)
    first = next((c["commit"] for c in checked if c.get("commit") and _kept(root, c, "HEAD")), "")
    began = [one for one in ([fork] if fork else [_base(root, module, rm.items[module].fields.get("was", "")), first]) if one] or ["HEAD"]
    own = {t.fields.get("test") for t in rm.descendants(module)} | {f for c in checked for f in c.get("failed_files", ())}
    own |= {name for one in began for name in _names(root, "diff", "--name-only", "--no-renames", "--relative", one)}  # the module changed it
    before = {n for n in set.intersection(*({*_names(root, "ls-tree", "-r", "--name-only", one)} for one in began)) if _is_test(rm, n)} - own

    def places(word):
        full, typed = Path(os.path.normpath(where / word)), Path(os.path.normpath(word))
        if full.is_relative_to(root):
            return [full.relative_to(root).as_posix()]
        parts = full.parts[1:]
        return ["/".join(parts[n:]) for n in range(len(parts) - (1 if typed.is_absolute() else len(typed.parts)) + 1)]

    def beside(word):
        names, dotted = places(word.split("::")[0]), word.split(".")
        files = [*names, *(place for n in range(len(dotted), 0, -1) for place in places("/".join(dotted[:n]) + ".py"))]  # unittest takes the names of modules
        return not own & {*files} and any(place in before for place in files) or any(place == "." or any(n.startswith(f"{place}/") for n in before) for place in names)
    return [word for word in words if beside(word)]


def _tests_in(command, known):
    """(the words behind a runner that name tests, whether another word may name some). The value of an option names none, and nobody knows which options have one:
    a word behind an option that is not known counts for neither."""
    words, unclear, before, many = [], False, command[known - 1], False
    if "discover" in command[known:]:  # unittest looks for tests in one folder
        rest = command[command.index("discover", known) + 1:]
        given = [word for last, word in zip(["", *rest], rest) if last in ("-s", "--start-directory")] + [word.partition("=")[2] for word in rest if word.startswith("--start-directory=")]
        return given or [word for word in rest[:1] if not word.startswith("-")], False
    for word in command[known:]:
        if word.startswith("-"):
            many = bool(batch.MANY.fullmatch(word))
        elif not before.startswith("-") and not many or before == "--" or batch.FREE.fullmatch(before) or batch.FLAGS.fullmatch(before):
            words.append(word)
        elif before not in batch.VALUES:
            unclear = True
        before = word
    return words, unclear


def _too_much(rm, module, found):
    """Why a run that names these does not begin while a module is built, with the way out, or ""."""
    if found == []:
        return ""
    own = [t.fields["test"] for t in rm.descendants(module) if t.fields.get("test")]
    what = f"{_few(found)} {'is' if len(found) == 1 else 'are'} no test of {module}." if found else "This names no test and would run all of them."
    out = (f"Leave {'it' if len(found) == 1 else 'them'} out. What {module} has to change is named as the `test:` of a task, and the value of an option is written --option=value." if found else
           f"Name its test files{f', such as {_few(own)}' if own else ''}.")
    return (f"{what} While {module} is planned and built only its own tests run, also against a trial version: what it breaks elsewhere is found once, at the end of the module "
            f"(Test runs in overlord/agent.md). {out}")


def not_now(command, where):
    """Why a session does not try this test command now, or "". A broken record keeps nobody from trying something."""
    path = INFO_PATH.resolve()
    try:
        saved = _read_cursor(path.read_text(encoding="utf-8"), path)
        if saved.get("status") != "Active" or not (saved["step"] or "").startswith("3."):
            return ""
        rm, checks = _roadmap(path)[1], _checks(path)
        step, item = roadmap.position(rm, checks)[:2]
        module = rm.module_of(item) if item in rm.items else ""
        return _too_much(rm, module, _neighbours(_root(path), rm, module, checks, command, Path(where).resolve())) if module and step <= "3.4" else ""
    except (OSError, ValueError, KeyError):
        return ""


def _run_check(text, path, saved, command, cwd, inputs, kind, timeout_seconds=None, item=None, rerun=False, listed=(), parts=(), says=None, merging=False):
    """`parts`: what `_own_list` chose, and `says` what it chose. `merging`: for the merge of a signed-off module,
    whatever step the project is at. The cursor then stays where it is."""
    step = "3.6" if merging else saved["step"]
    module = None
    earlier_checks = _checks(path)
    if rerun:  # only the tests that failed in the last check of this item; it never counts for a gate or a checkpoint
        last = next((c for c in reversed(earlier_checks) if c.get("item") == item and not c.get("partial")), None)
        command = _only(last["command"], last.get("failed")) if last and not last.get("passed") and last.get("failed") else None
        if not command:
            raise ValueError("The last check of this item names no failed tests that its runner can run alone. Run the whole command.")
        cwd, inputs, kind = last["cwd"], last.get("inputs") or list(last["files"]), last["kind"]
    elif any("~" in word for word in command):  # copied from a record, where it may stand for the home folder
        command = next((c["command"] for c in reversed(earlier_checks) if c.get("home") and private.record(c)["command"] == list(command)), command)
    if not step or not (step == SETUP_STEP or step[0] in "345"):
        raise ValueError("Run checks during project setup (2.7) or Stages 3 to 5.")
    if kind not in {"startup", "behavior"} or not command or not all(command):
        raise ValueError("Give command as argv and kind as startup or behavior.")
    if item and step[0] != "3":
        raise ValueError("Pass --id only during the development loop (Stage 3).")
    if step[0] == "3":
        rm = _roadmap(path)[1]
        module = item if merging else _workable(rm, _checks(path), item)
        if not item or item not in rm.items or not _in_module(item, module):
            raise ValueError(f"Pass --id with a roadmap item of module {module}. {_on_its_branch(path.parent.parent.parent, rm, item)}".strip())
        if away := "" if merging else _astray(_root(path), rm, item, step):
            raise ValueError(away)
        if kind != "behavior":
            raise ValueError("Use kind behavior for development loop checks.")
        if lost := "" if merging else _removed(_root(path), rm, module, earlier_checks):
            raise ValueError(lost)
        if roadmap.unplanned(rm, rm.items[module]):
            raise ValueError(f"The user has to approve the plan of module {module} first: approve plan {module}")
    limit, silent = _limits(path, timeout_seconds)
    files = _files(path, inputs)
    if not files:
        raise ValueError("List the check script and checked source files.")
    root = path.parent.parent.parent
    directory = _check_directory(root, cwd)
    if not rerun and not parts:  # a rerun runs part of a command that was checked before
        try:
            _check_target(command, root, directory, files)
        except ValueError:
            if not _is_proof(path, module, command, directory, files):
                raise
    if step[0] == "3" and not rerun and rm.items[item].kind == "task" and (why := _too_much(rm, module, _neighbours(root, rm, module, earlier_checks, command, directory) or [])):
        raise ValueError(why)
    if step[0] == "3" and not rerun and not merging and (why := _in_vain(path, text, rm, item, earlier_checks, {
            "command": command, "cwd": directory.relative_to(root).as_posix(), "files": dict.fromkeys(files), "list": says,
            "overlord": ".".join(map(str, _overlord_version(path)))})):
        raise ValueError(why)
    if step == "4.1" and says and "all" in says and (why := _pipeline_problem(path, "module")):  # the checkpoint asks for all of it after the suite
        raise ValueError(f"Nothing ran. {why}")
    before, record, named = _hash_files(root, files), project_files.records(root), _by_name({"inputs": inputs})
    bare = _without_red(rm, earlier_checks, item, before) if step[0] == "3" and not rerun and rm.items[item].kind != "task" else []
    first = step[0] == "3" and not rerun and rm.items[item].kind == "task" and bool(_without_red(rm, earlier_checks, item, before))  # it has to fail now
    ours, parts = bool(parts), [(_check_directory(root, place), *more) for place, *more in parts or [(cwd, command, listed, True, ())]]
    tests = {(root / t.fields["test"]).resolve() for t in rm.descendants(item) if "test" in t.fields} if bare else set()
    eachs = [(batch.each(place, words, tests) or (ours and len(names) == 1 and (words[:-1], names))) if bare else None for place, words, names, *_ in parts]
    for each, (place, *_) in zip(eachs, parts):
        if each and (more := [n for n in ((place / f).resolve().relative_to(root).as_posix() for f in each[1]) if n not in files]):
            files, before = [*files, *more], {**before, **_hash_files(root, more)}  # a recorded failure holds for the test as it is now
    shown = rm.items[item] if step[0] == "3" and rm.items[item].states else None
    earlier = _make_room(path, item) if shown else {}
    head, wide = (_git(root, "rev-parse", "HEAD") or "").strip()[:12], step[0] in "345" and not (item and rm.items[item].kind == "task")
    # It may decide later whether a commit may be merged. What the tests write themselves is new to git and does not count.
    beside = _not_committed(root) if head and wide else None
    is_code = project_files.code_names(root)
    code = lambda: beside is not None and {n: project_files._content(root, n) for n in _names(root, "diff", "--name-only", "--no-renames", "--relative", head) if is_code(n)}  # noqa: E731
    was = code()
    exit_code, ended, failed, broken, untaken = None, [], [], [], []
    detail = error = ""
    # Those that came to their end: one that was stopped does not say how long it takes.
    runs = [c for c in earlier_checks if "seconds" in c and c.get("exit_code") is not None and private.same(c.get("command"), command)
            and c.get("cwd") == directory.relative_to(root).as_posix()]
    with _announce(path, shlex.join(command), item, runs) as running, _labelled(root, module), tempfile.TemporaryFile(dir=apart.parent()) as output:
        _show_status(path, text, running)
        started = time.time()
        try:
            for (place, words, names, able, stands), each in zip(parts, eachs):
                starts, begun, batches = lambda words, place=place: _executable(words, place), output.tell(), None  # noqa: E731
                own = names or [word for word in words if links.NAMED.search(word) and (place / word).is_file()]
                if says and "pipeline" in says:
                    done = pipeline.run(root, again=item or f"stage 4 {_roadmap(path)[1].version}", say=lambda text: _progress(path, running, text))
                    output.write("\n".join(": ".join(filter(None, (one["name"], one["result"], one.get("error")))) + (f"\n{one['output']}" if one.get("output") else "") for one in done["steps"]).encode())
                    result = int(not done["passed"])
                elif not rerun and (split := each or (able or not names) and batch.split(root, place, words, names, silent, starts)):
                    batches = batch.run(root, place, starts(batch.to_first(split[0]) if each else split[0]), split[1], output, limit, silent, say=lambda text: _progress(path, running, text), each=bool(each))
                    result = batches.code
                else:
                    with batch.room(root) as jobs:
                        result = _run(starts(batch.to_first(words) if first else words), place, limit, output, silent, jobs=jobs)
                output.flush()
                output.seek(begun)
                text_ = output.read().decode("utf-8", errors="replace") if result or own and not batches else ""
                output.seek(0, os.SEEK_END)
                left = (batches.none if result else []) if batches else own if result and batch.NO_TEST.match(batch.why(text_)) else [] if result else batch.passed_over(text_, own)
                here = lambda some, place=place: [(place / f).resolve().relative_to(root).as_posix() for f in some]  # noqa: E731
                untaken += here(left)
                if result or left:
                    failed += [one for one in _failed_tests(text_, words) if one not in failed]
                    broken += here(left if not result else batches.failed if batches else batch.unproven(words, text_, names) if names else ()) or stands
                ended.append((result, batches))
            exit_code = next((result for result, _ in ended if result), 0)
        except project_files.Silent as stop:
            detail, error = f"Check stopped: it {stop}.", "silent"
        except subprocess.TimeoutExpired:
            detail, error = f"Check timed out after {limit} seconds.", "timeout"
        except OSError as failure:
            detail, error = str(failure), "oserror"
        seconds = round(time.time() - started)
        size = output.tell()
        output.seek(0)
        tail = _ends(output, size)
        kept = _ends(output, size, lambda part: private.relative(part, root))
    now = _hash_files(root, files)
    if moving := sorted(n for n in {*before, *now} if before.get(n) != now.get(n) and (n in named or not record(n))):
        detail, error = f"Checked files changed during execution: {_few(moving)}. Rerun with stable source and test files, and let git ignore what a test writes.", "changed"
    if (moved := code() != was) and merging:
        detail, error = "The code changed while the check ran. Commit it, then run the check again.", "changed"
    if untaken and not detail and not any(eachs) and {*broken} <= {*untaken}:
        detail, error = f"No test ran in {_few(untaken)}: its runner does not take it. Run it once with the right --command and --file, and Overlord knows it from then on.", "no-tests"
    if (bad := [batches for result, batches in ended if result]) and all(one and one.only_beside for one in bad):
        error = "beside"  # a failure, but no proof that a new test fails without its code
    if exit_code == 0 and not detail and (detail := next(filter(None, (_ran_no_test(words, place, started, tail) for place, words, *_ in parts)), "")):
        error = "no-tests"
    # A task's test fails until its code exists: such a failure is the point, and is not run again.
    expected = bool(item) and step[:1] == "3" and item in rm.items and rm.items[item].kind == "task" and not rm.items[item].done and not any(
        c.get("item") == item and c.get("passed") for c in earlier_checks)
    flaky = _flaky(path, earlier_checks, command, directory, limit, failed, silent) if exit_code and not detail and not rerun and not expected and len(parts) == 1 and not eachs[0] and not (ended[0][1] and ended[0][1].again) else []
    passed = (exit_code == 0 or bool(flaky)) and not detail
    red, left = {}, {}
    for (place, *_), each, (_, batches) in zip(parts, eachs, ended) if not detail else ():
        for found, more in zip((red, left), _recorded(rm, bare, each[1], batches, place, root) if each else ({}, {})):
            found.update({task: why for task, why in more.items() if task not in found or not why.endswith("is not in the command.")})
    left = {task: why for task, why in left.items() if task not in red}
    output_text = "\n".join(filter(None, (detail, tail)))
    excerpt = "".join(char for char in "\n".join(filter(None, (private.relative(detail, root), kept))) if char in "\n\t" or char.isprintable())
    if len(excerpt) > CHECK_EXCERPT_LENGTH:
        half = (CHECK_EXCERPT_LENGTH - 26) // 2
        excerpt = excerpt[:half] + "\n... output omitted ...\n" + excerpt[-half:]
    evidence = {
        "id": uuid4().hex[:12], "at": _now(path), "step": step, "kind": kind, "exit_code": exit_code,
        "passed": passed, "command": command, "cwd": directory.relative_to(root).as_posix(),
        "files": before, "output_tail": excerpt, **({"timeout": limit} if limit else {}),
        "item": item, "error": error or None, "platform": _platform(), "hash": "lf", "seconds": seconds,
        "overlord": ".".join(map(str, _overlord_version(path))),
        "commit": head, **({} if beside is None or moved else {"uncommitted": beside}),
        **({"tools": {parts[0][1][0]: version}} if (version := _tool_version(_executable(parts[0][1], parts[0][0])[0])) else {}),
        **({"failed": failed} if failed else {}), **({"flaky": flaky} if flaky else {}), **({"partial": True} if rerun else {}),
        **({"red": list(red)} if red else {}), **({"list": says} if says else {}), **({"failed_files": broken} if broken and wide and not passed else {}),
        **({"parts": [{"cwd": place.relative_to(root).as_posix(), "command": words} for place, words, *_ in parts]} if len(parts) > 1 else {}),
    }
    if shown and passed:
        evidence["pictures"] = _pictures(path, item, earlier)
    tests = {t.fields.get("test") for t in rm.items.values() if t.kind == "task"} & set(before) if step[:1] == "3" else set()
    if shape := {name: _shape(root / name) for name in sorted(tests)}:
        evidence["shape"] = shape  # how many tests and skips each task test held, so none disappears unseen
    if set(inputs) - set(files):  # folders or patterns: the gate reads them again
        evidence["inputs"] = list(dict.fromkeys(inputs))
    # Stage 3 evidence lives with its module so no single log grows with the whole project.
    test_doc = _module_log(path, module) if module else _project_doc(path, "test-results.md")
    formatted = shlex.join(command)
    status = "Passed" if passed else "Failed"
    log_text = test_doc.read_text(encoding="utf-8")
    metadata = _metadata(_packed(evidence, _log_checks(log_text)))
    note = (
        f"- **{status}** · {kind} · {evidence['id']} · exit {exit_code} · "
        f"cwd `{evidence['cwd']}` · `{formatted}`\n"
        f"<!-- overlord-check {metadata} -->"
    )
    if not passed and excerpt:
        # Indentation keeps tool output literal and outside the evidence marker format.
        note += "\n\n" + "\n".join(f"    {line}" for line in excerpt.splitlines())
    _atomic_write(test_doc, _record(log_text, note))
    if passed and kind == "startup" and step == SETUP_STEP:
        # The project is set up, and the roadmap picks the first loop step.
        doc, rm = _roadmap(path)
        rm.version = rm.version or "0.0.0"  # a later milestone keeps its version
        loop_step, _, action = roadmap.position(rm, _checks(path))
        _atomic_write(doc, rm.render())
        text = _complete_substeps(_complete_step(text, 2), *(f"2.{i}" for i in range(1, 8)))
        updated = _move(text, loop_step, f"Startup check {evidence['id']} passed; project set up.", action)
        _atomic_write(path, updated)
        return {**_pending(updated, path, include_context=True), **_refresh_map(path, updated), **_no_git(text, path, SETUP_STEP),
                "check_id": evidence["id"], "passed": True, "exit_code": exit_code, "cwd": evidence["cwd"], "command": command, "output": output_text}
    if merging:
        updated, next_action = text, ""
    elif step[0] == "3":
        # Move the whole cursor so resume and step guidance follow the roadmap, not just Next action.
        loop_step, _, next_action = roadmap.position(_roadmap(path)[1], _checks(path))
        updated = _move(text, loop_step, f"Check {evidence['id']} {status.lower()} for {item}.", next_action)
        saved = _pending(updated, path)
    else:
        if passed and kind == "startup" and step[0] == "4":
            next_action = "Run a behavior check before completing this phase."
        elif passed:
            next_action = f"Use check_id {evidence['id']} in the checkpoint for the current work."
        else:
            next_action = "Read the first failure and its enclosing block. Repair the complete block, then rerun this check."
        updated = _edit_section(text, "## Resume Cursor", _field_changes({"Next action": next_action}))
    _atomic_write(path, updated)
    if bare and not any(eachs) and not passed and not detail and any(t.fields["test"] in before for t in bare):
        next_action += (" This check records no failing test for a task: it cannot say which of them failed. Its command has to begin with a runner such as pytest, "
                        f"unittest or vitest and end with test files of the tasks of {item} alone. Otherwise run check with --id of each task.")
    if first and not passed:
        next_action += batch.cut(tail)
    if untaken and error == "no-tests":
        next_action = detail
    elif says and not passed and not detail and not merging and (item is None or rm.items[item].kind == "module") and not red:
        next_action += f" After the repair run `work.py check{f' --id {item}' if item else ''}` again: it runs only what failed."
    elif failed and not passed and not any(eachs) and _only(command, failed):
        next_action += " After the fix, `check --rerun` runs only the failed tests; the whole command runs once more before the gate."
    return {
        **saved, "check_id": evidence["id"], "passed": passed, "exit_code": exit_code,
        "cwd": evidence["cwd"], "command": command, "output": output_text,
        "next_action": next_action, **({"failed_tests": failed} if failed else {}), **({"flaky_tests": flaky} if flaky else {}),
        **({"recorded": red} if red else {}), **({"not_recorded": left} if left else {}), **({"list": says} if says else {}),
    }


def _without_red(rm, checks, item, now):
    """The open tasks of an item whose test, as it is `now`, was not seen to fail."""
    return [t for t in (rm.items[item], *rm.descendants(item)) if t.kind == "task" and not t.done and "test" in t.fields and not any(
        roadmap.is_red(c, t.id, t.fields["test"]) and c["files"][t.fields["test"]] == now.get(t.fields["test"], c["files"][t.fields["test"]]) for c in checks)]


def _recorded(rm, tasks, files, batches, directory, root):
    """({task: why its test failed}, {task: why its failure is not recorded}) after a check that ran each of these test files by itself."""
    red, left = {}, {}
    came = {(directory / f).resolve(): f"ran no test{': ' * bool(why := batches.whys.get(f, ''))}{why or '.'}" if f in batches.none else batches.whys.get(f, "passes already.") for f in files}
    failed = {(directory / f).resolve() for f in batches.whys if f not in batches.none}
    for task in tasks:
        test = task.fields["test"]
        file = (root / test).resolve()
        if others := [t.id for t in rm.items.values() if t is not task and t.fields.get("test") == test]:
            left[task.id] = f"{test} also holds the test of {', '.join(others)}. Run check with --id {task.id}."
        elif file in failed:
            red[task.id] = came[file]
        else:
            left[task.id] = f"{test} {came.get(file, 'is not in the command.')}"
    return red, left


def _flaky(path, checks, command, directory, seconds, failed, silent=None):
    """Run the failed tests once more by themselves. Those that pass now are flaky: they are listed and go into the Backlog.
    A test that was flaky in the two checks of this command before counts as failing. Returns the flaky tests, or [] when the check fails."""
    alone = _only(command, failed)
    if not alone:
        return []
    with tempfile.TemporaryFile() as output:
        try:
            if _run(_executable(alone, directory), directory, seconds, output, silent):
                return []
        except (subprocess.TimeoutExpired, OSError):
            return []
    before = [c.get("flaky", []) for c in checks if private.same(c.get("command"), command)][-2:]
    if len(before) == 2 and any(all(test in one for one in before) for test in failed):
        return []  # flaky three times in a row: it fails
    listed, doc = path.parent.parent / "docs" / "flaky.md", path.parent.parent / "docs" / "roadmap.md"
    log = listed.read_text(encoding="utf-8") if listed.is_file() else "# Flaky tests\n\nTests that failed once and passed when they ran again by themselves. Make each one reliable.\n"
    _made(listed)
    _atomic_write(listed, log.rstrip("\n") + "\n" + "".join(f"- {date.today()} `{test}`\n" for test in failed))
    if doc.is_file():
        _atomic_write(doc, _backlog(doc.read_text(encoding="utf-8"), "flaky", "".join(f"- Backlog: `{test}` failed once and passed alone; make it reliable.\n" for test in failed)))
    return failed


def _latest_check(path, step, *, exact=False):
    for entry in reversed(_checks(path, recent=True)):
        check_step = entry.get("step")
        if exact and check_step != step:
            continue
        fields = {"id", "command", "cwd", "exit_code", "kind", "passed", "files"}
        if isinstance(check_step, str) and _phase(check_step) == _phase(step) and fields <= entry.keys():
            return entry
    return None


def _verified_check(path, check_id, step, covered_files, *, behavior, passed=True):
    if not check_id:
        raise ValueError("Run overlord_check and pass its check_id to this checkpoint.")
    evidence = _latest_check(path, step)
    if evidence and evidence["id"] != check_id:
        evidence = None
    if not evidence or evidence.get("passed") is not passed:
        needed = "passing" if passed else "failed"
        raise ValueError(f"Use the latest {needed} check_id from overlord_check in this phase.")
    if behavior and evidence["kind"] != "behavior":
        raise ValueError("Run a behavior check on the working project. A startup check is insufficient here.")
    if evidence.get("partial"):
        raise ValueError("A rerun of the failed tests proves only them. Run the whole command once more for this checkpoint.")
    hashes = evidence["files"]
    if any(relative not in hashes for relative in covered_files):
        raise ValueError("Include the checkpoint's changed files in the check's files.")
    if changed := _changed(path, evidence):
        raise ValueError(_stale(changed, "the check before checkpointing"))
    return evidence


def _handoff_details(path, note, evidence):
    command = shlex.join(evidence["command"])
    note += f"\n\nVerified from `{evidence['cwd']}` with `{command}`."
    setup = _latest_check(path, SETUP_STEP, exact=True)
    if not (setup and setup["kind"] == "startup" and setup["passed"] is True
            and setup["exit_code"] == 0 and isinstance(setup["files"], dict)):
        return note
    root = path.parent.parent.parent
    for name in setup["files"]:
        doc = PurePosixPath(name)
        if doc.suffix.lower() not in {".md", ".markdown", ".rst", ".txt"}:
            continue
        if not re.search(r"(?:^|[ _-])(?:run|launch|setup|start|quickstart|getting[ _-]started)(?:[ _-]|$)", doc.stem, re.I):
            continue
        try:
            relative, = _files(path, [name])
            if (root / relative).resolve() != root / relative:
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        target = "../../" + relative
        if not re.search(r"\]\(<?" + re.escape(target) + r"(?=[>#)\s])", unquote(note)):
            note += f" [Launch instructions]({quote(target)})"
        break
    return note


def _reviewed_criteria(path, markdown, check_id):
    rows = re.findall(r"^- ([A-Z]+-\d+):[ \t]*(.+)$", _in_scope(path), re.M)
    review = _project_doc(path, "validation-results.md").read_text(encoding="utf-8")
    evidence = markdown + ("\n" + review if check_id and check_id in review else "")
    cited = set(re.findall(r"\b[A-Z]+-\d+\b", evidence))
    missing = [f"{identifier}: {criterion}" for identifier, criterion in rows if identifier not in cited]
    if missing:
        raise ValueError("Give the observed result for each accepted criterion. Still missing:\n" + "\n".join(missing))


def _checkpoint(text, path, phase, markdown, files, outcome):
    number, next_step, filename, substeps, completes = PHASES[phase]
    records = []
    if phase != "handoff" and outcome not in {"passed", "failed"}:
        raise ValueError("Give the real check outcome as passed or failed.")
    if outcome == "failed":
        next_step = FAILED_STEP[phase]
        message = f"{phase.capitalize()} needs fixes; details recorded."
    else:
        text = _complete_substeps(_complete_step(text, number) if completes else text, *substeps)
        message = f"{phase.capitalize()} recorded."
        if phase == "handoff":
            doc, rm = _roadmap(path)
            rm.finish(_archive(path, rm).exists())
            records.append((doc, rm.render()))

    if files:
        markdown += "\n\nFiles: " + ", ".join(files)
    doc = _project_doc(path, filename)
    heading = f"## {date.today()}" + (f" — {outcome.capitalize()}" if outcome else "")
    records.insert(0, (doc, _record(doc.read_text(encoding="utf-8"), heading + "\n\n" + markdown)))
    return _move(text, next_step, message), records


def _refresh_map(path, text):
    """Keep the component map current. A problem is reported, and never stops the step that saved evidence."""
    if not codemap.supported(path.parent.parent.parent):
        return {}
    try:
        made = codemap.update(path, _project_fields(text)["name"], nearby=True)
    except codemap.NoCode:
        return {}
    except Exception as error:  # noqa: BLE001
        return {"map": {"error": f"{error} Fix it, then run work.py map."}}
    return {"map": {key: made[key] for key in ("changed", "undescribed", "without_layer", "broken_rules", "worth_a_look") if key in made}} if made.keys() & {"changed", "broken_rules"} else {}


def _bare_report(path, name):
    """What an evaluation report lacks, or ""."""
    file = path.parent.parent.parent / name
    text = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
    missing = [h for h in ("Candidates", "Workload", "Measurements", "Decision", "Revisit when") if not re.search(rf"^#+ .*\b{h}\b", text, re.M | re.I)]
    return f"{name} has no heading {', '.join(missing)}. See 3_development_loop/4_build_task/evaluation/skills.md, then check it again." if text and missing else ""


def _against_architecture(path, text):
    """Why a module may not pass yet, or "". A map that cannot be read stops nothing here."""
    if not codemap.supported(path.parent.parent.parent):
        return ""
    try:
        broken = codemap.check_rules(path, _project_fields(text)["name"])
    except Exception:  # noqa: BLE001
        return ""
    return ("The code goes against the architecture. " + ". ".join(broken[:8]) + (f". And {len(broken) - 8} more" if len(broken) > 8 else "") +
            f". Repair it. If it has to be so, ask the user and write it in graph.md under “{codemap.EXCEPTIONS}” as `- a → b: reason`.") if broken else ""


def _show_status(path, text, running=None):
    """Keep the page for the user current. It is no record, so a problem with it stops nothing."""
    try:
        saved = {**_pending(text, path), "stop": _stopping(path)}
        try:
            rm = _roadmap(path)[1]
            saved["time"] = _time_spent(path, rm)
        except (OSError, ValueError):
            rm = None
        return status.write(path, saved, rm, _project_fields(text)["name"], running)
    except Exception:  # noqa: BLE001
        return None


def _lines(root):
    """(current branch, the stable branch, the one that collects, what exists). None without git or before the first commit."""
    if _git(root, "rev-parse", "--verify", "--quiet", "HEAD") is None:
        return None
    local = set((_git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads") or "").split())
    there = {n.partition("/")[2] for n in (_git(root, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin") or "").split()}
    default = (_git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip().partition("/")[2]
    known = local | there
    dev = next((n for n in ("dev", "develop", "development") if n in known), "dev")
    main = default if default and default != dev else next((n for n in ("main", "master", "trunk") if n in known), "main")
    return (_git(root, "branch", "--show-current") or "").strip(), main, dev, local, known


def _own_module(root):
    """The module that the current branch is named after, such as M3 for m3-save-the-file or m3-fix, or ""."""
    named = re.match(r"m(\d+)(?!\d)", (_git(root, "branch", "--show-current") or "").strip(), re.I)
    return f"M{named[1]}" if named else ""


def _ahead(root, dev, head="HEAD", code=False):
    """The copy of dev, local or of the server, that has commits which this branch lacks, or "". `code`: commits that change only Overlord's records do not count."""
    records = (_git(root, "rev-parse", "--show-prefix") or "").strip() + "overlord/"
    alone = lambda name: (new := _git(root, "diff", "--name-only", "--no-renames", "-z", f"{head}...{name}")) is not None and all(n.startswith(records) for n in new.split("\0") if n)  # noqa: E731
    return next((name for name in (f"origin/{dev}", dev) if _git(root, "rev-parse", "--verify", "--quiet", name)
                 and _git(root, "merge-base", "--is-ancestor", name, head) is None and not (code and alone(name))), "")


def _seen(root, rm, fields, name, place):
    """Whether nothing but tests changed in the last commit since a hunt or review, whose code `fields` names by its git tree."""
    words = fields.get(name, "").split()
    if len(words) <= place or not re.match(r"\d{4}-", words[0]) or _git(root, "cat-file", "-e", words[place]) is None:
        return False
    is_code = project_files.code_names(root)
    return not [n for n in _names(root, "diff", "--name-only", "--no-renames", "--relative", words[place], "HEAD") if is_code(n) and not _is_test(rm, n)]


def _yeses_file(root):
    """Where git keeps the merges that the user said yes to, beside the rules: on this computer, for every folder and branch of the project, and in no commit."""
    return rules.with_name(rules.name.replace("overlord-rules", "overlord-merges", 1)) if (rules := _said_here(root)) else None


def _merge_approved(root):
    """{"merge_approved": [{"branch", "into", "head", "at", "words"}]}: the merges that the user said yes to, or {}. `head` is the last commit of the branch.
    A yes ends with the next commit. One to a merge into dev stays when the commits since then hold nothing but Overlord's own records, and `_merge` moves it on
    when it brought dev in without a conflict: else the user is asked again whenever another module is in dev first."""
    try:
        text = file.read_text(encoding="utf-8", errors="replace") if (file := _yeses_file(root)) else ""
    except OSError:
        text = ""
    if not text or not (lines := _lines(root)):
        return {}
    said, dev, found = {}, lines[2], []
    for line in text.splitlines():
        with contextlib.suppress(ValueError, KeyError, TypeError):  # half a line, as after a power cut
            one = json.loads(line)
            said[one["branch"], one["into"]] = one
    left = {into: _not_in(root, into) for into in {into for _, into in said}}  # asked once for all, since the file keeps every yes there was
    for (branch, into), one in said.items():
        tip = left[into].get(branch)
        if (tip and one.get("head") and (tip == one["head"] or into == dev and _only_records(root, one["head"], tip))
                and not any(_holds(root, there, branch) for there in (f"refs/remotes/origin/{into}", f"refs/heads/{into}"))):
            found.append({**one, "head": tip})
    return {"merge_approved": found} if found else {}


def _not_in(root, into):
    """{branch: its last commit} of those here that are not in this branch, neither here nor on the server."""
    listed = [_git(root, "for-each-ref", "--format=%(refname:lstrip=2) %(objectname)", f"--no-merged={there}/{into}", "refs/heads") for there in ("refs/heads", "refs/remotes/origin")]
    found = [dict(line.split() for line in one.splitlines()) for one in listed if one is not None]  # None: there is no such branch
    return {name: tip for name, tip in found[0].items() if all(name in one for one in found)} if found else {}


def _only_records(root, old, new):
    """Whether each commit since `old` changed nothing but Overlord's own records, without a merge."""
    if _git(root, "merge-base", "--is-ancestor", old, new) is None or _git(root, "rev-list", "--merges", "-n1", f"{old}..{new}") != "":
        return False
    names, place = _git(root, "log", "--format=", "--name-only", "--no-renames", "-z", f"{old}..{new}"), (_git(root, "rev-parse", "--show-prefix") or "").strip()
    return names is not None and all(name.startswith(place) and merging.is_own_record(name[len(place):]) for name in names.replace("\n", "").split("\0") if name)


def _only_here(root, dev, their):
    """What a commit that is merged in brings of the code that lies only in the dev of this computer: [file]. The user knows dev as the server has it.
    Without one there, dev is what it is here."""
    server = f"refs/remotes/origin/{dev}"
    if _git(root, "rev-parse", "--verify", "--quiet", server) is None or _git(root, "merge-base", "--is-ancestor", their, server) is not None or _only_records(root, server, their):
        return []
    return [n for n in _names(root, "diff", "--name-only", "--no-renames", "--relative", f"{server}...{their}") if not merging.is_own_record(n)] or [f"other commits than origin/{dev}"]


def _say_yes(root, branch, into, head, at="", words=""):
    """Write down that the user said yes to this merge, or with no `head` that they took it back."""
    durable.append(_yeses_file(root), json.dumps({"branch": branch, "into": into, "head": head, "at": at or f"{datetime.now():%Y-%m-%d %H:%M}", **({"words": words} if words else {})}, ensure_ascii=False) + "\n")


def _merge_as_said(path, trailers, approved, into, words, cancel):
    """`merge`, and with `approved` the user's yes to exactly this merge: into dev from the branch of a module, into main from dev, or `into`."""
    root = _root(path)
    if not approved and not cancel:
        if into or words:
            raise ValueError("--into and --markdown belong to merge --approved, after the user's yes to this merge.")
        return _merge(path, trailers)
    if approved and not cancel and not words.strip():
        raise ValueError("Pass what the user said to this merge with --markdown. Without their words there is no yes.")
    if not (lines := _lines(root)):
        raise ValueError("merge needs a git repository with a commit.")
    now, main, dev, _, known = lines
    into = into or (main if now == dev else dev)
    if into not in (main, dev) or now in ("", into, main):
        raise ValueError(f"A yes is for a merge into {dev} or {main}, and is said on the branch that goes there. This is {now or 'no branch'}.")
    if cancel:
        _say_yes(root, now, into, "")
        return {**_merge_approved(root), "next_action": f"{now} does not go into {into} until the user says yes again."}
    if into not in known:
        raise ValueError(f"There is no branch {into} yet.")
    if (module := _roadmap(path)[1].items.get(_own_module(root))) and "signoff" not in module.fields:
        raise ValueError(f"{module.id} is not signed off yet. Ask the user about its merge after that.")
    if _inside(root, _tip(root, now), into):
        raise ValueError(f"{into} has everything of {now} already.")
    say = lambda: _say_yes(root, now, into, _tip(root, now), words=" ".join(words.split()))  # noqa: E731
    if into == dev:
        result = _merge(path, trailers, say)
        if "conflicts" in result:
            result["next_action"] += " The user did not say yes to that: ask again when it is put together, and add --approved then."
    elif mine := unsaved.unsaved(root, ".", new=False):
        raise ValueError(f"Commit {_few(mine)} first.")
    else:
        say()
        result = {"next_action": f"The user said yes: {now} goes into {into} as it is now. Another commit on {now} needs another yes."}
    return {**result, **_merge_approved(root)}


HOOK = "a hook of git changed the commit"


def _no_yes(why):
    return f" The user's yes does not hold for this merge, since {why}. Ask them again and say that, then run work.py merge --approved --markdown \"<their words>\"."


def _merge(path, trailers=(), say=None):
    """Bring dev into the branch of a module and settle Overlord's records, or settle a merge that is in progress. A conflict in the
    project's own files stops it, and the next call goes on from there. `say` writes down the user's yes to the commit that stands then."""
    root = _root(path)
    if not (lines := _lines(root)):
        raise ValueError("merge needs a git repository with a commit.")
    now, main, dev, *_ = lines
    run = lambda *args: subprocess.run(["git", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",  # noqa: E731
                                       errors="replace", timeout=300, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_EDITOR": "true"})
    other = lambda: (_git(root, "rev-parse", "--verify", "--quiet", "MERGE_HEAD") or "").split()[:1]  # noqa: E731
    result, kept, yes = {}, None, None
    if not other():
        if now in ("", dev, main):
            raise ValueError(f"You are on {now or 'no branch'}. Switch to the branch of the module: it takes {dev} in, and then goes into {dev} without a conflict in Overlord's records.")
        listed = [entry[3:] for entry in (_git(root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=no", "--", ".") or "").split("\0") if entry]
        if mine := unsaved.unsaved(root, ".", new=False):
            raise ValueError(f"Commit {_few(mine)} first." + " If git refuses that, its answer says what to repair." * (NOTES in mine))
        if _git(root, "remote", "get-url", "origin") and run("fetch", "--quiet", "origin", dev).returncode:
            result["not_fetched"] = f"The server did not answer, so this is the {dev} that this computer knows."
        if not (source := _ahead(root, dev)):
            rm = _roadmap(path)[1]
            _put_right(root)
            if _git(root, "status", "--porcelain", "--", NOTES):
                was = _tip(root, now)
                run("add", "--", NOTES)  # git may not know them yet
                done = run("commit", "--quiet", "-m", "The rules as the user said them last", *(f"--trailer={t}" for t in trailers), "--", NOTES)
                if done.returncode:
                    run("reset", "--quiet", "--", NOTES)
                    raise ValueError(f"Git did not commit {NOTES}, where the user's rules stand. Repair that, commit this file, then run work.py merge again. Git said: {(done.stderr or done.stdout).strip()[-600:]}")
                result["committed"] = (_git(root, "rev-parse", "--short", "HEAD") or "").strip()
            other_code = say and "committed" in result and not _only_records(root, was, _tip(root, now))
            if say and not other_code:
                say()
            due = _merge_check(path, rm)
            return {"merged": "", **result, "version": rm.version, **_new_tags(root, rm, dev), **due,
                    "next_action": f"Nothing to do: {now} has everything that is in {dev}." + (f" {_to_merge(path, due)}" if due else "") + _no_yes(HOOK) * bool(other_code)}
        kept, said = merging.of_this_computer(root), _merge_approved(root).get("merge_approved", ())
        if listed:
            run("checkout", "--quiet", "HEAD", "--", ".")  # only what Overlord makes again
        done = run("-c", "rerere.autoupdate=false", "merge", "--no-ff", "--no-commit", source)  # what git remembers of an earlier conflict is looked at again
        if not other():
            raise ValueError((done.stderr or done.stdout).strip()[-600:])
        result["merged"] = source
        yes = next((one for one in said if (one["branch"], one["into"]) == (now, dev)), None)
    head, (their,) = (_git(root, "rev-parse", "HEAD") or "").strip(), other()
    private_ones = _only_here(root, dev, their)
    made = merging.once(root, f"{head} {their}", lambda: merging.settle(root, head, their, head_first=now in (dev, main), kept=kept))
    result.update({key: value for key, value in made.items() if key != "faults"})
    if left := merging.conflicts(root, made.get("faults", ())):
        return {**result, "conflicts": left, "next_action": "Put these files together by hand, so that both changes hold, and ask only where these contradict each other. Then `git add` them and run work.py merge again. It then says which tests are due."}

    text, (doc, rm) = path.read_text(encoding="utf-8"), _roadmap(path)
    own = rm.items.get(rm.focus)
    if own and "signoff" not in own.fields:  # what others merged needs no second hunt or review on this branch
        tree = _source_tree(root)[:12]
        if _seen(root, rm, own.fields, "hunted", 2):
            own.fields["hunted"] = f"{own.fields['hunted'].split()[0]} {_code_state(root)} {tree}".strip()
        if _seen(root, rm, own.fields, "inspected", 1):
            own.fields["inspected"] = f"{own.fields['inspected'].split()[0]} {tree}".strip()
        _atomic_write(doc, rm.render())
    theirs = (_git(root, "show", f"{their}:./{merging.INFO}") or text).replace("\r\n", "\n")
    step = lambda one: _read_cursor(one, path)["step"] or ""  # noqa: E731
    if step(text).startswith("3."):
        following, _, action = roadmap.position(rm, _checks(path))
        if following != "4.1":
            text = _move(text, following, f"{result.get('merged') or their[:7]} merged into {now}.", action)
        elif step(theirs).startswith("3."):
            text = _move(_complete_step(text, 3), "4.1", f"{result.get('merged') or their[:7]} merged into {now}.")
        else:  # the project is further there
            text = text.replace(merging._parts(text)[merging.CURSOR], merging._parts(theirs)[merging.CURSOR])
        _atomic_write(path, text)
    if codemap.supported(root):
        try:
            codemap.update(path, _project_fields(text)["name"])
        except Exception as error:  # noqa: BLE001
            result["map"] = f"{error} Fix it, then run work.py map."
    if not _out_of_git(root):
        _not_in_git(path.parent.parent / "docs")
    if now not in (dev, main):
        _put_right(root)
    for place in () if _out_of_git(root) else (merging.BOARD, merging.INFO, merging.GRAPH, NOTES, unsaved.IGNORED, "overlord/docs/map"):
        run("add", "-A", "--", place)
    tree = run("write-tree").stdout.strip()
    done = run("commit", "--quiet", "--no-edit", *(f"--trailer={t}" for t in trailers))
    if done.returncode:
        raise ValueError(f"Everything is put together, but git did not commit: {(done.stderr or done.stdout).strip()[-600:]} Repair that, then run work.py merge again.")
    _show_status(path, text)
    here = f"it brought in what only the {dev} of this computer has: {_few(private_ones)}" if private_ones else ""
    why = here or HOOK * ((_git(root, "rev-parse", "HEAD^{tree}", "HEAD^1", "HEAD^2") or "").split() != [tree, head, their])
    if say and not why:
        say()
    elif yes and not why:  # nobody had to settle a conflict, or this were another call
        _say_yes(root, now, dev, _tip(root, now), yes["at"], yes.get("words", ""))
    told = _no_yes(why) if why and (say or yes) else f" Say it when you ask about the merge: {here}." if here and now not in (dev, main) else ""
    tags, due = _new_tags(root, rm, dev), {} if now in (dev, main) else _merge_check(path, rm)
    new = "" if _out_of_git(root) or update.version(root) == update.version(root, head) else f"This brought {update._name(update.version(root))} of Overlord: read overlord/agent.md again. "
    return {**result, "committed": (_git(root, "rev-parse", "--short", "HEAD") or "").strip(), "version": rm.version, "problems": roadmap.verify(rm, _checks(path)) + _unlinked(path, rm), **tags,
            **due, "next_action": new + "Commit nothing else." if now in (dev, main) else f"{new}{_to_merge(path, due) if due else 'Go on with the module.'} When another branch goes into {dev} before it, run work.py merge again.{told}"}


def _new_tags(root, rm, dev):
    """The tags of the modules that are signed off here and not in dev yet. They belong on the merge into dev."""
    there = next(filter(None, (_git(root, "show", f"{name}:./{merging.BOARD}") for name in (f"origin/{dev}", dev))), "")
    try:
        known = {i.id for i in Roadmap.parse(there.replace("\r\n", "\n")).items.values() if "version" in i.fields}
    except RoadmapError:
        known = set()
    tags = {i.id: f"v{i.fields['version']}" for i in rm.items.values() if i.id not in known and i.fields.get("version") and not versions.old(i.fields["version"])}
    if tags and _out_of_git(root):  # dev holds no roadmap to compare with: what is new here is of this branch's module, and has no tag yet
        own, made = _own_module(root), set((_git(root, "tag", "--list") or "").split())
        tags = {i: tag for i, tag in tags.items() if tag not in made and (not own or rm.module_of(i) == own)}
    return {"tag_after_merge": tags} if tags else {}


def _made_for(start, local, known):
    """The branch that a module has already, such as m3-save-the-file for m3, or "". Its title may have changed since."""
    return next((n for n in (*sorted(local), *sorted(known - local)) if re.match(rf"{start}(?!\d)", n, re.I)), "")


def _begins(mod):
    """How the name of the branch begins on which this module is built, tidied up or repaired now."""
    return mod.id.lower() + ("-tidy" if roadmap.tidying(mod) else "-fix" if "signoff" in mod.fields else "")


def _lost(root, name):
    """Whether git keeps this branch for a worktree whose folder somebody deleted: it opens it nowhere else until then."""
    place = (_git(root, "for-each-ref", "--format=%(worktreepath)", f"refs/heads/{name}") or "").strip()
    return bool(place) and not (Path(place) / ".git").exists()


def _copies(root, made, local):
    """Both copies of a branch count: the server may have newer commits than this computer."""
    there = f"refs/remotes/origin/{made}"
    return [f"refs/heads/{made}"] * (made in local) + [there] * (_git(root, "rev-parse", "--verify", "--quiet", there) is not None)


def _elsewhere(root, mod):
    """The other folder in which the branch of this module is open, or "". Git allows a branch in one folder only."""
    found = [line.split("\0") for line in (_git(root, "for-each-ref", "--format=%(HEAD)%00%(refname:short)%00%(worktreepath)", "refs/heads") or "").splitlines()]
    own = [(here, place) for here, name, place in found if re.match(rf"{_begins(mod)}(?!\d)", name, re.I)]
    return "" if any(here == "*" for here, _ in own) else next((place for _, place in own if place and (Path(place) / ".git").exists()), "")


def _built_elsewhere(root, rm, module, place):
    """What to do in this folder while a module is being built in another one."""
    dev, names = (_lines(root) or ("", "", "dev"))[2], lambda mods: " and ".join(filter(None, (", ".join(m.id for m in mods[:-1]), mods[-1].id)))  # noqa: E731
    ready, could = ([m for m in mods if not _elsewhere(root, m)] for mods in roadmap.beside(rm, module))
    begin = f" {names(ready)} can begin beside it: `work.py parallel` gives the `start`." if ready else ""
    plan = (f" Plan {names(could)} here, {'each ' * (len(could) > 1)}with files of its own under `owns:`, and commit that on {dev}: then it can be built beside {module}." if could else "")
    ahead = "" if begin + plan or not rm.parallel_on else next((f" {roadmap._plan_ahead(rm, m, lacks)[2]} Commit it on {dev}." for m, lacks in roadmap.plans_ahead(rm) if not rm.children(m.id)), "")
    return {"item": module, "built_in": place, **({"step_file": f"overlord/{STEPS['3.1'][0]}/skills.md"} if could or ahead else {}),
            "next_action": f"{module} is being built in {cleanup._short(root, Path(place))}: go on with it there, not here."
                           + (begin + plan + ahead or f" Nothing is left to do here until it is merged into {dev}.")}


def _start(root, module):
    """What a module that is built beside others gets: its branch, the branch that it is merged into, and the command that makes its worktree.
    A branch whose commits are all in dev begins again from there: it may be older than the plan."""
    _, main, dev, local, known = _lines(root) or ("", "main", "dev", set(), set())
    made = _made_for(module.id.lower(), local, known)
    name = made or roadmap.branch_name(module)
    own = made and any(_git(root, "merge-base", "--is-ancestor", copy, dev) is None for copy in _copies(root, made, local))
    line = f"git worktree add ../{root.name}-{name} " + (name if own else f"-{'B' if made else 'b'} {name} {dev}")
    return {"branch": name, "base": dev, "start": line}


def _plan_on_dev(root, rm, module, step, lines):
    """What to do in the project's own folder while modules may be built in parallel, or None where the usual rule holds. Their worktrees start from
    dev, so the plan has to be there. Git allows a branch in one worktree only, so this folder stays on dev."""
    now, main, dev, _, known = lines
    places = (_git(root, "rev-parse", "--git-dir", "--git-common-dir") or "").splitlines()
    planning, together = step in ("3.1", "3.2", "3.3") or bool(_elsewhere(root, rm.items[module])), rm.items[module] in roadmap.parallel(rm)
    if len({(root / place).resolve() for place in places}) != 1 or not (planning or together):
        return None  # a worktree is the place of its module, and a module beside which nothing is built gets its branch here
    why = f"With parallel modules their plan is made and committed on {dev}, and this folder stays there"
    if now == dev:
        return "" if planning else f"{why}. Then each module that `work.py parallel` lists gets its worktree by the `start` it gives. Build none of them here."
    if now == main:
        return f"{why}: `" + ("" if dev in known else f"git branch {dev} {main}` and then `") + f"git switch {dev}`."
    if not (named := re.match(r"m(\d+)(?!\d)", now, re.I)):
        return None
    if f"M{named[1]}" != module:
        return f"{why}: `git switch {dev}`."
    base = (_git(root, "merge-base", dev, "HEAD") or "").strip()
    if not base or any(not n.startswith(("overlord/", "docs/")) for n in _names(root, "diff", "--name-only", "--no-renames", "--relative", base, "HEAD") + (_open(root) or [])):
        return None  # its code has begun here
    first = "" if _git(root, "merge-base", "--is-ancestor", dev, "HEAD") is not None else "`work.py merge`, then "
    return f"{why}. Commit the plan, then {first}`git switch {dev}` and then `git merge --ff-only {now}`."


def _branch(root, rm, item, step=""):
    """What to do when the current branch is not the one for this module, or ""."""
    lines, module = _lines(root), rm.module_of(item) if item in rm.items else ""
    if not lines or not module:
        return ""
    now, main, dev, local, known = lines
    fix, tidy = "signoff" in rm.items[module].fields, roadmap.tidying(rm.items[module])
    other = re.match(r"m(\d+)(?!\d)", now, re.I)
    if now and rm.parallel_on and not fix and (said := _plan_on_dev(root, rm, module, step, lines)) is not None:
        return said
    if _elsewhere(root, rm.items[module]) or not fix and module != rm.focus and _out_of_git(root) and roadmap.lacking(rm, rm.items[module]):
        return ""  # git would refuse, and the next action says where the module is built; a plan that is made ahead is in no commit
    if now and now not in (main, dev) and (fix or not other or f"M{other[1]}" == module):
        return ""
    start = _begins(rm.items[module])
    made = _made_for(start, local, known)
    before = rm.items.get(f"M{other[1]}") if other else None
    if not (fix or made) and before and "signoff" in before.fields and ((root / f"overlord/docs/checks/{module}.md").is_file() or any(d.done for d in rm.descendants(module))):
        return (f"{module} was begun on {now}, the branch of {before.id}, which is finished. Give the branch the name of the module whose work it holds, and go on here: "
                f"`git branch -m {roadmap.branch_name(rm.items[module])}`. What {dev} lacks of {before.id} goes in with it. See Branches in overlord/agent.md.")
    source = dev if dev in local or dev not in known else f"origin/{dev}"
    name = start if fix else roadmap.branch_name(rm.items[module])
    if not now and not (_git(root, "for-each-ref", "--contains", "HEAD", "refs/heads", "refs/remotes") or "").strip():
        fresh = next(n for n in (name, *(f"{name}-{i}" for i in range(2, 100))) if n not in known)
        return f"You are on no branch, and no branch holds the last commits. Keep them first: `git switch -c {fresh}`. See Branches in overlord/agent.md."
    copies, prune = _copies(root, made, local), "git worktree prune` and then `" if made and _lost(root, made) else ""
    if made and dev in known and all(_git(root, "merge-base", "--is-ancestor", copy, source) is not None for copy in copies):
        go = f"git switch --no-track -C {made} {source}"  # its work is in dev already: begin again from there
    elif made:
        go = f"git switch {made}" + ("` and then `git pull" if len(copies) > 1 else "")
    else:
        go = f"git switch --no-track -c {name} {source}"
        if dev not in known:
            go = f"git branch {dev} {main if main in known else now or 'HEAD'}` and then `{go}"
    behind = f"{behind} is finished and not in {dev} here: merge it first, or bring {dev} up to date. Then: " if (behind := _behind(root, rm, module, every=fix)) else ""
    behind = behind or (f"Commit what is open on {now} first. Then: " if other and _open(root) else "")
    return f"{behind}{'The tidying up after ' if tidy else 'A fix of ' if fix else ''}{module} gets its own branch, made from an up-to-date {dev}: `{prune}{go}`. You are on {now or 'no branch'}. See Branches in overlord/agent.md."


def _inside(root, one, other):
    """Whether a commit is in this branch, here or on the server."""
    return any(_git(root, "merge-base", "--is-ancestor", one, there) is not None for there in (f"refs/heads/{other}", f"refs/remotes/origin/{other}"))


def _holds(root, copy, branch):
    """Whether dev has all that a branch brings, also when it was squashed: a merge would change nothing. None when git cannot tell."""
    merged = (_git(root, "merge-tree", "--write-tree", copy, f"refs/heads/{branch}") or "").split()
    return merged[0] == (_git(root, "rev-parse", f"{copy}^{{tree}}") or "").strip() if merged else None


def _went_in(root, branch, dev):
    """Whether a branch is in dev, also when its pull request was squashed. When dev changed the same lines since, only GitHub knows: it is asked once dev has
    something that the branch lacks, but not by commands that only look."""
    return (_inside(root, f"refs/heads/{branch}", dev) or any(_holds(root, copy, branch) for copy in _copies_of_dev(root))
            or bool(_ahead(root, dev, f"refs/heads/{branch}") and _remote(root) and _on_github(root, branch, _tip(root, branch), dev, now=False)[0]))


def _also_changed(root, rm):
    """{"also_changed": {branch: files}}: what this branch changed and an unfinished or unmerged one of another module changed too, or {}."""
    lines = _lines(root)
    beside = {name for module, name in _beside(root)[1].items() if module in rm.items and name != lines[0] and ("signoff" not in rm.items[module].fields or not rm.in_dev(module))}
    if not beside:
        return {}
    base = next((one for one in (f"origin/{lines[2]}", lines[2]) if _git(root, "rev-parse", "--verify", "--quiet", one) is not None), "HEAD")
    names = lambda name: {n for n in _names(root, "diff", "--name-only", "--no-renames", "--relative", f"{base}...{name}") if n.split("/")[0] not in WORKFLOW_ROOTS}  # noqa: E731
    mine = names("HEAD") | {n for n in _open(root) or [] if n.split("/")[0] not in WORKFLOW_ROOTS}
    both = {name: sorted(mine & names(name)) for name in sorted(beside)} if mine else {}
    return {"also_changed": found} if (found := {name: files for name, files in both.items() if files}) else {}


def _behind(root, rm, module="", every=True):
    """The branch of a finished module, other than this one, that dev lacks, or "". Only while git leaves Overlord out: the roadmap is then the
    same on every branch, and says that a module is signed off also where its code is missing. Not `every`: one that counts as merged, as it began before v0.21."""
    if not _out_of_git(root):
        return ""
    dev, local = _lines(root)[2:4]
    for name in sorted(local):
        found = re.match(r"m(\d+)(?!\d)", name, re.I)
        it = rm.items.get(f"M{found[1]}") if found else None
        if it and it.id != module and "signoff" in it.fields and "merged" not in it.fields and (every or rm.in_dev(it.id)) and all(d.done for d in rm.descendants(it.id)) and not _went_in(root, name, dev):
            return name
    return ""


def _branch_settings(root):
    """(whether the agent merges into dev without asking, whether it asks Copilot for reviews). Anything unclear means no. For main there is no such setting."""
    try:
        config = json.loads((root / BRANCH_CONFIG).read_text(encoding="utf-8"))
        return config.get("merge_into_dev") == "auto", config.get("copilot_review") is True
    except (OSError, ValueError, AttributeError):
        return False, False


_until = None  # when a command stops waiting for what it only sends by the way
_soon = None  # when it stops asking what git could not tell


def _gh(root, *args, said=""):
    """What GitHub's command line prints, or None when it is missing or not logged in. `said` is its input. ConnectionError when GitHub gives no answer."""
    seconds = min(60, round(_until - time.monotonic(), 1)) if _until else 60
    if seconds <= 0:
        raise issues.Later("there was no more time for it")
    try:
        done = subprocess.run(["gh", *args], cwd=root, input=said, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds)
    except OSError:
        return None
    except subprocess.TimeoutExpired:
        raise ConnectionError(f"no answer within {seconds} seconds") from None
    if done.returncode == 0:
        return done.stdout
    if done.returncode == 4 or "gh auth login" in done.stderr:
        return None
    raise ConnectionError("its limit of requests is used up" if "rate limit" in done.stderr.lower() else private.clean(done.stderr.strip()[-200:]) or "gh failed")


ASKS = {"resume", "gate", "weigh", "deviate", "handoff"}  # commands that want GitHub's answer of now; the others take one of the last minutes
_asks = False  # whether the command that runs is one of them
_looks = False  # whether it only looks: an agent and the app run such commands often, and wait for them


@functools.lru_cache(maxsize=None)
def _on_github(root, branch, tip, dev, now=True):
    """(whether a pull request brought this commit of the branch into dev, why nobody knows, whether it could be asked at all). Not `now`: whether that
    is so in dev as it is here. A no holds until dev moves, `status` does not ask at all, and nobody waits long for it."""
    global _until, _soon
    kept, of = _lock_path(root / "overlord/tooling/info.md").with_suffix(".github"), f"{branch} {tip} {dev}"  # the last answers, on this computer only
    here = " ".join(_git(root, "rev-parse", one) or "" for one in _copies_of_dev(root))
    try:
        known = {key: one for key, one in json.loads(kept.read_text(encoding="utf-8")).items() if isinstance(one, dict)}
        if last := known.get(of):
            fresh = 0 <= time.time() - last["at"] < 300
            if last["answer"][0] or _looks or (not _asks and fresh if now else last.get("dev") == here and (fresh or not last["answer"][1])):
                return tuple(last["answer"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        known = {}
    if _looks:
        return False, "", True  # as git says
    before, _soon = _until, _soon or time.monotonic() + 3  # for all such questions of a command together
    _until = _until or (None if now else _soon)
    try:
        found = _gh(root, "pr", "list", "--state", "merged", "--head", branch, "--base", dev, "--json", "headRefOid")
    except issues.Later:
        if before or now:
            raise
        return False, "", False
    except ConnectionError as error:
        answer = False, f"GitHub: {error}", True
    else:
        heads = [pr.get("headRefOid", "") for pr in json.loads(found or "[]")]
        answer = (any(head == tip or _git(root, "merge-base", "--is-ancestor", tip, head) is not None for head in heads),
                  "gh is missing or not logged in" if found is None else "", found is not None)
    finally:
        _until = before
    try:
        durable.write(kept, json.dumps(dict([*known.items(), (of, {"at": time.time(), "answer": answer, "dev": here})][-50:])))
    except OSError:
        pass  # it only saves a question
    return answer


def _tip(root, branch):
    return (_git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}") or "").strip() if branch else ""


def _remote(root):
    """Whether the project is on GitHub."""
    return "github.com" in (_git(root, "remote", "get-url", "origin") or "")


@functools.lru_cache(maxsize=None)
def _unmerged(root, module):
    """With merge_into_dev auto: what to do while the branch of a signed-off module is not merged into dev on GitHub, or "". Git says it alone
    when the branch is in the server's dev as last fetched. Without gh or a login nothing waits: the signoff said so once."""
    if not _branch_settings(root)[0] or not (lines := _lines(root)) or not _remote(root):
        return ""
    dev, local = lines[2], lines[3]
    branch = next((n for n in sorted(local) if re.match(rf"{module}(?!\d)(?!-fix|-tidy)", n, re.I)), "")
    tip, there = _tip(root, branch), f"refs/remotes/origin/{dev}"
    if not tip or _git(root, "merge-base", "--is-ancestor", tip, there) is not None or _holds(root, there, branch):
        return ""
    merged, why, asked = _on_github(root, branch, tip, dev)
    if merged or not asked:
        return ""
    if why:
        return (f"{module} is signed off, but whether {branch} is merged into {dev} could not be checked ({why}), so the next module waits. "
                "`git fetch origin` shows a finished merge without gh; then resume.")
    return (f"{module} is signed off, but {branch} is not merged into {dev} on GitHub, and merging into dev is auto. Push {branch}, open a pull request "
            f"into {dev}, merge it once merge_check in resume says may_merge (overlord/guides/merging.md), then plan the next module. "
            "A merge on this computer alone does not count.")


def _merges(root, rm, done="signoff", complete=False, bring=False):
    """Where finished work goes: a module into dev, and dev into main once its milestone is complete. `bring`: dev has commits that come in first."""
    lines = _lines(root)
    if not lines:
        return {}
    now, main, dev, *_ = lines
    handoff, tidy = done == "handoff", rm and any(roadmap.tidying(m) for m in rm.modules())
    steps = [] if now in (main, dev) or handoff and not now else [f"{now or 'the commits of this module'} into {dev}"]
    left = _few([f"{m.id} {m.title}" for m in roadmap.before_main(rm)]) if rm else ""
    if handoff or not tidy and not left and complete and any("signoff" not in m.fields for m in rm.modules()):  # else stages 4 and 5 come first
        steps.append(f"{dev} into {main}, as the milestone is complete")
    after = f"{dev} goes into {main} only after {left}, which repairs what a last quality check found." if left else ""
    if not steps:
        return {"merge": after} if left and complete else {}
    itself, copilot = _branch_settings(root)
    ask = "Then ask the user, and open a pull request for "
    if steps[0].endswith(f" into {dev}") and itself:
        own = f"Then push, open a pull request for {steps.pop(0)} and merge it without asking once merge_check in resume says may_merge, by overlord/guides/merging.md."
        if done == "signoff" and (why := _on_github(root, now, _tip(root, now), dev)[1] if _remote(root) else "the project has no GitHub remote"):
            own += f" Overlord cannot check that merge here ({why}): let the user confirm it, which `work.py wait --id {_own_module(root)} --outcome merged` records, and go on with what does not need it."
    else:
        own = ""
    person = f" Merging into {main} always needs the user." if own and steps else ""
    if rm and any(one.endswith(", as the milestone is complete") for one in steps) and (look := roadmap.unseen(rm)):
        person += f" Before {dev} goes into {main}: {look}"
    person += " Ask Copilot for a review of each pull request as soon as it is open (overlord/guides/merging.md)." if copilot else ""
    out = _out_of_git(root)
    said = " ".join(filter(None, (
        "" if out and not _open(root) else f"Commit the {done} first.",  # only records changed, and git leaves them out
        bring and f"Then run work.py merge: it brings {dev} in" + ("" if out else ", settles Overlord's records") + " and names the tag.",
        own, ask + ", and after that merge for ".join(steps) + "." if steps else "")))
    said = said if said.startswith("Commit") else said[5:6].upper() + said[6:]  # without the “Then ” of the next sentence
    return {"merge": said + person + (f" {dev} goes into {main} after the tidying up (3.8)." if tidy and not handoff else "") + f" {after}" * bool(left)}


def _due(root, rm):
    """(the branch, its module) of finished work that is not in dev yet, or None: that of this branch, or on dev the one that `_behind` names."""
    if not (lines := _lines(root)):
        return None
    now, _, dev, *_ = lines
    module = rm.items.get(_own_module(root))
    begun = module and roadmap.tidying(module) and module.fields["tidy"] != "due"
    if module and "signoff" in module.fields and not begun and all(d.done for d in rm.descendants(module.id)) and not _went_in(root, now, dev):
        return now, module
    if now == dev and (behind := _behind(root, rm)):
        return behind, rm.items[f"M{re.match(r'm([0-9]+)', behind, re.I)[1]}"]
    return None


def _merge_first(path):
    """The branch of a finished module that the agent merges without asking (`merge_into_dev`), while dev lacks it, or ""."""
    try:
        root = _root(path)
        due = _branch_settings(root)[0] and _due(root, _roadmap(path)[1])
    except (KeyError, OSError, ValueError):
        return ""
    return due[0] if due else ""


def _open_merge(root, rm, finished=False):
    """The merge that is still due for finished work, or "". For whoever only looks at the status."""
    lines = _lines(root)
    if not lines:
        return ""
    now, main, dev, *_ = lines
    if due := _due(root, rm):
        return f"{due[0]} into {dev}"
    signed = [m for m in rm.modules() if "signoff" in m.fields]
    if now == dev and signed and (finished or len(signed) < len(rm.modules())) and (finished or rm.completes(signed[-1])) and not roadmap.tidying(signed[-1]) and not roadmap.before_main(rm) and not _inside(root, "HEAD", main):
        return f"{dev} into {main}, as the milestone is complete"
    return ""


def _not_committed(root):
    """{file: its name as a git object} of all outside Overlord that differs from the last commit, "" for what is no file any more. None when it is too much to write down."""
    names = [n for n in _open(root) or [] if n.split("/")[0] not in WORKFLOW_ROOTS]
    if len(names) > 500:
        return None
    files, found = [n for n in names if (root / n).is_file()], dict.fromkeys(names, "")
    for at in range(0, len(files), 100):
        part = files[at:at + 100]
        found.update(zip(part, (_git(root, "hash-object", "--", *part) or "").split()))
    return found


def _new_code(root, rm, check, commit):
    """What a commit has that this check did not run on: code, and pages that the check or a test reads. None when that cannot be said."""
    beside = check.get("uncommitted")
    since = None if beside is None else _git(root, "diff", "--name-only", "--no-renames", "--relative", "-z", check.get("commit") or "none", commit)
    if since is None:
        return None
    there = {name: entry.split()[2] for entry in _names(root, "ls-tree", "-r", commit) for entry, _, name in [entry.partition("\t")]} if beside else {}
    names = {n for n in since.split("\0") if n and n not in beside} | {n for n, blob in beside.items() if there.get(n, "") != blob}
    record, named = project_files.records(root), _by_name(check)
    names = {n for n in names if n in named or not record(n)}
    old = lambda n: (_git(root, "show", f"{one}:./{n}") or "" for one in (check["commit"], commit))  # noqa: E731
    code = [n for n in names if (n in check["files"] or project_files._is_code(n)) and not (n in update.MARKS and update.own_lines(root, n, *old(n)))
            and (n in beside or not all(old(n)) or not project_files.same_code(n, *old(n)))]
    return sorted(code) or _read_by_tests(root, rm, commit, sorted(n for n in names if n.endswith(".md") and n.split("/")[0] not in WORKFLOW_ROOTS))


def _read_by_tests(root, rm, commit, pages):
    """Those of these pages that a test names, or that the project's settings give to one."""
    if not pages:
        return []
    try:
        given = links.settings(root)[1]
    except ValueError:
        given = {}
    lines = (_git(root, "grep", "--no-color", "-I", "-F", "-z", "-e", ".md", commit, "--", ".", ":!*.md", *(f":!{one}" for one in WORKFLOW_ROOTS)) or "").splitlines()
    said = "\n".join(line for place, _, line in (one.partition("\0") for one in lines) if _is_test(rm, place.partition(":")[2]))
    return [n for n in pages if PurePosixPath(n).name in said or any(_pattern(one).match(n) for one in given)]


def _for_merge(path, rm, module, tests):
    """The checks that say something about a finished module, the newest first: (check, those of these tests that it did not run)."""
    for check in reversed(_checks(path)):
        item = check.get("item")
        if check.get("partial") or check.get("error") in NO_RESULT or not (_in_module(item, module.id) if item else str(check.get("step"))[:1] in "45"):
            continue
        # The files of a check that Overlord made for a feature or a task name more tests than it ran.
        own = {*roadmap._task_tests(rm, item)} if check.get("list") and item not in (None, module.id) else {*tests}
        if {*tests} <= own and roadmap.ran(check, tests):
            yield check, []
        elif item == module.id or item in rm.items and roadmap.FIX.match(rm.items[item].title):
            yield check, [t for t in tests if t not in own or not roadmap.ran(check, [t])]


NO_RESULT = ("silent", "timeout", "changed", "oserror", "no-tests")  # the check did not come to its end, or says nothing about the code


def _copies_of_dev(root):
    dev = _lines(root)[2]
    return [name for name in (f"origin/{dev}", dev) if _git(root, "rev-parse", "--verify", "--quiet", name)]


def _came_in(root, check, new, commit):
    """The merge on this branch since this check that brought some of these files in, any code when they are None, or ""."""
    is_code = project_files.code_names(root)
    return next((m for m in (_git(root, "rev-list", "--first-parent", "--merges", f"{check.get('commit')}..{commit}", *(f"^{one}" for one in _copies_of_dev(root))) or "").split()
                 if any(is_code(n) if new is None else n in new for n in _names(root, "diff", "--name-only", "--no-renames", "--relative", f"{m}^1", m))), "")


def _kept(root, check, commit):
    """Whether the commit that a check ran on is still in this branch. After a rebase it is not, and dev may have brought in anything."""
    return _git(root, "merge-base", "--is-ancestor", check.get("commit") or "none", commit) is not None


def _module_files(path, rm, module, due):
    """What a module changed: since its branch left dev or took it in last, else since its first commit."""
    root = _root(path)
    return affected.changed_files(root, _fork(root, module.id, due) or _base(root, module.id, module.fields.get("was", ""))) if _lines(root) else []


def _fork(root, module, due=False):
    """The commit where the branch of this module left dev, or took it in last. "" on another branch, and once all of it is in dev, unless its merge is `due`."""
    if not (lines := _lines(root)) or _own_module(root) != module or not due and _inside(root, "HEAD", lines[2]):
        return ""
    there = _copies_of_dev(root)
    return (_git(root, "merge-base", "HEAD", *there) or "").strip() if there else ""


def _own_list(path, text, rm, item, step, due, given):
    """What a check without a command runs, by the table under Test runs in agent.md: (its parts, the files that it stands for, what it says about its choice).
    After a check that failed, or a repair, only what failed and what is new; for a merge always all. `given`: more files, and the test of a repair."""
    root, it, checks = _root(path), rm.items.get(item), _checks(path)
    if item and not it:
        raise ValueError(f"{item} is not in the roadmap.")
    suite = not due and (step == "3.8" or step in ("4.1", "4.2") and not item)
    if not suite and not it:
        raise ValueError("Pass --id with a roadmap item, or --command and --file.")
    there, is_code = lambda names: [n for n in names if (root / n).is_file()], project_files.code_names(root)
    mine = [it, *rm.descendants(item)] if it else []
    asked, own, record = given, there(dict.fromkeys(t.fields["test"] for t in mine if t.kind == "task" and "test" in t.fields)), project_files.records(root)
    given = [n for n in _files(path, given) if n in _by_name({"inputs": asked}) or not record(n)] if given else []
    named = {t.fields["test"]: t.id for t in rm.items.values() if "test" in t.fields}
    if not suite and not due and (bare := there(dict.fromkeys(t.fields["test"] for t in _without_red(rm, checks, item, _hash_files(root, own))))):
        own = bare  # they have to fail first, and those that did need not again
    else:
        bare = []
    if not suite and it.kind != "module":
        tests, every = own, {*named, *(n for n in _project_files(root) if links.NAMED.search(n))}
        files, says = [*given, *there(n for c in checks if c.get("item") in {t.id for t in mine} for n in c.get("files") or {})], {"own": len(own)}
    else:
        begun = it.fields.get("tidy", "").split()[1:] if suite and it else []
        changed = _names(root, "diff", "--name-only", "--relative", begun[2]) if len(begun) > 2 else [] if suite else _module_files(path, rm, it, due)
        helpers = {}
        new, direct, every = affected.of_module(root, _project_fields(text)["name"], changed, {posixpath.splitext(t)[1] for t in named} - {""}, helpers)
        helpers = {one: by for one, by in helpers.items() if one not in named}
        every |= {*named} & {*there(named)}
        new, direct = ([], []) if bare else (new, direct)
        chosen, files = sorted(every) if suite else list(dict.fromkeys([*own, *new])), [*given, *there(n for n in changed if is_code(n))]
        if suite and pipeline.whole(root):
            return [(".", ["python3", "overlord/tooling/pipeline.py"], [], False, [])], list(dict.fromkeys([*chosen, *files])) or [n for n in _project_files(root) if is_code(n)], {"pipeline": len(pipeline.steps(root))}
        files += [n for n in _project_files(root) if is_code(n)] if suite and not begun else []  # stage 4 speaks for the code as it is now
        last = None if bare or due and not {*given} & every else _last_list(rm, it, checks, step if suite else "", begun)
        failed = [n for n in there(last.get("failed_files", [])) if n not in helpers] if last else []
        if last and not last.get("passed") and not failed:
            last = None  # nobody can say what failed
        tests = list(dict.fromkeys([*chosen, *(n for n in asked if n in every)]))
        code = _new_code(root, rm, last, "HEAD") if last and not suite and _lines(root) else []
        came = code != [] and bool(not _kept(root, last, "HEAD") or _came_in(root, last, code, "HEAD"))
        if last and not came:
            old, now = last["files"], _hash_files(root, there(dict.fromkeys([*chosen, *last["files"]])))
            tests = there(dict.fromkeys([*failed, *(t for t in chosen if old.get(t) != now.get(t)), *(n for n in given if n in every)]))
            if not tests:
                raise ValueError(f"Check {last['id']} ran the tests of {item or 'the project'}, and they do not run again for each repair. "
                                 + ("Nothing changed since." if not (left := sorted(n for n, value in old.items() if now.get(n) != value)) else
                                    "Name the test of the repair: check --file TEST." if suite else f"{_few(left)} changed. Run {_again(path, rm, item, left)}."))
            files, says = [*files, *there(old)], {"after": last["id"], "again": len(tests)}
        elif suite:
            says = {"all": len(tests)}
        elif due or came:
            tests = list(dict.fromkeys([*tests, *failed]))
            says = {"own": len(tests)}
        else:
            says = {"own": len(tests), "direct": len(direct)} if len(direct) <= DIRECT else {"own": len(tests), "direct": 0, "left": len(direct)}
            tests += [t for t in direct if t not in tests] if says["direct"] else []
        if out := {one: f"{by} includes it as text, so it is no test of its own" for one, by in sorted(helpers.items()) if suite or one in changed or one in asked}:
            says["left_out"] = out
        if "after" not in says:
            files = [n for n in files if n in tests or n not in every]  # the evidence names no test that did not run
    if not tests:
        reports = [t.fields["report"] for t in mine if t.evaluation]
        raise ValueError(f"{item} has no test files, only a decision. Run its comparison: check --id {item} --command python3 --command SCRIPT --file SCRIPT --file {' --file '.join(reports)}." if reports and len(reports) == sum(t.kind == "task" for t in mine) else
                         "Overlord knows no test file of the project. Run the suite with --command and --file." if suite else
                         f"{item} has no test file yet: write {', '.join(t.fields.get('test', 'a test: path') for t in mine if t.kind == 'task') or 'its tasks'} first.")
    built, chosen, parts_of = [], tests, lambda c: [(one["cwd"], one["command"]) for one in c.get("parts") or [c]]
    ran = [[c for c in reversed(checks) if c.get("passed") is good and not c.get("partial") and c.get("exit_code") is not None] for good in (True, False)]
    whole, taught = {}, {}
    for c in ran[0] + ran[1]:
        task = rm.items.get(c.get("item"))
        for test in [task.fields["test"]] if task and "test" in task.fields else [] if c.get("list") else c.get("files") or {}:
            (whole if task and "test" in task.fields else taught).setdefault(test, parts_of(c)[0])
    if suite:  # these build and test everything below their file at once, also tests inside the code. After a failure that file stands for them
        for manifest, ending, words in (("Cargo.toml", ".rs", ["cargo", "test", "--workspace"]), ("go.mod", ".go", ["go", "test", "./..."])):
            places = sorted({posixpath.dirname(n) for n in _project_files(root) if posixpath.basename(n) == manifest}, key=len)
            top = [one for one in places if not any(one != other and (not other or one.startswith(other + "/")) for other in places) and ("all" in says or posixpath.join(one, manifest) in tests)]
            built += [(one or ".", words, [], False, [posixpath.join(one, manifest)]) for one in top]
            tests = [t for t in tests if posixpath.basename(t) != manifest and not (t.endswith(ending) and any(not one or t.startswith(one + "/") for one in top))]
    passed, others = ([one for c in some for one in parts_of(c)] for some in ran)
    return built + batch.ways(root, tests, every, passed, whole, others, taught), list(dict.fromkeys([*chosen, *files])), says


DIRECT = 20  # test files that use the changed code themselves; more than that say that it is base code, whose users wait for the end of the milestone


def _last_list(rm, it, checks, suite, begun):
    """The last check whose tests Overlord chose for this module, or that passed and ran all of its tests, or one for the whole project at the end of a milestone
    or a release (`suite`: the step), when it still stands."""
    at = {c["id"]: n for n, c in enumerate(checks)}
    since = at.get(begun[1], -1) if suite and len(begun) > 1 else -1
    phase = lambda c: str(c.get("step")) == "3.8" if suite == "3.8" else str(c.get("step")) in ("4.1", "4.2") if suite else str(c.get("step")) != "3.8"  # noqa: E731
    chosen = lambda c: c.get("list") or not suite and roadmap._passed(c, it.id, roadmap._task_tests(rm, it.id))  # noqa: E731
    last = next((c for c in reversed(checks[since + 1:]) if chosen(c) and c.get("item") == (it.id if it else None) and phase(c) and c.get("platform") == _platform()
                 and (c.get("error") in (None, "beside") or c["error"] == "no-tests" and c.get("failed_files"))), None)
    if not last or not suite and any(not roadmap.FIX.match(f.title) and at.get(roadmap._evidence(f), -1) > at[last["id"]] for f in rm.children(it.id)):
        return None  # the module got more than repairs
    return last


def _merge_check(path, rm, running=None):
    """{"merge_check": ...}: whether the last commit of a finished module may go into dev, and if not, why. {} when no such merge is due.
    The test files that the module added or changed have to have passed on the code of exactly this commit, with all of dev in it."""
    root = _root(path)
    if not (due := _due(root, rm)):
        return {}
    (branch, module), dev, why, repair, changed, never = due, _lines(root)[2], "", None, [], "The module's check has not passed on it yet."
    head, copies = _tip(root, branch), _copies_of_dev(root)
    ahead = _ahead(root, dev, head, code=True)

    def said(state, why="", check=None):
        return {"merge_check": {"module": module.id, "branch": branch, "into": dev, "into_head": (_git(root, "rev-parse", "--verify", "--quiet", ahead or copies[0]) or "").strip() if copies else "",
                                "head": head, "may_merge": state == "passed", "state": state, **({"why": why} if why else {}), **({"check_id": check["id"]} if check else {})}}
    if running and running.get("item") == module.id:
        return said("running", "The check runs.")
    if ahead:
        return said("behind", f"{ahead} has commits that {branch} lacks.")
    there, fork = {*_names(root, "ls-tree", "-r", "--name-only", head)}, (_git(root, "merge-base", head, *copies) or "").strip() if copies else ""
    checks, own, fixes = _checks(path), {*roadmap._task_tests(rm, module.id)}, {f.id: {*roadmap._task_tests(rm, f.id)} for f in rm.children(module.id) if roadmap.FIX.match(f.title)}
    code = (*links.SUFFIXES, *{posixpath.splitext(t)[1] for t in own} - {""})
    changed = {n for n in _names(root, "diff", "--name-only", "--no-renames", "--relative", fork, head) if n in there and n.endswith(code) and links.NAMED.search(n)} if fork else set()
    # What dev has deleted meanwhile is no test of the module any more, and what has only moved is not gone.
    deleted = {*_names(root, "diff", "--name-only", "-M", "--diff-filter=D", "--relative", fork, head)} if fork else set()
    if gone := sorted(t for t in own - there if t in deleted or not (copies and (_git(root, "log", "-1", "--format=%H", *copies, "--", t) or "").strip())):
        return said("missing", f"{_few(gone)}, {'a test' if len(gone) == 1 else 'tests'} of the module, {'is' if len(gone) == 1 else 'are'} not in it.")
    if not (tests := sorted(own & there | changed)):
        return said("passed")
    repaired = []
    for check, left in _for_merge(path, rm, module, tests):
        item, passed = check.get("item"), check["passed"]
        of_repair = passed and left and item in fixes and not {*left} & (fixes[item] | changed)
        if left and not of_repair and item != module.id:
            continue
        new = _new_code(root, rm, check, head)
        if new and passed and item == module.id and not _came_in(root, check, new, head):  # repairs, each with its own test
            new = [n for n in new if n not in _seen_later(root, checks, check, new, head)]
        if new == [] and not passed:
            return said("failed", "The check failed on it.", check)
        if new == [] and not left:
            return said("passed", check=check)
        if new == []:
            repair, why = (repair or check, why) if of_repair else (repair, why or f"The module's check did not run {_few(left)}.")
        elif not passed:
            repair, why = None, why or ("The module's check failed before the last change, and has not passed since." if new else never)
        elif not of_repair and not why:
            came = _came_in(root, check, new, head)
            if repair and not came:
                break  # the module is in dev, and the tests of its repair are all that this branch changed
            repaired = new if new and not came else []
            repair, why = None, (f"{dev} came in at {came[:7]}, and the module's check has not passed on it yet." if came else
                                 f"{_few(new)} {'is' if len(new) == 1 else 'are'} not what the module's check passed on." if new else never)
    if repair and not why:
        return said("passed", check=repair)
    found = said("missing", why or never)
    if repaired:  # it runs its own test
        found["merge_check"]["changed"] = repaired
    return found


def _to_merge(path, due):
    """What to do about the merge that `_merge_check` found."""
    root, one = _root(path), due["merge_check"]
    branch, dev, again = one["branch"], one["into"], f"check --id {one['module']}"
    if one.get("changed") and not _looks:  # it reads the whole project
        again = _again(path, _roadmap(path)[1], one["module"], one["changed"])
    again = re.sub(r"^[^,]+", r"run `work.py \g<0>`", again)
    if one["may_merge"]:
        yes = any((said["branch"], said["into"]) == (branch, dev) for said in _merge_approved(root).get("merge_approved", ()))
        return f"{branch} may go into {dev} at {one['head'][:7]}: push it, and see Branches in overlord/agent.md." + (
            " The user said yes to this merge." if yes else "" if _branch_settings(root)[0] else " After the user's yes to it: work.py merge --approved --markdown \"<their words>\".") + (
            " When GitHub reports a conflict, run `work.py merge` and push again." if _ahead(root, dev, one["head"]) else "")
    todo = {"behind": "Run `work.py merge`.", "running": "Wait for it with `work.py wait`.", "missing": f"Bring it back, commit, and {again}." if one.get("why", "").endswith(" not in it.") else f"R{again[1:]}.",
            "failed": f"Repair it on {branch}, commit, and {again} again. The signoff stays."}[one["state"]]
    here = one["state"] == "running" or (_git(root, "branch", "--show-current") or "").strip() == branch
    return f"Not into {dev} yet: {re.sub('^The ', 'the ', one['why'])} {'' if here else f'Switch to {branch} first. '}{todo}"


def _with_merge(path, saved, running=None):
    """Add to a result whether the finished module of this branch may go into dev, and what comes first."""
    try:
        due = _merge_check(path, _roadmap(path)[1], running)
    except (OSError, ValueError):
        return saved  # no roadmap yet, or a broken one that the step itself reports
    if due and not due["merge_check"]["may_merge"] and not running:
        saved["next_action"] = f"{_to_merge(path, due)} {saved.get('next_action') or ''}".strip()
    saved.update(due)
    return saved


def _before_merge(path, due, rerun, more):
    """Why the check of a finished module cannot run for its merge into dev yet, or "". `more`: the agent names what else it wants to run."""
    root, rm, (branch, _) = _root(path), _roadmap(path)[1], due
    now, _, dev, *_ = _lines(root)
    if now != branch:
        return f"Switch to {branch} first: this check is for its last commit."
    if rerun:
        return ""
    if ahead := _ahead(root, dev, code=True):
        return f"{ahead} has commits that {branch} lacks. Run work.py merge first, then this check."
    head = _tip(root, branch)
    if (left := _new_code(root, rm, {"commit": head, "uncommitted": _not_committed(root), "files": {}}, head)) != []:
        return f"Commit {_few(left or ['your changes'])} first, or let git ignore what is no part of the project: this check is for the commit that goes into {dev}."
    found = {} if more else _merge_check(path, rm)
    if found and found["merge_check"]["may_merge"]:
        return f"The tests of {due[1].id} passed on exactly this code. {_to_merge(path, found)}"
    return ""


def _after_merge_check(path, due, result, rerun, trailers):
    """Commit the record of a check for a merge into dev, and say whether the module may go there. Nothing in the signoff changes."""
    root, module, dev = _root(path), due[1].id, _lines(_root(path))[2]
    if result["passed"] and not rerun and not _out_of_git(root):
        result.update(_commit(path, f"{module}: checked for the merge into {dev}", [], trailers))
    found = _merge_check(path, _roadmap(path)[1])
    result.update(found, next_action=f"{_to_merge(path, found)} {result['next_action']}".strip())
    return result


def _news(path, text, saved, rm, item, *, signoff=False):
    """What the user should hear about after this command, or "". Said once, when it becomes true."""
    title = lambda i: re.sub(r"^(?:M\d+|[FTE]) +", "", rm.items[i].title)  # noqa: E731
    if signoff:
        heading, modules = next((m for m in rm.milestones() if rm.items[item] in m[1]), ("", []))
        if heading and all("signoff" in m.fields for m in modules):
            return f"{heading} is complete."
        return ""
    if (saved.get("assigned") or {}).get("approval") == "auto":
        return ""
    if saved["step"] == "3.3":
        return f"The plan of module {title(saved['item'])} waits for you." if "approve the plan" in saved["next_action"] else ""
    if saved["step"] == "3.7":
        return f"Module {title(saved['item'])} is ready for you to try."
    if saved["step"] == "3.4" and rm.items[saved["item"]].evaluation:
        return f"A decision waits for you: {title(saved['item'])}."
    return ""


def _tell(path, text, message):
    """Show the user a notification. The agent gets the text too, for a tool that reaches their phone."""
    if not message:
        return {}
    notify.send(path, _project_fields(text)["name"] or "Overlord", message)
    return {"notify": message}


# What gives access and never belongs into a commit. The name of a token alone is fine; a long value beside it is not.
TOKENS = re.compile(
    r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----|\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_\w{40,}|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}|(?:AKIA|ASIA)[A-Z0-9]{16}|"
    r"xox[abprs]-[A-Za-z0-9-]{20,}|AIza[\w-]{35}|npm_[A-Za-z0-9]{36}|glpat-[\w-]{20,})(?![\w-])")
SECRET = r"(?i:api_?key|secret|token|passwo?r?d|credential)(?![a-z])s?"  # password, not passwordless
NAMED = re.compile(  # in code: the name, perhaps its type, and a quoted value
    rf"""(?P<name>\b\w*{SECRET}\w*)["']?(?:\[\w*\])?\s*(?::(?!=)[^="`,;)\n]{{0,40}}=|:=|=>|=|:|(?<=\w)\s)\s*[rb]?["'`](?P<value>[^\s"'`{{}}<>]{{16,}})["'`]""")
PLAIN = re.compile(rf"""^\s*(?:export\s+|-\s+)?["']?(?P<name>[\w.-]*{SECRET}[\w.-]*)["']?\s*[:=]\s*["']?(?P<value>[^\s"'`{{}}<>]{{16,}})["']?\s*(?:#.*)?$""")
PLAIN_FILES = re.compile(r"(?:^|/)\.env[^/]*$|\.(?:env|ya?ml|ini|cfg|conf|toml|properties)$", re.I)
IN_URL = re.compile(r"\b\w+://[^/\s:@\"']+:(?P<value>[^/\s@\"'{}<>$]{12,})@")
ABOUT_IT = re.compile(r"(?:url|uri|path|file|dir|name|kind|type|endpoint|hasher)s?$", re.I)  # token_url, secret_name
WORD = re.compile(r"[a-z]+\d{0,3}|[A-Z]+\d{0,3}|[A-Z][a-z]+|\d{1,4}|")  # config/credentials-v2.json is made of words
HARMLESS = "overlord: no secret"  # in a comment on the same line, for made-up values in tests


def _gives_access(line, plain=False):
    """Whether a line seems to hold a key or a password. `plain`: in a file of settings, where values need no quotes."""
    found = [TOKENS.search(line), *IN_URL.finditer(line), *NAMED.finditer(line), *(PLAIN.finditer(line) if plain else ())]
    for match in filter(None, found):
        part = match.groupdict()
        value = part.get("value")
        if value is None:
            return True
        if ABOUT_IT.search(part.get("name") or "") or not (re.search(r"\d", value) and re.search(r"[A-Za-z]", value)):
            continue
        if not all(WORD.fullmatch(word) for word in re.split(r"[/_.:=-]", value)):
            return True
    return False


def _secrets(root, names):
    """Where the files of a commit seem to hold a key or a password, as "file:line". The value itself is never shown."""
    found = []
    try:
        harmless = json.loads((root / CHECK_CONFIG).read_text(encoding="utf-8")).get("no_secrets", [])
    except (AttributeError, OSError, ValueError):
        harmless = []
    for name in names:
        file = root / name
        if name in harmless or name.startswith("overlord/docs/checks/") or file.is_symlink() or not file.is_file() or file.stat().st_size > 2_000_000:
            continue
        data = file.read_bytes()
        if b"\0" in data[:8000]:
            continue
        found += [f"{name}:{n}" for n, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1)
                  if HARMLESS not in line and _gives_access(line, bool(PLAIN_FILES.search(name)))]
    return found


def _open(root):
    """The files that differ from the last commit, without those that git leaves out. None without git."""
    listed = _git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--", ".")
    if listed is None:
        return None
    prefix = (_git(root, "rev-parse", "--show-prefix") or "").strip()
    return [entry[3:].removeprefix(prefix) for entry in listed.split("\0") if entry]


def _checked(names, inputs):
    """Those of these files that belong to the inputs of a check."""
    patterns = [_pattern(i) if re.search(r"[*?[]", i) else re.compile(re.escape(i.rstrip("/")) + r"(?:/.*)?\Z") for i in inputs]
    return [n for n in names if any(p.match(n) for p in patterns)]


def _for_commit(root, names, inputs):
    """Those of these files that a commit after a check takes: what was checked, the standard documents, and Overlord's records where git holds them. Without `inputs` only the records.
    A .pyc is never one of them: Python makes it again."""
    names = [n for n in names if not (n.endswith(".pyc") and (root / n).is_file())]
    if inputs is None:
        return [n for n in names if n.startswith("overlord/")]
    taken = {*_checked(names, inputs), *update.switched(root, names)}
    return [n for n in names if n in taken or n.startswith("overlord/") or spec.belongs(root, n)]


def _keep_out(root):
    """A branch from before the lines in .gitignore gets them before anybody commits there: the commit would take Overlord with it, and
    git would delete the records on the way to a branch that leaves them out."""
    if _out_of_git(root) and not project_files.ignored(root):
        update.in_git(root, "off")


def _commit(path, message, inputs, trailers=()):
    """Commit the files of a check and Overlord's records, and nothing else that happens to be changed."""
    root = path.parent.parent.parent
    dirty = _open(root)
    if dirty is None:
        return {"commit_error": "This is no git repository."}
    under_way = (_git(root, "rev-parse", *(word for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply") for word in ("--git-path", name))) or "").splitlines()
    if any((root / place).exists() for place in under_way) or _git(root, "ls-files", "--unmerged", ":/"):
        return {"commit_error": "Nothing was committed: git is in the middle of a merge, a rebase, a cherry-pick or a revert. Finish that first, a merge with `work.py merge`."}
    ours = _for_commit(root, dirty, inputs)
    return _put(root, ours, sorted(set(dirty) - set(ours))[:10], message, trailers)


# What a first commit leaves to the user, beside their own data (cleanup.PERSONAL): the files of keys, also those that are no text.
KEYS = re.compile(r"(?:.*/)?(?:\.(?:aws|ssh)/.*|[._]netrc|id_(?:rsa|dsa|ecdsa|ed25519)|[^/]+\.(?:env|pem|key|p12|pfx|jks|keystore|kdbx))", re.I)
LARGE = 50 * 1024 * 1024  # of these GitHub warns, and it refuses twice as much; out of a history they never go again


def _first_commit(text, root, trailers=()):
    """Give a project its repository, on `main`, and the first commit. Overlord goes into it only where somebody chose that."""
    if begun(root):
        return {"commit_error": "This project has commits already."}
    if why := no_place(root) or distrusted(root):
        return {"commit_error": why}
    make = lambda: subprocess.run(["git", "init", "--quiet", "-b", "main"], cwd=root, stdin=subprocess.DEVNULL, capture_output=True)  # noqa: E731
    if of_home(root):
        make()  # else git would answer below for that repository
    worked = re.search(rf"^- {WORKED_ON}:[ \t]*(.*?)[ \t]*\r?$", text, re.M)
    if not (worked and worked[1] == TEAM["team"]):
        if not update.said_in(root):
            update.stay_out(root)
        elif not worked:  # begun before v0.17: every update wrote those lines, whether somebody wanted Overlord in git or not
            return {"commit_error": "Ask the user: “Shall the commits of this project hold Overlord's plan and records, as a team needs it?” "
                                    "Yes: work.py in_git --team. No: work.py in_git --off. Then run first_commit again."}
    if _git(root, "rev-parse", "--git-dir") is None:
        make()
    if (dirty := _open(root)) is None:
        return {"commit_error": distrusted(root) or "git init failed. Run it by hand and read what it says."}
    left = [n for n in dirty if cleanup.PERSONAL.fullmatch(Path(n).name) or KEYS.fullmatch(n)
            or n.endswith("/") or (root / n).is_file() and (root / n).stat().st_size > LARGE]  # git names a folder only when it is another repository
    made = _put(root, sorted(set(dirty) - set(left)), left, "Start the history of this project", trailers)
    return {**made, **({"next_action": "Add what stands in not_committed to .gitignore. What the project needs of it, commit by its name."} if left and "committed" in made else {})}


def _put(root, ours, left, message, trailers=()):
    """Commit these files, unless one seems to hold a key. `left`: those that stay open."""
    if not ours:
        return {"commit_error": "Nothing to commit."}
    if secret := _secrets(root, ours):
        return {"commit_error": f"This looks like a key or a password: {', '.join(secret[:8])}. Nothing was committed. Move it into a file that git ignores, "
                                f"or into an environment variable. If it is made up, write “{HARMLESS}” in a comment on that line, or "
                                f"name a file without comments under \"no_secrets\": [...] in {CHECK_CONFIG}."}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
        handle.write("\0".join(ours))  # a list of many files would be too long for a command line on Windows
    options = [f"--pathspec-from-file={handle.name}", "--pathspec-file-nul"]
    try:
        for args in (["add", *options], ["commit", "--quiet", "-m", private.clean(message), *(f"--trailer={t}" for t in trailers), "--only", *options]):
            done = subprocess.run(["git", "--literal-pathspecs", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True)
            if done.returncode:
                subprocess.run(["git", "--literal-pathspecs", "reset", "--quiet", *options], cwd=root, stdin=subprocess.DEVNULL, capture_output=True)
                return {"commit_error": (done.stderr or done.stdout).decode("utf-8", errors="replace").strip()[-600:]}
    finally:
        os.unlink(handle.name)
    return {"committed": (_git(root, "rev-parse", "--short", "HEAD") or "").strip(), **({"not_committed": left} if left else {})}


def _base(root, module, was=""):
    """The commit before the first one of a module, which the gate's messages name, else where its branch began. `was` is its number before v0.7.1."""
    old = [rf"--grep=^v?{re.escape(was)}(\.[0-9]+){{0,2}}:"] if was else []
    made = (_git(root, "log", "--format=%H", "--extended-regexp", f"--grep=^{re.escape(module)}[.:]", *old) or "").split()
    return (_git(root, "rev-parse", "--verify", "--quiet", f"{made[-1]}^") or "").strip()[:12] if made else _fork(root, module)[:12]


NO_CODE = '":!overlord" ":!.claude" ":!.agents" ":!.opencode" ":!*.md"'  # what source_tree leaves out


def _is_test(rm, name):
    return bool(links.NAMED.search(name) or links.IN_TESTS.search(name)) or any(name == item.fields.get("test") for item in rm.items.values())


def _code_since(root, rm, tree):
    """The code, without tests, that differs from this git tree in more than comments. None when git cannot say."""
    if not tree or _git(root, "cat-file", "-e", tree) is None or not (now := _source_tree(root)):
        return None
    def same(name):
        old = (_git(root, "show", f"{tree}:./{name}") or "").replace("\r\n", "\n")
        return name in update.MARKS and update.own_lines(root, name, old) or old and (root / name).is_file() and project_files.same_code(name, old, spec.read(root / name))
    record = project_files.records(root)
    return [n for n in _names(root, "diff", "--name-only", "--no-renames", "--relative", tree, now) if not _is_test(rm, n) and not record(n) and not same(n)]


def _unhunted(root, rm, module):
    """Whether code changed after the bug hunt. Only known in a git repository. A changed test alone needs no hunt."""
    seen, tree = roadmap.last_hunted(module)
    return bool(seen) and _code_state(root) != seen and _code_since(root, rm, tree) != []


def _gate_checks(module, checks):
    gates = {v for k, v in module.fields.items() if roadmap.GATE_FIELD.match(k)}
    return [c for c in checks if c["id"] in gates]


def _seen_later(root, checks, check, names, commit=""):
    """Those of these files that a later passing check of the same module ran on as they are now, or as they are in this commit. After the run of a module's tests
    a repair runs its own test, so its checks stand together."""
    at = next((n for n, c in enumerate(checks) if c["id"] == check["id"]), len(checks))
    later = [c for c in checks[at + 1:] if c.get("passed") is True and not c.get("partial") and all(c.get(k) == check.get(k) for k in ("item", "platform"))]
    now = {n: _hash_in(root, commit, n) if commit else _content_hash(root / n) if (root / n).is_file() else "" for n in names} if later else {}
    def gone(c, name):  # already when that check ran
        beside = c.get("uncommitted")
        return beside is not None and (beside[name] == "" if name in beside else bool(c.get("commit")) and not _hash_in(root, c["commit"], name))
    return {n for n, value in now.items() if any((c.get("files") or {}).get(n) == value if value else gone(c, n) for c in later)}


def _hash_in(root, commit, name):
    """What `content_hash` says of a file in this commit, "" when it is not there."""
    text = _git(root, "show", f"{commit}:./{name}")
    return "" if text is None else hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _unseen_since(path, rm, checks, check):
    """The files that changed since this check of a module and that no later one has seen."""
    changed = _changed(path, check)
    return sorted({*changed} - _seen_later(_root(path), checks, check, changed))


def _again(path, rm, module, changed):
    """The check that a repair of a module needs: the tests that use the changed files themselves, or name one that is no code."""
    root, own = _root(path), roadmap._task_tests(rm, module)
    _, direct, every = affected.of_module(root, _project_fields(path.read_text(encoding="utf-8"))["name"], changed, {posixpath.splitext(t)[1] for t in own} - {""})
    pages = [PurePosixPath(n).name for n in changed if not n.endswith((*links.SUFFIXES, *links.PAGES))]
    readers = {t for t in every if pages and (root / t).is_file() and any(n in said for said in [spec.read(root / t)] for n in pages)}
    tests = sorted({*every, *own} & {*changed, *direct, *readers})
    return f"check --id={module}" + ("".join(f" --file={t}" for t in tests if (root / t).is_file()) if 0 < len(tests) <= DIRECT else ", with --file for the test of the repair")


def _since_gate(path, rm, checks, module):
    """(the files that changed since the check of a module's gate and that no later one has seen, the code that changed since its review read it)"""
    changed, left = ({n for c in _gate_checks(module, checks) for n in find(c)} for find in (lambda c: _changed(path, c), lambda c: _unseen_since(path, rm, checks, c)))
    read, _, tree = module.fields.get("inspected", "skipped").partition(" ")
    if not changed or read == "skipped":
        return sorted(left), []
    code = _code_since(_root(path), rm, tree)
    return sorted(left), sorted(n for n in changed if not _is_test(rm, n)) if code is None else code


def _newer(path, rm, checks, module):
    """Whether a gated module has a passing check since that stands for all that the one of its gate does, and can take its place."""
    if not roadmap.newer(rm, module, checks):
        return False
    last = checks[roadmap._last_pass(checks, module.id, -1, roadmap._task_tests(rm, module.id))]
    return bool(last.get("list")) or {n for c in _gate_checks(module, checks) for n in c.get("files") or {} if (_root(path) / n).is_file()} <= {*last["files"]}


def _before_signoff(path, rm, module, changed, code, signoff=True):
    """What to do when files changed after the check of a module's gate."""
    check = f"{_again(path, rm, module, changed)}, then " if changed else ""
    todo = (f"{check}gate --id={module}, then have the module reviewed again (review --id={module})." if code else f"{check}gate --id={module}{' --signoff' * signoff} again.")
    return (f"Code that the review of {module} read changed: {_few(code)}. " if code else f"Checked files changed: {_few(changed)}. ") + f"Run {todo}"


# Why somebody cannot do the quality check, as `quality --outcome` takes it: the name of the tester and the day complete it.
NO_HUNT = {"refused": "the provider of {} refused the quality check on {}", "limit": "the usage limit of {} was reached on {}"}
CHECK_DUE = "check due"  # the field of a signed module whose fix still waits for its quality check, since the tester could not do it: since when
NOT_BY = "not hunted by"  # the field of a module that names them: "opencode gpt-6.2-sol max (refused 2026-12-25)"


def _turned_away(rm, module):
    """[(who cannot hunt in a module, `refused` or `limit`, since when)]"""
    return [(assignments.row_of(name), *more) for name, *more in re.findall(r"(?:^|, )(.+?) \((refused|limit) ([\d-]+)\)", rm.items[module].fields.get(NOT_BY, ""))]


def _for_app(why):
    """The same words as the desktop app looks for them, in `instead` and in the question who does the check: those from before v0.25.0."""
    return why.replace(" refused the quality check on ", " refused the hunt on ")


def _hunter(path, rm, module):
    """(who hunts in a module, why it is not the one before, or ""). None when nobody of assignments.md is left: then the user says who."""
    text, tried = assignments.said(path), _turned_away(rm, module)
    try:
        first, second = assignments.lookup(assignments.parse(text), "3.6-hunt"), assignments.second_hunter(text)
    except ValueError:
        return assignments.lookup({}, "3.6-hunt"), ""  # a broken table is shown with the step
    if second and assignments.provider(second) in {assignments.provider(row) for row, *_ in tried} - {""}:
        second = None  # the presets can have changed the first one since
    who = next((one for one in (first, second) if one and not any(assignments.alike(one, row) for row, *_ in tried)), None)
    return who, " and ".join(NO_HUNT[why].format(assignments.named(row), day) for row, why, day in tried)


def _check_again(module):
    return f"Do the quality check of module {module}: {roadmap._hunt(module)}"


def _hunting(path, rm, module, action):
    """The step of a quality check or an access and data review, with who does it when the first tester cannot."""
    who, why = _hunter(path, rm, module)
    if not why:
        return action
    if who:
        return f"{action} That is {assignments.named(who)} now, in a fresh session, as {why}."
    tried = _turned_away(rm, module)
    first = assignments.lookup(assignments.read(path), "3.6-hunt")
    back = lambda row: f"{'hunter' if assignments.alike(row, first) else assignments.SECOND_KEY}={assignments.called(row)}"  # noqa: E731
    named = [*assignments.choices(assignments.said(path), [row for row, *_ in tried]),
             *[f"waiting until the limit of {assignments.named(row)} ends and then work.py assign --owner \"{back(row)}\"" for row, kind, _ in tried if kind == "limit"]]
    return (f"Ask the user who hunts for bugs in module {module}, as {_for_app(why)}, and assignments.md names nobody else. Offer {', or '.join(named) or 'a model of another provider'}. "
            f"Their choice: work.py assign --owner \"{assignments.SECOND_KEY}=<harness> <model> <effort>\" in this folder, which also holds the next time. Then resume."
            + " Named on dev, a second tester is known in the folder of a module only after work.py merge there." * rm.parallel_on)


def _assigned(path, result):
    """Who does the step of a result, and in a hunt who does it in this module."""
    result = assignments.attach(result, path)
    own = result.get("assigned") or {}
    if own.get("key") != "3.6-hunt" or "error" in own or not result.get("item"):
        return result
    rm = _roadmap(path)[1]
    who, why = _hunter(path, rm, rm.module_of(result["item"]))
    return {**result, "assigned": {**own, **{field: who[field] for field in assignments.ANY}, "instead": _for_app(why)}} if who and why else result


def _note_away(module, tried):
    """Write down who cannot hunt in a module, as _turned_away reads it."""
    module.fields.pop(NOT_BY, None)
    if tried:
        module.fields[NOT_BY] = ", ".join(f"{assignments.called(row)} ({kind} {day})" for row, kind, day in tried)


def _hunts_again(path, keys, before):
    """The user named who hunts: what was noted about that model and its provider, such as a limit, holds no longer. `before`: assignments.md until now."""
    was, now = ((assignments.lookup(assignments.parse(text), "3.6-hunt"), assignments.second_hunter(text)) for text in (before, assignments.said(path)))
    named = [new for own, old, new in zip(({"hunter", "3.6-hunt"}, {assignments.SECOND_KEY}), was, now) if new and (new != old or own & {*keys})]
    try:
        doc, rm = _roadmap(path)
    except (OSError, ValueError):
        return  # no roadmap yet
    for module in [m for m in rm.modules() if NOT_BY in m.fields] if named else ():
        _note_away(module, [one for one in _turned_away(rm, module.id) if not any(assignments.alike(row, one[0]) or assignments.provider(row) == assignments.provider(one[0]) != "" for row in named)])
        _atomic_write(doc, rm.render())


def _cannot_hunt(path, rm, item, why, words, sender=""):
    """Note that whoever should hunt cannot, so that the next one does. It counts as no hunt. When somebody is noted already, it has to be clear that
    this is not said about them again: by the session, or by `sender`. When it is, nothing is written down: returns the words for that, or ""."""
    roadmap._built_module(rm, item)
    tried, left = _turned_away(rm, item), _hunter(path, rm, item)[0]
    who = left or assignments.lookup(assignments.read(path), "3.6-hunt")
    told = assignments.row_of(sender) if sender else _doer if os.environ.get("OVERLORD_SESSION") and _doer.get("role") == "hunter" else None
    now = f"{assignments.named(left, 'The')} does the quality check now. If that one cannot either, say so with --from \"{assignments.called(left)}\"." if left else "The user says who does the quality check now: resume."
    already = lambda row: f"{assignments.named(row, 'The')} is noted already. {now}"  # noqa: E731
    if same := [row for row, *_ in tried if told and assignments.alike(told, row)]:
        return already(same[0])
    if (tried or sender) and not (told and left and (left["harness"] == "any" or assignments.alike(told, left))):
        raise ValueError(already(tried[-1][0]) if tried else now)
    _note_away(rm.items[item], [*tried, (who, why, str(date.today()))])
    said = _hunter(path, rm, item)[1].rpartition(" and ")[2]
    _review_log(path, item, "quality check, not done", f"{said[0].upper()}{said[1:]}." + f" It said: {' '.join(words.split())}" * bool(words.strip()))
    return ""


def _who_hunted(path, rm, module):
    """The line of a review that says who hunted, whether the same model made the module, and why it was not the first hunter. "" where no harness is named."""
    who, why = _hunter(path, rm, module)
    if who and who["harness"] == "any":
        return ""
    rows = assignments.read(path)
    if (who := who or assignments.lookup(rows, "3.6-hunt"))["harness"] == "any":
        return ""
    did = [what for key, what in (("3-plan", "planned"), ("3.4-code", "built")) if (one := assignments.lookup(rows, key))["harness"] != "any" and assignments.alike(who, one)]
    return f"Tester: {assignments.called(who)}" + f", in a fresh session, as the same model {' and '.join(did)} the module" * bool(did) + "." + f" {why[:1].upper()}{why[1:]}." * bool(why) + "\n\n"


def _review_log(path, item, heading, markdown):
    """Add an entry to the reviews of a module."""
    log = _module_log(path, item, "reviews", "Reviews of module")
    _atomic_write(log, _record(log.read_text(encoding="utf-8"), f"## {date.today()}: {heading}\n\n{markdown.strip()}"))


README = 300  # words


def _long_readme(root):
    """{"hints": [...]} when the README is clearly longer than what a new user needs. Code does not count."""
    file = next((file for file in root.glob("*.md") if file.name.lower() == "readme.md"), None)
    long = spec.count(spec._hidden(spec.read(file))) if file else 0
    return {"hints": [f"{file.name} has {long} words, and about {README} are enough (3.6, document, item 1). Cut what somebody who wants to use the project would not miss, or "
                      "move it to docs/. One that was long before this module changes only when the user wants it."]} if long > README * 4 / 3 else {}


def _planned_or_documented(text, path, action, item, outcome, markdown, files):
    """Record the UX and UI plan of a module, or its documentation. `skipped` with a reason: it needs none."""
    doc, rm = _roadmap(path)
    needed = outcome != "skipped"
    if not needed and not markdown.strip():
        raise ValueError("Pass the reason with --markdown.")
    if action == "module_ui":
        roadmap.design_ui(rm, item, needed)
        brief = path.parent.parent / "docs" / "modules" / f"{item}.md"
        plan = brief.read_text(encoding="utf-8") if brief.is_file() else ""
        missing = [name for name in ("User experience", "User interface")
                   if not re.search(rf"^## {name}[ \t]*\n+(?!#)\S", plan, re.M)]
        if needed and missing:
            raise ValueError(f"Fill the sections {' and '.join(missing)} (##) in overlord/docs/modules/{item}.md first.")
        heading = "UX and UI" + ("" if needed else ", none needed")
    else:
        roadmap.document(rm, item, today=str(date.today()), needed=needed)
        root = path.parent.parent.parent.resolve()
        if needed and not files:
            raise ValueError("Pass each page that you wrote or checked with --file.")
        for name in files:
            page = (root / name).resolve()
            if not page.is_relative_to(root) or page.is_relative_to(root / "overlord") or not page.is_file() or not page.stat().st_size:
                raise ValueError(f"{name} is not a page of the project's own documentation.")
        heading = "documentation" + ("" if needed else ", none needed")
        markdown = markdown if not needed else "\n".join([*(f"- {name}" for name in files), "", markdown]).strip()
    if markdown.strip():
        _review_log(path, item, heading, markdown)
    _atomic_write(doc, rm.render())
    step, _, next_action = roadmap.position(rm, _checks(path))
    return _move(text, step, f"{item}: {heading}.", next_action), rm


def _has_patterns(path, item):
    brief = path.parent.parent / "docs" / "modules" / f"{item}.md"
    return brief.is_file() and bool(re.search(r"^## Patterns\b", brief.read_text(encoding="utf-8"), re.M))


def _lean(root, base):
    """What a module may have too much of. Without a first commit to compare with: in all files."""
    try:
        components = codemap.scan(root, "")
        names = _names(root, "diff", "--name-only", "--relative", base) if base else None
        new = _names(root, "ls-files", "--others", "--exclude-standard")
        every = {p for c in components for f in c.files for p in (f"{c.source}/{f.name}".lstrip("/"), f.name)}
        return lean.hints(root, components, every if names is None else {*names, *new}, _project_files(root))
    except (OSError, ValueError, RecursionError) as error:
        return [f"not looked for: {error}"]


def _names(root, *args):
    """File names that a git command lists, whatever signs they hold."""
    return [n for n in (_git(root, *args, "-z") or "").split("\0") if n]


def _plain_state(root):
    """A name for the project's files as they are now, for a project without git."""
    files = _hash_files(root, filter(project_files.code_names(root), _project_files(root)))
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:12]


def _tidy(text, path, item, outcome, markdown, approved):
    """Without an outcome: remember the code and say where to look. With one: record what became of it."""
    doc, rm = _roadmap(path)
    root, it = path.parent.parent.parent, rm.items.get(item)
    if outcome:
        begun = it.fields.get("tidy", "").split()[1:] if it else []
        # The whole suite runs once: here, or in Stage 4 when no module is left.
        ends = it and any("signoff" not in m.fields for m in rm.modules()) and not (roadmap._baseline(it) and begun[:1] in ([], [_code_state(root) or _plain_state(root)]))
        roadmap.tidy(rm, item, outcome, today=str(date.today()), approved=approved)
        if outcome == "passed":
            if not markdown.strip():
                raise ValueError("Pass what was changed, what was left and why with --markdown-file.")
            if not begun:
                raise ValueError(f"Begin with tidy --id {item} and without an outcome, before any change.")
            now, checks = _code_state(root) or _plain_state(root), _checks(path)
            if now != begun[0] and _code_state(root) and roadmap.last_hunted(it)[0] != now:
                raise ValueError(f"The code changed. Have a quality check of the changes done first: quality --id {item}.")
            if ends:
                old = next((n for n, c in enumerate(checks) if c.get("id") == begun[1]), -1) if len(begun) > 1 and now != begun[0] else -1
                check = next((c for c in reversed(checks[old + 1:]) if c.get("item") == item and c.get("step") == "3.8" and not c.get("partial")
                              and ("pipeline" in (c.get("list") or ()) or not pipeline.whole(root))), None)
                now_tree = _source_tree(root)
                names = _names(root, "diff", "--name-only", "--relative", begun[2], now_tree) if len(begun) > 2 and now_tree else []
                record = project_files.records(root)
                missing = [n for n in names if (root / n).is_file() and n not in (check or {}).get("files", {}) and not record(n)]
                if not check or not check.get("passed") or _changed(path, check) or missing:
                    raise ValueError(f"The milestone is complete, and no module ran the whole suite. Run it once on this code: check --id {item}"
                                     + (f", with --file for {', '.join(missing[:5])} too." if missing and check else "."))
        if ends and outcome != "passed" and (problem := _pipeline_problem(path, again=item)):  # the milestone's whole pipeline
            raise ValueError(problem)
        if markdown.strip():
            _review_log(path, item, "tidied up" if outcome == "passed" else "not tidied up", markdown)
        step, _, action = roadmap.position(rm, _checks(path))
        _atomic_write(doc, rm.render())
        if step == "4.1":
            text, action = _complete_step(text, 3), None
        due = _merges(root, rm, "tidying up", rm.completes(it))
        if outcome == "skipped" and ends and "merge" in due and not pipeline.whole(root):
            due["merge"] = f"Run the whole suite once, as no module did. {due['merge']}"
        return _move(text, step, f"Tidied up after {item}: {outcome}.", action), due
    if it is None or not roadmap.tidying(it):
        roadmap.tidy(rm, item, "passed", today="")  # says why not
    inside = next((modules for heading, modules in rm.milestones() if it in modules and heading), [])
    base = next(filter(None, (_base(root, m.id, m.fields.get("was", "")) for m in inside)), "")
    if it.fields["tidy"] == "due":
        state, tree = _code_state(root) or _plain_state(root), _source_tree(root)[:12]
        last = next((c["id"] for c in reversed(_checks(path)) if c.get("id")), "none")
        it.fields["tidy"] = f"due {state} {last} {tree}".strip()  # the code, the last check and the git tree of now
        it.fields["hunted"] = f"begun {state} {tree}".strip()  # the next hunt gets what changes from here
        _atomic_write(doc, rm.render())
    return _move(text, "3.8", f"Tidying up after {item} began.", f"Go on with the tidying up after {item}."), {"tidy": {
        "read": "overlord/guides/tidy.md",
        **({"changes": f"git diff {base} -- . :!overlord"} if base else {"changes": "The whole project."}),
        "lean": _lean(root, base) or ["Nothing stands out. Look at the component pages for logic that exists twice."],
    }}


def _tried_by_hand(path, module):
    """A module with screens says how it was tried without a mouse, with a screen reader and with large text, when the project asks for it."""
    root, brief = _root(path), path.parent.parent / "docs" / "modules" / f"{module.id}.md"
    if module.fields.get("ui") != "planned" or not spec.exists(root) or spec.accessible(root) != "yes":
        return
    if not (brief.is_file() and (said := re.search(r"^## Accessibility[ \t]*\n(.*?)(?=^## |\Z)", spec.read(brief), re.M | re.S)) and spec._written(said[1])
            and not spec.UNSAID.search(said[1])):
        raise ValueError(f"Try the screens of {module.id} as “Test it” in overlord/guides/accessibility.md says, and write what you saw and what nobody tested "
                         f"under ## Accessibility in overlord/docs/modules/{module.id}.md.")


def _aside(root=Path()):
    """The command that starts what somebody tries beside the work. With the root it can be run in a copy of the project too."""
    return f"python3 {shlex.quote((root / 'overlord/tooling/batch.py').as_posix())} --aside COMMAND..."


def _scratch(root, module):
    """Where something is tried while a module is built, how it is started without holding up the rest of the computer, and what a container gets so that it goes with the module."""
    return {**({"scratch": place, "aside": _aside(root)} if (place := cleanup.scratch(root, module)) else {}), **({"labels": words} if (words := cleanup.labels(root, module)) else {})}


@contextlib.contextmanager
def _labelled(root, module):
    """The tests of a module find the labels for what they start in OVERLORD_LABELS."""
    before, words = os.environ.get("OVERLORD_LABELS"), cleanup.labels(root, module) if module else ""
    if words:
        os.environ["OVERLORD_LABELS"] = words
    try:
        yield
    finally:
        if words:
            os.environ.pop("OVERLORD_LABELS")
            os.environ.update({"OVERLORD_LABELS": before} if before is not None else {})


def _review(text, path, item, outcome, markdown, approved, hunting=False, sender=""):
    """Without an outcome: what a reviewer, or whoever hunts for bugs, needs to begin. With one: record what they found."""
    doc, rm = _roadmap(path)
    if not hunting and not outcome and (wait := _unaccepted(path)):
        raise ValueError(wait)
    if not hunting and outcome in (None, "", "passed") and item in rm.items:
        _tried_by_hand(path, rm.items[item])
    if not outcome:
        if item not in rm.items or rm.items[item].kind != "module":
            raise ValueError("Pass --id with a module.")
        root = path.parent.parent.parent
        base = _base(root, item, rm.items[item].fields.get("was", ""))
        seen, now = roadmap.last_hunted(rm.items[item])[1], _source_tree(root) if hunting else ""
        tidy = hunting and roadmap.tidying(rm.items[item])
        # Only what changed since the last hunt, when git still has the code of then.
        again = hunting and seen and now and not now.startswith(seen) and _git(root, "cat-file", "-e", seen) is not None
        changes = f"git diff {seen} {now[:12]}" if again else f"git diff {base} {now[:12]} -- . {NO_CODE}" if base and now else f"git diff {base} -- . :!overlord" if base else ""
        others = "".join(f' ":!{place}"' for m in rm.modules() if m.id != item for place in roadmap.owns(m))  # merged here, and reviewed on their own branches
        new = [n for n in _names(root, "ls-files", "--others", "--exclude-standard") if not n.startswith("overlord/")]
        fixes = [f.id for f in rm.children(item) if "signoff" in rm.items[item].fields and roadmap.FIX.match(f.title)]
        return text, None, {"reviewer": {
            **({"what": "A quality check of the project that the user works on with Overlord. It is a step of its workflow, before this work is finished: find what does not work."} if hunting else {}),
            "read": f"overlord/3_development_loop/6_validate_module/{'quality' if hunting else 'review'}/skills.md",
            "module": f"overlord/docs/modules/{item}.md",
            **_scratch(root, item),
            **({"changes": changes + ((" -- ." if " -- ." not in changes else "") + others if others else "")} if changes else {}),
            # Blind: the diff, what it must meet and the evidence; no transcript and no names of models.
            **({"rules": rules} if (rules := _rules(path)) else {}),
            **({"requirements": covered} if (covered := _covered(path, rm, item)) else {}),
            **({"decisions": made} if not hunting and (made := _touching(path, rm, item)) else {}),
            **({"evidence": f"overlord/docs/checks/{item}.md"} if {item, *(d.id for d in rm.descendants(item))} & {c.get("item") for c in _checks(path)} else {}),
            **({"mutation": "No mutation testing: the module is on the light path." if roadmap.light(rm.items[item]) else
                "Full path: do mutation testing. Make small temporary changes to the module's code, run its tests on each, and take the change back. "
                "A change that no test notices means a missing test: name it."} if hunting else {}),
            **({"security": f"The plan of this module names “{word}”, so please also review access control and input validation: who can read, change or delete what, and how input from outside is checked. "
                "Report a gap like any other defect, with the test in this project that shows it, and nothing beyond that test: only this project's code on this computer is examined."}
               if hunting and (word := roadmap.risky(rm, rm.items[item])) else {}),
            **({"later": f"No quality check of {item} is left after this one, so what you find can become a module of its own. End each `- Urgent: ` entry with the modules that use or change what it touches, `Holds up: {later[0].id}` or `Holds up: none`: only they wait "
                         f"for its repair. They are {', '.join(f'{m.id} {m.title}' for m in later)}."}
               if hunting and roadmap.last_hunt(rm, rm.items[item]) and (later := roadmap.can_wait(rm, rm.items[item])) else {}),
            **({"also": [f"git -C {shlex.quote(name)} diff HEAD, and its new files" for name in inner]} if (inner := _open_submodules(root)) else {}),
            **({"lean": found} if hunting and (found := _lean(root, base)) else {}),
            **({"without_patterns": f"{item}.md has no ## Patterns. Judge the structure of new parts by yourself and report that it is missing."}
               if not hunting and not _has_patterns(path, item) else {}),
            **({"not_in_git_yet": new[:50]} if new and not (hunting and now) else {}),
            **({"only": "Only what the tidying up changed. It must behave as before: compare old and new, line by line."} if tidy else
               {"only": f"Only the fixes {', '.join(fixes)} and what they touch. Other changes belong to other modules."} if fixes else
               {"only": "These changes came after the last quality check. Look at them and at what they touch."} if again else {}),
        }}
    if outcome not in ("skipped", *NO_HUNT) and not markdown.strip():
        raise ValueError("Pass what the reviewer found with --markdown-file.")
    answer = hunting and outcome == "passed" and item in rm.items and roadmap._no_fixes(rm, rm.items[item])  # about what the last hunt found: nobody hunted again
    if outcome in NO_HUNT:
        noted = _cannot_hunt(path, rm, item, outcome, markdown, sender)
        same = {"not_noted": noted} if noted else {}
        markdown = ""
    elif hunting:
        root = path.parent.parent.parent
        seen = _code_state(root)
        if seen:
            seen = f"{seen} {_source_tree(root)[:12]}".strip()
        log = path.parent.parent / "docs" / "reviews" / f"{item}.md"  # the follow-up module may also be chosen later, for what the last hunt found
        found = markdown if outcome == "failed" else re.split(r": (?:bug hunt|quality check), failed\n", spec.read(log))[-1] if log.is_file() else ""
        urgent = re.findall(r"^- Urgent:.*?(?=^(?:[-*#]|\d+\.) |\Z)", found, re.M | re.S)
        named = [re.match(r"[*_`\s]*(none\b|M\d.*?(?=\bnot\b|[.;]\s|\n\s*\n|\Z))", re.sub(r"\([^)]*\)", "", (re.split(r"\bholds up:", one, maxsplit=1, flags=re.I) + [""])[1]), re.I | re.S) for one in urgent]  # the hunter may write their titles too, as the brief does
        holds = [name for one in named for name in re.findall(r"\bM\d+\b", one[1])] if all(named) else None
        if choice := roadmap.hunt(rm, item, outcome, today=str(date.today()), approved=approved, seen=seen, urgent=bool(urgent), holds=holds):
            choices.note(_root(path), "3.6-hunt", item, f"{choice}; this one {outcome}" + (f": {' '.join(markdown.split())[:200]}" if markdown.strip() else ""))
    else:
        roadmap.inspect(rm, item, outcome, today=str(date.today()), approved=approved, seen=_source_tree(_root(path))[:12])
    if markdown.strip():
        _review_log(path, item, f"{'quality check, ' if hunting else ''}{outcome}", (_who_hunted(path, rm, item) if hunting and outcome != "skipped" and not answer else "") + markdown)
    if hunting:
        rm.items[item].fields.pop(CHECK_DUE, None)
    if outcome in NO_HUNT and "signoff" in rm.items[item].fields:
        rm.items[item].fields[CHECK_DUE] = str(date.today())
    if hunting and outcome in ("passed", "failed") and not _hunter(path, rm, item)[0]:
        del rm.items[item].fields[NOT_BY]  # it could after all, such as when its limit had ended
    _atomic_write(doc, _backlog(rm.render(), item, markdown))
    now = {**same, "next_action": _hunting(path, rm, item, _check_again(item))} if outcome in NO_HUNT else {}
    if "signoff" in rm.items[item].fields and outcome != "failed" and _read_cursor(text, path)["step"][0] in "45":  # a fix: the project goes on where it is
        return text, rm, now
    step, _, action = roadmap.position(rm, _checks(path))
    updated = _move(text, step, f"{'Quality check' if hunting else 'Review'} of {item}: {outcome}.", action)
    if outcome in NO_HUNT:  # the next step names who goes on, also with an access and data review, but not after a fix or the tidying up of a signed module
        return updated, rm, now if "signoff" in rm.items[item].fields and now["next_action"] not in action else same
    if outcome == "failed" and hunting:
        return updated, rm, {}
    if outcome == "failed":
        return updated, rm, {"next_action": f"Check each finding. Reopen {item} (gate --id {item} --reopen), add a task for each real one, "
                             "build them, gate the module again, and let the reviewer look at the fixes."}
    return updated, rm, _tell(path, updated, _news(path, updated, _pending(updated, path), rm, item))


def _backlog(text, item, markdown):
    """The roadmap with the findings of a hunt or a review that wait: its lines `- Backlog: ...`, each once."""
    have = text.splitlines()
    new = [line for line in dict.fromkeys(f"- ({item}) {m}" for m in re.findall(r"^- Backlog: *(.*\S)", markdown, re.M)) if line not in have]
    if not new:
        return text
    return _wait(text, new)


def _wait(text, new):
    """The roadmap with these lines at the end of its Backlog."""
    head, mark, tail = text.partition("\n## Backlog\n")
    if not mark:
        head, mark = text.rstrip("\n"), "\n\n## Backlog\n"
    end = re.search(r"^## ", tail, re.M)
    at = end.start() if end else len(tail)
    return head + mark + tail[:at].rstrip("\n") + "\n" + "\n".join(new) + "\n" + ("\n" + tail[at:] if end else "")


def _uncommitted(root, rm, item, dirty, checks):
    """The earlier tasks that never got a commit, where git leaves the roadmap out: their files are still open, and no commit has their name."""
    made = {c["id"]: c for c in checks if c.get("id")}
    inputs = lambda task: (check := made.get(roadmap._evidence(task), {})).get("inputs") or list(check.get("files") or {})  # noqa: E731
    waiting = [i.id for i in rm.items.values() if i.kind == "task" and i.done and i.id != item and _checked(dirty, inputs(i))]
    said = _git(root, "log", "--format=%s", "--extended-regexp", f"--grep=^({'|'.join(map(re.escape, waiting))}):") if waiting else ""
    named = {line.partition(":")[0] for line in (said or "").splitlines()}
    return [i for i in waiting if i not in named]


def _commit_notes(path, rm, item, inputs, checks):
    """In a git repository: the commit a gated item needs, and earlier tasks that never got one."""
    root = path.parent.parent.parent
    if _git(root, "rev-parse", "--is-inside-work-tree") is None:
        return {}
    notes = {}
    out = _out_of_git(root)
    dirty = _open(root) or [] if out else []
    if rm.items[item].done and "signoff" not in rm.items[item].fields and (not out or _for_commit(root, dirty, inputs)):
        notes["commit"] = f"{item}: " + re.sub(r"^(?:M\d+|[FTE]) ", "", rm.items[item].title)
    if out:
        return {**notes, **({"uncommitted": missing} if (missing := _uncommitted(root, rm, item, dirty, checks)) else {})}
    committed = _git(root, "show", "HEAD:./overlord/docs/roadmap.md")
    if committed is not None:
        try:
            saved = Roadmap.parse(committed.replace("\r\n", "\n")).items
        except RoadmapError:
            return notes
        missing = [i.id for i in rm.items.values()
                   if i.kind == "task" and i.done and i.id != item and not (i.id in saved and saved[i.id].done)]
        if missing:
            notes["uncommitted"] = missing
    return notes


def _review_pending(path, rm):
    """The modules that were signed off while the user was away, for a user who approves modules: on auto nobody has to look."""
    waiting = [m.id for m in rm.modules() if m.review_pending] if assignments.approvals(path)["3.7"] == "user" else []
    return {"review_pending": waiting} if waiting else {}


def _finish(root, rows):
    """finished.md with these rows more."""
    store = root / spec.FINISHED
    spec.inside(root, store).parent.mkdir(parents=True, exist_ok=True)
    store.touch()
    before = spec.read(store) or "# Finished requirements\n\nOf earlier releases. They still hold.\n"
    return store, f"{before.rstrip()}\n\n{rows}\n"


def _archive(path, rm):
    """The folder that keeps the records of the last release. Before v0.13 it was named by its first two numbers."""
    releases = path.parent.parent / "docs" / "releases"
    old = releases / "v{}.{}".format(*versions.parse(rm.version)[:2])
    return old if versions.old(rm.version) and old.exists() else releases / f"v{rm.released}"


def _next_release(text, path):
    """Archive the finished milestone's scope, design and results, then reopen intake at requirements."""
    rm = _roadmap(path)[1]
    if rm.released == "0.0.0":
        raise ValueError("Start the next milestone after the first handoff has passed.")
    archive = _archive(path, rm)
    done = archive.name[1:]
    if archive.is_symlink() or path.parent.parent not in archive.resolve().parents:
        raise ValueError("overlord/docs/releases must be a regular folder inside the project.")
    root = _root(path)
    accepted = _accepted(_project_doc(path, "scope-and-acceptance.md"))
    if accepted is None:  # none was made, or a run that was cut short has moved it already
        accepted = _accepted(archive / "scope-and-acceptance.md")
    if spec.exists(root) != (accepted is not None):
        raise ValueError(_unaccepted(path) or GONE)
    if accepted is not None:
        now, moved = spec.accepted(spec.read(spec.file(root))), spec.finished(root)
        if changed := [i for i in accepted if now.get(i) != accepted[i] and (i in now or i not in moved)]:
            raise ValueError(f"The release is finished with what the user accepted, and the specification says something else now: {', '.join(changed)}. "
                             "Bring the old words back (git), and write what is new as a requirement with an ID of its own.")
    archive.mkdir(parents=True, exist_ok=True)
    records = []
    for name, template in RELEASE_DOCS.items():
        doc = _project_doc(path, name)
        saved = archive / name
        now = doc.read_bytes()
        if name == "design-record.md" and not spec.exists(root):  # decisions hold longer than a release; a retry finds them already alone
            template = decisions.kept(spec.read(doc), template)
        if not saved.exists():  # a retry keeps the first archive
            durable.write(saved, now)
        elif now not in (saved.read_bytes(), template.encode("utf-8")) and now.replace(b"\r\n", b"\n") != template.encode("utf-8"):
            raise ValueError(f"{name} differs from the one in overlord/docs/releases/v{done}/, which belongs to an earlier release. "
                             "Nothing was cleared. Look at both, and raise the milestone in Version in the roadmap if this is a new release.")
        records.append((doc, template))
    document, listed = spec.file(root), spec.sources_file(root, spec.SPEC)
    if listed.is_file():  # it goes on naming what the specification was made from
        records.append((listed, re.sub(rf"^\| overlord/docs/(?=(?:{'|'.join(RELEASE_DOCS)}) \|)", f"| overlord/docs/releases/v{done}/", spec.read(listed), flags=re.M)))
    if accepted is not None:
        spec.read_again(root)
        rest, rows = spec.finish(spec.reopened(spec.read(document)), accepted, f"v{done}", spec.finished(root))
        if not rows and rest != spec.read(document):
            records.append((document, spec.like(document, rest)))
        if rows:
            records += [_finish(root, rows), (document, spec.like(document, rest))]
    results = _project_doc(path, "test-results.md")
    # Checks before this mark belong to the finished release and cannot back a new checkpoint.
    records.append((results, _record(results.read_text(encoding="utf-8"), f"<!-- overlord-release {done} -->")))
    start, end = _section(text, "### Step Checklist")
    text = text[:start] + re.sub(r"^([ \t]*- )\[[xX]\]", r"\1[ ]", text[start:end], flags=re.M) + text[end:]
    text = _complete_substeps(text, "1.1", "1.2")
    text = _edit_section(text, "## Resume Cursor", _field_changes({
        "Session type": NEXT_RELEASE,
        "Current step and substep": FIRST_REQUIREMENTS_STEP,
        "Step file": INTAKE_STEPS[FIRST_REQUIREMENTS_STEP][0],
        "Status": "Active",
        "Last confirmed decision": f"v{done} handed off; its records are in overlord/docs/releases/v{done}/.",
        "Next action": HANDOFFS[FIRST_REQUIREMENTS_STEP],
    }))
    return text, records


def _pairs(given, option, example):
    """{key: value} from options such as --owner 3.4-code=codex."""
    found = {}
    for one in given:
        key, equals, value = one.partition("=")
        if not equals or not value.strip():
            raise ValueError(f"Write {option} as {example}.")
        found[key.strip()] = value.strip()
    return found


def _home(root):
    """The project's own folder when this one is a worktree, or ""."""
    own = (_git(root, "worktree", "list", "--porcelain") or "").partition("\n")[0].removeprefix("worktree ")
    top, within = ((_git(root, "rev-parse", "--show-toplevel", "--show-prefix") or "").splitlines() + ["", ""])[:2]
    return str(Path(own) / within) if own and top and Path(own).resolve() != Path(top).resolve() else ""


def _done_here(root, rm):
    """What is said instead of a handoff on the branch of a merged module, or {}: what is written there now would never reach dev.
    `go_on_in` is the folder where the next module begins. A branch without a commit of its own is the beginning of a repair."""
    lines, module = _lines(root), rm.items.get(_own_module(root))
    begun = module and roadmap.tidying(module) and module.fields["tidy"] != "due"
    if not lines or _out_of_git(root) or not module or "signoff" not in module.fields or begun or not all(d.done for d in rm.descendants(module.id)):
        return {}
    now, _, dev, *_ = lines
    if not _went_in(root, now, dev) or cleanup._begun(root, dev, _tip(root, now)):
        return {}
    done, own = f"{module.id} is merged into {dev}, and nothing is left to do ", _home(root)
    if own:
        return {"user_reply": f"{done}in this folder. Go on in {cleanup._short(root, Path(own))}: say resume there.", "go_on_in": own}
    return {"user_reply": f"{done}on {now}. Go on with `git switch {dev}` and resume.", "go_on_in": str(root),
            "next_action": f"Do not wait for the user: `git switch {dev}`, then resume and begin the next module."}


def _pass_on(path, saved, action, sender, receiver, notes, owners, approvals=(), trailers=()):
    """Change who does which steps, or pass the current step on with a note for the next agent."""
    table = path.parent.parent / "_config" / "assignments.md"
    if table.is_symlink() or not table.is_file():
        raise ValueError("overlord/_config/assignments.md is missing.")
    text = table.read_bytes().decode("utf-8")
    if action == "assign":
        known = lambda pairs: {assignments.NEW_NAMES.get(key, key): value for key, value in pairs.items()}  # noqa: E731
        owners = known(_pairs(owners, "--owner", "KEY=HARNESS, such as 3.4-code=codex, or with model and effort: '3.4-code=codex gpt-5 high'"))
        changed, reply = assignments.assign(text, owners, known(_pairs(approvals, "--approval", "KEY=user or KEY=auto, such as 3.7=auto"))), {}
    else:
        if not saved["step"] or saved["status"] == "Complete":
            raise ValueError("There is no step to hand over.")
        root, late = _root(path), saved["step"][0] in "345"
        if late and (done := _done_here(root, _roadmap(path)[1])):
            return {**saved, "handed_to": "", **done}
        log = _project_doc(path, "handoff-log.md")
        stopping = _stop_path(path).is_file()
        row = own if (own := saved.get("assigned") or {}).get("instead") else None  # it is not the first hunter's
        changed, rows, receiver = assignments.handoff(text, log.read_bytes().decode("utf-8"), sender, receiver, saved["step"],
                                                      saved["next_action"], notes, date.today().isoformat(), stopping, row)
        new = row if row and changed == text else assignments.lookup(assignments.parse(changed), assignments.key_for(saved["step"], saved["next_action"]))
        how = ", ".join(filter(None, (new["model"], new["effort"] and f"effort {new['effort']}"))) if new["harness"] == receiver else ""
        if name := os.environ.get("OVERLORD_SESSION", ""):
            known = _sessions(path)
            _sessions(path, {**known, name: {"role": "", **known.get(name, {}), "over": True}})
        reply = {"handed_to": receiver, "user_reply": ("Stopped at a safe point. " if stopping else "") +
                 f"Next: {saved['step']} → {receiver}{f' ({how})' if how else ''}. "
                 + (f"Say resume there in the session of the {assignments.ROLE_OF[new['key']]}, or in a new one." if receiver == sender else "Open it and say resume.")}
    if changed != text:
        _atomic_write(table, changed)
    if action == "assign" and owners and "running_check" not in saved:
        _hunts_again(path, owners, text)
        saved = _pending(path.read_text(encoding="utf-8"), path)  # it can answer who hunts
    if reply and (brief := _brief(path, saved, notes)):  # what the next one needs, before the row that starts it
        made = path.parent.parent / "docs" / "step-brief.md"
        _made(made)
        _atomic_write(made, brief)
        reply["step_brief"] = BRIEF
    if reply:  # last, since whoever waits for this row goes on right away
        _atomic_write(log, rows)
        # Nobody else commits it: on dev, or behind the signoff. While code is open, the row goes into the commit of that code.
        if late and not _out_of_git(root) and (lines := _lines(root)) and (lines[0] == lines[2] or _own_module(root) and set(_open(root)) == set(_for_commit(root, _open(root), None))):
            reply.update(_commit(path, f"Overlord: handoff at {saved['step']}", None, trailers))
            reply["user_reply"] += f" Not committed: {_few(reply['not_committed'])}." if "not_committed" in reply else ""
    owned = assignments.parse(changed)
    shown = {k: {**assignments.lookup(owned, k), "name": name, "can_wait": bool(default)} for k, (name, _, default) in assignments.SECTIONS.items()}
    return _assigned(path, {**saved, "assignments": shown, "second_hunter": assignments.second_hunter(changed), **reply})


def _last_path(path):
    """Says which session ran the last command. Not part of the project: it only matters on this computer, for a while."""
    return _lock_path(path).with_suffix(".last.json")


def _note_session(path, action):
    """A program that starts agents names their session in OVERLORD_SESSION, and so learns of commands from elsewhere."""
    try:
        durable.write(_last_path(path), json.dumps({"session": os.environ.get("OVERLORD_SESSION", ""), "action": action, "at": int(time.time())}))
    except OSError:
        pass  # it never stops a command


# What a role does itself. Not in it: what the user says in any session, and what only looks.
OF_A_ROLE = {"check", "gate", "review", "quality", "document", "module_ui", "tidy", "checkpoint", "propose_stack", "save_design", "design_step", "approve_plan", "weigh", "dispute", "deviate"}
_doer = {}  # whose step it was when the command began, or whose session this is


def _session_of(path, assigned, action):
    """Whose session this is: that of the role whose step it did first. After its handoff it is `over`, and only `resume` gives it a role again.
    Without OVERLORD_SESSION nobody can tell sessions apart, and it counts as that of the step."""
    name, whose = os.environ.get("OVERLORD_SESSION", ""), {key: assigned.get(key, "") for key in ("role", "harness", "model")}
    known = _sessions(path) if name else {}
    if action == "resume" and known.get(name, {}).get("over"):
        del known[name]
    if name and name not in known and (action == "resume" or action in OF_A_ROLE):
        _sessions(path, {**known, name: whose})
    return known.get(name, whose)


def _sessions(path, new=None):
    """{session: whose it is}. Not part of the project: it only matters on this computer. `new` replaces it."""
    kept = _lock_path(path).with_suffix(".roles.json")
    try:
        if new is not None:
            durable.write(kept, json.dumps(dict([*new.items()][-50:])))
        known = json.loads(kept.read_text(encoding="utf-8"))
        return known if isinstance(known, dict) else {}
    except (OSError, ValueError):
        return {}


def _not_yours(step, assigned, doer):
    """What a session hears when a step belongs to another role, or "". Where assignments.md names no harness, one session may do all."""
    if not doer or assigned.get("harness", "any") == "any" or not assigned.get("role"):
        return ""
    if doer.get("over"):
        return "This session has handed over: end your turn. It goes on only when the user says resume here."
    other = assigned["harness"] != doer["harness"] or not assignments.fits(doer["model"], assigned["model"])
    if assigned["role"] == doer["role"]:
        return (f"Step {step} belongs to {assignments.called(assigned)} now, in a fresh session: run work.py handoff --from <your harness> and end your turn.{UNSEEN}"
                if other and assigned.get("instead") else "")
    return (f"Step {step} belongs to the {assigned['role']}, in a session of its own, and this is the session of the {doer['role']}: "
            f"run work.py handoff --from <your harness> and end your turn.{UNSEEN if other else ''}")


def _last_command(path):
    try:
        return {"last_command": json.loads(_last_path(path).read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {}


def _planted_path(path):
    """Remembers the original of a file while mutation testing changes it."""
    return _lock_path(path).with_suffix(".planted.json")


ACTIONS = ("resume", "roadmap", "propose_stack", "save_design", "approve_design", "check", "checkpoint", "gate", "review",
           "affected", "mutate", "status", "metrics", "map", "compact", "next_release", "renumber", "approve_plan", "weigh", "dispute", "deviate", "design_step", "quality", "document", "module_ui", "tidy", "lean", "spec", "style", "look", "assign", "handoff", "update", "stop", "lesson", "parallel", "redact", "merge", "in_git", "first_commit", "cleanup", "limits", "issues", "wait", "rule", "move")
# What two of them were called before v0.25.0. The old names go on working, with the old --bugs and the old answer.
OLD_ACTIONS = {"hunt": "quality", "plant": "mutate"}
# Commands that only look, or that tools and plugins run: they are no work on a step.
UNTIMED = {"resume", "roadmap", "affected", "status", "metrics", "lesson", "rule", "parallel", "map", "compact", "assign", "update", "stop", "redact", "merge", "in_git"}
STOPPING = ("The user asked Overlord to stop at a safe point. Finish only the task you are on and record its check. Then commit, "
            "write the handoff row and the session notes (handoff), and end your turn. Start nothing new.")
STOPPED = "Stopped at a safe point. End your turn and start nothing new; the next resume goes on."


SENDS = {"approve_design", "approve_plan", "gate", "cleanup", "checkpoint", "next_release"}  # after them the plan on GitHub may be out of date


def work(action, **options):
    """One command. A check with `gate` also ticks its item, as a second command would."""
    path = Path(options.get("path", INFO_PATH)).resolve()
    _forget()
    _doer.clear()
    stay(path)
    if action == "stop":
        return _stop(path, options.get("cancel", False))
    own = {"cleanup": _cleanup, "limits": _set_limits, "issues": _issues, "wait": None if options.get("item") else _await_check, "move": _move_project}.get(action)
    result = own(path, options) if own else _work(action, **options)
    if isinstance(result, tuple):
        checked = result[1]
        gated = _work("gate", **{k: v for k, v in options.items() if k in {"path", "item", "commit", "trailers", "approved"}})
        result = {**gated, **{k: checked[k] for k in ("check_id", "passed", "exit_code")}, **({} if "error" in gated else {"gated": options["item"]})}
        action = "gate"
    if not {"error", "blocked", "built_in"} & result.keys() and action not in ("assign", "handoff") and (said := _not_yours(result.get("step"), result.get("assigned") or {}, _doer)):
        if not _doer.get("over") and (branch := _merge_first(path)):
            said = f"First bring {branch} into dev, which is still for this session (overlord/guides/merging.md). Then: {said}"
        result["next_action"] = f"{said} There: {result.get('next_action') or 'resume.'}"
    if action in SENDS and "error" not in result and not (options.get("verify") or options.get("dry")) and (sent := _sent(path)):
        result["issues"] = sent
    flag = _stop_path(path)
    if action != "status" and flag.is_file():
        if action == "resume" and flag.read_text(encoding="utf-8") == "stopped":
            flag.unlink()
        elif action == "handoff" and "error" not in result:
            durable.write(flag, "stopped")
            result["stop"] = STOPPED
        else:
            result["stop"] = STOPPED if flag.read_text(encoding="utf-8") == "stopped" else STOPPING
    return result


def _await_check(path, options):
    """Wait until the check that runs in this project ends, and return its result. It looks at the lock, which is free as soon as the process
    of the check is gone, however it ended. `timeout_seconds` ends only the waiting. Without a running check: the last one, named as such."""
    begun, limit, first = time.monotonic(), options.get("timeout_seconds"), None
    known = {c["id"] for c in _checks(path)}
    which = lambda run: (run.get("command"), run.get("item"), run.get("started"))  # noqa: E731
    while True:
        with _lock(path, wait=0, read=True) as running:
            saved = _pending(path.read_text(encoding="utf-8"), path)
        first = first or (running if running and running.get("command") else None)
        now = time.monotonic() - begun
        if first and (running is None or running and which(running) != which(first)) or running is None and now >= 3:  # one that was just started may not hold the lock yet
            break
        if running is not None and limit and now >= limit:
            return {**saved, "running_check": running, "next_action": running_note(running) or "Another Overlord command is still running. Run work.py wait again."}
        time.sleep(0.5)
    said = lambda c: {"check_id": c["id"], "checked": c.get("item"), "passed": c["passed"], "exit_code": c["exit_code"], "cwd": c["cwd"], "command": c["command"],  # noqa: E731
                      "output": c.get("output_tail", ""), **{name: c[key] for name, key in (("failed_tests", "failed"), ("flaky_tests", "flaky"), ("recorded", "red")) if c.get(key)}}
    new = [c for c in _checks(path) if c["id"] not in known and (not first or shlex.join(c["command"]) == first["command"])]
    if new:
        return _with_merge(path, {**saved, **said(new[0])})
    if first:
        return {**saved, "error": f"`{first['command']}` ended without a result: it was stopped, or it was no check of an item. Run it again if you need one."}
    done = _checks(path)
    nothing = f"No check is running in {_root(path)}. {'`last_check` ended before. ' if done else ''}{saved.get('next_action') or ''}"
    return _with_merge(path, {**saved, "next_action": nothing.strip(), **({"last_check": said(done[-1])} if done else {})})


def _building(path, saved, lines):
    """The module that is being built in this folder, or "". On dev and main nothing is: its branch may be open in another folder."""
    built = "3.4" <= (saved["step"] or "") <= "3.8" and not (lines and lines[0] in lines[1:3])
    return (saved.get("item") or "A module").split(".")[0] if built else ""


def _update_note(path):
    """Remembers the update that the user asked for while a module is built. It lies in the project's own folder, since the next modules begin there."""
    home = _home(_root(path))
    own = Path(home) / "overlord/tooling/info.md" if home else path
    return _lock_path(own if own.is_file() else path).with_suffix(".update.json")


def _asked_update(note):
    """What the user asked for, or {}. `tried`: it did not work, and holds nothing up."""
    try:
        return dict(json.loads(note.read_text(encoding="utf-8")))
    except (OSError, TypeError, ValueError):
        return {}


def _finished_here(path):
    """Whether the module of this branch is signed off, and nothing more is done on it than to merge it."""
    rm = _roadmap(path)[1]
    module = rm.items.get(_own_module(_root(path)))
    return bool(module) and "signoff" in module.fields and not (roadmap.tidying(module) and module.fields["tidy"] != "due") and all(d.done for d in rm.descendants(module.id))


def _built_here(path, saved):
    """The module whose Overlord an update would change while it is built, or "". One in a folder of its own keeps its Overlord until it takes dev in."""
    root, lines = _root(path), _lines(_root(path))
    out, module = _out_of_git(root), (saved.get("item") or "").split(".")[0]
    if "branch" in saved and not (out and _made_for(module.lower(), *lines[3:])):  # nothing of it is here; where git leaves Overlord out, every branch has the same one
        return ""
    if lines and not out and _finished_here(path):
        return ""
    if (out or not lines) and not (root / f"overlord/docs/checks/{module}.md").is_file():  # planned ahead, and no branch says that it has not begun
        return ""
    return _building(path, saved, None if out else lines)


def _to_dev(path, saved):
    """The way to dev for an update whose commit would not reach it from this branch, or "". It waits for no merge: the finished module comes into dev later, as without it."""
    root, lines = _root(path), _lines(_root(path))
    if not lines or lines[0] == lines[2] or _out_of_git(root) or not ("branch" in saved or (saved["step"] or "")[:1] in ("4", "5") or _finished_here(path)):
        return ""
    now, main, dev, local, known = lines
    place = (_git(root, "for-each-ref", "--format=%(worktreepath)", f"refs/heads/{dev}") or "").strip()
    if place and (Path(place) / ".git").exists():
        return f"Open {Path(place)}, where {dev} is"  # git allows a branch in one folder only
    within = lambda one, other: _git(root, "merge-base", "--is-ancestor", one, other) is not None  # noqa: E731
    behind = dev in local and within(dev, f"origin/{dev}") and not within(f"origin/{dev}", dev)
    return ((f"Commit what is open on {now} first. Then " if _open(root) else "") + ("" if dev in known else f"`git branch {dev} {main if main in known else 'HEAD'}`, then ")
            + f"`git switch {dev}`" + (f", then `git merge --ff-only origin/{dev}`" if behind else ""))


def _update_due(path, saved):
    """The update that was asked for, when the next module would begin, or ""."""
    asked = _asked_update(_lock_path(path).with_suffix(".update.json"))
    if not asked or asked.get("tried") or _built_here(path, saved) or (lines := _lines(_root(path))) and not lines[0]:  # commits on no branch are kept first
        return ""
    return _update_words(_to_dev(path, saved))


def _update_words(way):
    return f"The user asked for an update of Overlord, and it comes before the next module begins. {f'{way}, and there run' if way else 'Run'} `python3 overlord/tooling/work.py update`, then resume."


def _update_waits(path):
    """(the module that an update waits for, why it waits, the way to dev that it needs first), each "" when there is none. A module that is built in
    a folder of its own holds up no update of the project's folder."""
    lines = _lines(_root(path))
    try:
        saved = _pending(path.read_text(encoding="utf-8"), path)
        folder = _update_note(path).parents[2] != _root(path) and not (lines and lines[0] == lines[2])
        module = _own_module(_root(path)) if folder else _built_here(path, saved)
        why = ("This is the folder of one module." if folder else f"{module} is being built here." if module else
               "The last commits here are on no branch, and resume says how to keep them." if lines and not lines[0] else "")
        return module, why, "" if why else _to_dev(path, saved)
    except (OSError, ValueError):
        return "", "", ""  # a broken record: the new version may be able to repair it


def _update(path, source, *, dry=False, replace=False, now=False, cancel=False):
    """Update Overlord, or note it while a module is being built here: then `resume` says when it is due."""
    stay(path)
    note = _update_note(path)
    asked, own = _asked_update(note), note.parents[2] == _root(path)
    if cancel:
        note.unlink(missing_ok=True)
        return {"next_action": "Go on. Nobody asks for an update any more."}
    source, replace = source or asked.get("source") or update.SOURCE, replace or not asked.get("tried") and asked.get("replace", False)
    if dry or now and not own:
        return update.fetch(path, source, dry=dry, replace=replace)
    wanted = {"source": str(Path(source).expanduser().resolve()) if Path(source).expanduser().is_dir() else source, "replace": replace}
    durable.write(note, json.dumps({**wanted, "tried": True}))
    _, why, way = ("", "", "") if now else _update_waits(path)
    if why or way:
        durable.write(note, json.dumps(wanted))
        return {"status": "Waits", "next_action": _update_words(way) if way else  # what resume says too: one of the two has to be the way on
                f"{why} The update is noted and comes before the next module begins: resume in the project's own folder says when. Go on until then."}
    result = update.fetch(path, source, replace=replace)
    if "error" in result:
        return {**result, "next_action": "The next module does not wait for this update. Settle what is wrong, with the user where it needs them, and run `work.py update` again."}
    note.unlink(missing_ok=True)
    return result


def _cleanup(path, options):
    """Remove what finished modules left behind, as far as cleanup.json and the user allow it."""
    root = _root(path)
    with _lock(path, read=True) as running:
        text, lines = path.read_text(encoding="utf-8"), _lines(root)
        rm, saved = _roadmap(path)[1], _pending(text, path)
    if not options.get("dry"):
        _not_in_git(path.parent.parent / "docs")
    merged = lambda name, commit: _remote(root) and _on_github(root, name, commit, lines[2])[0]  # noqa: E731
    return cleanup.run(root, rm, lines, _gh, merged, busy="" if running is None else "a check is running", building=_building(path, saved, lines),
                       dry=options.get("dry", False), approved=options.get("approved", False), only=options.get("files", ()))


def _here(path, rm, ask=True):
    """What issues.py has to know about this folder. Without `ask` a branch that was squashed counts as open, since only GitHub knows better."""
    root = _root(path)
    lines, out, own = _lines(root), _out_of_git(root), _own_module(root)
    now, main, dev, local, known = lines or ("", "main", "dev", set(), set())
    whole = out or not lines or now == dev or now == main and dev not in known

    @functools.lru_cache(maxsize=None)
    def refs(*which):
        """{branch: its last commit}, here and on the server. One question to git for all of them: a project can have many modules."""
        return dict(line.split() for line in (_git(root, "for-each-ref", "--format=%(refname) %(objectname)", *which, "refs/heads", "refs/remotes/origin") or "").splitlines())

    def server():
        there = f"refs/remotes/origin/{dev}"
        return there if there in refs() else f"refs/heads/{dev}"

    @functools.lru_cache(maxsize=None)
    def merged(module, *there):
        """Whether the branches of a module are in one of these. A module without one was built on dev."""
        names = [name for name in sorted(known) if re.match(rf"{module}(?!\d)", name, re.I)] or [dev]
        for name in names:
            for copy in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
                if copy not in refs() or any(copy in refs("--merged", one) for one in there):
                    continue
                done, why, asked = _on_github(root, name, refs()[copy], dev) if ask and name != dev else (False, "", False)
                if why and asked:
                    raise ConnectionError(why.removeprefix("GitHub: "))
                if not done:
                    return False
        return True

    @functools.lru_cache(maxsize=None)
    def board():
        """The roadmap in dev."""
        try:
            return Roadmap.parse((_git(root, "show", f"{server()}:./{merging.BOARD}") or "").replace("\r\n", "\n"))
        except RoadmapError:
            return Roadmap.parse("")

    def reached(item):
        if dev not in known:
            return False
        return merged(rm.module_of(item.id), server()) if out else item.id in board().items and issues.finished(board(), board().items[item.id])

    def fetch(quick):
        if lines and (not quick or now == dev and not out):  # without an answer the last one holds
            cleanup._run(root, "git", "fetch", "--quiet", "origin", f"+refs/heads/{dev}:refs/remotes/origin/{dev}", seconds=max(1, min(30, _until - time.monotonic())) if _until else 30)
        for kept in (refs, merged, board):
            kept.cache_clear()
        there = f"refs/remotes/origin/{now}"
        return "" if out or there not in refs() or there in refs("--merged", "HEAD") else f"the server has commits of {now} that this folder lacks. Pull them, then run {issues.COMMAND} again."

    # Where the commits hold the roadmap, the branch of a module knows more about it than dev.
    mine = lambda module: out or not lines or (merged(module, server(), "HEAD") if whole else module == own)  # noqa: E731
    return issues.Here(rm, dev, out, whole, mine, reached, fetch)


def _issues(path, options):
    """What people reported on GitHub, for the user to decide, and the plan as GitHub shows it. Each only where issues.json turns it on."""
    global _asks, _looks
    root, approved, given = _root(path), options.get("approved", False), options.get("item") or "0"
    take, decline = options.get("take", ()), options.get("decline", ())
    if wanted := _pairs(options.get("settings", ()), "--set", "NAME=VALUE, such as reported_issues=on"):
        with _lock(path, read=True):
            issues.put(root, wanted, approved)
        return {"settings": issues.read(root), "next_action": f"Run {issues.COMMAND}." if issues.on(issues.read(root)) else "Go on."}
    if not re.fullmatch(r"#?\d+", given):
        raise ValueError("Write --id as the number of the issue, such as --id 12.")
    if (take or decline) and not approved:
        raise ValueError("Only the user decides about a reported issue, whatever is on auto. Ask them, and after their answer add --approved.")
    if set(take) & set(decline):
        raise ValueError("An issue cannot be taken and declined at once.")
    _asks, _looks = True, False
    _on_github.cache_clear()
    with _lock(path, read=True):
        if broken := durable.damaged(root, (merging.INFO, merging.BOARD)):
            raise ValueError(durable.advice(broken))
        if merging.MARKS.search(spec.read(_project_doc(path, "roadmap.md"))):
            raise ValueError(f"A merge stopped in {merging.BOARD}. Run work.py merge first.")
        text = path.read_text(encoding="utf-8")
        rm, saved = _roadmap(path)[1], _pending(text, path)

    def change(number, line):
        with _lock(path):
            doc = _project_doc(path, "roadmap.md")
            before = doc.read_text(encoding="utf-8")
            after = issues.without(before, number)
            after = _wait(after, [line]) if line else after
            if after != before:
                _atomic_write(doc, after)
                _show_status(path, text)

    module = _current_module(rm, _checks(path)) if saved["step"] == "3.1" else ""
    return issues.run(root, _gh, _here(path, rm), change, module=module, take=take, decline=decline, look=int(given.lstrip("#")))


def _sent(path):
    """What a command changed in the plan, sent at once where the user wants it on GitHub. It is no record, so a problem with it stops nothing. A harness may end a
    command that takes long, so all of it together has its time, and the rest goes with the next command."""
    global _until
    _until = time.monotonic() + issues.QUICK
    try:
        root = _root(path)
        return issues.run(root, _gh, _here(path, _roadmap(path)[1]), None, quick=True) if issues.on(issues.read(root)) else {}
    except Exception:  # noqa: BLE001
        return {}
    finally:
        _until = None


def _issues_due(path, saved):
    """What resume says about issues, or "". Nothing is asked over the network for it."""
    root = _root(path)
    try:
        if not issues.on(issues.read(root)):
            return ""
    except ValueError as error:
        return str(error)
    try:
        rm = _roadmap(path)[1]
        return issues.due(root, _here(path, rm, ask=False), saved["step"], _current_module(rm, _checks(path)))
    except (KeyError, OSError, ValueError):
        return ""  # no roadmap yet, or a broken one that the step itself reports


def _move_project(path, options):
    if not options.get("receiver"):
        raise ValueError("Name the project's new folder with --to.")
    return moving.move(path, options["receiver"], dry=options.get("dry", False))


def _set_limits(path, options):
    """The limits of the project, after those that the user chose are set. A file with a wrong number stops the other commands, and this one can repair it."""
    root = _root(path)
    if wanted := _pairs(options.get("settings", ()), "--set", "NAME=NUMBER, such as max_hunts=4"):
        with _lock(path, read=True) as running:
            limits.put(root, wanted, options.get("approved", False))
            _show_status(path, path.read_text(encoding="utf-8"), running)
    return {"limits": limits.shown(root)}


def _stop_path(path):
    """Says that the user asked to stop: "stopping" until the handoff, then "stopped" until the next resume."""
    return _lock_path(path).with_suffix(".stop")


# Only work.py writes these: the evidence of checks and gates.
EVIDENCE = re.compile(r"overlord/docs/(?:checks/[^/]+\.md|test-results\.md|validation-results\.md|handoff-log\.md)")


def guard(path, harness, files):
    """Why changing `files` now breaks Overlord's rules, or "". The harness asks before each edit: OpenCode through
    the overlord-guard plugin, Claude Code through the PreToolUse hook of its overlord agent. No lock: a check may hold it."""
    path = Path(path).resolve()
    root = path.parent.parent.parent
    names = []
    for name in files:
        try:
            names.append((root / name).resolve().relative_to(root).as_posix())
        except ValueError:
            continue  # outside the project: not Overlord's business
    if not names or not path.is_file():
        return ""
    if found := elsewhere(root):
        return found[0]
    flag = _stop_path(path)
    if flag.is_file() and flag.read_text(encoding="utf-8").strip() == "stopped":
        return "Overlord stopped at a safe point at the user's request. Change nothing until the next resume."
    if evidence := next((n for n in names if EVIDENCE.fullmatch(n)), None):
        return f"{evidence} holds evidence that only work.py writes."
    saved = _read_cursor(path.read_text(encoding="utf-8"), path)
    step, action = saved["step"] or "", saved["next_action"] or ""
    if saved.get("status") != "Active" or not step:
        return ""
    key = assignments.key_for(step, action)
    if key in ("3.4-code", "3.4-fix"):
        rm = _roadmap(path)[1]
        item = roadmap.position(rm, _checks(path))[1]
        test = rm.items[item].fields.get("test", "") if item in rm.items else ""
        if test and test in names:
            return (f"{test} is the test of {item}; the code makes it pass, not a change to it. If the test is wrong: "
                    f"work.py dispute --id {item} --markdown \"<why>\".")
    try:
        owner = assignments.lookup(assignments.read(path), key)["harness"]
    except ValueError:
        return ""
    try:
        rm = _roadmap(path)[1]
        current = rm.module_of(roadmap.position(rm, _checks(path))[1])
        if key == "3.6-hunt" and current:
            owner = (_hunter(path, rm, current)[0] or {"harness": "any"})["harness"]
        if other := next((o for n in names if (o := roadmap.owner(rm, n, current))), None):
            return (f"{other.id} owns {', '.join(roadmap.owns(other))}: it is built in parallel on its own branch. "
                    "Change it there, or after it is merged.")
    except (OSError, ValueError):
        pass
    if harness and owner not in ("any", harness):
        return f"Step {step} belongs to {owner}. Hand it over: work.py handoff --from {harness}."
    return ""


def _stop(path, cancel):
    """Ask the agent to stop at the next safe point, or take the request back. It needs no lock: a check may hold it."""
    flag = _stop_path(path)
    if cancel:
        flag.unlink(missing_ok=True)
    else:
        durable.write(flag, "stopping")
    _show_status(path, path.read_text(encoding="utf-8"))
    return {"stop": "" if cancel else "Stopping", "next_action": "The stop request is taken back." if cancel else
            "The agent finishes its task, records it, commits, hands off and stops."}


def _stopping(path):
    """What the status page says while a stop is requested, or ""."""
    flag = _stop_path(path)
    return ("Stopped at a safe point" if flag.read_text(encoding="utf-8") == "stopped" else "Stopping") if flag.is_file() else ""


TIME = "overlord/docs/time.md"
BRIEF = "overlord/docs/step-brief.md"
BRIEF_MARK = r"<!-- overlord-brief (\S+) (\S+) (\S+) (\S*) -->"


def _spec_list(root, heading, most):
    """The list items under "### <heading>" in the specification, at most `most`."""
    if not spec.exists(root):
        return []
    text = spec.read(spec.file(root))
    found = re.search(rf"^### {re.escape(heading)}[ \t]*\n(.*?)(?=^#|\Z)", text, re.M | re.S)
    return [line.strip() for line in found[1].splitlines() if re.match(r"[ \t]*(?:[-*]|\d+[.)])[ \t]+\S", line)][:most] if found else []


def _tenets(root):
    """The ranked tie-breakers under "### Tenets" in section 2 of the specification: "- A over B" lines."""
    return _spec_list(root, "Tenets", 7)


def _known_misses(path, docs):
    """From model-notes.md, what the model that builds is known to miss, without its name: a reviewer judges the work, not who made it."""
    notes = docs / "model-notes.md"
    if not notes.is_file():
        return []
    try:
        row = assignments.lookup(assignments.read(path), "3.4-code")
    except ValueError:
        return []
    names = [name for name in (row["model"], row["harness"]) if name and name != "any"]
    lines, taken = [], False
    for line in notes.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            taken = bool(heading) and any(assignments.fits(heading, name) or assignments.fits(name, heading) for name in names)
        elif taken and line.strip().startswith(("-", "*")):
            lines.append(line.strip())
    return lines[:8]


def _tests_now(rm, module, item, key):
    """Which tests run in this step, for the brief, or ""."""
    never = "Never the neighbouring tests, a folder or all of them: what breaks elsewhere is found once, at the end of the module."
    trial = (f"No trial version: {module} is on the light path." if roadmap.light(rm.items[module]) else
             f"A trial version only for a technique that is unclear or risky, of that part alone, with only the new tests of that part, by `{_aside()}`.")
    new = _few([f"`{t.fields['test']}`" for t in rm.descendants(module) if not t.done and "test" in t.fields])
    said = {"3-plan": f"none. {trial} {never}", "3.4-test": f"only the new ones{new and f', {new}'}, until each has failed. {trial} {never}",
            **({key: f"only `{rm.items[item].fields['test']}`. {never}" for key in ("3.4-code", "3.4-fix")} if "test" in rm.items[item].fields else {}),
            **dict.fromkeys(("3.6-hunt", "3.6-review"), f"only the test of what you examine. {never}")}.get(key)
    return f"**Tests now**: {said}" if said else ""


def _brief(path, saved, notes=("", "", "")):
    """The step brief: what the next model needs for its step and nothing else, from the records and the notes of
    the one before. Short enough for one screen. None outside of Stages 3 to 5."""
    step, root, docs = saved.get("step") or "", path.parent.parent.parent, path.parent.parent / "docs"
    if step[:1] not in "345" or saved.get("status") != "Active":
        return None
    rm, checks = _roadmap(path)[1], _checks(path)
    item = step[:1] == "3" and rm.modules() and roadmap.position(rm, checks)[1] or ""
    it, key = rm.items.get(item), assignments.key_for(step, saved.get("next_action")) or step
    head = (_git(root, "rev-parse", "--short", "HEAD") or "").strip()
    lines = [f"<!-- overlord-brief {step} {item or '-'} {key} {head} -->", "# Step brief", "",
             f"**{step} {item}**: {saved.get('next_action') or ''}".replace(" **", "**")]
    chain, one = [], it
    while one:
        chain.insert(0, one)
        one = rm.items.get(one.parent)
    lines += [""] * bool(chain) + [f"- {one.id} {one.title}" + "".join(f" | {k}: {v}" for k, v in one.fields.items() if k in ("test", "report", "look", "depends", "path"))
              for one in chain]
    module = chain[0].id if chain else ""
    if module and (now := _tests_now(rm, module, item, key)):
        lines[4:4] = ["", now]
    if module and (plan := docs / "modules" / f"{module}.md").is_file():
        said = [line.strip() for line in plan.read_text(encoding="utf-8").splitlines() if item and re.search(rf"\b{re.escape(item)}\b", line)]
        lines += [f"- In {module}.md: {line}" for line in said[:3]]
    # Who writes a test sees what it should prove, not the code. Hunters, reviewers and the writer see the work, not the builder's reasons.
    tester = key == "3.4-test"
    blind = tester or assignments.ROLE_OF.get(key) in ("reviewer", "hunter", "writer")
    # What stays the same from step to step comes first; it reads alike each time. What the records claim comes after it.
    if rules := _rules(path):
        lines += ["", RULES, "", *rules]
    if learned := _lessons(step):
        lines += ["", "## Lessons from earlier work", "", *learned]
    if tenets := _tenets(root):
        lines += ["", "## Tenets, the first wins", "", *tenets]
    if (tester or assignments.ROLE_OF.get(key) in ("reviewer", "hunter")) and (rules := _spec_list(root, "Invariants and protocols", 12)):
        lines += ["", "## Invariants and protocols", "", *rules]
    if module and (made := _touching(path, rm, module)):
        lines += ["", f"## Decisions that touch {module}", "", *[f"- {one}" for one in made]]
    if blind and key != "3.4-test" and (missed := _known_misses(path, docs)):
        lines += ["", "## What the author of this code is known to miss", "", *missed]
    lines += ["", f"## Claims to verify against {head or 'the working copy'}", "", "Overlord's records say so; check before you rely on it.",
              *[f"- {one.id}: {'done' if one.done else 'open'}" for one in chain[1:]]]
    ours = {one.id for one in chain[1:]} | {t.id for t in rm.descendants(item)} if it else set()
    if (last := next((c for c in reversed(checks) if c.get("item") in ours or item in c.get("red", ())), None)) and not tester:
        lines += ["", "## Last check", "", f"{'Passed' if last['passed'] else 'Failed'}: `{' '.join(last['command'])}` ({last.get('item')})"]
        if last.get("home"):
            lines.append("`~` in a command is the home folder: check takes it as it stands here.")
        if not last["passed"] and last.get("output_tail"):
            lines += ["", "```", *last["output_tail"].rstrip().splitlines()[-12:], "```"]
    own = [f for f in ((it.fields.get("test"), it.fields.get("report")) if it else ()) if f]
    others = {t.fields.get("test") for t in rm.items.values()} if (last or {}).get("red") else set()  # one check of the tests of many tasks
    near = list(dict.fromkeys(own + [f for f in (last or {}).get("inputs") or (last or {}).get("files") or [] if f not in others]))[:12]
    files = near[:1] if tester and it else near
    pages = sorted({page.relative_to(root).as_posix() for page in (docs / "map").glob("*.md") for name in near
                    if Path(name).name in page.read_text(encoding="utf-8")})[:6] if (docs / "map").is_dir() else []
    if files or pages:
        lines += ["", "## Files that matter", "", *[f"- {name}" for name in files], *[f"- {page} (its component)" for page in pages]]
    before = re.search(BRIEF_MARK, (docs / "step-brief.md").read_text(encoding="utf-8")) if (docs / "step-brief.md").is_file() else None
    since = _git(root, "log", "--format=%h %s", "--name-only", "-n", "8", f"{before[4]}..HEAD" if before and before[4] else "-3") or ""
    if since.strip() and not tester:
        lines += ["", "## Changed since the last brief", "", f"- Now: step {step} {item}".rstrip(), *[f"- {line}" if not line.startswith(" ") else line for line in since.strip().splitlines()[:20] if line.strip()]]
    ids = [one.id for one in chain]
    if ids and not blind and (kept := docs / "session-notes.md").is_file():
        said = [line for line in kept.read_text(encoding="utf-8").splitlines() if line not in "\n".join(rules).splitlines() and any(re.search(rf"\b{re.escape(i)}\b", line) for i in ids)]
        if said:
            lines += ["", "## From the session notes", "", *said[:6]]
    done, following, watch = (" ".join((n or "").split()) for n in notes)
    if not any(notes) and (log := docs / "handoff-log.md").is_file():
        rows = [row.split("|")[1:-1] for row in log.read_text(encoding="utf-8").splitlines() if row.startswith("| 20")]
        if rows and rows[-1][3].strip() == step:
            done, following, watch = (cell.strip() for cell in rows[-1][4:7])
    if (done or following or watch) and not blind:
        lines += ["", "## From the one before", "", *[f"- {label}: {text}" for label, text in (("Done", done), ("Next", following), ("Watch", watch)) if text]]
    needed = [saved.get("step_file") or ""]
    if module:
        needed.append(f"overlord/docs/modules/{module}.md")
    if any(one.states for one in chain) or step == "3.2":
        needed.append("docs/style-guide.md")
    if step in ("3.1", "3.2", "3.3") or key == "3.6-review":
        needed.append("docs/specification.md" if spec.exists(root) else "overlord/docs/scope-and-acceptance.md")
        needed += [doc.relative_to(root).as_posix() for doc in spec.about(root, _parts(rm.items[module]))] if module else []
    if key in ("3.6-hunt", "3.6-review", "3-tidy"):
        needed.append("overlord/_config/principles.md")
    lines += ["", "## Read", "", *[f"- {name}" for name in needed if name], "", "Open other documents only when this brief or the task points there."]
    return private.clean("\n".join(lines)) + "\n"


def _step_brief(path, saved):
    """The brief that resume returns: the saved one while the step, item and owner are the same, otherwise a fresh one."""
    try:
        made = (path.parent.parent / "docs" / "step-brief.md")
        fresh = _brief(path, saved)
        if fresh and made.is_file() and (old := made.read_text(encoding="utf-8")).split("\n", 1)[0].rsplit(" ", 2)[0] == fresh.split("\n", 1)[0].rsplit(" ", 2)[0]:
            part = re.compile(rf"^{RULES}\n.*?(?=^## )", re.M | re.S)
            now, old = part.search(fresh), part.sub("", old)  # a rule holds at once, also one that is younger than the brief
            return re.sub(r"^(?=## )", lambda _: now[0], old, count=1, flags=re.M) if now else old
        return fresh
    except Exception:  # noqa: BLE001  # the brief is no record: what is wrong with the records, they report themselves
        return None


def _made(file):
    """Make a missing file, which _atomic_write then fills. An existing one stays as it is: a scanner reads each file that changes."""
    if not file.exists():
        file.touch()


def _clock(path, step, item, next_action):
    """Write down when work on a step began and when its last command came. Time between sessions is no part of it."""
    log = path.parent.parent / "docs" / "time.md"
    if not step or not log.parent.is_dir() or log.is_symlink():
        return
    item = item or next(iter(re.findall(r"\bM\d+(?:\.\d+)*\b", next_action or "")), "")
    now, what = datetime.now().replace(microsecond=0).isoformat(), f"{step} {item}".strip()
    lines = (log.read_text(encoding="utf-8") if log.is_file() else
             "# Time\n\nEach line: when work on a step and its item began, and when its last command came.\n").rstrip("\n").split("\n")
    last = re.fullmatch(r"- (\S+) (\S+) (.+)", lines[-1])
    if not (last and last[3] == what and now[:16] == last[2][:16]):  # within the same minute it is not worth a write
        if last and last[3] == what:
            lines[-1] = f"- {last[1]} {now} {what}"
        else:
            lines.append(f"- {now} {now} {what}")
        _made(log)
        _atomic_write(log, "\n".join(lines) + "\n")
    _not_in_git(log.parent)


def _not_in_git(docs):
    """Git leaves out what belongs to this computer, or changes with every command: it would only cause conflicts between branches."""
    ignored = docs / ".gitignore"
    kept = ignored.read_text(encoding="utf-8") if ignored.is_file() else ""
    if missing := [n for n in unsaved.LINES if n not in kept.split()]:
        durable.write(ignored, (kept.rstrip("\n") + "\n").lstrip("\n") + "".join(f"{n}\n" for n in missing))


RULES = "## Rules from the user"
RULE = re.compile(rf"^{RULES}[ \t]*\n(.*?)(?=^## |\Z)", re.M | re.S)
EVERYWHERE = "- [user] "  # how a rule for all their projects begins among the lessons


NOTES = "overlord/docs/session-notes.md"


def _rules_in(notes):
    """{the first line of a rule: the rule} from the text of session notes. Indented lines belong to the one above."""
    found = RULE.search((notes or "").replace("\r\n", "\n"))
    return {_words(one): one.rstrip() for one in re.split(r"\n+(?=\S)", found[1].strip("\n")) if one.strip()} if found else {}


def _words(rule):
    return " ".join(re.sub(r"^\s*[-*]\s", "", rule.partition("\n")[0]).split())


def _noted_in(place):
    """The rules in the notes of a folder."""
    return _rules_in(file.read_text(encoding="utf-8", errors="replace") if (file := place / NOTES).is_file() else "")


def _said_here(root):
    """Where git keeps what belongs to this computer: a rule that is said or taken back holds from there at once, in every folder of the project and on
    every branch. None without git."""
    at, _, within = ("" if of_home(root) else _git(root, "rev-parse", "--git-common-dir", "--show-prefix") or "").partition("\n")
    if not at or not (within := within.strip()):  # a repository can hold several projects
        return (root / at).resolve() / "overlord-rules.txt" if at else None
    plain = lambda name: re.sub(r"\W+", "-", f"/{name}").rstrip("-")  # noqa: E731
    file = (root / at).resolve() / f"overlord-rules{plain(within)}-{hashlib.sha256(within.encode('utf-8', 'surrogateescape')).hexdigest()[:8]}.txt"
    old = file.with_name(f"overlord-rules{plain(within)}.txt")  # until v0.23.0, also for a folder whose name differs only in signs
    if old.is_file():
        info = "overlord/tooling/info.md"
        others = [one for one in (_git(root, "ls-files", "--full-name", "-z", "--", f":(top)*{info}") or "").split("\0") if one and one != within + info]
        if plain(within) not in [plain(one.removesuffix(info)) for one in others]:
            durable.append(file, old.read_text(encoding="utf-8", errors="replace"))
            old.unlink()
    return file


def _dev_notes(root):
    """(the copy of dev that is further on, the rules that its notes hold). None for the rules when dev has no such notes: then only this computer knows them."""
    copies = _copies_of_dev(root) if _lines(root) else []
    if not copies:
        return "", None
    dev = copies[0] if _git(root, "merge-base", "--is-ancestor", copies[-1], copies[0]) is not None else copies[-1]
    text = _git(root, "show", f"{dev}:./{NOTES}")
    return dev, None if text is None else _rules_in(text)


def _left_with(root, dev, ref="HEAD"):
    """The rules that the notes on dev had when this branch left it."""
    since = (_git(root, "merge-base", ref, dev) or "").strip()
    return _rules_in(_git(root, "show", f"{since}:./{NOTES}")) if since else {}


def _worktrees(root):
    """[(a folder of this repository, {what git says of it: value})], the project's own first."""
    blocks = [dict(row.partition(" ")[::2] for row in block.splitlines()) for block in (_git(root, "worktree", "list", "--porcelain") or "").split("\n\n")]
    return [(Path(rows["worktree"]), rows) for rows in blocks if "worktree" in rows]


def _of_dev(root):
    """The folders, other than this one, in which nobody passes a gate, so that a rule in their notes would go into dev as it lies there: the project's own,
    and one in which dev is open."""
    inside, dev = (_git(root, "rev-parse", "--show-prefix") or "").strip(), (_lines(root) or ["", "", ""])[2]
    dev = [place / inside for place, rows in _worktrees(root) if dev and rows.get("branch") == f"refs/heads/{dev}"]
    return [place for place in dict.fromkeys([*map(Path, filter(None, [_home(root)])), *dev]) if place.resolve() != root.resolve() and (place / NOTES).is_file()]


def _on_the_way(root, dev):
    """({rule: branch}, {rule: branch}): the rules that a folder or an open branch here takes out of dev, and those that one brings."""
    inside, places = (_git(root, "rev-parse", "--show-prefix") or "").strip(), []
    for place, rows in _worktrees(root):
        if "HEAD" in rows and (place / inside / NOTES).is_file():
            places.append((rows.get("branch") or rows["HEAD"], _noted_in(place / inside)))
    kept = {one: _rules_in(_git(root, "show", f"{one}:./{NOTES}")) for one in (_git(root, "for-each-ref", "--format=%(refname)", f"--no-merged={dev}", "refs/heads") or "").split()}
    out, new, gone = {}, {}, {one for one in kept if _holds(root, dev, one.removeprefix("refs/heads/"))}  # squashed into dev: a merge would change nothing
    for branch, own in [*places, *kept.items()]:
        if branch in gone and own == kept[branch]:
            continue
        base = _left_with(root, dev, branch)
        out.update(dict.fromkeys(base.keys() - own.keys(), branch))
        new.update(dict.fromkeys(own.keys() - base.keys(), branch))
    return out, new


def _not_on_dev(root, dev, there):
    """{rule: "+" or "-"} for what was said or taken back on this computer and does not stand on dev yet. The other lines go: from then on the notes
    decide, or a rule would return that another computer took back. An "@" line names dev as it was; v0.23.0 wrote none, and skips them."""
    lines, mark = {}, ""
    if not (said := _said_here(root)) or not said.is_file():
        return {}
    was = said.read_bytes()
    for row in was.decode("utf-8", errors="replace").splitlines():
        if row[:2] in ("+ ", "- "):
            lines.pop(row[2:], None)
            lines[row[2:]] = row[0], mark
        mark = row[2:] if row[:2] == "@ " else ""
    out, new = ({}, {}) if there is None else _on_the_way(root, dev)

    @functools.lru_cache(maxsize=None)
    def gone(mark):
        """The rules that a commit on dev took out since."""
        found = set()
        for one in (_git(root, "log", "--first-parent", "-m", "-p", "-U0", "--no-color", "--no-ext-diff", "--format=%x00", *([f"{mark}..{dev}"] if mark else [dev]), "--", NOTES) or "").split("\0"):
            less, more = ({_words(row[1:]) for row in one.splitlines() if row[:1] == sign} for sign in "-+")
            found |= less - more
        return found

    def settled(one, sign, mark):
        if (one in there) == (sign == "+"):  # dev says the same, and nothing from here will change that
            return one not in (out if sign == "+" else new)
        # Else it is settled when dev said the same in between. Of an old "-" nobody knows since when: a branch of this computer would still have it.
        return one in gone(mark) if mark or sign == "+" else one not in out
    left = {one: how for one, how in lines.items() if there is None or not settled(one, *how)}
    text = "".join(f"@ {mark}\n" * bool(mark) + f"{sign} {one}\n" for one, (sign, mark) in left.items())
    if text.encode() != was and said.read_bytes() == was:
        with contextlib.suppress(OSError):  # the next command does it
            durable.write(said, text) if text else said.unlink()
    return {one: sign for one, (sign, _) in left.items()}


def _rules_here(path):
    """The rules for this project, as _rules_in: those on dev, what the notes in the project's folder and in this one changed since they left it,
    and what was said on this computer."""
    root = _root(path)
    dev, there = _dev_notes(root)
    found = dict(there or {})
    for place in (Path(one) for one in (_home(root), root) if one):
        if not (place / NOTES).is_file() or (own := _noted_in(place)) == there:
            continue
        base = {} if there is None else _left_with(place, dev)
        for one in base.keys() - own.keys():
            found.pop(one, None)
        found.update({one: rule for one, rule in own.items() if rule != base.get(one)})
    for one, sign in _not_on_dev(root, dev, there).items():
        found.setdefault(one, f"- {one}") if sign == "+" else found.pop(one, None)
    return found


def _put_right(root):
    """Before the notes of this folder go to dev: take out the rules that the user took back elsewhere, and put back those that they said again."""
    dev, there = _dev_notes(root)
    said, noted = _not_on_dev(root, dev, there), _noted_in(root)
    again = {} if there is None or "+" not in said.values() else {one: rule for one, rule in _left_with(root, dev).items() if said.get(one) == "+"}
    if (rules := {**{one: rule for one, rule in noted.items() if said.get(one) != "-"}, **{one: rule for one, rule in again.items() if one not in noted}}) != noted:
        with contextlib.suppress(UnicodeDecodeError):  # no gate fails for that
            _write_rules(root / NOTES, rules)


def _write_rules(notes, rules):
    """Put these rules into session notes, in the place of those there."""
    text = (notes.read_text(encoding="utf-8") if notes.is_file() else "# Session Notes").rstrip("\n") + "\n"
    if not RULE.search(text):
        at = re.search(r"^## ", text, re.M)
        text = f"{text[:at.start()] if at else text + chr(10)}{RULES}\n\n{text[at.start():] if at else ''}"
    found = RULE.search(text)
    _write_as_it_was(notes, text[:found.start()] + "\n".join([RULES, *["", *rules.values()] * bool(rules)]) + "\n" + (f"\n{text[found.end():]}" if text[found.end():] else ""))


def _rules(path):
    """What the user wants from now on, in full: in this project, and in all of theirs from the lessons."""
    shared = _lessons_file()
    return list(dict.fromkeys([*_rules_here(path).values(), *(f"- {row[len(EVERYWHERE):]}" for row in (shared.read_text(encoding="utf-8", errors="replace").splitlines() if shared.is_file() else ())
                                                              if row.startswith(EVERYWHERE))]))


def _rule(path, words, everywhere=False, cancel=False):
    """Keep one rule of the user, for this project or for all of theirs, or take it back. Returns those that hold here."""
    line = private.clean(_words(words.strip()))
    if not line or "\n" in words.strip():
        raise ValueError("A rule is one line, such as: Ask before a new library comes in.")
    root, here, all_, shared = _root(path), _rules_here(path), _rules(path), _lessons_file()
    rows = shared.read_bytes().splitlines(keepends=True) if shared.is_file() else []
    left = [row for row in rows if row.rstrip() != f"{EVERYWHERE}{line}".encode()]
    if cancel and (left == rows if everywhere else line not in here):
        raise ValueError(f"There is no such rule. These hold: {' '.join(all_) or 'none'}" if f"- {line}" not in all_ else "This rule holds in this project alone. Take it back without --everywhere." if everywhere
                         else "This rule holds in all projects of the user. With --everywhere it is taken back in all.")
    if everywhere and cancel:
        durable.write(shared, b"".join(left))
    elif everywhere:
        _learn(path, line, "user")
    elif cancel or line not in here:
        own = _noted_in(root)
        _write_rules(root / NOTES, {one: rule for one, rule in own.items() if one != line} if cancel else {**own, line: own.get(line, f"- {line}")})
        if said := _said_here(root):
            at = (_git(root, "rev-parse", dev) or "").strip() if (dev := _dev_notes(root)[0]) else ""
            durable.append(said, f"@ {at}\n" * bool(at) + f"{'-' if cancel else '+'} {line}\n")
        for place in _of_dev(root):  # what is not committed there gives way. The rest stays as it is: git merges into no changed file
            own, kept = _noted_in(place), _rules_in(_git(place, "show", f"HEAD:./{NOTES}"))
            if (line in own) == cancel != (line in kept):
                _write_rules(place / NOTES, {one: rule for one, rule in {**own, line: kept.get(line, "")}.items() if rule})
    return _rules(path)


def _against(path, words, cancel):
    """The other branch here whose notes would undo what was just said about a rule, or ""."""
    root = _root(path)
    dev, there = _dev_notes(root)
    branch = "" if there is None else _on_the_way(root, dev)[cancel].get(private.clean(_words(words.strip())), "").removeprefix("refs/heads/")
    squashed = branch and branch in _lines(root)[3] and _went_in(root, branch, _lines(root)[2])  # and dev went on since: GitHub knows
    return "" if squashed or branch == (_git(root, "branch", "--show-current") or "").strip() else branch


def _write_as_it_was(file, text):
    """Write a file with the line ends that it has."""
    durable.write(file, text.replace("\n", "\r\n") if file.is_file() and b"\r\n" in file.read_bytes() else text)


def _picture(module, change, noted):
    """What the pictures of a change are called, by its first words: another change of the module, which waits already, has other ones."""
    name = "-".join([f"look/{module}", *re.findall(r"[a-z0-9]+", status.LOOK.sub("", change).lower())[:5]])
    return f"{name}-{len(noted) + 1}" if name == f"look/{module}" and noted or any(f"{name}-" in one for one in noted) else name


def _lessons_file():
    """The user's lessons, kept outside every project, so that each project learns from the others."""
    return Path(os.environ.get("OVERLORD_LESSONS") or Path.home() / ".overlord" / "lessons.md")


def _learn(path, words, step=""):
    """Add one lesson in general words, tagged with the step it is for. Returns how many there are."""
    line = " ".join(words.split())
    if not line or "\n" in words.strip():
        raise ValueError("A lesson is one line in general words, such as: Close files in a finally block, also on errors.")
    if _root(path).name.lower() in line.lower():
        raise ValueError("Write the lesson without the project's name or its details: it goes to every project of the user.")
    if step not in ("", "user") and not re.fullmatch(r"\d(?:\.\d)?", step):
        raise ValueError("--step names the step the lesson is for, such as 3.4.")
    file = _lessons_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    data = file.read_bytes() if file.is_file() else b"# Lessons\n\nWhat the user's projects taught, in general words. Every step brief shows the lines of its step first.\n\n"
    entry, end = f"- [{step}] {line}" if step else f"- {line}", b"\r\n" if b"\r\n" in data else b"\n"
    if entry.encode() not in data.splitlines():
        data = data.rstrip(b"\r\n") + end + entry.encode() + end
        durable.write(file, data)
    return sum(row.startswith(b"- ") for row in data.splitlines())


def _lessons(step):
    """At most 8 lessons for a brief: those tagged with this step first, then the general ones, the newest first."""
    file = _lessons_file()
    if not file.is_file():
        return []
    rows = [row.strip() for row in file.read_text(encoding="utf-8", errors="replace").splitlines() if row.startswith("- ")][::-1]
    return ([r for r in rows if r.startswith(f"- [{step}]")] + [r for r in rows if not r.startswith("- [")])[:8]


def _metrics(path, rm):
    """What Overlord's own records say about each module: minutes of work and of tests, checks and hunts, and its budget."""
    spent, checks = _time_spent(path, rm)["modules"], _checks(path)
    found = {}
    for mod in rm.modules():
        ids = {mod.id, *(d.id for d in rm.descendants(mod.id))}
        own = [c for c in checks if c.get("item") in ids and not c.get("partial")]
        found[mod.id] = {**spent.get(mod.id, {"work": 0, "tests": 0}), "checks": len(own), "failed_checks": sum(c.get("passed") is False for c in own),
                         "hunts": roadmap._hunts(mod), "failed_hunts": roadmap._failed(mod),
                         **({"budget": int(mod.fields["budget"])} if mod.fields.get("budget", "").isdigit() else {}),
                         **({"signoff": mod.fields["signoff"]} if "signoff" in mod.fields else {})}
    hunts = sum(m["hunts"] for m in found.values())
    return {"modules": found, "failed_hunt_rate": round(sum(m["failed_hunts"] for m in found.values()) / hunts, 2) if hunts else None,
            "cost": "Not recorded: no harness reports tokens or money to Overlord yet. Budgets count minutes of work."}


def _over_budget(path, rm, module):
    """Why a module waits for the user: it used its `budget:` of minutes. "" otherwise."""
    budget = rm.items[module].fields.get("budget", "")
    if not budget.isdigit():
        return ""
    used = _time_spent(path, rm)["modules"].get(module, {}).get("work", 0)
    return f"Module {module} used {used} of its {budget} minutes" if used >= int(budget) else ""


def _time_spent(path, rm):
    """{module: {"work": minutes, "tests": minutes}} from the time log and the checks, and the step now with when it began."""
    spent, log = {}, path.parent.parent / "docs" / "time.md"
    rows = re.findall(r"^- (\S+) (\S+) (\S+) ?(\S*)$", log.read_text(encoding="utf-8"), re.M) if log.is_file() else []
    for start, end, _, item in rows:
        if item in rm.items:
            took = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
            spent.setdefault(rm.module_of(item), [0, 0])[0] += took
    for check in _checks(path):
        if check.get("item") in rm.items:
            spent.setdefault(rm.module_of(check["item"]), [0, 0])[1] += check.get("seconds", 0)
    return {"modules": {m: {"work": round(w / 60), "tests": round(t / 60)} for m, (w, t) in spent.items()},
            **({"step": {"what": f"{rows[-1][2]} {rows[-1][3]}".strip(), "since": rows[-1][0]}} if rows else {})}


def _settle(path):
    """Approve, as the agent, the decisions whose section does not wait for the user, and record each choice."""
    root = _root(path)
    try:
        settled = decisions.settle(root, assignments.approvals(path))
        decisions.list_files(root)
    except (OSError, ValueError):
        return  # a document that cannot be read reports itself where it is used
    for one in settled:
        choices.note(root, one["section"], one["id"], f"approved by the agent, as the approval of {one['section']} is {one['approval']}; its choice stands")


def _work(
    action, *, path=INFO_PATH, markdown="", stack_needs=(), phase=None, files=(),
    outcome=None, approved=False, command=(), cwd=".", kind=None, check_id=None,
    timeout_seconds=None, pin_evidence=False, item=None, signoff=False, reopen=False, verify=False,
    delegated=False, gate=False, commit=False, trailers=(), since="", changes="", sender="", receiver="", notes=("", "", ""), owners=(), approvals=(), dry=False, to_step="", level="",
    rerun=False, chosen="", cancel=False, tests_from="", seen=False, until="",
):
    global _asks, _looks
    named, action = action, OLD_ACTIONS.get(action, action)
    if outcome == "merged" and action != "wait":
        raise ValueError("--outcome merged belongs to wait.")
    if outcome in NO_HUNT and action != "quality":
        raise ValueError(f"--outcome {outcome} belongs to quality.")
    _asks, _looks = action in ASKS and not verify, action == "status"
    _forget()
    path = Path(path)
    if path.is_symlink():
        raise ValueError("info.md must be a regular file.")
    path = path.resolve()
    markdown, notes = private.deep(markdown), private.deep(notes)
    reading = action in {"resume", "roadmap", "affected", "status", "metrics", "parallel", "assign"} or (action == "gate" and verify) or action == "in_git" and not chosen
    with _lock(path, read=reading) as running:
        root = _root(path)
        if running is None and action == "resume":
            durable.tidy(root)  # what a power cut left of a write
        audit = action == "resume" or action == "gate" and verify
        broken = durable.damaged(root) if audit else durable.damaged(root, (merging.INFO, merging.BOARD))
        if broken and not audit:
            raise ValueError(durable.advice(broken))
        if broken and action == "resume" and any(d["file"] in (merging.INFO, merging.BOARD) for d in broken):  # the cursor comes from them
            return {"status": "Blocked", "damaged": broken, "next_action": durable.advice(broken)}
        if broken and verify:
            return {"problems": [durable.advice([d]) for d in broken]}
        text = path.read_text(encoding="utf-8")
        if action == "merge":
            return _merge_as_said(path, trailers, approved, receiver, markdown, cancel)
        if left := [name for name in (merging.INFO, merging.BOARD) if (_root(path) / name).is_file() and merging.MARKS.search(spec.read(_root(path) / name))]:
            raise ValueError(f"A merge stopped in {' and '.join(left)}. Run work.py merge: it settles Overlord's records and names what is left for you.")
        if running is None:
            _settle(path)
        saved = _pending(text, path, include_context=action == "resume")
        step = saved["step"]
        if running:
            saved.update(running_check=running, next_action=running_note(running))
        elif running is None and (restored := planted.restore(_planted_path(path), root)):
            saved["restored"] = restored  # a run of mutation testing was killed
        if action not in UNTIMED and not verify and not dry:
            try:
                _clock(path, step, item, saved.get("next_action"))
            except (OSError, ValueError):
                pass  # the time log is no record that work depends on
        if (who := saved.get("assigned")) and who.get("role"):
            _doer.update(_session_of(path, who, action))
        if action in ("resume", "status"):
            saved.update(_in_git(root), **_team(text, path), **_merge_approved(root))
        if action == "resume":
            saved.update(_no_git(text, path))
            if broken:
                saved.update(damaged=broken, next_action=f"{durable.advice(broken)} Then: {saved.get('next_action') or 'resume again.'}")
            try:
                rm = _roadmap(path)[1]
                saved.update(_review_pending(path, rm))
                if saved.get("branch"):
                    root = _root(path)
                    if (own := _own_module(root)) and own != rm.module_of(saved.get("item")):
                        why = "is not in the roadmap" if own not in rm.items else "is signed off" if "signoff" in rm.items[own].fields else ""
                        saved["next_action"] = (f"This branch fits no open module: {own} {why}. " * bool(why) + ("" if own in rm.items else "Go to the one that `branch` names first. ")
                                                + (saved["next_action"] or ""))
            except (OSError, ValueError):
                pass  # no roadmap yet, or a broken one that the step itself reports
            _with_merge(path, saved, running)
            try:
                rm, lines = _roadmap(path)[1], _lines(root)
                saved.update(_also_changed(root, rm))
                if (saved["step"] or "").startswith("3.") and (own := rm.module_of(saved.get("item"))):
                    saved.update(_scratch(root, own))
                if not _building(path, saved, lines) and (left := cleanup.due(root, rm, lines)):
                    saved["cleanup_due"] = left
            except (KeyError, OSError, ValueError):
                pass  # no roadmap yet, or a wrong setting that cleanup itself reports
            if left := _issues_due(path, saved):
                saved["issues_due"] = left
            if "built_in" not in saved and (brief := _step_brief(path, saved)):
                return {"step_brief": brief, **saved}
            return {**({"rules": rules} if (rules := _rules(path)) else {}), **saved}

        def refused(message):
            # The next action still points to the real cursor after a stale call.
            return {**saved, "error": message}

        if action == "roadmap":
            try:
                rm = _roadmap(path)[1]
                module = _current_module(rm, _checks(path)) if rm.modules() else ""
            except (OSError, ValueError) as error:
                return refused(str(error))
            return {**saved, "version": rm.version, "module": module, "roadmap_slice": rm.slice(module)}
        if action == "gate" and verify:  # read-only, so it also audits a finished project
            try:
                return {**saved, "problems": roadmap.verify(rm := _roadmap(path)[1], _checks(path)) + _unlinked(path, rm)}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "parallel":
            try:
                rm = _roadmap(path)[1]
            except (OSError, ValueError) as error:
                return refused(str(error))
            return {**saved, **({"parallel_off": PARALLEL_OFF} if rm.left_out() else {}),
                    "parallel": [] if "update_due" in saved else [{"module": m.id, "owns": roadmap.owns(m), **_start(root, m)} for m in roadmap.parallel(rm)]}
        if action == "first_commit":
            try:
                made = _first_commit(text, root, trailers)
            except (OSError, ValueError) as error:
                return refused(str(error))
            return refused(made["commit_error"]) if "commit_error" in made else {**saved, **made}
        if action == "in_git":
            try:
                begin, end = _section(text, "### Project Info") if chosen in TEAM else (0, 0)  # before anything changes
                changed = update.in_git(root, {"team": "on", "alone": ""}.get(chosen, chosen), dry=dry)
            except (OSError, ValueError) as error:
                return refused(str(error))
            if chosen in TEAM:
                if f"\n- {WORKED_ON}:" not in text[begin:end]:  # a project from before v0.17, whose user says it unasked
                    text = f"{text[:begin]}{text[begin:end].rstrip()}\n- {WORKED_ON}:\n\n{text[end:]}"
                text = _edit_section(text, "### Project Info", _field_changes({WORKED_ON: TEAM[chosen]}))
                if not dry:
                    _atomic_write(path, text)
                changed.update(_team(text, path))
            return {**saved, **changed, **({"parallel_off": PARALLEL_OFF} if not changed["overlord_in_git"] and _wants_parallel(root) else {})}
        if action == "lesson":
            try:
                return {**saved, "lessons": _learn(path, markdown, to_step)}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "rule":
            try:
                rules = _rule(path, markdown, chosen == "everywhere", cancel)
                left = (_git(root, "status", "--porcelain", "--", "overlord/docs/session-notes.md") or "").strip()
                other = "" if chosen == "everywhere" else _against(path, markdown, cancel)
                return {**saved, "rules": rules, "next_action": "Commit overlord/docs/session-notes.md with your next commit, for everybody else who works on the project. " * bool(left)
                        + f"The notes on {other} say otherwise: run work.py merge there before it goes into dev. " * bool(other) + (saved["next_action"] or "")}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "metrics":
            try:
                return {**saved, **_metrics(path, _roadmap(path)[1])}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "status":
            data = _show_status(path, text, running)
            try:
                rm, root = _roadmap(path)[1], path.parent.parent.parent
                due = _open_merge(root, rm, saved["status"] == "Complete")
                saved.update({"merge": due} if due else {}, cleanup=cleanup.brief(root, rm, _lines(root)))
                if left := roadmap.before_main(rm):
                    saved["before_main"] = [{"module": m.id, "title": m.title, "findings": m.fields["findings"]} for m in left]
            except (OSError, ValueError):
                pass  # no roadmap yet
            _with_merge(path, saved, running)
            try:
                saved["issues"] = issues.brief(root, lambda: _here(path, _roadmap(path)[1], ask=False))
            except (KeyError, OSError, ValueError):
                pass  # the same
            if (listed := path.parent.parent / "docs" / "flaky.md").is_file():
                saved["flaky_tests"] = sorted(set(re.findall(r"`([^`]+)`", listed.read_text(encoding="utf-8"))))
            if stop := _stopping(path):
                saved["stop"] = stop
            if data and data.get("time"):
                saved["time"] = data["time"]
            if seen and running is None:
                choices.seen(_root(path))
            return {**saved, "page": status.PAGE, "dashboard": data, **_last_command(path)} if data else refused("The status page could not be written.")
        if action in {"assign", "handoff"}:
            try:
                return _pass_on(path, saved, action, sender, receiver, notes, owners, approvals, trailers)
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "affected":
            try:
                root = path.parent.parent.parent
                names = _files(path, files, _is_overlord(root)) if files else affected.changed_files(root, since)
                now = ""
                if (saved["step"] or "").startswith("3.") and saved.get("item"):
                    rm = _roadmap(path)[1]
                    now = _tests_now(rm, rm.module_of(saved["item"]), saved["item"], assignments.key_for(saved["step"], saved.get("next_action")))
                return {**saved, "affected": affected.save(root, affected.affected(root, _project_fields(text)["name"], names)), **({"tests_now": now} if now else {})} if names else refused("Nothing has changed.")
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "mutate":
            try:
                root = path.parent.parent.parent
                directory = _check_directory(root, cwd)
                limit, silent = _limits(path, timeout_seconds)
                if not command or not changes:
                    raise ValueError("Pass the test command with --command and the list of changes with --changes.")
                starts = lambda words: _executable(list(words), directory)  # noqa: E731
                with _announce(path, shlex.join(command), item), _labelled(root, (saved.get("item") or "").partition(".")[0]), batch.room(root) as jobs:
                    head, tests = batch.split(root, directory, command, silent=silent, starts=starts) or ((), ())
                    first = {"pytest": ["-x"], "unittest": ["-f"]}.get(affected.runner(head), [])  # the run ends at the first test that notices the change
                    return {**saved, "planted" if named == "plant" else "mutated": planted.plant(root, changes, starts(command), directory, limit, _planted_path(path), lambda names: _files(path, names), silent, jobs,
                                                              (starts([*head, *first]), tests) if head else None, lambda files: affected.closest(root, _project_fields(text)["name"], files), "bug" if named == "plant" else "change")}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "map":
            try:
                return {**saved, "map": codemap.update(path, _project_fields(text)["name"])}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "compact":
            try:
                return {**saved, "compacted": _compact(path)}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "redact":
            try:
                return {**saved, **({"status": "Preview"} if dry else {}), "redact": _redact(path, text, dry)}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "gate" and signoff and not delegated:
            # A module signed off while the user was away: their approval can come at any later step.
            try:
                doc, rm = _roadmap(path)
                if item in rm.items and rm.items[item].review_pending:
                    roadmap.review(rm, item, today=str(date.today()), approved=approved)
                    _atomic_write(doc, rm.render())
                    _show_status(path, text)
                    return {**saved, "version": rm.version, **_review_pending(path, rm)}
            except (OSError, ValueError) as error:
                return refused(str(error))
        if action == "renumber":
            try:
                before = roadmap.verify(_roadmap(path)[1], _checks(path))
                handed = saved["status"] == "Complete" or (_session(text) == NEXT_RELEASE and (step or "")[:1] in ("1", "2"))
                done = renumber.renumber(path, _roadmap(path)[1], _log_checks, dry=dry, handed=handed)
            except (OSError, ValueError) as error:
                return refused(str(error))
            out = _out_of_git(root)
            done.update({"no_way_back": update.NO_COPY} if out else {})
            if dry:
                return {**saved, "status": "Preview", "renumber": done}
            text = path.read_text(encoding="utf-8")
            _show_status(path, text)
            problems = roadmap.verify(_roadmap(path)[1], _checks(path))
            return {**_pending(text, path), **_refresh_map(path, text), "renumber": done, "problems": problems,
                    **({"error": "The evidence no longer fits. " + ("Take overlord/ from a backup." if out else "Undo this with git restore and git clean in overlord/docs.")}
                       if len(problems) > len(before) else {}),
                    **({} if out else {"commit": "Give work its own names and count versions by finished work"}),
                    "next_action": ("" if out else "Commit. ") + "Show the user the list of tags. Rename tags only when they say so, also on the server."}
        if action == "next_release":
            if saved["status"] != "Complete":
                return refused("Start the next release after handoff. This workflow is not complete.")
            try:
                updated, records = _next_release(text, path)
            except (OSError, ValueError) as error:
                return refused(str(error))
            for record in records:
                _atomic_write(*record)
            _atomic_write(path, updated)
            _show_status(path, updated)
            return _pending(updated, path)
        due = None
        if action == "check" and item and kind != "startup":
            try:
                due = _due(root, _roadmap(path)[1])
            except (OSError, ValueError):
                pass  # the check itself reports it
        due = due if due and due[1].id == item else None  # for the merge of a finished module, at any step
        if saved["status"] != "Active" and not due:
            return refused("An active workflow is required.")
        if action in OF_A_ROLE and not (approved or signoff or reopen or due or outcome in NO_HUNT) and (why := _not_yours(step, saved.get("assigned") or {}, _doer)):
            return refused(why)
        waits = assignments.approvals(path)
        if action in {"check", "gate", "review", "quality", "document", "module_ui", "tidy", "checkpoint", "approve_design", "approve_plan", "weigh", "dispute", "deviate"}:
            try:
                if not _roadmap(path)[1].named:
                    return refused(roadmap.OLD_NUMBERS)
            except (OSError, ValueError):
                pass  # no roadmap yet, or a broken one that the action itself reports
        if action == "check":
            try:
                if tests_from:
                    if cwd != ".":
                        raise ValueError("The names in the list start at the project's root: leave --cwd out.")
                    lists = [tests_from] if isinstance(tests_from, str) else tests_from
                    listed = list(dict.fromkeys(name for one in lists for name in affected.named(_root(path), one)))
                    command, files = [*command, *listed], [*files, *listed]
                else:
                    listed = ()
                _keep_out(root)
                if due and (why := _before_merge(path, due, rerun, command or files)):
                    raise ValueError(why)
                parts, says = (), None
                if not rerun and (not command or list(command[:2]) == OWN) and step != SETUP_STEP and kind != "startup":
                    parts, files, says = _own_list(path, text, _roadmap(path)[1], item, step, due, files)
                    command, cwd = ([*OWN, *([f"--id={item}"] if item else [])], ".") if len(parts) > 1 else (parts[0][1], parts[0][0])
                kind = "behavior" if says or due else kind
                result = _run_check(text, path, saved, command, cwd, files, kind, timeout_seconds, item, rerun, listed, parts, says, bool(due))
                if due:
                    _after_merge_check(path, due, result, rerun, trailers)
            except (OSError, ValueError) as error:
                return refused(str(error))
            updated = path.read_text(encoding="utf-8")
            _show_status(path, updated)
            if result["passed"] and item and not due:
                rm = _roadmap(path)[1]
                if rm.items[item].evaluation:  # the user decides first
                    result.update(_tell(path, updated, _news(path, updated, _pending(updated, path), rm, item)))
                elif gate:
                    return None, result  # gated by the caller, once this lock is free
            return result

        if action in ("review", "quality", "document", "module_ui") and (outcome or action in ("document", "module_ui")) \
                and not re.match(r"[345]\." if action == "quality" else r"3\.", step or ""):  # fixes of signed modules are checked in any later stage
            return refused("Record this during the development loop (Stage 3).")

        if action in ("review", "quality"):
            try:
                updated, rm, extra = _review(text, path, item, outcome, markdown, approved, action == "quality", sender)
            except (OSError, ValueError) as error:
                return refused(str(error))
            if rm:
                _atomic_write(path, updated)
                _show_status(path, updated)
            return {**_pending(updated, path), **extra}

        if action in ("document", "module_ui"):
            try:
                updated, _ = _planned_or_documented(text, path, action, item, outcome, markdown, files)
            except (OSError, ValueError) as error:
                return refused(str(error))
            _atomic_write(path, updated)
            _show_status(path, updated)
            return {**_pending(updated, path), **(_long_readme(_root(path)) if action == "document" and outcome != "skipped" else {})}

        if action in ("spec", "style"):
            try:
                if chosen == "files":
                    if not spec.exists(root):
                        raise ValueError("Only the decisions of a docs/specification.md go into files. The design record keeps its own.")
                    return {**saved, **decisions.to_files(root, dry)}
                asks = [m.id for m in _roadmap(path)[1].modules() if _deviation(path, _roadmap(path)[1], m.id).startswith("Ask the user")] if approved and str(step).startswith("3.") else []
                updated, shown = _documents(text, path, spec.SPEC if action == "spec" else spec.STYLE, level, files, outcome, markdown, approved)
                if asks and shown.get("requirements_accepted"):
                    doc, rm = _roadmap(path)
                    for module in asks:
                        roadmap.told(rm.items[module])
                    _atomic_write(doc, rm.render())
            except (OSError, ValueError) as error:
                return refused(str(error))
            if updated != text:
                _atomic_write(path, updated)
            _show_status(path, updated)
            return {**_pending(updated, path), **shown}

        if action == "lean":
            return {**saved, "lean": _lean(path.parent.parent.parent, since)}

        if action == "tidy":
            if not re.match(r"established|3\.", step or ""):
                return refused("Tidy up in the development loop (Stage 3), or at the start of an existing project.")
            try:
                updated, extra = _tidy(text, path, item, outcome, markdown, approved)
            except (OSError, ValueError) as error:
                return refused(str(error))
            _atomic_write(path, updated)
            _show_status(path, updated)
            return {**_pending(updated, path), **extra}

        if action in ("propose_stack", "design_step", "save_design", "approve_design") and str(step).startswith("2.") and spec.REQUIRED in text.splitlines() and not spec.exists(_root(path)):
            return refused(AGAIN)
        if action == "propose_stack":
            if not step or not re.fullmatch(r"2\.[1-6]", step) or saved.get("design_file"):
                return refused("Propose a stack during Design before saving it for review.")
            _scope(path)
            confirmed = _project_fields(text)["stack"]
            if confirmed:
                return {**saved, "confirmed_stack": confirmed}
            if not stack_needs:
                return refused(PROPOSE_STACK)
            try:
                proposed = _propose_stack(path, stack_needs)
            except ValueError as error:
                return refused(str(error))
            doc = _design(path)
            body, _ = _design_parts(doc.read_text(encoding="utf-8"))
            _atomic_write(doc, _design_text(body, proposed))
            return {**saved, "proposed_stack": proposed}

        if action == "save_design":
            if not step or not re.fullmatch(r"2\.[1-6]", step):
                return refused("Save design only during the design step.")
            _scope(path)
            doc = _design(path)
            body, _ = _design_parts(markdown)
            if not body:
                return refused("Pass the full design Markdown as markdown.")
            root = _root(path)
            if spec.exists(root):
                missing = spec.problems(root, design=True)[0] or list(filter(None, [spec.unread(root, "how")]))
                if missing:
                    return refused("The specification is not ready for review: " + " ".join(missing[:8]))
            if conflict := _launch_conflict(body):
                return refused(conflict)
            nonvisual = bool(re.search(r"^Interface:[ \t]*nonvisual[ \t]*$", body, re.M | re.I))
            if not saved.get("design_file") and (following := _next_owner(path, step, nonvisual)):
                return refused(f"{_belongs(path, step, following)}. Save what you have with design_step --step {following} and hand over.{_why_not_stay(path, step, following)}")
            proposed = ""
            if not _project_fields(text)["stack"]:
                if stack_needs:
                    try:
                        proposed = _propose_stack(path, stack_needs)
                    except ValueError as error:
                        return refused(str(error))
                else:
                    _, proposed = _design_parts(doc.read_text(encoding="utf-8"))
                if not proposed:
                    defaults = _stack_defaults(path)
                    return refused("Send stack_needs with the applicable keys: " + ", ".join(defaults) + ".")
            body = REVIEW_STAMP.sub("", body).strip()
            if not spec.exists(root):
                body = decisions.carry(doc.read_text(encoding="utf-8"), body)
            visual = visual_interface(body, proposed or _project_fields(text)["stack"])
            if visual and spec.exists(root) and not spec.accessible(root):
                return refused("People will see this interface, and no requirement names a standard for accessibility, such as WCAG 2.2 AA. Propose the one in overlord/guides/accessibility.md "
                               "to the user. When they leave it out, its ID stands under 3.3 of the specification with the reason.")
            if visual:
                try:
                    stamp = review_digest(doc.parent)
                    if spec.exists(root, spec.STYLE):
                        check_directions(doc.parent, body)
                except (OSError, ValueError) as error:
                    return refused(str(error))
                if review_link(doc.parent) not in body:
                    body += f"\n\n{review_link(doc.parent)}"
                body += f"\n\n<!-- overlord:ui-review {stamp} -->"
                if spec.exists(root, spec.STYLE):
                    spec.write_tokens(root)
            decision = "Visual design drafted for review." if visual else "Design drafted for review."
            if spec.exists(root):
                try:
                    plan, rm = _roadmap(path)
                    rm.check_milestones()
                    missing = _uncovered(path, rm) or _left_out(root, rm)
                except (OSError, ValueError) as error:
                    missing = str(error)
                if missing:
                    return refused(missing)
                text = _show(text, path, _design_text(body, proposed) + plan.read_text(encoding="utf-8"))
            updated = _move(text, DESIGN_REVIEW_STEP, decision)
            records = [(doc, _design_text(body, proposed))]
        elif action == "design_step":
            if step not in DESIGN_STEPS or saved.get("design_file"):
                return refused("Move between the steps 2.1 to 2.6 while the design is written, before it is saved for review.")
            if to_step not in DESIGN_STEPS:
                return refused("Pass --step with the step that comes next, 2.1 to 2.6.")
            _scope(path)
            doc = _design(path)
            before, proposed = _design_parts(doc.read_text(encoding="utf-8"))
            body, _ = _design_parts(markdown)
            if stack_needs and not _project_fields(text)["stack"]:
                try:
                    proposed = _propose_stack(path, stack_needs)
                except ValueError as error:
                    return refused(str(error))
            if not (body or before):
                return refused("Pass the design so far with --markdown-file.")
            if body and not spec.exists(_root(path)):
                body = decisions.carry(before, body)
            updated, records = _move(text, to_step, f"The design goes on at {to_step}.", DESIGN_GOES_ON), [(doc, _design_text(body or before, proposed))]
        elif action == "approve_design":
            if step != DESIGN_REVIEW_STEP or "design_file" not in saved and saved["next_action"] != assignments.AUTO["2.6"]:
                return refused("Save the design before seeking approval.")
            if not approved and waits["2.6"] == "user":
                return refused("Wait for the user's explicit 'approve design' reply.")
            if not approved and waits["1"] == "user" and _unaccepted(path):
                return refused(f"{SECTION_3} Wait for the user's explicit 'approve design' reply.")
            doc = _design(path)
            body, proposed = _design_parts(doc.read_text(encoding="utf-8"))
            if not body:
                return refused("The design record is empty. Save it for review.")
            if conflict := _launch_conflict(body):
                return refused(conflict)
            root = _root(path)
            if spec.exists(root) and not _was_shown(text, path, doc.read_text(encoding="utf-8") + _project_doc(path, "roadmap.md").read_text(encoding="utf-8")):
                return refused("The specification, the design or the roadmap was changed after the user saw it. Save the design again with save_design, say what changed, and ask for approval.")
            stamp = REVIEW_STAMP.search(body)
            start, end = _section(text, "## Resume Cursor")
            visual_draft = _read_field(text[start:end], "Last confirmed decision") == "Visual design drafted for review."
            if stamp or visual_draft:
                try:
                    current = review_digest(doc.parent)
                except (OSError, ValueError) as error:
                    return refused(str(error))
                if not stamp or stamp[1] != current or review_link(doc.parent) not in body:
                    return refused("The UI/UX review files changed. Save the design again and ask for fresh approval.")
            _scope(path)
            try:
                rm = _roadmap(path)[1]
                if not rm.modules():
                    raise RoadmapError("The roadmap has no modules. Add at least one module before approval.")
                rm.check_milestones()
                known = {d.id for d in decisions.read(root)}
                if unknown := [k[len("breaks: "):] for _, _, _, kinds in rm._headings() for k in kinds if k.startswith("breaks: ") and k[len("breaks: "):] not in known]:
                    raise RoadmapError(f"A milestone breaks with {unknown[0]}, which is no decision yet. Write it into {decisions.place(root)}: what changes for the users, and how they move on.")
                if spec.exists(root) and (missing := spec.unread(root, "how") or spec.unanswered(root)):
                    raise ValueError(missing)
                if _session(text) == NEXT_RELEASE:
                    if all("signoff" in m.fields for m in rm.modules()):
                        raise RoadmapError("Add this milestone's modules to the roadmap before approval.")
            except (OSError, ValueError) as error:
                return refused(str(error))
            if proposed and not _project_fields(text)["stack"]:
                text = _edit_section(text, "### Project Info", _field_changes({
                    "Tech Stack": proposed,
                }))
            if _session(text) in CHECKED_SESSIONS and CHECK_GATE not in text.splitlines():
                text = _record(text, CHECK_GATE)
            updated = _move(text, SETUP_STEP, f"{'User' if approved else 'Agent, as the user allows,'} approved the design and plan.")
            records = [_accept(path)] if spec.exists(root) else []
            if stamp and not approved and (drawn := directions(doc.parent, body)):
                mine, others = (", ".join(f"look/{one.name}" for one in some) for some in _chosen(drawn, body))
                mine, others = (mine, others) if mine else (others, mine)  # a design record from before the line “Look:”
                roadmap.wait(rm, next((m.id for m in rm.modules() if "signoff" not in m.fields), rm.modules()[0].id), "look",
                             f"the look, chosen for them: {mine}" + (f"; the other direction: {others}" if others else ""), today=str(date.today()))
                records.append((_project_doc(path, "roadmap.md"), rm.render()))
        elif action == "checkpoint":
            if phase not in PHASES:
                return refused("Choose testing, validation, or handoff.")
            if not step or step[0] != PHASES[phase][0] or (phase == "validation") != (step == "4.3"):
                return refused("Checkpoint the current phase before moving on.")
            if not markdown.strip():
                return refused("Pass the phase evidence as markdown.")
            if outcome == "skipped":
                return refused("Give the real check outcome as passed or failed.")
            try:
                covered = _files(path, files)
                evidence = None
                if pin_evidence or _requires_checks(text):
                    if phase == "handoff" and outcome not in {"passed", "failed"}:
                        raise ValueError("Give the handoff outcome as passed or failed.")
                    passed = outcome == "passed"
                    if passed or pin_evidence:
                        evidence = _verified_check(path, check_id, step, covered,
                                                   behavior=passed and phase != "handoff", passed=passed)
                if phase != "testing" and outcome != "failed" and (wait := _unaccepted(path)):
                    raise ValueError(wait)
                if phase == "testing" and outcome == "passed" and (problem := _pipeline_problem(path, again=f"stage 4 {_roadmap(path)[1].version}")):
                    raise ValueError(problem)
                if phase == "validation" and outcome == "passed" and _requires_checks(text):
                    _reviewed_criteria(path, markdown, check_id)
                note = markdown.strip().replace("<!-- overlord-check ", "&lt;!-- overlord-check ")
                if phase == "handoff" and outcome == "passed" and evidence:
                    note = _handoff_details(path, note, evidence)
                if check_id:
                    note += f"\n\nCheck: {check_id}"
                if phase == "handoff" and outcome == "passed" and (look := roadmap.unseen(_roadmap(path)[1])):
                    raise ValueError(f"The release waits. {look}")
                section, words = {"validation": ("4.3", "results"), "handoff": ("5", "release")}.get(phase, ("", ""))
                if section and outcome == "passed" and not approved and waits[section] == "user":
                    ask = f"Ask the user for “approve {words}”: show what was done and what is known not to work. After it, run the same checkpoint with --approved."
                    waiting = _move(text, step, _read_field(text[slice(*_section(text, "## Resume Cursor"))], "Last confirmed decision") or "", ask)
                    _atomic_write(path, waiting)
                    _show_status(path, waiting)
                    return {**_pending(waiting, path), "error": f"The user approves this step. {ask}",
                            **_tell(path, waiting, f"The {words} wait{'s' if words == 'release' else ''} for you.")}
                updated, records = _checkpoint(text, path, phase, note, files, outcome)
            except (OSError, ValueError) as error:
                return refused(str(error))
        elif action == "look":
            try:
                _look(path, _roadmap(path)[1], item, markdown)
            except (OSError, ValueError) as error:
                return refused(str(error))
            return {**saved, "looked": item, "next_action": f"Gate {item}."}
        elif action == "approve_plan":
            try:
                doc, rm = _roadmap(path)
                roadmap.approve_plan(rm, item, today=str(date.today()), approved=approved)
                step, _, next_action = roadmap.position(rm, _checks(path))
                updated, records = _move(text, step, f"User approved the plan of {item}.", next_action), [(doc, rm.render())]
            except (OSError, ValueError) as error:
                return refused(str(error))
        elif action == "dispute":
            try:
                doc, rm = _roadmap(path)
                if outcome is None and not markdown.strip():
                    raise ValueError("Say with --markdown why the test is wrong, by the specification.")
                test = rm.items[item].fields.get("test", "") if item in rm.items else ""
                if outcome is None and test and rm.items[item].done:
                    known = {one.id: one for one in decisions.read(root)}
                    named = [name for name in re.findall(r"\bD-\d+\b", markdown) if name in known]
                    if not named:
                        raise ValueError(f"{item} is done, and its code passed this test. Only a later decision makes it wrong: write that decision down first, and name it in --markdown, such as “D-7: …”.")
                    if waiting := [name for name in named if known[name].waits]:
                        raise ValueError(f"{waiting[0]} waits for the user's yes. Dispute the test after it.")
                if test and outcome == "passed" and not (root / test).is_file():
                    raise ValueError(f"{test}, the test of {item}, is gone. Put the file back, with what the decision leaves to be tested.")
                changed = _hash_files(root, [test]).get(test) if test and outcome == "passed" else ""
                counted = roadmap.counted(rm, item, _checks(path), _shape(root / test)) if changed else ""
                if choice := roadmap.dispute(rm, item, outcome, approved=approved, test_hash=changed or "", checks=_checks(path)):
                    choices.note(_root(path), "3.4-dispute", item, choice + (f": {' '.join(markdown.split())[:200]}" if markdown.strip() else ""))
                if markdown.strip() or outcome:
                    _review_log(path, rm.module_of(item), f"test of {item}, " + (outcome or "disputed"), "\n\n".join(filter(None, (counted, markdown or "No words."))))
                next_step, _, next_action = roadmap.position(rm, _checks(path))
                updated, records = _move(text, next_step, f"Test of {item}: {outcome or 'disputed'}.", next_action), [(doc, rm.render())]
            except (OSError, ValueError) as error:
                return refused(str(error))
        elif action == "deviate":
            try:
                if not step.startswith("3."):
                    return refused("Record a deviation during the development loop (Stage 3).")
                doc, rm = _roadmap(path)
                module = rm.module_of(item) if item in rm.items else item
                _deviate(path, rm, module, outcome, markdown)
                next_step, _, next_action = roadmap.position(rm, _checks(path))
                updated, records = _move(text, next_step, f"Deviation of {module}: {rm.items[module].fields['deviates']}.", next_action), [(doc, rm.render())]
            except (OSError, ValueError) as error:
                return refused(str(error))
        elif action == "wait" and until == "look":  # in every step: it holds only the release back
            try:
                doc, rm = _roadmap(path)
                if item in rm.items and rm.module_of(item) in rm.others():
                    return refused(_on_its_branch(root, rm, item))
                if item in rm.items and not outcome and markdown.strip():
                    shown, noted = {name for name in status.LOOK.findall(markdown) if (root / "overlord/docs" / name).is_file()}, [one for _, one in roadmap._unseen(rm.items[rm.module_of(item)])]
                    taken = " ".join(markdown.replace("|", "/").split()) not in noted and any(shown <= set(status.LOOK.findall(one)) for one in noted)
                    if len(shown) < 2 or taken:
                        return refused(("These pictures belong to a change that waits already, and one answer would clear both. " if len(shown) > 1 else "")
                                       + "Name both pictures in --markdown, before and after, as files of overlord/docs: {0}-before.png, {0}-after.png.".format(_picture(rm.module_of(item), markdown, noted)))
                roadmap.wait(rm, item, until, markdown, today=str(date.today()), outcome=outcome, files=files or ())
                _review_log(path, rm.module_of(item), "The user saw what changed" if outcome else "What changed for people, and the user has not seen yet", markdown)
                updated, records, asked = text, [(doc, rm.render())], ""
            except (OSError, ValueError) as error:
                return refused(str(error))
        elif action == "wait":
            try:
                if not step.startswith("3."):
                    return refused("An item waits during the development loop (Stage 3).")
                doc, rm = _roadmap(path)
                if item in rm.items and rm.module_of(item) in rm.others():
                    return refused(_on_its_branch(root, rm, item))
                told = not outcome and _news(path, text, saved, rm, item) if saved.get("item") == item else ""
                roadmap.wait(rm, item, until, markdown, today=str(date.today()), outcome=outcome)
                _review_log(path, rm.module_of(item), f"{item} " + (f"waits for {until or 'the user'}" if not outcome else "is in dev, as the user says" if outcome == "merged" else "waits no longer"), markdown or "No words.")
                next_step, _, next_action = roadmap.position(rm, _checks(path))
                updated, records = _move(text, next_step, f"{item} waits{' no longer' if outcome else ''}.", next_action), [(doc, rm.render())]
                asked = "" if outcome or told or until not in ("", "user") else f"A question waits for you: {roadmap.title(rm.items[item])}."
            except (OSError, ValueError) as error:
                return refused(str(error))
        elif action == "weigh":
            try:
                doc, rm = _roadmap(path)
                reason = " ".join(markdown.split())
                why = roadmap.choose_path(rm, item, chosen or None, approved=approved, reason=reason)
                chosen = rm.items[item].fields["path"]
                if why == reason:
                    choices.note(_root(path), "3-plan", item, f"light path, as it only shows things: {reason}")
                updated, records = _move(text, step, f"Module {item} takes the {chosen} path.", saved["next_action"]), [(doc, rm.render())]
                weighed = {"path": chosen, "why": why}
            except (OSError, ValueError) as error:
                return refused(str(error))
        elif action == "gate":
            try:
                doc, rm = _roadmap(path)
                checks = _checks(path)
                if not step.startswith("3."):
                    return refused("Gate roadmap items during the development loop (Stage 3).")
                if not item:
                    return refused("Pass --id with a roadmap item.")
                module = _workable(rm, checks, item)
                if item in rm.items and not _in_module(item, module):
                    return refused(f"{item} is outside the current module {module or '(all signed off)'}. {_on_its_branch(root, rm, item)}".strip())
                if away := _astray(root, rm, item, step):
                    return refused(away)
                if module and roadmap.unplanned(rm, rm.items[module]):
                    return refused(f"The user has to approve the plan of module {module} first: approve plan {module}")
                if item in rm.items and rm.items[item].kind == "task" and not reopen and (stopped := roadmap.fixes_stopped(rm, rm.items[item], checks)):
                    mine = rm.items[rm.module_of(item)]
                    if not approved and roadmap.asks(rm, "3.4-fix", mine):
                        return refused(stopped)
                    if not approved:
                        choices.note(_root(path), "3.4-fix", item, f"the fixer got another round after {roadmap._failures(rm.items[item], checks)} failed checks, "
                                                                     f"as the approval of 3.4-fix is {roadmap._approval(rm, '3.4-fix')}")
                    roadmap.go_on(rm, rm.items[item], checks)  # another round, by the user's yes or on auto
                    next_step, _, next_action = roadmap.position(rm, checks)
                    updated, records = _move(text, next_step, f"The fixer goes on with {item}.", next_action), [(doc, rm.render())]
                    for record in records:
                        _atomic_write(*record)
                    _atomic_write(path, updated)
                    return _pending(updated, path)
                if signoff and (wait := _unaccepted(path)):
                    return refused(wait)
                if module and not reopen and (why := rm.deviation(module)):
                    return refused(why)
                newer, code = not reopen and item in rm.items and _newer(path, rm, checks, rm.items[item]), []
                if signoff and item in rm.items:
                    bad = roadmap.verify(rm, checks, [rm.items[item]] + rm.descendants(item))
                    if bad:
                        return refused(f"{item} refused, {bad[0]}")
                    changed, code = _since_gate(path, rm, checks, rm.items[item])
                    if code or changed and not newer:
                        return refused(_before_signoff(path, rm, item, [] if newer else changed, code))
                    newer = newer and bool(changed)
                if item in rm.items and rm.items[item].kind == "module" and (newer or not (signoff or reopen)) and (wrong := " ".join(_barred(path, text, rm, item)) or _pipeline_problem(path, "module")):
                    return refused(wrong)
                if (item in rm.items and rm.items[item].kind == "task" and not reopen and module
                        and not any(t.done for t in rm.descendants(module) if t.kind == "task") and (drift := _drift(path, rm, module))):
                    return refused(f"Make module {module} agree before any code: {drift}.")
                if item in rm.items and rm.items[item].evaluation and (bare := _bare_report(path, rm.items[item].fields["report"])):
                    return refused(bare)
                # Where the user chose automatic approval, they can still look at a module later.
                free = not roadmap.asks(rm, "3.7" if signoff else "3.4-decide", rm.items[rm.module_of(item)]) if item in rm.items else waits["3.7" if signoff else "3.4-decide"] == "auto"
                stands = not newer and not signoff and not reopen and item in rm.items and roadmap.waits_for_signoff(rm.items[item])  # with the checks of its repairs
                if newer or stands:
                    code = _since_gate(path, rm, checks, rm.items[item])[1]
                    if stands and (bad := roadmap.verify(rm, checks, [rm.items[item]] + rm.descendants(item))):
                        return refused(f"{item} refused, {bad[0]}")
                    green = _gate_checks(rm.items[item], checks)[-1] if stands else roadmap.gate(rm, item, checks, today=str(date.today()))
                    if code:
                        del rm.items[item].fields["inspected"]
                    if signoff and (changed := _since_gate(path, rm, checks, rm.items[item])[0]):
                        return refused(_before_signoff(path, rm, item, changed, []))
                if signoff or not (newer or stands):
                    green = roadmap.gate(rm, item, checks, today=str(date.today()), signoff=signoff, approved=approved or free,
                                         reopen=reopen, delegated=delegated or (free and not approved))
                if not (signoff or reopen) and rm.items[item].states and (unseen := _unseen(path, rm.items[item], green)):
                    return refused(unseen)
                of_module = green and rm.items[item].kind == "module"
                if changed := _unseen_since(path, rm, checks, green) if of_module else _changed(path, green):
                    return refused(_before_signoff(path, rm, item, changed, [], signoff=False) if of_module else _stale(changed, "the check before gating"))
                next_step, _, next_action = roadmap.position(rm, checks)
                if next_step == "4.1":  # the last module was signed off
                    text, next_action = _complete_step(text, 3), None
                verb = "Signed off" if signoff else "Reopened" if reopen else "Gated"
                updated, records = _move(text, next_step, f"{verb} {item}.", next_action), [(doc, rm.render())]
            except (OSError, ValueError) as error:  # GateError and RoadmapError are ValueErrors
                return refused(str(error))
        else:
            return refused(f"Choose {', '.join(ACTIONS)}.")

        # Record evidence before moving the cursor. Each update can be safely retried.
        for record in records:
            _atomic_write(*record)
        _atomic_write(path, updated)
        result = _pending(updated, path, include_context=action in {"save_design", "approve_design"})
        if action == "weigh":
            result.update(weighed)
        if action == "wait":
            result.update(_tell(path, updated, asked))
            if not outcome and until in ("", "user") and (lines := spec.said_about(root, markdown, path.parent.parent / "docs/feedback.md")):
                result["said_before"] = {"lines": lines, "then": "When one of these lines is already the user's answer, don't ask: run wait --outcome passed with that line as --markdown, and go on. An approval still needs their word."}
        if action == "gate":
            covered = green.get("inputs") or list(green["files"]) if not (signoff or reopen) else []
            _keep_out(_root(path))
            _put_right(_root(path))
            notes = _commit_notes(path, rm, item, covered, checks)
            if code:
                result["review_again"] = f"Code that the review read changed: {_few(code)}."
            if rm.items[item].kind == "module" and not (signoff or reopen) and rm.visual and not any(f.states for f in rm.children(item)):
                result["without_pictures"] = f"No feature of {item} has a look: field. If the user can see something of this module, add it to that feature and reopen the module before the review."
            if signoff:
                root, numbered = _root(path), rm.items[item].fields["version"]
                lines, together = _lines(root), roadmap.owns(rm.items[item])
                later = lines and lines[0] not in lines[1:3] and (together or _ahead(root, lines[2]))
                due = _merges(root, rm, complete=rm.completes(rm.items[item]), bring=bool(later))
                result.update({} if later else {"tag": f"v{numbered}"}, **due)
            elif rm.items[item].kind == "feature" and rm.items[item].fields.get("version") == rm.version:
                result["tag"] = f"v{rm.version}"  # a fix after the signoff: the next pre-release
            result.update(version=rm.version, **_refresh_map(path, updated), **_review_pending(path, rm), **_also_changed(root, rm), **_tell(
                path, updated, _news(path, updated, result, rm, item, signoff=signoff)))
            if commit and not (signoff or reopen) and "commit" in notes:
                made = _commit(path, notes["commit"], covered, trailers)
                notes = {k: v for k, v in notes.items() if k != "commit"} if "committed" in made else notes
                result.update(made)
            result.update(notes)
        elif action == "save_design":
            missing = [name for name in ("Patterns", "Decisions", "Assumptions") if not re.search(rf"^#+ {name}\b", markdown, re.M | re.I)]
            if missing:
                result["missing_headings"] = f"Add {' and '.join(missing)} to the design, with “None” where there is nothing, and save it again."
            if _unaccepted(path):
                result["requirements_changed"] = SECTION_3
            result.update(_tell(path, updated, "The design is ready for you to read."))
        elif action == "checkpoint" and result["status"] == "Complete":
            result.update(_tell(path, updated, "The release is finished and handed over."))
            released = _roadmap(path)[1].released
            result.update(_merges(path.parent.parent.parent, None, "handoff"), **({"tag": f"v{released}"} if released != "0.0.0" else {}))
        if action == "dispute" and counted:
            result["test_count"] = counted
        _show_status(path, updated)
        return result


def _markdown(args):
    """The design or checkpoint text from exactly one of --markdown, --markdown-file, --markdown-stdin."""
    if sum((bool(args.markdown), bool(args.markdown_file), args.markdown_stdin)) > 1:
        raise ValueError("Give the text once: --markdown, --markdown-file or --markdown-stdin.")
    if args.markdown_stdin:
        return sys.stdin.buffer.read().decode("utf-8")
    if args.markdown_file:
        source = INFO_PATH.resolve().parent.parent.parent / args.markdown_file
        if not source.is_file():
            raise ValueError(f"--markdown-file is not a file: {args.markdown_file}")
        return source.read_bytes().decode("utf-8")
    return args.markdown


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows consoles and pipes default to a legacy code page
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=(*ACTIONS, *OLD_ACTIONS), metavar="action", help=", ".join(ACTIONS))
    parser.add_argument("--markdown", default="")
    parser.add_argument("--markdown-file", help="Read the text from this file (workspace-relative or absolute). "
                        "Use it for anything longer than a few lines.")
    parser.add_argument("--markdown-stdin", action="store_true", help="Read the text from stdin as UTF-8.")
    parser.add_argument(
        "--stack-need", action="append", default=[],
        help="An applicable key from stack-defaults.json. Repeat for each need.",
    )
    parser.add_argument("--phase", choices=PHASES)
    parser.add_argument("--file", action="append", default=[], help="A file, a folder (every project file below it) "
                        "or a quoted pattern such as 'src/**/*.py'. Repeat for each.")
    parser.add_argument("--outcome", choices=("passed", "failed", "skipped", "merged", *NO_HUNT), help="merged: only for wait. refused and limit: only for quality, when the tester's provider refused, or its usage limit is reached; its message goes into --markdown. skipped: only for a review, a quality check or the second reader of spec, with --approved, and for document and module_ui, with the reason.")
    parser.add_argument("--approved", action="store_true",
                        help="Only after the user's explicit approval: design, module signoff, or an evaluation decision. With merge: their yes to exactly this merge, never your own judgement "
                        "or an older or general yes; their words go into --markdown.")
    parser.add_argument("--into", dest="to", default="", help="With merge --approved: where the branch goes. Default: dev from the branch of a module, main from dev. An urgent repair goes into main.")
    parser.add_argument("--command", action="append", default=[], help="One check argv item. Repeat for each item.")
    parser.add_argument("--tests-from", action="append", help="With check: a list that affected wrote. Its tests are added to the command and the files. Can be repeated.")
    parser.add_argument("--cwd", default=".", help="Workspace-relative check working directory.")
    parser.add_argument("--kind", choices=("startup", "behavior"))
    parser.add_argument("--light", dest="chosen", action="store_const", const="light", default="", help="With weigh: the light path. Against the plan with --markdown WHY for a module that only shows things, or with --approved.")
    parser.add_argument("--full", dest="chosen", action="store_const", const="full", help="With weigh: the full path.")
    parser.add_argument("--on", dest="chosen", action="store_const", const="on", help="With in_git: the project's commits hold Overlord too.")
    parser.add_argument("--off", dest="chosen", action="store_const", const="off", help="With in_git: git leaves Overlord out. Both only when the user asks for it.")
    parser.add_argument("--team", dest="chosen", action="store_const", const="team", help="With in_git: the user works in a team. The same as --on, and nobody asks again.")
    parser.add_argument("--alone", dest="chosen", action="store_const", const="alone", help="With in_git: the user works alone. Git goes on as before, and nobody asks again.")
    parser.add_argument("--everywhere", dest="chosen", action="store_const", const="everywhere", help="With rule: it holds in all projects of the user, in general words. Without it, in this one.")
    parser.add_argument("--cancel", action="store_true", help="With stop, and with update that waits: take the request back. With rule: take back the one in --markdown. With merge: the user takes back their yes to it.")
    parser.add_argument("--rerun", action="store_true", help="With check: run only the tests that failed in the item's last check. It never counts for a gate.")
    parser.add_argument("--for", dest="until", default="", metavar="WHAT", help="With wait --id: what the item waits for: user (as without it; --markdown is the question), outside, "
                        "a module, feature or task that comes first, or look: the user has not seen yet what changed for people, and only the release waits. --outcome passed says that it is over, with the user's answer as --markdown.")
    parser.add_argument("--timeout", type=int, help="With check and mutate: stop the run after this many seconds, and only then. Without it there is no "
                        f"time limit, and a run that writes nothing for 30 minutes is stopped ({project_files.SILENT} in {CHECK_CONFIG}). "
                        "With wait: wait no longer than that; the check goes on.")
    parser.add_argument("--check-id")
    parser.add_argument("--pin-evidence", action="store_true", help="Require current check evidence matching the checkpoint outcome.")
    parser.add_argument("--id", help="Roadmap item ID for check and gate. With issues: the number of the one to read.")
    parser.add_argument("--signoff", action="store_true", help="With gate: sign off a gated module (needs --approved).")
    parser.add_argument("--delegated", action="store_true", help="With --signoff: the user said to continue without "
                        "them. The module stays listed for their review until they approve it.")
    parser.add_argument("--reopen", action="store_true", help="With gate: reopen a gated module after feedback.")
    parser.add_argument("--verify", action="store_true", help="With gate: report ticked items whose evidence fails.")
    parser.add_argument("--gate", action="store_true", help="With check: gate the item when the check passes.")
    parser.add_argument("--commit", action="store_true", help="With gate, or check --gate: commit the checked files, the "
                        "standard documents and Overlord's records. Other changes stay as they are.")
    parser.add_argument("--trailer", action="append", default=[], help="With --commit: a last line of the message, such as "
                        "'Co-Authored-By: ...'. Repeat for each.")
    parser.add_argument("--since", default="", help="With affected: compare with this commit, tag or branch.")
    parser.add_argument("--changes", default="", help="With mutate: a JSON file, " + planted.EXAMPLE)
    parser.add_argument("--bugs", dest="changes", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    parser.add_argument("--owner", action="append", default=[], help="With assign: who does which steps, as KEY=HARNESS or 'KEY=HARNESS MODEL EFFORT' "
                        f"({', '.join(assignments.KEYS)}), or {assignments.SECOND_KEY}=none. Repeat for each. Without it, only shows them.")
    parser.add_argument("--approval", action="append", default=[], help="With assign: who approves a section, as KEY=user or KEY=auto, "
                        "such as 3.7=auto. Only when the user asks for it.")
    parser.add_argument("--set", action="append", default=[], help="With limits: a limit as NAME=NUMBER, such as max_hunts=4. Without it, only shows them. "
                        "With issues: a setting as NAME=VALUE, such as reported_issues=on. Repeat for each. Only when the user asks for it.")
    parser.add_argument("--take", type=int, action="append", default=[], metavar="N", help="With issues: the user wants this reported issue as work (needs --approved). Repeat for each.")
    parser.add_argument("--decline", type=int, action="append", default=[], metavar="N", help="With issues: the user does not want it (needs --approved). Repeat for each.")
    parser.add_argument("--from", dest="sender", default="", help="With handoff: your harness, such as claude-code, codex or opencode, or the key of a section it owns, such as 2-arch. With quality --outcome refused or limit: who cannot do the check, such as 'opencode opus high'.")
    parser.add_argument("--to", default="", help="With handoff: the harness that goes on. Default: the one assigned to the step. With move: the project's new folder.")
    parser.add_argument("--done", default="", help="With handoff: what you finished.")
    parser.add_argument("--next", default="", help="With handoff: what comes next. Default: the saved next action.")
    parser.add_argument("--watch", default="", help="With handoff: what the next agent has to know.")
    parser.add_argument("--step", default="", help="With design_step: the step of the design that comes next, such as 2.5.")
    parser.add_argument("--level", default="", choices=("", *spec.LEVELS), help="With spec and style: how thorough the document is. It can be raised later. "
                        "--file names a document that the user brought.")
    parser.add_argument("--open", action="store_true", help="With status: show the page in the browser.")
    parser.add_argument("--source", default="", help=f"With update: a folder or git address of Overlord. Default: {update.SOURCE}")
    parser.add_argument("--now", action="store_true", help="With update: also while a module is being built here. Without it the update waits and comes before the next one begins.")
    parser.add_argument("--decisions-to-files", dest="chosen", action="store_const", const="files", help="With spec, only when the user asks: move the decisions of section 11 into docs/specification/decisions/, "
                        "one file each. Every word, mark and date stays.")
    parser.add_argument("--dry-run", action="store_true", help="With update, move, renumber, redact, in_git, cleanup and spec --decisions-to-files: only say what would change.")
    parser.add_argument("--replace", action="store_true", help="With update: also replace workflow files that were changed in this project.")
    args = parser.parse_args()
    project_files.end_with_me()
    if args.action not in ("update", "status", "metrics", "stop", "in_git", "cleanup", "limits", "issues") and not (args.action == "wait" and not args.id) and (args.action != "assign" or args.owner):  # whoever only looks does not work on it
        _note_session(INFO_PATH.resolve(), args.action)
    try:
        result = _update(INFO_PATH.resolve(), args.source, dry=args.dry_run, replace=args.replace, now=args.now, cancel=args.cancel) if args.action == "update" else work(
            args.action, markdown=_markdown(args), stack_needs=args.stack_need, phase=args.phase,
            files=args.file, outcome=args.outcome, approved=args.approved,
            command=args.command, cwd=args.cwd, kind=args.kind, check_id=args.check_id,
            timeout_seconds=args.timeout, pin_evidence=args.pin_evidence, rerun=args.rerun, tests_from=args.tests_from, chosen=args.chosen, cancel=args.cancel, seen=args.open,
            item=args.id, signoff=args.signoff, reopen=args.reopen, verify=args.verify,
            delegated=args.delegated, gate=args.gate, commit=args.commit, trailers=args.trailer,
            since=args.since, changes=args.changes, until=args.until, sender=args.sender, receiver=args.to, notes=(args.done, args.next, args.watch), owners=args.owner, approvals=args.approval,
            **({"settings": args.set, "take": args.take, "decline": args.decline} if args.action in ("limits", "issues") else {}),
            dry=args.dry_run, to_step=args.step, level=args.level,
        )
        if args.open and "page" in result:
            webbrowser.open((INFO_PATH.resolve().parent.parent.parent / result["page"]).as_uri())
    except (OSError, ValueError) as error:
        result = failed(error)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
