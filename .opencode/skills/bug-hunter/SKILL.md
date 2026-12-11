---
name: bug-hunter
description: "Diagnose ordinary software failures and identify a regression check."
opencode/autoinvoke: false
---
# Bug Hunter

1. Capture expected and actual behavior, relevant inputs, and environment. Reproduce ordinary failures using a safe local case.
2. Trace the failing path and vary one factor at a time. Identify the cause supported by evidence or state what remains uncertain.
3. Return the failure, evidence, smallest proposed fix, and regression check.

If the behavior suggests a vulnerability, hand off to defensive source review.
