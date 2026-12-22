#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# What people see when the updater holds a new engine back, when the engine is more than 14 (and 21) days behind,
# and when a DadsFam update is ready to install:
# pictures of the start page, the Shield panel and the safety page, with a status.json written as the updater writes it.
#   tests/status-run.sh OUT
out="$1" here="$(dirname "$0")" root=/opt/dadsfam-meerkat
id="$(python3 -I -c 'import json;print(json.load(open("/opt/dadsfam-meerkat/meerkat.json"))["extensions"]["meerkat"])')"
status="$root/extensions/meerkat/status.json"
# the updater's own words for an engine that runs but on which the Shield doesn't (app/dadsfam_meerkat/update.py)
held='The newest engine (160.0.8200.10-1) doesn'"'"'t work with DadsFam'"'"'s Shield yet, so DadsFam Meerkat keeps the one you have. It is tried again later.'
rm -rf "$out" && mkdir -p "$out"
offer='DadsFam Meerkat 1.0.1 is ready to install. A window asks for your password to install it; if you choose Later, it asks again tomorrow.'
for case in held behind strong offer; do
  days=3 warn=false strong=false state=held words="$held"
  [ "$case" = behind ] && days=16 warn=true
  [ "$case" = strong ] && days=25 warn=true strong=true
  [ "$case" = offer ] && state=offer words="$offer"
  python3 -I - "$status" "$days" "$warn" "$strong" "$state" "$words" <<'PY'
import json, sys
path, days, warn, strong, state, words = sys.argv[1], int(sys.argv[2]), sys.argv[3] == "true", sys.argv[4] == "true", sys.argv[5], sys.argv[6]
json.dump({"layer": "1.0.0", "engine": "159.0.8154.112-1", "engine_date": "2026-12-04", "newest": "160.0.8200.10-1",
           "behind_days": days, "warn": warn, "strong": strong, "checked": "2026-12-20T10:00:00Z", "ublock": "1.77.4",
           "update": {"state": state, "message": words}}, open(path, "w"), indent=1)
PY
  rm -rf /tmp/status-profile
  "$here/screen.sh" 1440x900 "$here/shots.sh" "$root/dadsfam-meerkat" /tmp/status-profile "$out/$case" \
    "sleep:10,shot:start,key:alt+shift+s,sleep:3,shot:panel,key:Escape,sleep:0.5,safety=chrome-extension://$id/safety.html,sleep:6,shot:safety" \
    -- --start-maximized >/dev/null 2>&1
done
rm -f "$status" && rm -rf /tmp/status-profile
ls "$out"/*/
