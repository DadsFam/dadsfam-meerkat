#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Does the Shield work in a private window? A new profile opens a private window and the Shield test page in it; the
# page's title says how many of its 17 known adverts, trackers and the like were blocked, and the panel is pictured.
# Then tests/private-check.py: "off for this site" in a private window, and nothing from it written down.
#   tests/private-run.sh OUT [LAUNCHER]
out="$1" launcher="${2:-/opt/dadsfam-meerkat/dadsfam-meerkat}" port=8099 here="$(cd "$(dirname "$0")" && pwd)"
rm -rf "$out" /tmp/private-profile && mkdir -p "$out"
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
export SHOTS_HOOK="$here/shield-hook.sh"
"$here/screen.sh" 1440x900 "$here/shots.sh" "$launcher" /tmp/private-profile "$out" \
  "sleep:16,key:ctrl+shift+n,sleep:3,test=http://127.0.0.1:$port/,sleep:4,hook:page:private,shot:private-page,key:alt+shift+s,sleep:3,shot:private-panel,key:Escape" \
  -- --start-maximized "--host-resolver-rules=MAP * 127.0.0.1:$port, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE dns.dadsfam.co.za" \
  --ignore-certificate-errors --remote-debugging-port=9333 >/dev/null 2>&1
echo "private window: $(cat "$out/page-private.json" 2>/dev/null)"
rm -rf /tmp/private-check-profile
"$here/screen.sh" 1440x900 python3 -I "$here/private-check.py" "$launcher" /tmp/private-check-profile "$port" "$out"; rc=$?
kill $server 2>/dev/null
exit $rc
