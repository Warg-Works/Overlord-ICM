# Tidy up: less code or faster code, same behavior

For the end of a milestone and for the first look at an existing project. One module at a time nobody sees that two of them solve the same problem in two ways. Here you look across all of them.

The danger is yours: whoever looks for improvements always finds some. Finding nothing worth a change is a good result.

## 1. Look, change nothing

Start from the list of places (`lean`, or `python3 overlord/tooling/work.py lean` for the whole project) and the component pages. Look for:

- the same logic in two modules, and two ways of doing one thing;
- code, settings and dependencies that nobody uses any more. “No use found” is only a hint: search templates, settings, macros and strings too, and think of frameworks, other languages and users of a library;
- layers, interfaces and options with one user and no second one in the roadmap;
- components that always change together, or one that does two jobs;
- slow paths that somebody measured, or that a limit in the scope names.

## 2. Choose at most five

Each one must either **remove** code or make something **measurably** faster or smaller. Write for each: the place, what goes, about how many lines it saves or what you will measure, and what could break. “Cleaner” and “more flexible” are no reasons. A change that adds more than it removes needs a measurement. What is bigger than a day of work, or changes an interface that others use, becomes a module of the next milestone: put it into the Backlog of the roadmap.

For an existing project that has few tests, first write a test that holds what the code does today, also where that looks odd.

## 3. Change one at a time

- Run the tests of the place before you begin, as for a repair ([Test runs](../agent.md#test-runs)): only the test files of what you change. They have to pass.
- Make one change. Run them again. Commit it alone, so that it can be undone alone.
- **A test that has to change means the behavior changes.** Undo it and put it into the Backlog. Only names and imports may follow a move.
- For speed and size measure before and after, the same way, at least three times. Not clearly better: undo it.
- A defect that you find on the way is no tidying. Add a `Fix: ...` feature to its module.

## 4. Prove it

The same measurements as before, and a quality check by somebody else of exactly these changes. Where the tester finds a defect, undo the change instead of repairing it, and have the rest checked. Then the whole suite, once.
