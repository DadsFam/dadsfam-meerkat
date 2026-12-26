#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# DadsFam Meerkat's Windows parts under Wine, in a throwaway container (see run.py).
#   tests/wine/wine.sh RELEASE_FOLDER [NEWER_RELEASE]
#   ONLY_UPDATE=1: only the way from one release to the newer one. OLD=FOLDER: made-up DadsFam Browser profiles
#   (tests/bringover/make_old.py), to bring things over from, and in "edge" a made-up
#   Microsoft Edge profile (what tests/bringover/run.sh leaves in OUT/edge/edge-profile); ONLY_BRING=1: only that.
set -euo pipefail
rel="$(realpath "$1")" next="${2:+$(realpath "$2")}"
src="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(dirname "$src")/dadsfam-meerkat-work"
out="$work/upd/test-wine-$(date +%m%d-%H%M%S)-$$"
mkdir -p "$out"
image=localhost/meerkat-upd-wine
podman image exists "$image" || podman build -q -t "$image" -f "$src/tests/containers/wine.Containerfile" "$src/tests/containers"
args=(--rm --name "meerkat-upd-wine-test-$$" --cpus=4 --shm-size=1g)
for h in api.github.com github.com raw.githubusercontent.com objects.githubusercontent.com \
         release-assets.githubusercontent.com codeload.github.com; do
  args+=(--add-host "$h:127.0.0.1")
done
zip="ungoogled-chromium_159.0.8154.58-1.1_windows_x64.zip"
args+=(-v "$src:/src:ro,z" -v "$rel:/rel:ro,z" -v "$work/dl/probe-153845:/probe:ro,z" -v "$out:/out:z"
       -v "$work/dl/engine-win-159.0.8154.58-1.1/$zip:/engine/$zip:ro,z")
[ -n "$next" ] && args+=(-v "$next:/next:ro,z")
[ -n "${OLD:-}" ] && args+=(-v "$(realpath "$OLD"):/old:ro,z")
for v in ONLY_UPDATE ONLY_BRING; do [ -n "${!v:-}" ] && args+=(-e "$v=1"); done
for d in "$work"/dl/ubo-*; do args+=(-v "$d:/dl/${d##*/}:ro,z"); done
podman run "${args[@]}" "$image" python3 -I -B /src/tests/wine/run.py 2>&1 | tee "$out/run.txt"
echo "results: $out/results.json"
