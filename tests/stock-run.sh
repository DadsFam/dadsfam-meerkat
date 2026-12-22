#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# The same pictures of stock ungoogled-chromium with stock uBlock Origin, for side-by-side sheets: the new tab page, the
# browser's own side panel (all bookmarks), the test page, uBlock's popup and uBlock's own "page blocked" page.
# uBlock Origin is the unchanged file from its author; the only change for the pictures is a keyboard shortcut
# (Alt+Shift+U) for its popup, as the popup can't be opened by a key otherwise. Stock ungoogled-chromium 159 switches
# off an extension loaded from a folder until developer mode is on ("Turn on developer mode to use this extension"), so
# the profile starts with developer mode on, as a person would have to switch it on.
#   tests/stock-run.sh OUT [light|dark] ENGINE_FOLDER UBLOCK_FOLDER
out="$1" mode="${2:-light}" engine="$3" ubo="$4" port=8099 here="$(dirname "$0")"
profile=/tmp/stock-profile copy=/tmp/stock-ublock
rm -rf "$out" "$profile" "$copy" && mkdir -p "$out" "$profile/Default" && cp -a "$ubo" "$copy"
echo '{"extensions": {"ui": {"developer_mode": true}}}' > "$profile/Default/Preferences"
python3 -I - "$copy/manifest.json" <<'PY'
import json, sys
p = sys.argv[1]
m = json.load(open(p))
m.setdefault("commands", {})["_execute_browser_action"] = {"suggested_key": {"default": "Alt+Shift+U"}}
json.dump(m, open(p, "w"), indent=2)
PY
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
extra=(--start-maximized "--host-resolver-rules=MAP * 127.0.0.1:$port, EXCLUDE localhost, EXCLUDE 127.0.0.1"
  --ignore-certificate-errors "--load-extension=$copy")
[ "$mode" = dark ] && extra+=(--force-dark-mode)
pages="sleep:10,click:1418x122,sleep:1,shot:start"
pages+=",key:alt+f,key:b,key:Right,key:s,key:s,key:Return,sleep:2.5,shot:rail"
pages+=",test=http://127.0.0.1:$port/,sleep:4,shot:test"
pages+=",key:alt+shift+u,sleep:3,shot:panel,key:Escape,sleep:0.5"
pages+=",scam=http://vlc.de/,sleep:1.5,shot:blocked"
"$here/screen.sh" 1440x900 "$here/shots.sh" "$engine/chrome" "$profile" "$out" "$pages" -- "${extra[@]}"
kill $server 2>/dev/null
rm -rf "$copy"
