# Project Architecture

How the system is built. Read this first, then the page of the component you need, then the files it names.

## Contents

- [Data flow](#data-flow)
- [Layers](#layers)
- [Allowed exceptions](#allowed-exceptions)
- [Planned and other parts](#planned-and-other-parts)
- Components, written by `work.py map` from the code

## Data flow

What moves through the system.

<!-- Replace the starter node as architecture becomes known. Show entry points, data stores, external systems, and what passes between them. Label each arrow with the data. Keep it under 15 boxes; leave out plain code dependencies, which are in the component map. -->

```mermaid
flowchart LR
    pending["Project architecture pending"]
```

## Layers

From what the user sees down to the shared basics. A component uses only its own layer and the ones below.

<!-- Group the components in this order, with their exact names. Mark approved designs without code as planned. -->

<!-- Example:
- **Tools**: editor, exporter (planned)
- **World**: simulation, economy
-->

## Allowed exceptions

Uses that go against the layers or close a circle, and that the user accepted. The gate refuses a module for any other.

<!-- - storage → ui: the progress bar, until M12 -->

## Planned and other parts

What the component map does not show.

<!-- Planned components, scripts, samples and external systems. In a project without generated maps, list every component here. Use paths relative to the workspace root. -->

| Part | Responsibility | Workspace path | Status |
| --- | --- | --- | --- |

<!-- overlord:map -->
<!-- /overlord:map -->
