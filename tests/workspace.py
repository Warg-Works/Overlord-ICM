"""Shared test helper: a throwaway copy of the overlord/ tree."""
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import intake  # noqa: E402


def make_workspace(tmp):
    """Copy the repo's overlord/ into tmp/overlord; return tmp/overlord/tooling/info.md."""
    src = Path(__file__).resolve().parents[1] / "overlord"
    shutil.copytree(src, Path(tmp) / "overlord", ignore=shutil.ignore_patterns("__pycache__"))
    return Path(tmp) / "overlord" / "tooling" / "info.md"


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
