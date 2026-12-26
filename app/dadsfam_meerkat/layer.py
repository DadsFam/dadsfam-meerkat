# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam's layer on an engine folder: the name, words and pictures, our own policy folder (or registry key), and the
extensions (Meerkat's own, the look, uBlock Origin with DadsFam's changes, and the main menu). The same code makes the test
folders at DadsFam and the engine folders on the person's computer.

An engine folder is only ever made, never changed once it is in use. The files that the layer changes are kept as the
engine brought them, in ENGINE/.dadsfam-original (hard links: they take no extra room until the layer has replaced
them), so the layer can be put on again later, for example after a DadsFam update, without downloading the engine again.
The program file itself is not kept twice: its few changed names and colours can be put back exactly (brand.set_paths).

Levels: "full" is everything; "bar" has the engine's own top bar and main menu, as in DadsFam Meerkat 1.1 (top.py);
"words" leaves the engine's own pages (settings, history and so on) without DadsFam's look too; "plain" leaves the
engine's own words and pictures as well. The lower ones are only used when the one above stops a new engine from working:
a security update never waits for DadsFam's words or look."""
import os
import shutil
import sys

from . import brand, pages, ublock, util
from . import top as bar

INFO = "meerkat-engine.json"
INITIAL = "initial_preferences"
ORIGINAL = ".dadsfam-original"
LEVELS = ("full", "bar", "words", "plain")


class Layer:
    """The layer as installed with the package: INSTALL/layer."""

    def __init__(self, folder):
        self.folder = folder
        ids = util.read_json(os.path.join(folder, "ids.json"))
        if not ids:
            raise ValueError(f"{folder} isn't a DadsFam Meerkat layer")
        self.version = ids["version"]
        self.date = ids["date"]
        self.meerkat_id = ids["meerkat"]
        self.look_id = ids["look"]
        self.menu_id = ids["menu"]

    def ublock_dir(self):
        """The package's own uBlock Origin folder: the only place a plain uBlock Origin archive is taken from."""
        return os.path.join(self.folder, "ublock")

    def bundled_ublock(self):
        """The uBlock Origin that came with the package: the plain archive DadsFam's build made from the file its author
        signed (ublock.bundle()), the newest if there are more."""
        d = self.ublock_dir()
        names = sorted((n for n in os.listdir(d) if n.endswith(ublock.BUNDLED)),
                       key=lambda n: util.simple_version(ublock.version_in_name(n) or "") or (0,))
        return os.path.join(d, names[-1]) if names else None


def changed_files(engine, platform):
    """The engine's files that the layer replaces (words, pictures and pages). The program file is put right in place."""
    return brand.word_files(engine) + brand.picture_files(engine) + pages.page_files(engine)


def _link(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def keep_originals(engine, platform):
    """Right after unpacking: hard links to the files that the layer will replace."""
    for rel in changed_files(engine, platform):
        keep = os.path.join(engine, ORIGINAL, rel)
        if not os.path.exists(keep):
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            _link(os.path.join(engine, rel), keep)


def clone(src, dst):
    """A new engine folder that shares the files of src, as the engine brought them. The extensions, the folder's own
    facts and its initial_preferences are left out (the layer puts them in again).

    The files the layer replaces are copied from src/.dadsfam-original, never linked: a running browser holds its
    language and picture packs open for as long as it runs, and on Windows a file that is open can't be replaced, not
    even through another of its names (a hard link). A copy is a file of the new folder's own, which nothing holds open.
    The layer replaces most of them anyway. (An engine folder made by a DadsFam Meerkat that changed fewer files has some
    of them only in its own place: those are as the engine brought them, and are copied too.) Everything else is a hard link (it takes no room). A folder that can't be
    made completely is removed again."""
    tmp = dst + ".making"
    if os.path.exists(tmp):
        remove(tmp)
    keep = os.path.join(src, ORIGINAL)
    mine = {os.path.normpath(rel) for rel in changed_files(src, None)}
    try:
        for top, dirs, files in os.walk(src):
            rel = os.path.relpath(top, src)
            if rel == ".":
                dirs[:] = [d for d in dirs if d != "extensions"]
                files = [f for f in files if f not in (INFO, INITIAL, ".layer-version")]
            os.makedirs(os.path.join(tmp, rel), exist_ok=True)
            inside_keep = rel == ORIGINAL or rel.startswith(ORIGINAL + os.sep)
            for f in files:
                s = os.path.join(top, f)
                d = os.path.join(tmp, rel, f)
                original = os.path.join(keep, rel, f)
                if os.path.islink(s):
                    os.symlink(os.readlink(s), d)
                elif not inside_keep and os.path.isfile(original):
                    shutil.copy2(original, d)
                elif not inside_keep and os.path.normpath(os.path.join(rel, f)) in mine:
                    shutil.copy2(s, d)
                else:
                    _link(s, d)
    except BaseException:
        remove(tmp)
        raise
    return tmp


def remove(path):
    """A folder (never through a link: a link is removed itself), or a file."""
    if os.path.islink(path) or os.path.isfile(path):
        os.unlink(path)
        return
    if os.path.isdir(path):
        def again(func, p, exc):
            try:
                os.chmod(p, 0o700)
                func(p)
            except OSError:
                pass
        if sys.version_info < (3, 12):
            shutil.rmtree(path, onerror=again)
        else:
            shutil.rmtree(path, onexc=again)


def restore_originals(engine):
    keep = os.path.join(engine, ORIGINAL)
    if not os.path.isdir(keep):
        return
    for top, dirs, files in os.walk(keep):
        for f in files:
            s = os.path.join(top, f)
            rel = os.path.relpath(s, keep)
            target = os.path.join(engine, rel)
            tmp = target + ".dadsfam-old"
            if os.path.exists(tmp):
                os.unlink(tmp)
            _link(s, tmp)
            util.replace(tmp, target)


class WordsFailed(Exception):
    """The words or pictures couldn't be put in; the engine can still be used with its own ("plain")."""


class TopFailed(Exception):
    """DadsFam's top bar couldn't be put in; the engine's own can still be used ("bar")."""


class PagesFailed(Exception):
    """The look couldn't be put on the engine's pages; they can still be used as they are ("words")."""


class PolicyPlaceFailed(Exception):
    """Our policy place couldn't be put in: this engine can't be used."""


class UblockFailed(Exception):
    """This uBlock Origin couldn't be put in (DadsFam's changes don't fit it): another one may still work."""


def apply(engine, platform, layer, level, ubo_package, facts, out=print):
    """Puts the layer on an engine folder that is ours alone (fresh from its archive, or made by clone()). The words and
    pictures may be left out (the lower levels) but never our policy place: without it DadsFam's safety settings would be
    missing, so PolicyPlaceFailed stops the engine from being used at all."""
    if level not in LEVELS:
        raise ValueError(f"no such level: {level}")
    keep_originals(engine, platform)
    if level != "plain":
        try:
            english = util.read_json(os.path.join(layer.folder, "brand", "names-en.json"))
            brand.brand_words(engine, os.path.join(layer.folder, "brand", "strings.map"), out, english)
            brand.brand_pictures(engine, os.path.join(layer.folder, "brand", "pictures.map"), os.path.join(layer.folder, "pictures"), out)
        except Exception as e:  # noqa: BLE001 - whatever it is, the engine's own words are the way out
            restore_originals(engine)
            raise WordsFailed(f"{type(e).__name__}: {e}") from None
    if level in ("full", "bar"):
        looks = os.path.join(layer.folder, pages.FOLDER)
        try:
            pages.dress(engine, looks, out, (lambda pak: bar.dress(pak, looks, layer.menu_id, layer.meerkat_id, out)) if level == "full" else None)
        except bar.NotThere as e:
            restore_originals(engine)
            raise TopFailed(str(e)) from None
        except Exception as e:  # noqa: BLE001 - whatever it is, the engine's own pages are the way out
            restore_originals(engine)
            raise PagesFailed(f"{type(e).__name__}: {e}") from None
    try:
        brand.set_paths(engine, platform, True, out, level in ("full", "bar"))
    except ValueError as e:
        raise PolicyPlaceFailed(str(e)) from None
    # an OSError (a file held open for a moment, a full disk) is about this computer, not the engine: it goes up as it
    # is, and the engine is tried again at the next look without counting against it
    ext = os.path.join(engine, "extensions")
    if os.path.exists(ext):
        shutil.rmtree(ext)
    os.makedirs(ext)
    for name in ("meerkat", "look", *([bar.MENU] if level == "full" else [])):
        shutil.copytree(os.path.join(layer.folder, "extensions", name), os.path.join(ext, name))
    if level != "full":
        plain_look(os.path.join(ext, "look"))
    try:
        ubo_version = ublock.patch(ubo_package, os.path.join(ext, "ublock"), layer.meerkat_id, layer.folder,
                                   layer.version, layer.date, out)
    except OSError:
        raise                       # this computer (a full disk, a file in use), not uBlock Origin
    except Exception as e:  # noqa: BLE001 - its signature, its archive or DadsFam's changes to it
        raise UblockFailed(f"{type(e).__name__}: {e}") from None
    write_initial_preferences(engine, layer)
    info = dict(facts)
    info.update({"layer": layer.version, "level": level, "ublock": ubo_version, "made": util.iso(util.now()),
                 "extensions": {"meerkat": layer.meerkat_id, "look": layer.look_id, "ublock": ublock.UBO_ID,
                                **({bar.MENU: layer.menu_id} if level == "full" else {})}})
    util.write_json(os.path.join(engine, INFO), info)
    # for the Linux starter, which only needs to compare two short texts
    util.atomic_write(os.path.join(engine, ".layer-version"), layer.version + "\n")
    return info


# What Chromium does with initial_preferences (chrome/browser/first_run): read from the engine's own folder on a
# profile's first run only, when there is no "First Run" file in the profile and no --no-first-run. The "distribution"
# part steers that first run; everything else is written into the new profile's Preferences by the engine itself, which
# also signs the settings that Windows keeps an eye on (the default search engine, the start-up pages). A Preferences
# file copied in by somebody else has no such signature, and on a Windows home PC the engine puts those settings back
# to its own. So the Windows starter lets a new profile have a real first run; the Linux starter copies
# first-preferences.json (Linux doesn't check those signatures) and always passes --no-first-run.
FIRST_RUN = {
    "distribution": {"skip_first_run_ui": True, "suppress_first_run_bubble": True,
                     "suppress_first_run_default_browser_prompt": True, "import_bookmarks": False,
                     "import_history": False, "import_home_page": False, "import_search_engine": False,
                     "do_not_create_desktop_shortcut": True, "do_not_create_quick_launch_shortcut": True,
                     "do_not_create_taskbar_shortcut": True, "make_chrome_default_for_user": False},
    "first_run_tabs": ["chrome://newtab/"],
}


def write_initial_preferences(engine, layer):
    prefs = util.read_json(os.path.join(layer.folder, "first-preferences.json"), {}) or {}
    util.write_json(os.path.join(engine, INITIAL), {**prefs, **FIRST_RUN})


def plain_look(folder):
    """The look without its pictures (they are drawn for DadsFam's own top bar): its colours alone, as in 1.1."""
    path = os.path.join(folder, "manifest.json")
    look = util.read_json(path)
    pictures = look["theme"].pop("images", {})
    for name in set(pictures.values()):
        os.unlink(os.path.join(folder, name))
    util.write_json(path, look)


def info(engine):
    return util.read_json(os.path.join(engine, INFO)) or {}


def extension_dirs(engine):
    ext = os.path.join(engine, "extensions")
    return [os.path.join(ext, n) for n in ("meerkat", "look", "ublock", bar.MENU) if os.path.isdir(os.path.join(ext, n))]
