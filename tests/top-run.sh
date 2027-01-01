#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# DadsFam's top bar and main menu in a real window, with a real mouse and keyboard (tests/top-check.py).
#   tests/top-run.sh OUT [LAUNCHER] [SWITCH ...]        SIZE=1440x900 is the screen
out="$1" launcher="${2:-/opt/dadsfam-meerkat/dadsfam-meerkat}" port="${PORT:-8097}" here="$(cd "$(dirname "$0")" && pwd)"
shift 2 2>/dev/null || shift $#
# Fedora draws the pictures of the "save file" window in a small sandbox of its own (bwrap). Where that can't start, the
# window takes the whole browser down with it, any version: nothing to do with the top bar.
if [ -d /usr/libexec/glycin-loaders ] && ! bwrap --unshare-all --ro-bind /usr /usr --dev /dev --symlink usr/lib64 /lib64 /usr/bin/true 2>/dev/null; then
  echo "This container can't show a \"save file\" window. Start one as README.md says for tests/top-run.sh (Testing)." >&2
  exit 2
fi
rm -rf "$out" "/tmp/top-profile-$port" && mkdir -p "$out"
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
"$here/screen.sh" "${SIZE:-1440x900}" python3 -I "$here/top-check.py" "$launcher" "/tmp/top-profile-$port" "$port" "$out" "$@"; rc=$?
kill $server 2>/dev/null
exit $rc
