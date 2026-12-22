#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# DadsFam Meerkat on Wayland at 1x and 2x, and on X11 at 2x. Inside the test container (it needs sway and grim):
#   tests/wayland-run.sh OUT [LAUNCHER]
# Wayland: a sway with no screen of its own (headless) and no X server at all (no DISPLAY, Xwayland off), so the
# browser can only draw itself the Wayland way. It is started as the starter starts it (--ozone-platform-hint=auto).
# The pictures are taken by grim at the screen's real size, so at 2x every letter has four times the dots; sway's own
# list of windows says which program each window belongs to (app_id).
# X11 2x: the same browser told to draw at 2x (--force-device-scale-factor=2) on a 2880x1800 private X screen.
out="$1" launcher="${2:-/opt/dadsfam-meerkat/dadsfam-meerkat}" here="$(cd "$(dirname "$0")" && pwd)"
rm -rf "$out" && mkdir -p "$out"
flags=(--no-first-run --no-default-browser-check --password-store=basic "--host-resolver-rules=MAP * ~NOTFOUND")
export XDG_RUNTIME_DIR=/tmp/wayland-run
for scale in 1 2; do
  rm -rf "$XDG_RUNTIME_DIR" "/tmp/wayland-profile-$scale" && mkdir -m 700 "$XDG_RUNTIME_DIR"
  printf 'output HEADLESS-1 resolution %sx%s scale %s\nxwayland disable\ndefault_border none\n' \
    $((1440 * scale)) $((900 * scale)) "$scale" > "$XDG_RUNTIME_DIR/sway.conf"
  # Fedora's sway carries a file capability (to raise its own priority) that a container won't grant, so a plain copy
  # of it, without the capability, is run
  cp "$(command -v sway)" "$XDG_RUNTIME_DIR/sway"
  env -u DISPLAY WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 \
    "$XDG_RUNTIME_DIR/sway" -c "$XDG_RUNTIME_DIR/sway.conf" >"$out/sway-$scale.log" 2>&1 & sway=$!
  for _ in $(seq 50); do ls "$XDG_RUNTIME_DIR" | grep -q '^wayland-[0-9]*$' && break; sleep 0.1; done
  export WAYLAND_DISPLAY; WAYLAND_DISPLAY=$(ls "$XDG_RUNTIME_DIR" | grep '^wayland-[0-9]*$' | head -1)
  env -u DISPLAY "$launcher" --user-data-dir="/tmp/wayland-profile-$scale" --ozone-platform-hint=auto "${flags[@]}" \
    >"$out/browser-$scale.log" 2>&1 & b=$!
  sleep 18
  grim "$out/wayland-${scale}x.png"
  SWAYSOCK=$(ls "$XDG_RUNTIME_DIR"/sway-ipc.*.sock | head -1) swaymsg -t get_tree | python3 -I -c 'import json,sys
def walk(n):
    if n.get("pid"): print(n.get("app_id"), n.get("shell"), n.get("pid"), n.get("name"), n["rect"]["width"], "x", n["rect"]["height"])
    for c in n.get("nodes", []) + n.get("floating_nodes", []): walk(c)
walk(json.load(sys.stdin))' > "$out/windows-$scale.txt"
  kill $b; for _ in $(seq 50); do kill -0 $b 2>/dev/null || break; sleep 0.1; done; kill -9 $b 2>/dev/null
  kill $sway; sleep 1
done
rm -rf /tmp/x11-profile-2
"$here/screen.sh" 2880x1800 bash -c '
  "$1" --user-data-dir=/tmp/x11-profile-2 --force-device-scale-factor=2 "${@:3}" >"$2/browser-x11-2.log" 2>&1 & b=$!
  sleep 18; import -window root "$2/x11-2x.png"; kill $b; sleep 2' _ "$launcher" "$out" "${flags[@]}"
for s in 1 2; do echo "Wayland ${s}x: $(cat "$out/windows-$s.txt")"; done
identify "$out"/*.png
