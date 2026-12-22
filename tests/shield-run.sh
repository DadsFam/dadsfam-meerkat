#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# The Shield test, inside the test container, on the installed package. A new profile:
#   1. opens the local test page (17 known adverts, trackers, social trackers, fingerprinters, cryptominers and a scam
#      frame, plus 2 ordinary files), reads the Shield panel's counts and live list, turns Shield off for the site and on
#      again, opens a scam address, and reads today's numbers;
#   2. is opened again: the numbers must be the same, also on the start page;
#   3. switches uBlock Origin off: the panel must say so; 4. opened again, uBlock Origin must be back;
#   5. removes uBlock Origin: the panel must say so; 6. opened again, uBlock Origin must be back;
#   7. gets 89 older days of numbers (tests/report-data.js): the report's 7, 30 and 90 days must add up.
# tests/shield-check.py then compares everything with what it should be.
#   tests/shield-run.sh OUT [LAUNCHER]
# Every name the browser looks up is sent to the container's own test server, so nothing reaches the internet except
# AdsOff Shield DNS itself (for the panel's DNS check).
out="$1" launcher="${2:-/opt/dadsfam-meerkat/dadsfam-meerkat}" port=8099 here="$(cd "$(dirname "$0")" && pwd)"
rm -rf "$out" /tmp/shield-profile && mkdir -p "$out"
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
export SHOTS_HOOK="$here/shield-hook.sh"
flags=(--start-maximized "--host-resolver-rules=MAP * 127.0.0.1:$port, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE dns.dadsfam.co.za"
  --ignore-certificate-errors --remote-debugging-port=9333)
session() { "$here/screen.sh" 1440x900 "$here/shots.sh" "$launcher" /tmp/shield-profile "$out/$1" "$2" -- "${flags[@]}"; }
# 1
p="sleep:16,click:1410x114,sleep:1,test=http://127.0.0.1:$port/,sleep:4,hook:page:first"
p+=",key:alt+shift+s,sleep:2,hook:panel:first,shot:panel"
p+=",hook:toggle:off,sleep:6,hook:panel:off,shot:panel-off,key:Escape,sleep:1,hook:page:off"
p+=",key:alt+shift+s,sleep:2,hook:toggle:on,sleep:6,hook:panel:on,key:Escape,sleep:1,hook:page:on"
p+=",scam=http://vlc.de/,sleep:2,key:alt+shift+s,sleep:2,hook:panel:scam,shot:panel-scam,key:Escape,sleep:1"
p+=",sleep:3,hook:storage:1"
session 1 "$p"
# 2
session 2 "sleep:10,hook:storage:2,shot:restored,key:ctrl+t,sleep:3,hook:start:2,shot:start"
# 3 and 4
session 3 "sleep:10,ext=chrome://extensions,sleep:1,hook:ubo-off:3,sleep:2,test=http://127.0.0.1:$port/,sleep:3,key:alt+shift+s,sleep:6,hook:panel:ubo-off,shot:panel-ubo-off,key:Escape"
session 4 "sleep:12,ext=chrome://extensions,sleep:1,hook:ubo-state:4"
# 5 and 6
session 5 "sleep:10,ext=chrome://extensions,sleep:1,hook:ubo-remove:5,sleep:2,shot:remove-asks,key:Return,sleep:2,hook:ubo-state:5,test=http://127.0.0.1:$port/,sleep:3,key:alt+shift+s,sleep:6,hook:panel:ubo-removed,shot:panel-ubo-removed,key:Escape"
session 6 "sleep:12,ext=chrome://extensions,sleep:1,hook:ubo-state:6"
# 7
id="$(python3 -I -c "import json;print(json.load(open('/opt/dadsfam-meerkat/meerkat.json'))['extensions']['meerkat'])" 2>/dev/null)"
id="${MEERKAT_ID:-${id:-gcoddafgjllbchdobjffmkpfhhnkmolf}}"
session 7 "sleep:10,hook:seed:7,report=chrome-extension://$id/report.html,sleep:3,hook:report:7,shot:report"
kill $server 2>/dev/null
for d in 1 2 3 4 5 6 7; do mv "$out/$d"/*.json "$out/" 2>/dev/null; done
python3 -I "$here/shield-check.py" "$out"
