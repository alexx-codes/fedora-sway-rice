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
