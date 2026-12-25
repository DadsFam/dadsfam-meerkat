#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""An administrator's own policy file next to DadsFam's (/etc/dadsfam-meerkat/managed/local.json) can't make an engine
fail DadsFam's start test: the test runs with only DadsFam's own policy files (selftest.py, layercheck.Isolation).
Where that can't be arranged, a failure with such a file in place names it, and the updater holds the engine without
counting it against it.

    python3 -I tests/admin-policies-check.py LAYER_FOLDER [ENGINE_FOLDER] [TAG]

For DadsFam's test container, as a person who may write /etc/dadsfam-meerkat/managed (the test tree's own /etc). It
puts each lockdown in local.json in turn, runs the real start test, takes local.json away again, and ends with exit 0
when every case came out as it should."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
from dadsfam_meerkat import layercheck, selftest  # noqa: E402

LOCAL = "/etc/dadsfam-meerkat/managed/local.json"
CASES = [
    ("nothing added", None),
    ("Shield DNS off, the one-line way", {"DnsOverHttpsMode": "off"}),
    ("Shield DNS off, the right way", {"DnsOverHttpsMode": "off", "DnsOverHttpsTemplates": ""}),
    ("developer tools off", {"DeveloperToolsAvailability": 2}),
    ("chrome://extensions blocked", {"URLBlocklist": ["chrome://extensions"]}),
    ("remote debugging off", {"RemoteDebuggingAllowed": False}),
    ("private windows only", {"IncognitoModeAvailability": 2}),
]


def main(argv):
    layer_dir = argv[1]
    folder = argv[2] if len(argv) > 2 else "/opt/dadsfam-meerkat"
    tag = argv[3] if len(argv) > 3 else json.load(open(os.path.join(folder, "meerkat-engine.json")))["engine"]
    results, bad = [], 0
    if os.path.exists(LOCAL):
        raise SystemExit(f"{LOCAL} is there already; this test puts its own there")
    try:
        for isolated in (True, False):
            if not isolated:
                # as on a computer without unprivileged user namespaces: the test reads /etc/dadsfam-meerkat as it is
                layercheck.Isolation.__init__ = lambda self, layer_dir: setattr(self, "prefix", None) or setattr(
                    self, "folder", None)
            for name, local in CASES:
                if not isolated and name not in ("nothing added", "Shield DNS off, the one-line way",
                                                 "developer tools off"):
                    continue
                if local is None:
                    if os.path.exists(LOCAL):
                        os.unlink(LOCAL)
                else:
                    with open(LOCAL, "w", encoding="utf-8") as f:
                        json.dump(local, f)
                t = time.monotonic()
                ok, words = selftest.run(folder, "linux", tag, layer_dir=layer_dir)
                took = round(time.monotonic() - t, 1)
                if isolated:
                    good = ok                                        # nothing an administrator adds can fail it
                elif local is None:
                    good = ok
                else:
                    # not kept apart: a pass is fine; a failure must name the file, so that it isn't held against
                    # the engine (selftest.ADMIN)
                    good = ok or (words.startswith(selftest.ADMIN) and LOCAL in words)
                bad += not good
                results.append({"isolated": isolated, "case": name, "local.json": local, "ok": ok, "words": words[:300],
                                "seconds": took, "as it should": good})
                print(json.dumps(results[-1]), flush=True)
    finally:
        if os.path.exists(LOCAL):
            os.unlink(LOCAL)
    print("PASS" if not bad else f"FAIL ({bad} cases)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
