#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Compares what tests/shield-run.sh read from the browser with what it should be, and prints every check.

    python3 -I tests/shield-check.py OUT

Exit 0 when every check passes."""
import json
import os
import re
import subprocess
import sys

# the test page (tests/shield-page): what Shield must stop on it, by kind
EXPECT = {"advert": 5, "tracker": 4, "social": 3, "fingerprinter": 2, "cryptominer": 2, "scam": 1}


def main(argv):
    out = argv[1]

    def load(name):
        try:
            with open(os.path.join(out, name + ".json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError) as e:
            return {"_error": f"{name}: {e}"}

    results = []

    def check(what, ok, detail):
        results.append((what, bool(ok), detail))

    digits = lambda s: int(re.sub(r"[^0-9]", "", str(s)) or -1)  # noqa: E731
    first, off, on, scam = load("panel-first"), load("panel-off"), load("panel-on"), load("panel-scam")
    check("test page: 17 of 17 blocked", "17 of 17 blocked" in str(load("page-first")), load("page-first"))
    check("panel: exact counts by kind", first.get("kinds") == EXPECT, first.get("kinds"))
    check("panel: header", first.get("title") == "17 things stopped" and first.get("state") == "on",
          f"{first.get('state')}: {first.get('title')} / {first.get('text')}")
    live = first.get("live") or []
    kinds_live = {k: sum(1 for x in live if x.split(" ")[0] == k) for k in EXPECT}
    check("panel: live list has every stopped thing, with its kind", len(live) == 17 and kinds_live == EXPECT,
          f"{len(live)} rows {kinds_live}")
    check("site switch off: panel", off.get("toggle") == "false" and off.get("state") == "off",
          f"{off.get('state')}: {off.get('title')} / switch {off.get('toggle')}")
    check("site switch off: nothing blocked on the page", "0 of 17 blocked" in str(load("page-off")), load("page-off"))
    check("site switch on again: panel", on.get("toggle") == "true" and on.get("kinds") == EXPECT,
          f"{on.get('state')}: {on.get('title')} {on.get('kinds')}")
    check("site switch on again: 17 of 17 blocked", "17 of 17 blocked" in str(load("page-on")), load("page-on"))
    check("scam page: panel", scam.get("state") == "alert" and scam.get("title") == "Dangerous page stopped"
          and (scam.get("kinds") or {}).get("scam") == 1, f"{scam.get('state')}: {scam.get('title')} / {scam.get('text')}")
    s1, s2, start = load("storage-1"), load("storage-2"), load("start-2")
    total1 = sum((s1.get("counts") or {}).values())
    check("today's numbers kept after the browser is opened again", s1.get("counts") and s1 == s2,
          f"before {s1.get('counts')} after {s2.get('counts')}")
    check("start page shows today's number", digits(start.get("today")) == total1,
          f"start page {start.get('today')!r}, stored {total1}")
    u_off, u_removed = load("panel-ubo-off"), load("panel-ubo-removed")
    check("uBlock switched off: the switch-off worked", load("ubo-off-3") == "off", load("ubo-off-3"))
    check("uBlock switched off: panel says so", u_off.get("status") == "Shield needs a look"
          and any(c.startswith("ubo: bad") for c in u_off.get("checks") or []), f"{u_off.get('status')} {u_off.get('checks')}")
    check("uBlock switched off: back on at the next start", load("ubo-state-4") == "on", load("ubo-state-4"))
    check("uBlock removed: the removal worked", load("ubo-remove-5") == "asked" and load("ubo-state-5") == "missing",
          f"{load('ubo-remove-5')}, then {load('ubo-state-5')}")
    check("uBlock removed: panel says so", u_removed.get("status") == "Shield needs a look"
          and any(c.startswith("ubo: bad") for c in u_removed.get("checks") or []),
          f"{u_removed.get('status')} {u_removed.get('checks')}")
    check("uBlock removed: back at the next start", load("ubo-state-6") == "on", load("ubo-state-6"))

    # the toolbar button's colour, from the pictures: a few dots of the shield's top left, clear of the badge
    def button(picture):
        try:
            rgb = subprocess.run(["magick", os.path.join(out, picture), "-crop", "6x5+1287+57", "+repage", "-scale", "1x1!",
                                  "-format", "%[fx:int(255*r)],%[fx:int(255*g)],%[fx:int(255*b)]", "info:"],
                                 capture_output=True, text=True, timeout=30).stdout
            r, g, b = (int(x) for x in rgb.split(","))
        except (OSError, ValueError, subprocess.SubprocessError):
            return "unreadable"
        return ("red" if r > g + 60 and r > b + 60 else "green" if g > r + 60 and g > b + 20
                else "blue" if b > r + 80 and b > g + 80 else "grey" if max(r, g, b) - min(r, g, b) < 60 else f"other {r},{g},{b}")
    for picture, want, what in (("1/panel.png", "blue", "things stopped"), ("1/panel-off.png", "grey", "Shield off for the site"),
                                ("1/panel-scam.png", "red", "scam page stopped"), ("2/start.png", "green", "start page"),
                                ("3/panel-ubo-off.png", "grey", "uBlock Origin switched off"),
                                ("5/panel-ubo-removed.png", "grey", "uBlock Origin removed")):
        got = button(picture)
        check(f"toolbar button: {what}", got == want, f"{got} (should be {want})")

    report = load("report-7")
    spans = report.get("spans") or {}
    check("report: older days are there", (report.get("stored_days") or 0) >= 90, f"{report.get('stored_days')} days stored")
    for n in ("7", "30", "90"):
        s = spans.get(n) or {}
        want = s.get("want") or {}
        six = {k: v for k, v in want.items() if k != "other"}
        check(f"report, {n} days: counts by kind add up", s.get("shown") == six and s.get("title") == f"Last {n} days, by kind",
              f"{s.get('title')}: shown {s.get('shown')} want {six}")
        check(f"report, {n} days: chart and table have every day", s.get("rows") == int(n) and s.get("slots") == int(n),
              f"{s.get('rows')} table rows, {s.get('slots')} chart columns")
        check(f"report, {n} days: the 'others' line", (str(want.get("other")) in (s.get("other") or "")) == bool(want.get("other")),
              s.get("other"))
    kpi = report.get("kpi") or {}
    sums = {n: sum((spans.get(n) or {}).get("want", {}).values()) for n in ("7", "30", "90")}
    check("report: the 7, 30 and 90 day totals", kpi == {"week": sums["7"], "month": sums["30"], "ever": sums["90"]},
          f"shown {kpi} want {sums}")

    width = max(len(r[0]) for r in results)
    for what, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {what.ljust(width)}  {str(detail)[:150]}")
    passed = sum(1 for r in results if r[1])
    print(f"{passed} of {len(results)} checks pass")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
