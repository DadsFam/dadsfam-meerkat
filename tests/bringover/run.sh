#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Bringing things over from DadsFam Browser, in throwaway containers without a network, one for each kind of old profile
# at the same time (see run.py):   tests/bringover/run.sh RELEASE_FOLDER OLD_PROFILES ENGINE OUT [KINDS]
# OLD_PROFILES comes from make_old.py; ENGINE is an unpacked ungoogled-chromium; OUT is a new folder.
# EDGE=FOLDER is Microsoft Edge itself (opt/microsoft/msedge out of its .deb), for the kinds that start with an Edge.
set -uo pipefail
rel="$(realpath "$1")" old="$(realpath "$2")" engine="$(realpath "$3")" kinds="${5:-plain open primary none edge portal both nokey pwonly}" edge="$(realpath "${EDGE:?EDGE is the folder of an unpacked Microsoft Edge}")"
mkdir "$4" || exit 2
out="$(realpath "$4")" src="$(cd "$(dirname "$0")/../.." && pwd)" pids=() bad=0
podman image exists localhost/meerkat-bring || podman build -q -t localhost/meerkat-bring -f "$src/tests/containers/bringover.Containerfile" "$src/tests/containers"
n=0
for k in $kinds; do
  n=$((n + 1)); [ $((n % 4)) = 1 ] && [ $n -gt 1 ] && for p in "${pids[@]}"; do wait "$p" || bad=1; done && pids=()     # four at a time
  mkdir "$out/$k"
  podman run --rm --init --network=none --cpus=4 --shm-size=1g --name "meerkat-bring-$k-$$" -v "$src:/src:ro,z" -v "$rel:/rel:ro,z" -v "$old:/old:ro,z" \
    -v "$engine:/engine:ro,z" -v "$edge:/edge:ro,z" -v "$out/$k:/out:z" localhost/meerkat-bring python3 -B /src/tests/bringover/run.py "$k" >"$out/$k/run.txt" 2>&1 &
  pids+=($!)
done
for p in "${pids[@]}"; do wait "$p" || bad=1; done
for k in $kinds; do echo "== $k"; cat "$out/$k/run.txt"; done
exit $bad
