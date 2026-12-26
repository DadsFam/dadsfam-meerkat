#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Lays out DadsFam Meerkat for Linux as it goes on the computer, for the RPM and the Arch package.

    python3 -I packaging/stage.py LAYER STAGE KIND        KIND: rpm or pacman

LAYER is the folder tools/build.py --layer-only made (OUT/layer). STAGE must not exist yet. What goes where:

  /usr/bin/dadsfam-meerkat                       the starter
  /usr/lib/dadsfam-meerkat/                      the updater (app/), the layer, VERSION, the release key's public half
  /usr/libexec/dadsfam-meerkat/install-update    installs a checked DadsFam update (pkexec, polkit rule below)
  /usr/libexec/dadsfam-meerkat/bring-host        brings things over from DadsFam Browser, for Meerkat's own page
  /usr/libexec/dadsfam-meerkat/remove-user-data  removes people's downloaded engines when the package is removed
  /etc/dadsfam-meerkat/{managed,recommended}/    DadsFam's policies, read by Meerkat's engines only
  /usr/share/applications, icons, metainfo, polkit-1/actions, licenses

No engine: every person's engine is downloaded and checked in their own folder (~/.local/share/dadsfam-meerkat).
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def put(src, dest, mode=0o644):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copyfile(src, dest)
    os.chmod(dest, mode)


def tree(src, dest):
    for top, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(files):
            if f.endswith(".pyc"):
                continue
            s = os.path.join(top, f)
            if os.path.islink(s):
                sys.exit(f"{s}: links aren't expected here")
            put(s, os.path.join(dest, os.path.relpath(s, src)))


def main(argv):
    if len(argv) != 4 or argv[3] not in ("rpm", "pacman"):
        print(__doc__.strip())
        return 2
    layer, stage, kind = argv[1:]
    if os.path.exists(stage):
        sys.exit(f"{stage} exists already")
    lib = os.path.join(stage, "usr/lib/dadsfam-meerkat")
    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as f:
        version = f.read().strip()
    put(os.path.join(ROOT, "linux/dadsfam-meerkat"), os.path.join(stage, "usr/bin/dadsfam-meerkat"), 0o755)
    tree(os.path.join(ROOT, "app"), os.path.join(lib, "app"))
    tree(layer, os.path.join(lib, "layer"))
    for d in ("managed", "recommended"):
        put(os.path.join(layer, "policies", d, "dadsfam-meerkat.json"), os.path.join(stage, "etc/dadsfam-meerkat", d, "dadsfam-meerkat.json"))
    put(os.path.join(ROOT, "packaging/release-key.pem"), os.path.join(lib, "release-key.pem"))
    for n in ("stoplist.json", "stoplist.json.sig"):              # DadsFam's signed stop list, for when GitHub has none
        put(os.path.join(ROOT, "updates", n), os.path.join(lib, n))
    for name, text in (("VERSION", version), ("PACKAGE", kind)):
        with open(os.path.join(lib, name), "w", encoding="ascii") as f:
            f.write(text + "\n")
    for helper in ("install-update", "remove-user-data", "bring-host"):
        put(os.path.join(ROOT, "linux", helper), os.path.join(stage, "usr/libexec/dadsfam-meerkat", helper), 0o755)
    put(os.path.join(ROOT, "linux/dadsfam-meerkat.desktop"), os.path.join(stage, "usr/share/applications/dadsfam-meerkat.desktop"))
    put(os.path.join(ROOT, "linux/za.co.dadsfam.meerkat.metainfo.xml"), os.path.join(stage, "usr/share/metainfo/za.co.dadsfam.meerkat.metainfo.xml"))
    put(os.path.join(ROOT, "linux/za.co.dadsfam.meerkat.policy"), os.path.join(stage, "usr/share/polkit-1/actions/za.co.dadsfam.meerkat.policy"))
    for n in (16, 24, 32, 48, 64, 128, 256, 512):
        put(os.path.join(layer, "pictures", f"meerkat-{n}.png"), os.path.join(stage, f"usr/share/icons/hicolor/{n}x{n}/apps/dadsfam-meerkat.png"))
    put(os.path.join(layer, "pictures", "logo.svg"), os.path.join(stage, "usr/share/icons/hicolor/scalable/apps/dadsfam-meerkat.svg"))
    for n in ("LICENSE", "NOTICE.txt"):
        put(os.path.join(ROOT, n), os.path.join(stage, "usr/share/licenses/dadsfam-meerkat", n))
    print(stage)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
