# 3.4 Build task: native projects

Read with [3.4 Build task](../skills.md).

- Test headless first. Drive the module through its public interface without a window, GPU or audio device.
- For Rust, check with `cargo test` or `cargo nextest run`. Put the crate's or workspace's `Cargo.toml` in `files` with the test and source paths. A compile error is a valid red.
- For C and C++, check with `cmake --workflow --preset <name>` and `CMakePresets.json` in `files`, where the preset configures, builds and tests, or with `make test` and the `Makefile`. Plain `ctest` is refused, since it passes on an old build. For Java use `mvn test` or `gradle test` with `pom.xml` or `build.gradle`, for Go `go test ./...` with `go.mod`.
- A test that needs a GPU, an audio device or a display says so in its name and reports clearly when the device is missing. A skipped test is not a pass: list it as unverified at [3.6](../../6_validate_module/skills.md).
- Compare rendered output with a golden image using a bounded pixel metric and a short failure message.
- Simulation tests fix the seed and the step count and compare state, not timing.
- What only a person can judge (how it looks, sounds or feels) goes under `## Look and listen` in `docs/modules/M<n>.md`: one line each, saying what to run and what to expect.
- A first build or a benchmark needs no `--timeout`. For one that writes nothing for more than 30 minutes, raise `stop_after_silent_minutes` in [checks.json](../../../_config/checks.json).
