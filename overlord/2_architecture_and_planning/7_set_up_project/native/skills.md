# 2.7 Set up: native projects

Read with [2.7 Set up the project](../skills.md).

- Create the workspace manifest, the first crate, a pinned toolchain file and run instructions.
- The startup check runs the real entry point without a window and exits by itself. For Rust, use `cargo run -- <headless flag>` or a `cargo test` smoke test, with `Cargo.toml` in `files`. For C++, add a `CMakePresets.json` with a workflow that configures, builds and tests.
- Record the time of a cold build in the run instructions.
