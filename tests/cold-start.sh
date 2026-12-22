#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# What a browser contacts on its own: a new profile is started, left alone on its first page for a while, then closed.
#   tests/cold-start.sh OUT SECONDS BROWSER [switches...]      (inside the test container, as root: the network
#                                                               record needs it; the browser runs as the test person)
# Two records are kept: the network itself (OUT/net.pcap: every name looked up the ordinary way, and the name inside
# every encrypted connection), and the browser's own log (OUT/netlog.json: every name it looked up, including the
# ones it asked AdsOff Shield DNS over https, which the network record can't see into).
out="$1" secs="$2" browser="$3"; shift 3
here="$(dirname "$0")"
rm -rf "$out" && mkdir -p "$out" && chown person: "$out"
tcpdump -i any -s 0 -U -w "$out/net.pcap" 'port 53 or port 443 or port 80 or port 853' >/dev/null 2>&1 & dump=$!
sleep 1
runuser -u person -- "$here/screen.sh" 1440x900 bash -c '
  "$0" --user-data-dir="$1" --log-net-log="$2/netlog.json" --start-maximized "${@:4}" >"$2/browser.log" 2>&1 & pid=$!
  sleep "$3"
  import -window root "$2/after.png"
  kill $pid; for _ in $(seq 60); do kill -0 $pid 2>/dev/null || break; sleep 0.25; done; kill -9 $pid 2>/dev/null
' "$browser" "$out/profile" "$out" "$secs" "$@"
sleep 1
kill $dump; wait $dump 2>/dev/null
{
  echo "== names looked up the ordinary way (DNS on the network)"
  tshark -r "$out/net.pcap" -Y 'dns.flags.response == 0' -T fields -e dns.qry.name 2>/dev/null | sort | uniq -c | sort -rn
  echo "== names inside encrypted connections (TLS and QUIC server names)"
  tshark -r "$out/net.pcap" -Y 'tls.handshake.type == 1 or quic' -T fields -e tls.handshake.extensions_server_name 2>/dev/null \
    | grep . | sort | uniq -c | sort -rn
  echo "== names the browser looked up or contacted (its own log)"
  python3 -I "$here/netlog-hosts.py" "$out/netlog.json"
} | tee "$out/summary.txt"
