#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""How long the updater's own steps take on a small computer: run it in a container held to 2 cores.

    podman run --rm --cpus=2 --network=none -v SRC:/src:ro,z -v WORK:/work:z localhost/meerkat-upd-build \\
        python3 -I -B /src/tests/updater/layer_time.py /work/layer /work/archive.tar.xz [RUNS]

Times, with the updater's own code: unpacking ungoogled-chromium's archive (once), then RUNS times the whole layer
(DadsFam's words in every language, pictures, the policy place, the three extensions with uBlock Origin from its
signed CRX) on a fresh folder of hard links, as a first start and every engine update do; and the quick rebuild after a
DadsFam or uBlock Origin update (layer.clone + layer again)."""
import os
import shutil
import statistics
import sys
import tempfile
import time

sys.path.insert(0, "/src/app")
from dadsfam_meerkat import engine, layer  # noqa: E402


def main(argv):
    lay_dir, archive = argv[1], argv[2]
    runs = int(argv[3]) if len(argv) > 3 else 3
    lay = layer.Layer(lay_dir)
    crx = lay.bundled_ublock()
    print(f"cores this container may use: {len(os.sched_getaffinity(0))} visible, "
          f"limit {open('/sys/fs/cgroup/cpu.max').read().split()[0] if os.path.exists('/sys/fs/cgroup/cpu.max') else '?'}")
    with tempfile.TemporaryDirectory(dir="/work") as tmp:
        base = os.path.join(tmp, "unpacked")
        t = time.monotonic()
        engine.unpack(archive, base, "linux")
        print(f"unpack {os.path.getsize(archive) / 1e6:.0f} MB archive: {time.monotonic() - t:.1f} s")
        took = []
        for i in range(runs):
            e = os.path.join(tmp, f"e{i}")
            shutil.copytree(base, e, copy_function=os.link)
            t = time.monotonic()
            info = layer.apply(e, "linux", lay, "full", crx, {"engine": "timing"}, lambda s: None)
            took.append(time.monotonic() - t)
            print(f"layer, run {i + 1}: {took[-1]:.1f} s (level {info['level']})")
        print(f"layer: fastest {min(took):.1f} s, median {statistics.median(took):.1f} s, slowest {max(took):.1f} s")
        t = time.monotonic()
        c = layer.clone(os.path.join(tmp, "e0"), os.path.join(tmp, "again"))
        layer.apply(c, "linux", lay, "full", crx, {"engine": "timing"}, lambda s: None)
        print(f"rebuild after a DadsFam or uBlock Origin update (clone + layer): {time.monotonic() - t:.1f} s")


if __name__ == "__main__":
    main(sys.argv)
