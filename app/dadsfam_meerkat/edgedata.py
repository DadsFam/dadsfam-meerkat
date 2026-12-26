# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Reads favourites, history and (on Linux) saved passwords out of a Microsoft Edge profile on this computer, when the
person asks for it. Like olddata.py: only ever read, from private copies that are deleted again; passwords are opened in
memory and never written to a file.

How Edge keeps passwords on Linux is Chromium's way: "Login Data" holds each one locked with AES-128 and a key made from
a secret in the person's own keyring ("Chromium Safe Storage", the same entry this browser's engine uses), "v11"; without
a keyring from a fixed word, "v10". In a Flatpak the secret can also come from the desktop's secret portal: "v12", AES-256
in GCM. The keyring gives the secret to the person's own programs while it is unlocked; this never unlocks it.

On Windows, Edge ties its passwords to Edge itself, so that no other program can read them. That protection is left
alone: the page says how to take them out with Edge's own export."""
import hashlib
import hmac
import os
import sqlite3

from . import util
from .olddata import (_BOX, _regular, _unpad, BOOKMARK, DAY, HISTORY_DAYS, LINK, MOST_HISTORY, RELOAD, TYPED, OldProblem, Reader,
                      aes_cbc_decrypt)

EPOCH = 11644473600                                 # Chromium counts from 1601
KINDS = {0: LINK, 1: TYPED, 2: BOOKMARK, 5: LINK, 6: LINK, 7: LINK, 8: RELOAD, 9: TYPED}      # core transitions; frames stay behind
CHAIN_END = 0x20000000
SCHEMES = ("http", "https", "ftp", "file", "javascript", "data", "mailto")
FLATPAK = "com.microsoft.Edge"


class Locked(OldProblem):
    """Edge's passwords can't be opened from here."""


# ------------------------------------------------------------------------------------------------ AES-GCM, to open "v12"

def _aes_block(key):
    """The encrypting half of AES (olddata.py has the other): GCM needs only this one."""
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
    two = [(x << 1) ^ (0x11B if x & 0x80 else 0) for x in range(256)]
    shift = [0, 5, 10, 15, 4, 9, 14, 3, 8, 13, 2, 7, 12, 1, 6, 11]

    def block(data):
        s = [a ^ b for a, b in zip(data, keys[0])]
        for r in range(1, rounds + 1):
            s = [_BOX[s[i]] for i in shift]
            if r < rounds:
                mixed = []
                for c in range(0, 16, 4):
                    a, b, d, e = s[c:c + 4]
                    x = a ^ b ^ d ^ e
                    mixed += [a ^ x ^ two[a ^ b], b ^ x ^ two[b ^ d], d ^ x ^ two[d ^ e], e ^ x ^ two[e ^ a]]
                s = mixed
            s = [a ^ b for a, b in zip(s, keys[r])]
        return bytes(s)
    return block


def aes_gcm_decrypt(key, nonce, data):
    """data ends with its 16-byte seal. ValueError when the seal is wrong (another key, or changed data)."""
    if len(nonce) != 12 or len(data) < 16:
        raise ValueError("cut short")
    block, locked, seal = _aes_block(key), data[:-16], data[-16:]
    h, y = int.from_bytes(block(bytes(16)), "big"), 0
    for part in [locked[i:i + 16].ljust(16, b"\0") for i in range(0, len(locked), 16)] + [(len(locked) * 8).to_bytes(16, "big")]:
        x, z, v = y ^ int.from_bytes(part, "big"), 0, h
        for i in range(127, -1, -1):
            if x >> i & 1:
                z ^= v
            v = v >> 1 ^ (0xE1 << 120 if v & 1 else 0)
        y = z
    if not hmac.compare_digest((y ^ int.from_bytes(block(nonce + b"\0\0\0\1"), "big")).to_bytes(16, "big"), seal):
        raise ValueError("wrong key")
    out = bytearray()
    for n, i in enumerate(range(0, len(locked), 16), 2):
        out += bytes(a ^ b for a, b in zip(locked[i:i + 16], block(nonce + n.to_bytes(4, "big"))))
    return bytes(out)


# ------------------------------------------------------------------------------------------------ the keyring

def _keyring(*wanted):
    """The secrets of the person's own keyring items with these attributes, for each set asked. Only what is unlocked
    already; no question is ever shown. [] for all when there is no keyring."""
    none = [[] for _ in wanted]
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        def ask(path, face, what, args, back):
            return bus.call_sync("org.freedesktop.secrets", path, "org.freedesktop.Secret." + face, what, args,
                                 GLib.VariantType(back), Gio.DBusCallFlags.NONE, 10000, None).unpack()
        root = "/org/freedesktop/secrets"
        session = ask(root, "Service", "OpenSession", GLib.Variant("(sv)", ("plain", GLib.Variant("s", ""))), "(vo)")[1]
        out = []
        for attributes in wanted:
            free, _ = ask(root, "Service", "SearchItems", GLib.Variant("(a{ss})", (attributes,)), "(aoao)")
            got = ask(root, "Service", "GetSecrets", GLib.Variant("(aoo)", (free, session)), "(a{o(oayays)})")[0] if free else {}
            out.append([bytes(v[2]) for v in got.values()])
        return out
    except Exception as e:  # noqa: BLE001 - no keyring, no PyGObject, or a keyring that doesn't answer
        util.log(f"bringing over: the keyring didn't answer ({type(e).__name__})")
        return none


def _short_key(secret):
    return hashlib.pbkdf2_hmac("sha1", secret, b"saltysalt", 1, 16)


def _portal_key(secret):
    start = hmac.new(b"fdo_portal_secret_salt", secret, "sha256").digest()                       # HKDF, one block
    return hmac.new(start, b"HKDF-SHA-256 AES-256-GCM\1", "sha256").digest()


# ------------------------------------------------------------------------------------------------ the profile

def folders():
    """Where Edge keeps its profiles for this person: (folder, its Flatpak's name or None)."""
    if util.WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        return [(os.path.join(base, "Microsoft", "Edge", "User Data"), None)]
    home = os.path.expanduser("~")
    return [(os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "microsoft-edge"), None),
            (os.path.join(home, ".var", "app", FLATPAK, "config", "microsoft-edge"), FLATPAK)]


def profiles():
    """Every Edge profile of this person with something in it."""
    out = []
    for top, flatpak in folders():
        try:
            names = [n for n in os.listdir(top) if n == "Default" or n.startswith("Profile ") and n[8:].isdigit()]
        except OSError:
            continue
        for n in sorted(names, key=lambda n: (n != "Default", len(n), n)):
            e = Edge(os.path.join(top, n), flatpak)
            if e.there():
                out.append(e)
    return out


class Edge(Reader):
    browser = "Microsoft Edge"

    def __init__(self, folder, flatpak=None):
        super().__init__(folder)
        self.flatpak, self.keys = flatpak, None

    def there(self):
        return any(_regular(os.path.join(self.folder, n)) for n in ("Bookmarks", "History", "Login Data"))

    def label(self):
        """What the person called this profile in Edge ("Personal", "Work")."""
        state = util.read_json(os.path.join(os.path.dirname(self.folder), "Local State"), {}, limit=64 << 20)
        try:
            name = state["profile"]["info_cache"][os.path.basename(self.folder)]["name"]
        except (KeyError, TypeError):
            name = ""
        return name[:60] if isinstance(name, str) and name else os.path.basename(self.folder)

    def look(self):
        logins, locked = self._logins(), False
        if logins:
            try:
                self.check_primary()
            except Locked:
                locked = True
        return {"bookmarks": self.count(self.bookmarks()), "history": len({v[0] for v in self.history()}),
                "passwords": len(logins), "primary": False, "locked": locked}

    def bookmarks(self):
        path = os.path.join(self.folder, "Bookmarks")
        if not _regular(path):
            return {"bar": [], "other": []}
        data = util.read_json(path, None, limit=256 << 20)
        if not isinstance(data, dict) or not isinstance(data.get("roots"), dict):
            raise OldProblem("Microsoft Edge's favourites couldn't be read. Close Edge and try again.")

        def under(node, deep=0):
            out = []
            for n in node.get("children") or () if isinstance(node, dict) and deep < 100 else ():
                if not isinstance(n, dict):
                    continue
                title, url = str(n.get("name") or ""), n.get("url")
                if n.get("type") == "folder":
                    inside = under(n, deep + 1)
                    if inside:
                        out.append({"title": title, "children": inside})
                elif isinstance(url, str) and url.split(":", 1)[0].lower() in SCHEMES:
                    out.append({"title": title, "url": url})
            return out
        roots = data["roots"]
        return {"bar": under(roots.get("bookmark_bar")), "other": under(roots.get("other")) + under(roots.get("synced"))}

    def history(self, now=None):
        """As olddata.Old.history: the visits of the last 90 days, oldest first."""
        db = self._database("History")
        if not db:
            return []
        now = now or util.now()
        try:
            rows = db.execute(
                "SELECT u.url, u.title, v.visit_time, v.transition & 255 FROM visits v JOIN urls u ON u.id = v.url "
                f"WHERE u.hidden = 0 AND v.transition & {CHAIN_END} AND v.transition & 255 IN ({','.join(map(str, KINDS))}) "
                "AND v.visit_time > ? AND v.visit_time <= ? AND (u.url LIKE 'http://%' OR u.url LIKE 'https://%') "
                "ORDER BY v.visit_time DESC LIMIT ?",
                (int((now - HISTORY_DAYS * DAY + EPOCH) * 1e6), int((now + DAY + EPOCH) * 1e6), MOST_HISTORY)).fetchall()
        except sqlite3.Error as e:
            raise OldProblem("Microsoft Edge's history couldn't be read.") from e
        finally:
            db.close()
        return [(u, t or "", d / 1e6 - EPOCH, KINDS[k]) for u, t, d, k in reversed(rows)]

    def _logins(self):
        out = []
        for name in ("Login Data", "Login Data For Account"):
            db = self._database(name)
            if not db:
                continue
            try:
                out += db.execute("SELECT signon_realm, scheme, username_value, password_value, "
                                  "max(date_created, date_password_modified) FROM logins "
                                  "WHERE blacklisted_by_user = 0 AND length(password_value) > 0").fetchall()
            except sqlite3.Error as e:
                raise OldProblem("Microsoft Edge's saved passwords couldn't be read.") from e
            finally:
                db.close()
        return out

    def _keys(self):
        if self.keys is None:
            chromium = {"xdg:schema": "chrome_libsecret_os_crypt_password_v2", "application": "chromium"}
            ring, portal = _keyring(chromium, {"app_id": self.flatpak or "-"})
            self.keys = {b"v10": [_short_key(b"peanuts")], b"v11": [_short_key(s) for s in ring], b"v12": [_portal_key(s) for s in portal]}
        return self.keys

    def _open(self, blob):
        blob = bytes(blob)
        for key in self._keys().get(blob[:3], ()):
            try:
                if blob[:3] == b"v12":
                    return aes_gcm_decrypt(key, blob[3:15], blob[15:]).decode("utf-8")
                return _unpad(aes_cbc_decrypt(key, b" " * 16, blob[3:]), 16).decode("utf-8")
            except ValueError:
                continue
        raise ValueError("no key for it")

    def check_primary(self, password=""):
        """Can the passwords be opened here at all? (Edge has no primary password of its own.)"""
        if util.WINDOWS:
            raise Locked("Edge keeps its passwords to itself on Windows. Take them out with Edge's own export.")
        for row in self._logins():
            try:
                self._open(row[3])
                return
            except ValueError:
                continue
        raise Locked("Edge's passwords are locked with a key that isn't in your keyring, or your keyring is locked.")

    def passwords(self, primary=""):
        """As olddata.Old.passwords."""
        best, windows, bad = {}, 0, 0
        for realm, scheme, user, blob, changed in sorted(self._logins(), key=lambda r: r[4] or 0):
            if scheme:                              # 0 is a form on a page; the rest are sign-in windows
                windows += 1
                continue
            if not str(realm).startswith(("http://", "https://")):
                bad += 1
                continue
            try:
                word = self._open(blob)
            except ValueError:
                bad += 1
                continue
            url = realm.rstrip("/")
            best[url, user or ""] = {"url": url, "username": user or "", "password": word}
        return list(best.values()), windows, bad
