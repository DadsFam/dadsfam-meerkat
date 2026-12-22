#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Meerkat's own updater code against the real GitHub (the other tests use a stand-in):

  - GitHub's feeds of releases: the engine (Linux and Windows), uBlock Origin, DadsFam Meerkat (404 until the
    repository is public, which must mean "no updates yet") and ungoogled-chromium's source tags;
  - DadsFam's stop list (404 until the repository is public: the signed copy in updates/ must be used);
  - the engine the updater would pick today, checked against GitHub's record and ungoogled-chromium-binaries, then
    downloaded through GitHub's real 302 to its file host and checked again (unless --no-download); for Windows the
    same records, and the first KB of the file through the real 302;
  - uBlock Origin's newest release: downloaded, its signature checked, and DadsFam's changes made to it;
  - DadsFam Meerkat's newest release from the API (404 until the repository is public).

It asks GitHub's API 4 questions (of the 60 an hour each internet address has). Run it with Python's -I:

    python3 -I tests/real-github.py NEW_FOLDER [--no-download]

NEW_FOLDER is made here and must not exist yet; the downloads go into it. The results are printed as JSON."""
import hashlib
import json
import os
import sys
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "app"))

from dadsfam_meerkat import engine as eng  # noqa: E402
from dadsfam_meerkat import layerupdate, net, sigfile, stoplist, ublock, util  # noqa: E402

out_dir = os.path.abspath(sys.argv[1])
download = "--no-download" not in sys.argv
os.makedirs(out_dir)                         # a new folder for every download
report = {}
hosts = []
_connect = net._connect


def connect(host):
    hosts.append(host)
    return _connect(host)


net._connect = connect


def step(name, job):
    hosts.clear()
    t = time.monotonic()
    try:
        value = job()
        report[name] = {"ok": True, "result": value}
    except Exception as e:  # noqa: BLE001 - every step is reported, whatever happens
        report[name] = {"ok": False, "error": f"{type(e).__name__}: {e}", "status": getattr(e, "status", None),
                        "wait": getattr(e, "wait", None)}
    report[name]["seconds"] = round(time.monotonic() - t, 2)
    report[name]["hosts"] = list(dict.fromkeys(hosts))
    report[name]["api_questions"] = hosts.count("api.github.com")
    print(f"{'ok ' if report[name]['ok'] else 'NO '} {name}", file=sys.stderr, flush=True)


with open(os.path.join(SRC, "packaging", "release-key.pem"), encoding="ascii") as f:
    KEY = sigfile.raw_public(f.read())

step("engine feed, Linux", lambda: eng.feed_tags("linux")[:5])
step("engine feed, Windows", lambda: eng.feed_tags("windows")[:5])
step("uBlock Origin feed", lambda: net.feed_tags(ublock.FEED)[:5])
step("DadsFam Meerkat feed (None = no releases yet)", lambda: net.feed_tags(layerupdate.FEED, accept_missing=True))
step("ungoogled-chromium source tags", lambda: [t for t, _ in eng.source_tags()[:5]])


def stop_list():
    copy = (os.path.join(SRC, "updates", "stoplist.json"), os.path.join(SRC, "updates", "stoplist.json.sig"))
    found = stoplist.fetch(KEY, 0, copies=[copy])
    return {"serial": found.serial, "from": "the signed copy in updates/ (GitHub has none)" if found.copy else "GitHub",
            "engines stopped": sorted(found.engine)}


step("DadsFam's stop list", stop_list)
stop = stoplist.kept_copy([(os.path.join(SRC, "updates", "stoplist.json"), os.path.join(SRC, "updates", "stoplist.json.sig"))], KEY, 0)
chosen = {}


def pick(platform):
    """What the updater would pick: the newest release that passes GitHub's record, the builds list, the 24 hours and
    the stop list (as Updater.engine_choice does)."""
    now = util.now()
    notes = []
    for c in eng.candidates(platform, eng.list_releases(platform)):
        if not c.refused and c.tag in stop.engine:
            c.refused.append("DadsFam's stop list says no")
        if not c.refused:
            record = eng.builds_record(platform, c.tag)
            eng.check_builds(c, record)
        if not c.refused:
            eng.check_time(c, now)
        if c.refused:
            notes.append(f"{c.tag}: {'; '.join(c.refused)}")
            continue
        chosen[platform] = c
        return {"tag": c.tag, "file": c.name, "size": c.size, "sha256": c.sha256, "url": c.url,
                "out for hours": round((now - c.ready_at) / 3600, 1), "newer ones refused": notes}
    raise RuntimeError(f"no engine passes: {notes[:3]}")


step("engine the updater would pick, Linux (GitHub's record and the builds list)", lambda: pick("linux"))
step("engine the updater would pick, Windows (GitHub's record and the builds list)", lambda: pick("windows"))


def fetch_engine():
    c = chosen["linux"]
    dest = os.path.join(out_dir, "engine", c.name)
    t = time.monotonic()
    net.download(c.url, dest, c.size, c.sha256)
    took = time.monotonic() - t
    h = hashlib.sha256()
    with open(dest, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return {"file": dest, "bytes": os.path.getsize(dest), "sha256 again": h.hexdigest(),
            "same as both records": h.hexdigest() == c.sha256, "MB/s": round(c.size / took / 1e6, 1)}


def windows_start():
    c = chosen["windows"]
    r = net._open(c.url, {"Range": "bytes=0-1023"})
    try:
        body = r.read()
        return {"status": r.status, "Content-Range": r.getheader("Content-Range"), "bytes": len(body),
                "zip": body[:2] == b"PK", "size matches GitHub's record": (r.getheader("Content-Range") or "").endswith(f"/{c.size}"),
                "last address": r._dadsfam_url.split("?")[0], "signed query": "sig=" in r._dadsfam_url}
    finally:
        r.close()
        r._dadsfam_conn.close()


if download and "linux" in chosen:
    step("engine downloaded through GitHub's 302 and checked, Linux", fetch_engine)
if "windows" in chosen:
    step("engine's first KB through GitHub's 302, Windows (Range)", windows_start)


def ubo():
    r = ublock.latest()
    ublock.check_time(r, util.now())
    info = {"version": r.version, "refused": r.refused, "size": r.size}
    if not download or r.sha256 is None:
        return info
    dest = os.path.join(out_dir, "ublock", ublock.crx_name(r.version))
    net.download(r.url, dest, r.size, r.sha256)
    with open(dest, "rb") as f:
        blob = f.read()
    ublock.check_file(blob, r.version)
    info["signature"] = "good: signed by uBlock Origin's own key"
    patched = os.path.join(out_dir, "ublock", "patched")
    said = []
    info["patched version"] = ublock.patch(blob, patched, "gcoddafgjllbchdobjffmkpfhhnkmolf", os.path.join(SRC, "layer"),
                                           "test", time.strftime("%Y-%m-%d"), out=said.append)
    info["patch"] = said
    return info


step("uBlock Origin's newest release (downloaded, signature, DadsFam's changes)", ubo)
step("DadsFam Meerkat's newest release from the API (None = no updates yet)", lambda: layerupdate.latest())

print(json.dumps(report, indent=1, default=str))
