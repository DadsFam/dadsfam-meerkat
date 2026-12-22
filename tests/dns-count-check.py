#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Does the Shield count only real Shield DNS blocks? In the test container, on a private screen:

    tests/screen.sh 1440x900 python3 -I tests/dns-count-check.py LAUNCHER PROFILE OUT

A new profile opens a page whose name doesn't exist (no-such-name.invalid), and the engine tries it again by itself:
that is a dead address, not a block, so nothing may be counted (the first 1.0.0 build counted every failed lookup, and
each of the engine's own retries again). Prints one line per check and writes OUT/dns-count-check.json."""
import json
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdp  # noqa: E402

LAUNCHER, PROFILE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
DBG = 9344
results = []


def check(what, ok, detail=""):
    results.append({"test": what, "ok": bool(ok), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'}  dns count: {what}  {detail}", flush=True)


with open(os.path.join(os.path.dirname(os.path.realpath(LAUNCHER)), "meerkat.json")) as f:
    MEERKAT = json.load(f)["extensions"]["meerkat"]
WORKER = f"chrome-extension://{MEERKAT}/background.js"
os.makedirs(OUT, exist_ok=True)
browser = subprocess.Popen([LAUNCHER, f"--user-data-dir={PROFILE}", "--no-default-browser-check",
                            f"--remote-debugging-port={DBG}", "about:blank"],
                           stdout=open(os.path.join(OUT, "browser.log"), "ab"), stderr=subprocess.STDOUT,
                           env=dict(os.environ, DADSFAM_MEERKAT_NO_WATCH="1"))
try:
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{DBG}/json/version", timeout=2).read()
            break
        except OSError:
            time.sleep(0.5)
    time.sleep(10)
    tab = cdp.evaluate(DBG, WORKER, "chrome.tabs.create({url: 'http://no-such-name.invalid/'}).then(t => t.id)", wait=30)
    time.sleep(4)
    cdp.evaluate(DBG, WORKER, f"chrome.tabs.reload({tab})")             # tried again, as the engine does by itself
    time.sleep(4)
    title = cdp.evaluate(DBG, WORKER, f"chrome.tabs.get({tab}).then(t => t.url + ' | ' + t.title)")
    time.sleep(12)                                                       # the counts are written at most every 10 s
    days = cdp.evaluate(DBG, WORKER, "chrome.storage.local.get('days').then(v => v.days || {})")
    live = cdp.evaluate(DBG, WORKER, f"chrome.storage.session.get('tab:{tab}').then(v => (v['tab:{tab}'] || {{}}).live || [])")
    total = sum(sum(v for k, v in d.items() if isinstance(v, int)) for d in (days or {}).values())
    check("a page whose name doesn't exist is not counted as a block, nor its retry",
          total == 0 and not live, f"tab {title!r}; stored days {days}; tab's list {live}")
except SystemExit as e:
    check("the test ran", False, str(e))
finally:
    browser.terminate()
    try:
        browser.wait(15)
    except subprocess.TimeoutExpired:
        browser.kill()
        browser.wait()
    with open(os.path.join(OUT, "dns-count-check.json"), "w") as f:
        json.dump(results, f, indent=1)
sys.exit(0 if results and all(r["ok"] for r in results) else 1)
