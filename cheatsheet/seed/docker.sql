-- Docker entries: container basics plus networking troubleshooting.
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
),
(
  'docker', 'networking',
  'docker ps --format ''table {{.Names}}\t{{.Ports}}''',
  'Show each container with the ports it publishes to the host',
  'You want to know which container owns a port, or what Juice Shop or Splunk exposes',
  '--format  Go template for the output; table {{.Names}}\t{{.Ports}} prints just name and ports',
  'A port like 8000/tcp with no "->" is inside the container only and not reachable from the host',
  1,
  'docker ps --help (local)'
),
(
  'docker', 'networking',
  'docker port <container>',
  'List the host-to-container port mappings for one container',
  'A service does not answer on the port you expected and you need the exact host port it is mapped to',
  '[PRIVATE_PORT[/PROTO]]  show only one mapping, e.g. docker port juice-shop 3000',
  'Shows nothing for ports that are exposed but not published with -p',
  1,
  'docker port --help (local)'
),
(
  'docker', 'networking',
  'docker network ls',
  'List Docker networks and their drivers',
  'You need the name of a network before you inspect it or attach a container to it',
  NULL,
  'The default bridge network has no name-based DNS. Containers on it must use IP addresses to reach each other.',
  1,
  'docker network ls --help (local)'
),
(
  'docker', 'networking',
  'docker network inspect <network>',
  'Show a network''s subnet, gateway, and the containers attached to it',
  'Two containers cannot reach each other and you need to confirm they share a network',
  NULL,
  NULL,
  2,
  'docker network inspect --help (local)'
),
(
  'docker', 'networking',
  'docker inspect -f ''{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}'' <container>',
  'Print the IP address of a container on each network it is attached to',
  'You need the container''s internal IP to test it directly from the host or another container',
  '-f  Go template applied to the container''s full JSON',
  'The IP is internal to Docker and changes when the container is recreated. Do not hard-code it.',
  2,
  'docker inspect --help (local)'
),
(
  'docker', 'networking',
  'docker exec <container> getent hosts <name>',
  'Check whether a container can resolve a name, such as another container or a host',
  'Service A cannot reach service B by name and you need to know if DNS is the problem',
  NULL,
  'Fails with "executable file not found" if the image has no getent or shell. Juice Shop is one of those, so test from another container on the same network instead. Name lookup only works on user-defined networks, not the default bridge.',
  2,
  'docker exec --help (local); getent is a libc tool, not checked in this image'
),
(
  'docker', 'networking',
  'docker exec <container> curl -sI http://<host>:<port>',
  'Test whether a container can reach a host or port, printing only the response headers',
  'Connections work from the host but fail from inside a container, or the reverse',
  '-s  silent, no progress bar
-I  fetch headers only',
  'Fails with "executable file not found" if the image has no curl or shell, which includes Juice Shop. Use docker run --rm --network <network> nicolaka/netshoot instead.',
  2,
  'docker exec --help (local); curl -I flags from curl --help'
),
(
  'docker', 'networking',
  'sudo nft list ruleset | grep -i docker',
  'Show the nftables NAT and forwarding rules Docker added on the host',
  'A published port is open in Docker but still refuses connections from another machine',
  NULL,
  'Needs sudo. Ports published with -p can bypass firewalld rules, so the firewall may look correct while the port is still reachable.',
  3,
  'not run locally (needs sudo); Fedora uses nftables for Docker NAT'
),
(
  'docker', 'networking',
  'docker run --rm --network <network> nicolaka/netshoot',
  'Start a network debugging container attached to a given network, removed on exit',
  'You need dig, curl, and tcpdump from inside a specific Docker network without installing them in your service',
  '--network  attach the debug container to the network you are troubleshooting
--rm  delete it on exit',
  'Pulls the nicolaka/netshoot image the first time, so it needs internet access.',
  3,
  'docker run --help (local); https://github.com/nicolaka/netshoot'
);

-- Section order and headings for the docker list.
INSERT INTO sections (tool, category, position, title) VALUES
  ('docker', 'containers', 1, 'Containers'),
  ('docker', 'logs',       2, 'Logs'),
  ('docker', 'networking', 3, 'Networking');
