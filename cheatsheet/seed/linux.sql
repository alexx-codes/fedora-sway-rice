-- Linux networking and service troubleshooting entries.
-- Each 'source' was checked against this machine's --help or man page
-- (iproute2, ss, nmcli, resolvectl, dig, ping, tracepath, curl, systemctl, journalctl)
-- unless noted otherwise. Quotes inside text are doubled ('') for SQL.

INSERT INTO entries (tool, category, command, summary, when_to_use, flags, gotcha, priority, source) VALUES
(
  'linux', 'networking',
  'ip -br addr',
  'List interfaces with their state and IP addresses, one per line',
  'Wi-Fi or Ethernet seems dead and you need to see whether the interface is up and what address it got',
  '-br  brief: one line per interface',
  NULL,
  1,
  'ip -br addr (local output)'
),
(
  'linux', 'networking',
  'ip route show',
  'Show the routing table, including the default gateway',
  'The LAN works but the internet does not, and you need to see where traffic is sent',
  NULL,
  NULL,
  1,
  'ip route show (local output)'
),
(
  'linux', 'networking',
  'ss -tulpn',
  'List listening TCP and UDP ports and the process that owns each',
  'Check whether a lab service actually started and is listening on its port',
  '-t  TCP sockets
-u  UDP sockets
-l  listening sockets only
-p  show the owning process
-n  show port numbers, no name lookup',
  'The process column is blank unless you run it with sudo, because the kernel hides other users'' processes.',
  1,
  'ss --help (local)'
),
(
  'linux', 'networking',
  'nmcli device status',
  'Show each network interface and whether NetworkManager has it connected',
  'A network card looks down and you need to see which device NetworkManager manages and its state',
  NULL,
  NULL,
  1,
  'nmcli device status --help (local)'
),
(
  'linux', 'networking',
  'nmcli connection up <connection-name>',
  'Bring up a saved NetworkManager connection, such as Wi-Fi or a VPN',
  'A saved Wi-Fi or VPN profile is not active after a suspend or a drop',
  '<connection-name>  the name shown by nmcli connection show',
  'Use the connection name from nmcli connection show, not the device name from nmcli device status.',
  2,
  'nmcli connection up --help (local)'
),
(
  'linux', 'dns',
  'resolvectl query <hostname>',
  'Resolve a name and show which DNS server answered',
  'Sites fail by name but work by IP address, which points at DNS',
  NULL,
  NULL,
  1,
  'resolvectl --help (local): query command'
),
(
  'linux', 'dns',
  'dig +short <hostname>',
  'Print only the address a name resolves to',
  'Check quickly what a name resolves to right now, without the full DNS report',
  '+short  print only the answer, no headers',
  NULL,
  1,
  'dig usage (local)'
),
(
  'linux', 'dns',
  'dig @<dns-server> <hostname>',
  'Ask one specific DNS server instead of the system resolver',
  'The local resolver returns a bad or stale answer and you want to test another server directly',
  '@<dns-server>  the server to ask, such as 1.1.1.1',
  NULL,
  2,
  'dig usage (local)'
),
(
  'linux', 'networking',
  'ping -c 4 <host>',
  'Send 4 echo requests to test whether a host answers',
  'Check whether a host is reachable at all before you dig into a service',
  '-c 4  stop after 4 packets',
  'Many hosts block ping, so no reply does not prove the host is down.',
  1,
  'ping -c used on this machine (iputils)'
),
(
  'linux', 'networking',
  'tracepath -n <host>',
  'Show each hop on the way to a host, without needing root',
  'Traffic to one destination stalls and you need to find where along the path it stops',
  '-n  show IP addresses, no name lookup',
  'A router that ignores probes shows no reply by itself. Look at whether every hop after it replies too.',
  2,
  'tracepath(8) man page (local)'
),
(
  'linux', 'networking',
  'curl -v -I <url>',
  'Show the HTTP headers and the TLS handshake for a URL',
  'A web service behaves oddly and you need its status, redirects or certificate details',
  '-v  verbose: connection and TLS details
-I  headers only, no body',
  'HEAD (-I) can get a different answer from GET on some servers, so it is not a full copy of what a browser sees.',
  1,
  'curl --help all (local)'
),
(
  'linux', 'networking',
  'curl -s -o /dev/null -w "%{http_code}\n" <url>',
  'Print only the HTTP status code for a URL',
  'A script or quick check needs to confirm a service returns 200',
  '-s  silent, no progress bar
-o /dev/null  throw away the body
-w "%{http_code}"  print the status code',
  NULL,
  2,
  'curl --help all (local)'
),
(
  'linux', 'logs',
  'journalctl -u <unit> -b',
  'Show one service''s log messages from the current boot',
  'A service fails at startup and you need its own error messages, not the whole journal',
  '-u <unit>  only this service
-b  only the current boot',
  NULL,
  1,
  'journalctl --help (local)'
),
(
  'linux', 'logs',
  'journalctl -u <unit> -f',
  'Follow one service''s log messages live',
  'You are reproducing a problem and want to watch the service log as it happens',
  '-f  keep streaming new entries',
  NULL,
  2,
  'journalctl --help (local)'
),
(
  'linux', 'services',
  'systemctl status <unit>',
  'Show whether a service is running and its most recent log lines',
  'First check when a service seems down',
  NULL,
  'Services that run in your user session need --user, for example systemctl --user status <unit>.',
  1,
  'systemctl --help (local)'
),
(
  'linux', 'services',
  'systemctl --failed',
  'List every unit that failed',
  'Boot finished with errors and you need to see which service broke',
  '--failed  shortcut for --state=failed',
  NULL,
  1,
  'systemctl --help (local)'
),
(
  'linux', 'services',
  'systemctl restart <unit>',
  'Stop and start a service again',
  'A service is stuck or its config changed and it needs to reload',
  NULL,
  'Restarting a network service can drop your connection, including an SSH session you are using to do it.',
  2,
  'systemctl --help (local)'
);

-- USB sticks, disk images and disk space. Destructive commands carry a gotcha.
INSERT INTO entries (tool, category, command, summary, when_to_use, flags, gotcha, priority, source) VALUES
(
  'linux', 'usb',
  'lsblk -o NAME,SIZE,TYPE,TRAN,MOUNTPOINTS',
  'List disks and partitions with size, bus (usb, nvme) and mount point',
  'Before writing to a USB stick, to find which device the stick is',
  'NAME  device name, such as sdb
SIZE  capacity
TRAN  bus: usb, nvme, sata
MOUNTPOINTS  where it is mounted',
  'The name can change between plugs (sdb, then sdc). Check SIZE and TRAN right before every write.',
  1,
  'lsblk --list-columns and sample output (local)'
),
(
  'linux', 'usb',
  'lsusb',
  'List the USB devices the computer can see',
  'A stick does not appear in lsblk, and you need to know whether the kernel sees it at all',
  NULL,
  NULL,
  2,
  'lsusb (local)'
),
(
  'linux', 'usb',
  'sudo dmesg -T | tail -20',
  'Show the last kernel messages with readable timestamps',
  'You just plugged in a stick and need the device name the kernel assigned to it',
  '-T  human-readable timestamps
| tail -20  only the last 20 lines',
  'Some systems need sudo for dmesg. Without it you may see a permission error instead of messages.',
  1,
  'dmesg --help (local)'
),
(
  'linux', 'usb',
  'sudo dd if=<image.iso> of=/dev/<disk> bs=4M status=progress conv=fsync',
  'Write a disk image byte for byte onto a whole disk, such as a USB stick',
  'Making a bootable USB stick from an ISO file',
  'if=  input: the image file
of=  output: the WHOLE disk, such as sdb, not a partition such as sdb1
bs=4M  copy 4 MiB at a time, which is faster
status=progress  show progress while it runs
conv=fsync  finish writing to the stick before dd exits',
  'dd does not ask for confirmation. If of= is the wrong disk, it erases that disk. Run lsblk first and check SIZE and TRAN.',
  1,
  'dd --help (local); lsblk --list-columns (local)'
),
(
  'linux', 'usb',
  'sync',
  'Flush all pending writes to disk',
  'Right after copying files to a stick, before you unplug it',
  NULL,
  'Unplugging before sync finishes can leave a half-copied or corrupt stick.',
  1,
  'sync (local)'
),
(
  'linux', 'usb',
  'udisksctl power-off -b /dev/<disk>',
  'Safely power off a USB drive so it can be unplugged',
  'You are finished with a stick and want to pull it without losing data',
  '-b  block device to power off',
  'Use the whole disk, such as sdb, as shown by lsblk, not a partition.',
  1,
  'udisksctl power-off --help (local)'
),
(
  'linux', 'usb',
  'udisksctl mount -b /dev/<partition>',
  'Mount a USB partition as your user, without root',
  'The stick is not mounted and you need it at a path so you can copy files to it',
  '-b  block device to mount',
  'The mount point is picked for you, usually under /run/media/<user>/<label>. Check it with findmnt.',
  2,
  'udisksctl mount --help (local)'
),
(
  'linux', 'usb',
  'udisksctl unmount -b /dev/<partition>',
  'Unmount a USB partition before you unplug or power off the drive',
  'A stick is still mounted and you are done with it',
  '-b  block device to unmount',
  NULL,
  2,
  'udisksctl unmount --help (local)'
),
(
  'linux', 'usb',
  'cp -v <file> /run/media/<user>/<label>/',
  'Copy a file onto a mounted stick, printing each file as it goes',
  'Carry files to another machine on a USB stick',
  '-v  print each file as it is copied',
  'cp returning does not mean the data is on the stick yet. Run sync before unplugging.',
  2,
  'cp --help (local)'
),
(
  'linux', 'usb',
  'sha256sum -c <checksum-file>',
  'Check downloaded files against their published SHA-256 checksums',
  'Before writing an ISO, confirm the download was not corrupted',
  '-c  read the expected checksums from a file and verify each one',
  'Get the checksum from the project''s own site, not from the same place as the ISO.',
  1,
  'sha256sum --help (local)'
),
(
  'linux', 'usb',
  'sudo wipefs -n /dev/<disk>',
  'List the filesystem signatures on a disk without changing anything',
  'Before reusing a stick, to see what is on it',
  '-n  dry run: show what would be wiped, write nothing',
  NULL,
  3,
  'wipefs --help (local)'
),
(
  'linux', 'usb',
  'sudo wipefs -a /dev/<disk>',
  'Erase all filesystem signatures on a disk',
  'A stick has a broken partition table or a leftover filesystem that will not go away',
  '-a  wipe every signature it finds',
  'Destructive, with no undo. It removes the partition signatures on the disk. Check the device with lsblk and run wipefs -n first.',
  3,
  'wipefs --help (local)'
),
(
  'linux', 'usb',
  'sudo mkfs.vfat -n <LABEL> /dev/<partition>',
  'Format a partition as FAT so Windows, macOS and Linux can all use it',
  'Reformat a USB stick to share files between machines',
  '-n <LABEL>  volume name, up to 11 characters',
  'Erases everything on that partition, with no undo. Confirm the device with lsblk first.',
  2,
  'mkfs.vfat --help (local)'
),
(
  'linux', 'memory',
  'free -h',
  'Show total, used and available RAM',
  'Check whether memory is really full before you blame a process',
  '-h  human-readable units
available  the figure that matters; cache can be freed',
  'High used memory is often just cache. Look at available, not used.',
  1,
  'free -h (local)'
),
(
  'linux', 'processes',
  'ps aux --sort=-%mem | head -15',
  'Show the 15 processes using the most memory',
  'The machine feels slow and you need to find what is using the RAM',
  '--sort=-%mem  largest memory user first
| head -15  only the top 15',
  NULL,
  1,
  'ps --sort (local)'
),
(
  'linux', 'processes',
  'ps aux --sort=-%cpu | head -15',
  'Show the 15 processes using the most CPU',
  'The fan is loud or the machine is slow, and you suspect a runaway process',
  '--sort=-%cpu  largest CPU user first
| head -15  only the top 15',
  NULL,
  1,
  'ps --sort (local)'
),
(
  'linux', 'disks',
  'df -h',
  'Show free and used space on every mounted filesystem',
  'Check whether the disk is full, or whether a stick has room for a file',
  '-h  human-readable sizes',
  NULL,
  1,
  'df -h (local)'
),
(
  'linux', 'disks',
  'du -sh <dir>',
  'Show the total size of one folder',
  'Check how big a folder is before copying it to a stick',
  '-s  one total for the folder, not per subfolder
-h  human-readable sizes',
  NULL,
  2,
  'du -sh (local)'
),
(
  'linux', 'disks',
  'findmnt',
  'List mounted filesystems with their device, mount point and type',
  'Find where a stick got mounted, or what is mounted where',
  NULL,
  NULL,
  2,
  'findmnt --help (local)'
),
(
  'linux', 'logs',
  'journalctl -p err -b',
  'Show only error-level messages from the current boot',
  'Something broke and you want the errors first, without the noise',
  '-p err  priority err and above
-b  only the current boot',
  NULL,
  1,
  'journalctl --help (local)'
);

-- Section order and headings for the linux list: networking first, then troubleshooting.
INSERT INTO sections (tool, category, position, title) VALUES
  ('linux', 'networking', 1, 'Networking'),
  ('linux', 'dns',        2, 'DNS'),
  ('linux', 'services',   3, 'Services'),
  ('linux', 'logs',       4, 'Logs'),
  ('linux', 'processes',  5, 'Processes'),
  ('linux', 'memory',     6, 'Memory'),
  ('linux', 'disks',      7, 'Disks'),
  ('linux', 'usb',        8, 'USB and disk images');
