#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# Pictures of every DadsFam page of an installed Meerkat, inside the test container, in light or dark:
# the start page, the side rail, the Shield panel on the test page, the page-stopped notice, the report (with 89 older
# days of numbers) and the safety page.
#   tests/look-run.sh OUT [light|dark] [LAUNCHER]
out="$1" mode="${2:-light}" launcher="${3:-/opt/dadsfam-meerkat/dadsfam-meerkat}" port=8099 debug=9333 here="$(dirname "$0")"
meerkat_id="$(python3 -I -c 'import json;print(json.load(open("/opt/dadsfam-meerkat/meerkat.json"))["extensions"]["meerkat"])')"
profile=/tmp/look-profile
rm -rf "$out" "$profile" && mkdir -p "$out"
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
extra=(--start-maximized "--host-resolver-rules=MAP * 127.0.0.1:$port, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE dns.dadsfam.co.za"
  --ignore-certificate-errors --remote-debugging-port=$debug)
[ "$mode" = dark ] && extra+=(--force-dark-mode)
# first: older numbers, put in before the Shield counts anything
seed() {
  sleep 8
  python3 -I "$here/cdp.py" $debug "chrome-extension://$meerkat_id/" "$(cat "$here/report-data.js")" > "$out/seeded.json" 2>&1
}
seed & s=$!
"$here/screen.sh" 1440x900 "$here/shots.sh" "$launcher" "$profile" "$out/seed" "sleep:14" -- "${extra[@]}"
wait $s
pages="sleep:12,click:1410x114,sleep:1,shot:start"
pages+=",key:alt+shift+m,sleep:2.5,shot:rail"
pages+=",test=http://127.0.0.1:$port/,sleep:4,shot:test"
pages+=",key:alt+shift+s,sleep:3,shot:panel,key:Escape,sleep:0.5"
pages+=",scam=http://vlc.de/,sleep:1.5,shot:blocked"
pages+=",key:alt+shift+s,sleep:3,shot:panel-scam,key:Escape,sleep:0.5"
pages+=",report=chrome-extension://$meerkat_id/report.html,sleep:2,shot:report,key:End,sleep:1,shot:report-end"
pages+=",safety=chrome-extension://$meerkat_id/safety.html,sleep:6,shot:safety"
pages+=",managed=chrome://management,sleep:3,shot:managed"
"$here/screen.sh" 1440x900 "$here/shots.sh" "$launcher" "$profile" "$out" "$pages" -- "${extra[@]}"
kill $server 2>/dev/null
cat "$out/seeded.json"
