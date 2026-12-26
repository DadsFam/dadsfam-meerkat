# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Reads bookmarks, history and saved passwords out of a DadsFam Browser profile on this computer.

The old profile is only ever read: its databases are copied into a private folder first (opening them in place would
make files next to them), the copies are opened, and the folder is deleted at the end. DadsFam Browser may be open. The
passwords are decrypted here, in memory, and never written to a file by this module.

How DadsFam Browser (Firefox's NSS) keeps passwords: key4.db holds the keys, each locked with one made from the
primary password (nothing, for most people) through PBKDF2; logins.json holds each user name and password locked with
such a key, with AES-256 in new profiles and triple DES in older ones. Python brings neither cipher, so the decrypting
half of both is here; they are checked against published test values in tests/quick.py."""
import base64
import hashlib
import hmac
import os
import shutil
import sqlite3
import stat
import tempfile

from . import util

DAY = 86400
HISTORY_DAYS = 90             # Chromium drops history older than this by itself
MOST_HISTORY = 200000         # visits, the newest ones
MOST_FILE = 4 << 30
LINK, TYPED, BOOKMARK, PERMANENT, TEMPORARY, RELOAD = 1, 2, 3, 5, 6, 9        # moz_historyvisits.visit_type
TOOLBAR, OTHERS, TAGS = "toolbar_____", ("menu________", "unfiled_____", "mobile______"), "tags________"


class OldProblem(Exception):
    """Something about the old profile, in plain words."""


class NeedsPrimary(OldProblem):
    """The passwords are behind a primary password that wasn't given, or wasn't right."""


def default_profile():
    if util.WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        return os.path.join(base, "DadsFam Browser", "Profile")
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "dadsfam-browser", "profile")


# ------------------------------------------------------------------------------------------------ the two ciphers

def _make_aes():
    box, p, q = [0] * 256, 1, 1
    while True:
        p = p ^ (p << 1) & 0xFF ^ (0x1B if p & 0x80 else 0)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        r = [((q << n) | (q >> (8 - n))) & 0xFF for n in range(5)]
        box[p] = r[0] ^ r[1] ^ r[2] ^ r[3] ^ r[4] ^ 0x63
        if p == 1:
            break
    box[0] = 0x63
    back = [0] * 256
    for i, v in enumerate(box):
        back[v] = i

    def times(a, b):
        out = 0
        while b:
            if b & 1:
                out ^= a
            a = (a << 1) ^ (0x11B if a & 0x80 else 0)
            b >>= 1
        return out
    return box, back, {k: [times(i, k) for i in range(256)] for k in (9, 11, 13, 14)}


_BOX, _BACK, _TIMES = _make_aes()


def aes_cbc_decrypt(key, iv, data):
    words, n = [list(key[i:i + 4]) for i in range(0, len(key), 4)], len(key) // 4
    rounds, rcon = n + 6, 1
    for i in range(n, 4 * (rounds + 1)):
        t = list(words[-1])
        if i % n == 0:
            t = [_BOX[x] for x in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = (rcon << 1) ^ (0x11B if rcon & 0x80 else 0)
        elif n > 6 and i % n == 4:
            t = [_BOX[x] for x in t]
        words.append([a ^ b for a, b in zip(words[i - n], t)])
    keys = [sum(words[4 * r:4 * r + 4], []) for r in range(rounds + 1)]
    shift = [0, 13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3]
    m9, m11, m13, m14 = (_TIMES[k] for k in (9, 11, 13, 14))
    out, last = bytearray(), iv
    for at in range(0, len(data), 16):
        block = data[at:at + 16]
        s = [a ^ b for a, b in zip(block, keys[rounds])]
        for r in range(rounds - 1, -1, -1):
            s = [_BACK[s[i]] ^ keys[r][j] for j, i in enumerate(shift)]
            if r:
                mixed = []
                for c in range(0, 16, 4):
                    a, b, d, e = s[c:c + 4]
                    mixed += [m14[a] ^ m11[b] ^ m13[d] ^ m9[e], m9[a] ^ m14[b] ^ m11[d] ^ m13[e],
                              m13[a] ^ m9[b] ^ m14[d] ^ m11[e], m11[a] ^ m13[b] ^ m9[d] ^ m14[e]]
                s = mixed
        out += bytes(a ^ b for a, b in zip(s, last))
        last = block
    return bytes(out)


def _digits(text):
    return [int(x) for x in text.split()]


_IP = _digits("58 50 42 34 26 18 10 2 60 52 44 36 28 20 12 4 62 54 46 38 30 22 14 6 64 56 48 40 32 24 16 8 "
              "57 49 41 33 25 17 9 1 59 51 43 35 27 19 11 3 61 53 45 37 29 21 13 5 63 55 47 39 31 23 15 7")
_FP = [_IP.index(i) + 1 for i in range(1, 65)]
_E = [(4 * i + j - 1) % 32 + 1 for i in range(8) for j in range(6)]
_P = _digits("16 7 20 21 29 12 28 17 1 15 23 26 5 18 31 10 2 8 24 14 32 27 3 9 19 13 30 6 22 11 4 25")
_PC1 = _digits("57 49 41 33 25 17 9 1 58 50 42 34 26 18 10 2 59 51 43 35 27 19 11 3 60 52 44 36 "
               "63 55 47 39 31 23 15 7 62 54 46 38 30 22 14 6 61 53 45 37 29 21 13 5 28 20 12 4")
_PC2 = _digits("14 17 11 24 1 5 3 28 15 6 21 10 23 19 12 4 26 8 16 7 27 20 13 2 "
               "41 52 31 37 47 55 30 40 51 45 33 48 44 49 39 56 34 53 46 42 50 36 29 32")
_S = [
    _digits(s) for s in (
        "14 4 13 1 2 15 11 8 3 10 6 12 5 9 0 7 0 15 7 4 14 2 13 1 10 6 12 11 9 5 3 8 "
        "4 1 14 8 13 6 2 11 15 12 9 7 3 10 5 0 15 12 8 2 4 9 1 7 5 11 3 14 10 0 6 13",
        "15 1 8 14 6 11 3 4 9 7 2 13 12 0 5 10 3 13 4 7 15 2 8 14 12 0 1 10 6 9 11 5 "
        "0 14 7 11 10 4 13 1 5 8 12 6 9 3 2 15 13 8 10 1 3 15 4 2 11 6 7 12 0 5 14 9",
        "10 0 9 14 6 3 15 5 1 13 12 7 11 4 2 8 13 7 0 9 3 4 6 10 2 8 5 14 12 11 15 1 "
        "13 6 4 9 8 15 3 0 11 1 2 12 5 10 14 7 1 10 13 0 6 9 8 7 4 15 14 3 11 5 2 12",
        "7 13 14 3 0 6 9 10 1 2 8 5 11 12 4 15 13 8 11 5 6 15 0 3 4 7 2 12 1 10 14 9 "
        "10 6 9 0 12 11 7 13 15 1 3 14 5 2 8 4 3 15 0 6 10 1 13 8 9 4 5 11 12 7 2 14",
        "2 12 4 1 7 10 11 6 8 5 3 15 13 0 14 9 14 11 2 12 4 7 13 1 5 0 15 10 3 9 8 6 "
        "4 2 1 11 10 13 7 8 15 9 12 5 6 3 0 14 11 8 12 7 1 14 2 13 6 15 0 9 10 4 5 3",
        "12 1 10 15 9 2 6 8 0 13 3 4 14 7 5 11 10 15 4 2 7 12 9 5 6 1 13 14 0 11 3 8 "
        "9 14 15 5 2 8 12 3 7 0 4 10 1 13 11 6 4 3 2 12 9 5 15 10 11 14 1 7 6 0 8 13",
        "4 11 2 14 15 0 8 13 3 12 9 7 5 10 6 1 13 0 11 7 4 9 1 10 14 3 5 12 2 15 8 6 "
        "1 4 11 13 12 3 7 14 10 15 6 8 0 5 9 2 6 11 13 8 1 4 10 7 9 5 0 15 14 2 3 12",
        "13 2 8 4 6 15 11 1 10 9 3 14 5 0 12 7 1 15 13 8 10 3 7 4 12 5 6 11 0 14 9 2 "
        "7 11 4 1 9 12 14 2 0 6 10 13 15 3 5 8 2 1 14 7 4 10 8 13 15 12 9 0 3 5 6 11")]


def _pick(value, size, places):
    out = 0
    for p in places:
        out = (out << 1) | (value >> (size - p)) & 1
    return out


def _des_keys(key):
    k = _pick(int.from_bytes(key, "big"), 64, _PC1)
    c, d, out = k >> 28, k & 0xFFFFFFF, []
    for r in range(16):
        n = 1 if r in (0, 1, 8, 15) else 2
        c, d = ((x << n | x >> (28 - n)) & 0xFFFFFFF for x in (c, d))
        out.append(_pick(c << 28 | d, 56, _PC2))
    return out


def _des(block, keys):
    v = _pick(block, 64, _IP)
    left, right = v >> 32, v & 0xFFFFFFFF
    for k in keys:
        x, f = _pick(right, 32, _E) ^ k, 0
        for i in range(8):
            six = x >> (42 - 6 * i) & 63
            f = f << 4 | _S[i][(six >> 4 & 2 | six & 1) * 16 + (six >> 1 & 15)]
        left, right = right, left ^ _pick(f, 32, _P)
    return _pick(right << 32 | left, 64, _FP)


def des3_cbc_decrypt(key, iv, data):
    k1, k2, k3 = (_des_keys(key[i:i + 8]) for i in (0, 8, 16))
    out, last = bytearray(), int.from_bytes(iv, "big")
    for at in range(0, len(data), 8):
        block = int.from_bytes(data[at:at + 8], "big")
        v = _des(_des(_des(block, k3[::-1]), k2), k1[::-1])
        out += (v ^ last).to_bytes(8, "big")
        last = block
    return bytes(out)


def _unpad(data, size):
    n = data[-1] if data else 0
    if not 1 <= n <= size or len(data) % size or data[-n:] != bytes([n]) * n:
        raise ValueError("wrong key")
    return data[:-n]


# ------------------------------------------------------------------------------------------------ keys and logins

def _asn1(data, at=0):
    """One DER value: (tag, its content: a list for sequences and bytes for the rest, where the next one starts)."""
    tag, n, at = data[at], data[at + 1], at + 2
    if n & 0x80:
        size = n & 0x7F
        if not 1 <= size <= 4:
            raise ValueError("odd length")
        n, at = int.from_bytes(data[at:at + size], "big"), at + size
    if at + n > len(data):
        raise ValueError("cut short")
    if tag != 0x30:
        return tag, data[at:at + n], at + n
    items, p = [], at
    while p < at + n:
        t, v, p = _asn1(data, p)
        items.append(v)
    return tag, items, at + n


PBES2, PBKDF2 = bytes.fromhex("2a864886f70d01050d"), bytes.fromhex("2a864886f70d01050c")
HMAC_SHA256 = bytes.fromhex("2a864886f70d0209")
AES256_CBC, DES3_CBC = bytes.fromhex("60864801650304012a"), bytes.fromhex("2a864886f70d0307")


def _open_pbe(blob, global_salt, password):
    """What key4.db locked with a key made from the primary password. ValueError when that password isn't the one."""
    (kind, params), locked = _asn1(blob)[1]
    if kind != PBES2:
        raise OldProblem("the passwords are locked in a way this version doesn't know")
    (kdf, (salt, rounds, *more)), (cipher, iv) = params
    if kdf != PBKDF2 or cipher != AES256_CBC or not more or more[-1][0] != HMAC_SHA256:
        raise OldProblem("the passwords are locked in a way this version doesn't know")
    rounds = int.from_bytes(rounds, "big")
    if rounds > 10_000_000:
        raise OldProblem("the passwords are locked in a way this version doesn't know")
    # NSS mixes the salt and the password with SHA-384 when it made a 48-byte salt (newer versions, once a primary
    # password is set), and with SHA-1 otherwise
    mix = hashlib.sha384 if len(global_salt) == 48 else hashlib.sha1
    start = mix(global_salt + password.encode("utf-8")).digest()
    key = hashlib.pbkdf2_hmac("sha256", start, salt, rounds, 32)
    # NSS leaves the first two bytes of the start value to its DER header (04 0e)
    iv = iv if len(iv) == 16 else b"\x04" + bytes([len(iv)]) + iv
    return _unpad(aes_cbc_decrypt(key, iv, locked), 16)


def _keys(db, password):
    """The keys the logins are locked with, by their number. NeedsPrimary when the password isn't the right one."""
    row = db.execute("SELECT item1, item2 FROM metaData WHERE id = 'password'").fetchone()
    if not row:
        return {}
    try:
        right = hmac.compare_digest(_open_pbe(row[1], row[0], password), b"password-check")
    except ValueError:
        right = False
    if not right:
        raise NeedsPrimary("The primary password isn't right." if password else "The passwords are behind a primary password.")
    keys = {}
    for locked, name in db.execute("SELECT a11, a102 FROM nssPrivate"):
        try:
            keys[bytes(name)] = _open_pbe(locked, row[0], password)
        except (ValueError, TypeError, IndexError):
            pass                                          # not a key for logins
    return keys


def _open_field(text, keys):
    name, (cipher, iv), locked = _asn1(base64.b64decode(text, validate=True))[1]
    key = keys[bytes(name)]
    if cipher == AES256_CBC and len(key) == 32:
        plain = _unpad(aes_cbc_decrypt(key, iv, locked), 16)
    elif cipher == DES3_CBC and len(key) >= 24:
        plain = _unpad(des3_cbc_decrypt(key[:24], iv, locked), 8)
    else:
        raise ValueError("another cipher")
    return plain.decode("utf-8")


# ------------------------------------------------------------------------------------------------ the profile

def _private_folder():
    """A folder only this person can open, in memory where the computer has such a place."""
    if not util.WINDOWS:
        run = os.environ.get("XDG_RUNTIME_DIR")
        try:
            if run and os.stat(run).st_uid == os.getuid() and shutil.disk_usage(run).free > 512 << 20:
                return tempfile.mkdtemp(prefix="dadsfam-meerkat-", dir=run)
        except OSError:
            pass
        folder = util.Places().data
    else:
        folder = util.Places().data                       # the person's own part of Windows
    os.makedirs(folder, exist_ok=True)
    return tempfile.mkdtemp(prefix=".tmp-bring-over-", dir=folder)


def _regular(path):
    try:
        return stat.S_ISREG(os.stat(path).st_mode)
    except OSError:
        return False


class Reader:
    """A browser's data on this computer, open for reading and never written to:  with Old(folder) as old: old.look()"""
    browser = ""

    def __init__(self, folder):
        self.folder = folder
        self.tmp = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)
            self.tmp = None

    def _database(self, name):
        """A copy of one of its databases, open; None when it has none. The newest changes may still be in the "-wal"
        or "-journal" file next to it. The browser may write while this copies: then it is copied again."""
        source = os.path.join(self.folder, name)
        if not _regular(source):
            return None
        self.tmp = self.tmp or _private_folder()
        target = os.path.join(self.tmp, name)

        def stamp():
            out = []
            for end in ("", "-wal", "-journal"):
                try:
                    s = os.stat(source + end)
                    out.append((s.st_size, s.st_mtime_ns))
                except OSError:
                    out.append(None)
            return out
        why = None
        for _ in range(5):
            before = stamp()
            if before[0] and before[0][0] > MOST_FILE:
                raise OldProblem(f"{self.browser}'s data is too big to read.")
            for end in ("-shm", "-wal", "-journal", ""):
                if os.path.exists(target + end):
                    os.unlink(target + end)
            try:
                shutil.copyfile(source, target)
                for end, had in zip(("-wal", "-journal"), before[1:]):
                    if had:
                        shutil.copyfile(source + end, target + end)
                if stamp() != before:
                    continue
                os.chmod(target, 0o600)
                db = sqlite3.connect(target)
                if db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok":
                    return db
                db.close()
            except (OSError, sqlite3.Error) as e:
                why = e
        raise OldProblem(f"{self.browser}'s data couldn't be read. Close {self.browser} and try again.") from why

    @staticmethod
    def count(tree):
        def one(nodes):
            return sum(one(n["children"]) if "children" in n else 1 for n in nodes)
        return one(tree["bar"]) + one(tree["other"])


class Old(Reader):
    """A DadsFam Browser profile."""
    browser = "DadsFam Browser"

    def __init__(self, folder=None):
        super().__init__(folder or default_profile())

    def there(self):
        return _regular(os.path.join(self.folder, "places.sqlite")) or _regular(os.path.join(self.folder, "logins.json"))

    def _logins(self):
        path = os.path.join(self.folder, "logins.json")
        if not _regular(path):
            return []
        data = util.read_json(path, None, limit=256 << 20)
        if not isinstance(data, dict) or not isinstance(data.get("logins"), list):
            raise OldProblem("DadsFam Browser's saved passwords couldn't be read.")
        return [x for x in data["logins"] if isinstance(x, dict) and x.get("hostname") and x.get("encryptedPassword")]

    def look(self):
        """What there is to bring over: {"bookmarks", "history", "passwords" (how many), "primary" (is there a primary
        password)}."""
        logins = self._logins()
        primary = False
        if logins:
            try:
                self.check_primary("")
            except NeedsPrimary:
                primary = True
        return {"bookmarks": self.count(self.bookmarks()), "history": len({v[0] for v in self.history()}),
                "passwords": len(logins), "primary": primary}

    def bookmarks(self):
        """{"bar": [...], "other": [...]} of {"title", "url"} and {"title", "children"}. The bookmarks toolbar goes to the
        bookmarks bar; the menu, "other bookmarks" and the phone's go to "other". Tags, separators and Firefox's own
        addresses (saved searches, settings pages) have no place in this browser and stay behind."""
        db = self._database("places.sqlite")
        if not db:
            return {"bar": [], "other": []}
        try:
            kids, ids = {}, {}
            for i, kind, parent, title, guid, url in db.execute(
                    "SELECT b.id, b.type, b.parent, b.title, b.guid, p.url FROM moz_bookmarks b "
                    "LEFT JOIN moz_places p ON p.id = b.fk ORDER BY b.parent, b.position"):
                kids.setdefault(parent, []).append((i, kind, title, url))
                ids[guid] = i
        except sqlite3.Error as e:
            raise OldProblem("DadsFam Browser's bookmarks couldn't be read.") from e
        finally:
            db.close()
        seen = set()

        def under(parent):
            out = []
            if parent in seen or parent is None:
                return out
            seen.add(parent)
            for i, kind, title, url in kids.get(parent, ()):
                if kind == 2:
                    inside = under(i)
                    if inside:
                        out.append({"title": title or "", "children": inside})
                elif kind == 1 and url and url.split(":", 1)[0].lower() in ("http", "https", "ftp", "file", "javascript", "data", "mailto"):
                    out.append({"title": title or "", "url": url})
            return out
        if TAGS in ids:
            seen.add(ids[TAGS])
        return {"bar": under(ids.get(TOOLBAR)), "other": [n for g in OTHERS for n in under(ids.get(g))]}

    def history(self, now=None):
        """The visits of the last 90 days, oldest first: (address, title, seconds since 1970 with parts, kind)."""
        db = self._database("places.sqlite")
        if not db:
            return []
        now = now or util.now()
        try:
            rows = db.execute(
                "SELECT p.url, p.title, v.visit_date, v.visit_type FROM moz_historyvisits v JOIN moz_places p ON p.id = v.place_id "
                "WHERE p.hidden = 0 AND v.visit_type IN (1, 2, 3, 5, 6, 9) AND v.visit_date > ? AND v.visit_date <= ? "
                "AND (p.url LIKE 'http://%' OR p.url LIKE 'https://%') ORDER BY v.visit_date DESC LIMIT ?",
                (int((now - HISTORY_DAYS * DAY) * 1e6), int((now + DAY) * 1e6), MOST_HISTORY)).fetchall()
        except sqlite3.Error as e:
            raise OldProblem("DadsFam Browser's history couldn't be read.") from e
        finally:
            db.close()
        return [(u, t or "", d / 1e6, k) for u, t, d, k in reversed(rows)]

    def check_primary(self, password):
        """The keys for the logins. Raises NeedsPrimary when this isn't the primary password."""
        db = self._database("key4.db")
        if not db:
            raise OldProblem("DadsFam Browser's key for its saved passwords isn't there.")
        try:
            return _keys(db, password or "")
        except (sqlite3.Error, ValueError, TypeError, IndexError) as e:
            raise OldProblem("DadsFam Browser's saved passwords couldn't be read.") from e
        finally:
            db.close()

    def passwords(self, primary=""):
        """([{"url", "username", "password"}], how many are for a router or server's own sign-in window (this browser
        has no place for those), how many couldn't be read)."""
        logins = self._logins()
        if not logins:
            return [], 0, 0
        keys = self.check_primary(primary)
        out, windows, bad = [], 0, 0
        for x in logins:
            if x.get("httpRealm") is not None:
                windows += 1
                continue
            if not str(x["hostname"]).startswith(("http://", "https://")):
                bad += 1
                continue
            try:
                user, word = _open_field(x.get("encryptedUsername") or "", keys), _open_field(x["encryptedPassword"], keys)
            except (ValueError, TypeError, KeyError, IndexError):
                bad += 1
                continue
            if not word:
                bad += 1
                continue
            out.append({"url": x["hostname"], "username": user, "password": word, "changed": x.get("timePasswordChanged") or 0})
        # the same name on the same site more than once: the password that was changed last
        best = {}
        for x in sorted(out, key=lambda x: x["changed"]):
            best[x["url"], x["username"]] = {k: x[k] for k in ("url", "username", "password")}
        return list(best.values()), windows, bad
