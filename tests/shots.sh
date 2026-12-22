#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# Takes pictures of the browser's main pages, the way a person would open them.
#   tests/screen.sh 1440x900 tests/shots.sh BROWSER PROFILE OUT [PAGES] [-- extra switches]
# BROWSER is the program to start (the engine's "chrome" or our launcher). PROFILE is a new, empty folder.
# PAGES is a comma list of: newtab, menu, settings, about, extensions, policy, version, or any address (name=address),
# and sleep:SECONDS, key:KEYS (xdotool names), click:XxY (a left click at that point), type:TEXT, shot:NAME, and
# hook:NAME, which runs "$SHOTS_HOOK NAME OUT" (a test's own question to the browser, for example). FIRST_RUN=1 starts the browser the way a new person would
# (with its first-run steps, which read initial_preferences) instead of skipping them.
browser="$1" profile="$2" out="$3" pages="${4:-newtab,menu,settings,about,extensions}"
shift 4 2>/dev/null || shift $#
[ "${1:-}" = "--" ] && shift
mkdir -p "$out"
first="--no-first-run"
[ "${FIRST_RUN:-}" = 1 ] && first="--no-default-browser-check"
"$browser" --user-data-dir="$profile" $first --no-default-browser-check "$@" >"$out/browser.log" 2>&1 &
pid=$!
for _ in $(seq 120); do
  win="$(xdotool search --onlyvisible --pid "$pid" 2>/dev/null | tail -1)"
  [ -z "$win" ] && win="$(xdotool search --onlyvisible --name '.' 2>/dev/null | tail -1)"
  [ -n "$win" ] && break
  sleep 0.5
done
sleep 4
shot() { import -window root "$out/$1.png"; echo "picture: $out/$1.png"; }
go() {
  xdotool key --clearmodifiers ctrl+l; sleep 0.4
  xdotool type --delay 12 "$1"; sleep 0.2; xdotool key Return; sleep "${2:-3.5}"
}
IFS=, read -ra list <<<"$pages"
for p in "${list[@]}"; do
  case "$p" in
    newtab) xdotool key --clearmodifiers ctrl+t; sleep 3; shot newtab ;;
    menu) xdotool key --clearmodifiers alt+f; sleep 1.5; shot menu; xdotool key Escape; sleep 0.5 ;;
    settings) go chrome://settings; shot settings ;;
    about) go chrome://settings/help 4; shot about ;;
    extensions) go chrome://extensions; shot extensions ;;
    policy) go chrome://policy 4; shot policy ;;
    version) go chrome://version; shot version ;;
    sleep:*) sleep "${p#sleep:}" ;;
    key:*) xdotool key --clearmodifiers "${p#key:}"; sleep 1.5 ;;
    click:*) xy="${p#click:}"; xdotool mousemove "${xy%x*}" "${xy#*x}" click 1; sleep 1.5 ;;
    type:*) xdotool type --delay 12 "${p#type:}"; sleep 0.5 ;;
    shot:*) shot "${p#shot:}" ;;
    hook:*) [ -n "${SHOTS_HOOK:-}" ] && "$SHOTS_HOOK" "${p#hook:}" "$out" ;;
    *=*) go "${p#*=}" 5; shot "${p%%=*}" ;;
  esac
done
xprop -id "$(xdotool getactivewindow)" WM_CLASS _NET_WM_NAME > "$out/window.txt" 2>&1
kill "$pid" 2>/dev/null; for _ in $(seq 40); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
kill -9 "$pid" 2>/dev/null
exit 0
