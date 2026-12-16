# Patterns: by problem

Look up the problem, not the name. Read the plain option first: it is right more often than not. How to decide: [architecture.md](./architecture.md).

## The whole system

| Problem | Plain option | Pattern | Gives | Costs | Not when |
|---|---|---|---|---|---|
| Code of one program grows over many areas | A few modules with clear owners | **Modular monolith with layers** | One build, one process, clear directions | Discipline at the borders | A script or one screen |
| The core must run without screen, network or device, or these change | Pass what it needs as a parameter | **Ports and adapters** | Core is tested alone, outside parts are replaceable | An interface and a mapping at each edge | One outside part that never changes |
| Others add functions without changing the core | A list in the code | **Plugins, module registry** | Extension without edits | Life cycle, versions, error isolation, harder debugging | All extensions are yours and built together |
| Data passes through fixed steps | Functions called in a row | **Pipeline** | Steps are tested and replaced alone | Formats between steps, errors half way | Steps need each other's state |
| Parts must be deployed, scaled or fail apart | One process with modules | **Services** | Independent release and load | Network errors, versions, operation, data in several places | One person or team, one machine |
| Parts must not wait for or know each other | Call it | **Events, message queue** | Loose coupling, takes up peaks | Order, doubles, loss, hard to follow | The caller needs the result |
| Reading and writing have very different needs | One model | **Separate read model (CQRS)** | Fast reads | Two models, data that lags | Ordinary forms and lists |
| Every change must be traceable or replayable | A table with the changes | **Event sourcing** | Full history, replay | Versions of events, rebuilds, size | Only the latest state matters |

## Inside the code

| Problem | Plain option | Pattern | Gives | Costs | Not when |
|---|---|---|---|---|---|
| Several ways to do one thing, chosen at run time | `if` or `match` | **Strategy** (often just a function) | New ways without edits | Indirection | Two fixed cases |
| Behavior depends on a state with rules for changes | A field and a few checks | **State machine** | No forbidden states, can be drawn | More code at the start | Two states |
| Undo, replay, record, or the same action from several places | Call the function | **Command** | Undo, history, scripts, tests | An object for each action, the way back must be right | No undo and one caller |
| Several parts react to a change | Call them | **Observer, signals** | Sender knows nobody | Order and life time, endless loops | One receiver |
| Making an object has many options or steps | Constructor with defaults | **Builder, factory** | Valid objects, one place | Extra types | Few fields |
| A foreign interface does not fit, or may be replaced | Use it directly | **Adapter** | The foreign part stays at one place | A mapping to maintain | Used in one place |
| A subsystem is hard to use | Better names | **Facade** | One simple entrance | Grows into a catch-all | It only passes calls on |
| Storage must be replaceable or left out in tests | Queries in one module | **Repository** | Logic without a database | Hides what the database does well | Plain reading and writing with an ORM |
| Parts need others that tests replace | Pass them in the constructor | **Dependency injection container** | Wiring in one place | Errors only at run time, magic | Passing by hand is readable |
| The same extra around many calls (log, rights, time) | A helper function | **Middleware, decorator** | Once for all | Order matters, hidden behavior | Two or three places |
| Exactly one of something | Make it at the start and pass it on | **Singleton** | Reachable everywhere | Hidden state, tests influence each other | Nearly always |

## Engines, simulations, much data

| Problem | Plain option | Pattern | Gives | Costs | Not when |
|---|---|---|---|---|---|
| Many things with mixed abilities, updated each frame | A list of structs | **Entity component system** | Free combination, fast loops | Other way of thinking, links between things | Few kinds or few things |
| Loops over very many items are too slow (measured) | Array of structs | **Data in columns (structure of arrays)** | Uses the cache, vector code | Harder to read and change | Not measured, or few items |
| Many short-lived objects cost time (measured) | Make and free | **Object pool** | No allocation in the loop | Old state left over, size | The allocator is fast enough |
| Things point at others that can vanish | Index or reference | **Handles with a generation** | Old references are noticed | A lookup | The owner outlives all |
| Physics or logic depends on the frame rate | Time of the frame | **Fixed time step** | Same result everywhere | Catching up, interpolation | Only drawing |
| One writes while others read the same state | Do it one after the other | **Double buffer, snapshot** | No half-finished state | Memory, one step late | One thread |
| Who is near whom, among many | Compare all | **Spatial index** (grid, tree) | Few comparisons | Keeping it current | Some hundred things |
| Work takes longer than a frame or a request | Do it at once | **Job queue, worker pool** | Nothing blocks | Cancel, errors, order, limits | It is short |
| The same costly result again and again (measured) | Compute it | **Cache** | Speed | When is it wrong? Memory | Nobody can say when it expires |

## Screens

| Problem | Plain option | Pattern | Gives | Costs | Not when |
|---|---|---|---|---|---|
| Several views show the same state | Pass it down | **One-way data, one store** | One truth, can be followed | Paths for small changes | Local state of one part |
| Logic of a screen cannot be tested | Functions beside the view | **View model** | Tests without a screen | A layer more | The screen has no logic |
| A list with thousands of rows | Draw all | **Virtual list** | Constant cost | Height, search, keyboard | Some hundred rows |

## What must not be lost

| Problem | Plain option | Pattern | Gives | Costs | Not when |
|---|---|---|---|---|---|
| A crash while saving | Write the file | **Write beside it, then rename** | Old or new, never half | Little | Never skip it for user data |
| Saved files must open in later versions | Overwrite | **Version number and migrations** | Old data stays usable | A test for each version | Data that can be rebuilt |
| A call to another system may fail or come twice | Report the error | **Retry with waiting, idempotency key** | Survives short failures | Doubles without a key, longer waits | Errors that stay errors |
| Another system is down for long | Report the error | **Circuit breaker** | Fails fast | State, limits to set | Few calls |
| Save here and tell others, both or neither | Do both | **Outbox** | No lost message | A table and a sender | Loss is acceptable |
| Replace something that many use | All at once | **Step by step behind one interface** | Always runs | Two ways for a while. End with a task that removes the old one | Few callers |

## Signs of a pattern for its own sake

- An interface with one implementation, and no second one in the roadmap.
- A class that only passes calls on, or names such as `Manager`, `Helper` and `AbstractFactory` without a clear job.
- Options that nobody sets. Events with one sender and one receiver. Layers that a change always touches together.
- The reason is “clean”, “flexible” or “best practice” and names no case.

Take it out, or do not build it.
