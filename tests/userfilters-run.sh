#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# The person's own uBlock Origin settings stay theirs. Inside the test container:
#   tests/userfilters-run.sh OUT [LAUNCHER]
# A new profile is started and left to settle. Then, as a person would: a line is added to "My filters" (as the
# dashboard saves it), a rule is made the way "Block element" makes one, and one more list is switched on. The browser
# is closed and started again, and afterwards:
#   - the line, the rule and the extra list are still there (DadsFam's policy no longer writes "My filters", and the
#     person's own lists stay on);
#   - DadsFam's lists are on, its own list ("dadsfam-0") among them, and its Google sign-in rule works: a frame for
#     accounts.google.com/gsi/iframe/select never reaches the test server, while another accounts.google.com frame
#     does. Every name goes to the local test server (--host-resolver-rules); nothing leaves the container.
# Prints PASS or FAIL lines; the browser's own output goes to OUT/browser-*.log.
ubo=fkgkibajhfbepljeaefdnfnegdcjomkh port=8099 here="$(cd "$(dirname "$0")" && pwd)"
profile=/tmp/userfilters-profile
if [ "$1" = --inner ]; then
  out="$2" launcher="$3"
  bg="chrome-extension://$ubo/background.html"
  ask() { python3 -I "$here/cdp.py" 9333 "$1" "$2" 2>&1 | tr -d '\n'; }
  start() {
    "$launcher" --user-data-dir=$profile --start-maximized \
      "--host-resolver-rules=MAP * 127.0.0.1:$port, EXCLUDE localhost, EXCLUDE 127.0.0.1, EXCLUDE dns.dadsfam.co.za" \
      --ignore-certificate-errors --remote-debugging-port=9333 "http://127.0.0.1:$port/" >"$out/browser-$1.log" 2>&1 &
    pid=$!
  }
  stop() {
    kill $pid 2>/dev/null
    for _ in $(seq 120); do pgrep -f "user-data-dir=$profile" >/dev/null || break; sleep 0.25; done
    pkill -f "user-data-dir=$profile" 2>/dev/null; sleep 1
  }
  # the Google sign-in frame (DadsFam's rule) and another accounts.google.com frame (no rule): which reached the server?
  frames() {
    local mark; mark=$(wc -l < "$out/server.log")
    ask "127.0.0.1:$port" "(() => { for (const p of ['gsi/iframe/select?client_id=$1', 'gsi/other-frame?n=$1']) {
      const f = document.createElement('iframe'); f.src = 'https://accounts.google.com/' + p; document.body.append(f); }
      return 'added'; })()" >/dev/null
    sleep 5
    local got; got=$(tail -n +"$(( mark + 1 ))" "$out/server.log")
    echo "select:$(grep -c "^accounts.google.com/gsi/iframe/select?client_id=$1" <<<"$got") other:$(grep -c "^accounts.google.com/gsi/other-frame?n=$1" <<<"$got")"
  }
  state() {
    ask "$bg" "(async () => { const u = self.µBlock; const f = await u.loadUserFilters();
      return JSON.stringify({ lists: u.selectedFilterLists, filters: f.content }); })()"
  }
  start first
  sleep 40
  before_frames=$(frames 1)
  echo "first start: Google sign-in frames that reached the server: $before_frames"
  ask "$bg" "(async () => { const u = self.µBlock; const d = await u.loadUserFilters();
    await u.saveUserFilters((d.content || '') + '\n||my-own-rule.example^'); return 'my filter saved'; })()"; echo
  ask "$bg" "(() => { self.µBlock.createUserFilters({ filters: '127.0.0.1##.picked-by-block-element',
    docURL: 'http://127.0.0.1:$port/', autoComment: true }); return 'Block element rule made'; })()"; echo
  ask "$bg" "(() => { self.µBlock.applyFilterListSelection({ toSelect: [ 'ublock-annoyances' ], merge: true });
    return 'ublock-annoyances switched on'; })()"; echo
  sleep 4
  echo "before the restart: $(state)"
  stop
  start second
  sleep 30
  after=$(state)
  echo "after the restart: $after"
  after_frames=$(frames 2)
  echo "after the restart: Google sign-in frames that reached the server: $after_frames"
  stop
  python3 -I - "$after" "$before_frames" "$after_frames" <<'EOF'
import json, sys
s = json.loads(json.loads(sys.argv[1])) if sys.argv[1].startswith('"') else json.loads(sys.argv[1])
lists, filters = s["lists"], s["filters"]
dadsfam = ["user-filters", "ublock-filters", "ublock-badware", "ublock-privacy", "ublock-quick-fixes", "ublock-unbreak",
           "easylist", "easyprivacy", "urlhaus-1", "adguard-spyware-url", "fanboy-cookiemonster", "ublock-cookies-easylist",
           "dadsfam-0"]
checks = [
    ("the person's own My filters line is still there after a restart", "||my-own-rule.example^" in filters),
    ("the rule made like Block element makes it is still there after a restart", "127.0.0.1##.picked-by-block-element" in filters),
    ("the list the person switched on is still on after a restart", "ublock-annoyances" in lists),
    ("DadsFam's lists are on, its own list (dadsfam-0) among them", all(k in lists for k in dadsfam)),
    ("Peter Lowe's list is not on", "plowe-0" not in lists),
    ("DadsFam's Google sign-in rule stops the sign-in frame (first start)", sys.argv[2] == "select:0 other:1"),
    ("DadsFam's Google sign-in rule stops the sign-in frame (after the restart)", sys.argv[3] == "select:0 other:1"),
]
for name, ok in checks:
    print(("PASS " if ok else "FAIL ") + name)
EOF
  exit 0
fi
out="$1" launcher="${2:-/opt/dadsfam-meerkat/dadsfam-meerkat}"
rm -rf "$out" $profile && mkdir -p "$out"
python3 -I "$here/shield-page/serve.py" "$port" "$out/server.log" & server=$!
sleep 0.5
touch "$out/server.log"
"$here/screen.sh" 1440x900 "$here/$(basename "$0")" --inner "$out" "$launcher" 2>&1 | grep -v "dbus"
kill $server 2>/dev/null
rm -rf $profile
