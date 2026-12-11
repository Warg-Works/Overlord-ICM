---
name: security-review
description: "Review project code and configuration for defensive security findings and recommend remediation."
opencode/autoinvoke: false
---
# Security Review

1. Trace trust boundaries and inspect relevant access control, validation, secrets handling, or data exposure in the authorized source and configuration.
2. Use read-only defensive analysis. Avoid exploit development, vulnerability reproduction, live probes, and disclosure of secret values.
3. Return findings ordered by severity, with file evidence, impact, recommended remediation, and safe checks that verify the control. Label uncertainty and coverage gaps.
