"""Shared test helper: a throwaway copy of the overlord/ tree."""
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import intake  # noqa: E402
import spec  # noqa: E402
import work  # noqa: E402

os.environ["OVERLORD_NOTIFICATIONS"] = "off"  # tests finish many modules


def make_workspace(tmp, specification=False):
    """Copy the repo's overlord/ into tmp/overlord; return tmp/overlord/tooling/info.md. Without `specification` like a project from before v0.10."""
    src = Path(__file__).resolve().parents[1] / "overlord"
    shutil.copytree(src, Path(tmp) / "overlord", ignore=shutil.ignore_patterns("__pycache__"))
    info = Path(tmp) / "overlord" / "tooling" / "info.md"
    table = Path(tmp) / "overlord" / "_config" / "assignments.md"  # the older tests expect the user to approve every module
    table.write_text(table.read_text(encoding="utf-8").replace("| `3.7` | 3.7 Finished module | any | | risky |", "| `3.7` | 3.7 Finished module | any | | user |"), encoding="utf-8")
    if not specification:
        info.write_text(info.read_text(encoding="utf-8").replace(spec.REQUIRED, ""), encoding="utf-8")
    return info


def inspect(info, module="M1"):
    """Record a bug hunt and a review without findings, which a signoff needs."""
    work.work("hunt", path=info, item=module, outcome="passed", markdown="No bugs found.")
    work.work("document", path=info, item=module, outcome="skipped", markdown="Nothing to say.")
    return work.work("review", path=info, item=module, outcome="passed", markdown="No defects found.")


def set_cursor(info, step, step_file, next_action, status="Active", session="New Project"):
    text = Path(info).read_text(encoding="utf-8")
    text = intake._edit_section(text, "## Resume Cursor", intake._field_changes({
        "Session type": session,
        "Current step and substep": step,
        "Step file": step_file,
        "Status": status,
        "Next action": next_action,
    }))
    Path(info).write_text(text, encoding="utf-8")
