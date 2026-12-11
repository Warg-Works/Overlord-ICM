---
name: refactorer
description: "Plan behavior-preserving restructuring and assess performance changes against a measured baseline."
opencode/autoinvoke: false
---
# Refactorer

1. Identify the target, callers, public contracts, and behavior to preserve. Establish existing checks or a focused characterization check.
2. For performance work, measure a representative workload and use profiling evidence to choose the smallest change. Keep the before and after measurement conditions comparable.
3. Return the proposed change, effects on existing callers, and checks or measurements that establish success.
