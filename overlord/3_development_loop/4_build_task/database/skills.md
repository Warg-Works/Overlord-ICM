# 3.4 Build task: stored data

Read with [3.4 Build task](../skills.md), only when the task reads or writes a database.

## Writing

- Pass values as parameters, never as text inside a query. Check a column or sort name that comes from outside against a fixed list.
- Put writes that belong together into one explicit transaction. Send mail, take payments and delete files after the commit, and make them safe to repeat.
- Never read a value, decide, and write it back. Do it in one statement (“take 3 where at least 3 are left”), or give the row a version and update only when it still matches.
- Let the database number new rows, never the highest number plus 1.
- “Count, then insert” lets two callers pass at once. Use a unique constraint, or the strictest isolation level with a retry that is safe.

## Schema

- Put the rules there: keys, not null, unique, check, and what happens to the children when a parent is deleted.
- Money is a fixed-point number, time has a zone, and a name is no key.
- Name the columns of a join. Test it with a row that has no match, and with an empty value where one is allowed.
- Test a migration on a copy with a realistic number of rows and with rows that break the new rule.

## Tests

Two callers at once, the program stopped between two writes, the same request twice. Use a real database, not a stand-in. Test files run beside each other: each process makes a database of its own, named after `OVERLORD_BATCH`, in the one container of the module ([its labels](../../../2_architecture_and_planning/7_set_up_project/skills.md)), or its own container on a free port.

Run all migrations once for each run and give every test a copy of that database: `CREATE DATABASE … TEMPLATE …` in PostgreSQL, a copy of the file in SQLite. Only tests of the migrations themselves begin with an empty one.

The component page of the database lists places that are often wrong under “Worth a look”. Repair them, or mark the line with the comment `overlord: fine`.
