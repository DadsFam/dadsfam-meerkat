# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Puts DadsFam Meerkat's name, words and pictures into an engine folder, without compiling anything. The same code runs
when DadsFam builds a release and on the person's computer when a new engine arrives.

Every step checks what it finds first and leaves a file alone when it doesn't look as expected: a newer engine then
simply keeps some of its own words or pictures, it never breaks. Files are never changed in place: a changed file is a
new file in the old one's place, so a file that two engine folders share (a hard link) stays as it was in the other.
"""
import hashlib
import os
import re
import shutil
import struct

from . import colours, util
from .pak import Pak, read_names

ENGLISH = ("en-US", "en-GB")


def replace_file(path, data):
    """data in a new file at path, with the old file's permissions."""
    tmp = path + ".dadsfam-new"
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        os.chmod(tmp, os.stat(path).st_mode & 0o7777)
    except OSError:
        pass
    util.replace(tmp, path)


# ------------------------------------------------------------------------------------------------ words

def read_map(path):
    rules = []
    with open(path, encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 3 or parts[0] not in ("name", "name-less", "phrase", "regex", "keep", "guard") or parts[1] not in ("all", "en"):
                raise ValueError(f"{path}:{number}: a rule needs kind, scope and words, separated by tabs")
            kind, scope, what = parts[:3]
            new = parts[3] if len(parts) > 3 else ""
            if kind == "regex":
                what = re.compile(what)
            rules.append((kind, scope, what, new))
    return rules


def applies(scope, locale):
    return scope == "all" or (scope == "en" and locale in ENGLISH)


def prepare(rules, locale):
    """The rules for one language, sorted out once: its guards, and its phrase and pattern rules in order."""
    guards = [what for kind, scope, what, new in rules if kind == "guard" and applies(scope, locale)]
    ops = [(kind, what, new) for kind, scope, what, new in rules if kind in ("phrase", "regex") and applies(scope, locale)]
    return guards, ops


def change_text(text, rules, locale, prepared=None):
    """Phrase and regex rules, with guarded words taken out first and put back after."""
    guards, ops = prepared or prepare(rules, locale)
    hidden = {}
    for i, g in enumerate(guards):
        if g in text:
            token = f"\uE000{i}\uE001"
            hidden[token] = g
            text = text.replace(g, token)
    for kind, what, new in ops:
        if kind == "phrase":
            text = text.replace(what, new)
        else:
            text = what.sub(new, text)
    for token, g in hidden.items():
        text = text.replace(token, g)
    return text


def word_files(engine):
    folder = os.path.join(engine, "locales")
    if not os.path.isdir(folder):
        return []
    return [os.path.join("locales", n) for n in sorted(os.listdir(folder))
            if n.endswith(".pak") and os.path.getsize(os.path.join(folder, n)) >= 64]


def english_names(engine, map_path):
    """name -> the engine's English text, for every resource that a rule names. Written at DadsFam's release build from
    the Linux engine, which comes with the names of its texts (.pak.info files); the Windows engine doesn't, so there the
    names are found again by their English text (names_by_text)."""
    rules = read_map(map_path)
    wanted = {w for k, s, w, n in rules if k in ("name", "name-less", "keep")}
    path = os.path.join(engine, "locales", "en-US.pak")
    pak, ids = Pak.read(path), read_names(path + ".info")
    return {w: pak.text(ids[w]) for w in sorted(wanted) if w in ids and ids[w] in pak.items}


def names_by_text(engine, english):
    """name -> number in this engine, where the English text is there exactly once."""
    path = os.path.join(engine, "locales", "en-US.pak")
    if not english or not os.path.exists(path):
        return {}
    pak = Pak.read(path)
    where = {}
    for number in pak.items:
        try:
            where.setdefault(pak.text(number), []).append(number)
        except UnicodeDecodeError:
            continue
    return {name: where[text][0] for name, text in english.items() if len(where.get(text, ())) == 1}


def brand_words(engine, map_path, out=print, english=None):
    """english: english_names() of an engine that has .pak.info files, for an engine that hasn't."""
    rules = read_map(map_path)
    total = 0
    found = None
    for rel in word_files(engine):
        path = os.path.join(engine, rel)
        name = os.path.basename(rel)
        locale = name[:-4]
        try:
            pak = Pak.read(path)
        except ValueError as e:
            out(f"{name}: left as it is ({e})")
            continue
        if pak.encoding not in (1, 2):
            out(f"{name}: left as it is (not a language pack)")
            continue
        names = {}
        if os.path.exists(path + ".info"):
            names = read_names(path + ".info")
        elif english:
            if found is None:
                found = names_by_text(engine, english)
                out(f"names found by their English text: {len(found)} of {len(english)}")
            names = found
        number_of = {v: k for k, v in names.items()}
        prepared = prepare(rules, locale)
        keep = {names[w] for k, s, w, n in rules if k == "keep" and applies(s, locale) and w in names}
        whole = {names[w]: n for k, s, w, n in rules if k in ("name", "name-less") and applies(s, locale) and w in names}
        fewer = {names[w] for k, s, w, n in rules if k == "name-less" and applies(s, locale) and w in names}
        changed = 0
        for number in list(pak.items):
            try:
                text = pak.text(number)
            except UnicodeDecodeError:
                continue
            if number in whole:
                new = whole[number]
                # a name rule only fits the text it was written for: the same placeholders must still be there
                # ("name-less": the new words may leave some out, where the engine's code was checked to allow it)
                ours, theirs = sorted(re.findall(r"\$\d", new)), sorted(re.findall(r"\$\d", text))
                if (not set(ours) <= set(theirs)) if number in fewer else ours != theirs:
                    out(f"{name}: {number_of.get(number)} has other placeholders now; phrase rules used instead")
                    new = change_text(text, rules, locale, prepared)
            elif number in keep:
                continue
            else:
                new = change_text(text, rules, locale, prepared)
            if new != text:
                pak.set_text(number, new)
                changed += 1
        if changed:
            pak.write(path)
        total += changed
        if locale in ENGLISH:
            out(f"{name}: {changed} texts changed" + ("" if names else " (no .pak.info: phrase rules only)"))
    out(f"words: {total} texts changed in all languages")
    return total


# ------------------------------------------------------------------------------------------------ pictures

PICTURE_PACKS = ("chrome_100_percent.pak", "chrome_200_percent.pak")
LOGO = "product_logo_48.png"


def read_pictures_map(path):
    """sha256 of the engine's own picture -> our picture's file name."""
    table = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                digest, ours = line.split()[:2]
                table[digest] = ours
    return table


def png_size(blob):
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", blob[16:24])


def picture_files(engine):
    return [n for n in (*PICTURE_PACKS, LOGO) if os.path.exists(os.path.join(engine, n))]


def brand_pictures(engine, map_path, png_dir, out=print):
    table = read_pictures_map(map_path)
    total = 0
    for pack in PICTURE_PACKS:
        path = os.path.join(engine, pack)
        if not os.path.exists(path):
            continue
        pak = Pak.read(path)
        done = []
        for number, blob in pak.items.items():
            ours = table.get(hashlib.sha256(blob).hexdigest())
            if not ours:
                continue
            with open(os.path.join(png_dir, ours), "rb") as f:
                new = f.read()
            if png_size(new) != png_size(blob):
                out(f"{pack}: {ours} is {png_size(new)}, the engine's picture is {png_size(blob)}; left as it is")
                continue
            pak.items[number] = new
            done.append(ours)
        if done:
            pak.write(path)
        total += len(done)
        out(f"{pack}: {len(done)} pictures replaced ({', '.join(sorted(set(done)))})")
    logo = os.path.join(engine, LOGO)
    ours = os.path.join(png_dir, "meerkat-48.png")
    if os.path.exists(logo) and os.path.exists(ours):
        with open(ours, "rb") as f:
            replace_file(logo, f.read())
        out(f"{LOGO} replaced")
    out(f"pictures: {total} replaced")
    return total


# ------------------------------------------------------------------------------------------------ paths

def _w(text):
    return (text + "\0").encode("utf-16-le")


# The engine's own folder and registry names, and ours of exactly the same length (the program keeps its texts at fixed
# places). Each is in its program exactly once; the end of the text (a 0) is part of what is looked for.
#  - policies: our own place, so that DadsFam's rules never reach another Chromium-based browser on the same computer,
#    and that browser's rules never reach ours. On Linux "/etc/dadsfam-meerkat//managed" is the same folder as
#    "/etc/dadsfam-meerkat/managed". On Windows it is a registry key of DadsFam's own under HKEY_CURRENT_USER, which a
#    person can write to without being the administrator (Software\Policies can't be written without that); chrome.exe
#    reads one policy there itself (UserDataDir, which DadsFam doesn't set: see winpolicy.py) before chrome.dll reads
#    the rest.
#    Required: an engine where this can't be done isn't used at all.
#  - extensions that other programs put in for every Chromium (Linux) or every Chrome (Windows registry) on the
#    computer: a place that nothing fills, so they never arrive in Meerkat. Wanted, but an engine without that place
#    is still used.
# A pair, once released, stays in this list: the engine's own text can always be put back, and ours found again.
PATHS = {
    "linux": [
        ("chrome", b"/etc/chromium/policies\0", b"/etc/dadsfam-meerkat//\0", True),
        ("chrome", b"/usr/share/chromium/extensions\0", b"/usr/share/dadsfam-meerkat/ext\0", False),
    ],
    "windows": [
        ("chrome.dll", _w("SOFTWARE\\Policies\\Chromium"), _w("SOFTWARE\\DadsFam\\Meerkat\\P"), True),
        ("chrome.exe", _w("SOFTWARE\\Policies\\Chromium"), _w("SOFTWARE\\DadsFam\\Meerkat\\P"), True),
        ("chrome.dll", _w("Software\\Google\\Chrome\\Extensions"), _w("Software\\DadsFam\\Meerkat\\Ext\\None"), False),
    ],
}
WINDOWS_POLICY_KEY = "SOFTWARE\\DadsFam\\Meerkat\\P"


def path_files(platform):
    return sorted({f for f, _, _, _ in PATHS[platform]})


def _shown(blob, platform):
    return blob.decode("utf-16-le" if platform == "windows" else "ascii").rstrip("\0")


def _copy_patched(path, changes):
    """A copy of path with a few bytes changed, in the old file's place. The copy is made by the system (on btrfs and
    XFS it shares the disk blocks and takes no time), then the changed bytes are written into it."""
    tmp = path + ".dadsfam-new"
    if os.path.exists(tmp):
        os.unlink(tmp)
    copied = False
    if hasattr(os, "copy_file_range"):
        try:
            with open(path, "rb") as src, open(tmp, "wb") as dst:
                left = os.fstat(src.fileno()).st_size
                while left > 0:
                    n = os.copy_file_range(src.fileno(), dst.fileno(), left)
                    if n <= 0:
                        raise OSError("copy_file_range stopped")
                    left -= n
            copied = True
        except OSError:
            pass
    if not copied:
        shutil.copyfile(path, tmp)
    with open(tmp, "r+b") as f:
        for at, blob in changes:
            f.seek(at)
            f.write(blob)
    try:
        os.chmod(tmp, os.stat(path).st_mode & 0o7777)
    except OSError:
        pass
    util.replace(tmp, path)


def set_paths(engine, platform, ours=True, out=print, navy=None):
    """Puts our names in (ours=True) or the engine's own back. A required name has to be there exactly once, as the
    engine's or as ours; otherwise nothing is changed and ValueError says why. navy: whether the engine's own menus and
    small windows get DadsFam's colours (colours.py; as ours when it isn't given), in the same go, because a program
    file is big. Returns the number of changed names."""
    total = 0
    navy = ours if navy is None else navy
    for name in path_files(platform):
        path = os.path.join(engine, name)
        with open(path, "rb") as f:
            data = f.read()
        changes = []
        for file_name, old, new, required in PATHS[platform]:
            if file_name != name:
                continue
            assert len(old) == len(new)
            want, other = (new, old) if ours else (old, new)
            n_want, n_other = data.count(want), data.count(other)
            if n_want + n_other != 1:
                why = (f"{name}: {_shown(old, platform)} is there {n_other if ours else n_want} times and ours "
                       f"{n_want if ours else n_other} times, not once")
                if required:
                    raise ValueError(why)
                out(why + "; left as it is")
                continue
            if n_other:
                changes.append((data.find(other), want))
        tints = []
        if name == colours.FILES[platform]:
            tints = colours.changes(data, navy)
            if tints is None:
                out(f"{name}: the colours of its menus aren't where they were in other engines; left as they are")
            elif tints:
                out(f"{name}: its menus now have {'DadsFam' if navy else 'the engine'}'s colours")
        del data
        if changes or tints:
            _copy_patched(path, changes + (tints or []))
            for at, want in changes:
                out(f"{name}: now {_shown(want, platform)}")
        total += len(changes)
    return total


def paths_are_ours(engine, platform):
    """Every required name is ours, and no engine name that we change is left."""
    cache = {}
    for name, old, new, required in PATHS[platform]:
        if name not in cache:
            try:
                with open(os.path.join(engine, name), "rb") as f:
                    cache[name] = f.read()
            except OSError:
                return False
        data = cache[name]
        if data.count(old) != 0 or (required and data.count(new) != 1):
            return False
    return True


# ------------------------------------------------------------------------------------------------ audit

def audit(engine, words, out=print):
    pattern = re.compile("|".join(r"\b" + re.escape(w) + r"\b" for w in words))
    for locale in ENGLISH:
        path = os.path.join(engine, "locales", locale + ".pak")
        pak = Pak.read(path)
        names = {}
        if os.path.exists(path + ".info"):
            names = {v: k for k, v in read_names(path + ".info").items()}
        hits = []
        for number in sorted(pak.items):
            try:
                text = pak.text(number)
            except UnicodeDecodeError:
                continue
            if pattern.search(text):
                hits.append((names.get(number, str(number)), text.replace("\n", " ")))
        out(f"== {locale}: {len(hits)} texts still say {' or '.join(words)}")
        for name, text in hits:
            out(f"{name}\t{text[:180]}")
