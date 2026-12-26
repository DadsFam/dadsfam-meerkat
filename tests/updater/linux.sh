#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# The updater tests with the real packages in a throwaway container (see run.py for what is tested).
#   tests/updater/linux.sh fedora|arch RELEASE_FOLDER [NEWER_RELEASE]
# Needs the real engine archives 159.0.8154.107-1 and .112-1 and the saved GitHub records in the work folder
# (../dadsfam-meerkat-work/dl). Results go to ../dadsfam-meerkat-work/upd/test-DISTRO-TIME/results.json.
set -euo pipefail
distro="$1" rel="$(realpath "$2")" next="${3:+$(realpath "$3")}"
src="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(dirname "$src")/dadsfam-meerkat-work"
out="$work/upd/test-$distro-$(date +%m%d-%H%M%S)-$$"
mkdir -p "$out"
image="localhost/meerkat-upd-$distro"
podman image exists "$image" || podman build -q -t "$image" -f "$src/tests/containers/$distro.Containerfile" "$src/tests/containers"
args=(--rm --name "meerkat-upd-$distro-test-$$" --cpus=4 --shm-size=1g)
for h in api.github.com github.com raw.githubusercontent.com objects.githubusercontent.com \
         release-assets.githubusercontent.com codeload.github.com; do
  args+=(--add-host "$h:127.0.0.1")
done
for tag in 159.0.8154.107-1 159.0.8154.112-1; do
  f="ungoogled-chromium-$tag-x86_64_linux.tar.xz"
  args+=(-v "$work/dl/engine-$tag/$f:/engines/$f:ro,z")
done
args+=(-v "$src:/src:ro,z" -v "$rel:/rel:ro,z" -v "$work/dl/probe-153845:/probe:ro,z" -v "$out:/out:z")
[ -n "$next" ] && args+=(-v "$next:/next:ro,z")
[ -n "${ONLY_GO_BACK:-}" ] && args+=(-e ONLY_GO_BACK=1)
[ -n "${ONLY_UPDATE:-}" ] && args+=(-e ONLY_UPDATE=1 -e "VIA=${VIA:-}")
[ -n "${OVERLAY_APP:-}" ] && args+=(-e OVERLAY_APP=1)
for d in "$work"/dl/ubo-*; do args+=(-v "$d:/dl/${d##*/}:ro,z"); done
podman run "${args[@]}" "$image" python3 -I -B /src/tests/updater/run.py "$distro" 2>&1 | tee "$out/run.txt"
echo "results: $out/results.json"
