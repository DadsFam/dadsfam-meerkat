#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The layer test leaves nothing for anybody else to reach, and nothing running behind it (US-1 in the 1.0.0 review):

  1. while the test runs, the engine has no debugging port: its command line asks for the pipes and for no port, and
     none of its processes holds a listening network socket (on Linux it also runs in a network namespace of its own,
     where the system allows one);
  2. when the program running the test is killed in the middle of it, the engine closes by itself within seconds;
  3. no crash report is left in ~/.config/chromium, stock Chromium's folder (PI-4): the test's engine keeps any in its
     throwaway profile.

Run it as the person, on an installed Meerkat (as tests/layercheck-run.py, which it runs):
    python3 -I tests/layercheck-port-check.py
Prints one line per check and ends with exit 0 when all of them passed."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = [sys.executable, "-I", "-B", os.path.join(HERE, "layercheck-run.py")]
PROFILE = "dadsfam-meerkat-layertest-"
failed = 0


def check(ok, what, detail=""):
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  layer test: {what}  {detail}", flush=True)


def stat(pid):
    """(state, process group) of a process, or None when it is gone."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            fields = f.read().rsplit(")", 1)[1].split()
        return fields[0], int(fields[2])
    except (OSError, ValueError, IndexError):
        return None


def alive(pid):
    s = stat(pid)
    return s is not None and s[0] != "Z"          # a zombie has ended; only its parent hasn't collected it yet


def engine():
    """The test engine's main process (pid, its arguments, the pids of its process group), or None."""
    procs = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/cmdline", "rb") as f:
                args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
        except OSError:
            continue
        s = stat(name)
        if s:
            procs[int(name)] = (s[1], args)
    for pid, (group, args) in procs.items():
        if any(a.startswith("--user-data-dir=") and PROFILE in a for a in args) and \
                not any(a.startswith("--type=") for a in args):
            return pid, args, [p for p, (g, _) in procs.items() if g == group]
    return None


def listening(pid):
    """The inodes of the TCP sockets listening in the network that pid is in."""
    out = set()
    for name in ("tcp", "tcp6"):
        try:
            with open(f"/proc/{pid}/net/{name}", encoding="ascii") as f:
                for line in f.readlines()[1:]:
                    parts = line.split()
                    if len(parts) > 9 and parts[3] == "0A":
                        out.add(parts[9])
        except OSError:
            pass
    return out


def sockets(pids):
    """The inodes of every socket these processes hold."""
    out = set()
    for pid in pids:
        try:
            fds = os.listdir(f"/proc/{pid}/fd")
        except OSError:
            continue
        for fd in fds:
            try:
                link = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if link.startswith("socket:["):
                out.add(link[8:-1])
    return out


def whole_test(tmp):
    with open(os.path.join(tmp, "run1.txt"), "w") as log:
        proc = subprocess.Popen(RUN, stdout=log, stderr=subprocess.STDOUT)
    seen, args, own_net, listeners, held = None, [], None, set(), set()
    end = time.monotonic() + 240
    while proc.poll() is None and time.monotonic() < end:
        e = engine()
        if e:
            pid, a, group = e
            if seen is None:
                seen, args = pid, a
                try:
                    own_net = os.readlink(f"/proc/{pid}/ns/net") != os.readlink("/proc/self/ns/net")
                except OSError:
                    own_net = None
            listeners |= listening(pid)
            held |= sockets(group)
        time.sleep(0.2)
    if proc.poll() is None:
        proc.kill()
    code = proc.wait()
    check(seen is not None, "the test's engine was seen running", f"pid {seen}")
    port = [a for a in args if a.startswith(("--remote-debugging-port", "--remote-debugging-address"))]
    check("--remote-debugging-pipe" in args and not port, "its debugging connection is a pair of pipes, with no port",
          f"pipe asked for: {'--remote-debugging-pipe' in args}; port switches: {port}")
    check(seen is not None and not (listeners & held), "none of its processes holds a listening network socket",
          f"sockets held by its processes: {len(held)}; listening in its network: {len(listeners)}; "
          f"a network of its own: {own_net}")
    if own_net:
        check(not listeners, "nothing at all listens in its own network", f"{len(listeners)} listening")
    with open(os.path.join(tmp, "run1.txt"), encoding="utf-8", errors="replace") as f:
        said = f.read().strip().splitlines()
    check(code == 0, "the layer test itself passed", f"exit {code}; {said[-1][:160] if said else ''}")


def killed_test(tmp):
    with open(os.path.join(tmp, "run2.txt"), "w") as log:
        proc = subprocess.Popen(RUN, stdout=log, stderr=subprocess.STDOUT)
    e, end = None, time.monotonic() + 120
    while e is None and proc.poll() is None and time.monotonic() < end:
        e = engine()
        time.sleep(0.1)
    if e is None:
        proc.kill()
        proc.wait()
        check(False, "killed in the middle of the test, its engine closes by itself", "the engine was never seen")
        return
    time.sleep(3)                                   # well into the test: the extensions are starting
    pid, args, group = engine() or e
    profile = next((a.split("=", 1)[1] for a in args if a.startswith("--user-data-dir=")), "")
    before = sum(alive(p) for p in group)
    proc.send_signal(signal.SIGKILL)                # no chance to clean up: as when the updater is killed
    proc.wait()
    started = time.monotonic()
    while time.monotonic() - started < 20 and any(alive(p) for p in group):
        time.sleep(0.1)
    took = time.monotonic() - started
    left = [p for p in group if alive(p)]
    check(before > 0 and not left, "killed in the middle of the test, its engine closes by itself",
          f"engine pid {pid}: {before} of its processes running just before; all gone after {took:.1f} s" if not left
          else f"still running after {took:.1f} s: {left}")
    for p in left:                                  # leave nothing running, whatever the result
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass
    if profile.startswith(tempfile.gettempdir()) and PROFILE in profile and os.path.isdir(profile):
        print(f"      (its throwaway profile {profile} stays until the next restart empties {tempfile.gettempdir()};"
              f" removed here)", flush=True)
        shutil.rmtree(profile, ignore_errors=True)


def crash_reports():
    """Crash reports in stock Chromium's folder (Linux), where the 1.0.0 build's layer test left one each time."""
    folder = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "chromium")
    found = set()
    for top, _, files in os.walk(folder):
        found.update(os.path.join(top, n) for n in files if n.endswith(".dmp"))
    return found


def main():
    if os.geteuid() == 0:
        raise SystemExit("run it as the person, not as root")
    if engine():
        raise SystemExit("a layer test is already running; let it finish first")
    before = crash_reports()
    with tempfile.TemporaryDirectory(prefix="meerkat-portcheck-") as tmp:
        whole_test(tmp)
        killed_test(tmp)
    new = crash_reports() - before
    check(not new, "no crash report left in ~/.config/chromium (stock Chromium's folder)",
          f"new: {sorted(new)}; there before: {len(before)}")
    print(f"{'all passed' if not failed else f'{failed} failed'}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
