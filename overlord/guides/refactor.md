# Refactor

1. Identify the target, callers, public contracts, and behavior to preserve. Establish existing checks or a focused characterization check.
2. For performance work, measure a representative workload and use profiling evidence to choose the smallest change. Keep the before and after measurement conditions comparable.
3. Return the proposed change, effects on existing callers, and checks or measurements that establish success.

Make it smaller, not more general: look up [patterns.md](./patterns.md) only for a problem that you can show. To replace something that others use, go step by step behind one interface, and end with a task that removes the old way.
