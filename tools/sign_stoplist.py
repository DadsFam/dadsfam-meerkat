#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Changes and signs DadsFam's stop list, updates/stoplist.json (see app/dadsfam_meerkat/stoplist.py).

    python3 -I tools/sign_stoplist.py PRIVATE_KEY [--engine TAG]... [--ublock VERSION]... [--layer VERSION]...
                                       [--top TAG_OR_VERSION]... [--allow TAG_OR_VERSION]... [--note WORDS]
    python3 -I tools/sign_stoplist.py PRIVATE_KEY --resign

Every run raises the serial number by one (computers refuse a list with a lower number than one they have seen),
writes updates/stoplist.json and signs it into updates/stoplist.json.sig with Meerkat's release key. Publish both
files together, in the public repository's main branch. --resign changes nothing in the list and only signs it again
(after the release key was replaced, before anything was published).

An engine is named by its Chromium build, the Linux tag: 159.0.8154.112-1 stops that build on Linux and on Windows
(whose tags add a number of their own, 159.0.8154.112-1.1). A bare 159.0.8154.112 stops every build of that version.

--top doesn't stop an engine: it is used with its own top bar and menu instead of DadsFam's, for when DadsFam's turn out
to be broken on it. Besides the names above it takes a whole Chromium version (159) and "all". --allow takes it back.

Sign on DadsFam's own computer only, never inside a container: the private key lives outside every folder a container
mounts.
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sign_release import sign_file  # noqa: E402

PATH = os.path.join(ROOT, "updates", "stoplist.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("private_key")
    ap.add_argument("--engine", action="append", default=[])
    ap.add_argument("--ublock", action="append", default=[])
    ap.add_argument("--layer", action="append", default=[])
    ap.add_argument("--top", action="append", default=[], help="give this engine its own top bar back")
    ap.add_argument("--allow", action="append", default=[], help="take a version off the list again")
    ap.add_argument("--note")
    ap.add_argument("--resign", action="store_true", help="sign the list as it is, without changing it")
    ap.add_argument("--public", default=os.path.join(ROOT, "packaging", "release-key.pem"))
    a = ap.parse_args()
    obj = {"product": "dadsfam-meerkat", "serial": 0, "engine": [], "ublock": [], "layer": [], "top": [], "note": ""}
    if os.path.exists(PATH):
        with open(PATH, encoding="utf-8") as f:
            obj.update(json.load(f))
    if a.resign:
        if a.engine or a.ublock or a.layer or a.top or a.allow or a.note is not None:
            sys.exit("--resign changes nothing; leave out the other options")
        if not os.path.exists(PATH):
            sys.exit(f"there is no {PATH} to sign again")
    else:
        for k in ("engine", "ublock", "layer", "top"):
            obj[k] = sorted((set(obj[k]) | set(getattr(a, k))) - set(a.allow))
        obj["serial"] += 1
        obj["issued"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if a.note is not None:
            obj["note"] = a.note
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        with open(PATH, "w", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, indent=1, ensure_ascii=False)
            f.write("\n")
    with open(a.public, "rb") as f:
        public = f.read()
    keyid = sign_file(PATH, a.private_key, public, PATH + ".sig")
    print(f"stop list number {obj['serial']} signed with key {keyid}")


if __name__ == "__main__":
    main()
