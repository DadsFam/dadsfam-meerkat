#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The Windows installer, starter, first download, updater, policies and uninstaller under Wine, in a throwaway
container (tests/wine/wine.sh starts it). Runs as root; Wine runs as "person".

  /src      this source          /rel   the release folder (DadsFam-Meerkat-Setup-1.0.0.exe)
  /next     a newer release with its Setup exe, signed with Meerkat's real key outside the container
  /engine   ungoogled-chromium's real Windows build (159.0.8154.58-1.1)      /probe  real records saved from GitHub
  /out      results.json, pictures and logs

Wine has no room for the engine's sandbox, so the engine runs with --no-sandbox here, and only here: the starter passes
it on when it is given, and the start test reads DADSFAM_MEERKAT_TEST_EXTRA only when it finds itself under Wine.

The person's local app data folder has letters from three scripts in its name (Czech, Cyrillic, Chinese), as a Windows
user folder can: everything installs and runs inside it.

What Wine can't show: Wine tells programs that every PC is in a company domain (shcore IsOS(OS_DOMAINMEMBER) is
always TRUE), so the engine never applies the rules of a home PC here: it would ignore the "sensitive" policies, and
reset settings in the profile that lack a valid signature. The tests check instead that DadsFam sets none of those
policies on Windows, and that the settings of a new profile were written and signed by the engine itself."""
import base64
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import socket
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, "/src/app")
from dadsfam_meerkat import winpolicy  # noqa: E402
sys.path[:0] = ["/src/tests", "/src/tests/updater", "/src/tests/bringover"]
import keep  # noqa: E402

SITE, OUT = "/srv/standin", "/out"
HOME = "/home/person"
C = f"{HOME}/.wine/drive_c"
FOLDER = "Šárka Иван 文字"                       # a user folder name of the kind that tripped the starter (WIN-4)
LOCAL = f"{C}/users/person/AppData/Local/{FOLDER}"
WLOCAL = f"C:\\users\\person\\AppData\\Local\\{FOLDER}"
PROG = f"{LOCAL}/Programs/DadsFam Meerkat"
DATA = f"{LOCAL}/DadsFam Meerkat"
WPROG = f"{WLOCAL}\\Programs\\DadsFam Meerkat"
SID = "S-1-5-21-0-0-0-1000"                         # Wine's account
UC = "ungoogled-software/ungoogled-chromium-windows"
BUILDS = "raw.githubusercontent.com/ungoogled-software/ungoogled-chromium-binaries/master/config/platforms/windows/64bit"
TAG = "159.0.8154.58-1.1"
ZIP = f"ungoogled-chromium_{TAG}_windows_x64.zip"
results = []
ENV = ["env", "-i", f"HOME={HOME}", "USER=person", "PATH=/usr/bin:/bin", "LANG=C.UTF-8", "DISPLAY=:91",
       f"WINEPREFIX={HOME}/.wine", "WINEDEBUG=-all", "WINEDLLOVERRIDES=mscoree,mshtml=", "XDG_RUNTIME_DIR=/tmp/xdg-person",
       "DADSFAM_MEERKAT_TEST_EXTRA=--no-sandbox", "DADSFAM_MEERKAT_NO_WATCH=1"]


def say(text):
    print(text, flush=True)


def record(name, ok, detail=""):
    results.append({"test": name, "ok": bool(ok), "detail": detail})
    say(f"{'PASS' if ok else 'FAIL'}  wine: {name}  {detail}")
    with open(f"{OUT}/results.json", "w") as f:
        json.dump(results, f, indent=1)


def sh(cmd, check=False, timeout=600, env_extra=None):
    # Wine's console programs (reg query, cmd) write in the console's code page, not UTF-8: a path in the user folder
    # named in three scripts comes out as other bytes. Checks that need such a path exactly read reg export's UTF-16.
    return subprocess.run(cmd, shell=isinstance(cmd, str), text=True, encoding="utf-8", errors="replace",
                          capture_output=True, timeout=timeout)


def person(args, timeout=1200, extra=()):
    r = sh(["runuser", "-u", "person", "--"] + ENV + list(extra) + list(args), timeout=timeout)
    with open(f"{OUT}/commands.txt", "a") as f:
        f.write(f"\n$ {' '.join(args)} -> {r.returncode}\n{r.stdout[-2500:]}{r.stderr[-1500:]}")
    return r


def wine(*args, **kw):
    return person(["wine", *args], **kw)


def py(*args, **kw):
    return wine(f"{WPROG}\\python\\python.exe", "-I", "-B", f"{WPROG}\\app\\run.py", *args, **kw)


def shot(name):
    sh(["env", "DISPLAY=:91", "import", "-window", "root", f"{OUT}/{name}.png"])


def jread(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def reg(key):
    r = wine("reg", "query", key, "/s", timeout=120)
    return r.stdout if r.returncode == 0 else ""


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atom(repo, entries):
    """GitHub's feed of a project's releases (github.com/OWNER/REPO/releases.atom) as GitHub writes it: entries are
    (tag, time), newest first."""
    rid = int(hashlib.sha256(repo.encode()).hexdigest()[:8], 16) % 900000000
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/" xml:lang="en-US">',
           f'  <id>tag:github.com,2008:https://github.com/{repo}/releases</id>',
           f'  <link type="text/html" rel="alternate" href="https://github.com/{repo}/releases"/>',
           f'  <title>Release notes from {repo.split("/")[1]}</title>', f'  <updated>{entries[0][1] if entries else iso(time.time())}</updated>']
    for tag, when in entries:
        out += ['  <entry>', f'    <id>tag:github.com,2008:Repository/{rid}/{tag}</id>', f'    <updated>{when}</updated>',
                f'    <link rel="alternate" type="text/html" href="https://github.com/{repo}/releases/tag/{tag}"/>',
                f'    <title>{tag}</title>', '  </entry>']
    return "\n".join(out + ['</feed>']) + "\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def scene(releases, inis, files, layer=None, note=""):
    """What the stand-in answers from now on (it sends every download on to its file host by itself, as GitHub does).
    files: {download address: the real file}."""
    if os.path.exists(SITE):
        shutil.rmtree(SITE)
    os.makedirs(f"{SITE}/api.github.com/repos/{UC}")
    with open(f"{SITE}/api.github.com/repos/{UC}/releases", "w") as f:
        json.dump(releases, f)
    write(f"{SITE}/github.com/{UC}/releases.atom", atom(UC, [(r["tag_name"], r["published_at"]) for r in
                                                             sorted(releases, key=lambda r: r["published_at"], reverse=True)]))
    os.makedirs(f"{SITE}/{BUILDS}")
    for name, text in inis.items():
        with open(f"{SITE}/{BUILDS}/{name}", "w") as f:
            f.write(text)
    fmap = {url[8:]: path for url, path in files.items()}
    ubo = jread("/probe/ubo-latest.json")
    os.makedirs(f"{SITE}/api.github.com/repos/gorhill/uBlock/releases")
    shutil.copyfile("/probe/ubo-latest.json", f"{SITE}/api.github.com/repos/gorhill/uBlock/releases/latest")
    # the package's uBlock Origin (a plain archive made from the .crx its author signed) is the newest here; its .crx,
    # from the work folder's downloads, is what GitHub would give for that version
    # (Meerkat 1.0.0's installer has the .crx itself)
    names = sorted(os.listdir(f"{PROG}/layer/ublock")) if os.path.isdir(f"{PROG}/layer/ublock") else []
    have = next((m[1] for m in (re.fullmatch(r"uBlock0_([0-9.]+)\.(?:dadsfam\.zip|chromium\.crx)", n) for n in names) if m), ubo["tag_name"])
    write(f"{SITE}/github.com/gorhill/uBlock/releases.atom", atom("gorhill/uBlock", [(have, ubo["published_at"])]))
    crx = f"uBlock0_{have}.chromium.crx"
    if os.path.exists(f"/dl/ubo-{have}/{crx}"):
        fmap[f"github.com/gorhill/uBlock/releases/download/{have}/{crx}"] = f"/dl/ubo-{have}/{crx}"
    os.makedirs(f"{SITE}/github.com/ungoogled-software/ungoogled-chromium")
    shutil.copyfile("/probe/uc-tags.atom", f"{SITE}/github.com/ungoogled-software/ungoogled-chromium/tags.atom")
    d = f"{SITE}/raw.githubusercontent.com/DadsFam/dadsfam-meerkat/main/updates"
    os.makedirs(d)
    shutil.copyfile("/src/updates/stoplist.json", f"{d}/stoplist.json")
    shutil.copyfile("/src/updates/stoplist.json.sig", f"{d}/stoplist.json.sig")
    lay = layer or {"tag_name": "v1.0.0", "draft": False, "prerelease": False, "assets": []}
    os.makedirs(f"{SITE}/api.github.com/repos/DadsFam/dadsfam-meerkat/releases")
    with open(f"{SITE}/api.github.com/repos/DadsFam/dadsfam-meerkat/releases/latest", "w") as f:
        json.dump({**lay, "assets": [{k: v for k, v in a.items() if k != "path"} for a in lay["assets"]]}, f)
    write(f"{SITE}/github.com/DadsFam/dadsfam-meerkat/releases.atom",
          atom("DadsFam/dadsfam-meerkat", [(lay["tag_name"], iso(time.time() - 3600))]))
    for a in lay["assets"]:
        fmap[f"github.com/DadsFam/dadsfam-meerkat/releases/download/{lay['tag_name']}/{a['name']}"] = a["path"]
    for name, obj in (("files.json", fmap), ("redirect.json", {}), ("tamper.json", {})):
        with open(f"{SITE}/{name}", "w") as f:
            json.dump(obj, f)
    say(f"--- {note}")


def real_scene(layer=None, extra_releases=(), extra_inis=None, note=""):
    rel = [r for r in jread("/probe/win-releases.json") if r.get("tag_name") == TAG]
    url = f"https://github.com/{UC}/releases/download/{TAG}/{ZIP}"
    scene(list(extra_releases) + rel, {"159.0.8154.58-1.ini": open("/probe/win-58-1.ini").read(), **(extra_inis or {})},
          {url: f"/engine/{ZIP}"}, layer=layer, note=note)


def setup():
    os.makedirs(OUT, exist_ok=True)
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
                "basicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nsubjectKeyIdentifier=hash\n"
                "authorityKeyIdentifier=keyid,issuer\n")
    sh("openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=github.com -keyout site.key -out site.csr")
    sh("openssl x509 -req -in site.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 -extfile ext.cnf -out site.pem")
    shutil.copyfile("ca.pem", "/etc/pki/ca-trust/source/anchors/meerkat-test-ca.pem")
    sh("update-ca-trust")
    scene([], {}, {}, note="nothing yet")
    subprocess.Popen(["python3", "-I", "/src/tests/updater/standin.py", SITE, "/srv/ca/site.pem", "/srv/ca/site.key",
                      f"{OUT}/standin.log"], stdout=subprocess.DEVNULL, stderr=open(f"{OUT}/standin.err", "w"))
    subprocess.Popen(["runuser", "-u", "person", "--", "Xvfb", ":91", "-screen", "0", "1280x800x24", "-nolisten", "tcp"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    t = time.monotonic()
    r = person(["wineboot", "-i"], timeout=900)
    person(["wineserver", "-w"], timeout=300)
    for key, kind in (("User Shell Folders", "REG_EXPAND_SZ"), ("Shell Folders", "REG_SZ")):
        wine("reg", "add", f"HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\{key}", "/v", "Local AppData",
             "/t", kind, "/d", WLOCAL, "/f", timeout=120)
    os.makedirs(LOCAL, exist_ok=True)
    sh(["chown", "-R", "person:person", f"{C}/users/person/AppData/Local"])
    person(["wineserver", "-k"], timeout=120)
    person(["wineboot", "-r"], timeout=600)            # %LOCALAPPDATA% follows the folder from the next start
    person(["wineserver", "-w"], timeout=300)
    wine("reg", "export", "HKCU\\Volatile Environment", "C:\\volatile.reg", "/y", timeout=120)
    try:
        volatile = open(f"{C}/volatile.reg", encoding="utf-16").read()
    except (OSError, UnicodeError):
        volatile = ""
    local = next((line.split("=", 1)[1].strip().strip('"').replace("\\\\", "\\") for line in volatile.splitlines()
                  if line.startswith('"LOCALAPPDATA"')), None)
    ver = person(["wine", "--version"]).stdout.strip()
    record("Wine prefix made, with a local app data folder named in three scripts", r.returncode == 0 and os.path.isdir(C)
           and local == WLOCAL, f"{ver}, {time.monotonic() - t:.0f} s; %LOCALAPPDATA% {local!r}")


def t_install():
    setup_exe = [n for n in os.listdir("/rel") if n.startswith("DadsFam-Meerkat-Setup-")][0]
    t = time.monotonic()
    r = wine(f"Z:\\rel\\{setup_exe}", "/S", timeout=900)
    person(["wineserver", "-w"], timeout=300)
    took = time.monotonic() - t
    want = ["DadsFam Meerkat.exe", "Uninstall DadsFam Meerkat.exe", "app/run.py", "app/dadsfam_meerkat/update.py",
            "python/python.exe", "python/pythonw.exe", "layer/ids.json", "release-key.pem", "VERSION", "PACKAGE"]
    missing = [w for w in want if not os.path.exists(f"{PROG}/{w}")]
    record("installer (silent, per person, no administrator)", r.returncode == 0 and not missing,
           f"{setup_exe} in {took:.0f} s; missing {missing or 'nothing'}")
    pol = reg("HKCU\\Software\\DadsFam\\Meerkat\\P")
    names = [n for n in ("DnsOverHttpsMode", "DnsOverHttpsTemplates", "PolicyTestPageEnabled",
                         "DefaultBrowserSettingEnabled", "ExtensionSettings") if n in pol]
    record("DadsFam's policies in HKCU\\Software\\DadsFam\\Meerkat\\P", len(names) == 5 and "UserDataDir" not in pol,
           f"{pol.count('REG_')} values; found {names}; UserDataDir (would override the start test's profile) "
           f"{'there' if 'UserDataDir' in pol else 'not set'}")
    # a home PC (Wine can't be one): the engine there ignores the policies Chromium marks "sensitive", so DadsFam sets
    # none of them on Windows (what they would do comes from the engine's first run instead)
    set_names = {line.split()[0] for line in pol.splitlines() if line.startswith("    ") and " REG_" in line}
    refused = sorted(n for n in set_names if winpolicy.refused_at_home(n))
    record("no policy that a Windows home PC ignores is set (search, start-up pages, ...)", set_names and not refused,
           f"{len(set_names)} policy names set; ignored at home: {refused or 'none'}")
    # Setup /S /D=elsewhere: still installs into its own folder, so the uninstaller can never empty another folder
    os.makedirs(f"{C}/users/person/Documents/Keep", exist_ok=True)
    write(f"{C}/users/person/Documents/Keep/keep.txt", "mine\n")
    sh(["chown", "-R", "person:person", f"{C}/users/person/Documents"])
    r2 = wine(f"Z:\\rel\\{setup_exe}", "/S", "/D=C:\\users\\person\\Documents\\Keep", timeout=900)
    person(["wineserver", "-w"], timeout=300)
    record("an installer told to use another folder (/D=) still installs into its own",
           r2.returncode == 0 and not os.path.exists(f"{C}/users/person/Documents/Keep/DadsFam Meerkat.exe")
           and os.path.exists(f"{PROG}/DadsFam Meerkat.exe"),
           f"exit {r2.returncode}; Keep holds {sorted(os.listdir(f'{C}/users/person/Documents/Keep'))}")
    unins = reg("HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\DadsFam Meerkat")
    client = reg("HKCU\\Software\\Clients\\StartMenuInternet\\DadsFam Meerkat")
    links = [p for p in (f"{C}/users/person/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/DadsFam Meerkat.lnk",
                         f"{C}/users/person/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Make DadsFam Meerkat my default browser.lnk")
             if os.path.exists(p)]
    record("Settings > Apps entry, browser registration and Start menu shortcuts",
           "DisplayVersion" in unins and "URLAssociations" in client and len(links) == 2,
           f"uninstall entry {'yes' if unins else 'no'}, registered as a browser {'yes' if client else 'no'}, shortcuts {len(links)}")


def t_first_run():
    real_scene(note=f"ungoogled-chromium's Windows build {TAG} is out (real records)")
    t = time.monotonic()
    p = subprocess.Popen(["runuser", "-u", "person", "--"] + ENV + ["wine", f"{WPROG}\\DadsFam Meerkat.exe", "--prepare"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    shots = 0
    while p.poll() is None and time.monotonic() - t < 1500:
        time.sleep(8 if shots < 6 else 20)
        shot(f"ready-window-{shots:02d}")
        shots += 1
        log = open(f"{DATA}/update.log", encoding="utf-8", errors="replace").read() if os.path.exists(f"{DATA}/update.log") else ""
        if "first start: Problem" in log:
            time.sleep(3)
            shot("first-start-problem")
            p.terminate()                              # the window waits for "Try again" or "Close"
            sh("pkill -f 'DadsFam Meerkat.exe --prepare' ; true")
            break
    took = time.monotonic() - t
    cur = (open(f"{DATA}/current.txt").read().strip() if os.path.exists(f"{DATA}/current.txt") else None)
    eng = f"{DATA}/engines/{cur}" if cur else None
    lv = open(f"{eng}/.layer-version").read().strip() if eng and os.path.exists(f"{eng}/.layer-version") else None
    log = open(f"{DATA}/update.log", encoding="utf-8", errors="replace").read() if os.path.exists(f"{DATA}/update.log") else ""
    tests = [line for line in log.splitlines() if "start test" in line]
    record("first start: the window, the download from the stand-in, checks, layer and start test",
           p.returncode == 0 and bool(lv), f"exit {p.returncode} in {took:.0f} s; engine {cur}; layer {lv}; "
           f"{tests[-2:]}; {shots} pictures of the window")
    info = jread(f"{eng}/meerkat-engine.json", {}) if eng else {}
    dll = open(f"{eng}/chrome.dll", "rb").read() if eng and os.path.exists(f"{eng}/chrome.dll") else b""
    ours = dll.count("SOFTWARE\\DadsFam\\Meerkat\\P".encode("utf-16-le"))
    record("the Windows engine reads DadsFam's policy key", ours == 1, f"chrome.dll has it {ours}x; level {info.get('level')}")
    return bool(lv)


def aumid(sid):
    """Chromium's taskbar name for this browser's windows (ShellUtil::BuildAppUserModelId of "Chromium." + base32 of the
    MD5 of the account's SID, and "UserData.Default" for a profile outside Chromium's own folder; each part at most 31
    characters, its first 15 and last 16)."""
    b32 = base64.b32encode(hashlib.md5(sid.encode("ascii")).digest()).decode().rstrip("=")
    whole = "Chromium." + b32
    return (whole if len(whole) <= 31 else whole[:15] + whole[-16:]) + ".UserData.Default"


def first_run_prefs():
    """The new profile's search engine and start-up setting, and whether the engine signed them (a MAC in its
    protection list): only settings the engine wrote itself survive a home PC's checks."""
    out = {}
    stores = [jread(f"{DATA}/User Data/Default/{n}", {}) for n in ("Secure Preferences", "Preferences")]
    for name, path in (("search", ("default_search_provider_data", "template_url_data")), ("restore", ("session", "restore_on_startup"))):
        value = mac = None
        for store in stores:
            v, m = store, (store.get("protection") or {}).get("macs") or {}
            for k in path:
                v = v.get(k) if isinstance(v, dict) else None
                m = m.get(k) if isinstance(m, dict) else None
            value = value if value is not None else v
            mac = mac or (m if isinstance(m, str) and len(m) == 64 else None)
        out[name] = ((value or {}).get("url") if name == "search" else value, bool(mac))
    return out


def t_browser():
    t = time.monotonic()
    # the first start a person makes: no address given, and no profile yet, so the engine has its own first run
    p = subprocess.Popen(["runuser", "-u", "person", "--"] + ENV + ["wine", f"{WPROG}\\DadsFam Meerkat.exe", "--no-sandbox",
                         "--remote-debugging-port=9333"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    version, targets = {}, []
    for _ in range(90):
        try:
            with urllib.request.urlopen("http://127.0.0.1:9333/json/version", timeout=2) as r:
                version = json.load(r)
            break
        except OSError:
            time.sleep(1)
    time.sleep(12)
    try:
        with urllib.request.urlopen("http://127.0.0.1:9333/json/list", timeout=5) as r:
            targets = json.load(r)
    except OSError:
        pass
    shot("browser-under-wine")
    pages = [x.get("url", "") for x in targets if x.get("type") == "page"]
    meerkat = jread(f"{PROG}/layer/ids.json", {}).get("meerkat", "?")
    record("a new profile opens on DadsFam's start page, not ungoogled-chromium's first-run page",
           pages and not any("ungoogled-first-run" in u for u in pages)
           and any(u.startswith(("chrome://newtab", f"chrome-extension://{meerkat}/start.html")) for u in pages),
           f"pages: {pages}")
    current = (open(f"{DATA}/current.txt").read().strip() if os.path.exists(f"{DATA}/current.txt") else "")
    level = jread(f"{DATA}/engines/{current}/meerkat-engine.json", {}).get("level")
    has_menu = os.path.isdir(f"{DATA}/engines/{current}/extensions/menu")
    top = top_bar()
    record("DadsFam's top bar and main menu, on an engine that takes them (else the engine's own)",
           (top.get("look") == "1" and top.get("menu", 0) >= 10) if level == "full" else (not has_menu and not top.get("bar")),
           f"level {level}; {top}")
    private = safety_private_row()
    kinds = sorted({t.get("type") + ":" + t.get("url", "").split("/")[-1] for t in targets if t.get("url", "").startswith("chrome-extension://")})
    prefs = os.path.exists(f"{DATA}/User Data/Default/Preferences")
    record("the starter opens the browser with the layer (DadsFam Meerkat.exe)",
           bool(version) and any("background.js" in k for k in kinds) and any("background.html" in k for k in kinds) and prefs,
           f"{version.get('Browser')} after {time.monotonic() - t:.0f} s; extension pages running {kinds}; "
           f"profile in %LOCALAPPDATA%\\DadsFam Meerkat\\User Data: {prefs}")
    person(["wine", "taskkill", "/IM", "chrome.exe"], timeout=60)      # asks it to close, so it writes its files
    time.sleep(10)
    person(["wine", "taskkill", "/F", "/IM", "chrome.exe"], timeout=60)
    time.sleep(3)
    sh("pkill -f 'chrome.exe' ; true")
    p.wait(30) if p.poll() is None else None
    # Windows keeps extension settings in "Secure Preferences" and checks them against codes made on that computer. The
    # look extension's colours must survive that. "Allowed in private windows", put in a new profile by DadsFam, does
    # not: Windows resets it, and DadsFam doesn't forge the codes. Safety settings must then say so and how to switch it
    # on (notes.md, "Private windows on Windows").
    ids = jread(f"{PROG}/layer/ids.json", {})
    prefs = jread(f"{DATA}/User Data/Default/Preferences", {})
    secure = jread(f"{DATA}/User Data/Default/Secure Preferences", {})

    def setting(ext):
        for store in (secure, prefs):
            v = ((store.get("extensions") or {}).get("settings") or {}).get(ext, {}).get("incognito")
            if v is not None:
                return v
        return None
    wanted = {"meerkat": ids.get("meerkat"), "uBlock Origin": "fkgkibajhfbepljeaefdnfnegdcjomkh"}
    found = {name: setting(ext) for name, ext in wanted.items() if ext}
    theme = ((prefs.get("extensions") or {}).get("theme") or {}).get("id") or \
        ((secure.get("extensions") or {}).get("theme") or {}).get("id")
    reset = (prefs.get("prefs") or {}).get("preference_reset_time") or (secure.get("prefs") or {}).get("preference_reset_time")
    record("the look extension's colours survive Windows' checks in a new profile (Secure Preferences)",
           theme == ids.get("look") and theme is not None,
           f"theme {'the look extension' if theme == ids.get('look') else theme}; reset recorded: {reset or 'no'}")
    fr = first_run_prefs()
    record("the first run made DuckDuckGo the search engine and turned on \"continue where you left off\", signed by the "
           "engine itself (so a home PC keeps them)",
           fr["search"] == ("https://duckduckgo.com/?q={searchTerms}", True) and fr["restore"] == (1, True),
           f"search {fr['search'][0]!r} signed {fr['search'][1]}; restore_on_startup {fr['restore'][0]!r} signed {fr['restore'][1]}")
    who = wine("whoami", "/user", timeout=60).stdout
    sid = next((w for w in who.split() if w.startswith("S-1-5-21-")), SID)
    lnk = f"{C}/users/person/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/DadsFam Meerkat.lnk"
    data = open(lnk, "rb").read() if os.path.exists(lnk) else b""
    want = aumid(sid)
    # what the starter worked out (it notes it when it makes the shortcuts), and what the shortcut holds. Wine's shell
    # doesn't save a shortcut's properties (the taskbar name is one), so there only the name itself can be checked.
    log = open(f"{DATA}/update.log", encoding="utf-8", errors="replace").read() if os.path.exists(f"{DATA}/update.log") else ""
    made = [ln.split("taskbar name ", 1)[1].strip() for ln in log.splitlines() if "shortcuts carry the taskbar name " in ln]
    saved = re.findall(rb"C\x00h\x00r\x00o\x00m\x00i\x00u\x00m\x00\.\x00(?:[ -~]\x00){8,64}", data)
    held = want.encode("utf-16-le") in data
    record("the Start menu shortcut gets Chromium's taskbar name for the browser's windows (pinning groups them)",
           bool(made) and made[-1] == want and (held or not saved),
           f"{sid}: Chromium's {want} ({len(want)} characters); the starter's {made[-1] if made else None}; in the "
           f"shortcut: {'yes' if held else 'no, ' + ('another: ' + saved[0].decode('utf-16-le') if saved else 'Wine saved no taskbar name in it (needs real Windows)')}")
    # NEW-WIN-A: the update watcher has the starter take the engine's own jump list away once the last window has
    # closed (its entries start the engine without DadsFam's extensions). Wine has no jump lists: the mode must end
    # quietly, at once. What it does on Windows itself needs a real Windows 11 PC.
    t0 = time.monotonic()
    r = wine(f"{WPROG}\\DadsFam Meerkat.exe", "--clear-jumplist", timeout=60)
    record("the starter's --clear-jumplist ends quietly where there are no jump lists (Wine)",
           r.returncode == 0 and time.monotonic() - t0 < 30, f"exit {r.returncode} after {time.monotonic() - t0:.1f} s")
    allowed = len(found) == 2 and all(v is True for v in found.values())
    says = private.get("chip") == "On" if allowed else (
        private.get("chip") == "Off" and "Allow in private windows" in (private.get("text") or "") and private.get("button") is True)
    record("Safety settings says whether the Shield works in private windows, and how to switch it on",
           says, f"allowed in private windows: {found}; Safety settings shows {private.get('chip')!r}: "
           f"{private.get('text')!r}; Open Extensions button {'shown' if private.get('button') else 'not shown'}"
           f"{'; ' + private['error'] if private.get('error') else ''}")


def top_bar():
    """What the running browser has for a top bar: {"bar": its page is there, "look": "1" when it is DadsFam's, "menu":
    the lines of DadsFam's menu after a click on the menu button}."""
    import cdp
    said = {"bar": False}
    try:
        with urllib.request.urlopen("http://127.0.0.1:9333/json/version", timeout=10) as r:
            sock, rest = cdp.connect(json.load(r)["webSocketDebuggerUrl"])
        reader, n = cdp.Reader(sock, rest), 0

        def call(method, params=None, session=None):
            nonlocal n
            n += 1
            cdp.send(sock, json.dumps({"id": n, "method": method, "params": params or {}, **({"sessionId": session} if session else {})}))
            while True:
                m = json.loads(reader.message())
                if m.get("id") == n:
                    if "error" in m:
                        raise OSError(m["error"].get("message"))
                    return m["result"]

        def open_(part):
            found = [t for t in call("Target.getTargets", {"filter": [{}]})["targetInfos"] if part in t["url"] and t["type"] != "tab"]
            return call("Target.attachToTarget", {"targetId": found[0]["targetId"], "flatten": True})["sessionId"] if found else None

        def ask(session, expression):
            return call("Runtime.evaluate", {"expression": expression, "returnByValue": True}, session)["result"].get("value")
        bar = open_("chrome://webui-toolbar.top-chrome")
        said["bar"] = bool(bar)
        if not bar:
            return said
        root = "document.querySelector('toolbar-app').shadowRoot"
        said["look"] = ask(bar, f"getComputedStyle({root}.host).getPropertyValue('--dadsfam-top').trim()")
        x, y = ask(bar, f"(() => {{ const b = {root}.querySelector('app-menu-button').getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; }})()")
        for kind in ("mousePressed", "mouseReleased"):
            call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1}, bar)
        for _ in range(20):
            time.sleep(1)
            menu = open_("/menu.html")
            said["menu"] = ask(menu, "document.querySelectorAll('main button').length") if menu else 0
            if said["menu"]:
                break
        time.sleep(2)
        shot("menu-under-wine")
        if menu:
            ask(menu, "window.close()")
    except (OSError, ValueError, EOFError, TypeError, KeyError) as e:
        said["error"] = f"{type(e).__name__}: {e}"
    return said


def safety_private_row():
    """Opens Safety settings in the running browser and reads its "Shield in private windows" row."""
    meerkat = jread(f"{PROG}/layer/ids.json", {}).get("meerkat")
    if not meerkat:
        return {"error": "no layer/ids.json"}
    try:
        ask = urllib.request.Request(f"http://127.0.0.1:9333/json/new?chrome-extension://{meerkat}/safety.html", method="PUT")
        urllib.request.urlopen(ask, timeout=10).close()
    except OSError as e:
        return {"error": f"Safety settings didn't open: {e}"}
    read = ("({chip: document.getElementById('private-state')?.textContent, "
            "text: document.getElementById('private-text')?.textContent, "
            "button: document.getElementById('open-extensions')?.hidden === false})")
    row = {}
    for _ in range(30):
        time.sleep(2)
        r = subprocess.run(["python3", "-I", "/src/tests/cdp.py", "9333", "safety.html", read],
                           capture_output=True, text=True, timeout=60)
        try:
            row = json.loads(r.stdout)
            row = row if isinstance(row, dict) else {"error": f"Safety settings answered {row!r}"}
        except ValueError:
            row = {"error": (r.stderr or r.stdout).strip()[-300:]}
            continue
        if row.get("chip") not in (None, "Checking…"):
            break
    shot("safety-under-wine")
    return row


class Hits(BaseHTTPRequestHandler):
    """A web server for links that may be used only once: it notes every request."""
    seen = []

    def do_GET(self):
        Hits.seen.append(self.path)
        body = b"<!DOCTYPE html><title>Used</title><p>This one-time link has been used.</p>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


PROGID_RUN = r"""import subprocess, sys, winreg
key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Classes\DadsFamMeerkatHTML\shell\open\command')
command = winreg.QueryValueEx(key, '')[0]
# Wine needs the engine's sandbox off; the switch goes before --single-argument, as any switch of a shortcut would
command = command.replace(' --single-argument', ' --no-sandbox --single-argument')
subprocess.Popen(command.replace('%1', sys.argv[1]))
"""


def progid_open(target):
    """What Windows does when a link or a file is opened with DadsFam Meerkat: the command the installer registered,
    with %1 replaced by the link or path just as it is (no quotes), started as one command line. Its output goes to a
    file: a browser it starts keeps whatever it was given open, so a pipe would never end."""
    write(f"{C}/progid-run.py", PROGID_RUN)
    cmd = ["runuser", "-u", "person", "--"] + ENV + ["wine", f"{WPROG}\\python\\python.exe", "-I", "-B", "C:\\progid-run.py", target]
    with open(f"{OUT}/progid-run.txt", "ab") as log:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=120)


def tabs_now():
    try:
        with urllib.request.urlopen("http://127.0.0.1:9333/json/list", timeout=5) as r:
            return [x.get("url", "") for x in json.load(r) if x.get("type") == "page"]
    except OSError:
        return []


def close_browser():
    person(["wine", "taskkill", "/IM", "chrome.exe"], timeout=60)
    time.sleep(8)
    person(["wine", "taskkill", "/F", "/IM", "chrome.exe"], timeout=60)
    time.sleep(3)
    sh("pkill -f 'chrome.exe' ; true")


def wait_hits(path, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and path not in Hits.seen:
        time.sleep(1)
    time.sleep(8)                                    # a second request would come within these seconds
    return Hits.seen.count(path)


def t_links():
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Hits)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # the browser is open: a link from another program, with & and %20 in it, and a page whose path has spaces
    p = subprocess.Popen(["runuser", "-u", "person", "--"] + ENV + ["wine", f"{WPROG}\\DadsFam Meerkat.exe", "--no-sandbox",
                         "--remote-debugging-port=9333"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(90):
        if tabs_now():
            break
        time.sleep(1)
    time.sleep(8)
    once = "/once-open?token=abc123&name=a%20b&next=%2Fhome"
    progid_open(f"http://127.0.0.1:8765{once}")
    n = wait_hits(once, 60)
    record("a link from another program opens as it is (& and %20 kept), asked for once", n == 1,
           f"requests for it: {n}; server saw {Hits.seen[-3:]}")
    folder = f"{C}/users/person/My Pages"
    write(f"{folder}/a b.html", "<!DOCTYPE html><title>Spaces</title><p>A page whose path has spaces.</p>")
    sh(["chown", "-R", "person:person", folder])
    progid_open("C:\\users\\person\\My Pages\\a b.html")
    want = "file:///C:/users/person/My%20Pages/a%20b.html"
    for _ in range(40):
        if want in tabs_now():
            break
        time.sleep(1)
    record("a page file whose path has spaces opens from other programs", want in tabs_now(), f"pages: {tabs_now()}")
    close_browser()
    p.wait(30) if p.poll() is None else None
    # the browser is closed: the link starts it, and is asked for once, when uBlock Origin is ready to filter
    once2 = "/once-start?token=xyz789&name=c%20d"
    t = time.monotonic()
    progid_open(f"http://127.0.0.1:8765{once2}")
    n = wait_hits(once2, 120)
    record("a one-time link that starts the browser is asked for once (it waits for uBlock Origin, no second load)",
           n == 1, f"requests for it: {n} (first after {time.monotonic() - t - 8:.0f} s)")
    close_browser()
    server.shutdown()


def t_updater():
    r = py("check", "--force", timeout=900)
    st = jread(f"{DATA}/status.json", {})
    record("updater check under Windows rules (nothing newer for Windows)", r.returncode == 0 and (st.get("update") or {}).get("state") == "idle",
           f"engine {st.get('engine')}, newest source tag {st.get('newest')}, behind_days {st.get('behind_days')}, warn {st.get('warn')}, update {st.get('update')}")
    fake = json.loads(json.dumps([r for r in jread("/probe/win-releases.json") if r.get("tag_name") == TAG][0]))
    newer = "159.0.8154.112-1.1"
    fake["tag_name"] = newer
    for a in fake["assets"]:
        a["name"] = a["name"].replace(TAG, newer)
        a["browser_download_url"] = a["browser_download_url"].replace(TAG, newer)
    ini = open("/probe/win-58-1.ini").read().replace(TAG, newer)
    zipped = next(a for a in fake["assets"] if a["name"].endswith("_windows_x64.zip"))
    real_scene(extra_releases=[fake], extra_inis={"159.0.8154.112-1.ini": ini.replace(zipped["digest"][7:], "0" * 64)},
               note="a newer Windows engine whose builds-list checksum doesn't match GitHub's")
    before = open(f"{DATA}/current.txt").read().strip()
    py("check", "--force", timeout=900)
    st = jread(f"{DATA}/state.json", {})
    why = "; ".join(sum(st.get("refused", {}).values(), []))
    record("updater refuses a newer engine whose records disagree", open(f"{DATA}/current.txt").read().strip() == before and
           "checksum" in why, f"engine still {before}; {why[:200]}")


def t_layer_update():
    old = open(f"{PROG}/VERSION").read().strip()
    new = next(re.fullmatch(r"dadsfam-meerkat-([0-9.]+)-1\.x86_64\.rpm", n)[1] for n in sorted(os.listdir("/next")) if n.endswith(".rpm"))
    names = sorted(n for n in os.listdir("/next") if os.path.isfile(f"/next/{n}"))
    assets = [{"name": n, "size": os.path.getsize(f"/next/{n}"), "path": f"/next/{n}",
               "browser_download_url": f"https://github.com/DadsFam/dadsfam-meerkat/releases/download/v{new}/{n}"} for n in names]
    real_scene(layer={"tag_name": f"v{new}", "draft": False, "prerelease": False, "assets": assets},
               note=f"DadsFam Meerkat {new} is out (test release, Setup exe signed with Meerkat's real key)")
    py("check", "--force", timeout=900)
    ready = os.path.exists(f"{DATA}/updates/ready.txt")
    record("layer update found, downloaded and its signature checked", ready, f"state {jread(f'{DATA}/state.json', {}).get('layer_update')}")
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Hits)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    q = subprocess.Popen(["runuser", "-u", "person", "--"] + ENV + ["wine", f"{WPROG}\\DadsFam Meerkat.exe", "--no-sandbox",
                         "http://127.0.0.1:8765/opened-while-an-update-waits"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    n = wait_hits("/opened-while-an-update-waits", 120)
    ver = open(f"{PROG}/VERSION").read().strip()
    record("a start with a link opens it at once; the waiting update is left for the next plain start",
           n == 1 and ver == old and os.path.exists(f"{DATA}/updates/ready.txt"),
           f"link asked for {n}x; installed {ver}; update still waiting {os.path.exists(f'{DATA}/updates/ready.txt')}")
    close_browser()
    q.wait(30) if q.poll() is None else None
    server.shutdown()
    t = time.monotonic()
    p = subprocess.Popen(["runuser", "-u", "person", "--"] + ENV + ["wine", f"{WPROG}\\DadsFam Meerkat.exe", "--no-sandbox"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ver = None
    while time.monotonic() - t < 900:
        time.sleep(10)
        ver = open(f"{PROG}/VERSION").read().strip() if os.path.exists(f"{PROG}/VERSION") else None
        cur = open(f"{DATA}/current.txt").read().strip() if os.path.exists(f"{DATA}/current.txt") else ""
        lv = open(f"{DATA}/engines/{cur}/.layer-version").read().strip() if os.path.exists(f"{DATA}/engines/{cur}/.layer-version") else None
        if ver == new and lv == new:
            break
    shot("after-layer-update")
    record("the starter installs it quietly (Setup /S /START), and the engine gets the new layer",
           ver == new and lv == new, f"installed {ver}, engine layer {lv}, in {time.monotonic() - t:.0f} s")
    person(["wine", "taskkill", "/F", "/IM", "chrome.exe"], timeout=60)
    time.sleep(3)
    sh("pkill -f 'chrome.exe' ; true")


def open_browser():
    p = subprocess.Popen(["runuser", "-u", "person", "--"] + ENV + ["wine", f"{WPROG}\\DadsFam Meerkat.exe", "--no-sandbox",
                         "--remote-debugging-port=9333"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.monotonic() + 90
    while time.monotonic() < end and not tabs_now():
        time.sleep(1)
    time.sleep(10)
    return p


def t_kept():
    """A person's own things before and after an update."""
    old, mid = open(f"{PROG}/VERSION").read().strip(), jread(f"{PROG}/layer/ids.json", {}).get("meerkat")
    open_browser()
    before = keep.plant(9333, mid)
    close_browser()
    disk = keep.on_disk(f"{DATA}/User Data")
    record(f"a person's own things are in {old}", before == keep.WANT, before if before != keep.WANT else "")
    t_layer_update()
    open_browser()
    after, answer = keep.look(9333, mid), keep.helper(9333, mid)
    shot("after-update")
    close_browser()
    lost = keep.lost_on_disk(disk, keep.on_disk(f"{DATA}/User Data"))
    ver = open(f"{PROG}/VERSION").read().strip()
    record(f"{old} -> {ver} keeps bookmarks, passwords, history and settings", ver != old and after == keep.WANT
           and not lost, lost or (after if after != keep.WANT else "the password's lock and every visit unchanged too"))
    record("after the update the page can ask Meerkat's helper", isinstance(answer, dict) and answer.get("allowed") is True
           and "wasn't found" in str(answer.get("says")), answer)


def t_edge():
    """Microsoft Edge on Windows: favourites and history can come over; its passwords stay Edge's, and the page says how
    to take them out. (The profile was made by the real Edge on Linux, see tests/bringover/edge_side.py.)"""
    import edge_side
    top = f"{LOCAL}/Microsoft/Edge/User Data"
    os.makedirs(os.path.dirname(top), exist_ok=True)
    shutil.copytree("/old/edge", top)
    sh(["chown", "-hR", "person:person", f"{LOCAL}/Microsoft"])
    mid = jread(f"{PROG}/layer/ids.json", {}).get("meerkat")
    open_browser()
    keep.tab(9333, f"chrome-extension://{mid}/import.html")
    page, end, says = "/import.html", time.monotonic() + 60, None
    while time.monotonic() < end and not isinstance(says, list):
        time.sleep(1)
        keep.ask(9333, page, "document.getElementById('choose').hidden && [...document.querySelectorAll('#source-list button')].find(b => b.textContent == 'Microsoft Edge')?.click()")
        says = keep.ask(9333, page, "document.getElementById('choose').hidden ? null : ['found-title','n-bookmarks','n-history','n-passwords'].map(i => document.getElementById(i).textContent)")
    record("Edge: the page shows what it has", says == ["Found in Microsoft Edge", *edge_side.FOUND], says)
    locked = keep.ask(9333, page, "[document.getElementById('locked-row').hidden, document.getElementById('do-passwords').disabled]")
    record("Edge: its passwords stay locked, and the page says how to take them out", locked == [False, True], locked)
    shot("edge-found")
    before = jread(f"{DATA}/bring-over.json")
    keep.ask(9333, page, "document.getElementById('go').click()", 5)
    end, got = time.monotonic() + 180, None
    while time.monotonic() < end:
        time.sleep(1.5)
        got = jread(f"{DATA}/bring-over.json")
        if got != before and "/import.html#done" in sh("ps -eo args").stdout:
            break
    # one of the four is in the same place in the DadsFam Browser profile that t_bring brought over just before
    record("Edge: favourites and history came over", got and got != before and got.get("browser") == "Microsoft Edge" and "passwords" not in got
           and got.get("bookmarks") == {"added": 3, "already": 1, "bad": 0} and (got.get("history") or {}).get("added") == 3, got)
    time.sleep(3)
    close_browser()


def t_bring():
    """Bringing things over from DadsFam Browser, from the page's own button to what is in Meerkat afterwards."""
    import make_old
    import want
    mid, place = jread(f"{PROG}/layer/ids.json", {}).get("meerkat"), f"{LOCAL}/DadsFam Browser/Profile"
    os.makedirs(os.path.dirname(place))
    shutil.copytree("/old/plain", place, symlinks=True)
    sh(["chown", "-hR", "person:person", f"{LOCAL}/DadsFam Browser"])
    before = want.sums(place)
    open_browser()
    keep.tab(9333, "chrome://bookmarks/")
    keep.ask(9333, "chrome://bookmarks", "chrome.bookmarks.create({parentId: '1', title: 'Mine', url: 'https://mine.example/'}).then(() => 1)")
    keep.tab(9333, "chrome://password-manager/passwords")
    keep.ask(9333, "chrome://password-manager", want.ADD % ("'https://shop.example/'", "'sam@family.example'", json.dumps(want.MINE)))
    keep.tab(9333, f"chrome-extension://{mid}/import.html")
    end, says = time.monotonic() + 60, None
    while time.monotonic() < end:
        says = keep.ask(9333, "/import.html", "document.getElementById('choose').hidden ? null : ['n-bookmarks','n-history','n-passwords'].map(i => document.getElementById(i).textContent)")
        if isinstance(says, list):
            break
        time.sleep(1)
    shot("bring-found")
    record("bringing over: the page shows what DadsFam Browser has", says == ["8 bookmarks", "62 pages from the last 90 days", "7 passwords"], says)
    tabs = [u for u in tabs_now() if "/import.html" not in u]
    t = time.monotonic()
    keep.ask(9333, "/import.html", "document.getElementById('go').click()", 5)
    got, again, n = None, False, 0
    while time.monotonic() - t < 180 and not (got and again):
        time.sleep(1.5)
        if n < 14:
            shot(f"bring-window-{n:02d}")
            n += 1
        got = jread(f"{DATA}/bring-over.json")
        again = "/import.html#done" in sh("ps -eo args").stdout
    record("bringing over: Meerkat closes, the work is done, and Meerkat is started again on the page that says so",
           got and again and "problem" not in got, f"{time.monotonic() - t:.0f} s; {got}")
    got = got or {}
    record("bringing over: the counts", got.get("passwords") == {"added": 5, "already": 1, "windows": 1, "bad": 0}
           and got.get("bookmarks") == {"added": 8, "already": 0, "bad": 0} and (got.get("history") or {}).get("added") == 64, "")
    record("bringing over: the old profile is byte for byte what it was", want.sums(place) == before)
    time.sleep(3)
    close_browser()                                # the one the starter opened has the engine's sandbox, which Wine can't do
    texts, left = [x[4] for x in make_old.LOGINS], []
    for top, _, files in os.walk(C):
        for f in files if "/engines/" not in top and "/windows/" not in top else ():
            p = os.path.join(top, f)
            if os.path.isfile(p) and not os.path.islink(p):
                with open(p, "rb") as g:
                    data = g.read()
                if any(x.encode() in data or x.encode("utf-16-le") in data for x in texts):
                    left.append(p)
    record("bringing over: no password as readable text in any file", not left, left)
    open_browser()
    now = tabs_now()
    record("bringing over: the tabs that were open are there", not [u for u in tabs if u not in now], f"before {tabs}, now {now}")
    keep.tab(9333, "chrome://bookmarks/")
    tree = keep.ask(9333, "chrome://bookmarks", want.TREE)
    right = isinstance(tree, list) and tree[0][1] == want.BAR and tree[1][1] == want.OTHER
    record("bringing over: the bookmarks are right, in their folders and order", right, "" if right else tree)
    keep.tab(9333, "chrome://password-manager/passwords")
    names = keep.ask(9333, "chrome://password-manager", want.KEYS)
    names = sorted(k for k, _ in names) if isinstance(names, list) else names
    record("bringing over: the password page lists every name and site once",
           names == sorted(f"{o}/ {u}" for o, _, r, u, _ in make_old.LOGINS if r is None), names)
    keep.tab(9333, f"chrome-extension://{mid}/import.html#done")
    time.sleep(3)
    shot("bring-done")
    close_browser()
    disk = keep.on_disk(f"{DATA}/User Data")
    record("bringing over: the engine locked every password with this Windows account's key",
           bool(disk["key"]) and len(disk["Login Data"]) == 6 and all(r[2].startswith(b"v10".hex()) for r in disk["Login Data"]), len(disk["Login Data"]))


def t_uninstall():
    person(["wineserver", "-w"], timeout=120)
    write(f"{PROG}/my-notes.txt", "a file of the person's, which the uninstaller didn't put there\n")
    sh(["chown", "person:person", f"{PROG}/my-notes.txt"])
    r = wine(f"{WPROG}\\Uninstall DadsFam Meerkat.exe", "/S", timeout=600)
    for _ in range(60):                           # the uninstaller runs on from a copy of itself
        if not os.path.exists(f"{PROG}/Uninstall DadsFam Meerkat.exe"):
            break
        time.sleep(2)
    person(["wineserver", "-w"], timeout=120)
    rest = sorted(os.listdir(PROG)) if os.path.isdir(PROG) else []
    keep = os.path.exists(f"{C}/users/person/Documents/Keep/keep.txt")
    record("the uninstaller removes only its own files: the person's file in the folder, and a /D= folder, stay",
           rest == ["my-notes.txt"] and keep, f"left in the program folder: {rest}; Documents\\Keep\\keep.txt kept {keep}")
    gone = rest == ["my-notes.txt"] and not os.path.exists(f"{DATA}/engines")
    left = sorted(n for n in os.listdir(DATA) if n != "User Data") if os.path.isdir(DATA) else []
    keys = [k for k in ("HKCU\\Software\\DadsFam\\Meerkat", "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\DadsFam Meerkat",
                        "HKCU\\Software\\Clients\\StartMenuInternet\\DadsFam Meerkat") if reg(k)]
    kept = os.path.exists(f"{DATA}/User Data/Default/Preferences")
    record("uninstall removes the program, engines, the updater's files, policies and registrations, keeps User Data",
           r.returncode == 0 and gone and not left and not keys and kept,
           f"files gone {gone}; left beside User Data: {left or 'nothing'}; keys left {keys or 'none'}; User Data kept {kept}")


def main():
    setup()
    t_install()
    first = t_first_run()
    if first and os.environ.get("ONLY_UPDATE") == "1":
        t_kept()
    elif first and os.environ.get("ONLY_BRING") == "1":
        t_bring()
        if os.path.isdir("/old/edge"):
            t_edge()
    elif first:
        t_browser()
        t_links()
        t_updater()
        if os.path.isdir("/next") and any(n.endswith(".exe") for n in os.listdir("/next")):
            t_layer_update()
        if os.path.isdir("/old"):
            t_bring()
        if os.path.isdir("/old/edge"):
            t_edge()
    for name in ("update.log", "state.json", "status.json"):
        if os.path.exists(f"{DATA}/{name}"):
            shutil.copyfile(f"{DATA}/{name}", f"{OUT}/person-{name}")
    t_uninstall()
    passed = sum(r["ok"] for r in results)
    say(f"{passed} passed, {len(results) - passed} failed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
