# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Keeping DadsFam Meerkat up to date, as the person who uses it: the engine, uBlock Origin and DadsFam's own layer.

What it promises:
  - an engine is only used after both records agree on it (engine.py), after 24 hours, when DadsFam's signed stop list
    allows it, and after it passed the start test (selftest.py) with DadsFam's layer on it;
  - every engine has a folder of its own and one name points to the folder in use (a link on Linux, current.txt on
    Windows), changed in one step: an open browser is never disturbed and there is never a moment without an engine;
  - the folder that last really ran (a browser from it ran for a minute: "confirmed") stays, to fall back to: when a
    newer folder closes straight after starting, twice, before it has once run properly (cli.watch notices), the
    confirmed one is used again exactly as it was, unless DadsFam's stop list names its engine or its uBlock Origin.
    What changed is not tried again on this computer: an engine build that closed is refused here for good (a newer
    engine is tried as normal), and so is a layer or uBlock Origin that closed an engine that runs. When DadsFam's
    stop list names the engine in use, the confirmed folder is used again if it has the engine wanted. Folders that
    are neither in use, nor confirmed, nor open are tidied away;
  - if the layer's words are what stops a new engine, it goes in with the engine's own words ("plain"), or with
    its own pages ("words") if only DadsFam's look on them is: a security
    update never waits for DadsFam. If a new uBlock Origin is what doesn't work, it is held back and the one before it
    is used: a uBlock Origin problem never stops an engine update either;
  - nothing that was downloaded is ever handled by the administrator.
"""
import os
import shutil
import subprocess
import sys
import time

from . import engine as eng
from . import layer as lay
from . import layerupdate, net, selftest, sigfile, stoplist, ublock, util

CHECK_EVERY = 20 * 3600       # about once a day: someone who opens it every morning gets a look every morning
WAKE_EVERY = 3600             # the watcher asks every hour whether a look is due (check() decides)
RETRY_FAILED = 12 * 3600
LONGEST_WAIT = 86400          # a wait GitHub asked for, or a time noted, is never believed to last longer than this
WARN_DAYS = 14
ROOM_NEEDED = 2200 * 1000 * 1000
HELPER = "/usr/libexec/dadsfam-meerkat/install-update"
STRONG_DAYS = 21              # from here on the "behind" note says so more strongly

# The version of this program's own code, as it was when it started. A watcher that runs on after a DadsFam update has
# the old code in memory; it must not put the new layer on with it (Stale), it starts itself again instead.
CODE = util.Places().installed_version()


class Stale(Exception):
    """This program was updated while it ran: start it again before doing anything more."""


class Problem(Exception):
    """Something that went wrong, in words for people. offline: nothing could be reached. held: the tag of a newer
    engine that didn't pass the start test (the one in use stays; that is "held", not a problem)."""

    def __init__(self, text, offline=False, held=None):
        super().__init__(text)
        self.offline = offline
        self.held = held


OFFLINE = "DadsFam Meerkat couldn't reach the internet. Check that you're connected, then try again."
CLOSED = "it closed straight after starting on this computer"


def until_words(t):
    """A time GitHub asked to wait until, the way a person says it: "14:05", or "14:05 tomorrow"."""
    when, today = time.localtime(t), time.localtime()
    hm = time.strftime("%H:%M", when)
    return hm if (when.tm_year, when.tm_yday) == (today.tm_year, today.tm_yday) else f"{hm} tomorrow"


def wait_words(t, first=False):
    """GitHub allows each internet address a number of questions an hour, shared by every computer behind it."""
    if first:
        return (f"GitHub, where the engine comes from, asked DadsFam Meerkat to wait a little. Please try again after "
                f"{until_words(t)}.")
    return f"GitHub asked DadsFam Meerkat to wait before looking for updates again. It looks again after {until_words(t)}."


BLOCKED = ("Windows stopped the browser engine from starting: a rule on this computer only lets signed programs run, "
           "and the engine from ungoogled-chromium isn't signed.")


def words_for(e):
    if isinstance(e, Problem):
        return str(e)
    if isinstance(e, Stale):
        return "DadsFam Meerkat was updated just now. Please open it again."
    if isinstance(e, lay.UblockFailed):
        return "uBlock Origin couldn't be put in. DadsFam Meerkat keeps what you have and tries again later."
    if isinstance(e, net.NetError):
        if e.wait:
            return wait_words(e.retry_at, first=True)
        if e.offline:
            return OFFLINE
        return "The engine's records couldn't be read. Please try again later."
    if isinstance(e, net.BadFile):
        return "The download didn't match its checksum, so it wasn't used. Please try again."
    if isinstance(e, OSError):
        return f"Something on this computer got in the way ({e.strerror or e}). Please try again."
    return f"Something went wrong ({type(e).__name__}). Please try again."


class Updater:
    def __init__(self, places=None, platform=None, report=None):
        self.p = places or util.Places()
        self.platform = platform or util.PLATFORM
        self.layer = lay.Layer(self.p.layer)
        with open(os.path.join(self.p.install, "release-key.pem"), encoding="ascii") as f:
            self.key = sigfile.raw_public(f.read())
        self.report = report or (lambda info: None)
        os.makedirs(self.p.data, exist_ok=True)
        self.p.mark_data_place()
        util.set_log(self.p.log)
        self.state = util.read_json(self.p.state, {}) or {}
        self.sane_times()
        self.cache = net.Cache(os.path.join(self.p.data, "github-cache.json"))
        self.lock = util.Lock(self.p.lock)
        self.stop = None
        self.stop_checked = False     # GitHub's stop list was fetched and checked in this run (or GitHub has none, 404)
        self._said = 0.0
        self.busy = None              # (state, message) while working, for status.json
        self.should_stop = lambda: False   # the window sets this when the person closes it

    # ------------------------------------------------------------------ small things

    def save(self):
        util.write_json(self.p.state, self.state, 0o600)

    def reload(self):
        """state.json as it is now: another updater may have changed it while this one waited for the lock."""
        self.state = util.read_json(self.p.state, {}) or {}
        self.sane_times()

    def sane_times(self):
        """Times noted earlier that lie ahead (the clock was put back, or was wrong for a while) don't silence the
        updater: a look noted in the future counts as never done, and no wait lasts longer than a day."""
        now = util.now()
        if self.state.get("last_check", 0) > now + 300:
            self.state.pop("last_check", None)
        if self.state.get("wait_until", 0) > now + LONGEST_WAIT:
            self.state["wait_until"] = now + 3600
        for f in (self.state.get("failed") or {}).values():
            if isinstance(f, dict) and f.get("when", 0) > now + 300:
                f["when"] = now
        rf = self.state.get("rebuild_failed")
        if isinstance(rf, dict) and rf.get("when", 0) > now + 300:
            rf["when"] = now
        lu = self.state.get("layer_update")
        if isinstance(lu, dict) and lu.get("asked", 0) > now + 300:
            lu["asked"] = 0                 # asked "in the future": the question comes again at the next look
        self.state.pop("previous", None)    # the fallback is the confirmed folder (test builds before 1.0.0 kept this)

    def code_is_current(self):
        if CODE != self.p.installed_version():
            raise Stale(f"DadsFam Meerkat {self.p.installed_version()} was installed while {CODE} was running")

    def tell(self, step, text, got=None, total=None):
        info = {"step": step, "text": text, "got": got, "total": total}
        self.report(info)
        now = time.monotonic()
        if step != "downloading" or now - self._said > 2:
            self._said = now
            words = text if got is None else f"{text} ({util.size_words(got)} of {util.size_words(total)})"
            self.busy = ("working", words)
            self.write_status()

    def package_kind(self):
        kind = util.read_text(os.path.join(self.p.install, "PACKAGE")).strip()
        return kind if kind in ("rpm", "pacman", "exe") else None

    # ------------------------------------------------------------------ the engine in use

    def current(self):
        if util.WINDOWS:
            name = util.read_text(self.p.current).strip()
            folder = os.path.join(self.p.engines, name) if name and os.sep not in name and "/" not in name else None
        else:
            folder = os.path.realpath(self.p.engine_link) if os.path.islink(self.p.engine_link) else None
        if not folder or not os.path.isfile(os.path.join(folder, eng.program(self.platform))):
            return None
        if os.path.dirname(os.path.realpath(folder)) != os.path.realpath(self.p.engines):
            return None
        return folder

    def switch(self, folder):
        name = os.path.basename(folder)
        if util.WINDOWS:
            util.atomic_write(self.p.current, name + "\n")
        else:
            tmp = self.p.engine_link + ".new"
            if os.path.lexists(tmp):
                os.unlink(tmp)
            os.symlink(os.path.join("engines", name), tmp)
            os.replace(tmp, self.p.engine_link)
        util.log(f"now in use: {name}")

    def in_use(self, folder):
        real = os.path.normcase(os.path.realpath(folder)) + os.sep
        if util.WINDOWS:
            return any(os.path.normcase(p).startswith(real) for _, p in _windows_programs())
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                exe = os.readlink(f"/proc/{pid}/exe")
            except OSError:
                continue
            if exe.startswith(real):
                return True
        return False

    def tidy(self):
        """Engine folders that are neither in use, nor open, nor the one that last really ran (the one to fall back
        to), and leftovers of an interrupted update."""
        if not os.path.isdir(self.p.engines):
            return
        cur = self.current()
        keep = {os.path.basename(cur) if cur else None, self.state.get("confirmed")}
        for n in sorted(os.listdir(self.p.engines)):
            path = os.path.join(self.p.engines, n)
            if n in keep or not os.path.isdir(path) or os.path.islink(path):
                continue
            if self.in_use(path):
                continue
            remove_tree(path)
            util.log(f"tidied away: {n}")
        if os.path.isdir(self.p.downloads):
            for n in os.listdir(self.p.downloads):
                path = os.path.join(self.p.downloads, n)
                if n.endswith((".part", ".part.json")) and time.time() - os.path.getmtime(path) < 7 * 86400:
                    continue                                  # a download that goes on next time
                if os.path.isfile(path) and n not in self.state.get("keep_downloads", []):
                    os.unlink(path)

    # ------------------------------------------------------------------ status.json, for the Shield panel

    def status(self):
        cur = self.current()
        info = lay.info(cur) if cur else {}
        tags = [tuple(t) for t in self.state.get("tags", [])]
        days, newest = (0, None)
        if tags and info.get("engine"):
            days, newest = eng.behind(info["engine"], tags, util.now())
        elif tags:
            newest = max(tags, key=lambda t: util.version_key(t[0]))[0]
        if self.busy:
            st, msg = self.busy
        else:
            st, msg = self.state.get("update", ["idle", "Up to date."])
        checked = self.state.get("last_check")
        return {"layer": self.layer.version, "engine": info.get("engine"), "engine_date": info.get("engine_date"),
                "newest": newest, "behind_days": days, "warn": days > WARN_DAYS, "strong": days > STRONG_DAYS,
                "checked": util.iso(checked) if checked else None, "ublock": info.get("ublock"),
                "own_top": info.get("level") == "full" if cur else None,
                "update": {"state": st, "message": msg}}

    def write_status(self):
        st = self.status()
        try:
            util.write_json(self.p.status, st)
        except OSError:
            pass
        if not os.path.isdir(self.p.engines):
            return st
        for n in os.listdir(self.p.engines):
            folder = os.path.join(self.p.engines, n, "extensions", "meerkat")
            if os.path.isfile(os.path.join(folder, "manifest.json")):
                try:
                    util.write_json(os.path.join(folder, "status.json"), st)
                except OSError:
                    pass
        return st

    def set_update(self, state, message):
        self.state["update"] = [state, message]
        self.busy = None
        self.save()
        self.write_status()

    # ------------------------------------------------------------------ making an engine folder

    def ublock_options(self):
        """Every uBlock Origin we have: (version, path, bundled), newest first. Held-back and stopped ones are left out,
        except the one that came with the package, which is always the last one to try."""
        bundled = self.layer.bundled_ublock()
        paths = [bundled] if bundled else []
        store = os.path.join(self.p.data, "ublock")
        if os.path.isdir(store):
            paths += [os.path.join(store, n) for n in sorted(os.listdir(store)) if n.endswith(ublock.CRX)]
        held = self.state.get("ublock_held") or {}
        out = []
        for path in paths:
            v = self.ubo_version(path)
            if not v or not util.simple_version(v) or v in self.stopped("ublock"):
                continue
            if v in held and path != bundled:
                continue
            out.append((v, path, path == bundled))
        out.sort(key=lambda t: (util.simple_version(t[0]), not t[2]), reverse=True)
        return out

    def ubo_version(self, path):
        """The version of a uBlock Origin file: a .crx with uBlock Origin's signature, or the package's own archive."""
        return ublock.version_of(path, self.layer.ublock_dir())

    def ublock_choice(self, skip=()):
        """The newest uBlock Origin we have that is properly signed, not stopped and not held back."""
        for v, path, _ in self.ublock_options():
            if path not in skip:
                return path
        bundled = self.layer.bundled_ublock()
        v = self.ubo_version(bundled) if bundled else None
        if v and v in self.stopped("ublock"):
            raise Problem(f"The uBlock Origin that came with DadsFam Meerkat ({v}) is on DadsFam's stop list, and no "
                          "newer one could be fetched yet. DadsFam Meerkat tries again at its next look; please make "
                          "sure this computer is online.")
        raise Problem("uBlock Origin is missing from the package. Please install DadsFam Meerkat again.")

    def hold_ublock(self, version, why):
        """A uBlock Origin version that the layer can't take, or that doesn't work with it: not used again (a newer one
        is tried when it comes out), and its file goes."""
        util.log(f"uBlock Origin {version} held back: {why}")
        self.state.setdefault("ublock_held", {})[version] = {"when": util.now(), "why": str(why)[:300]}
        store = os.path.join(self.p.data, "ublock")
        crx = os.path.join(store, ublock.crx_name(version))
        if os.path.isfile(crx) and os.path.realpath(store) != os.path.realpath(self.layer.ublock_dir()):
            try:
                os.unlink(crx)
            except OSError:
                pass
        self.save()

    def _layer_and_test_with(self, folder, tag, facts, levels, crx):
        """(ok, level or why, what failed: None, "ublock", "layer" or "engine")."""
        why = "the start test didn't run"
        if self.stopped_top(tag):
            util.log(f"DadsFam's stop list: engine {tag} keeps its own top bar")
            levels = [n for n in levels if n != "full"]
        for level in levels:
            self.tell("layering", "Putting DadsFam's safety layer on it")
            try:
                lay.apply(folder, self.platform, self.layer, level, crx, facts, util.log)
            except lay.WordsFailed as e:
                util.log(f"the words couldn't be put in ({e}); trying with the engine's own")
                why = f"the words couldn't be put in: {e}"
                continue
            except lay.TopFailed as e:
                util.log(f"DadsFam's top bar couldn't be put in ({e}); trying with the engine's own")
                why = f"DadsFam's top bar couldn't be put in: {e}"
                continue
            except lay.PagesFailed as e:
                util.log(f"DadsFam's look couldn't be put on the engine's pages ({e}); trying with the engine's own")
                why = f"the look couldn't be put on the engine's pages: {e}"
                continue
            except lay.UblockFailed as e:
                lay.restore_originals(folder)
                return False, f"uBlock Origin couldn't be put in ({e})", "ublock"
            except lay.PolicyPlaceFailed as e:
                return False, f"DadsFam's policy place couldn't be put in ({e})", "engine"
            self.tell("testing", "Making sure it starts")
            try:
                ok, msg = selftest.run(folder, self.platform, tag)
                if not ok and level == "full" and not msg.startswith(selftest.ADMIN):
                    # a computer that is very busy, or short of memory, can fail a test once: the top bar isn't taken
                    # away until the next engine for that
                    util.log(f"start test, level {level}: failed ({msg}); once more")
                    ok, msg = selftest.run(folder, self.platform, tag)
            except selftest.Blocked as e:
                util.log(f"start test: Windows wouldn't start the engine ({e})")
                lay.restore_originals(folder)
                raise Problem(BLOCKED) from None
            util.log(f"start test, level {level}, uBlock Origin {self.ubo_version(crx)}: "
                     f"{'passed' if ok else 'FAILED'} ({msg})")
            if ok:
                return True, level, None
            why = msg
            lay.restore_originals(folder)
            if level == "full" and not msg.startswith(selftest.ADMIN):
                continue                         # whatever it is, it may be the top bar: the next one is without it
            if msg.startswith(selftest.PAGES):
                continue                         # only its pages don't work with our look: it gets its own pages back
            if msg.startswith(selftest.LAYER):
                return False, why, "layer"   # the engine ran and showed its page, so our words aren't in the way
            if msg.startswith(selftest.ADMIN):
                return False, why, "admin"   # an administrator's settings may be what failed it: not the words either
        return False, why, "engine"

    def layer_and_test(self, folder, tag, facts, levels=lay.LEVELS):
        """The layer on a new folder, then the start test; with the engine's own words if ours are in the way. When the
        newest uBlock Origin can't be put in, or the start test finds the layer not working with it, the one before it is
        tried (in the end the one that came with the package). If that one works, the newer one is held back: it was
        uBlock Origin, not the engine. Returns (ok, level or why)."""
        tried, failures = [], []
        while len(tried) < 3:
            try:
                crx = self.ublock_choice(skip=tried)
            except Problem:
                if not tried:
                    raise
                break
            ok, result, part = self._layer_and_test_with(folder, tag, facts, levels, crx)
            if ok:
                for bad, why, _ in failures:
                    self.hold_ublock(self.ubo_version(bad), why)
                return True, result
            if part in ("engine", "admin"):
                return False, result
            failures.append((crx, result, part))
            tried.append(crx)
        for bad, why, part in failures:
            if part == "ublock":          # it couldn't even be put in: that is about uBlock Origin itself
                self.hold_ublock(self.ubo_version(bad), why)
        if failures and all(part == "ublock" for _, _, part in failures):
            raise lay.UblockFailed(failures[0][1])
        return False, failures[0][1] if failures else "the start test didn't run"

    def confirmed_folder(self):
        """The engine folder that last really ran (cli.watch saw a browser from it run for a minute), when it is still
        here and whole."""
        name = self.state.get("confirmed")
        if not name or os.sep in name or "/" in name or name in (".", ".."):
            return None
        folder = os.path.join(self.p.engines, name)
        if not os.path.isfile(os.path.join(folder, eng.program(self.platform))) or not lay.info(folder).get("engine"):
            return None
        return folder

    def fallback_folder(self):
        """Where a folder that closes straight after starting goes back to: the confirmed folder, when it isn't the one
        in use and DadsFam's stop list names neither its engine nor its uBlock Origin. Never a folder that never ran."""
        folder = self.confirmed_folder()
        if not folder or folder == self.current():
            return None
        info = lay.info(folder)
        if self.stopped_engine(info.get("engine")) or info.get("ublock") in self.stopped("ublock"):
            util.log(f"{os.path.basename(folder)} isn't gone back to: DadsFam's stop list names its engine or its "
                     "uBlock Origin")
            return None
        return folder

    # What closed straight after starting on this computer, and isn't tried here again: engine builds (by tag), and
    # DadsFam's layer with a uBlock Origin on an engine that runs ("tag|layer|ublock").
    def closed_here(self, kind):
        return (self.state.get("closed_here") or {}).get(kind) or {}

    def build_name(self, tag, crx):
        return f"{tag}|{self.layer.version}|{self.ubo_version(crx) if crx else ''}"

    def layer_closed_here(self, folder):
        """Would putting this version's layer on folder (with the uBlock Origin it would get) make what closed here
        before? Then the folder keeps the layer it has."""
        try:
            crx = self.ublock_choice()
        except Problem:
            return False
        return self.build_name(lay.info(folder).get("engine"), crx) in self.closed_here("layer")

    def install_engine(self, c):
        """Download (going on where an earlier try stopped), unpack, layer, test, switch. When the confirmed folder has
        this engine (DadsFam's stop list moved off a newer one), it is used again instead of being downloaded."""
        os.makedirs(self.p.engines, exist_ok=True)
        self.tidy()                                   # leftovers of an update that was cut off
        kept = self.confirmed_folder()
        if kept and kept != self.current() and lay.info(kept).get("engine") == c.tag and lay.info(kept).get("sha256") == c.sha256:
            util.log(f"engine {c.tag}: the folder that last ran is used again")
            return self.back_to(kept, f"engine {c.tag} again")
        if shutil.disk_usage(self.p.data).free < ROOM_NEEDED:
            raise Problem("There isn't enough free space on this computer. DadsFam Meerkat needs about 2 GB.")
        archive = os.path.join(self.p.downloads, c.name)
        self.state["keep_downloads"] = [c.name]
        self.save()
        self.tell("downloading", "Downloading the browser engine from ungoogled-chromium", 0, c.size)
        try:
            net.download(c.url, archive, c.size, c.sha256,
                         progress=lambda got, total: self.tell("downloading", "Downloading the browser engine from ungoogled-chromium", got, total),
                         should_stop=self.should_stop)
        except net.BadFile as e:
            self.failed(c.tag, "download")
            util.log(f"engine {c.tag}: {e}")
            raise Problem(f"The engine that was downloaded ({c.tag}) isn't the file that both records describe, so it "
                          "was thrown away and the one you have stays. It is tried again later.") from e
        seen = self.state.setdefault("seen", {})
        seen[c.name] = c.sha256
        self.save()
        name = f"{c.tag}_{time.strftime('%Y%m%d-%H%M%S')}"
        new = os.path.join(self.p.engines, name + ".new")
        if os.path.exists(new):
            remove_tree(new)
        facts = {"engine": c.tag, "engine_date": util.day(c.published) if c.published else None, "file": c.name,
                 "sha256": c.sha256}
        try:
            self.tell("unpacking", "Unpacking it")
            eng.unpack(archive, new, self.platform,
                       progress=lambda got, total: self.report({"step": "unpacking", "text": "Unpacking it", "got": got, "total": total}))
            ok, level = self.layer_and_test(new, c.tag, facts)
            if ok:
                folder = os.path.join(self.p.engines, name)
                util.rename(new, folder)
        except BaseException:
            remove_tree(new)                    # no half-made folder is ever left behind
            raise
        if not ok:
            remove_tree(new)
            admin = str(level).startswith(selftest.ADMIN)
            self.failed(c.tag, level, admin=admin)
            util.log(f"engine {c.tag} held back: {level}")
            raise Problem(f"The new engine ({c.tag}) didn't pass DadsFam's start test ({level}), so the one you have "
                          "stays. It is tried again later."
                          + (" An administrator's policy settings can stop the test: see \"Your own settings\" in "
                             "DadsFam Meerkat's README." if admin else ""), held=c.tag)
        self.switch(folder)          # the confirmed folder stays as it is: it is the one to go back to
        self.state["keep_downloads"] = []
        self.state.get("failed", {}).pop(c.tag, None)     # not "closed_here": a headless test can't clear that
        self.state.pop("quick_exits", None)
        self.save()
        try:
            os.unlink(archive)
        except OSError:
            pass
        self.tidy()
        return folder

    def back_to(self, folder, why, as_it_ran=False):
        """Uses an engine folder that is already here again (the confirmed one), with this version's layer put on again
        if it carries an older one; as_it_ran (after a quick exit): exactly as it last ran. It stays confirmed only if
        it was: going back never makes a folder count as one that ran."""
        if not as_it_ran and lay.info(folder).get("layer") != self.layer.version and not self.layer_closed_here(folder):
            return self.rebuild(why, source=folder)
        self.switch(folder)
        self.state.pop("quick_exits", None)
        self.save()
        self.tidy()
        return folder

    def failed(self, tag, why, admin=False):
        """An engine that didn't work out is tried again after RETRY_FAILED, three times at most. admin: it failed while
        an administrator's policy settings were in place and the test couldn't be kept apart from them: held and tried
        again later, but not counted, so never refused for good on that account."""
        f = self.state.setdefault("failed", {}).setdefault(tag, {"tries": 0})
        f.update({"tries": f["tries"] + (0 if admin else 1), "when": util.now(), "why": why})
        if admin:
            f["admin"] = True
        else:
            f.pop("admin", None)
        self.save()

    def rebuild(self, why, source=None):
        """A new folder from the one in use (or source), with the layer put on again: after a DadsFam update or a new
        uBlock Origin. The engine's files are shared, so this takes seconds and little room. Whatever goes wrong, no
        half-made folder stays behind, and the same thing isn't tried again for RETRY_FAILED (a failure that lasts
        would otherwise cost a copy and a start test at every look)."""
        cur = source or self.current()
        if not cur:
            return None
        info = lay.info(cur)
        tag = info.get("engine")
        crx = self.ublock_choice()
        if self.build_name(tag, crx) in self.closed_here("layer"):
            raise Problem(f"DadsFam's layer {self.layer.version} with uBlock Origin {self.ubo_version(crx)} made the "
                          f"browser close straight after starting on this computer, so it isn't put on engine {tag} "
                          "again.")
        attempt = f"{self.layer.version}|{os.path.basename(cur)}|{os.path.basename(crx)}"
        rf = self.state.get("rebuild_failed") or {}
        if rf.get("attempt") == attempt and util.now() - rf.get("when", 0) < RETRY_FAILED:
            raise Problem(f"DadsFam's layer couldn't be put on again ({rf.get('why')}); the browser goes on as it was. "
                          "It is tried again later.")
        name = f"{tag}_{time.strftime('%Y%m%d-%H%M%S')}"
        self.tell("layering", f"Putting DadsFam's layer on again ({why})")
        self.tidy()
        tmp = None
        try:
            tmp = lay.clone(cur, os.path.join(self.p.engines, name))
            facts = {k: info.get(k) for k in ("engine", "engine_date", "file", "sha256")}
            ok, level = self.layer_and_test(tmp, tag, facts)
            made = lay.info(tmp) if ok else {}
            if ok and source is None and all(made.get(k) == info.get(k) for k in ("layer", "ublock", "level")):
                # a new uBlock Origin that didn't work, so the one in use was put in again: nothing gained
                util.log(f"{why}: nothing new came of it; the browser goes on with {os.path.basename(cur)}")
                return cur
            if ok:
                folder = os.path.join(self.p.engines, name)
                util.rename(tmp, folder)
                tmp = None
        except Problem:
            raise
        except Exception as e:  # noqa: BLE001 - recorded, and the browser goes on as it was
            self.state["rebuild_failed"] = {"attempt": attempt, "when": util.now(), "why": f"{type(e).__name__}: {e}"[:300]}
            self.save()
            raise Problem(f"DadsFam's layer couldn't be put on again ({type(e).__name__}); the browser goes on as it "
                          "was. It is tried again later.") from e
        finally:
            if tmp:
                remove_tree(tmp)
        if not ok:
            self.state["rebuild_failed"] = {"attempt": attempt, "when": util.now(), "why": str(level)[:300]}
            self.save()
            raise Problem(f"DadsFam's layer couldn't be put on again ({level}); the browser goes on as it was.")
        self.switch(folder)          # the confirmed folder stays as it is: it is the one to go back to
        self.state.pop("quick_exits", None)
        self.state.pop("rebuild_failed", None)
        self.save()
        self.tidy()
        return folder

    # ------------------------------------------------------------------ a new engine that doesn't start for real

    def browser_ran(self, engine_name):
        """The browser ran properly from this engine folder: it counts as working from now on."""
        if not self.lock.take(wait=120):
            return
        try:
            self.reload()
            if self.state.get("confirmed") != engine_name or self.state.get("quick_exits"):
                self.state["confirmed"] = engine_name
                self.state.pop("quick_exits", None)
                self.save()
        finally:
            self.lock.drop()

    def quick_exit(self, engine_name, crashed):
        """The browser from this engine folder ended within seconds of starting. Twice in a row, before it ever ran
        properly, and not because the person closed it (crashed): the folder that last ran is used again, exactly as
        it ran, and what changed since (the engine, DadsFam's layer or uBlock Origin) isn't tried on this computer
        again. Returns True when it went back."""
        if not crashed:
            return False
        if not self.lock.take(wait=300):
            return False
        try:
            self.reload()
            return self._quick_exit(engine_name)
        finally:
            self.lock.drop()

    def _quick_exit(self, engine_name):
        if self.state.get("confirmed") == engine_name:
            return False
        cur = self.current()
        if not cur or os.path.basename(cur) != engine_name:
            return False
        q = self.state.get("quick_exits") or {}
        count = (q.get("count", 0) if q.get("engine") == engine_name else 0) + 1
        self.state["quick_exits"] = {"engine": engine_name, "count": count, "when": util.now()}
        self.save()
        util.log(f"the browser from {engine_name} ended straight after starting ({count})")
        if count < 2:
            return False
        self.kept_stop_list()
        bad, ran = lay.info(cur), self.confirmed_folder()
        good = lay.info(ran) if ran else {}
        tag = bad.get("engine")
        if not ran:
            # nothing has run here yet, so nothing shows what is at fault, and there is nothing to go back to
            self.set_update("problem", f"The engine ({tag}) keeps closing straight after starting. No engine has run "
                            "on this computer before, so there is none to go back to; DadsFam Meerkat tries a newer "
                            "engine when it comes out.")
            return False
        what = ("engine" if good.get("engine") != tag else "layer" if good.get("layer") != bad.get("layer")
                else "ublock" if good.get("ublock") != bad.get("ublock") else None)
        if what is None:
            util.log(f"{engine_name} is what last ran here, as far as the engine, the layer and uBlock Origin go; "
                     "nothing to go back to")
            return False
        closed = self.state.setdefault("closed_here", {})
        if what == "engine":
            closed.setdefault("engine", {})[tag] = {"when": util.now(), "folder": engine_name}
        else:
            closed.setdefault("layer", {})[f"{tag}|{bad.get('layer')}|{bad.get('ublock')}"] = {"when": util.now()}
        self.save()
        if what == "ublock" and bad.get("ublock"):
            self.hold_ublock(bad["ublock"], "the browser closed straight after starting with it")
        util.log(f"{engine_name}: {what} closed straight after starting on this computer; not tried here again")
        target = self.fallback_folder()
        if not target:
            if what == "engine":
                self.state["look_after_wait"] = True          # the next look comes at once, for another engine
            self.set_update("problem", f"The newest engine ({tag}) closed straight after starting on this computer, "
                            "and the one that last worked can't be used again (DadsFam's stop list names it, or it "
                            "is gone), so DadsFam Meerkat looks for another engine."
                            if what == "engine" else
                            "The browser closed straight after starting on this computer, and the folder that last "
                            "worked can't be used again (DadsFam's stop list names it, or it is gone). DadsFam "
                            "Meerkat tries again with the next update.")
            return False
        try:
            self.back_to(target, "the folder that last ran", as_it_ran=True)
        except Exception as e:  # noqa: BLE001
            util.log(f"going back to {os.path.basename(target)} didn't work: {type(e).__name__}: {e}")
            return False
        if what == "layer" and bad.get("layer") == self.layer.version:
            # This version's layer stays off this engine (layer_closed_here); the starters, which only compare
            # .layer-version with the installed version, are told that this folder is what this version uses here.
            util.atomic_write(os.path.join(target, ".layer-version"), self.layer.version + "\n")
        if what == "engine":
            words = (f"The newest engine ({tag}) closed straight after starting on this computer, so DadsFam Meerkat "
                     f"went back to the engine that last worked ({good.get('engine')}). Engine {tag} isn't used on "
                     "this computer again; the next newer engine is tried as usual.")
        elif what == "layer":
            words = (f"DadsFam's layer {bad.get('layer')} made the browser close straight after starting on this "
                     f"computer, so DadsFam Meerkat went back to the layer that last worked ({good.get('layer')}). "
                     f"Layer {bad.get('layer')} isn't put on this engine again.")
        else:
            words = (f"uBlock Origin {bad.get('ublock')} made the browser close straight after starting on this "
                     f"computer, so DadsFam Meerkat went back to uBlock Origin {good.get('ublock')}, which last "
                     f"worked. uBlock Origin {bad.get('ublock')} isn't used again; a newer one is tried when it "
                     "comes out.")
        self.set_update("problem", words)
        return True

    # ------------------------------------------------------------------ looking for new versions

    def stop_copies(self):
        return [(os.path.join(d, "stoplist.json"), os.path.join(d, "stoplist.json.sig")) for d in (self.p.data, self.p.install)]

    def kept_stop_list(self):
        """Without asking GitHub: the newest signed stop list on this computer (kept at the last good fetch, or the one
        that came with the package), when none was fetched in this run."""
        if self.stop is None:
            self.stop = stoplist.kept_copy(self.stop_copies(), self.key, self.state.get("stop_serial", 0))
            self.note_stop_list()
        return self.stop

    def note_stop_list(self):
        """What the stop list in hand names, also kept in state.json: should no signed copy be readable later (deleted
        or damaged), what DadsFam stopped stays stopped."""
        if self.stop is not None:
            self.state["stopped"] = {"serial": self.stop.serial, "engine": sorted(self.stop.engine),
                                     "ublock": sorted(self.stop.ublock), "layer": sorted(self.stop.layer),
                                     "top": sorted(self.stop.top)}

    def stopped(self, kind):
        """The versions of kind ("engine", "ublock", "layer" or "top") that DadsFam's stop list names: the list in hand, or
        else what the last one seen named."""
        if self.stop is not None:
            return getattr(self.stop, kind)
        return set((self.state.get("stopped") or {}).get(kind) or [])

    def stopped_engine(self, tag):
        """Does DadsFam's stop list name this engine? An entry names a Chromium build: the Linux tag (159.0.8154.112-1)
        also stops the Windows build of it (159.0.8154.112-1.1), and a bare version (159.0.8154.112) every build of it."""
        if not tag:
            return False
        return bool({tag, builds_of(tag), util.engine_number(tag)} & self.stopped("engine"))

    def stopped_top(self, tag):
        """Does DadsFam's stop list say that this engine keeps its own top bar? For one on which DadsFam's turns out not
        to work after all, without holding the engine itself back: entries as for engines, or a whole Chromium version
        (160), or "all"."""
        number = util.engine_number(tag) if tag else ""
        return bool({"all", number.split(".")[0], number, tag, builds_of(tag)} & self.stopped("top")) if tag else False

    def fetch_stop_list(self):
        copies = self.stop_copies()
        self.stop_wait = None
        self.stop_checked = False
        try:
            self.stop = stoplist.fetch(self.key, self.state.get("stop_serial", 0), copies=copies)
        except stoplist.StopListError as e:
            self.stop = None
            self.stop_offline, self.stop_status = e.offline, getattr(e, "status", None)
            if e.retry_at:
                self.stop_wait = e.retry_at
            util.log(f"stop list: {e}")
            return str(e)
        if self.stop.copy:
            util.log(f"stop list: GitHub has none (404), so the signed copy {self.stop.copy} is used (number {self.stop.serial})")
        else:
            try:
                stoplist.keep(self.stop, self.p.data)
            except OSError as e:
                util.log(f"stop list: couldn't keep a copy ({e})")
        self.state["stop_serial"] = self.stop.serial
        self.note_stop_list()
        self.stop_checked = True
        return None

    def wait_from(self, e):
        """When e is GitHub asking to wait (403, 429), the time not to ask before; else None."""
        if isinstance(e, net.NetError) and e.wait:
            return e.retry_at
        return None

    def engine_news(self, current_tag):
        """Whether GitHub's API needs asking about engines: only when GitHub's feed of releases (which costs nothing from
        the API's hourly allowance) shows one newer than the engine in use, when there is none in use, when DadsFam's
        stop list names the one in use, or when the feed can't be read."""
        if not current_tag or self.stopped_engine(current_tag) or current_tag in self.closed_here("engine"):
            return True
        try:
            tags = eng.feed_tags(self.platform, cache=self.cache)
        except net.NetError as e:
            if e.wait:
                raise
            util.log(f"engine feed: {e}; asking GitHub's API instead")
            return True
        mine = util.version_key(current_tag)
        return mine is None or not tags or any(util.version_key(t) > mine for t in tags)

    def newer_in_feed(self, url, have, missing_ok=False):
        """Whether GitHub's feed of releases at url lists a release (numbers only: 1.78.0, v1.0.1; test releases such
        as 1.78.1b0 don't count) newer than have. True when the feed can't be read, or (unless missing_ok) has no
        release with such a number in it (its last few entries could all be test releases), so the API is asked as
        before; False when the project has no feed or no releases yet (404, or none at all) and missing_ok."""
        try:
            tags = net.feed_tags(url, cache=self.cache, accept_missing=missing_ok)
        except net.NetError as e:
            if e.wait:
                raise
            util.log(f"{url}: {e}; asking GitHub's API instead")
            return True
        if tags is None:
            return False
        mine = util.simple_version(have)
        numbered = [v for v in (util.simple_version(t[1:] if t[:1] in "vV" else t) for t in tags) if v]
        if not numbered:
            return not missing_ok
        return any(mine is None or v > mine for v in numbered)

    def engine_choice(self, now, current_tag):
        """The newest engine that passes every check, and the reasons the newer ones didn't."""
        if not self.engine_news(current_tag):
            return None, []
        releases = eng.list_releases(self.platform, cache=self.cache)
        found = eng.candidates(self.platform, releases, self.state.get("seen"))
        mine = util.version_key(current_tag) if current_tag else None
        # the engine in use may be left for an older one when DadsFam's stop list names it, or when it closed straight
        # after starting on this computer and there was nothing to go back to
        leave = self.stopped_engine(current_tag) or current_tag in self.closed_here("engine")
        notes = []
        for c in found:
            if mine and c.key() <= mine and not leave:
                break                                          # nothing newer than what is in use passes
            if c.refused:
                notes.append(c)
                continue
            if c.tag in self.closed_here("engine"):
                c.refused.append(CLOSED)                       # for good: a headless test passing says nothing here
                notes.append(c)
                continue
            f = self.state.get("failed", {}).get(c.tag)
            if f and (f["tries"] >= 3 or now - f["when"] < RETRY_FAILED):
                c.refused.append("it didn't pass the start test")
                notes.append(c)
                continue
            # A new engine needs today's stop list: a kept copy only ever stops things (GitHub's copy may name more)
            if self.stop is None or not self.stop_checked:
                c.refused.append("DadsFam's stop list couldn't be checked")
            elif self.stopped_engine(c.tag):
                c.refused.append("DadsFam's stop list says no")
            if not c.refused:
                eng.check_builds(c, eng.builds_record(self.platform, c.tag))
            if not c.refused:
                eng.check_time(c, net.trusted_now(now))
            if c.refused:
                notes.append(c)
                continue
            if c.tag == current_tag:
                break
            return c, notes
        return None, notes

    def check_engine(self, now):
        cur = self.current()
        tag = lay.info(cur).get("engine") if cur else None
        c, notes = self.engine_choice(now, tag)
        for n in notes:
            util.log(f"engine {n.tag} not used: {'; '.join(n.refused)}")
        self.state["refused"] = {n.tag: n.refused for n in notes}
        if c is None:
            return None, notes
        util.log(f"engine {c.tag} passes every check; installing it")
        return self.install_engine(c), notes

    def check_ublock(self, now):
        cur = self.current()
        have = lay.info(cur).get("ublock") if cur else None
        if have and not self.newer_in_feed(ublock.FEED, have):
            return None
        r = ublock.latest(cache=self.cache)
        if have and util.simple_version(r.version) <= util.simple_version(have):
            return None
        if r.version in (self.state.get("ublock_held") or {}):
            return None                                        # it didn't work with the layer: wait for a newer one
        ublock.check_time(r, net.trusted_now(now))
        if self.stop is None or not self.stop_checked:
            r.refused.append("DadsFam's stop list couldn't be checked")
        elif r.version in self.stop.ublock:
            r.refused.append("DadsFam's stop list says no")
        if r.refused:
            util.log(f"uBlock Origin {r.version} not used: {'; '.join(r.refused)}")
            return None
        dest = os.path.join(self.p.data, "ublock", ublock.crx_name(r.version))
        self.tell("ublock", f"Getting uBlock Origin {r.version}")
        net.download(r.url, dest, r.size, r.sha256)
        try:
            with open(dest, "rb") as f:
                ublock.check_file(f.read(), r.version)
        except ValueError as e:
            os.unlink(dest)
            util.log(f"uBlock Origin {r.version} refused: {e}")
            return None
        if cur:
            self.rebuild(f"uBlock Origin {r.version}")          # falls back to the one before if this one doesn't work
        self.tidy_ublock()
        return r.version

    def tidy_ublock(self):
        """Downloaded uBlock Origin files that aren't needed any more: older than the one in use, held back or stopped.
        The one in use stays until a newer one has worked."""
        store = os.path.join(self.p.data, "ublock")
        cur = self.current()
        using = util.simple_version(lay.info(cur).get("ublock") or "") if cur else None
        if not os.path.isdir(store) or not using:
            return
        held = self.state.get("ublock_held") or {}
        for n in os.listdir(store):
            v = self.ubo_version(os.path.join(store, n)) if n.endswith(ublock.CRX) else None
            sv = util.simple_version(v or "")
            if not sv or sv < using or v in held or v in self.stopped("ublock"):
                try:
                    os.unlink(os.path.join(store, n))
                except OSError:
                    pass

    def ublock_in_use_stopped(self):
        cur = self.current()
        return bool(cur and lay.info(cur).get("ublock") in self.stopped("ublock"))

    def check_layer(self):
        kind = self.package_kind()
        if not kind:
            return None
        r = None
        if self.newer_in_feed(layerupdate.FEED, self.layer.version, missing_ok=True):
            r = layerupdate.latest(cache=self.cache)
        if r is None or util.simple_version(r.version) <= util.simple_version(self.layer.version):
            layerupdate.tidy(self.p.updates)
            self.state.pop("layer_update", None)
            return None
        if r.version in self.stopped("layer"):
            r.refused.append("DadsFam's stop list says no")
        if r.refused:
            util.log(f"DadsFam Meerkat {r.version} not offered: {'; '.join(r.refused)}")
            self.drop_layer_update()
            return None
        lu = self.state.get("layer_update") or {}
        folder = os.path.join(self.p.updates, r.version)
        if lu.get("version") != r.version or not os.path.exists(os.path.join(folder, layerupdate.package_name(kind, r.version))):
            self.tell("layer", f"Getting DadsFam Meerkat {r.version}")
            layerupdate.tidy(self.p.updates, r.version)
            layerupdate.fetch(r, kind, folder, self.key)
            self.state["layer_update"] = {"version": r.version, "kind": kind, "asked": 0}
            util.log(f"DadsFam Meerkat {r.version} downloaded and checked")
        if util.WINDOWS:
            util.atomic_write(os.path.join(self.p.updates, "ready.txt"),
                              os.path.join(folder, layerupdate.package_name(kind, r.version)) + "\n")
        return r.version

    def drop_layer_update(self):
        """Forgets a DadsFam update that was downloaded but mustn't be installed (any more). The caller holds
        update.lock, with state.json read after taking it (check, install_layer_update)."""
        self.state.pop("layer_update", None)
        layerupdate.tidy(self.p.updates)
        try:
            os.unlink(os.path.join(self.p.updates, "ready.txt"))
        except OSError:
            pass
        self.save()

    def refresh_tags(self):
        tags = eng.source_tags(cache=self.cache)
        self.state["tags"] = [list(t) for t in tags[:30]]

    # ------------------------------------------------------------------ what the starter and the window ask for

    def ready(self):
        """Is there an engine with this version of the layer on it (or one that keeps an older layer because this
        version's closed it straight after starting here)?"""
        cur = self.current()
        return bool(cur) and (lay.info(cur).get("layer") == self.layer.version or self.layer_closed_here(cur))

    def layer_again(self, network):
        """Before anything else in a look: DadsFam's stop list (from GitHub when network is True, otherwise the signed
        copy on this computer), then the layer put on again when this version's layer isn't on the engine in use yet
        (after a DadsFam update) or when the uBlock Origin or the top bar in use is on the stop list. A failure here never stops the
        rest of the look: the browser goes on with what it has."""
        why = self.fetch_stop_list() if network else None
        if self.stop is None:
            self.kept_stop_list()
        cur = self.current()
        if not cur:
            return why
        reason = None
        if lay.info(cur).get("layer") != self.layer.version and not self.layer_closed_here(cur):
            reason = f"DadsFam Meerkat {self.layer.version}"
        elif self.ublock_in_use_stopped():
            reason = f"uBlock Origin {lay.info(cur).get('ublock')} is on DadsFam's stop list"
        elif lay.info(cur).get("level") == "full" and self.stopped_top(lay.info(cur).get("engine")):
            reason = "DadsFam's stop list says to use the engine's own top bar"
        if reason:
            self.code_is_current()
            try:
                self.rebuild(reason)
            except Exception as e:  # noqa: BLE001 - logged; the browser goes on with the layer it has
                util.log(f"layer again: {words_for(e) if isinstance(e, Problem) else f'{type(e).__name__}: {e}'}")
        return why

    def first_run(self):
        """Makes sure there is an engine to start, with the window telling how far it is. Raises Problem."""
        self.tell("waiting", "Getting ready")
        if not self.lock.take(wait=900):
            raise Problem("Another update is still busy. Please try again in a minute.")
        try:
            self.reload()
            cur = self.current()
            if cur:
                if not self.ready():
                    self.layer_again(network=False)
                self.busy = None
                self.write_status()
                return self.current()
            waiting = self.state.get("wait_until", 0)
            if waiting > util.now():
                raise Problem(wait_words(waiting, first=True))
            self.tell("looking", "Checking DadsFam's safety list")
            why = self.fetch_stop_list()
            if why:
                if getattr(self, "stop_offline", False):
                    raise Problem(OFFLINE, offline=True)
                if self.stop_wait:
                    self.state["wait_until"] = self.stop_wait
                    self.save()
                    raise Problem(wait_words(self.stop_wait, first=True))
                if getattr(self, "stop_status", None):
                    # GitHub answered, but the list isn't there (or GitHub is having trouble): not this network's fault
                    raise Problem("DadsFam's safety list couldn't be found on GitHub just now, so no engine was "
                                  "installed. Please try again later.")
                if "couldn't be fetched" in why:
                    raise Problem("DadsFam Meerkat couldn't make a safe connection to GitHub, where its engine and "
                                  "DadsFam's safety list come from. Something on this network may be in the way. "
                                  "Please try again, or on another network.")
                raise Problem("DadsFam's safety list couldn't be checked, so no engine was installed. "
                              "Please try again later.")
            if not self.ublock_options():
                # the package's uBlock Origin is on DadsFam's stop list and no newer one is here yet: the newest one
                # uBlock Origin's page offers that may be used (ublock_choice says so when there is none)
                try:
                    self.check_ublock(util.now())
                except Exception as e:  # noqa: BLE001
                    util.log(f"first start: uBlock Origin: {type(e).__name__}: {e}")
            self.tell("looking", "Finding the newest checked engine")
            folder, notes, held = None, [], []
            for _ in range(3):
                try:
                    folder, notes = self.check_engine(util.now())
                    break
                except Problem as e:
                    if not e.held:
                        raise
                    held.append(e.held)
                    util.log(f"first start: {e} Trying the one before it.")   # the newest is tried again later
                except Exception as e:  # noqa: BLE001
                    util.log(f"first start: {type(e).__name__}: {e}")
                    if self.wait_from(e):
                        self.state["wait_until"] = self.wait_from(e)
                        self.save()
                    raise Problem(words_for(e), offline=net.is_offline_error(e)) from None
            if not folder and held:
                whys = [str((self.state.get("failed", {}).get(t) or {}).get("why", "")) for t in held]
                if any(w.startswith(selftest.ADMIN) for w in whys):
                    files = next(w for w in whys if w.startswith(selftest.ADMIN))[len(selftest.ADMIN):].split("): ", 1)[0]
                    raise Problem(f"The newest engines ({', '.join(held)}) didn't pass DadsFam's start test while an "
                                  f"administrator's policy settings are in place ({files}); such settings can stop the "
                                  "test. Please ask whoever set them, or try again later.")
                shield = all(w.startswith(selftest.LAYER) for w in whys)
                raise Problem(f"The newest engines ({', '.join(held)}) "
                              + ("don't work with DadsFam's Shield yet" if shield else "didn't pass DadsFam's start test")
                              + ", so none was installed. Please try again later.")
            if not folder:
                reasons = "; ".join(f"{n.tag}: {', '.join(n.refused)}" for n in notes[:3]) or "none was found"
                raise Problem(f"No engine passed DadsFam's checks right now ({reasons}). Please try again later.")
            try:
                self.refresh_tags()
            except net.NetError:
                pass
            self.state["last_check"] = util.now()
            self.state.pop("wait_until", None)
            self.state.pop("look_after_wait", None)
            self.set_update("idle", "Up to date.")
            return folder
        finally:
            self.busy = None
            self.lock.drop()

    HELD = {"it didn't pass the start test": "test", "DadsFam's stop list says no": "stop", CLOSED: "closed"}

    def held_engine(self):
        """The newest engine that is newer than the one in use but held back (it didn't pass the start test, or DadsFam's
        stop list names it), as (tag, "test"|"stop"); else None. Engines still in their 24-hour wait don't count."""
        for tag, why in sorted(self.state.get("refused", {}).items(), key=lambda kv: util.version_key(kv[0]) or (),
                               reverse=True):
            for w in why:
                if w in self.HELD:
                    return tag, self.HELD[w]
        return None

    def held_words(self, tag=None):
        found = (tag, "test") if tag else self.held_engine()
        tag, kind = found
        if kind == "stop":
            return (f"DadsFam has held back the newest engine ({tag}) while it is checked, so DadsFam Meerkat keeps the "
                    "one you have. It is tried again later.")
        if kind == "closed":
            return (f"The newest engine ({tag}) closed straight after starting on this computer, so DadsFam Meerkat "
                    "keeps the one you have. The next newer engine is tried as usual.")
        why = str((self.state.get("failed", {}).get(tag) or {}).get("why", ""))
        if why.startswith(selftest.ADMIN):
            files = why[len(selftest.ADMIN):].split("): ", 1)[0]
            return (f"The newest engine ({tag}) didn't pass DadsFam's start test while an administrator's policy "
                    f"settings are in place ({files}); such settings can stop the test. DadsFam Meerkat keeps the one "
                    "you have and tries again later.")
        if why.startswith(selftest.LAYER):
            # the engine runs, but the Shield doesn't: it dropped Manifest V2 or --load-extension, or our policies
            return (f"The newest engine ({tag}) doesn't work with DadsFam's Shield yet, so DadsFam Meerkat keeps the one "
                    "you have. It is tried again later.")
        return (f"The newest engine ({tag}) didn't pass DadsFam's start test, so DadsFam Meerkat keeps the one you have. "
                "It is tried again later.")

    def offer_due(self):
        """Linux: whether to ask now about the DadsFam update that is ready (about once a day). Noted in state.json
        while update.lock is held, so that nothing another updater saved is lost."""
        lu = self.state.get("layer_update")
        if util.WINDOWS or not isinstance(lu, dict) or util.now() - lu.get("asked", 0) <= 86400:
            return False
        lu["asked"] = util.now()
        self.save()
        return True

    def check(self, force=False, ask=False):
        """The regular look for new versions; quiet, and only about once a day unless forced. When GitHub asked to wait,
        not before that time, forced or not. ask (Linux, with a screen): self.offer says afterwards whether to ask
        about a DadsFam update that is ready (offer-update)."""
        self.offer = False
        if not self.lock.take(wait=0):
            return "busy"
        try:
            self.reload()
            self.code_is_current()
            cur = self.current()
            now = util.now()
            waiting = now < self.state.get("wait_until", 0)          # GitHub asked to wait: not even when forced
            due = not waiting and (force or self.state.get("look_after_wait")
                                   or now - self.state.get("last_check", 0) >= CHECK_EVERY)
            why = self.layer_again(network=due)
            cur = self.current()
            if not due:
                self.busy = None
                self.write_status()
                self.offer = ask and self.offer_due()
                return "waiting" if waiting else "not due"
            problems, reached, held, waited = [], False, None, None
            if self.stop_wait:
                waited, reached = self.stop_wait, True             # GitHub answered: it asked to wait
            elif why:
                problems.append("DadsFam's safety list couldn't be checked, so nothing new was installed.")
            else:
                reached = True
            for step in (self.check_engine, self.check_ublock):
                if waited:
                    break                                       # GitHub asked to wait: nothing more is asked
                try:
                    step(now)
                    reached = True
                except Problem as e:
                    if e.held:
                        reached, held = True, e.held
                    else:
                        problems.append(str(e))
                except Exception as e:  # noqa: BLE001
                    util.log(f"{step.__name__}: {type(e).__name__}: {e}")
                    waited = self.wait_from(e)
                    if waited:
                        reached = True
                    elif not net.is_offline_error(e):
                        reached = True
                        problems.append(words_for(e))
            if not waited:
                try:
                    self.refresh_tags()
                except net.NetError as e:
                    util.log(f"source tags: {e}")
                    waited = self.wait_from(e)
            layer_version = None
            if not waited:
                try:
                    layer_version = self.check_layer()
                except Exception as e:  # noqa: BLE001
                    util.log(f"DadsFam update: {type(e).__name__}: {e}")
                    waited = self.wait_from(e)
            if waited:
                self.state["wait_until"] = min(waited, now + LONGEST_WAIT)   # looked at again soon after that time
                self.state["look_after_wait"] = True
                util.log(f"GitHub asked to wait until {time.strftime('%Y-%m-%d %H:%M', time.localtime(waited))}")
            else:
                self.state.pop("wait_until", None)
                self.state.pop("look_after_wait", None)
                if reached:
                    self.state["last_check"] = now
            if problems:
                self.set_update("problem", problems[0])
            elif not reached:
                self.set_update("idle", "Couldn't look for updates (no internet). Trying again later.")
            elif layer_version and util.WINDOWS:
                self.set_update("ready", f"DadsFam Meerkat {layer_version} is ready. It is installed the next time you "
                                "open DadsFam Meerkat.")
            elif layer_version:
                # Linux: the system's password window installs it (offer-update asks first, about once a day)
                self.set_update("offer", f"DadsFam Meerkat {layer_version} is ready to install. A window asks for your "
                                "password to install it; if you choose Later, it asks again tomorrow.")
            elif self.current() != cur and cur:
                self.set_update("ready", "An update is installed. Close and open DadsFam Meerkat to use it.")
            elif held or self.held_engine():
                self.set_update("held", self.held_words(held))
            elif waited:
                self.set_update("later", wait_words(waited))
            else:
                waiting = [t for t, why in self.state.get("refused", {}).items() if any("24 hours" in w for w in why)]
                self.set_update("idle", f"Up to date. Engine {waiting[0]} comes after DadsFam's 24-hour safety wait."
                                if waiting else "Up to date.")
            self.save()
            self.offer = ask and self.offer_due()
            return "checked"
        finally:
            self.busy = None
            self.lock.drop()

    def install_layer_update(self, version=None, wait=20):
        """Linux: the checked package to the install-update helper, through the system's password window. Windows: its
        path, for the starter. Only when it is still newer than what is installed and not on DadsFam's stop list, and
        (version, from offer-update) only when it is still the update the person was asked about. state.json is read
        and written under update.lock, before the password window and after it, never across it: what a look saved
        meanwhile stays."""
        kind = self.package_kind()
        if not kind:
            return "nothing"
        if not self.lock.take(wait=wait):
            util.log("DadsFam update: another update was busy; it is offered again later")
            return "busy"
        try:
            self.reload()
            lu = self.state.get("layer_update")
            if not lu or (version and lu.get("version") != version):
                if version:
                    util.log(f"DadsFam update {version}: no longer the one that is ready; nothing installed")
                return "nothing"
            self.kept_stop_list()
            installed = util.simple_version(self.p.installed_version())
            if (not util.simple_version(lu.get("version", "")) or (installed and util.simple_version(lu["version"]) <= installed)
                    or lu["version"] in self.stopped("layer")):
                util.log(f"DadsFam update {lu.get('version')} not installed: it isn't newer than "
                         f"{self.p.installed_version()}, or DadsFam's stop list names it")
                self.drop_layer_update()
                return "nothing"
            folder = os.path.join(self.p.updates, lu["version"])
            try:
                pkg = layerupdate.verify(folder, kind, lu["version"], self.key)
            except (OSError, ValueError) as e:
                util.log(f"DadsFam update {lu['version']} refused: {e}")
                self.drop_layer_update()
                return "refused"
        finally:
            self.lock.drop()
        if util.WINDOWS:
            return pkg
        v = lu["version"]
        r = subprocess.run(["pkexec", HELPER, pkg, os.path.join(folder, "SHA256SUMS"), os.path.join(folder, "SHA256SUMS.sig")],
                           capture_output=True, text=True)
        util.log(f"install-update {v}: exit {r.returncode} {r.stderr.strip()[:300]}")
        if r.returncode in (126, 127):
            return "cancelled"
        if not self.lock.take(wait=300):
            util.log(f"install-update {v}: state.json not updated (another update stayed busy)")
            return "installed" if r.returncode == 0 else "failed"
        try:
            self.reload()
            still = (self.state.get("layer_update") or {}).get("version") == v
            if r.returncode == 0:
                if still:
                    self.state.pop("layer_update", None)
                    layerupdate.tidy(self.p.updates)
                else:
                    layerupdate.tidy(self.p.updates, (self.state.get("layer_update") or {}).get("version"))
                self.set_update("ready", f"DadsFam Meerkat {v} is installed. Close and open it to use it.")
                return "installed"
            if still:
                said = (r.stderr.strip().splitlines() or [""])[-1][:200]
                self.set_update("problem", f"DadsFam Meerkat {v} couldn't be installed"
                                + (f": {said}" if said else ".") + " It is offered again tomorrow.")
            return "failed"
        finally:
            self.lock.drop()


def builds_of(tag):
    """The build that an engine's tag belongs to: a Windows tag (159.0.8154.112-1.1) without its last number."""
    return tag.rsplit(".", 1)[0] if tag.count("-") == 1 and tag.split("-")[1].count(".") == 1 else tag


def remove_tree(path):
    """Never through a link: a link is removed itself, not what it points to."""
    lay.remove(path)


def _windows_programs():
    """(process number, program file) of the running processes (Windows)."""
    import ctypes
    from ctypes import wintypes
    psapi, k32 = ctypes.WinDLL("psapi"), ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = wintypes.HANDLE
    arr = (wintypes.DWORD * 8192)()
    needed = wintypes.DWORD()
    if not psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(needed)):
        return []
    out = []
    for pid in arr[:needed.value // ctypes.sizeof(wintypes.DWORD)]:
        h = k32.OpenProcess(0x1000, False, pid)
        if not h:
            continue
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(32768)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            out.append((int(pid), buf.value))
        k32.CloseHandle(h)
    return out
