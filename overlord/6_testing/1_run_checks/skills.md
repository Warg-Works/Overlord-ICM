# 6.1 Run the applicable checks

## Inputs

[Accepted scope](../../docs/scope-and-acceptance.md), implemented project, and its tests.

## Work

Run the full behavioral suite from the documented directory. Cover accepted user flows and expected failures. Run client builds and browser checks when applicable. Read the exit code and assertions. Verify persisted state directly when scope requires it. An import verifies loading only.

For screenshots or large binary outputs, compare bytes or a bounded pixel metric and report a short failure message. A deep assertion can allocate a full diff of both files on failure.

## Outputs

Command, working directory, result, and covered criteria in [Test Results](../../docs/test-results.md). Follow [6.2](../2_fix_and_retest/skills.md) for failures.
