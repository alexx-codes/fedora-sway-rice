-- nmap entries: common network scans for lab and authorized testing.
-- Each 'source' was checked against `nmap --help` and `man nmap` (Nmap 7.92) on this machine,
-- and NSE scripts were checked against /usr/share/nmap/scripts unless noted.
-- Only scan hosts you own or have written permission to test.
-- Quotes inside text are doubled ('') because that is how SQL escapes them.

INSERT INTO entries (tool, category, command, summary, when_to_use, flags, gotcha, priority, source) VALUES
(
  'nmap', 'discovery',
  'nmap -sn <subnet>',
  'Find which hosts are up on a network without scanning their ports',
  'You joined a lab or office network and need the list of live machines before scanning any of them',
  '-sn  ping scan only, no port scan',
  'Hosts that block ping do not show up. Use -Pn on a known host to scan it anyway.',
  1,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'discovery',
  'nmap -sL <subnet>',
  'List the targets nmap would scan, without sending any probes',
  'You want to check that a subnet or range expands to the addresses you expect before a real scan',
  '-sL  list scan: prints each target and its reverse DNS name, sends nothing to the hosts',
  NULL,
  3,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'discovery',
  'nmap -Pn <target>',
  'Scan a host even if it does not answer ping',
  'A Windows box is blocking ping and nmap reports it as down, but its services are reachable',
  '-Pn  skip host discovery and treat the host as up',
  'Every port is probed, so this takes longer on a network with many dead addresses.',
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'discovery',
  'nmap --iflist',
  'Show this machine''s network interfaces and routes as nmap sees them',
  'Scan results look wrong and you need to confirm which interface and route nmap is using',
  '--iflist  print host interfaces and routes, then exit',
  NULL,
  2,
  'nmap --help (local)'
),
(
  'nmap', 'ports',
  'nmap <target>',
  'Scan the 1000 most common TCP ports on one host',
  'You first look at a lab box or Juice Shop to see which services are listening',
  NULL,
  'Only the 1000 most common ports are checked by default, not all 65535. Use -p- for all of them.',
  1,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'ports',
  'nmap -p <ports> <target>',
  'Scan only the ports you name, as a list or a range',
  'You know the service port, for example 8000 for Juice Shop, and want a fast answer for just that port',
  '-p 22,80,443  a list
-p 8000-8100  a range
-p U:53,T:80  U for UDP, T for TCP',
  NULL,
  1,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'ports',
  'nmap -p- <target>',
  'Scan all 65535 TCP ports on one host',
  'A service runs on a non-standard port and the default scan did not find it',
  '-p-  every TCP port, 1 to 65535',
  'Slow. Add --min-rate 1000 on a fast lab network to speed it up, and expect much more traffic.',
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'ports',
  'nmap --top-ports <number> <target>',
  'Scan the N most common ports, for example the top 100',
  'You want a quick check that covers more than the default but is faster than a full scan',
  '--top-ports 100  the 100 ports most often seen open',
  NULL,
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'ports',
  'nmap -F <target>',
  'Fast scan of the 100 most common ports',
  'You need a result in seconds on a slow or busy network',
  '-F  fast mode, scans fewer ports than the default',
  NULL,
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'ports',
  'nmap -sT <target>',
  'TCP connect scan: completes the normal handshake, needs no root',
  'You are not running as root and still need to see open TCP ports',
  '-sT  connect scan, uses the OS connect() call for each port',
  'Each connection is complete, so it is logged by the target more than a SYN scan.',
  1,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'ports',
  'sudo nmap -sS <target>',
  'TCP SYN scan: half-open scan, the default when run as root',
  'You want a quicker, quieter TCP scan of a lab host and have sudo',
  '-sS  send SYN and read the reply, without completing the handshake',
  'Needs root. Without sudo, nmap falls back to a connect scan (-sT).',
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'ports',
  'sudo nmap -sU --top-ports 20 <target>',
  'UDP scan of the 20 most common UDP ports',
  'DNS, SNMP or DHCP may run on UDP and never appear in a TCP scan',
  '-sU  UDP scan
--top-ports 20  limit to the 20 most common UDP ports',
  'UDP is slow. open|filtered means no reply came back, not that the port is proven open.',
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'services',
  'nmap -sV <target>',
  'Detect the service and version behind each open port',
  'You see port 80 open and need to know whether it is Apache, nginx or something else',
  '-sV  send probes to identify the service and version',
  'Version detection sends extra probes, so it is noisier than a plain port scan.',
  1,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'services',
  'sudo nmap -O <target>',
  'Guess the target operating system from its TCP/IP behaviour',
  'You need to know whether a host is Linux or Windows during a lab exercise',
  '-O  OS detection',
  'Needs root. The result is a guess and can be wrong. It needs at least one open and one closed port.',
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'services',
  'nmap -sC <target>',
  'Run the default NSE scripts, such as title, certificate and banner checks',
  'You want a quick summary of what each open service is telling you',
  '-sC  same as --script=default',
  'Default scripts still send requests to the target. Use only on hosts you are authorized to test.',
  2,
  'nmap --help (local); man nmap; /usr/share/nmap/scripts'
),
(
  'nmap', 'services',
  'nmap -A <target>',
  'Combined scan: OS detection, version detection, default scripts and traceroute',
  'A single broad look at one lab host when you want everything at once',
  '-A  same as -O -sV -sC --traceroute',
  'Noisy and slow. Use it only on hosts you are authorized to test.',
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'services',
  'nmap -p 443 --script ssl-enum-ciphers <target>',
  'List the TLS versions and cipher suites a server accepts',
  'A web app or service is flagged for weak TLS and you need to see which protocols it still offers',
  '--script ssl-enum-ciphers  test each TLS version and rate the cipher suites',
  NULL,
  2,
  'nmap --help (local); /usr/share/nmap/scripts/ssl-enum-ciphers.nse'
),
(
  'nmap', 'services',
  'nmap -p 443 --script ssl-cert <target>',
  'Show the TLS certificate: subject, issuer and expiry date',
  'A site shows a certificate warning and you need to see who issued it and when it expires',
  '--script ssl-cert  print the certificate details',
  NULL,
  2,
  'nmap --help (local); /usr/share/nmap/scripts/ssl-cert.nse'
),
(
  'nmap', 'services',
  'nmap -p 22 --script ssh2-enum-algos <target>',
  'List the SSH key exchange, cipher and MAC algorithms a server offers',
  'An SSH server is flagged for old algorithms and you need the exact list it offers',
  '--script ssh2-enum-algos  print the algorithms the server advertises',
  NULL,
  3,
  'nmap --help (local); /usr/share/nmap/scripts/ssh2-enum-algos.nse'
),
(
  'nmap', 'services',
  'sudo nmap -p 445 --script smb2-security-mode <target>',
  'Check whether SMB signing is required on a Windows host',
  'A Windows lab host has SMB open and you need to know if signing is enforced',
  '--script smb2-security-mode  report the SMB2 signing setting',
  'Use only on hosts you are authorized to test.',
  2,
  'nmap --help (local); /usr/share/nmap/scripts/smb2-security-mode.nse'
),
(
  'nmap', 'services',
  'nmap -p 80,443 --script http-title,http-headers <target>',
  'Read the page title and HTTP response headers of a web server',
  'You want to know what a web app is before opening it in a browser',
  '--script http-title,http-headers  print the title and the response headers',
  NULL,
  2,
  'nmap --help (local); /usr/share/nmap/scripts/http-title.nse; /usr/share/nmap/scripts/http-headers.nse'
),
(
  'nmap', 'troubleshooting',
  'nmap --reason <target>',
  'Show why each port is marked open, closed or filtered',
  'A port shows as filtered and you need to know whether a firewall dropped the probe or nothing answered',
  '--reason  print the reply, or the lack of one, behind each port state',
  NULL,
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'troubleshooting',
  'nmap --open <target>',
  'Hide closed ports and show only open or possibly open ones',
  'The scan output is long and you only want the ports that answer',
  '--open  show only open and open|filtered ports',
  'open|filtered is not a confirmed open port. It can be a filtered port with no reply.',
  2,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'troubleshooting',
  'nmap --packet-trace -p <port> <target>',
  'Print every packet sent and received for one port, for debugging',
  'A scan gives an odd result and you need to see the exact probes and replies',
  '--packet-trace  show each packet nmap sends and receives',
  'Very verbose. Limit it with -p so the output stays readable.',
  3,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'troubleshooting',
  'nmap --traceroute <target>',
  'Show the network hops on the path to a host',
  'A host is unreachable and you need to see where the path stops',
  '--traceroute  trace the route to each target found',
  NULL,
  2,
  'nmap --help (local)'
),
(
  'nmap', 'troubleshooting',
  'nmap -T4 <target>',
  'Use the faster timing template on a good network',
  'A scan is slow on a fast, reliable lab network and you want it to finish sooner',
  '-T0 to -T5  timing templates, higher is faster and more aggressive',
  '-T5 can miss ports or overload a weak target. Stay at -T4 unless you have a reason.',
  3,
  'nmap --help (local); man nmap'
),
(
  'nmap', 'troubleshooting',
  'nmap -oA <basename> <target>',
  'Save results as normal, XML and grepable files at once',
  'You need a record of a scan for a report, or to parse it with another tool later',
  '-oA scan1  writes scan1.nmap, scan1.xml and scan1.gnmap',
  NULL,
  2,
  'nmap --help (local); man nmap'
);

-- Section order and headings for the nmap list.
INSERT INTO sections (tool, category, position, title) VALUES
  ('nmap', 'discovery',       1, 'Discovery'),
  ('nmap', 'ports',           2, 'Ports'),
  ('nmap', 'services',        3, 'Services and scripts'),
  ('nmap', 'troubleshooting', 4, 'Troubleshooting and output');
