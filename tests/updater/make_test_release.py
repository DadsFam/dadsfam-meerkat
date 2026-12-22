#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""A test layer update: this source as version 1.0.1 (nothing else changed), its RPM and Arch package built in the
build container, and SHA256SUMS signed here with Meerkat's real release key (the key stays on this computer).

    python3 -I tests/updater/make_test_release.py RELEASE_WORK OUT [--key KEY]

RELEASE_WORK is the work folder of a tools/release.py run made with --work DIR (it has the checked uBlock Origin, the
embedded Python and the unpacked engine)."""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "tools"))
import sign_release  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("release_work")
ap.add_argument("out")
ap.add_argument("--key", default=os.path.join(os.path.dirname(ROOT), "dadsfam-meerkat-keys", "release-ed25519.pem"))
ap.add_argument("--version", default="1.0.1")
a = ap.parse_args()
out = os.path.abspath(a.out)
if os.path.exists(out):
    sys.exit(f"{out} exists already")
src, work, pkgs = os.path.join(out, "src"), os.path.join(out, "work"), os.path.join(out, "pkgs")
shutil.copytree(ROOT, src, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
with open(os.path.join(src, "VERSION"), "w") as f:
    f.write(a.version + "\n")
os.makedirs(work)
os.makedirs(pkgs)
rw = os.path.abspath(a.release_work)
for d in os.listdir(rw):
    if d.startswith("dl-ublock-") or d.startswith("dl-python-"):      # with the embedded Python, the Windows one too
        shutil.copytree(os.path.join(rw, d), os.path.join(work, d))
subprocess.run(["cp", "-al", os.path.join(rw, "engine"), os.path.join(work, "engine")], check=True)
subprocess.run(["podman", "run", "--rm", "--cpus=4", "--network=none", "--name", "meerkat-upd-testrel",
                "-v", f"{src}:/src:ro,z", "-v", f"{out}:/out:z", "localhost/meerkat-upd-build",
                "python3", "-I", "/src/tools/release.py", "/out/pkgs", "--inside", "/out/work"], check=True)
sign_release.main([pkgs, a.key])
print(f"test release {a.version} in {pkgs}")
