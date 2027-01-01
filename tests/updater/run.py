#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The updater tests with the real packages, inside a throwaway Fedora or Arch container (tests/updater/linux.sh
starts it with the mounts below). Runs as root; the browser and the updater run as "person", as they would at home.

    python3 -I /src/tests/updater/run.py fedora|arch

  /src      this source (read only)          /rel      the 1.0.0 release folder (rpm, pkg.tar.zst)
  /next     a newer release, signed with Meerkat's real key outside the container
  ONLY_GO_BACK=1  only an engine that dies on this computer, and going back to the one that last ran
  ONLY_UPDATE=1  only the way from /rel to /next, with a person's own things in it (Arch, or VIA=package: with the
            package manager, as people do by hand)
  /engines  the real engine archives 159.0.8154.107-1 and .112-1      /probe  real records saved from GitHub
  /out      results.json and the logs

A stand-in for GitHub (standin.py) answers on this container's own 127.0.0.1 with a certificate from a test authority
that only this container trusts. It answers the way GitHub does: every download is a 302 to a signed address on
release-assets.githubusercontent.com, the API counts its 60 questions an hour, and feeds and API answers carry ETags. Meerkat's private key never comes in here: where a test needs a stop list that names
an engine, a throwaway key made here takes the place of Meerkat's public key for that test only."""
import base64
import datetime
import hashlib
import json
import os
import pwd
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

sys.path[:0] = ["/src/tests/updater", "/src/tests/bringover"]
import keep  # noqa: E402

DISTRO = sys.argv[1]
SITE, OUT = "/srv/standin", "/out"
HOME = "/home/person"
DATA, PROFILE = f"{HOME}/.local/share/dadsfam-meerkat", f"{HOME}/.config/dadsfam-meerkat"
LIB = "/usr/lib/dadsfam-meerkat"
UC = "ungoogled-software/ungoogled-chromium-portablelinux"
BUILDS = "raw.githubusercontent.com/ungoogled-software/ungoogled-chromium-binaries/master/config/platforms/linux_portable/64bit"
E107, E112 = "159.0.8154.107-1", "159.0.8154.112-1"
REAL = {E107: ("b1b5653b01817f0bb0ec086789a69f0e3884685009fc37884616930c3c7063da", 167847168),
        E112: ("d80a20197637712e6d93d28803e7dc24fff72e567571284d6c6c5a5f3bceff1c", 167768944)}
FILES = {}                       # extra archives made here: tag -> (path, sha256, size)
results = []
NOW = time.time()


def say(text):
    print(text, flush=True)


def record(name, ok, detail=""):
    results.append({"test": name, "ok": bool(ok), "detail": detail})
    say(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
    with open(f"{OUT}/results.json", "w") as f:
        json.dump(results, f, indent=1)


def sh(cmd, check=True, text=True, **kw):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), text=text, capture_output=True, **kw)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd} failed ({r.returncode}): {str(r.stdout)[-1500:]} {str(r.stderr)[-1500:]}")
    return r


ENV = ["env", "-i", f"HOME={HOME}", "USER=person", "LOGNAME=person", "PATH=/usr/local/bin:/usr/bin:/bin", "LANG=C.UTF-8",
       "XDG_RUNTIME_DIR=/tmp/xdg-person", "DADSFAM_MEERKAT_NO_WATCH=1"]


def person(args, check=False, timeout=900):
    return sh(["runuser", "-u", "person", "--"] + ENV + list(args), check=check, timeout=timeout)


def meerkat(*args, **kw):
    r = person(["python3", "-I", "-B", f"{LIB}/app/run.py", *args], **kw)
    with open(f"{OUT}/commands.txt", "a") as f:
        f.write(f"\n$ run.py {' '.join(args)}  -> exit {r.returncode}\n{r.stdout[-3000:]}{r.stderr[-3000:]}")
    return r


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def jread(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jwrite(path, obj, owner=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f)
    if owner:
        shutil.chown(path, owner, owner)


# ------------------------------------------------------------------------------------------------ what "GitHub" says

def name_of(tag):
    return f"ungoogled-chromium-{tag}-x86_64_linux.tar.xz"


def url_of(tag, name=None):
    return f"https://github.com/{UC}/releases/download/{tag}/{name or name_of(tag)}"


def sha_size(tag):
    return FILES[tag][1:] if tag in FILES else REAL[tag]


def release(tag, age_hours, sha=None, size=None, name=None):
    sha = sha or sha_size(tag)[0]
    size = size or sha_size(tag)[1]
    t = NOW - age_hours * 3600
    a = {"name": name or name_of(tag), "size": size, "created_at": iso(t), "updated_at": iso(t + 8),
         "browser_download_url": url_of(tag, name), "state": "uploaded", "digest": "sha256:" + sha}
    return {"tag_name": tag, "draft": False, "prerelease": False, "published_at": iso(t), "created_at": iso(t), "assets": [a]}


def ini(tag, entries, age_hours):
    when = datetime.datetime.fromtimestamp(NOW - age_hours * 3600, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000")
    text = f"[_metadata]\npublication_time = {when}\ngithub_author = test\n\n"
    for name, (url, sha) in entries.items():
        text += f"[{name}]\nurl = {url}\nmd5 = 0\nsha1 = 0\nsha256 = {sha}\n\n"
    return text


def good_ini(tag, age_hours=40):
    return ini(tag, {name_of(tag): (url_of(tag), sha_size(tag)[0])}, age_hours)


def download_key(tag, name=None):
    """The github.com download address without https://, as the stand-in's tables name it (the stand-in sends it on
    to release-assets.githubusercontent.com by itself, as GitHub does)."""
    return url_of(tag, name)[8:]


def atom(repo, entries):
    """GitHub's feed of a project's releases (github.com/OWNER/REPO/releases.atom) as GitHub writes it: entries are
    (tag, time), newest first."""
    rid = int(hashlib.sha256(repo.encode()).hexdigest()[:8], 16) % 900000000
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/" xml:lang="en-US">',
           f'  <id>tag:github.com,2008:https://github.com/{repo}/releases</id>',
           f'  <link type="text/html" rel="alternate" href="https://github.com/{repo}/releases"/>',
           f'  <link type="application/atom+xml" rel="self" href="https://github.com/{repo}/releases.atom"/>',
           f'  <title>Release notes from {repo.split("/")[1]}</title>', f'  <updated>{entries[0][1] if entries else iso(NOW)}</updated>']
    for tag, when in entries:
        out += ['  <entry>', f'    <id>tag:github.com,2008:Repository/{rid}/{tag}</id>', f'    <updated>{when}</updated>',
                f'    <link rel="alternate" type="text/html" href="https://github.com/{repo}/releases/tag/{tag}"/>',
                f'    <title>{tag}</title>', '    <content type="html">&lt;p&gt;test&lt;/p&gt;</content>',
                '    <author>', '      <name>test</name>', '    </author>', '  </entry>']
    return "\n".join(out + ['</feed>']) + "\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(text, bytes) else "w") as f:
        f.write(text)


def scene(releases, inis, files, tags=None, stop=None, tamper=None, layer=None, dadsfam=True, note=""):
    """What the stand-in answers from now on. files: {tag: (archive, file name)} for the engine downloads. dadsfam:
    whether DadsFam's own repository is on GitHub (until it is public, GitHub answers 404 for its stop list, feed and
    API)."""
    if os.path.exists(SITE):
        shutil.rmtree(SITE)
    releases = sorted(releases, key=lambda r: r["published_at"], reverse=True)
    jwrite(f"{SITE}/api.github.com/repos/{UC}/releases", releases)
    write(f"{SITE}/github.com/{UC}/releases.atom", atom(UC, [(r["tag_name"], r["published_at"]) for r in releases]))
    os.makedirs(f"{SITE}/{BUILDS}")
    for tag, text in inis.items():
        with open(f"{SITE}/{BUILDS}/{tag}.ini", "w") as f:
            f.write(text)
    fmap = {download_key(tag, name): path for tag, (path, name) in files.items()}
    ubo = jread("/probe/ubo-latest.json")
    os.makedirs(f"{SITE}/api.github.com/repos/gorhill/uBlock/releases")
    shutil.copyfile("/probe/ubo-latest.json", f"{SITE}/api.github.com/repos/gorhill/uBlock/releases/latest")
    # the package's uBlock Origin (a plain archive made from the .crx its author signed) is the newest here; its .crx,
    # from the work folder's downloads, is what GitHub would give for that version
    # (Meerkat 1.0.0's package has the .crx itself)
    have = next(m[1] for m in (re.fullmatch(r"uBlock0_([0-9.]+)\.(?:dadsfam\.zip|chromium\.crx)", n)
                               for n in sorted(os.listdir(f"{LIB}/layer/ublock"))) if m)
    write(f"{SITE}/github.com/gorhill/uBlock/releases.atom", atom("gorhill/uBlock", [(have, ubo["published_at"])]))
    crx = f"uBlock0_{have}.chromium.crx"
    if os.path.exists(f"/dl/ubo-{have}/{crx}"):
        fmap[f"github.com/gorhill/uBlock/releases/download/{have}/{crx}"] = f"/dl/ubo-{have}/{crx}"
    write(f"{SITE}/github.com/ungoogled-software/ungoogled-chromium/tags.atom", tags or open("/probe/uc-tags.atom").read())
    if dadsfam:
        s, sig = stop or (open("/src/updates/stoplist.json", "rb").read(), open("/src/updates/stoplist.json.sig", "rb").read())
        d = f"{SITE}/raw.githubusercontent.com/DadsFam/dadsfam-meerkat/main/updates"
        write(f"{d}/stoplist.json", s)
        write(f"{d}/stoplist.json.sig", sig)
        lay = layer or {"tag_name": "v1.0.0", "draft": False, "prerelease": False, "assets": []}
        jwrite(f"{SITE}/api.github.com/repos/DadsFam/dadsfam-meerkat/releases/latest",
               {**lay, "published_at": iso(NOW - 3600), "assets": [{k: v for k, v in a.items() if k != "path"} for a in lay["assets"]]})
        write(f"{SITE}/github.com/DadsFam/dadsfam-meerkat/releases.atom",
              atom("DadsFam/dadsfam-meerkat", [(lay["tag_name"], iso(NOW - 3600))]))
        for a in lay["assets"]:
            fmap[f"github.com/DadsFam/dadsfam-meerkat/releases/download/{lay['tag_name']}/{a['name']}"] = a["path"]
    jwrite(f"{SITE}/files.json", fmap)
    jwrite(f"{SITE}/redirect.json", {})
    jwrite(f"{SITE}/tamper.json", tamper or {})
    say(f"--- {note}")


def engine_scene(engines, note, extra=(), **kw):
    """The real engines (and any made here) as GitHub and the builds list would show them, 40 hours old. kw goes to
    scene(), such as tags= for the source tags feed."""
    rel = [release(t, 40) for t in engines] + [r for r, _ in extra]
    inis = {t: good_ini(t) for t in engines} | {r["tag_name"]: i for r, i in extra}
    files = {t: (FILES[t][0] if t in FILES else f"/engines/{name_of(t)}", name_of(t)) for t in engines}
    files |= {r["tag_name"]: (FILES[r["tag_name"]][0], name_of(r["tag_name"])) for r, _ in extra if r["tag_name"] in FILES}
    scene(rel, inis, files, note=note, **kw)


# ------------------------------------------------------------------------------------------------ helpers

def current():
    link = f"{DATA}/engine"
    return os.path.basename(os.path.realpath(link)) if os.path.islink(link) else None


def state():
    return jread(f"{DATA}/state.json", {})


def set_state(**changes):
    st = state()
    for k, v in changes.items():
        if v is None:
            st.pop(k, None)
        else:
            st[k] = v
    jwrite(f"{DATA}/state.json", st, "person")


def status():
    return jread(f"{DATA}/engine/extensions/meerkat/status.json", {})


def why_text():
    st = state()
    log = open(f"{DATA}/update.log").read()[-5000:] if os.path.exists(f"{DATA}/update.log") else ""
    return "; ".join(sum(st.get("refused", {}).values(), [])) + " | " + str(st.get("update")) + " | " + log


def bad_request(line):
    """A request in the page server's log that shouldn't have got there: not the page itself, its one ordinary outside
    file, or the browser's own DNS over https questions to AdsOff Shield DNS (DadsFam's policy; with every name sent
    to the page's server, those arrive there too)."""
    return not line.startswith(("127.0.0.1/", "dns.dadsfam.co.za/")) and line != "cdn.example-shop.co.za/app.js"


class Browser:
    """The installed starter on a private X screen with a debugging port, opening the parent's Shield test page
    (tests/shield-page), every name sent to that page's server."""

    def __init__(self, port=9222, watch=False):
        self.port, self.version = port, {}
        self.env = [e for e in ENV if not (watch and e.startswith("DADSFAM_MEERKAT_NO_WATCH"))]

    def start(self, page="http://127.0.0.1:8099/"):
        self.x = subprocess.Popen(["runuser", "-u", "person", "--", "Xvfb", ":77", "-screen", "0", "1280x800x24", "-nolisten", "tcp"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)
        self.log = open(f"{OUT}/browser-{int(time.time())}.log", "w")
        self.page_lines = len(open(f"{OUT}/page.log").read().splitlines()) if os.path.exists(f"{OUT}/page.log") else 0
        self.p = subprocess.Popen(["runuser", "-u", "person", "--"] + self.env + ["DISPLAY=:77", "/usr/bin/dadsfam-meerkat",
                                  f"--remote-debugging-port={self.port}", "--password-store=basic",
                                  "--ignore-certificate-errors",      # the page server's throwaway https, tests only
                                  "--host-resolver-rules=MAP * 127.0.0.1:8099, EXCLUDE localhost, EXCLUDE 127.0.0.1", page],
                                  stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/version", timeout=2) as r:
                    self.version = json.load(r)
                return True
            except OSError:
                time.sleep(1)
        return False

    def open(self, url):
        """A new tab with this page (DevTools' /json/new, which takes PUT)."""
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/json/new?{url}", method="PUT")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.load(r)
        except OSError as e:
            return {"error": str(e)}

    def ask(self, match, expression, wait=30):
        r = sh(["python3", "-I", "/src/tests/cdp.py", str(self.port), match, expression], check=False, timeout=wait + 30)
        try:
            return json.loads(r.stdout)                 # cdp.py prints the value as indented JSON
        except ValueError:
            return {"error": (r.stdout + r.stderr)[-400:]}

    def stop(self):
        try:
            os.killpg(self.p.pid, signal.SIGTERM)          # the browser closes properly and writes its files
            self.p.wait(30)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(self.p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.x.terminate()
        self.x.wait(10)
        self.log.close()
        time.sleep(1)


def sign_test(data, key):
    """A signature line made with a throwaway key from this container (never Meerkat's)."""
    with open("/tmp/t.bin", "wb") as f:
        f.write(data)
    sig = sh(["openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", "/tmp/t.bin"], text=False).stdout
    der = sh(["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"], text=False).stdout
    return f"ed25519 {hashlib.sha256(der[-32:]).hexdigest()[:16]} {base64.b64encode(sig).decode()}\n".encode()


def make_wrapped_engine(tag, flags, note):
    """An engine like 159.0.8154.112-1 whose "chrome" adds switches: --disable-extensions-except=<meerkat>,<look> is
    what people would see from an engine that refuses Manifest V2 (uBlock Origin never starts), --disable-extensions
    what they would see from one that drops --load-extension. The real program becomes chrome.real, with DadsFam's
    policy place already in it; the wrapper carries the policy place text after its last line so that the updater's
    path check finds it (only in this test)."""
    top = f"/srv/wrapped/ungoogled-chromium-{tag}-x86_64_linux"
    base = f"/srv/wrapped/ungoogled-chromium-{E112}-x86_64_linux"
    if not os.path.isdir(base):
        os.makedirs("/srv/wrapped", exist_ok=True)
        sh(["tar", "-xJf", f"/engines/{name_of(E112)}", "-C", "/srv/wrapped"], timeout=900)
        sh(["python3", "-I", "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from dadsfam_meerkat import brand; "
            "brand.set_paths(sys.argv[2], 'linux', out=lambda s: None)", f"{LIB}/app", base])
        os.rename(f"{base}/chrome", f"{base}/chrome.real")
    if os.path.exists(top):
        shutil.rmtree(top)
    sh(["cp", "-al", base, top])
    script = (f"#!/bin/bash\n# test engine: {note}\nhere=\"$(dirname \"$(readlink -f \"$0\")\")\"\n"
              f"exec \"$here/chrome.real\" {flags} \"$@\"\n").replace("@EXT@", "$here/extensions")
    with open(f"{top}/chrome", "wb") as f:
        f.write(script.encode() + b"# /etc/dadsfam-meerkat//\0\n")
    os.chmod(f"{top}/chrome", 0o755)
    archive = f"/srv/wrapped/{name_of(tag)}"
    sh(f"cd /srv/wrapped && XZ_OPT='-T4 -0' tar -cJf {archive} {os.path.basename(top)}", timeout=900)
    shutil.rmtree(top)
    h = hashlib.sha256()
    with open(archive, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    FILES[tag] = (archive, h.hexdigest(), os.path.getsize(archive))


# ------------------------------------------------------------------------------------------------ the tests

def setup():
    os.makedirs("/tmp/xdg-person", exist_ok=True)
    shutil.chown("/tmp/xdg-person", "person", "person")
    os.chmod("/tmp/xdg-person", 0o700)
    os.makedirs("/srv/ca", exist_ok=True)
    os.chdir("/srv/ca")
    names = ["api.github.com", "github.com", "raw.githubusercontent.com", "objects.githubusercontent.com",
             "release-assets.githubusercontent.com", "codeload.github.com"]
    sh("openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=meerkat-test-ca "
       "-addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign -keyout ca.key -out ca.pem")
    with open("ext.cnf", "w") as f:
        f.write("subjectAltName=" + ",".join(f"DNS:{n}" for n in names) + "\nextendedKeyUsage=serverAuth\n"
                "basicConstraints=CA:FALSE\nkeyUsage=digitalSignature\n"
                "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n")   # Python 3.13+ checks strictly
    sh("openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=github.com -keyout site.key -out site.csr")
    sh("openssl x509 -req -in site.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 -extfile ext.cnf -out site.pem")
    if DISTRO == "fedora":
        shutil.copyfile("ca.pem", "/etc/pki/ca-trust/source/anchors/meerkat-test-ca.pem")
        sh("update-ca-trust")
    else:
        shutil.copyfile("ca.pem", "/etc/ca-certificates/trust-source/anchors/meerkat-test-ca.pem")
        sh("trust extract-compat")
    scene([], {}, {}, note="nothing yet")
    subprocess.Popen(["python3", "-I", "/src/tests/updater/standin.py", SITE, "/srv/ca/site.pem", "/srv/ca/site.key",
                      f"{OUT}/standin.log"], stdout=subprocess.DEVNULL, stderr=open(f"{OUT}/standin.err", "w"))
    subprocess.Popen(["python3", "-I", "/src/tests/shield-page/serve.py", "8099", f"{OUT}/page.log"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    r = person(["python3", "-I", "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from dadsfam_meerkat import net; "
                "print(len(net.get('https://api.github.com/repos/gorhill/uBlock/releases/latest', 1 << 20)))", f"{LIB}/app"])
    record(f"{DISTRO}: stand-in answers for GitHub over HTTPS (through Meerkat's own network code)", r.returncode == 0,
           f"{r.stdout.strip()} bytes {r.stderr.strip()[-300:]}")
    t_redirects()


def standin_mark():
    try:
        return len(open(f"{OUT}/standin.log").read().splitlines())
    except OSError:
        return 0


def standin_since(mark):
    return open(f"{OUT}/standin.log").read().splitlines()[mark:]


REDIRECTS = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from dadsfam_meerkat import net
out = {}
for name in sys.argv[3:]:
    try:
        out[name] = {"ok": True, "body": net.get(sys.argv[2] + name, 1 << 20).decode("utf-8", "replace")}
    except net.NetError as e:
        out[name] = {"ok": False, "error": str(e)[:160], "status": e.status, "wait": e.wait}
print(json.dumps(out))
"""


def t_redirects():
    """GitHub's 302s, through Meerkat's own network code: followed to GitHub's file host and read from the last
    answer; every other kind of step refused."""
    base = "github.com/DadsFam/dadsfam-meerkat/releases/download/vtest/"
    write(f"{SITE}/{base}hello.txt", "hello from the file host\n")
    hosts = "release-assets.githubusercontent.com"
    jwrite(f"{SITE}/redirect.json", {
        base + "relative": "/DadsFam/dadsfam-meerkat/releases/download/vtest/hello.txt",
        base + "loop": f"https://{base}loop",
        base + "offsite": "https://example.org/hello.txt",
        base + "plain": f"http://{hosts}/hello.txt",
        base + "port": f"https://{hosts}:8443/hello.txt",
        base + "userinfo": f"https://someone:secret@{hosts}/hello.txt",
        base + "nolocation": "",
        base + "unsigned": f"https://{hosts}/github-production-release-asset/1/unsigned"})
    with open("/srv/redirects.py", "w") as f:
        f.write(REDIRECTS)
    mark = standin_mark()
    names = ["hello.txt", "relative", "missing.txt", "loop", "offsite", "plain", "port", "userinfo", "nolocation", "unsigned"]
    r = person(["python3", "-I", "-B", "/srv/redirects.py", f"{LIB}/app", "https://" + base, *names])
    try:
        got = json.loads(r.stdout)
    except ValueError:
        got = {}
    lines = standin_since(mark)
    hops = [line.split(" ")[0] + " " + line.split(" ")[1].split("/")[0] for line in lines[:2]]
    record(f"{DISTRO}: a download is followed through GitHub's 302 to its file host, and read from the last answer",
           got.get("hello.txt", {}).get("body") == "hello from the file host\n" and hops == ["302 github.com", f"200 {hosts}"]
           and got.get("relative", {}).get("ok") is True,
           f"answers on the way: {hops}; a relative Location: {got.get('relative')}")
    want = {"missing.txt": "404", "loop": "too many redirects", "offsite": "not one of GitHub's addresses",
            "plain": "not one of GitHub's addresses", "port": "not one of GitHub's addresses",
            "userinfo": "not one of GitHub's addresses", "nolocation": "without saying where", "unsigned": "403"}
    wrong = {n: got.get(n) for n, w in want.items() if got.get(n, {}).get("ok") is not False or w not in got[n]["error"]}
    calm = [n for n in ("missing.txt", "unsigned") if got.get(n, {}).get("wait")]
    record(f"{DISTRO}: every other redirect is refused (loop, http, another host or port, a user name, no Location), and "
           "the file host's 403 isn't taken for GitHub's rate limit", not wrong and not calm
           and all(x.split(" ")[1].split("/")[0] in ("github.com", hosts) for x in lines),
           f"wrong: {wrong or 'none'}; taken for a rate limit: {calm or 'none'}; " +
           "; ".join(f"{n}: {got.get(n, {}).get('error')}" for n in ("loop", "offsite", "nolocation", "unsigned")))
    jwrite(f"{SITE}/redirect.json", {})


def t_install():
    pkg = [n for n in os.listdir("/rel") if n.endswith(".rpm" if DISTRO == "fedora" else ".pkg.tar.zst")][0]
    t = time.monotonic()
    if DISTRO == "fedora":
        r = sh(["dnf", "install", "-y", "-q", f"/rel/{pkg}"], check=False, timeout=1800)
    else:
        sh(["pacman", "-Sy", "--noconfirm"], check=False, timeout=600)
        r = sh(["pacman", "-U", "--noconfirm", f"/rel/{pkg}"], check=False, timeout=1800)
    took = time.monotonic() - t
    want = ["/usr/bin/dadsfam-meerkat", f"{LIB}/app/run.py", f"{LIB}/release-key.pem", f"{LIB}/VERSION",
            "/usr/libexec/dadsfam-meerkat/install-update", "/etc/dadsfam-meerkat/managed",
            "/usr/share/applications/dadsfam-meerkat.desktop", "/usr/share/polkit-1/actions/za.co.dadsfam.meerkat.policy",
            "/usr/share/icons/hicolor/256x256/apps/dadsfam-meerkat.png"]
    missing = [w for w in want if not os.path.exists(w)]
    verify = sh(["rpm", "-V", "dadsfam-meerkat"] if DISTRO == "fedora" else ["pacman", "-Qkk", "dadsfam-meerkat"], check=False)
    record(f"{DISTRO}: package installs", r.returncode == 0 and not missing,
           f"{pkg} in {took:.0f} s with its dependencies; missing {missing or 'nothing'}; verify exit {verify.returncode} "
           f"{(r.stderr or '')[-300:] if r.returncode else ''}")
    listing = sh(["rpm", "-qlp", f"/rel/{pkg}"] if DISTRO == "fedora" else ["bsdtar", "tf", f"/rel/{pkg}"]).stdout.split()
    engine_files = [n for n in listing if n.endswith("/chrome") or n.endswith(".pak") or n.endswith("libEGL.so")]
    record(f"{DISTRO}: no engine in the package", not engine_files, f"{len(listing)} files, engine files: {engine_files[:3] or 'none'}")


def t_first_run(tag):
    t = time.monotonic()
    r = meerkat("first-run", timeout=1500)
    took = time.monotonic() - t
    cur, st = current(), status()
    ok = r.returncode == 0 and bool(cur) and cur.startswith(tag) and st.get("engine") == tag
    record(f"{DISTRO}: first start gets the checked engine", ok,
           f"{cur} in {took:.0f} s (download from the local stand-in, unpack, layer, start test); exit {r.returncode}; "
           f"status.json: engine {st.get('engine')}, layer {st.get('layer')}, uBlock {st.get('ublock')}, behind_days "
           f"{st.get('behind_days')}, warn {st.get('warn')}, update {st.get('update')}")
    want = {"layer", "engine", "engine_date", "newest", "behind_days", "warn", "checked", "ublock", "update"}
    if tuple(int(n) for n in str(st.get("layer") or "0").split(".")) >= (1, 2):       # an older one, to be updated, doesn't have it yet
        want.add("own_top")
    record(f"{DISTRO}: status.json has every field", want <= set(st), f"missing: {sorted(want - set(st)) or 'none'}")
    if cur:
        info = jread(f"{DATA}/engine/meerkat-engine.json", {})
        pol = open(f"{DATA}/engine/chrome", "rb").read().count(b"/etc/dadsfam-meerkat//\0")
        log = open(f"{DATA}/update.log").read()
        test_line = [line for line in log.splitlines() if "start test" in line][-1:]
        record(f"{DISTRO}: layer on the engine and the start test passed", info.get("level") == "full" and pol == 1 and
               "passed" in "".join(test_line), f"level {info.get('level')}; policy place patched {pol}x; {test_line}")
    return ok


def t_browser(label, before=None, live_status=False):
    b = Browser()
    if not b.start():
        record(f"{DISTRO}: browser starts ({label})", False, "no debugging port within 60 s")
        b.stop()
        return None
    time.sleep(14)
    # the page opened with the browser can come before uBlock Origin has its lists ready (on a first start it builds
    # them from its own files); the Shield is counted on the same page opened again once everything has started
    seen = len(open(f"{OUT}/page.log").read().splitlines())
    early = sorted({a for a in open(f"{OUT}/page.log").read().splitlines()[b.page_lines:seen] if bad_request(a)})
    b.open("http://127.0.0.1:8099/")
    time.sleep(8)
    arrived = open(f"{OUT}/page.log").read().splitlines()[seen:]
    through = sorted({a for a in arrived if bad_request(a)})
    doh = sum(a.startswith("dns.dadsfam.co.za/") for a in arrived)
    ver = b.version.get("Browser", "")
    mid = (jread(f"{DATA}/engine/meerkat-engine.json", {}).get("extensions") or {}).get("meerkat", "?")
    sw = f"chrome-extension://{mid}/background.js"           # Meerkat's own service worker, nothing else
    days = b.ask(sw, "chrome.storage.local.get('days').then(v => v.days || {})")
    total = None
    if isinstance(days, dict) and "error" not in days:
        total = sum(sum(n for n in v.values() if isinstance(n, int)) for v in days.values() if isinstance(v, dict))
    record(f"{DISTRO}: browser starts and the Shield counts ({label})", bool(ver) and bool(total),
           f"{ver}; Shield count {total if total is not None else days}; requests on the test page that reached the "
           f"server: {len(arrived)} ({doh} DNS over https questions to dns.dadsfam.co.za), adverts or trackers among "
           f"them: {through or 'none'}; on the page that opened together with the browser, {len(early)} adverts or "
           f"trackers reached the server (before uBlock Origin was running)")
    if before is not None:
        record(f"{DISTRO}: profile and Shield counts kept through the engine update", total is not None and total >= before,
               f"count before the update {before}, after {total} (the test page adds its own again)")
    if live_status:
        path = f"{DATA}/engine/extensions/meerkat/status.json"
        js = "fetch(chrome.runtime.getURL('status.json'), {cache: 'no-store'}).then(r => r.json())"
        first = b.ask(sw, js)
        st = jread(path, {})
        st["behind_days"], st["warn"] = 99, True
        jwrite(path + ".test", st, "person")
        os.replace(path + ".test", path)            # the way the updater writes it: a new file, renamed over
        second = b.ask(sw, js)
        g = (lambda v: v.get("behind_days") if isinstance(v, dict) else v)
        record(f"{DISTRO}: status.json rewritten while the browser is open is seen at once",
               g(second) == 99 and g(first) != 99, f"behind_days read by the extension: before {g(first)}, after {g(second)}")
        meerkat("status")                           # the real values back
    b.stop()
    return total


def run_a_minute():
    """The browser with its update watcher, open for more than a minute: from then on its engine counts as one that
    works here, and is the one to go back to."""
    b = Browser(watch=True)
    b.start()
    for _ in range(100):
        time.sleep(1)
        if state().get("confirmed") == current():
            break
    b.stop()
    record(f"{DISTRO}: an engine that ran for a minute is the one to go back to", state().get("confirmed") == current(),
           f"in use {current()}, confirmed {state().get('confirmed')}")


def t_go_back():
    """A new engine that passes the start test but dies on this computer, twice in a row."""
    ran, new = state().get("confirmed"), None
    engine_scene(list(REAL), f"{E112} is out too")
    meerkat("check", "--force", timeout=1500)
    new, seen = current(), []
    for _ in range(2):
        b = Browser(watch=True)
        b.start()
        time.sleep(12)
        sh(["pkill", "-KILL", "-f", f"{DATA}/engines?/"], check=False)       # as a crash does: nothing is closed properly
        b.stop()
        time.sleep(25)                             # the watcher waits, looks what happened, and may go back
        seen.append(current())
    log = [line for line in open(f"{DATA}/update.log").read().splitlines() if "straight after" in line]
    record(f"{DISTRO}: a new engine that dies twice straight after starting: the one that last ran is used again",
           new != ran and new.startswith(E112) and seen == [new, ran], f"{ran} -> {new} -> {seen}; {log}; people see {status().get('update')}")
    meerkat("check", "--force", timeout=900)
    record(f"{DISTRO}: and the bad one isn't tried here again", current() == ran, current())
    b = Browser()
    b.start()
    time.sleep(8)
    after = keep.look(b.port, jread(f"{DATA}/engine/meerkat-engine.json", {})["extensions"]["meerkat"])
    b.stop()
    record(f"{DISTRO}: after going back, bookmarks, passwords and settings are all there", after == keep.WANT, after if after != keep.WANT else "")


def t_engine_update():
    before, prefs = current(), os.path.exists(f"{PROFILE}/Default/Preferences")
    meerkat("check", "--force", timeout=1500)
    cur, st, s = current(), state(), status()
    kept = bool(before) and os.path.isdir(f"{DATA}/engines/{before}")
    record(f"{DISTRO}: engine update {E107} -> {E112}", bool(cur) and cur.startswith(E112) and kept and prefs,
           f"now {cur}; the one before kept {kept} (confirmed {st.get('confirmed')}); update says {s.get('update')}")


def t_refusals():
    tag, t2 = "159.0.8154.113-1", "159.0.8154.113-2"
    sha, size = REAL[E107]                          # the .107 file, offered as a newer "113"
    files = {tag: (f"/engines/{name_of(E107)}", name_of(tag)), t2: (f"/engines/{name_of(E107)}", name_of(tag))}
    real = [release(t, 40) for t in REAL]
    real_inis = {t: good_ini(t) for t in REAL}
    other = REAL[E112][0]
    cases = [
        ("tampered file", [release(tag, 30, sha, size)], {tag: ini(tag, {name_of(tag): (url_of(tag), sha)}, 30)},
         {download_key(tag): 50_000_000}, "isn't the file that both records describe"),
        ("wrong checksum", [release(tag, 30, sha, size)], {tag: ini(tag, {name_of(tag): (url_of(tag), "0" * 64)}, 30)},
         None, "another checksum than GitHub"),
        ("file name used again with another checksum (like 159.0.8154.58-2)",
         [release(t2, 26, other, size, name=name_of(tag)), release(tag, 30, sha, size)],
         {tag: ini(tag, {name_of(tag): (url_of(tag), sha)}, 30),
          t2: ini(t2, {name_of(tag): (url_of(t2, name_of(tag)), other)}, 26)}, None, "different checksums"),
        ("file missing from the builds list", [release(tag, 30, sha, size)],
         {tag: ini(tag, {"ungoogled-chromium-something-else.tar.xz": (url_of(tag), sha)}, 30)}, None, "doesn't have its file"),
        ("file less than 24 hours old (fake clock: its times are set 3 hours back)", [release(tag, 3, sha, size)],
         {tag: ini(tag, {name_of(tag): (url_of(tag), sha)}, 3)}, None, "less than 24 hours"),
    ]
    for label, rels, inis, tamper, words in cases:
        before = current()
        scene(rels + real, inis | real_inis, files, tamper=tamper, note=label)
        meerkat("check", "--force", timeout=1500)
        why = why_text()
        record(f"{DISTRO}: refused: {label}", current() == before and words in why,
               f"engine still {current()}; reason given: {words in why}; update says {state().get('update')}")
        set_state(failed=None)


def t_selftest_fails():
    tag = "159.0.8154.113-1"
    sha, size = REAL[E107]
    engine_scene(list(REAL), "an engine whose program isn't the version it claims (the .107 file as 113)",
                 extra=[(release(tag, 30, sha, size), ini(tag, {name_of(tag): (url_of(tag), sha)}, 30))])
    FILES.pop(tag, None)
    rel = jread(f"{SITE}/files.json")
    rel[download_key(tag)] = f"/engines/{name_of(E107)}"
    jwrite(f"{SITE}/files.json", rel)
    before = current()
    meerkat("check", "--force", timeout=1500)
    st, s = state(), status()
    left = [n for n in os.listdir(f"{DATA}/engines") if n.endswith(".new")]
    said = (s.get("update") or {}).get("message", "")
    record(f"{DISTRO}: an engine that fails the start test is not used", current() == before and
           st.get("failed", {}).get(tag, {}).get("tries") == 1 and not left and (s.get("update") or {}).get("state") == "held"
           and "start test" in said and "Shield" not in said,
           f"engine still {current()}; failed {st.get('failed', {}).get(tag)}; half-made folders {left or 'none'}; "
           f"update says {s.get('update')}")
    set_state(failed=None)


def t_held(tag, flags, label, words):
    """The coordinator's case: a newer engine on which DadsFam's layer doesn't work. It must be refused by the start
    test, the old engine kept, status "held" in plain words, and the 14-day warning must still follow."""
    t = time.monotonic()
    make_wrapped_engine(tag, flags, label)
    made = time.monotonic() - t
    atom = open("/probe/uc-tags.atom").read()
    newer = (f"<entry><id>tag:github.com,2008:Repository/1/{tag}</id><updated>{iso(NOW - 20 * 86400)}</updated>"
             f"<link rel=\"alternate\" type=\"text/html\" href=\"https://github.com/ungoogled-software/ungoogled-chromium/releases/tag/{tag}\"/>"
             f"<title>{tag}</title></entry>")
    engine_scene(list(REAL), f"{tag}: {label} (made in {made:.0f} s); its source tag is 20 days old",
                 extra=[(release(tag, 30), good_ini(tag, 30))], tags=atom.replace("<entry>", newer + "<entry>", 1))
    before = current()
    meerkat("check", "--force", timeout=1500)
    s, st = status(), state()
    log = open(f"{DATA}/update.log").read()
    tests = [line.split("] ", 1)[-1] for line in log.splitlines() if "start test" in line][-2:]
    record(f"{DISTRO}: held back: {label}", current() == before and (s.get("update") or {}).get("state") == "held" and
           any(words in line for line in tests) and "Shield" in (s.get("update") or {}).get("message", ""),
           f"engine still {current()}; start test said {tests}; people see: {s.get('update')}")
    meerkat("check", "--force", timeout=600)
    s = status()
    record(f"{DISTRO}: still held on the next look, and the 14-day warning follows ({label})",
           current() == before and (s.get("update") or {}).get("state") == "held" and s.get("warn") is True,
           f"behind_days {s.get('behind_days')}, warn {s.get('warn')}, newest {s.get('newest')}; failed "
           f"{state().get('failed', {}).get(tag)}")
    set_state(failed=None)


def top_now():
    """(the layer's level, is DadsFam's main menu there, what the browser's own pages are told)"""
    return (jread(f"{DATA}/engine/meerkat-engine.json", {}).get("level"), os.path.isdir(f"{DATA}/engine/extensions/menu"),
            status().get("own_top"))


def bar_in_use():
    """Is the engine's toolbar page, which DadsFam's top bar is, in the browser that people start?"""
    b = Browser()
    b.start()
    time.sleep(8)
    answer = b.ask("/background.js", "1")
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/version", timeout=5) as r:
            where = json.load(r)["webSocketDebuggerUrl"]
        there = sh(["python3", "-I", "-c", "import json, sys; sys.path.insert(0, '/src/tests'); import cdp; s, rest = cdp.connect(sys.argv[1]); "
                    "cdp.send(s, json.dumps({'id': 1, 'method': 'Target.getTargets', 'params': {'filter': [{}]}})); "
                    "print('webui-toolbar' in cdp.Reader(s, rest).message())", where]).stdout.strip() == "True"
    finally:
        b.stop()
    return there if answer == 1 else f"Meerkat's own extension doesn't answer: {answer}"


def forget_stop_list():
    """The numbers of the test's own stop lists are higher than the real one's, which would be refused after them."""
    set_state(stop_serial=None, stopped=None)
    for n in ("stoplist.json", "stoplist.json.sig"):
        if os.path.exists(f"{DATA}/{n}"):
            os.unlink(f"{DATA}/{n}")


def t_top_stopped():
    """DadsFam's stop list can give an engine its own top bar back, without holding the engine itself back."""
    before = top_now(), bar_in_use()
    sh("openssl genpkey -algorithm ed25519 -out /srv/test-key.pem")
    shutil.copyfile(f"{LIB}/release-key.pem", "/srv/real-release-key.pem")
    sh(f"openssl pkey -in /srv/test-key.pem -pubout -out {LIB}/release-key.pem")
    data = json.dumps({"product": "dadsfam-meerkat", "serial": 4, "issued": iso(NOW), "engine": [], "ublock": [], "layer": [],
                       "top": ["159"], "note": "test"}).encode()
    engine_scene(list(REAL), "DadsFam's stop list says that engines 159 keep their own top bar", stop=(data, sign_test(data, "/srv/test-key.pem")))
    was = current()
    meerkat("check", "--force", timeout=900)
    after = top_now(), bar_in_use()
    record(f"{DISTRO}: the stop list gives an engine its own top bar back", before == (("full", True, True), True) and
           after == (("bar", False, False), False) and current().startswith(E112),
           f"before {before}, after {after}; engine {was} -> {current()}; people see: {status().get('update')}")
    shutil.copyfile("/srv/real-release-key.pem", f"{LIB}/release-key.pem")
    forget_stop_list()


def t_drops_the_bar(tag):
    """A newer engine without the toolbar page that DadsFam's top bar is: it is used at once, with its own bar."""
    forget_stop_list()
    make_wrapped_engine(tag, "--disable-features=WebUIToolbar", "an engine without the toolbar page")
    engine_scene(list(REAL), f"{tag} has no toolbar page for DadsFam's top bar", extra=[(release(tag, 30), good_ini(tag, 30))])
    before, t = current(), time.monotonic()
    meerkat("check", "--force", timeout=1500)
    took = time.monotonic() - t
    tests = [line.split("] ", 1)[-1] for line in open(f"{DATA}/update.log").read().splitlines() if "start test" in line][-2:]
    record(f"{DISTRO}: an engine that drops the toolbar page is used at once, with its own top bar", current().startswith(tag) and
           top_now() == ("bar", False, False) and "top bar" in tests[0] and (status().get("update") or {}).get("state") in ("idle", "ready"),
           f"{before} -> {current()} in {took:.0f} s, {top_now()}; start tests: {tests}; people see: {status().get('update')}")
    record(f"{DISTRO}: and the browser opens on it, with everything else working", bar_in_use() is False)
    t_browser("an engine without the toolbar page")


def t_behind():
    atom = open("/probe/uc-tags.atom").read()
    newer = (f"<entry><id>tag:github.com,2008:Repository/1/160.0.8200.1-1</id><updated>{iso(NOW - 20 * 86400)}</updated>"
             f"<link rel=\"alternate\" type=\"text/html\" href=\"https://github.com/ungoogled-software/ungoogled-chromium/releases/tag/160.0.8200.1-1\"/>"
             f"<title>160.0.8200.1-1</title></entry>")
    engine_scene(list(REAL), "a source tag 20 days old that has no build yet", tags=atom.replace("<entry>", newer + "<entry>", 1))
    meerkat("check", "--force", timeout=600)
    s = status()
    record(f"{DISTRO}: warning when more than 14 days behind", s.get("behind_days") == 20 and s.get("warn") is True,
           f"newest {s.get('newest')}, behind_days {s.get('behind_days')}, warn {s.get('warn')}")
    engine_scene(list(REAL), "the real source tags again")
    meerkat("check", "--force", timeout=600)
    s = status()
    record(f"{DISTRO}: no warning when up to date", s.get("behind_days") == 0 and s.get("warn") is False,
           f"newest {s.get('newest')}, behind_days {s.get('behind_days')}, warn {s.get('warn')}, update {s.get('update')}")


def api_lines(lines):
    return [line for line in lines if " api.github.com/" in line]


def t_github_limits():
    """GitHub allows 60 API questions an hour per internet address. The regular look asks none when nothing is new,
    asks again with ETags, and when GitHub says to wait (403 with no questions left, or its secondary limit, 429 or
    403), stops asking until the time GitHub gives, even when a look is forced; the look after that goes ahead."""
    engine_scene(list(REAL), "nothing new: the regular look reads GitHub's feeds, not its API")
    jwrite(f"{SITE}/limits.json", {"remaining": 60, "reset": int(time.time()) + 3600})
    set_state(wait_until=None)
    mark = standin_mark()
    meerkat("check", "--force", timeout=600)
    lines = standin_since(mark)
    u = status().get("update") or {}
    record(f"{DISTRO}: a look when nothing is new asks GitHub's API nothing", not api_lines(lines) and u.get("state") == "idle",
           f"{len(lines)} requests, {len(api_lines(lines))} to the API: " + ", ".join(line.split(" ")[1][:70] for line in lines)
           + f"; people see: {u}")
    mark = standin_mark()
    meerkat("check", "--force", timeout=600)
    lines = standin_since(mark)
    n304 = sum(line.startswith("304 ") for line in lines)
    record(f"{DISTRO}: the next look asks \"has it changed?\" (ETag) and GitHub answers 304", n304 >= 4 and not api_lines(lines),
           f"{n304} of {len(lines)} answers were 304 Not Modified")

    tag = "159.0.8154.113-1"                         # a newer engine in the feed: now the API has to be asked
    sha, size = REAL[E107]
    extra = [(release(tag, 30, sha, size), ini(tag, {name_of(tag): (url_of(tag), sha)}, 30))]
    engine_scene(list(REAL), "a newer engine is out, but the house has used up GitHub's 60 questions this hour", extra=extra)
    reset = int(time.time()) + 1800
    jwrite(f"{SITE}/limits.json", {"remaining": 0, "reset": reset})
    before = current()
    mark = standin_mark()
    meerkat("check", "--force", timeout=600)
    lines, st, u = standin_since(mark), state(), status().get("update") or {}
    api = api_lines(lines)
    after = lines[lines.index(api[0]) + 1:] if api else []
    checked = status().get("checked")
    record(f"{DISTRO}: GitHub's 403 \"rate limit exceeded\": the updater stops asking and waits for GitHub's reset time",
           current() == before and len(api) == 1 and api[0].startswith("403 ") and not after and bool(checked)
           and abs(st.get("wait_until", 0) - reset) <= 2 and u.get("state") == "later" and "GitHub asked" in u.get("message", ""),
           f"API questions {len(api)} ({api[0][:70] if api else ''}), questions after it {len(after)}; waits "
           f"{st.get('wait_until', 0) - time.time():.0f} s (reset in {reset - time.time():.0f} s); last look still shown "
           f"({checked}); people see: {u}")
    mark = standin_mark()
    r = meerkat("check", "--force", timeout=600)
    lines = standin_since(mark)
    record(f"{DISTRO}: a forced look before that time asks GitHub nothing at all", r.returncode == 0 and not lines,
           f"{len(lines)} requests; exit {r.returncode}")
    for label, second, want in (("429 with Retry-After: 90", {"status": 429, "retry_after": 90}, 90),
                                ("403 \"secondary rate limit\" without a time", {"status": 403}, 3600)):
        jwrite(f"{SITE}/limits.json", {"secondary": second})
        set_state(wait_until=None)
        mark = standin_mark()
        meerkat("check", "--force", timeout=600)
        lines, st = standin_since(mark), state()
        api = api_lines(lines)
        waits = st.get("wait_until", 0) - time.time()
        record(f"{DISTRO}: GitHub's secondary limit, {label}: waits that long", len(api) == 1 and want - 10 <= waits <= want
               and current() == before, f"API questions {len(api)}; waits {waits:.0f} s; people see: {status().get('update')}")
    engine_scene(list(REAL), "GitHub's limit is over")
    jwrite(f"{SITE}/limits.json", {"remaining": 60, "reset": int(time.time()) + 3600})
    set_state(wait_until=int(time.time()) - 5)
    mark = standin_mark()
    meerkat("check", timeout=600)                    # the watcher's ordinary look: the last full look was minutes ago
    lines, st, u = standin_since(mark), state(), status().get("update") or {}
    record(f"{DISTRO}: once the time has passed, the watcher's next look goes ahead (not a day later)", len(lines) >= 4
           and "wait_until" not in st and "look_after_wait" not in st and u.get("state") == "idle",
           f"{len(lines)} requests; people see: {u}")


FRESH = "/tmp/fresh"


def fresh(*args, timeout=900):
    """run.py as person with a data folder of its own: a first start on a new computer."""
    r = person(["env", f"XDG_DATA_HOME={FRESH}", "python3", "-I", "-B", f"{LIB}/app/run.py", *args], timeout=timeout)
    with open(f"{OUT}/commands.txt", "a") as f:
        f.write(f"\n$ (new computer) run.py {' '.join(args)}  -> exit {r.returncode}\n{r.stdout[-3000:]}{r.stderr[-3000:]}")
    lines = [json.loads(x) for x in r.stdout.splitlines() if x.startswith("{")]
    return r, next((x["problem"] for x in lines if "problem" in x), None), any(x.get("done") for x in lines)


def t_first_start_github():
    """A first start (a new computer, --pipe: the words the window shows) when GitHub's limit is reached, and when
    DadsFam's repository isn't public yet (404 for its stop list, feed and API: the package's signed list is used)."""
    shutil.rmtree(FRESH, ignore_errors=True)
    os.makedirs(FRESH)
    shutil.chown(FRESH, "person", "person")
    engine_scene(list(REAL), "a first start while the house has used up GitHub's questions")
    reset = int(time.time()) + 1500
    jwrite(f"{SITE}/limits.json", {"remaining": 0, "reset": reset})
    r, problem, done = fresh("first-run", "--pipe")
    hm = time.strftime("%H:%M", time.localtime(reset))
    record(f"{DISTRO}: first start at GitHub's limit says so, with the time", not done and problem is not None and
           "asked DadsFam Meerkat to wait" in problem and hm in problem, f"the window says: {problem!r}; exit {r.returncode}")
    mark = standin_mark()
    r, problem, done = fresh("first-run", "--pipe")
    record(f"{DISTRO}: trying again before that time doesn't ask GitHub", not standin_since(mark) and problem and hm in problem,
           f"{len(standin_since(mark))} requests; the window says: {problem!r}")

    engine_scene(list(REAL), "DadsFam's repository isn't public yet: 404 for its stop list, its feed and its API", dadsfam=False)
    jwrite(f"{SITE}/limits.json", {"remaining": 60, "reset": int(time.time()) + 3600})
    st = jread(f"{FRESH}/dadsfam-meerkat/state.json", {})
    st.pop("wait_until", None)
    jwrite(f"{FRESH}/dadsfam-meerkat/state.json", st, "person")
    for n in ("stoplist.json", "stoplist.json.sig"):    # the copy kept from GitHub by the tries above: only the package's
        if os.path.exists(f"{FRESH}/dadsfam-meerkat/{n}"):
            os.unlink(f"{FRESH}/dadsfam-meerkat/{n}")
    mark = standin_mark()
    t = time.monotonic()
    r, problem, done = fresh("first-run", "--pipe", timeout=1500)
    took = time.monotonic() - t
    log = open(f"{FRESH}/dadsfam-meerkat/update.log").read() if os.path.exists(f"{FRESH}/dadsfam-meerkat/update.log") else ""
    used = [line.split("] ", 1)[-1] for line in log.splitlines() if "signed copy" in line]
    engine = os.path.basename(os.path.realpath(f"{FRESH}/dadsfam-meerkat/engine"))
    record(f"{DISTRO}: first start before DadsFam's repository is public uses the package's signed stop list",
           done and engine.startswith(E112) and any(f"{LIB}/stoplist.json" in u for u in used),
           f"engine {engine} in {took:.0f} s; {used[-1:] or problem}; "
           f"404s: {[line.split(' ')[1][:60] for line in standin_since(mark) if line.startswith('404 ')]}")
    mark = standin_mark()
    r, _, _ = fresh("check", "--force", timeout=600)
    lines = standin_since(mark)
    u = (jread(f"{FRESH}/dadsfam-meerkat/status.json", {}) or {}).get("update") or {}
    dadsfam_api = [line for line in api_lines(lines) if "/DadsFam/" in line]
    record(f"{DISTRO}: GitHub's 404 for DadsFam's releases means \"no updates yet\", calmly",
           r.returncode == 0 and u.get("state") == "idle" and u.get("message") == "Up to date." and not dadsfam_api,
           f"people see: {u}; requests: {len(lines)} ({len(api_lines(lines))} to the API); "
           f"404s: {[line.split(' ')[1][:60] for line in lines if line.startswith('404 ')]}")
    shutil.rmtree(FRESH, ignore_errors=True)


def next_version():
    """The version of the newer release, from its rpm's name."""
    return next(re.fullmatch(r"dadsfam-meerkat-([0-9.]+)-1\.x86_64\.rpm", n)[1] for n in sorted(os.listdir("/next")) if n.endswith(".rpm"))


def t_layer_update():
    new = next_version()
    names = sorted(n for n in os.listdir("/next") if os.path.isfile(f"/next/{n}"))
    rpm = [n for n in names if n.endswith(".rpm")][0]
    assets = [{"name": n, "size": os.path.getsize(f"/next/{n}"), "path": f"/next/{n}",
               "browser_download_url": f"https://github.com/DadsFam/dadsfam-meerkat/releases/download/v{new}/{n}"} for n in names]
    engine_scene(list(REAL), f"DadsFam Meerkat {new} is out (a test release signed with Meerkat's real key)",
                 layer={"tag_name": f"v{new}", "draft": False, "prerelease": False, "assets": assets})
    with open("/usr/local/bin/pkexec", "w") as f:      # no desktop password window here: sudo stands in, for the helper only
        f.write("#!/bin/sh\nexec sudo -n \"$@\"\n")
    os.chmod("/usr/local/bin/pkexec", 0o755)
    with open("/etc/sudoers.d/meerkat-test", "w") as f:
        f.write("person ALL=(root) NOPASSWD: /usr/libexec/dadsfam-meerkat/install-update\n")
    os.chmod("/etc/sudoers.d/meerkat-test", 0o440)
    meerkat("check", "--force", timeout=600)
    st = state()
    got = (st.get("layer_update") or {}).get("version") == new and os.path.exists(f"{DATA}/updates/{new}/{rpm}")
    said = status().get("update") or {}
    record(f"{DISTRO}: layer update found, downloaded and its signature checked", got and said.get("state") == "offer",
           f"{st.get('layer_update')}; update says {said}")
    # Fedora: dnf is hidden, so the helper's own fallback installs it (rpm, which from version 6 refuses a package
    # without an RPM signature unless it is told that the helper checked DadsFam's signature itself)
    hidden = []
    if DISTRO == "fedora":
        for d in ("/usr/bin/dnf", "/usr/bin/dnf5"):
            if os.path.lexists(d):
                os.rename(d, d + ".hidden")
                hidden.append(d)
    try:
        r = meerkat("install-update", timeout=900)
    finally:
        for d in hidden:
            os.rename(d + ".hidden", d)
    ver = open(f"{LIB}/VERSION").read().strip()
    record(f"{DISTRO}: layer update installed through the helper" + (" (rpm, dnf hidden)" if hidden else ""),
           r.returncode == 0 and ver == new, f"{r.stdout.strip()} {r.stderr.strip()[-200:]}; installed {ver}")
    t = time.monotonic()
    meerkat("first-run", timeout=900)              # what the starter does when the layer changed
    lv = open(f"{DATA}/engine/.layer-version").read().strip() if current() else None
    record(f"{DISTRO}: the engine gets the new layer", lv == new,
           f"engine {current()}, layer {lv}, in {time.monotonic() - t:.0f} s (hard-linked copy, layer, start test)")


def t_package_update():
    """The newer package put on by hand, the way a person does with a downloaded file."""
    new, end = next_version(), ".rpm" if DISTRO == "fedora" else ".pkg.tar.zst"
    pkg = next(n for n in os.listdir("/next") if n.endswith(end))
    r = sh(["dnf", "install", "-y", "-q", f"/next/{pkg}"] if DISTRO == "fedora" else ["pacman", "-U", "--noconfirm", f"/next/{pkg}"],
           check=False, timeout=900)
    ver = open(f"{LIB}/VERSION").read().strip()
    meerkat("first-run", timeout=900)              # what the starter does when the layer changed
    lv = open(f"{DATA}/engine/.layer-version").read().strip() if current() else None
    record(f"{DISTRO}: the newer package goes on over the older one, and the engine gets its layer", r.returncode == 0 and ver == new and lv == new,
           f"{pkg}: exit {r.returncode} {r.stderr.strip()[-300:] if r.returncode else ''}; installed {ver}; layer {lv}")


def t_kept(update):
    """A person's own things before and after an update."""
    old, mid = open(f"{LIB}/VERSION").read().strip(), jread(f"{DATA}/engine/meerkat-engine.json", {})["extensions"]["meerkat"]
    b = Browser()
    b.start()
    time.sleep(8)
    before = keep.plant(b.port, mid)
    b.stop()
    disk = keep.on_disk(PROFILE)
    record(f"{DISTRO}: a person's own things are in {old}", before == keep.WANT, before if before != keep.WANT else "")
    update()
    b = Browser()
    b.start()
    time.sleep(8)
    after, answer = keep.look(b.port, mid), keep.helper(b.port, mid)
    sh(["env", "DISPLAY=:77", "import", "-window", "root", f"{OUT}/after-update.png"], check=False)
    b.stop()
    lost = keep.lost_on_disk(disk, keep.on_disk(PROFILE))
    ver = open(f"{LIB}/VERSION").read().strip()
    record(f"{DISTRO}: {old} -> {ver} keeps bookmarks, passwords, history and settings", ver != old and after == keep.WANT
           and not lost, lost or (after if after != keep.WANT else "the password's lock and every visit unchanged too"))
    record(f"{DISTRO}: after the update the page can ask Meerkat's helper", isinstance(answer, dict) and answer.get("allowed") is True
           and "wasn't found" in str(answer.get("says")), answer)


def t_stop_list():
    sh("openssl genpkey -algorithm ed25519 -out /srv/test-key.pem")
    shutil.copyfile(f"{LIB}/release-key.pem", "/srv/real-release-key.pem")
    sh(f"openssl pkey -in /srv/test-key.pem -pubout -out {LIB}/release-key.pem")
    tag = "159.0.8154.113-1"
    sha, size = REAL[E107]
    data = json.dumps({"product": "dadsfam-meerkat", "serial": 5, "issued": iso(NOW), "engine": [tag], "ublock": [],
                       "layer": [], "note": "test"}).encode()
    rels = [release(tag, 30, sha, size)] + [release(t, 40) for t in REAL]
    inis = {tag: ini(tag, {name_of(tag): (url_of(tag), sha)}, 30)} | {t: good_ini(t) for t in REAL}
    files = {tag: (f"/engines/{name_of(E107)}", name_of(tag))}
    for label, sig, words, want in (("version on the stop list", sign_test(data, "/srv/test-key.pem"), "stop list says no", "held"),
                                    ("stop list with a bad signature", sign_test(data + b" ", "/srv/test-key.pem"),
                                     "stop list couldn't be checked", "problem")):
        set_state(failed=None)
        scene(rels, inis, files, stop=(data, sig), note=label)
        before = current()
        meerkat("check", "--force", timeout=900)
        why, s = why_text(), status()
        record(f"{DISTRO}: refused: {label}", current() == before and words in why and (s.get("update") or {}).get("state") == want,
               f"engine still {current()}; people see: {s.get('update')}")
    shutil.copyfile("/srv/real-release-key.pem", f"{LIB}/release-key.pem")


def keep_logs():
    for name in ("update.log", "state.json"):
        if os.path.exists(f"{DATA}/{name}"):
            shutil.copyfile(f"{DATA}/{name}", f"{OUT}/person-{name}")


def t_uninstall():
    keep_logs()
    # what else the remover has to find: person's cache; xdg1's data, kept elsewhere (XDG_DATA_HOME) with the link the
    # updater leaves in the usual place; and zed, who stops the remover's work for them, which may hold it up for a
    # minute at most
    sh("id xdg1 >/dev/null 2>&1 || useradd -m xdg1; id zed >/dev/null 2>&1 || useradd -m zed", check=False)
    xdg1 = pwd.getpwnam("xdg1").pw_dir                # the test container's own new account
    sh(["runuser", "-u", "person", "--", "sh", "-c", "mkdir -p ~/.cache/dadsfam-meerkat/Cache && echo x > ~/.cache/dadsfam-meerkat/Cache/f"])
    sh(["runuser", "-u", "xdg1", "--", "env", f"HOME={xdg1}", f"XDG_DATA_HOME={xdg1}/elsewhere", "python3", "-I", "-c",
        f"import sys, os; sys.path.insert(0, '{LIB}/app'); from dadsfam_meerkat import util; p = util.Places(); "
        "os.makedirs(p.engines + '/e1', exist_ok=True); open(p.engines + '/e1/chrome', 'w').write('x'); p.mark_data_place()"])
    sh(["runuser", "-u", "zed", "--", "sh", "-c", "mkdir -p ~/.local/share/dadsfam-meerkat/engines/e1"])
    stopper = subprocess.Popen(["sh", "-c", "while :; do pkill -STOP -u zed -f '[r]emove-user-data'; sleep 0.1; done"])
    t = time.monotonic()
    r = sh(["dnf", "remove", "-y", "-q", "dadsfam-meerkat"] if DISTRO == "fedora" else ["pacman", "-R", "--noconfirm", "dadsfam-meerkat"],
           check=False, timeout=600)
    took = time.monotonic() - t
    stopper.kill()
    stopper.wait()
    sh("pkill -CONT -u zed", check=False)
    gone = {"person's cache": not os.path.exists("/home/person/.cache/dadsfam-meerkat"),
            "xdg1's data elsewhere": not os.path.exists(f"{xdg1}/elsewhere/dadsfam-meerkat"),
            "xdg1's link": not os.path.lexists(f"{xdg1}/.local/share/dadsfam-meerkat")}
    record(f"{DISTRO}: uninstall also removes the cache and data kept elsewhere, and a person who stops it holds it up a "
           "minute at most", all(gone.values()) and took < 150, f"{gone}; the package manager took {took:.0f} s")
    places = (LIB, "/etc/dadsfam-meerkat", "/usr/bin/dadsfam-meerkat", "/usr/libexec/dadsfam-meerkat", DATA,
              "/usr/share/applications/dadsfam-meerkat.desktop")
    left = [p for p in places if os.path.lexists(p)]
    if os.path.isdir(LIB):                          # what exactly, so a leftover is easy to trace
        left += [os.path.relpath(os.path.join(d, n), LIB) for d, _, files in os.walk(LIB) for n in files][:8]
    kept = os.path.exists(f"{PROFILE}/Default/Preferences")
    record(f"{DISTRO}: uninstall removes our files, engines and policies and keeps the profile",
           r.returncode == 0 and not left and kept, f"left behind: {left or 'nothing'}; profile kept: {kept}")


def main():
    os.makedirs(OUT, exist_ok=True)
    t_install()
    if os.environ.get("OVERLAY_APP") == "1":       # while working on the updater only; a real run uses the package as is
        shutil.rmtree(f"{LIB}/app")
        shutil.copytree("/src/app", f"{LIB}/app", ignore=shutil.ignore_patterns("__pycache__"))
        say("--- NOTE: the updater from the source folder is used in place of the package's (OVERLAY_APP=1)")
    setup()
    if os.environ.get("ONLY_UPDATE") == "1":
        engine_scene(list(REAL), "both engines are out")
        if t_first_run(E112):
            t_browser("engine .112")
            t_kept(t_layer_update if DISTRO == "fedora" and os.environ.get("VIA") != "package" else t_package_update)
            t_browser("engine .112, after the update")
    elif os.environ.get("ONLY_GO_BACK") == "1":
        engine_scene([E107], f"only {E107} is out")
        if t_first_run(E107):
            b = Browser()
            b.start()
            time.sleep(8)
            keep.plant(b.port, jread(f"{DATA}/engine/meerkat-engine.json", {})["extensions"]["meerkat"])
            b.stop()
            run_a_minute()
            t_go_back()
    elif DISTRO == "fedora":
        engine_scene([E107], f"only {E107} is out")
        if t_first_run(E107):
            counts = t_browser("engine .107", live_status=True)
            run_a_minute()
            engine_scene(list(REAL), f"{E112} is out too")
            t_engine_update()
            t_browser("engine .112", before=counts)
            t_refusals()
            t_selftest_fails()
            t_held("159.0.8154.112-2", "--disable-extensions-except=@EXT@/meerkat,@EXT@/look",
                   "an engine that refuses Manifest V2 (uBlock Origin can't start)", "uBlock")
            t_held("159.0.8154.112-3", "--disable-extensions", "an engine that drops --load-extension", "")
            t_behind()
            t_github_limits()
            t_first_start_github()
            if os.path.isdir("/next"):
                t_layer_update()
            t_top_stopped()
            t_stop_list()
            t_drops_the_bar("159.0.8154.112-4")
    else:
        engine_scene(list(REAL), "both engines are out")
        if t_first_run(E112):
            t_browser("engine .112")
    t_uninstall()
    passed = sum(r["ok"] for r in results)
    say(f"{passed} passed, {len(results) - passed} failed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
