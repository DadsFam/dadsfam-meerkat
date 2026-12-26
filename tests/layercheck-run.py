#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Runs DadsFam Meerkat's layer test (app/dadsfam_meerkat/layercheck.py) on an installed Meerkat, for the tests.

    python3 -I tests/layercheck-run.py [ENGINE_PROGRAM] [--extra=SWITCH ...] [--ublock=FOLDER] [--root=FOLDER]

By default it tests /opt/dadsfam-meerkat/chrome with the extensions, first preferences and policies installed with it.
--extra adds a switch to the engine's command line (to make an engine that refuses the layer, for example);
--ublock uses another uBlock Origin folder; --root names another test tree than /opt/dadsfam-meerkat. It prints what the test found and ends with exit 0 when the layer works."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
from dadsfam_meerkat import layercheck, top  # noqa: E402


def main(argv):
    root, exe, extra, ublock = "/opt/dadsfam-meerkat", None, [], None
    for a in argv[1:]:
        if a.startswith("--extra="):
            extra.append(a[len("--extra="):])
        elif a.startswith("--ublock="):
            ublock = a[len("--ublock="):]
        elif a.startswith("--root="):
            root = a[len("--root="):]
        else:
            exe = a
    exe = exe or os.path.join(root, "chrome")
    with open(os.path.join(root, "meerkat.json"), encoding="utf-8") as f:
        ids = json.load(f)["extensions"]
    ext = {"meerkat": f"{root}/extensions/meerkat", "look": f"{root}/extensions/look",
           "ublock": ublock or f"{root}/extensions/ublock", "menu": f"{root}/extensions/menu"}
    policies = layercheck.read_policies("/etc/dadsfam-meerkat/managed/dadsfam-meerkat.json",
                                        "/etc/dadsfam-meerkat/recommended/dadsfam-meerkat.json")
    notes = []
    t = time.monotonic()
    ok, words = layercheck.check(exe, ext, {k: ids[k] for k in ("meerkat", "look", "menu") if k in ids}, policies,
                                 first_prefs=f"{root}/first-preferences.json", extra=extra, probe=notes.append, pages=True,
                                 top=top.FEATURES if "menu" in ids else None)
    print(json.dumps({"ok": ok, "words": words, "seconds": round(time.monotonic() - t, 1),
                      "notes": notes}, indent=1, default=str)[:3000])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
