#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# How quickly the window comes, and how much memory the browser uses, for DadsFam Meerkat against stock
# ungoogled-chromium on the same engine (bare, and with stock uBlock Origin). Inside the test container:
#   tests/speed.sh OUT RUNS MEERKAT_LAUNCHER STOCK_ENGINE STOCK_UBLOCK_FOLDER
# Each browser is started RUNS + 1 times with the same profile; the first start (a new profile) is left out, so the
# numbers are for a returning person. "window" is the time from starting to the first window on the screen; "memory"
# is the browser's processes added up (PSS) after 20 s on its start page. The network is closed to the browser
# (every name fails), so nothing outside the computer slows it down or speeds it up.
out="$1" runs="${2:-5}" launcher="$3" stock="$4" ubo="$5" here="$(cd "$(dirname "$0")" && pwd)"
rm -rf "$out" && mkdir -p "$out"
"$here/screen.sh" 1440x900 bash -c '
out="$1" runs="$2" launcher="$3" stock="$4" ubo="$5"
pss() {  # the PSS of a process and all of its children, in MB
  python3 -I - "$1" <<"PY"
import os, sys
kids = {}
for p in os.listdir("/proc"):
    if p.isdigit():
        try:
            ppid = int(open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[1])
        except OSError:
            continue
        kids.setdefault(ppid, []).append(int(p))
todo, total = [int(sys.argv[1])], 0
while todo:
    p = todo.pop()
    todo += kids.get(p, [])
    try:
        for line in open(f"/proc/{p}/smaps_rollup"):
            if line.startswith("Pss:"):
                total += int(line.split()[1])
    except OSError:
        pass
print(round(total / 1024))
PY
}
one() {  # NAME PROFILE COMMAND...
  local name="$1" profile="$2"; shift 2
  for i in $(seq 0 "$runs"); do
    local t0; t0=$(date +%s%N)
    "$@" --user-data-dir="$profile" --no-first-run --no-default-browser-check --password-store=basic \
      "--host-resolver-rules=MAP * ~NOTFOUND" >"$out/$name-$i.log" 2>&1 & local pid=$!
    until xdotool search --onlyvisible --pid "$pid" >/dev/null 2>&1; do sleep 0.01; done
    local ms=$(( ($(date +%s%N) - t0) / 1000000 ))
    sleep 20
    local mb; mb=$(pss "$pid")
    kill "$pid"; for _ in $(seq 80); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done; kill -9 "$pid" 2>/dev/null
    sleep 2
    [ "$i" -gt 0 ] && echo "$name $i $ms $mb" | tee -a "$out/runs.txt"
  done
}
rm -rf /tmp/speed-stock /tmp/speed-ubo /tmp/speed-meerkat /tmp/speed-ubo-copy
one stock /tmp/speed-stock "$stock/chrome"
mkdir -p /tmp/speed-ubo/Default && cp -a "$ubo" /tmp/speed-ubo-copy
echo "{\"extensions\": {\"ui\": {\"developer_mode\": true}}}" > /tmp/speed-ubo/Default/Preferences
one stock+ublock /tmp/speed-ubo "$stock/chrome" --load-extension=/tmp/speed-ubo-copy
DADSFAM_MEERKAT_NO_WATCH=1 one meerkat /tmp/speed-meerkat "$launcher"
' _ "$out" "$runs" "$launcher" "$stock" "$ubo"
python3 -I - "$out/runs.txt" <<"PY" | tee "$out/summary.txt"
import statistics, sys
rows = [l.split() for l in open(sys.argv[1]) if l.strip()]
for name in dict.fromkeys(r[0] for r in rows):
    ms = [int(r[2]) for r in rows if r[0] == name]
    mb = [int(r[3]) for r in rows if r[0] == name]
    print(f"{name:14} first window: median {statistics.median(ms):.0f} ms (range {min(ms)}-{max(ms)}); "
          f"memory: median {statistics.median(mb):.0f} MB (range {min(mb)}-{max(mb)}); {len(ms)} starts")
PY
