# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""uBlock Origin: where new versions come from, how they are checked, and DadsFam's changes to it.

New versions come from uBlock Origin's own GitHub releases (gorhill/uBlock), as the .crx file that its author signed.
That signature has to be made by the key that uBlock Origin's ID comes from (fkgkibajhfbepljeaefdnfnegdcjomkh), the
file has to have the checksum that GitHub gives for it, it has to be out for 24 hours and it may not be on DadsFam's
stop list.

The one that comes with the package isn't that .crx: DadsFam's build checks the .crx's signature and makes a plain
archive of its files without Peter Lowe's list (which DadsFam can't pass on, see drop_unshareable), with uBlock's own
public key in its manifest (bundle()). That archive is only taken from the package's own layer/ublock folder; anything
else has to be a .crx with uBlock Origin's signature (unpack()).

When it is put on an engine:

  - manifest.json: "update_url" out (Meerkat brings new versions itself), "key" in (uBlock's own public key, so the ID
    stays the same when the browser loads it from a folder);
  - background.html: one line that loads js/dadsfam-bridge.js, which lets the Shield use uBlock's "off for this site"
    switch, answers Meerkat's own extension only, keeps uBlock on DadsFam's settings, and loads again the pages uBlock
    couldn't filter (opened before it was ready, or while it reloaded its lists);
  - js/vapi-background.js: restart() starts uBlock's background page again instead of reloading the extension (the
    browser switches off a folder-loaded extension that reloads itself);
  - every file in the layer's ublock/replace folder replaces or adds the file with the same path: DadsFam's own
    "Page blocked" page and its style, for example. uBlock's scripts stay as they are;
  - DadsFam's own small list (the layer's ublock/dadsfam-filters.txt: the rules that stop Google's sign-in pop-ups),
    as one of uBlock's built-in lists, read from the folder and never fetched from the web; DadsFam's policy switches
    it on. The person's own filters ("My filters", and the rules "Block element" makes) are theirs: DadsFam's policy
    doesn't touch them;
  - js/storage.js: at each start uBlock switches DadsFam's lists on again (DadsFam's policy), and keeps on the lists
    the person switched on themselves (stock uBlock Origin would switch those off again).

Every change is listed in DADSFAM-CHANGES.txt in the folder, with the date, as uBlock Origin's licence (GPLv3, section
5a) asks."""
import base64
import binascii
import io
import json
import os
import re
import shutil
import textwrap
import zipfile

from . import crx3, net, util

UBO_ID = "fkgkibajhfbepljeaefdnfnegdcjomkh"
LATEST = "https://api.github.com/repos/gorhill/uBlock/releases/latest"
FEED = "https://github.com/gorhill/uBlock/releases.atom"
DOWNLOAD = "https://github.com/gorhill/uBlock/releases/download/{tag}/{name}"
WAIT = 24 * 3600
MAX_SIZE = 40 * 1000 * 1000
# files that DadsFam's code changes; a replacement file may not take their place
CODE_CHANGED = ("manifest.json", "background.html", "js/vapi-background.js", "js/assets.js", "js/dadsfam-bridge.js",
                "js/storage.js", "assets/assets.json", "assets/dadsfam/dadsfam-filters.txt", "DADSFAM-CHANGES.txt")
CRX = ".chromium.crx"
BUNDLED = ".dadsfam.zip"
# DadsFam's own list, as uBlock Origin's list of lists names it
OWN_LIST = "dadsfam-0"
OWN_LIST_FILE = "assets/dadsfam/dadsfam-filters.txt"
OWN_LIST_ENTRY = {"content": "filters", "group": "default", "title": "DadsFam Meerkat \u2013 Google sign-in pop-ups",
                  "contentURL": [OWN_LIST_FILE]}


def crx_name(version):
    return f"uBlock0_{version}{CRX}"


def bundled_name(version):
    return f"uBlock0_{version}{BUNDLED}"


def version_in_name(name):
    """The version a uBlock Origin file's name says ("uBlock0_1.78.0.chromium.crx"), or None."""
    for end in (CRX, BUNDLED):
        if name.startswith("uBlock0_") and name.endswith(end):
            return name[len("uBlock0_"):-len(end)]
    return None


class Release:
    def __init__(self, version, url, size, sha256, ready_at):
        self.version, self.url, self.size, self.sha256, self.ready_at = version, url, size, sha256, ready_at
        self.refused = []


def latest(fetch=None, cache=None):
    """What uBlock Origin's newest GitHub release offers, with reasons to refuse it in .refused."""
    obj = fetch() if fetch else net.get_json(LATEST, cache=cache)
    tag = obj.get("tag_name") if isinstance(obj, dict) else None
    if not isinstance(tag, str) or util.simple_version(tag) is None:
        raise net.NetError("uBlock Origin's newest release can't be read")
    name = crx_name(tag)
    a = next((a for a in obj.get("assets") or [] if isinstance(a, dict) and a.get("name") == name), None)
    r = Release(tag, DOWNLOAD.format(tag=tag, name=name), None, None, None)
    if obj.get("draft") or obj.get("prerelease"):
        r.refused.append("it is a test release")
    if a is None:
        r.refused.append("it has no file for Chromium-based browsers")
        return r
    digest = (a.get("digest") or "").lower()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        r.refused.append("GitHub gives no checksum for its file")
    else:
        r.sha256 = digest[7:]
    if a.get("browser_download_url") != r.url:
        r.refused.append("its download address isn't the one for this release")
    if not isinstance(a.get("size"), int) or not 0 < a["size"] < MAX_SIZE:
        r.refused.append("its file has a size that can't be right")
    r.size = a.get("size")
    times = [util.parse_time(obj.get("published_at")), util.parse_time(a.get("updated_at"))]
    if None in times:
        r.refused.append("GitHub gives no time for it")
    else:
        r.ready_at = max(times)
    return r


def check_time(r, now):
    if r.ready_at is not None and now - r.ready_at < WAIT:
        r.refused.append("it came out less than 24 hours ago")


def check_file(blob, version):
    """The .crx has to be signed by uBlock Origin's key and be the version it says. Returns (archive, key)."""
    ext_id, _, archive, owner = crx3.check_bytes(blob, UBO_ID)
    man = json.loads(zipfile.ZipFile(io.BytesIO(archive)).read("manifest.json").decode("utf-8"))
    if man.get("version") != version:
        raise ValueError(f"the file says it is uBlock Origin {man.get('version')}, not {version}")
    return archive, owner


def unpack(path, package_dir=None):
    """(archive, key): uBlock Origin's files in path as a ZIP, and the public key its ID comes from. A .crx has to be
    signed by uBlock Origin's own key, wherever it is (the updater's downloads). The plain archive DadsFam's build makes
    from that signed file is only taken from package_dir, the package's own layer/ublock folder (which only the
    package's installer writes), and its manifest has to carry uBlock Origin's key."""
    name = os.path.basename(path)
    with open(path, "rb") as f:
        blob = f.read()
    if name.endswith(CRX):
        _, _, archive, owner = crx3.check_bytes(blob, UBO_ID)
        return archive, owner
    if not name.endswith(BUNDLED):
        raise ValueError(f"{name} isn't a uBlock Origin package")
    if not package_dir or os.path.realpath(os.path.dirname(path)) != os.path.realpath(package_dir):
        raise ValueError(f"{name}: a plain uBlock Origin archive is only taken from DadsFam Meerkat's own package")
    man = json.loads(zipfile.ZipFile(io.BytesIO(blob)).read("manifest.json").decode("utf-8"))
    owner = base64.b64decode(man.get("key") or "", validate=True)
    if crx3.id_of(owner) != UBO_ID:
        raise ValueError(f"{name} doesn't carry uBlock Origin's key")
    return blob, owner


def version_of(path, package_dir=None):
    try:
        archive, _ = unpack(path, package_dir)
        man = json.loads(zipfile.ZipFile(io.BytesIO(archive)).read("manifest.json").decode("utf-8"))
        v = man.get("version")
        return v if isinstance(v, str) and v == version_in_name(os.path.basename(path)) else None
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, binascii.Error):
        return None


def bundle(crx_blob, dest_dir):
    """DadsFam's build: the plain archive of uBlock Origin that goes in the package, from the .crx its author signed
    (whose signature is checked here): the same files in the same order, without Peter Lowe's list
    (UNSHAREABLE_FILES), and with uBlock Origin's public key in manifest.json, so that its ID stays the same. Returns
    (path, version, what was left out)."""
    _, _, archive, owner = crx3.check_bytes(crx_blob, UBO_ID)
    src = zipfile.ZipFile(io.BytesIO(archive))
    man = json.loads(src.read("manifest.json").decode("utf-8"))
    version = man.get("version")
    if not isinstance(version, str) or util.simple_version(version) is None:
        raise ValueError("uBlock Origin's manifest has no version that can be read")
    man["key"] = base64.b64encode(owner).decode()
    left_out = []
    path = os.path.join(dest_dir, bundled_name(version))
    with zipfile.ZipFile(path + ".new", "w") as out:
        for info in src.infolist():
            name = info.filename
            if not _safe_rel(name.rstrip("/")):
                raise ValueError(f"uBlock's package has a strange path in it: {name}")
            if any(name == rel or name.startswith(rel + "/") for rel in UNSHAREABLE_FILES):
                left_out.append(name)
                continue
            data = src.read(info)
            if name == "manifest.json":
                data = (json.dumps(man, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            entry = zipfile.ZipInfo(name, date_time=info.date_time)
            entry.external_attr = info.external_attr
            entry.compress_type = zipfile.ZIP_STORED if name.endswith("/") else zipfile.ZIP_DEFLATED
            out.writestr(entry, data, compresslevel=9)
    if not left_out:
        os.unlink(path + ".new")
        raise ValueError("Peter Lowe's list wasn't found in uBlock Origin's package; the package has changed and needs a look")
    os.replace(path + ".new", path)
    return path, version, left_out


# ------------------------------------------------------------------------------------------------ DadsFam's changes

CHANGES = """uBlock Origin {version}, as shipped in DadsFam Meerkat
=====================================================

This is uBlock Origin by Raymond Hill and contributors (https://github.com/gorhill/uBlock), licensed under the GNU
General Public License version 3 (see LICENSE.txt in this folder). DadsFam changed it as follows, on {date}
(DadsFam Meerkat {layer}):

- manifest.json: the "update_url" line was removed (DadsFam Meerkat brings new versions itself) and a "key" line was
  added, holding uBlock Origin's own public key, so its ID stays the same when the browser loads it from this folder.
- background.html: one line added, which loads js/dadsfam-bridge.js.
- js/dadsfam-bridge.js: new. It answers the DadsFam Meerkat extension only, and lets the Shield panel read and change
  uBlock Origin's own "off for this site" switch. It makes sure uBlock Origin uses DadsFam's settings from its very
  first start, and loads again the pages uBlock Origin couldn't filter: those that opened before it was ready, and
  those that were loading while it reloaded its lists. It is under the same GPLv3.
- js/vapi-background.js: restart() starts uBlock Origin's background page again instead of reloading the whole
  extension, because the browser switches off a folder-loaded extension that reloads itself.
- js/dadsfam-bridge.js also says, when DadsFam Meerkat asks, whether uBlock Origin is ready to filter, so that a link
  from another program is opened only then.
- assets/dadsfam/dadsfam-filters.txt: new, DadsFam's own small list (the rules that stop Google's sign-in pop-ups,
  which would otherwise sign the person in to Google on any site). assets/assets.json names it ("{own}") as a list
  read from this folder only, and js/assets.js keeps it in the list of lists uBlock Origin fetches from the web.
- js/storage.js: when DadsFam's policy names the lists to switch on, the lists the person switched on themselves stay
  on as well (stock uBlock Origin would switch them off again at each start).
{dropped}{replaced}
Nothing else was changed. The source of every file is the file itself; DadsFam's changes are under the same GPLv3.
"""


def _safe_rel(rel):
    parts = rel.replace("\\", "/").split("/")
    return not (rel.startswith("/") or ".." in parts or "" in parts or ":" in parts[0])


def patch(package, dest, meerkat_id, layer_dir, layer_version, date, out=print):
    """uBlock Origin from package (a .crx its author signed, or the package's own plain archive in layer_dir/ublock),
    with DadsFam's changes, into dest (which must not exist yet). layer_dir holds ublock/dadsfam-bridge.js,
    ublock/dadsfam-filters.txt and ublock/replace/. Returns uBlock's version."""
    archive, owner = unpack(package, os.path.join(layer_dir, "ublock"))
    how = "signature good" if package.endswith(CRX) else "the package's own archive"
    zf = zipfile.ZipFile(io.BytesIO(archive))
    for n in zf.namelist():
        if not _safe_rel(n.rstrip("/")) or n.startswith("/"):
            raise ValueError(f"uBlock's package has a strange path in it: {n}")
    tmp = dest + ".new"
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    zf.extractall(tmp)

    dropped = drop_unshareable(tmp, built=package.endswith(BUNDLED))
    own_list(tmp, layer_dir)

    # DadsFam's replacement files first, so that the code changes below are always made to uBlock's own code
    replaced, added = [], []
    rdir = os.path.join(layer_dir, "ublock", "replace")
    if os.path.isdir(rdir):
        for top, dirs, files in os.walk(rdir):
            dirs.sort()
            for f in sorted(files):
                src = os.path.join(top, f)
                rel = os.path.relpath(src, rdir).replace(os.sep, "/")
                if os.path.islink(src) or not _safe_rel(rel):
                    raise ValueError(f"layer/ublock/replace/{rel} can't be used: links and strange names aren't allowed")
                if rel in CODE_CHANGED:
                    raise ValueError(f"layer/ublock/replace/{rel}: DadsFam's code changes that file; it can't be replaced")
                target = os.path.join(tmp, *rel.split("/"))
                (replaced if os.path.exists(target) else added).append(rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copyfile(src, target)

    man_path = os.path.join(tmp, "manifest.json")
    man = json.loads(util.read_text(man_path))
    man.pop("update_url", None)                 # a folder isn't updated by the browser; Meerkat brings new versions
    man["key"] = base64.b64encode(owner).decode()
    _write(man_path, json.dumps(man, indent=2, ensure_ascii=False) + "\n")
    page = os.path.join(tmp, "background.html")
    html = util.read_text(page)
    tag = '<script src="js/start.js" type="module"></script>'
    if html.count(tag) != 1:
        raise ValueError("uBlock's background.html has changed; the bridge needs a look before it can be added")
    _write(page, html.replace(tag, tag + '\n<script src="js/dadsfam-bridge.js" type="module"></script>'))
    # uBlock restarts itself after its first start, and after a settings backup is restored. Restarting the whole
    # extension makes the engine treat a folder-loaded extension as a developer's and switch it off, so uBlock's own
    # page is started again instead, which does the same job.
    vapi = os.path.join(tmp, "js", "vapi-background.js")
    code = util.read_text(vapi)
    old = "    restart: function() {\n        browser.runtime.reload();\n    },"
    if code.count(old) != 1:
        raise ValueError("uBlock's restart has changed; it needs a look before Meerkat can use this version")
    _write(vapi, code.replace(old, "    restart: function() {\n        // DadsFam Meerkat: start the background page again rather"
                                   " than reload the extension\n        self.location.reload();\n    },"))
    bridge = util.read_text(os.path.join(layer_dir, "ublock", "dadsfam-bridge.js"))
    if "@MEERKAT_ID@" not in bridge:
        raise ValueError("layer/ublock/dadsfam-bridge.js has no place for Meerkat's ID")
    _write(os.path.join(tmp, "js", "dadsfam-bridge.js"), bridge.replace("@MEERKAT_ID@", meerkat_id))
    lines = [f"- {rel}: replaced with DadsFam's own version (DadsFam Meerkat's look and words; uBlock Origin's scripts "
             "are unchanged)." for rel in replaced]
    lines += [f"- {rel}: new, added by DadsFam." for rel in added]
    wrapped = "".join(textwrap.fill(line, 118, subsequent_indent="  ") + "\n" for line in lines)
    _write(os.path.join(tmp, "DADSFAM-CHANGES.txt"),
           CHANGES.format(version=man["version"], date=date, layer=layer_version, replaced=wrapped, own=OWN_LIST,
                          dropped="".join(textwrap.fill(line, 118, subsequent_indent="  ") + "\n" for line in dropped)))
    util.rename(tmp, dest)
    out(f"uBlock Origin {man['version']}: {how} ({UBO_ID}); bridge, restart change, DadsFam's list and "
        f"{len(replaced)} replaced and {len(added)} added files")
    return man["version"]


def own_list(folder, layer_dir):
    """DadsFam's own list in an unpacked uBlock Origin: its file, its entry in the list of lists, the same entry in
    every list of lists uBlock fetches from the web, and the person's own lists kept on at each start (js/storage.js)."""
    text = util.read_text(os.path.join(layer_dir, "ublock", "dadsfam-filters.txt"))
    target = os.path.join(folder, *OWN_LIST_FILE.split("/"))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    _write(target, text)
    path = os.path.join(folder, "assets", "assets.json")
    data = json.loads(util.read_text(path))
    if OWN_LIST in data or "assets.json" not in data:
        raise ValueError("uBlock's assets.json has changed; DadsFam's list needs a look before it can be added")
    entry = json.dumps(OWN_LIST_ENTRY, indent="\t", ensure_ascii=False).replace("\n", "\n\t")
    body = util.read_text(path).rstrip()
    if not body.endswith("}"):
        raise ValueError("uBlock's assets.json has changed; DadsFam's list needs a look before it can be added")
    _write(path, body[:-1].rstrip() + f',\n\t"{OWN_LIST}": {entry}\n}}\n')
    if json.loads(util.read_text(path)).get(OWN_LIST) != OWN_LIST_ENTRY:
        raise ValueError("DadsFam's list couldn't be added to uBlock's assets.json")
    code_path = os.path.join(folder, "js", "assets.js")
    code = util.read_text(code_path)
    old = "        newDict = JSON.parse(json);\n"
    if code.count(old) != 1:
        raise ValueError("uBlock's assets.js has changed; DadsFam's list couldn't be kept in it")
    _write(code_path, code.replace(old, old + "        // DadsFam Meerkat: DadsFam's own list, read from this folder only\n"
                                              f"        newDict[{json.dumps(OWN_LIST)}] = {json.dumps(OWN_LIST_ENTRY)};\n"))
    store_path = os.path.join(folder, "js", "storage.js")
    store = util.read_text(store_path)
    old = "        bin.selectedFilterLists = toOverwrite.filterLists;\n"
    if store.count(old) != 1:
        raise ValueError("uBlock's storage.js has changed; the person's own lists couldn't be kept on")
    unshareable = ", ".join(json.dumps(k) for k in UNSHAREABLE_LISTS)
    _write(store_path, store.replace(old, "        " + textwrap.dedent(f"""\
        // DadsFam Meerkat: DadsFam's lists are switched on at every start, and the lists the person switched on
        // themselves stay on as well
        const ownLists = (await vAPI.storage.get('selectedFilterLists') || {{}}).selectedFilterLists;
        bin.selectedFilterLists = Array.from(new Set([
            ...toOverwrite.filterLists,
            ...(Array.isArray(ownLists) ? ownLists : []),
        ])).filter(key => typeof key === 'string' && [ {unshareable} ].includes(key) === false);
    """).replace("\n", "\n        ").rstrip(" ")))


# Peter Lowe's list ("plowe-0") is under the McRae General Public License, which forbids any use that could make anybody
# money. DadsFam can't pass that on under the GPLv3 (or at all, in something that may be sold or used by a business),
# and DadsFam's settings never switch it on, so neither DadsFam Meerkat's package (bundle()) nor the copy of uBlock
# Origin it installs carries it. A newer uBlock Origin the updater fetches from uBlock's own GitHub page, as its author
# signed it, still has it in its .crx on the person's computer; the copy put on the engine leaves it out.
UNSHAREABLE_LISTS = ("plowe-0",)
UNSHAREABLE_FILES = ("assets/thirdparties/pgl.yoyo.org",)


def drop_unshareable(folder, built=False):
    """Takes the lists above out of an unpacked uBlock Origin; returns the lines for DADSFAM-CHANGES.txt. built: it
    comes from the package's own archive, which DadsFam's build made without those files."""
    lines = []
    for rel in UNSHAREABLE_FILES:
        path = os.path.join(folder, *rel.split("/"))
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        elif not built:
            continue
        lines.append(f"- {rel}/: removed (Peter Lowe's list: its terms, the McRae General Public License, forbid any "
                     "use that could make anybody money, which can't be passed on under the GPLv3)"
                     + (", when DadsFam Meerkat was built." if built else "."))
    path = os.path.join(folder, "assets", "assets.json")
    if os.path.isfile(path):
        text = util.read_text(path)
        cut = []
        for key in UNSHAREABLE_LISTS:
            # one entry of uBlock's list of lists: from its name, one tab in, to its closing brace, one tab in
            m = re.search(r'\n\t"' + re.escape(key) + r'": \{.*?\n\t\},?(?=\n)', text, re.S)
            if m:
                text = text[:m.start()] + text[m.end():]
                cut.append(key)
        if cut:
            text = re.sub(r",(\n\})\s*$", r"\1\n", text)      # if the last entry went, the one before ends the list
            data = json.loads(text)
            if any(k in data for k in UNSHAREABLE_LISTS):
                raise ValueError("uBlock's assets.json has changed; Peter Lowe's list couldn't be taken out of it")
            _write(path, text)
            lines.append(f"- assets/assets.json: the entry for {', '.join(cut)} (Peter Lowe's list) removed, so uBlock "
                         "Origin doesn't offer it.")
    # uBlock Origin also fetches its list of lists from the web, and switches on any list there that is on by default
    # and new to it: Peter Lowe's would come back that way, a minute after the first start. So it is taken out of every
    # list of lists uBlock reads.
    code_path = os.path.join(folder, "js", "assets.js")
    code = util.read_text(code_path)
    old = "        newDict = JSON.parse(json);\n"
    if code.count(old) != 1:
        raise ValueError("uBlock's assets.js has changed; Peter Lowe's list couldn't be kept out of it")
    keys = ", ".join(json.dumps(k) for k in UNSHAREABLE_LISTS)
    _write(code_path, code.replace(old, old + f"        // DadsFam Meerkat: lists whose terms DadsFam can't pass on stay out\n"
                                              f"        for ( const key of [ {keys} ] ) {{ delete newDict[key]; }}\n"))
    lines.append(f"- js/assets.js: two lines added, which take {', '.join(UNSHAREABLE_LISTS)} (Peter Lowe's list) out of "
                 "the list of lists uBlock Origin fetches from the web, so it can't be switched on from there either.")
    return lines


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
