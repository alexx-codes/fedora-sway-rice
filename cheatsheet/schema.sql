-- Cheatsheet schema. Applied first by scripts/build-cheatsheet-db.sh.
-- The DB is rebuilt from scratch from these plain-text files, so the
-- seed/*.sql files in git are the source of truth, not the .db file.

CREATE TABLE entries (
  id          INTEGER PRIMARY KEY,
  tool        TEXT NOT NULL CHECK (tool <> '' AND tool NOT GLOB '*[^a-z0-9_-]*'),  -- 'docker', 'splunk', ...
  category    TEXT,                                       -- e.g. 'logs', 'networking'
  command     TEXT NOT NULL,                              -- exact syntax, <placeholders> in angle brackets
  summary     TEXT NOT NULL,                              -- one line, what it does
  when_to_use TEXT NOT NULL,                              -- one concrete situation
  flags       TEXT,                                       -- only when flags are non-obvious
  gotcha      TEXT,                                       -- only when a real trap exists
  priority    INTEGER NOT NULL DEFAULT 2 CHECK (priority IN (1, 2, 3)),  -- 1 core, 2 common, 3 reference
  source      TEXT,                                       -- how it was verified
  UNIQUE (tool, command)                                  -- no duplicate commands within a tool
);

CREATE INDEX idx_entries_tool ON entries (tool, priority);

-- Sections: the order and heading text for each category inside a tool.
-- The launcher lists sections by 'position' and prints 'title' as a heading.
-- Categories with no section row still show, just without a heading, at the end.
CREATE TABLE sections (
  tool      TEXT NOT NULL,
  category  TEXT NOT NULL,
  position  INTEGER NOT NULL,
  title     TEXT NOT NULL,
  PRIMARY KEY (tool, category)
);
