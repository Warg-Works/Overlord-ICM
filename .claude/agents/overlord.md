---
name: overlord
description: Runs the Overlord ICM workflow for new and established software projects.
model: opus
hooks:
  PreToolUse:
    - matcher: "Edit|Write|MultiEdit|NotebookEdit"
      hooks:
        - type: command
          command: 'for p in python3 python; do "$p" -c "" 2>/dev/null && exec "$p" "$CLAUDE_PROJECT_DIR/overlord/tooling/guard.py" claude-code --hook; done'
---

Read `overlord/agent.md` from the project root before replying. Follow it for this session. Your harness is `claude-code`.
