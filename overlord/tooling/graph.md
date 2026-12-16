# Project Architecture

How the system is built. Read this first, then the page of the component you need, then the files it names.

## Contents

- [Data flow](#data-flow)
- [Layers](#layers)
- [Planned and other parts](#planned-and-other-parts)
- Components, written by `work.py map` when the workspace root has a `Cargo.toml`

## Data flow

Replace the starter node as architecture becomes known. Show what moves through the system: entry points, data stores, external systems, and what passes between them. Label each arrow with the data. Keep it under 15 boxes; leave out plain code dependencies, which are in the component map.

```mermaid
flowchart LR
    pending["Project architecture pending"]
```

## Layers

Group the components so the overview can be read from top to bottom: what the user sees first, shared basics last. Use the exact component names. Mark approved designs without code as planned.

<!-- Example:
- **Tools**: editor, exporter (planned)
- **World**: simulation, economy
-->

## Planned and other parts

Planned components, scripts, samples and external systems. In a project without generated maps, list every component here. Use paths relative to the workspace root.

| Part | Responsibility | Workspace path | Status |
| --- | --- | --- | --- |

<!-- overlord:map -->
<!-- /overlord:map -->
