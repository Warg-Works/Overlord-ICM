#!/usr/bin/env python3
"""Overlord's rules for file changes, enforced by the harness and not only asked of the agent.

    guard.py <harness> [file ...]   prints {"refused": "<why>"} or {} (the OpenCode plugin)
    guard.py <harness> --hook       reads a Claude Code PreToolUse event on stdin; exits 2 with the reason when refused
"""
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the project
sys.path.insert(0, str(Path(__file__).resolve().parent))
import work  # noqa: E402

CLAUDE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    harness, files = argv[0], [name for name in argv[1:] if name != "--hook"]
    hook = "--hook" in argv[1:]
    if hook:
        try:
            event = json.load(sys.stdin)
        except ValueError:
            return 0
        if event.get("tool_name") not in CLAUDE_TOOLS:
            return 0
        given = event.get("tool_input") or {}
        files = [name for name in (given.get("file_path"), given.get("notebook_path")) if name]
    try:
        reason = work.guard(work.INFO_PATH, harness, files)
    except Exception:  # noqa: BLE001 - a broken record never blocks the user's own work
        reason = ""
    if hook:
        if reason:
            print(f"Overlord: {reason}", file=sys.stderr)
            return 2
        return 0
    print(json.dumps({"refused": reason} if reason else {}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
