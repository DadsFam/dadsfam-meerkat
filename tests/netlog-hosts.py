#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Every host name in a Chromium net log: names looked up, and the addresses of requests started.
    python3 -I tests/netlog-hosts.py netlog.json
A log cut short (browser killed) is mended first."""
import json
import sys
import urllib.parse

text = open(sys.argv[1], encoding="utf-8", errors="replace").read().rstrip()
try:
    log = json.loads(text)
except ValueError:
    # the browser was stopped while writing: keep every whole event (one per line) and close the lists
    cut = text.rfind("},\n")
    log = json.loads(text[:cut + 1] + "]}")
types = {v: k for k, v in log["constants"]["logEventTypes"].items()}
looked, asked = {}, {}
for e in log.get("events", []):
    p, t = e.get("params") or {}, types.get(e.get("type"), "")
    if t.startswith("HOST_RESOLVER") and isinstance(p.get("host"), str):
        h = p["host"]
        h = urllib.parse.urlsplit(h).hostname or h if "://" in h else h.split(":")[0]
        looked[h] = looked.get(h, 0) + 1
    if t == "URL_REQUEST_START_JOB" and isinstance(p.get("url"), str):
        u = urllib.parse.urlsplit(p["url"])
        if u.scheme in ("http", "https", "ws", "wss"):
            key = f"{u.scheme}://{u.hostname}"
            asked[key] = asked.get(key, 0) + 1
print("-- looked up:")
for h, n in sorted(looked.items(), key=lambda x: -x[1]):
    print(f"{n:6} {h}")
print("-- requests started:")
for h, n in sorted(asked.items(), key=lambda x: -x[1]):
    print(f"{n:6} {h}")
