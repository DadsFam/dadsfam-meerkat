# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The start test that every engine folder passes before anybody gets it: the program says the version it should, our
policy place is in it, and it opens a page and runs the page's script, without a window, with a throwaway profile and
(on Linux, where it can) without any network at all. It takes a few seconds and never more than a minute."""
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse

from . import brand, engine as engine_mod, top, util

# Only DadsFam's tests under Wine put something here (Wine has no Windows sandbox). The product never does.
EXTRA = []
PAGE = ("<!doctype html><title>DadsFam Meerkat</title><p id=r>waiting</p>"
        "<script>document.getElementById('r').textContent='meerkat-'+(6*7)</script>")


def _no_network_prefix():
    """Linux: the test page runs in a network namespace of its own (nothing but a loopback that is down), in a user
    namespace where this person keeps their own user number (with "unshare -r" the engine would see user 0 and refuse
    to start without its sandbox). Used only where the test's own namespaces (layercheck.Isolation) can't be made."""
    if util.WINDOWS:
        return []
    unshare = shutil.which("unshare")
    if not unshare:
        return []
    prefix = [unshare, "--map-current-user", "--net"]
    try:
        ok = subprocess.run(prefix + ["true"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    return prefix if ok else []


ADMIN = "with an administrator's settings in place ("   # starts the reason when such settings may be what failed it


class Blocked(Exception):
    """Windows' Smart App Control, or an App Control policy, wouldn't let the engine start (it isn't signed)."""


def _run(cmd, timeout, env=None):
    flags = 0x08000000 if util.WINDOWS else 0          # CREATE_NO_WINDOW
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             creationflags=flags, start_new_session=not util.WINDOWS, env=env)
    except OSError as e:
        # 4551 to 4583 are Windows' code integrity answers (ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION and its family)
        if 4551 <= (getattr(e, "winerror", None) or 0) <= 4583:
            raise Blocked(str(e)) from None
        return None, "", f"it couldn't be started ({e.strerror or e})"
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        if util.WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=flags)
        else:
            import signal
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
        p.communicate()
        return None, "", "it didn't finish in time"


LAYER = "the layer: "        # starts the reason when the engine runs but DadsFam's layer (the Shield) doesn't work on it


PAGES = "the engine's pages: "  # starts the reason when all works but the engine's pages with DadsFam's look on them


TOP = "DadsFam's top bar: "     # the same for DadsFam's top bar


def layer_works(folder, platform, layer_dir, timeout, log=None, prefix=None):
    """The layer check (layercheck.py, from the look track): the three extensions load and run, uBlock Origin really
    blocks (so the engine still takes Manifest V2 extensions and --load-extension) with DadsFam's lists and trusted
    sites, DadsFam's policies are read and the essential ones apply, the policy test page stays shut, and the engine's
    own main pages open with DadsFam's look on them, and DadsFam's top bar and menu work."""
    try:
        from . import layercheck
    except ImportError:
        util.log("start test: the layer check isn't part of this build")
        return True, "layer check not available"
    ext = os.path.join(folder, "extensions")
    facts = util.read_json(os.path.join(folder, "meerkat-engine.json"), {}) or {}
    known = facts.get("extensions") or {}
    pol = os.path.join(layer_dir, "policies")
    policies = layercheck.read_policies(os.path.join(pol, "managed", "dadsfam-meerkat.json"),
                                        os.path.join(pol, "recommended", "dadsfam-meerkat.json"))
    if platform == "windows":
        from . import winpolicy
        policies = winpolicy.home_pc(policies)         # the ones a home PC leaves out are never written there
    prefs = os.path.join(layer_dir, "first-preferences.json")
    notes = []
    ok, words = layercheck.check(os.path.join(folder, engine_mod.program(platform)),
                                 extensions={n: os.path.join(ext, n) for n in ("meerkat", "look", "ublock", "menu")},
                                 ids={n: known[n] for n in ("meerkat", "look", "menu") if n in known}, policies=policies,
                                 first_prefs=prefs if os.path.exists(prefs) else None, extra=list(EXTRA),
                                 timeout=timeout, probe=notes.append, prefix=prefix,
                                 pages=facts.get("level") in ("full", "bar"),
                                 top=top.FEATURES if facts.get("level") == "full" else None)
    for n in notes[:3]:
        util.log(f"layer check: {str(n)[:900]}")
    return ok, words


def windows_version(exe):
    """The product version in a Windows program's version resource (VS_FIXEDFILEINFO), such as "159.0.8154.58"."""
    import struct
    try:
        with open(exe, "rb") as f:
            data = f.read(64 << 20)
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            return None
        sections, opt_size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        opt = pe + 24
        dirs = opt + (112 if struct.unpack_from("<H", data, opt)[0] == 0x20B else 96)
        rsrc = struct.unpack_from("<I", data, dirs + 16)[0]            # data directory 2: resources
        table = [struct.unpack_from("<IIII", data, opt + opt_size + i * 40 + 8) for i in range(sections)]

        def at(rva):
            for vsize, va, raw_size, raw in table:
                if va <= rva < va + max(vsize, raw_size):
                    return rva - va + raw
            raise ValueError("outside the file")

        base = at(rsrc)

        def first(offset, want=None):
            named, ids = struct.unpack_from("<HH", data, offset + 12)
            for i in range(named + ids):
                name, target = struct.unpack_from("<II", data, offset + 16 + i * 8)
                if want is None or name == want:
                    return target
            return None

        node = first(base, 16)                                          # RT_VERSION
        for _ in range(2):                                              # its name, then its language
            if node is None or not node & 0x80000000:
                return None
            node = first(base + (node & 0x7FFFFFFF))
        if node is None or node & 0x80000000:
            return None
        rva, size = struct.unpack_from("<II", data, base + node)
        blob = data[at(rva):at(rva) + size]
    except (OSError, struct.error, ValueError):
        return None
    i = blob.find(struct.pack("<I", 0xFEEF04BD))
    if i < 0 or i + 24 > len(blob):
        return None
    ms, ls = struct.unpack_from("<II", blob, i + 16)
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def _wine_extra():
    """Only for the tests under Wine, which has no room for the engine's sandbox: DADSFAM_MEERKAT_TEST_EXTRA is read
    when this really runs under Wine (ntdll has wine_get_version), never on Windows itself."""
    if not util.WINDOWS or not os.environ.get("DADSFAM_MEERKAT_TEST_EXTRA"):
        return []
    try:
        import ctypes
        ctypes.WinDLL("ntdll").wine_get_version
    except (OSError, AttributeError):
        return []
    return os.environ["DADSFAM_MEERKAT_TEST_EXTRA"].split()


EXTRA.extend(_wine_extra())


def run(folder, platform, tag, timeout=60, layer_dir=None):
    """(True, how long) or (False, what went wrong in words). Three steps: the engine says the right version, a page
    shows (with no network at all on Linux), and DadsFam's layer works on it (layer_works)."""
    started = time.monotonic()
    exe = os.path.join(folder, engine_mod.program(platform))
    if platform == "windows":
        # chrome.exe doesn't print its version on Windows (--version would open a window): its version resource says it
        said = windows_version(exe)
        if not said:
            return False, "the engine's program file has no version in it"
    else:
        code, out, err = _run([exe, "--version"], 20)
        m = re.search(r"Chromium (\d+\.\d+\.\d+\.\d+)", out)
        if code != 0 or not m:
            return False, f"the engine doesn't start ({(err or out).strip()[:200] or code})"
        said = m.group(1)
    if said != util.engine_number(tag):
        return False, f"the engine says it is {said}, not {util.engine_number(tag)}"
    if not brand.paths_are_ours(folder, platform):
        return False, "DadsFam's policy place isn't in the engine"
    layer_dir = layer_dir or os.path.join(util.INSTALL, "layer")
    from . import layercheck
    # both steps below run with only DadsFam's own policy files where that can be arranged (Linux), so that an
    # administrator's policies can't hold back an engine; where it can't, a failure while such settings are in place
    # says so (ADMIN), and the updater holds the engine without counting it against it
    with layercheck.Isolation(layer_dir) as iso:
        ok, words = _page_and_layer(folder, platform, exe, layer_dir, timeout, started, iso.prefix)
        if not ok and iso.prefix is None:
            admin = layercheck.admin_files(layer_dir)
            if admin:
                words = f"{ADMIN}{', '.join(admin[:3])}{' and more' if len(admin) > 3 else ''}): {words}"
    return ok, words


def _page_and_layer(folder, platform, exe, layer_dir, timeout, started, prefix):
    profile = tempfile.mkdtemp(prefix="dadsfam-meerkat-test-")
    # DadsFam's recommended RestoreOnStartup (1, the last session) keeps a headless --dump-dom from ever finishing. A
    # recommended policy gives way to the profile's own choice, so this throwaway profile says "open what it is given";
    # Windows drops that choice, though (it is one of the settings it guards with codes only the browser can make), so
    # the page is also shown in a private window, which never restores anything
    os.makedirs(os.path.join(profile, "Default"))
    util.write_json(os.path.join(profile, "Default", "Preferences"), {"session": {"restore_on_startup": 5}})
    try:
        cmd = (_no_network_prefix() if prefix is None else prefix) + [
                                      exe, "--headless", "--incognito", "--disable-gpu", "--no-first-run",
                                      "--no-default-browser-check",
                                      "--disable-background-networking", "--disable-component-update",
                                      "--disable-sync", "--no-pings", f"--user-data-dir={profile}", *EXTRA,
                                      "--dump-dom", "data:text/html," + urllib.parse.quote(PAGE)]
        left = max(10, timeout - (time.monotonic() - started))
        # crash reports, if any, stay in the throwaway profile (Linux: Chromium's config folder), not ~/.config/chromium
        code, out, err = _run(cmd, left, dict(os.environ, CHROME_CONFIG_HOME=profile))
        if "meerkat-42" not in out:
            why = err.strip().splitlines()[-1][:200] if err.strip() else f"exit {code}"
            return False, f"the engine didn't show a test page ({why})"
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    # the layer check talks to the engine over pipes, in the same namespaces (layercheck.py)
    ok, words = layer_works(folder, platform, layer_dir, max(90, timeout), prefix=prefix)
    if not ok:
        return False, words if words.startswith((PAGES, TOP)) else LAYER + words
    return True, f"{time.monotonic() - started:.1f} s"
