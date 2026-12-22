#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# A page that opens together with the browser: is it filtered, and asked for only once? Inside the test container:
#   tests/startup-run.sh OUT [LAUNCHER]
# A profile is made and closed (its first start), then the browser is started again with the Shield test page on its
# command line, like a link opened from another program. The starter sends it through Meerkat's hold page, which asks
# for it only once uBlock Origin is ready: the page must be asked for exactly once and show 17 of 17 blocked, and none
# of its adverts and trackers may reach the test server. Then a link that works only once (with & and %20 in it) is
# given to the starter: it must reach the server exactly once, unchanged.
out="$1" launcher="${2:-/opt/dadsfam-meerkat/dadsfam-meerkat}" port=8099 here="$(cd "$(dirname "$0")" && pwd)"
rm -rf "$out" /tmp/startup-profile && mkdir -p "$out"
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
export SHOTS_HOOK="$here/shield-hook.sh"
flags=(--start-maximized "--host-resolver-rules=MAP * 127.0.0.1:$port, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE dns.dadsfam.co.za"
  --ignore-certificate-errors --remote-debugging-port=9333)
"$here/screen.sh" 1440x900 "$here/shots.sh" "$launcher" /tmp/startup-profile "$out/1" "sleep:15" -- "${flags[@]}" >/dev/null 2>&1
: > "$out/server.log"
"$here/screen.sh" 1440x900 "$here/shots.sh" "$launcher" /tmp/startup-profile "$out/2" "sleep:12,hook:page:startup,shot:page" \
  -- "${flags[@]}" "http://127.0.0.1:$port/" >/dev/null 2>&1
cp "$out/server.log" "$out/server-page.log"
: > "$out/server.log"
once='/once?token=abc123&name=a%20b&next=%2Fhome'
"$here/screen.sh" 1440x900 "$here/shots.sh" "$launcher" /tmp/startup-profile "$out/3" "sleep:10,shot:once" \
  -- "${flags[@]}" "http://127.0.0.1:$port$once" >/dev/null 2>&1
kill $server 2>/dev/null
mv "$out/2/page-startup.json" "$out/" 2>/dev/null
loads=$(grep -c '^127.0.0.1/$' "$out/server-page.log")
through=$(grep -v '^127.0.0.1/' "$out/server-page.log" | grep -vc '^cdn.example-shop.co.za/app.js$')   # the page's 2 ordinary files
used=$(grep -cxF "127.0.0.1$once" "$out/server.log")
echo "page title at the end: $(cat "$out/page-startup.json" 2>/dev/null)"
echo "the page was loaded $loads times; requests to advert, tracker and scam addresses that reached the server: $through"
echo "the one-time link reached the server $used times"
ok=1
[ "$loads" = 1 ] || ok=0
[ "$through" = 0 ] || ok=0
[ "$used" = 1 ] || ok=0
grep -q '17 of 17' "$out/page-startup.json" 2>/dev/null || ok=0
[ $ok = 1 ] && echo "PASS  startup: asked for once, after uBlock Origin was ready, 17 of 17 blocked; one-time link used once" \
  || echo "FAIL  startup"
