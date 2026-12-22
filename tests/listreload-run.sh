#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# A page that loads while uBlock Origin reloads its lists: is it filtered? Inside the test container:
#   tests/listreload-run.sh OUT [LAUNCHER]
# uBlock Origin reloads all its lists after an update. Chromium can't hold requests back meanwhile, so a page that loads
# in that moment gets only part of the filtering, or none (stock uBlock Origin leaves it so). DadsFam's bridge loads
# such pages again once the lists are back. A new profile is started and left 40 s to settle (uBlock's own first reload
# comes about 25 s after its first start), then:
#   1. the test page is opened and left to finish, then the lists are reloaded: the page must not be loaded again;
#   2. the lists are reloaded with the test page opened in the same moment: once the lists are back, the page must be
#      loaded again and show 17 of 17 blocked.
ubo=fkgkibajhfbepljeaefdnfnegdcjomkh port=8099 here="$(cd "$(dirname "$0")" && pwd)"
if [ "$1" = --inner ]; then
  out="$2" launcher="$3"
  "$launcher" --user-data-dir=/tmp/listreload-profile --start-maximized \
    "--host-resolver-rules=MAP * 127.0.0.1:$port, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE dns.dadsfam.co.za" \
    --ignore-certificate-errors --remote-debugging-port=9333 >"$out/browser.log" 2>&1 & pid=$!
  ask() { python3 -I "$here/cdp.py" 9333 "$1" "$2" 2>&1 | tr -d '\n'; }
  loads_since() { tail -n +"$(( $1 + 1 ))" "$out/server.log" | grep -c '^127.0.0.1/$'; }
  bg="chrome-extension://$ubo/background.html"
  sleep 40
  ask "$bg" "chrome.tabs.create({ url: 'http://127.0.0.1:$port/' }).then(() => 'opened')" >/dev/null
  sleep 6
  mark=$(wc -l < "$out/server.log")
  echo "1. lists reloaded $(ask "$bg" "(() => { const t = Date.now(); return self.µBlock.loadFilterLists().then(() => 'in ' + (Date.now() - t) + ' ms'); })()") with the page already loaded"
  sleep 6
  echo "1. the finished page was loaded again $(loads_since "$mark") times (should be 0); it shows $(ask "127.0.0.1:$port" "document.title")"
  ask "$bg" "chrome.tabs.query({ url: 'http://127.0.0.1/*' }).then(tabs => chrome.tabs.remove(tabs.map(t => t.id))).then(() => 'closed')" >/dev/null
  sleep 1
  mark=$(wc -l < "$out/server.log")
  echo "2. lists reloaded $(ask "$bg" "(() => { const t = Date.now(); const p = self.µBlock.loadFilterLists(); chrome.tabs.create({ url: 'http://127.0.0.1:$port/' }); return p.then(() => 'in ' + (Date.now() - t) + ' ms'); })()") with the page opened in the same moment"
  sleep 8
  through=$(tail -n +"$(( mark + 1 ))" "$out/server.log" | grep -v '^127.0.0.1/' | grep -vc '^cdn.example-shop.co.za/app.js$')
  echo "2. the page was loaded $(loads_since "$mark") times (should be 2); it shows $(ask "127.0.0.1:$port" "document.title"); requests to advert, tracker and scam addresses that reached the server: $through (from its first load)"
  kill $pid; for _ in $(seq 60); do kill -0 $pid 2>/dev/null || break; sleep 0.25; done
  exit 0
fi
out="$1" launcher="${2:-/opt/dadsfam-meerkat/dadsfam-meerkat}"
rm -rf "$out" /tmp/listreload-profile && mkdir -p "$out"
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
touch "$out/server.log"
"$here/screen.sh" 1440x900 "$here/$(basename "$0")" --inner "$out" "$launcher" 2>&1 | grep -v "dbus"
kill $server 2>/dev/null
