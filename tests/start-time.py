#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""How long DadsFam Meerkat takes to open on this desktop (Wayland), from the click on its icon.

    python3 -I tests/start-time.py [--runs N] [--trace DIR] [--data DIR] LAUNCHER [switches...]

Always a throwaway profile in a new folder, --password-store=basic (the computer's keyring isn't touched) and no update
watcher. "cold": the engine's files are taken out of the memory cache first, as after switching the computer on.
"new": the profile is new too. For each start: when the engine program begins, when the first window's first picture
goes to the desktop, and when the start page is drawn, in ms after the start."""
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "app"))
from dadsfam_meerkat.layercheck import CDP  # noqa: E402


def forget(*folders):
    """Takes the files out of the memory cache (no administrator needed; they are only read)."""
    os.sync()
    for folder in folders:
        for top, _, files in os.walk(folder):
            for n in files:
                try:
                    fd = os.open(os.path.join(top, n), os.O_RDONLY)
                except OSError:
                    continue
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                os.close(fd)


def once(launcher, profile, extra, env):
    down_r, down_w = os.pipe()
    up_r, up_w = os.pipe()
    err_r, err_w = os.pipe()
    seen = {}

    def child():
        # what the browser reads and writes its debugging messages on: 3 and 4 (copied out of the way first)
        a, b = os.dup2(down_r, 60), os.dup2(up_w, 61)
        os.dup2(a, 3)
        os.dup2(b, 4)

    t0, wall = time.monotonic(), time.time()
    p = subprocess.Popen([launcher, f"--user-data-dir={profile}", "--password-store=basic", "--remote-debugging-pipe", *extra],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err_w, env=env,
                         preexec_fn=child, close_fds=False)
    for fd in (down_r, up_w, err_w):
        os.close(fd)

    def read():
        tops, buffers = set(), {}
        with os.fdopen(err_r, "rb", buffering=0) as f:
            rest = b""
            while True:
                d = f.read(65536)
                if not d:
                    return
                now = time.monotonic()
                lines = (rest + d).split(b"\n")
                rest = lines.pop()
                for line in lines:
                    s = line.decode("utf-8", "replace")
                    if "wl_registry" in s and "display" not in seen:
                        seen["display"] = now
                    m = re.search(r"get_xdg_surface\(.*?(wl_surface[#@]\d+)", s)
                    if m:
                        tops.add(m.group(1))
                    m = re.search(r"(wl_surface[#@]\d+)\.attach\((wl_buffer[#@]\d+)", s)
                    if m:
                        buffers[m.group(1)] = True
                    m = re.search(r"(wl_surface[#@]\d+)\.commit\(", s)
                    if m and buffers.get(m.group(1)) and "window" not in seen:
                        seen["window"] = now
    threading.Thread(target=read, daemon=True).start()

    def program():
        while p.poll() is None and "engine" not in seen:
            try:
                if os.readlink(f"/proc/{p.pid}/exe").endswith("/chrome"):
                    seen["engine"] = time.monotonic()
            except OSError:
                pass
            time.sleep(0.002)
    threading.Thread(target=program, daemon=True).start()
    cdp = CDP(up_r, down_w)
    page = None
    try:
        end = time.monotonic() + 60
        while time.monotonic() < end and page is None:
            for t in cdp.call("Target.getTargets", timeout=60)["targetInfos"]:
                if t["type"] == "page" and ("start.html" in t["url"] or "newtab" in t["url"]):
                    s = cdp.attach(t["targetId"])
                    v = cdp.evaluate(s, "(()=>{const e=performance.getEntriesByName('first-contentful-paint')[0];"
                                        "return e?performance.timeOrigin+e.startTime:null})()")
                    if v:
                        page = v / 1000 - wall
                    break
            time.sleep(0.15)
        time.sleep(3)
    finally:
        p.send_signal(signal.SIGTERM)
        try:
            p.wait(20)
        except subprocess.TimeoutExpired:
            p.kill()
        cdp.close()
    out = {k: round((v - t0) * 1000) for k, v in seen.items()}
    out["page"] = page and round(page * 1000)
    return out


def main(argv):
    runs, data, trace = 3, None, None
    while argv and argv[0].startswith("--"):
        o, v, *argv = argv
        runs, data, trace = (int(v), data, trace) if o == "--runs" else (runs, v, trace) if o == "--data" else (runs, data, v)
    launcher, *extra = argv
    base = tempfile.mkdtemp(prefix="meerkat-start-", dir=os.path.expanduser("~/.cache"))
    env = dict(os.environ, DADSFAM_MEERKAT_NO_WATCH="1", WAYLAND_DEBUG="client")
    if data:
        env["XDG_DATA_HOME"] = data
    share = os.path.join(env.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "dadsfam-meerkat")
    engine = os.path.realpath(os.path.join(share, "engine"))
    rows = {}
    try:
        for kind in ("cold new", "cold", "warm new", "warm"):
            for i in range(runs):
                profile = os.path.join(base, f"{kind.replace(' ', '-')}-{i}" if "new" in kind else "kept")
                if kind == "cold" and i == 0:
                    once(launcher, profile, extra, env)          # makes the profile that is used again
                if kind.startswith("cold"):
                    forget(engine, base)
                more = [f"--trace-startup-file={trace}/{kind.replace(' ', '-')}-{i}.json", "--trace-startup"] if trace else []
                r = once(launcher, profile, extra + more, env)
                rows.setdefault(kind, []).append(r)
                print(kind, json.dumps(r), flush=True)
                time.sleep(1)
        for kind, rs in rows.items():
            print(f"{kind:9}", "  ".join(f"{k} {statistics.median(x[k] or 0 for x in rs):.0f}" for k in ("engine", "display", "window", "page")
                                         if all(k in x for x in rs)))
    finally:
        shutil.rmtree(base, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
