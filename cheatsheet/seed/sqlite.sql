-- sqlite3 CLI entries: the commands used to inspect and rebuild the cheatsheet DB.
-- Each 'source' was checked against `sqlite3 -help` and `.help` on this machine
-- (SQLite 3.51.2) unless noted otherwise.
-- Quotes inside text are doubled ('') because that is how SQL escapes them.

INSERT INTO entries (tool, category, command, summary, when_to_use, flags, gotcha, priority, source) VALUES
(
  'sqlite', 'inspect',
  'sqlite3 -readonly -header -column <db> ''SELECT * FROM <table> LIMIT 10;''',
  'Read rows from a table as an aligned, labelled table without changing the file',
  'You want to see what is actually stored in a table, such as the cheatsheet entries',
  '-readonly  refuse any write, so a typo cannot change the database
-header  print column names
-column  align columns so they are readable',
  NULL,
  1,
  'sqlite3 -help (local)'
),
(
  'sqlite', 'inspect',
  'sqlite3 <db> ''.tables''',
  'List the tables in a database',
  'You open an unfamiliar .db file and need to know what it contains',
  NULL,
  'Dot commands like .tables are for the sqlite3 shell and do not work as SQL inside another program.',
  1,
  'sqlite3 .help (local)'
),
(
  'sqlite', 'inspect',
  'sqlite3 <db> ''.schema <table>''',
  'Show the CREATE statement for a table, including its columns and constraints',
  'A query fails on a column name and you need the exact column names and types',
  NULL,
  NULL,
  1,
  'sqlite3 .help (local)'
),
(
  'sqlite', 'inspect',
  'sqlite3 <db> ''PRAGMA table_info(<table>);''',
  'List each column of a table with its type and whether it is required',
  'You need the column list as rows, for example to write an INSERT or check a NOT NULL rule',
  NULL,
  'The table name goes inside the parentheses with no quotes around it.',
  2,
  'sqlite3 .help (local); https://www.sqlite.org/pragma.html#pragma_table_info'
),
(
  'sqlite', 'maintenance',
  'sqlite3 <db> ''PRAGMA integrity_check;''',
  'Check the database file for corruption',
  'A query fails with a "malformed" error, or after a crash or power loss while writing',
  NULL,
  'Prints "ok" when the file is sound. Any other output lists the problems found.',
  1,
  'sqlite3 .help (local); https://www.sqlite.org/pragma.html#pragma_integrity_check'
),
(
  'sqlite', 'maintenance',
  'sqlite3 <db> .dump > backup.sql',
  'Export the whole database as plain SQL text, which can be restored or diffed',
  'You want a readable copy of a database before changing it, or to compare two versions in git',
  NULL,
  'The output is SQL text, not a copy of the binary file. Restore it into a new file with sqlite3 new.db < backup.sql.',
  2,
  'sqlite3 .help (local)'
),
(
  'sqlite', 'maintenance',
  'sqlite3 -bail <db> < <seed.sql>',
  'Run a SQL file against a database and stop at the first error',
  'You rebuild a database from seed files, as scripts/build-cheatsheet-db.sh does',
  '-bail  stop at the first error instead of carrying on with a half-built database',
  'Without -bail, a broken statement is skipped and the rest still runs, leaving a database that looks built but is missing rows.',
  1,
  'sqlite3 -help (local); used by scripts/build-cheatsheet-db.sh'
);

-- Section order and headings for the sqlite list.
INSERT INTO sections (tool, category, position, title) VALUES
  ('sqlite', 'inspect',     1, 'Inspect'),
  ('sqlite', 'maintenance', 2, 'Maintenance');
