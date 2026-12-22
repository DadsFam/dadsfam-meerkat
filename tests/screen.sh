#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# Runs a command on a private X screen with a window manager and a compositor (for round corners and shadows).
#   tests/screen.sh 1440x900 COMMAND...        (inside the test container)
# The screen's name is written to /tmp/meerkat-display so that other commands can take pictures of it.
size="$1"; shift
n=$((90 + RANDOM % 900))
Xvfb ":$n" -screen 0 "${size}x24" +extension Composite +extension RANDR -nolisten tcp >/dev/null 2>&1 & x=$!
export DISPLAY=":$n" NO_AT_BRIDGE=1
for _ in $(seq 100); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.05; done
echo "$DISPLAY" > /tmp/meerkat-display
openbox --config-file "$(dirname "$0")/openbox.xml" >/dev/null 2>&1 & o=$!
picom --backend xrender --no-fading-openclose --config /dev/null >/dev/null 2>&1 & p=$!
sleep 0.4
dbus-run-session -- "$@"; rc=$?
kill $p $o $x 2>/dev/null
exit $rc
