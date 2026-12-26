#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# DadsFam's top bar and main menu in a real window, with a real mouse and keyboard (tests/top-check.py).
#   tests/top-run.sh OUT [LAUNCHER] [SWITCH ...]        SIZE=1440x900 is the screen
out="$1" launcher="${2:-/opt/dadsfam-meerkat/dadsfam-meerkat}" port="${PORT:-8097}" here="$(cd "$(dirname "$0")" && pwd)"
shift 2 2>/dev/null || shift $#
rm -rf "$out" "/tmp/top-profile-$port" && mkdir -p "$out"
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
"$here/screen.sh" "${SIZE:-1440x900}" python3 -I "$here/top-check.py" "$launcher" "/tmp/top-profile-$port" "$port" "$out" "$@"; rc=$?
kill $server 2>/dev/null
exit $rc
