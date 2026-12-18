-- Docker entries. Phase 2 pilot: 5 core (priority 1) commands.
-- Each 'source' was checked against `docker <cmd> --help` on this machine
-- (Docker 29.10.2) unless noted otherwise.
-- Quotes inside text are doubled ('') because that is how SQL escapes them.

INSERT INTO entries (tool, category, command, summary, when_to_use, flags, gotcha, priority, source) VALUES
(
  'docker', 'containers',
  'docker ps -a',
  'List all containers, including stopped ones',
  'A container exited and you need its name or ID to look at it',
  '-a  include stopped containers (plain ps shows only running ones)',
  'Without -a, a container that crashed on startup looks like it vanished',
  1,
  'docker ps --help (local)'
),
(
  'docker', 'logs',
  'docker logs -f --tail 100 <container>',
  'Follow a container''s output, starting with the last 100 lines',
  'A container exited or misbehaves and you need to see why',
  '-f  keep streaming new output
--tail N  start from the last N lines
--since 10m  only output from the last 10 minutes',
  NULL,
  1,
  'docker logs --help (local); https://docs.docker.com/reference/cli/docker/container/logs/'
),
(
  'docker', 'containers',
  'docker exec -it <container> sh',
  'Open an interactive shell inside a running container',
  'You need to look around inside a lab container, such as Juice Shop, from the inside',
  '-i  keep stdin open (interactive)
-t  allocate a terminal
-u <user>  run as a specific user
-w <dir>  start in a specific directory',
  'Only works on a running container. Start a stopped one first with docker start <container>. Try bash instead of sh if the image has it.',
  1,
  'docker exec --help (local)'
),
(
  'docker', 'containers',
  'docker run -it --rm <image> sh',
  'Start a throwaway container with a shell, removed when you exit',
  'You want to test a tool or image without leaving a container behind',
  '-it  interactive shell with a terminal
--rm  delete the container when it exits',
  'Without --rm, every run leaves a stopped container behind. Check with docker ps -a.',
  1,
  'docker run --help (local)'
),
(
  'docker', 'containers',
  'docker stop <container>',
  'Gracefully stop a running container without deleting it',
  'You need to free a port or pause a lab container but keep its data',
  '-t <seconds>  wait this long before force-killing (default 10)',
  NULL,
  1,
  'docker stop --help (local)'
);

-- Section order and headings for the docker list.
INSERT INTO sections (tool, category, position, title) VALUES
  ('docker', 'containers', 1, 'Containers'),
  ('docker', 'logs',       2, 'Logs');
