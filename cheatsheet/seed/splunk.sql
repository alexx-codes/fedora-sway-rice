-- Splunk SPL entries. Every 'source' is an official Splunk docs page that was
-- read during this work. Where I only saw a search-result summary, not the full
-- page, the source says so. Quotes inside text are doubled ('') for SQL.

INSERT INTO entries (tool, category, command, summary, when_to_use, flags, gotcha, priority, source) VALUES
(
  'splunk', 'search',
  'index=<index> earliest=-24h',
  'Search one index for events from the last 24 hours',
  'Check whether a log source is sending data at all',
  'earliest=-24h  start 24 hours ago
latest=now  end at the current time (the default)',
  'Searching with no time range can scan far more data than you need, so set earliest every time.',
  1,
  'https://docs.splunk.com/Documentation/Splunk/latest/Search/Specifytimemodifiersinyoursearch'
),
(
  'splunk', 'aggregate',
  'index=<index> | stats count by <field>',
  'Count events for each distinct value of a field',
  'Find which host, user or source sends the most events',
  NULL,
  'The BY clause takes plain field names only. Wildcards are not allowed there.',
  1,
  'https://docs.splunk.com/Documentation/SCS/current/SearchReference/StatsCommandOverview (search-result summary)'
),
(
  'splunk', 'transform',
  '... | eval <newfield>=<expression>',
  'Create a new field, or overwrite one, from an expression',
  'Convert bytes to megabytes before you group or chart them',
  NULL,
  'eval overwrites the field if the name already exists.',
  1,
  'https://docs.splunk.com/Documentation/Splunk/latest/SearchReference/Eval (search-result summary)'
),
(
  'splunk', 'filter',
  '... | where <field>=<value>',
  'Keep only results where a true or false expression holds',
  'Narrow a finished search to one status code or a numeric range',
  'Comparison operators: =  !=  <  <=  >  >=',
  'Quote text values, like where user="alice". Without quotes, alice is read as a field name.',
  1,
  'https://docs.splunk.com/Documentation/Splunk/9.0.2/SearchReference/Where (search-result summary)'
),
(
  'splunk', 'output',
  '... | table <field1> <field2>',
  'Show only the chosen fields as columns, in the order you list them',
  'Clean up a search so you read only the fields that matter',
  NULL,
  'table cannot rename fields. Rename with eval earlier in the pipeline instead.',
  1,
  'https://docs.splunk.com/Documentation/Splunk/latest/SearchReference/Table (search-result summary)'
),
(
  'splunk', 'filter',
  '... | dedup <field>',
  'Keep only the first event for each value of a field',
  'Show one event per host or per user instead of thousands of repeats',
  NULL,
  NULL,
  2,
  'https://docs.splunk.com/Documentation/Splunk/8.2.12/SearchReference/Dedup (search-result summary)'
),
(
  'splunk', 'output',
  '... | sort <field>',
  'Order results by a field',
  'Put the largest or most recent items where you will see them first',
  NULL,
  NULL,
  2,
  'https://docs.splunk.com/Documentation/Splunk/8.2.12/SearchReference/sort (search-result summary)'
),
(
  'splunk', 'output',
  '... | head 10',
  'Keep only the first 10 results',
  'Spot-check a noisy search without reading every row',
  NULL,
  'head stops early, so it hides later events. Use it to look, not to count.',
  2,
  'https://docs.splunk.com/Documentation/SplunkCloud/latest/SearchReference/Head (search-result summary)'
),
(
  'splunk', 'output',
  '... | tail 10',
  'Keep only the last 10 results',
  'See the end of a result set, such as the most recent events after a sort',
  NULL,
  NULL,
  3,
  'https://docs.splunk.com/Documentation/Splunk/latest/SearchReference/Commandsbycategory (search-result summary)'
);

-- Section order and headings for the splunk list: the order you build a search in.
INSERT INTO sections (tool, category, position, title) VALUES
  ('splunk', 'search',    1, 'Search'),
  ('splunk', 'filter',    2, 'Filter'),
  ('splunk', 'transform', 3, 'Transform'),
  ('splunk', 'aggregate', 4, 'Aggregate'),
  ('splunk', 'output',    5, 'Output');

-- Second batch: rex, timechart, top, lookup, fields, spath. Sources are the
-- official Splunk SearchReference pages, read as search-result summaries.
INSERT INTO entries (tool, category, command, summary, when_to_use, flags, gotcha, priority, source) VALUES
(
  'splunk', 'transform',
  '... | rex field=<field> "(?<name>[0-9]+)"',
  'Pull values out of a field with a regex into new named fields',
  'A log line holds a status code or username that Splunk did not parse into a field',
  'field=<field>  search this field instead of the whole event
(?<name>...)  a named capture group becomes a field called name',
  'The regex runs on every event, so a broad pattern is slow on a large search.',
  2,
  'https://docs.splunk.com/Documentation/Splunk/latest/SearchReference/Rex (search-result summary)'
),
(
  'splunk', 'aggregate',
  '... | timechart span=1h count() by <field>',
  'Count events in time buckets, split by a field, for a chart over time',
  'Find when a spike happened, such as failed logins per hour',
  'span=1h  one bucket per hour (use span=1d for day boundaries)',
  'Use span=1d for days. span=24h and span=1440m are not day boundaries.',
  2,
  'https://docs.splunk.com/Documentation/SCS/current/SearchReference/TimechartCommandOverview (search-result summary)'
),
(
  'splunk', 'aggregate',
  '... | top limit=10 <field>',
  'Show the most common values of a field, with counts and percentages',
  'Find the busiest source IPs or the most-hit URLs in a web or firewall log',
  'limit=10  how many values to show (0 shows all)
showperc=f  hide the percent column
by <field>  top values within each group',
  'limit=0 returns every value, which can be a very long list on a field with many unique values.',
  1,
  'https://docs.splunk.com/Documentation/Splunk/latest/SearchReference/Top (search-result summary)'
),
(
  'splunk', 'transform',
  '... | lookup <lookup-name> <lookup-field> AS <event-field> OUTPUT <dest-field>',
  'Add columns from a lookup table by matching one field',
  'Add an owner or department to each event from a CSV lookup of assets or users',
  'OUTPUT  replace the value if the field already exists
OUTPUTNEW  fill only the values that are missing',
  'OUTPUT overwrites an existing field. Use OUTPUTNEW when the field is already there.',
  2,
  'https://docs.splunk.com/Documentation/Splunk/latest/SearchReference/Lookup (search-result summary)'
),
(
  'splunk', 'output',
  '... | fields + <field1>,<field2>',
  'Keep only the listed fields, or remove them with a minus sign',
  'Trim a wide event down to the few fields you need before a table or export',
  '+  keep only these fields
-  remove these fields (for example - _* removes internal fields)',
  'Separate field names with commas, not spaces.',
  2,
  'https://docs.splunk.com/Documentation/Splunk/latest/SearchReference/Fields (search-result summary)'
),
(
  'splunk', 'transform',
  '... | spath input=<field> path=<key.subkey>',
  'Pull one value out of a JSON or XML field by its path',
  'A log stores JSON in one field and you need a single key, such as user name',
  'input=<field>  the field to read (defaults to _raw)
path=<a.b.c>  dot-separated keys
{}  every element of an array',
  'With no path, spath reads only the first 5,000 characters of the input by default.',
  2,
  'https://docs.splunk.com/Documentation/Splunk/latest/SearchReference/Spath (search-result summary)'
);
