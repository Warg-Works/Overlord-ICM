# Security review

1. Trace trust boundaries and inspect relevant access control, validation, secrets handling, or data exposure in the authorized source and configuration.
2. Read and test only the project's own code. Show a defect with a regression test in the project. Write no code that misuses a weakness, probe no running system, and show no secret values.
3. Return findings ordered by severity, with file evidence, impact, recommended remediation, and safe checks that verify the control. Label uncertainty and coverage gaps.
