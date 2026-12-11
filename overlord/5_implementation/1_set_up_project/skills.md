# 5.1 Set up the project

## Inputs

[Confirmed plan](../../docs/design-record.md) and [accepted scope](../../docs/scope-and-acceptance.md).

## Work

With local Ollama, call `overlord_setup` to write the entry point, dependency manifest, startup test and run instructions. Otherwise create those files using the approved design. Run a bounded startup check through that entry point with configured dependencies. A passing setup check is enough to start 5.2.

## Outputs

Runnable entry point, run instructions, and startup evidence in [Test Results](../../docs/test-results.md). A passing `kind:"startup"` check records setup and moves to [5.2](../2_build_in_pieces/skills.md).
