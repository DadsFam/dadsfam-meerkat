#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Private windows and the Shield, in the test container (tests/private-run.sh starts it on a private screen):

    python3 -I tests/private-check.py LAUNCHER PROFILE TEST_PORT OUT

A new profile, the local Shield test page (tests/shield-page) in a private window:
  1. the Shield blocks there (the page counts what never reached the test server);
  2. "off for this site" in that private window really lets the page's adverts through there, and only there: the same
     page in a normal window is still blocked, and uBlock Origin's saved trusted list doesn't name the site;
  3. nothing from the private window is written down: Meerkat's stored numbers and names are the same before and after;
  4. a new private window, after the first was closed, is blocked again (the switch lasted only as long as it).
Private windows are opened empty and then sent to the page, as the rail's button does: uBlock Origin's copy for private
windows only starts with the first private window, and a page opened together with it is filtered only when the bridge
loads it again (README, "Private windows").
Prints one line per check and writes OUT/private-check.json. Exit 0 when every check passes."""
import json
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdp  # noqa: E402

LAUNCHER, PROFILE, TEST_PORT, OUT = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
DBG = 9341
PAGE = f"http://127.0.0.1:{TEST_PORT}/"
UBO = "fkgkibajhfbepljeaefdnfnegdcjomkh"
results = []


def check(what, ok, detail=""):
    results.append({"test": what, "ok": bool(ok), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'}  private: {what}  {detail}", flush=True)


def meerkat_id():
    """Meerkat's id from the starter's folder (meerkat.json), once its worker runs. The engine has a built-in worker
    that is also called background.js (admccjkmockfdflocgggjfgdacdodkdf), so the name alone doesn't say which is ours."""
    try:
        with open(os.path.join(os.path.dirname(os.path.realpath(LAUNCHER)), "meerkat.json")) as f:
            want = json.load(f)["extensions"]["meerkat"]
    except (OSError, ValueError, KeyError):
        want = "gcoddafgjllbchdobjffmkpfhhnkmolf"
    for t in cdp.targets(DBG):
        if t.get("type") == "service_worker" and t.get("url", "") == f"chrome-extension://{want}/background.js":
            return want
    return None


def worker(expression):
    return cdp.evaluate(DBG, f"chrome-extension://{MEERKAT}/background.js", expression, wait=30)


def page_says(tab_id, wait=40):
    """The test page's verdict in a tab ("17 of 17 blocked"), read with the tab's title."""
    end = time.time() + wait
    title = ""
    while time.time() < end:
        title = worker(f"chrome.tabs.get({tab_id}).then(t => t.title, () => '')") or ""
        if " of " in title and "blocked" in title:
            return title
        time.sleep(1)
    return title


def blocked_count(title):
    try:
        return int(title.split(": ")[1].split(" of ")[0])
    except (IndexError, ValueError):
        return -1


def stored():
    return worker("chrome.storage.local.get(null).then(v => Object.fromEntries(Object.entries(v)"
                  ".filter(([k]) => k == 'days' || k.startsWith('names'))))")


def open_tab(private, url=PAGE):
    """A new window (private or not) with url; its tab's id."""
    w = worker(f"chrome.windows.create({{incognito: {'true' if private else 'false'}, url: {json.dumps(url)}}})"
               ".then(w => ({id: w.id, tab: w.tabs[0].id, incognito: w.incognito}))")
    return w


browser = subprocess.Popen([LAUNCHER, f"--user-data-dir={PROFILE}", "--no-default-browser-check", "--start-maximized",
                            f"--host-resolver-rules=MAP * 127.0.0.1:{TEST_PORT}, EXCLUDE localhost, EXCLUDE 127.0.0.1",
                            "--ignore-certificate-errors", f"--remote-debugging-port={DBG}", "about:blank"],
                           stdout=open(os.path.join(OUT, "browser.log"), "ab"), stderr=subprocess.STDOUT,
                           env=dict(os.environ, DADSFAM_MEERKAT_NO_WATCH="1"))
try:
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{DBG}/json/version", timeout=2).read()
            break
        except OSError:
            time.sleep(0.5)
    MEERKAT = None
    for _ in range(60):
        MEERKAT = meerkat_id()
        if MEERKAT:
            break
        time.sleep(0.5)
    time.sleep(8)                                    # uBlock Origin's first start, with its one restart for the policy
    before = stored()

    # 1. a private window: the Shield blocks there (opened empty first, as the rail's button does: uBlock Origin's copy
    # for private windows starts with the first private window, and a page that opens with it is only filtered when
    # the bridge loads it again)
    w1 = open_tab(True, "about:blank")
    time.sleep(6)
    worker(f"chrome.tabs.update({w1['tab']}, {{url: {json.dumps(PAGE)}}})")
    first = page_says(w1["tab"])
    check("the Shield blocks in a private window", w1["incognito"] and blocked_count(first) >= 15, f"{w1}: {first!r}")

    # 2. off for this site, in the private window
    panel = f"chrome-extension://{MEERKAT}/report.html"
    worker(f"chrome.tabs.create({{url: {json.dumps(panel)}, active: false}}).then(t => t.id)")
    time.sleep(2)
    answer = cdp.evaluate(DBG, panel, f"chrome.runtime.sendMessage({{what: 'setSite', tabId: {w1['tab']}, "
                                      f"url: {json.dumps(PAGE)}, off: true}})", wait=30)
    worker(f"chrome.tabs.reload({w1['tab']})")
    time.sleep(2)
    off = page_says(w1["tab"])
    state = cdp.evaluate(DBG, panel, f"chrome.storage.session.get('tab:{w1['tab']}').then(v => v['tab:{w1['tab']}'] || {{}})"
                                     ".then(t => ({off: t.off, site: t.site}))")
    check("\"off for this site\" in a private window lets the page through there",
          (answer or {}).get("ok") and ((answer or {}).get("value") or {}).get("private") is True
          and 0 <= blocked_count(off) <= 2 and state.get("off") is True, f"answer {answer}; page {off!r}; tab state {state}")

    # 3. nothing from the private window written down
    worker(f"chrome.windows.remove({w1['id']})")
    time.sleep(13)                                   # Meerkat writes its numbers at most every 10 seconds
    after = stored()
    check("nothing from the private window is written down", after == before,
          f"stored before {json.dumps(before)[:200]}, after {json.dumps(after)[:200]}")

    # 4. a normal window: still blocked, and uBlock's saved trusted list doesn't name the site
    w2 = open_tab(False)
    normal = page_says(w2["tab"])
    saved = cdp.evaluate(DBG, f"chrome-extension://{UBO}/background.html",
                         "new Promise(ok => chrome.storage.local.get('netWhitelist', v => ok(v.netWhitelist || [])))")
    check("the switch was for the private window only: a normal window still blocks the page, and uBlock's saved "
          "trusted list doesn't name it", blocked_count(normal) >= 15 and "127.0.0.1" not in json.dumps(saved),
          f"normal window {normal!r}; saved trusted list {saved}")
    worker(f"chrome.windows.remove({w2['id']})")
    time.sleep(13)
    before2 = stored()

    # 5. a new private window starts blocked again, and is forgotten too
    w3 = open_tab(True, "about:blank")
    time.sleep(6)
    worker(f"chrome.tabs.update({w3['tab']}, {{url: {json.dumps(PAGE)}}})")
    again = page_says(w3["tab"])
    check("a new private window is blocked again (the switch ended with the private windows)",
          blocked_count(again) >= 15, f"{again!r}")
    worker(f"chrome.windows.remove({w3['id']})")
    time.sleep(13)
    after2 = stored()
    check("nothing from the second private window is written down either, while the normal window's blocks were",
          bool(before2) and after2 == before2, f"stored {json.dumps(before2)[:200]}")
except SystemExit as e:
    check("the test ran", False, str(e))
finally:
    try:
        cdp.evaluate(DBG, "background.js", "chrome.windows.getAll().then(ws => Promise.all(ws.map(w => chrome.windows.remove(w.id))))", wait=5)
    except BaseException:  # noqa: BLE001
        pass
    try:
        browser.wait(15)
    except subprocess.TimeoutExpired:
        browser.kill()
        browser.wait()
    with open(os.path.join(OUT, "private-check.json"), "w") as f:
        json.dump(results, f, indent=1)
sys.exit(0 if results and all(r["ok"] for r in results) else 1)
