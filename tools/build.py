#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Builds DadsFam Meerkat's layer, and test trees with an engine in them. Nothing is compiled.

    python3 -I tools/build.py --layer-only --ublock-crx FILE.crx [--engine DIR] --out DIR
        the layer as the packages install it, in DIR/layer: Meerkat's extensions ready to load, the words and
        pictures for the engine, the policies, the first settings and uBlock Origin (a plain archive of the files its
        author signed, without Peter Lowe's list, which DadsFam can't pass on; see ublock.bundle()). With an
        unpacked Linux engine, also the English texts that the word rules name (brand/names-en.json), so that the
        Windows engine, which comes without the names of its texts, gets those rules too. tools/release.py uses this.

    python3 -I tools/build.py --engine DIR --engine-version V --ublock-crx FILE.crx [--keys DIR] [--level bar] --out DIR
        a test tree (as in phase 1): DIR/root laid out like the computer it goes on, /opt/dadsfam-meerkat (the engine
        with the layer on it, made by the same code that makes the engines on people's computers),
        /etc/dadsfam-meerkat, /usr/share/applications, /usr/share/icons and /usr/bin.

  --engine          the unpacked ungoogled-chromium Linux build, as downloaded and checked
  --engine-version  its version, such as 159.0.8154.112-1
  --ublock-crx      uBlock Origin's .crx as its author signed it; the signature is checked and its key keeps uBlock's
                    ID (fkgkibajhfbepljeaefdnfnegdcjomkh)
  --keys            a folder with meerkat.pub.der, look.pub.der and menu.pub.der, the public keys that fix the IDs of
                    Meerkat's own extensions (default: packaging/keys). Public keys only; nothing here is secret.
  --level           a lower level of the layer (app/dadsfam_meerkat/layer.py), as an engine gets it that "full" fails on
  --out             a folder that doesn't exist yet

Needs python3 and rsvg-convert. Every step says what it did; a step that finds something unexpected stops the build
rather than guess.
"""
import argparse
import base64
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.dont_write_bytecode = True   # no __pycache__ folders in the source
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(ROOT, "art"))
sys.path.insert(0, os.path.join(ROOT, "app"))

import kinds  # noqa: E402
import meerkat  # noqa: E402
import top as top_art  # noqa: E402
from dadsfam_meerkat import brand, crx3, layer, pages, top, ublock  # noqa: E402

UBO_ID = ublock.UBO_ID
LAYER = os.path.join(ROOT, "layer")
APP = "opt/dadsfam-meerkat"
# the glyphs that the main menu shares with Meerkat's own pages (its other ones are in its own icons folder)
MENU_ICONS = ("back", "bookmarks", "chart", "chevron-right", "download", "history", "info", "key", "lock", "pencil", "plus",
              "power", "search", "settings", "shield-check", "sync", "trash")


def say(what):
    print(f"* {what}", flush=True)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, mode)


def fill(text, values):
    for k, v in values.items():
        text = text.replace(f"@{k}@", v)
    left = re.findall(r"@[A-Z][A-Z_]+@", text)
    if left:
        raise SystemExit(f"left unfilled: {', '.join(sorted(set(left)))}")
    return text


def release_date():
    """The day of the release, the same for every file: SOURCE_DATE_EPOCH when it is given."""
    return time.strftime("%Y-%m-%d", time.gmtime(int(os.environ.get("SOURCE_DATE_EPOCH", time.time()))))


def version():
    v = read(os.path.join(ROOT, "VERSION")).strip()
    if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", v):
        raise SystemExit(f"VERSION should be like 1.0.0, not {v!r}")
    return v


def pictures(work):
    """The logo, the wordmarks and the Shield buttons, drawn from art/meerkat.py, and the pictures of the look (the
    window's frame, the toolbar and the tabs) from art/top.py."""
    svg_dir, png_dir = os.path.join(work, "svg"), os.path.join(work, "png")
    os.makedirs(png_dir, exist_ok=True)
    for name in [*meerkat.write_all(svg_dir), *top_art.write_all(svg_dir)]:
        if name.endswith(".svg"):
            subprocess.run(["rsvg-convert", os.path.join(svg_dir, name), "-o", os.path.join(png_dir, name[:-4] + ".png")], check=True)
    say(f"pictures drawn: {len(os.listdir(png_dir))}")
    return svg_dir, png_dir


def own_extension(src, dest, values, png_dir, images, ext_version, scripts=()):
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("status.json"))
    for name in scripts:                          # scripts that name one of Meerkat's own IDs
        write(os.path.join(dest, name), fill(read(os.path.join(dest, name)), values))
    man_path = os.path.join(dest, "manifest.json")
    man = json.loads(fill(read(man_path), values))
    man["version"] = ext_version                  # the extension is as new as DadsFam Meerkat (VERSION)
    write(man_path, json.dumps(man, indent=2, ensure_ascii=False) + "\n")
    for target, name in images.items():
        os.makedirs(os.path.dirname(os.path.join(dest, target)), exist_ok=True)
        shutil.copyfile(os.path.join(png_dir, name), os.path.join(dest, target))


def make_layer(out, ubo_crx, keys=None, ext_version=None, date=None, engine=None):
    """The layer as installed with the package, in out (which must not exist). Returns facts about it."""
    keys = keys or os.path.join(ROOT, "packaging", "keys")
    ext_version = ext_version or version()
    date = date or release_date()
    os.makedirs(out)
    work = tempfile.mkdtemp(prefix="meerkat-layer-")
    try:
        with open(os.path.join(keys, "meerkat.pub.der"), "rb") as f:
            meerkat_key = f.read()
        with open(os.path.join(keys, "look.pub.der"), "rb") as f:
            look_key = f.read()
        with open(os.path.join(keys, "menu.pub.der"), "rb") as f:
            menu_key = f.read()
        meerkat_id, look_id, menu_id = crx3.id_of(meerkat_key), crx3.id_of(look_key), crx3.id_of(menu_key)
        values = {"MEERKAT_ID": meerkat_id, "MEERKAT_KEY": base64.b64encode(meerkat_key).decode(),
                  "THEME_KEY": base64.b64encode(look_key).decode(), "MENU_ID": menu_id,
                  "MENU_KEY": base64.b64encode(menu_key).decode()}
        say(f"Meerkat extension {meerkat_id}, look {look_id}, main menu {menu_id}")
        svg_dir, png_dir = pictures(work)

        # uBlock Origin from the file its author signed (the signature is checked), as a plain archive without Peter
        # Lowe's list; it is patched when it is put on an engine
        with open(ubo_crx, "rb") as f:
            blob = f.read()
        os.makedirs(os.path.join(out, "ublock"))
        bundled, _, left_out = ublock.bundle(blob, os.path.join(out, "ublock"))
        say(f"uBlock Origin: signature good; {os.path.basename(bundled)} made without {len(left_out)} entries of "
            f"Peter Lowe's list ({', '.join(sorted({n.split('/')[2] for n in left_out}))})")
        for name in ("dadsfam-bridge.js", "dadsfam-filters.txt"):
            shutil.copyfile(os.path.join(LAYER, "ublock", name), os.path.join(out, "ublock", name))
        if os.path.isdir(os.path.join(LAYER, "ublock", "replace")):
            shutil.copytree(os.path.join(LAYER, "ublock", "replace"), os.path.join(out, "ublock", "replace"))
        patched = os.path.join(work, "ublock")
        ubo_version = ublock.patch(bundled, patched, meerkat_id, out, ext_version, date, lambda line: say(line))

        images = {f"img/meerkat-{n}.png": f"meerkat-{n}.png" for n in (16, 32, 48, 64, 128)}
        images.update({f"img/shield-{s}-{n}.png": f"shield-{s}-{n}.png" for s in meerkat.SHIELD for n in (16, 24, 32)})
        ext = os.path.join(out, "extensions")
        own_extension(os.path.join(LAYER, "extensions", "meerkat"), os.path.join(ext, "meerkat"), values, png_dir, images, ext_version)
        table, counts = kinds.build(patched)
        os.makedirs(os.path.join(ext, "meerkat", "data"), exist_ok=True)       # git keeps no empty folders
        with open(os.path.join(ext, "meerkat", "data", "kinds.json"), "w", encoding="utf-8") as f:
            json.dump({"made_from": f"uBlock Origin {ubo_version}", **{k: "\n".join(v) for k, v in table.items()}}, f, separators=(",", ":"))
        say("Shield kinds: " + ", ".join(f"{k} {len(v)}" for k, v in table.items()))
        suffixes = kinds.psl(patched)                 # which site a name belongs to, from uBlock's own copy
        with open(os.path.join(ext, "meerkat", "data", "psl.json"), "w", encoding="utf-8") as f:
            json.dump({"made_from": f"uBlock Origin {ubo_version}", **{k: "\n".join(v) for k, v in suffixes.items()}},
                      f, separators=(",", ":"))
        say("Public Suffix List for the Shield: " + ", ".join(f"{k} {len(v)}" for k, v in suffixes.items()))
        own_extension(os.path.join(LAYER, "extensions", "theme"), os.path.join(ext, "look"), values, png_dir,
                      {"meerkat-48.png": "meerkat-48.png", "meerkat-128.png": "meerkat-128.png",
                       **{f"img/{n}.png": f"{n}.png" for n in top_art.NAMES}}, ext_version)
        own_extension(os.path.join(LAYER, "extensions", "menu"), os.path.join(ext, "menu"), values, png_dir,
                      {f"img/meerkat-{n}.png": f"meerkat-{n}.png" for n in (16, 32, 48)}, ext_version, scripts=("menu.js",))
        for name in MENU_ICONS:
            shutil.copyfile(os.path.join(LAYER, "extensions", "meerkat", "icons", f"{name}.svg"),
                            os.path.join(ext, "menu", "icons", f"{name}.svg"))

        shutil.copytree(os.path.join(LAYER, "brand"), os.path.join(out, "brand"))
        if engine:
            english = brand.english_names(engine, os.path.join(LAYER, "brand", "strings.map"))
            write(os.path.join(out, "brand", "names-en.json"), json.dumps(english, indent=1, ensure_ascii=False) + "\n")
            say(f"English texts of {len(english)} named texts kept for engines without names")
        shutil.copytree(png_dir, os.path.join(out, "pictures"))
        pages.Look(os.path.join(LAYER, "pages"))              # stops here if a style can't be put into a page
        top.read(os.path.join(LAYER, "pages"), menu_id, meerkat_id)       # or if the top bar's parts can't be
        shutil.copytree(os.path.join(LAYER, "pages"), os.path.join(out, "pages"))
        shutil.copyfile(os.path.join(svg_dir, "logo.svg"), os.path.join(out, "pictures", "logo.svg"))
        for level in ("managed", "recommended"):
            text = fill(read(os.path.join(LAYER, "policies", level, "dadsfam-meerkat.json")), values)
            json.loads(text)
            write(os.path.join(out, "policies", level, "dadsfam-meerkat.json"), text)
        values["LOOK_ID"] = look_id
        text = fill(read(os.path.join(LAYER, "first-preferences.json")), values)
        json.loads(text)
        write(os.path.join(out, "first-preferences.json"), text)
        ids = {"version": ext_version, "date": date, "meerkat": meerkat_id, "look": look_id, "menu": menu_id, "ublock": UBO_ID,
               "ublock_version": ubo_version}
        write(os.path.join(out, "ids.json"), json.dumps(ids, indent=1) + "\n")
        # who may talk to the helper that brings things over from DadsFam Browser: Meerkat's own extension only
        for system, path in (("linux", "/usr/libexec/dadsfam-meerkat/bring-host"), ("windows", "..\\bring-host.bat")):
            write(os.path.join(out, f"bring-host-{system}.json"), json.dumps(
                {"name": "za.co.dadsfam.meerkat", "description": "Brings your things over from DadsFam Browser", "path": path,
                 "type": "stdio", "allowed_origins": [f"chrome-extension://{meerkat_id}/"]}, indent=1) + "\n")
        say(f"layer {ext_version} made, with uBlock Origin {ubo_version}")
        return ids
    finally:
        shutil.rmtree(work, ignore_errors=True)


def test_tree(a):
    """Phase 1's test tree: the engine with the layer on it in /opt/dadsfam-meerkat."""
    root = os.path.join(a.out, "root")
    app = os.path.join(root, APP)
    lay_dir = os.path.join(a.out, "work", "layer")
    ids = make_layer(lay_dir, a.ublock_crx, a.keys, engine=a.engine)
    if not os.path.isfile(os.path.join(a.engine, "chrome")) or not os.path.isdir(os.path.join(a.engine, "locales")):
        raise SystemExit(f"{a.engine} doesn't look like an unpacked ungoogled-chromium build")
    # left out: the engine's own starter (Meerkat starts through dadsfam-meerkat) and the test-automation driver,
    # which nobody browsing needs
    shutil.copytree(a.engine, app, symlinks=True, ignore=shutil.ignore_patterns("chrome-wrapper", "chromedriver", "extensions"))
    for n in ("NOTICE.txt", "LICENSE"):
        shutil.copyfile(os.path.join(ROOT, n), os.path.join(app, n if n.endswith(".txt") else n + ".txt"))
    say("engine copied")
    lay = layer.Layer(lay_dir)
    try:
        info = layer.apply(app, "linux", lay, a.level, lay.bundled_ublock(), {"engine": a.engine_version}, lambda line: say(line))
    except layer.PolicyPlaceFailed as e:
        raise SystemExit(f"the engine's policy folder couldn't be changed ({e}); refusing to build a Meerkat that shares policies")
    say(f"extensions in place: {', '.join(info['extensions'])}")
    for level in ("managed", "recommended"):
        dest = os.path.join(root, "etc/dadsfam-meerkat", level)
        os.makedirs(dest, exist_ok=True)
        shutil.copyfile(os.path.join(lay_dir, "policies", level, "dadsfam-meerkat.json"), os.path.join(dest, "dadsfam-meerkat.json"))
    say("policies in /etc/dadsfam-meerkat")
    shutil.copyfile(os.path.join(lay_dir, "first-preferences.json"), os.path.join(app, "first-preferences.json"))
    write(os.path.join(app, "dadsfam-meerkat"), read(os.path.join(TOOLS, "test-tree", "dadsfam-meerkat")), 0o755)
    write(os.path.join(root, "usr/share/applications/dadsfam-meerkat.desktop"), read(os.path.join(ROOT, "linux", "dadsfam-meerkat.desktop")))
    for n in (16, 24, 32, 48, 64, 128, 256, 512):
        d = os.path.join(root, f"usr/share/icons/hicolor/{n}x{n}/apps")
        os.makedirs(d, exist_ok=True)
        shutil.copyfile(os.path.join(lay_dir, "pictures", f"meerkat-{n}.png"), os.path.join(d, "dadsfam-meerkat.png"))
    d = os.path.join(root, "usr/share/icons/hicolor/scalable/apps")
    os.makedirs(d, exist_ok=True)
    shutil.copyfile(os.path.join(lay_dir, "pictures", "logo.svg"), os.path.join(d, "dadsfam-meerkat.svg"))
    os.makedirs(os.path.join(root, "usr/bin"), exist_ok=True)
    os.symlink(f"/{APP}/dadsfam-meerkat", os.path.join(root, "usr/bin/dadsfam-meerkat"))
    facts = {"product": "DadsFam Meerkat", "layer": ids["version"], "engine": a.engine_version, "ublock": info["ublock"],
             "extensions": info["extensions"]}
    write(os.path.join(app, "meerkat.json"), json.dumps(facts, indent=2) + "\n")
    if not os.stat(os.path.join(app, "chrome")).st_mode & stat.S_IXUSR:
        raise SystemExit("the engine lost its permission to run")
    say(f"done: DadsFam Meerkat {ids['version']} on engine {a.engine_version}, in {root}")


def main(argv):
    ap = argparse.ArgumentParser(description="Build DadsFam Meerkat's layer, or a test tree")
    ap.add_argument("--layer-only", action="store_true")
    ap.add_argument("--engine")
    ap.add_argument("--engine-version")
    ap.add_argument("--ublock-crx", required=True)
    ap.add_argument("--keys")
    ap.add_argument("--level", choices=layer.LEVELS, default="full")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv[1:])
    if os.path.exists(a.out):
        raise SystemExit(f"{a.out} exists already; give a new folder")
    if a.layer_only:
        make_layer(os.path.join(a.out, "layer"), a.ublock_crx, a.keys, engine=a.engine)
        return 0
    if not a.engine or not a.engine_version:
        raise SystemExit("a test tree needs --engine and --engine-version")
    test_tree(a)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
