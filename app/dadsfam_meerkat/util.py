# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Where everything lives, and the small things every part needs: writing files all at once, reading JSON, times,
versions, sizes, the lock that keeps two updaters apart and the log."""
import calendar
import json
import os
import re
import sys
import tempfile
import time

WINDOWS = os.name == "nt"
PLATFORM = "windows" if WINDOWS else "linux"

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # .../app
INSTALL = os.path.dirname(APP)                                         # /usr/lib/dadsfam-meerkat, or the Windows folder


class Places:
    """The program's own files (put there by the package or the installer, never changed by this program) and the
    person's files (made here, as that person)."""

    def __init__(self):
        self.install = INSTALL
        self.layer = os.path.join(INSTALL, "layer")
        if WINDOWS:
            base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local"), "DadsFam Meerkat")
            self.data = base
            self.profile = os.path.join(base, "User Data")
        else:
            home = os.path.expanduser("~")
            self.data = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share"), "dadsfam-meerkat")
            self.profile = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "dadsfam-meerkat")
        self.engines = os.path.join(self.data, "engines")
        self.exts = os.path.join(self.data, "exts")
        self.downloads = os.path.join(self.data, "downloads")
        self.updates = os.path.join(self.data, "updates")
        self.state = os.path.join(self.data, "state.json")
        self.status = os.path.join(self.data, "status.json")
        self.log = os.path.join(self.data, "update.log")
        self.lock = os.path.join(self.data, "update.lock")
        # Linux: two links that are swapped in one step. Windows has no links for everybody, so one small file names both.
        self.engine_link = os.path.join(self.data, "engine")
        self.ext_link = os.path.join(self.data, "ext")
        self.current = os.path.join(self.data, "current.txt")

    def mark_data_place(self):
        """Linux, when XDG_DATA_HOME moves the person's data elsewhere: a link in the usual place
        (~/.local/share/dadsfam-meerkat) points to it, so that the package's remover finds the engines there when
        DadsFam Meerkat is removed (it can't know each person's settings). Nothing is done when something is there, or
        when the data folder is the profile folder too (the remover would take only DadsFam's own entries from it, but
        a profile is never put near it)."""
        if WINDOWS:
            return
        usual = os.path.join(os.path.expanduser("~"), ".local", "share", "dadsfam-meerkat")
        try:
            if os.path.realpath(self.data) == os.path.realpath(usual) or os.path.lexists(usual):
                return
            if os.path.realpath(self.data) == os.path.realpath(self.profile):
                return              # XDG_DATA_HOME and XDG_CONFIG_HOME are one folder: the profile is there too
            os.makedirs(os.path.dirname(usual), exist_ok=True)
            os.symlink(self.data, usual)
        except OSError:
            pass

    def installed_version(self):
        try:
            with open(os.path.join(self.install, "VERSION"), encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return "0.0.0"


# ------------------------------------------------------------------------------------------------ files

# Windows: a file that was just written (or a program that was just stopped) may still be open for a moment, for
# example while the antivirus looks at a new program, and a folder can't be renamed while a file in it is open. Such a
# rename or replace is tried again for a while before it counts as a failure (as npm, Go and Chromium's own data_pack
# do). 5 is "access denied", 32 "in use by another program".
_BUSY = (5, 32)


def _again(do, src, dst, seconds=20.0):
    if not WINDOWS:
        return do(src, dst)
    end, pause = time.monotonic() + seconds, 0.05
    while True:
        try:
            return do(src, dst)
        except PermissionError as e:
            if getattr(e, "winerror", None) not in _BUSY or time.monotonic() >= end:
                raise
        time.sleep(pause)
        pause = min(pause * 2, 1.0)


def replace(src, dst, seconds=20.0):
    """os.replace, tried again for a while on Windows when something holds the file for a moment."""
    return _again(os.replace, src, dst, seconds)


def rename(src, dst, seconds=20.0):
    """os.rename, tried again for a while on Windows when something holds a file in the folder for a moment."""
    return _again(os.rename, src, dst, seconds)


def atomic_write(path, data, mode=0o644):
    """The whole file or nothing: written next to its place, made durable, then renamed over the old one."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if not WINDOWS:
            os.chmod(tmp, mode)
        replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_json(path, default=None, limit=1 << 20):
    try:
        with open(path, "rb") as f:
            data = f.read(limit + 1)
        if len(data) > limit:
            return default
        return json.loads(data.decode("utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, obj, mode=0o644):
    atomic_write(path, json.dumps(obj, indent=1, ensure_ascii=False) + "\n", mode)


def read_text(path, default=""):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return default


# ------------------------------------------------------------------------------------------------ times

def now():
    return time.time()


def parse_time(text):
    """GitHub's times, such as 2026-12-18T20:18:16Z, as seconds since 1970. None when it isn't one."""
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)", text or "")
    if not m:
        return None
    y, mo, d, h, mi, s = (int(x) for x in m.groups()[:6])
    t = calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0))
    zone = m.group(7)
    if zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        t -= sign * (int(zone[1:3]) * 3600 + int(zone[4:6]) * 60)
    return t


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def day(t):
    return time.strftime("%Y-%m-%d", time.gmtime(t))


# ------------------------------------------------------------------------------------------------ versions and sizes

def version_key(text):
    """159.0.8154.112-1 or 159.0.8154.58-1.1 as numbers that sort the right way; None when it isn't such a version."""
    m = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,6})\.(\d{1,6})-(\d{1,4})(?:\.(\d{1,4}))?", text or "")
    if not m:
        return None
    return tuple(int(x) if x is not None else 0 for x in m.groups())


def engine_number(text):
    """The browser version inside an engine tag: 159.0.8154.112 for 159.0.8154.112-1."""
    return (text or "").split("-")[0]


def simple_version(text):
    """1.0.0 and 1.77.4 as numbers; None when it isn't one."""
    if not re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,3}", text or ""):
        return None
    return tuple(int(x) for x in text.split("."))


def size_words(n):
    if n >= 1000 * 1000:
        return f"{n / 1000 / 1000:.0f} MB"
    if n >= 1000:
        return f"{n / 1000:.0f} KB"
    return f"{n} bytes"


# ------------------------------------------------------------------------------------------------ the lock and the log

class Lock:
    """One updater at a time, for this person. The lock goes by itself when the program ends, also when it is killed."""

    def __init__(self, path):
        self.path = path
        self.f = None

    def take(self, wait=0.0):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.f = open(self.path, "a+b")
        end = time.monotonic() + wait
        while True:
            try:
                if WINDOWS:
                    import msvcrt
                    self.f.seek(0)
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except OSError:
                if time.monotonic() >= end:
                    self.f.close()
                    self.f = None
                    return False
                time.sleep(0.5)

    def drop(self):
        if self.f:
            try:
                if WINDOWS:
                    import msvcrt
                    self.f.seek(0)
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self.f.close()
            self.f = None


_log_path = None


def set_log(path):
    global _log_path
    _log_path = path


def log(text):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}"
    if _log_path:
        try:
            os.makedirs(os.path.dirname(_log_path), exist_ok=True)
            if os.path.exists(_log_path) and os.path.getsize(_log_path) > 512 * 1024:
                os.replace(_log_path, _log_path + ".old")
            with open(_log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    if os.environ.get("MEERKAT_VERBOSE") == "1":
        print(line, file=sys.stderr, flush=True)
