# 2.2 Architecture: native projects

Read with [2.2 Define high-level architecture](../skills.md).

- Use one workspace for the whole project (for Rust, a Cargo workspace). Give a roadmap module its own crate when it has its own interface. Small modules share a crate.
- Pin dependency versions and commit the lock file. Record the toolchain version in section 4 of the specification (without one: in the Design Record).
- Keep the core runnable without a window, GPU or audio device, so most checks run headless.
- Name each planned extension point (a module registry, a command interface, a replaceable default) in section 11 of the specification (without one: in the Design Record). [2.3](../../3_modules_and_interfaces/skills.md) copies the names to the project exceptions.
- Do not decide an open choice between libraries or designs here. Give it an evaluation task in the module that first needs it.
