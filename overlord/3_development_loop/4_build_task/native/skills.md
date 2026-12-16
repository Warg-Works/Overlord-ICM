# 3.4 Build task: native projects

Read with [3.4 Build task](../skills.md).

- Test headless first. Drive the module through its public interface without a window, GPU or audio device.
- For Rust, check with `cargo test` or `cargo nextest run`. Put the crate's or workspace's `Cargo.toml` in `files` with the test and source paths. A compile error is a valid red.
- A test that needs a GPU, an audio device or a display says so in its name and reports clearly when the device is missing. A skipped test is not a pass: list it as unverified at [3.6](../../6_validate_module/skills.md).
- Start every source file with one line that says what it does (`//!` in Rust). Describe each main type the same way (`///`). The component pages and the browser view show both, so the next reader can skip the file.
- Compare rendered output with a golden image using a bounded pixel metric and a short failure message.
- Simulation tests fix the seed and the step count and compare state, not timing.
- What only a person can judge (how it looks, sounds or feels) goes under `## Look and listen` in `docs/modules/M<n>.md`: one line each, saying what to run and what to expect.
- Pass a longer `--timeout` for a first build or a benchmark. The maximum is set in [checks.json](../../../_config/checks.json).
