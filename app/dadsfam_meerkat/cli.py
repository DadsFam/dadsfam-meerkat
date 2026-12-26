# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""What the starters ask of the program.

    first-run [--pipe]     make sure there is a checked engine with DadsFam's layer on it, with a window (Linux) or
                           progress lines for the Windows starter's window (--pipe). Exit 0: the browser can start.
    check [--force]        the regular quiet look for new versions (about once a day unless --force); on Linux it then
                           offers a DadsFam update that is ready (offer-update, in a process of its own)
    offer-update           Linux: asks whether to install the DadsFam update that is ready, and installs it
    watch PID              check after the browser (PID) has started, then about once a day while it is open; notices a
                           new engine that closes straight after starting
    install-update         Linux: install the DadsFam update that is ready (the system's password window);
                           Windows: check it once more and print the installer's path (UTF-8) for the starter
    bring-host             Meerkat's "Bring your things over" page asks this one thing (native messaging)
    bring-over [--pipe]    brings bookmarks, history and passwords over from DadsFam Browser (bringover.py); what was
                           chosen comes on standard input
    status                 how things stand, as status.json has it
    selftest               the start test, on the engine in use
    apply-policies         Windows: DadsFam's policies into the registry
    remove-policies        Windows: take them away again
    stop-helpers [--browsers]  Windows, for the installer: stop this installation's update watcher (its Python keeps
                           files open); with --browsers, exit 3 instead when a browser from our engines is open
"""
import json
import os
import subprocess
import sys
import time

from . import gui, util

RUN = os.path.join(util.APP, "run.py")


def _updater(report=None):
    from .update import Updater
    return Updater(report=report)


def first_run(pipe):
    from .update import Problem, words_for
    u = _updater()
    if u.ready():
        return 0
    if pipe:
        def say(info):
            print(json.dumps({**info, "fraction": round(gui.overall(info), 4), "detail": gui.detail(info)}), flush=True)
        u.report = say
        try:
            u.first_run()
        except Exception as e:  # noqa: BLE001
            util.log(f"first start: {type(e).__name__}: {e}")
            print(json.dumps({"problem": words_for(e), "offline": isinstance(e, Problem) and e.offline}), flush=True)
            return 0 if u.current() else 1
        print(json.dumps({"done": True}), flush=True)
        return 0
    logo = os.path.join(u.p.layer, "pictures", "meerkat-64.png")
    gui.run_with_window(u.first_run, u, logo)
    return 0 if u.current() else 1


def check(force):
    u = _updater()
    result = u.check(force, ask=not util.WINDOWS and gui.has_display())
    if u.offer:
        # asked by a process of its own: a question nobody answers never holds up the watcher's looks
        try:
            subprocess.Popen([sys.executable, "-I", RUN, "offer-update"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            util.log(f"offer-update didn't start: {e}")
    return 0 if result in ("checked", "not due", "busy", "waiting") else 1


def offer_update():
    """The question before a DadsFam update is installed (Linux). Where no window tool can ask it, the system's password
    window asks instead: it says what it is for, and Cancel means "later". The question can stay open for hours, so
    nothing of state.json is kept across it: the updater reads it again (under update.lock) after the answer, and
    installs only if the update asked about is still the one that is ready."""
    places = util.Places()
    lu = (util.read_json(places.state, {}) or {}).get("layer_update")
    version = lu.get("version") if isinstance(lu, dict) else None
    if not version or not util.simple_version(str(version)):
        return 0
    lock = util.Lock(os.path.join(places.data, "offer.lock"))
    if not lock.take(wait=0):
        return 0                                          # the question is open already
    try:
        answer = gui.ask(f"DadsFam Meerkat {version} is ready. It was checked against DadsFam's signature. "
                         "Installing it takes your password once.", "Install now", "Later")
        if answer is False:
            return 0
        r = _updater().install_layer_update(version=version, wait=300)
        util.log(f"offer-update: {r}")
        return 0 if r in ("installed", "nothing", "cancelled") else 1
    finally:
        lock.drop()


def _alive(pid, engines):
    """Is the browser that a starter became still running? (Its program file is in one of our engine folders, so a
    number that another program got since doesn't count.)"""
    if util.WINDOWS:
        return pid in _windows_browsers(engines)
    try:
        return os.readlink(f"/proc/{pid}/exe").startswith(os.path.realpath(engines) + os.sep)
    except OSError:
        return False


def _windows_browsers(engines):
    from .update import _windows_programs
    inside = os.path.normcase(os.path.realpath(engines)) + os.sep
    return {pid for pid, exe in _windows_programs() if os.path.normcase(exe).startswith(inside)}


def _engine_of(pid, engines):
    """The engine folder (its name) that a browser process runs from, or None."""
    try:
        if util.WINDOWS:
            exe = dict(_windows_programs_list()).get(pid)
        else:
            exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return None
    if not exe:
        return None
    folder = os.path.dirname(exe)
    return os.path.basename(folder) if os.path.dirname(folder) == os.path.realpath(engines) else None


def _windows_programs_list():
    from .update import _windows_programs
    return _windows_programs()


def _any_of_ours(engines):
    """Is any program from our engine folders running (another browser window's process, or helpers)?"""
    if util.WINDOWS:
        return bool(_windows_browsers(engines))
    inside = os.path.realpath(engines) + os.sep
    for n in os.listdir("/proc"):
        if n.isdigit():
            try:
                if os.readlink(f"/proc/{n}/exe").startswith(inside):
                    return True
            except OSError:
                pass
    return False


def _ended_badly(prefs, before):
    """Did the browser end without closing properly? The engine notes "exit_type": "Normal" in the profile when it
    closes properly; one that ended before it wrote its profile at all didn't get that far."""
    try:
        if before is not None and os.path.getmtime(prefs) <= before:
            return True
    except OSError:
        return True
    data = util.read_json(prefs, {}, limit=64 << 20) or {}
    return (data.get("profile") or {}).get("exit_type") not in ("Normal", "SessionEnded")


def _engine_soon(pid, engines):
    """_engine_of, but the starter may need a moment before it turns into the engine (it starts the watcher first)."""
    end = time.monotonic() + 5
    while True:
        name = _engine_of(pid, engines)
        if name or time.monotonic() > end or not util.WINDOWS and not os.path.exists(f"/proc/{pid}"):
            return name
        time.sleep(0.1)


def _profile_time(prefs):
    try:
        return os.path.getmtime(prefs)
    except OSError:
        return None


def _first_minute(pid, places):
    """Watches one start by itself, while another watcher is at work: that one can still belong to the browser that was
    closed a moment ago to use a new engine, and must not hide that this start fails (or that it works)."""
    engine, started = _engine_soon(pid, places.engines), time.monotonic()
    prefs = os.path.join(places.profile, "Default", "Preferences")
    before = _profile_time(prefs)
    while engine and time.monotonic() - started < 60:
        if not _alive(pid, places.engines):
            if time.monotonic() - started < 20:
                time.sleep(2)                      # its helpers end with it
                if not _any_of_ours(places.engines):
                    _updater().quick_exit(engine, _ended_badly(prefs, before))
            return
        time.sleep(1)
    if engine:
        _updater().browser_ran(engine)


def watch(pid):
    """Looks for updates while a browser is open: soon after it starts, then about once a day (every hour it asks
    whether a look is due, so a look GitHub asked to put off happens soon after the time it gave). One watcher per person;
    a browser started while one is watching is added to its list (watch.pids), so it is watched until the last closes.

    The first look happens also when the browser has already ended: a new engine that can't start for real still gets
    DadsFam's stop list. A browser from a new engine that ends within seconds, without closing properly, twice, before it
    ever ran for a minute, makes the updater go back to the engine before it (Updater.quick_exit)."""
    from .update import WAKE_EVERY, Stale
    places = util.Places()
    os.makedirs(places.data, exist_ok=True)
    pids_file = os.path.join(places.data, "watch.pids")

    def browsers():
        known = {int(x) for x in util.read_text(pids_file).split() if x.isdigit()}
        alive = {p for p in known if _alive(p, places.engines)}
        if alive != known:
            util.atomic_write(pids_file, "".join(f"{p}\n" for p in sorted(alive)))
        return alive

    with open(pids_file, "a", encoding="ascii") as f:
        f.write(f"{pid}\n")
    lock = util.Lock(os.path.join(places.data, "watch.lock"))
    if not lock.take(wait=0):                      # the one that is watching takes this browser too
        try:
            _first_minute(pid, places)
        except Exception as e:  # noqa: BLE001
            util.log(f"watch: {type(e).__name__}: {e}")
        return 0
    try:
        if util.WINDOWS:
            try:
                from . import winpolicy
                if winpolicy.ensure(places.layer):
                    util.log("DadsFam's policy key had been changed; it was put back")
            except Exception as e:  # noqa: BLE001
                util.log(f"policy key: {type(e).__name__}: {e}")
        engine = _engine_soon(pid, places.engines)
        prefs = os.path.join(places.profile, "Default", "Preferences")
        before = _profile_time(prefs)
        started = time.monotonic()
        while time.monotonic() - started < 20 and browsers():      # the browser starts first
            time.sleep(1)
        if engine and not browsers() and time.monotonic() - started < 20:
            time.sleep(2)                          # its helpers end with it
            if not _any_of_ours(places.engines):
                try:
                    _updater().quick_exit(engine, _ended_badly(prefs, before))
                except Exception as e:  # noqa: BLE001
                    util.log(f"watch: {type(e).__name__}: {e}")
        ran = False
        while True:
            try:
                check(False)
            except Stale as e:
                util.log(f"watch: {e}; starting again with the new version")
                lock.drop()
                os.execv(sys.executable, [sys.executable, "-I", RUN, "watch", str(pid)])
            except Exception as e:  # noqa: BLE001 - a bad day for the updater never stops the browser
                util.log(f"watch: {type(e).__name__}: {e}")
            waited = 0
            while browsers():
                if not ran and engine and time.monotonic() - started >= 60:
                    ran = True
                    try:
                        _updater().browser_ran(engine)
                    except Exception as e:  # noqa: BLE001
                        util.log(f"watch: {type(e).__name__}: {e}")
                if waited >= WAKE_EVERY:
                    break                          # check() itself says whether a look is due
                time.sleep(min(60, max(1, 61 - (time.monotonic() - started))) if not ran else 60)
                waited += 60
            if not browsers():
                break
        if util.WINDOWS:
            _clear_jumplist(places)
    finally:
        lock.drop()
    return 0


def _clear_jumplist(places):
    """Windows, once the last browser window has closed: the starter takes the engine's own jump list away (its entries
    would start the engine without DadsFam's extensions; see launcher.c clear_jumplist). Quietly, whatever happens."""
    starter = os.path.join(places.install, "DadsFam Meerkat.exe")
    if not os.path.isfile(starter):
        return
    try:
        subprocess.run([starter, "--clear-jumplist"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=30, creationflags=0x08000000)
    except (OSError, subprocess.SubprocessError) as e:
        util.log(f"jump list: {type(e).__name__}: {e}")


def main(argv):
    util.set_log(util.Places().log)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "first-run":
        return first_run("--pipe" in rest)
    if cmd == "bring-host":
        from . import bringover
        return bringover.host()
    if cmd == "bring-over":
        from . import bringover
        return bringover.command("--pipe" in rest)
    if cmd == "check":
        return check("--force" in rest)
    if cmd == "watch" and len(rest) == 1 and rest[0].isdigit():
        return watch(int(rest[0]))
    if cmd == "offer-update" and not util.WINDOWS:
        return offer_update()
    if cmd == "install-update":
        r = _updater().install_layer_update()
        # the starter reads this as UTF-8, whatever Windows' own code page is (a user folder can have any letters)
        sys.stdout.buffer.write(r.encode("utf-8") + b"\n")
        sys.stdout.flush()
        return 0 if r in ("installed", "nothing") or (util.WINDOWS and r.endswith(".exe")) else 1
    if cmd == "status":
        u = _updater()
        print(json.dumps(u.write_status(), indent=1))
        return 0
    if cmd == "selftest":
        from . import layer, selftest
        u = _updater()
        cur = u.current()
        if not cur:
            print("no engine yet")
            return 1
        ok, msg = selftest.run(cur, u.platform, layer.info(cur).get("engine"))
        print(("passed: " if ok else "FAILED: ") + msg)
        return 0 if ok else 1
    if cmd == "apply-policies":
        from . import winpolicy
        print(f"{winpolicy.write(util.Places().layer)} policy values written")
        return 0
    if cmd == "remove-policies":
        from . import winpolicy
        winpolicy.remove()
        return 0
    if cmd == "stop-helpers" and util.WINDOWS:
        return stop_helpers("--browsers" in rest)
    print(__doc__.strip(), file=sys.stderr)
    return 2


def stop_helpers(browsers):
    import ctypes
    from .update import _windows_programs
    places = util.Places()
    if browsers and _windows_browsers(places.engines):
        return 3
    ours = os.path.normcase(os.path.join(places.install, "python")) + os.sep
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = ctypes.c_void_p
    for pid, exe in _windows_programs():
        if pid != os.getpid() and os.path.normcase(exe).startswith(ours):
            h = k32.OpenProcess(0x0001 | 0x00100000, False, pid)    # PROCESS_TERMINATE, SYNCHRONIZE
            if h:
                k32.TerminateProcess(ctypes.c_void_p(h), 1)
                k32.WaitForSingleObject(ctypes.c_void_p(h), 10000)  # gone, with its files closed, before the installer
                k32.CloseHandle(ctypes.c_void_p(h))
    return 0
