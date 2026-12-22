#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Makes a DadsFam Meerkat release in one go:

    python3 -I tools/release.py OUT [--key KEY] [--engine-archive FILE] [--ublock-crx FILE] [--work DIR] [--no-windows]

OUT is a new folder. At the end it holds exactly what is published, and nothing else (the version comes from VERSION):

    dadsfam-meerkat-V-1.x86_64.rpm          Fedora
    dadsfam-meerkat-V-1-x86_64.pkg.tar.zst  Arch and CachyOS
    DadsFam-Meerkat-Setup-V.exe             Windows, per person, no administrator needed
    dadsfam-meerkat-V.tar.gz                the source, uBlock Origin's included (third_party/ublock)
    SHA256SUMS, SHA256SUMS.sig              signed with Meerkat's release key

What it is made from (the downloads, among them the engine that is never published, the layer and the build folders)
goes in a work folder outside OUT: a new one in ../dadsfam-meerkat-work next to this source folder, removed when the
release is ready (kept for a look if something fails), or --work DIR, a new folder that is kept.

The steps:
  1. DadsFam's stop list (updates/stoplist.json) has to carry Meerkat's signature.
  2. uBlock Origin: the newest release on its GitHub page, the .crx its author signed: GitHub's checksum, the signature
     against uBlock Origin's ID, 24 hours old, not on the stop list.
  3. The newest ungoogled-chromium Linux engine that passes the updater's own checks: for the English texts of the
     named words (brand/names-en.json, for the Windows engine) and the quick tests. It is never part of a release.
  4. The embedded Python for Windows from python.org: python.org's SHA-256 and the Python Software Foundation's
     signature on python.exe.
  5. third_party/ublock: the complete uBlock Origin source as Meerkat ships it (GPLv3), made again.
  6. In the build container (podman, localhost/meerkat-upd-build): the layer, the quick tests, the RPM, the Arch
     package, the Windows starter and installer.
  7. The source tarball, then SHA256SUMS and SHA256SUMS.sig, here: the private key never goes into a container, and
     is only handed to openssl by its path.

--key defaults to ../dadsfam-meerkat-keys/release-ed25519.pem next to this source folder (a folder no container
mounts; sign on this computer only). --engine-archive and
--ublock-crx use files that are already downloaded (they are checked all the same).
"""
import argparse
import calendar
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

from dadsfam_meerkat import engine, net, sigfile, stoplist, ublock, util  # noqa: E402

IMAGE = "localhost/meerkat-upd-build"
PRIVATE = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----")
PYTHON = "3.14.11"           # the embedded Python for Windows (python.org's "embeddable package")


def say(what):
    print(f"* {what}", flush=True)


def version():
    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as f:
        return f.read().strip()


def key_raw():
    with open(os.path.join(ROOT, "packaging", "release-key.pem"), encoding="ascii") as f:
        return sigfile.raw_public(f.read())


def new_folder(work, name):
    """Every download in a folder of its own."""
    path = os.path.join(work, name)
    if os.path.exists(path):
        shutil.rmtree(path)
    os.makedirs(path)
    return path


# ------------------------------------------------------------------------------------------------ 1-4: on this computer

def stop_list():
    path = os.path.join(ROOT, "updates", "stoplist.json")
    with open(path, "rb") as f, open(path + ".sig", "rb") as g:
        s = stoplist.parse(f.read(), g.read(), key_raw(), 0)
    say(f"stop list number {s.serial}: signed")
    return s


def get_ublock(work, stop, given):
    r = ublock.latest()
    ublock.check_time(r, util.now())
    if r.version in stop.ublock:
        r.refused.append("it is on the stop list")
    if r.refused:
        raise SystemExit(f"uBlock Origin {r.version} can't be used: {'; '.join(r.refused)}")
    folder = new_folder(work, f"dl-ublock-{r.version}")
    if given:
        if os.path.basename(given) != ublock.crx_name(r.version) or net.sha256_file(given) != r.sha256:
            raise SystemExit(f"{given} isn't uBlock Origin {r.version} as GitHub has it")
        path = os.path.join(folder, ublock.crx_name(r.version))
        shutil.copyfile(given, path)
    else:
        path = net.download(r.url, os.path.join(folder, ublock.crx_name(r.version)), r.size, r.sha256)
    with open(path, "rb") as f:
        ublock.check_file(f.read(), r.version)
    say(f"uBlock Origin {r.version}: GitHub's checksum, its author's signature and its age are right")
    return path, r.version


def get_engine(work, stop, given):
    now = util.now()
    for c in engine.candidates("linux", engine.list_releases("linux")):
        if not c.refused and c.tag in stop.engine:
            c.refused.append("it is on the stop list")
        if not c.refused:
            engine.check_builds(c, engine.builds_record("linux", c.tag))
        if not c.refused:
            engine.check_time(c, now)
        if c.refused:
            say(f"engine {c.tag} not used: {'; '.join(c.refused)}")
            continue
        if given:
            if os.path.basename(given) != c.name or net.sha256_file(given) != c.sha256:
                raise SystemExit(f"{given} isn't {c.name} as both records give it")
            archive = given
        else:
            folder = new_folder(work, f"dl-engine-{c.tag}")
            archive = net.download(c.url, os.path.join(folder, c.name), c.size, c.sha256)
        dest = os.path.join(work, "engine")
        if os.path.exists(dest):
            shutil.rmtree(dest)
        engine.unpack(archive, dest, "linux")
        say(f"engine {c.tag}: both records agree, out for more than 24 hours, unpacked")
        return dest, c.tag
    raise SystemExit("no ungoogled-chromium Linux engine passes the checks right now")


def get_python(work):
    """python.org's embeddable Python for Windows: the SHA-256 python.org gives for it, and the Python Software
    Foundation's Authenticode signature on python.exe (checked with osslsigncode in the build container)."""
    files = net_json_python(PYTHON)
    name = f"python-{PYTHON}-embed-amd64.zip"
    entry = next((f for f in files if f.get("url", "").endswith("/" + name)), None)
    if not entry or not entry.get("sha256_sum"):
        raise SystemExit(f"python.org doesn't list {name} with a SHA-256")
    folder = new_folder(work, f"dl-python-{PYTHON}")
    url = f"https://www.python.org/ftp/python/{PYTHON}/{name}"
    if entry["url"] != url:
        raise SystemExit(f"python.org lists {entry['url']}, not {url}")
    path = os.path.join(folder, name)
    subprocess.run(["curl", "-fsSL", "--proto", "=https", "--tlsv1.2", "-o", path, url], check=True)
    if net.sha256_file(path) != entry["sha256_sum"].lower():
        raise SystemExit(f"{name} doesn't match the SHA-256 that python.org gives")
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.startswith("/") or ".." in n.replace("\\", "/").split("/"):
                raise SystemExit(f"{name} has a strange name in it: {n}")
    say(f"Python {PYTHON} for Windows: python.org's SHA-256 is right")
    return path


def net_json_python(ver):
    """The files of one Python release, from python.org's own list (https only)."""
    import urllib.request
    import ssl

    def get(url):
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": net.AGENT}),
                                    context=ssl.create_default_context(), timeout=60) as r:
            if not r.geturl().startswith("https://www.python.org/"):
                raise SystemExit("python.org sent us elsewhere")
            return json.loads(r.read(4 << 20))
    slug = "python-" + ver.replace(".", "")
    releases = get(f"https://www.python.org/api/v2/downloads/release/?slug={slug}")
    if not releases:
        raise SystemExit(f"python.org doesn't know Python {ver}")
    rid = releases[0]["resource_uri"].rstrip("/").split("/")[-1]
    return get(f"https://www.python.org/api/v2/downloads/release_file/?release={rid}")


def third_party(crx, ubo_version, date):
    """third_party/ublock: uBlock Origin as Meerkat ships it, with DadsFam's changes (Meerkat's ID filled in)."""
    from dadsfam_meerkat import crx3
    with open(os.path.join(ROOT, "packaging", "keys", "meerkat.pub.der"), "rb") as f:
        meerkat_id = crx3.id_of(f.read())
    dest = os.path.join(ROOT, "third_party", "ublock")
    tmp = dest + ".new"
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    with open(crx, "rb") as f:
        ublock.patch(f.read(), tmp, meerkat_id, os.path.join(ROOT, "layer"), version(), date, lambda s: None)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.rename(tmp, dest)
    say(f"third_party/ublock: uBlock Origin {ubo_version} with DadsFam's changes")


# ------------------------------------------------------------------------------------------------ 6: in the container

def inside(out, work):
    """Runs in the build container: the layer, the quick tests and the three packages."""
    import build
    v = version()
    crx = next(os.path.join(work, d, n) for d in sorted(os.listdir(work)) if d.startswith("dl-ublock-")
               for n in os.listdir(os.path.join(work, d)) if n.endswith(".crx"))
    lay = os.path.join(work, "layer")
    if os.path.exists(lay):
        shutil.rmtree(lay)
    build.make_layer(lay, crx, engine=os.path.join(work, "engine"))
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tests", "quick.py"), "--crx", crx, "--layer", lay,
                        "--engine", os.path.join(work, "engine")])
    if r.returncode != 0:
        raise SystemExit("the quick tests failed; nothing was built")
    for kind in ("rpm", "pacman"):
        stage = os.path.join(work, f"stage-{kind}")
        if os.path.exists(stage):
            shutil.rmtree(stage)
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "packaging", "stage.py"), lay, stage, kind], check=True,
                       stdout=subprocess.DEVNULL)
    top = os.path.join(work, "rpm")
    if os.path.exists(top):
        shutil.rmtree(top)
    subprocess.run(["rpmbuild", "-bb", "--quiet", "--define", f"_topdir {top}", "--define", f"mk_version {v}",
                    "--define", f"mk_stage {os.path.join(work, 'stage-rpm')}",
                    os.path.join(ROOT, "packaging", "rpm", "dadsfam-meerkat.spec")], check=True)
    shutil.copyfile(os.path.join(top, "RPMS", "x86_64", f"dadsfam-meerkat-{v}-1.x86_64.rpm"),
                    os.path.join(out, f"dadsfam-meerkat-{v}-1.x86_64.rpm"))
    subprocess.run([sys.executable, "-I", os.path.join(ROOT, "packaging", "arch", "build_pkg.py"),
                    os.path.join(work, "stage-pacman"), out, v], check=True, stdout=subprocess.DEVNULL)
    say("RPM and Arch package built")
    if os.path.isdir(os.path.join(work, "windows-python")) or any(d.startswith("dl-python-") for d in os.listdir(work)):
        subprocess.run(["bash", os.path.join(ROOT, "packaging", "build-windows.sh"), out, work], check=True)
        say("Windows installer built")


# ------------------------------------------------------------------------------------------------ 7: here again

def source_tarball(out, date_epoch):
    v = version()
    name = f"dadsfam-meerkat-{v}"
    skip_dirs = {".git", "__pycache__", "build", "out", "dl", "stage"}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for top, dirs, files in os.walk(ROOT):
            dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not (top == ROOT and d.endswith(".new")))
            rel = os.path.relpath(top, ROOT)
            kept = [f for f in sorted(files) if not f.endswith(".pyc")]
            # an empty folder is left out, as git leaves it out: the tarball holds what the repository holds
            entries = ([(rel, None)] if kept or dirs else []) + [(os.path.join(rel, f), f) for f in kept]
            for path, f in entries:
                full = os.path.join(ROOT, path)
                arc = os.path.normpath(os.path.join(name, path))
                info = tar.gettarinfo(full, arc)
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                info.mtime = date_epoch
                if info.isreg():
                    with open(full, "rb") as h:
                        data = h.read()
                    if PRIVATE.search(data):
                        raise SystemExit(f"{path} holds a private key; it can't go into the source tarball")
                    info.mode = 0o755 if os.access(full, os.X_OK) else 0o644
                    tar.addfile(info, io.BytesIO(data))
                elif info.isdir():
                    info.mode = 0o755
                    tar.addfile(info)
                elif info.issym():
                    tar.addfile(info)
    target = os.path.join(out, f"{name}.tar.gz")
    with open(target, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=date_epoch, filename="") as gz:
        gz.write(buf.getvalue())
    say(f"source tarball {os.path.basename(target)}")


def release_day(epoch):
    """The release's day and its midnight, both in UTC, so the same day gives the same files and the same date
    everywhere: here (third_party/ublock) and in the build container (the layer, whose date goes into uBlock Origin's
    DADSFAM-CHANGES.txt). Midnight once came from the local clock, and a release made in South Africa (UTC+2) gave the
    layer the day before."""
    date = time.strftime("%Y-%m-%d", time.gmtime(epoch))
    return date, calendar.timegm(time.strptime(date, "%Y-%m-%d"))


def main(argv):
    ap = argparse.ArgumentParser(description="Make a DadsFam Meerkat release")
    ap.add_argument("out")
    ap.add_argument("--key", default=os.path.join(os.path.dirname(ROOT), "dadsfam-meerkat-keys", "release-ed25519.pem"))
    ap.add_argument("--engine-archive")
    ap.add_argument("--ublock-crx")
    ap.add_argument("--work", help="a new folder for the downloads and build folders, kept afterwards")
    ap.add_argument("--no-windows", action="store_true")
    ap.add_argument("--inside", metavar="WORK", help=argparse.SUPPRESS)
    a = ap.parse_args(argv[1:])
    if a.inside:
        inside(a.out, a.inside)
        return 0
    out = os.path.abspath(a.out)
    if os.path.exists(out) and os.listdir(out):
        raise SystemExit(f"{out} isn't empty; give a new folder")
    if not os.path.exists(a.key) or os.stat(a.key).st_mode & 0o077:
        raise SystemExit(f"{a.key}: Meerkat's release key isn't there, or others can read it (it has to be 0600)")
    date, epoch = release_day(int(os.environ.get("SOURCE_DATE_EPOCH", time.time())))
    if a.work:
        work, keep = os.path.abspath(a.work), True
    else:
        work, keep = os.path.join(os.path.dirname(ROOT), "dadsfam-meerkat-work", f"release-work-{os.getpid()}"), False
    if os.path.exists(work) and os.listdir(work):
        raise SystemExit(f"{work} isn't empty; give a new folder")
    if os.path.commonpath([work, out]) in (work, out):
        raise SystemExit("the work folder and OUT have to be apart (the work folder holds the engine, never published)")
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    started = time.monotonic()

    stop = stop_list()
    crx, ubo_version = get_ublock(work, stop, a.ublock_crx)
    get_engine(work, stop, a.engine_archive)
    if not a.no_windows:
        get_python(work)
    third_party(crx, ubo_version, date)

    if subprocess.run(["podman", "image", "exists", IMAGE]).returncode != 0:
        subprocess.run(["podman", "build", "-q", "-t", IMAGE, "-f", os.path.join(ROOT, "packaging", "containers", "build.Containerfile"),
                        os.path.join(ROOT, "packaging", "containers")], check=True)
    subprocess.run(["podman", "run", "--rm", "--cpus=4", "--network=none", "--name", f"meerkat-upd-release-{os.getpid()}",
                    "-e", f"SOURCE_DATE_EPOCH={epoch}", "-v", f"{ROOT}:/src:ro,z", "-v", f"{out}:/out:z",
                    "-v", f"{work}:/work:z", IMAGE, "python3", "-I", "/src/tools/release.py", "/out", "--inside", "/work"],
                   check=True)

    source_tarball(out, epoch)
    import sign_release
    sign_release.main([out, a.key])
    v = version()
    want = {f"dadsfam-meerkat-{v}-1.x86_64.rpm", f"dadsfam-meerkat-{v}-1-x86_64.pkg.tar.zst", f"dadsfam-meerkat-{v}.tar.gz",
            "SHA256SUMS", "SHA256SUMS.sig"} | (set() if a.no_windows else {f"DadsFam-Meerkat-Setup-{v}.exe"})
    have = set(os.listdir(out))
    if have != want:
        raise SystemExit(f"the release folder isn't as it should be: missing {sorted(want - have)}, extra {sorted(have - want)}")
    if keep:
        say(f"what it was made from is in {work}")
    else:
        shutil.rmtree(work)
    say(f"DadsFam Meerkat {v} is ready in {out} ({time.monotonic() - started:.0f} s)")
    for n in sorted(want):
        p = os.path.join(out, n)
        print(f"   {os.path.getsize(p):>12,}  {hashlib.sha256(open(p, 'rb').read()).hexdigest()[:16]}…  {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
