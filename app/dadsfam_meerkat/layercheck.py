# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The layer test: an engine is only used when DadsFam's layer really works on it, not only when it starts.

The engine is started without a window, with a throwaway profile, the layer's three extensions and the installed
DadsFam policies, and it is asked over its debugging connection whether:

  1. all three extensions are loaded and switched on: Meerkat's own (start page, rail, Shield), the look and uBlock
     Origin, and Meerkat's background and uBlock Origin's background page are running (uBlock Origin is a Manifest V2
     extension: an engine that no longer accepts those fails here);
  2. uBlock Origin answers Meerkat (the bridge), has DadsFam's lists switched on (they come from a policy), and the
     test's own page is not on its trusted list (DadsFam makes no site an exception);
  3. uBlock Origin really blocks: a test page, answered by this test itself, asks for three well-known advert
     addresses, and at least one must be stopped by uBlock Origin;
  4. DadsFam's policies are applied (each one is on the engine's policy page, without an error);
  5. the policy test page (chrome://policy/test, which would let anyone replace the policies) stays closed;
  6. the engine's own main pages (settings, history, bookmarks, downloads, extensions, passwords) open, show their
     contents, run without a script error and have DadsFam's look (only where that look was put on them);
  7. DadsFam's top bar works (only where it was put in): its page is drawn with all its parts, an address typed into it
     opens, back goes back, and the menu button opens DadsFam's menu with everything in it.

The debugging connection is a pair of pipes between this test and the engine (--remote-debugging-pipe): nothing
listens on a network port, so no other program or person on the computer can reach the engine while it is tested, and
the engine closes itself as soon as this end goes away (when the updater stops, for whatever reason). Nothing leaves
the computer: on Linux the engine runs with no network at all (a network namespace of its own, where it can), every
name is made to fail to resolve (--host-resolver-rules), and the test page is answered by the test itself. The engine
keeps its crash reports in its throwaway profile, which is deleted afterwards. Only the Python standard library is used.
check() gives (True, how long) or (False, plain words); the words are shown to people when an engine is held back."""
import base64
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

WINDOWS = sys.platform == "win32"
UBO_ID = "fkgkibajhfbepljeaefdnfnegdcjomkh"
TEST_ORIGIN = "https://layer-test.dadsfam-meerkat.invalid"
ADVERTS = ("https://ib.adnxs.com/ttj?id=1",
           "https://securepubads.g.doubleclick.net/tag/js/gpt.js",
           "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js")
NAMES = {"meerkat": "DadsFam Meerkat's own extension (start page, rail and Shield)", "look": "DadsFam Meerkat's look",
         "ublock": "uBlock Origin", "menu": "DadsFam Meerkat's main menu"}


class Failed(Exception):
    """The layer doesn't work on this engine; str() is the reason in plain words."""


# ---------------------------------------------------------------------------------------------- a small CDP client

class CDP:
    """The engine's debugging protocol over the pipes it was given: each message is JSON ending with a zero byte. A
    thread reads what the engine writes; the engine's end closing means it stopped."""

    def __init__(self, read_fd, write_fd):
        self.rfd, self.wfd = read_fd, write_fd
        self.inbox = queue.Queue()
        self.next_id = 0
        self.events = []
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        buf = b""
        try:
            while True:
                chunk = os.read(self.rfd, 65536)
                if not chunk:
                    break
                buf += chunk
                while b"\0" in buf:
                    one, buf = buf.split(b"\0", 1)
                    try:
                        self.inbox.put(json.loads(one.decode("utf-8", "replace")))
                    except ValueError:
                        pass
        except OSError:
            pass
        self.inbox.put(None)

    def close(self):
        for fd in (self.wfd, self.rfd):
            try:
                os.close(fd)
            except OSError:
                pass

    def _send(self, obj):
        data = json.dumps(obj).encode() + b"\0"
        try:
            while data:
                data = data[os.write(self.wfd, data):]
        except OSError:
            raise Failed("the engine stopped during the test") from None

    def _message(self, deadline):
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            try:
                m = self.inbox.get(timeout=min(left, 1.0))
            except queue.Empty:
                continue
            if m is None:
                self.inbox.put(None)
                raise Failed("the engine stopped during the test")
            return m

    def call(self, method, params=None, session=None, timeout=15):
        self.next_id += 1
        mid = self.next_id
        msg = {"id": mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self._send(msg)
        deadline = time.monotonic() + timeout
        while True:
            try:
                m = self._message(deadline)
            except TimeoutError:
                raise Failed(f"the engine didn't answer the test in time ({method})") from None
            if m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error'].get('message', m['error'])}")
                return m.get("result", {})
            if "method" in m:
                self.events.append(m)

    def post(self, method, params=None, session=None):
        """Sends without waiting for the answer (a navigation answers only once its page is there, and the test page
        is only there once this test answers it)."""
        self.next_id += 1
        msg = {"id": self.next_id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self._send(msg)

    def pump(self, seconds):
        """Reads events for a while (or until there are none left to read)."""
        deadline = time.monotonic() + seconds
        try:
            while True:
                self.events.append(self._message(deadline))
        except TimeoutError:
            pass

    def take(self, method, session=None):
        found = [e for e in self.events if e.get("method") == method and (session is None or e.get("sessionId") == session)]
        self.events = [e for e in self.events if e not in found]
        return found

    def evaluate(self, session, expression, timeout=15):
        r = self.call("Runtime.evaluate", {"expression": expression, "awaitPromise": True, "returnByValue": True},
                      session, timeout)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise RuntimeError((d.get("exception") or {}).get("description") or d.get("text") or "script error")
        return r.get("result", {}).get("value")

    def open(self, url):
        target = self.call("Target.createTarget", {"url": url})["targetId"]
        return target, self.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]

    def attach(self, target):
        return self.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]


# ---------------------------------------------------------------------------------------------- the steps

def _wait_for(what, test, seconds, every=0.4):
    end = time.monotonic() + seconds
    while True:
        try:
            value = test()
        except RuntimeError:
            value = None
        if value:
            return value
        if time.monotonic() > end:
            raise Failed(what)
        time.sleep(every)


def _ready_page(cdp, session, check="true", seconds=15):
    return _wait_for("one of the engine's own pages didn't open", lambda: cdp.evaluate(
        session, f"document.readyState === 'complete' && ({check})"), seconds)


def extension_states(cdp, ids):
    """Every extension and theme the engine knows, from its own extensions page: {id: (state, [reasons])}. The state is
    "ENABLED" for one that is on; the reasons say why one is off, as the engine names them."""
    _, session = cdp.open("chrome://extensions")
    _ready_page(cdp, session, "typeof chrome.management === 'object' && typeof chrome.developerPrivate === 'object'")
    # chrome.management lists themes too; developerPrivate gives the engine's reasons for an extension that is off
    infos = cdp.evaluate(session, """Promise.all([
        new Promise(ok => chrome.management.getAll(ok)),
        new Promise(ok => chrome.developerPrivate.getExtensionsInfo({includeDisabled: true, includeTerminated: true}, ok))
    ]).then(([all, info]) => all.map(e => {
        const d = (info || []).find(i => i.id === e.id) || {};
        const why = Object.keys(d.disableReasons || {}).filter(k => d.disableReasons[k]);
        if (!e.enabled && e.disabledReason) why.push(e.disabledReason);
        return {id: e.id, state: e.enabled ? (d.state || 'ENABLED') : (d.state && d.state !== 'ENABLED' ? d.state : 'DISABLED'),
                reasons: [...new Set(why)]};
    }))""")
    return {i["id"]: (i["state"], i["reasons"]) for i in infos or []}


def check_extensions(cdp, ids, seconds):
    """1. all three extensions on, and Meerkat's and uBlock Origin's backgrounds running."""
    def running():
        targets = cdp.call("Target.getTargets")["targetInfos"]
        sw = next((t for t in targets if t["type"] == "service_worker"
                   and t["url"].startswith(f"chrome-extension://{ids['meerkat']}/")), None)
        bg = next((t for t in targets if t["type"] == "background_page"
                   and t["url"].startswith(f"chrome-extension://{UBO_ID}/")), None)
        return (sw, bg) if sw and bg else None
    try:
        found = _wait_for("", running, seconds)
    except Failed:
        found = None
    states = extension_states(cdp, ids)
    for key in ("meerkat", "look", "ublock", *(["menu"] if "menu" in ids else [])):
        ext_id = UBO_ID if key == "ublock" else ids[key]
        state, reasons = states.get(ext_id, (None, []))
        if state is None:
            raise Failed(f"{NAMES[key]} isn't loaded by this engine")
        if state != "ENABLED":
            why = f" ({', '.join(reasons)})" if reasons else ""
            raise Failed(f"{NAMES[key]} is switched off by this engine{why}")
    if not found:
        raise Failed("uBlock Origin or Meerkat's own extension doesn't start on this engine")
    return found


def check_ublock(cdp, sw_target, policies, ublock_dir, seconds):
    """2. the bridge answers, uBlock Origin has its filters ready, DadsFam's lists are on, and the test's own page isn't
    on its trusted list. At a first start uBlock Origin restarts once to take DadsFam's policy (see dadsfam-bridge.js),
    so it is asked until all is right or the time is up."""
    session = cdp.attach(sw_target["targetId"])
    ask = (f"chrome.runtime.sendMessage({json.dumps(UBO_ID)}, "
           f"{{what: 'selftest', urls: [{json.dumps(TEST_ORIGIN + '/')}]}}).catch(e => ({{ok: false, error: String(e)}}))")
    wanted = (((policies.get("3rdparty") or {}).get("extensions") or {}).get(UBO_ID) or {}).get("toOverwrite", {}) \
        .get("filterLists") or []
    try:
        with open(os.path.join(ublock_dir, "assets", "assets.json"), encoding="utf-8") as f:
            known = set(json.load(f)) | {"user-filters"}
    except (OSError, ValueError):
        known = set(wanted)
    wanted = set(wanted) & known
    end = time.monotonic() + seconds
    answer = None
    while True:
        try:
            r = cdp.evaluate(session, ask)
        except RuntimeError:
            r = None
        if r and r.get("ok") and r.get("ready"):
            answer = r
            missing = sorted(wanted - set(r.get("lists") or []))
            filtered = r.get("trusted") == [False]
            if not missing and filtered:
                return r
        if time.monotonic() > end:
            break
        time.sleep(0.7)
    if not answer:
        raise Failed("uBlock Origin doesn't answer DadsFam Meerkat's Shield on this engine")
    if missing:
        raise Failed("Shield's settings for uBlock Origin weren't applied on this engine (lists missing: "
                     + ", ".join(missing[:5]) + ")")
    raise Failed("uBlock Origin lets the layer test's own page through on this engine (it is on its trusted list)")


def check_blocking(cdp, seconds):
    """3. a test page asks for three advert addresses; uBlock Origin must stop at least one of them."""
    html = ("<!doctype html><meta charset=utf-8><title>DadsFam Meerkat layer test</title>"
            + f"<script src='{ADVERTS[0]}'></script><script src='{ADVERTS[1]}'></script><img src='{ADVERTS[2]}'>")
    body = base64.b64encode(html.encode()).decode()
    _, session = cdp.open("about:blank")
    cdp.call("Network.enable", {}, session)
    cdp.call("Fetch.enable", {"patterns": [{"urlPattern": TEST_ORIGIN + "/*", "requestStage": "Request"}]}, session)
    end = time.monotonic() + seconds
    while True:
        cdp.take("Network.loadingFailed", session)
        cdp.take("Network.requestWillBeSent", session)
        cdp.post("Page.navigate", {"url": TEST_ORIGIN + "/"}, session)
        urls, failed, wait_end = {}, {}, time.monotonic() + 8
        while time.monotonic() < wait_end:
            cdp.pump(0.3)
            for e in cdp.take("Fetch.requestPaused", session):
                p = e["params"]
                if p["request"]["url"].startswith(TEST_ORIGIN):
                    cdp.call("Fetch.fulfillRequest", {"requestId": p["requestId"], "responseCode": 200, "body": body,
                                                      "responseHeaders": [{"name": "Content-Type", "value": "text/html"}]},
                             session)
                else:
                    cdp.call("Fetch.continueRequest", {"requestId": p["requestId"]}, session)
            for e in cdp.take("Network.requestWillBeSent", session):
                urls[e["params"]["requestId"]] = e["params"]["request"]["url"]
            for e in cdp.take("Network.loadingFailed", session):
                failed[e["params"]["requestId"]] = e["params"].get("errorText", "")
            done = {urls[r]: failed[r] for r in failed if urls.get(r) in ADVERTS}
            if len(done) == len(ADVERTS):
                break
        blocked = [u for u, why in done.items() if why == "net::ERR_BLOCKED_BY_CLIENT"]
        if blocked:
            return blocked
        if time.monotonic() > end:
            raise Failed("uBlock Origin is running but doesn't block adverts on this engine")
        time.sleep(1.5)


def policy_values(cdp):
    """The engine's own list of the policies it applies: {name: error or ""}."""
    _, session = cdp.open("chrome://policy")
    _ready_page(cdp, session, "!!(window.cr && window.cr.webUIListenerCallback) && typeof chrome.send === 'function'")
    values = cdp.evaluate(session, """new Promise((ok, no) => {
        const was = window.cr.webUIListenerCallback;
        window.cr.webUIListenerCallback = function (name, ...args) {
            if (name === 'policies-updated') ok(args);
            return was.call(this, name, ...args);
        };
        chrome.send('listenPoliciesUpdates');
        setTimeout(() => no(new Error('no policy values')), 8000);
    })""")
    return values


# The settings DadsFam Meerkat's safety rests on: Shield DNS, and the closed policy test page. If the engine refuses
# one of these, the engine isn't used. Other settings it refuses are written to the log (some are refused on purpose by
# the engine, for example the ones Windows keeps for company computers, or one that a newer setting replaces).
ESSENTIAL = ("DnsOverHttpsMode", "DnsOverHttpsTemplates", "PolicyTestPageEnabled")


def check_policies(cdp, policies, essential=ESSENTIAL):
    """4. DadsFam's policies are read by the engine, and the essential ones are applied without an error.
    Returns the other policies the engine refused, {name: its reason}."""
    args = policy_values(cdp)
    found = {}

    def walk(node):
        if isinstance(node, dict):
            pol = node.get("policies")
            if isinstance(pol, dict):
                for name, v in pol.items():
                    if isinstance(v, dict):
                        found.setdefault(name, v)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(args)
    wanted = sorted(n for n in policies if n != "3rdparty")
    missing = [n for n in wanted if n not in found]
    if missing and len(missing) == len(wanted):
        raise Failed("this engine doesn't read DadsFam's settings at all")
    if missing:
        raise Failed("this engine doesn't read some of DadsFam's settings: " + ", ".join(missing[:6])
                     + (" and more" if len(missing) > 6 else ""))

    def refused(name):
        v = found[name]
        why = str(v.get("error") or ("ignored" if v.get("ignored") else ""))
        over = re.search(r"overridden by (\w+)", why)
        if over and over.group(1) in found and not found[over.group(1)].get("error"):
            return ""          # a newer setting of DadsFam's own takes its place
        return why
    refusals = {n: refused(n) for n in wanted}
    refusals = {n: why for n, why in refusals.items() if why}
    bad = [n for n in essential if n in refusals]
    if bad:
        raise Failed("this engine refuses DadsFam's safety settings: " + ", ".join(
            f"{n} ({refusals[n][:120]})" for n in bad))
    return refusals


def check_test_page_closed(cdp):
    """5. chrome://policy/test, which could replace every policy, must not open."""
    _, session = cdp.open("chrome://policy/test")
    time.sleep(1.0)
    state = _ready_page(cdp, session, "1") and cdp.evaluate(session, """(() => {
        const all = [];
        const walk = root => { for (const e of root.querySelectorAll('*')) { all.push(e.tagName.toLowerCase());
            if (e.shadowRoot) walk(e.shadowRoot); } };
        walk(document);
        return {href: location.href, tags: [...new Set(all)].filter(t => t.includes('-'))};
    })()""")
    if any(t.startswith("policy-test") for t in state.get("tags", [])):
        raise Failed("this engine opens the policy test page, which could replace DadsFam's settings")
    return state


class PagesFailed(Failed):
    """All works but the engine's own pages with DadsFam's look on them."""


PAGES = "the engine's pages: "          # as in selftest.py
OWN_PAGES = ("chrome://settings/privacy", "chrome://history/", "chrome://bookmarks/", "chrome://downloads/",
             "chrome://extensions/", "chrome://password-manager/passwords")


def check_pages(cdp, seconds):
    """6. the main pages: each one's own parts are there and drawn, and our style sheet is in it."""
    ask = """(() => {
        const all = [];
        const walk = r => { for (const e of r.querySelectorAll('*')) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); } };
        walk(document);
        const seen = e => { const b = e.getBoundingClientRect(); return b.width > 20 && b.height > 10; };
        return document.readyState === 'complete' && {
            look: getComputedStyle(document.documentElement).getPropertyValue('--dadsfam-pages').trim(),
            app: !!document.body && [...document.body.children].some(e => e.shadowRoot && seen(e)),
            bar: all.some(e => e.localName === 'cr-toolbar' && e.shadowRoot && seen(e)),
            title: all.some(e => /^H[12]$/.test(e.tagName) && e.textContent.trim() && seen(e))};
    })()"""
    pages = []
    for url in OWN_PAGES:
        _, session = cdp.open("about:blank")
        cdp.call("Runtime.enable", {}, session)
        cdp.post("Page.navigate", {"url": url}, session)
        pages.append((url, session))
    end = time.monotonic() + seconds
    for url, session in pages:
        while True:
            try:
                found = cdp.evaluate(session, ask) or {}
            except RuntimeError:
                found = {}
            if found.get("app") and found.get("bar") and found.get("title") and found.get("look") == "1":
                break
            if time.monotonic() > end:
                what = "it isn't drawn" if not (found.get("app") and found.get("bar") and found.get("title")) \
                    else "it has no DadsFam look"
                raise PagesFailed(f"{PAGES}{url} doesn't work with DadsFam's look ({what})")
            time.sleep(0.3)
        for e in cdp.take("Runtime.exceptionThrown", session):
            d = e["params"]["exceptionDetails"]
            words = str((d.get("exception") or {}).get("description") or d.get("text") or "")
            if "SyntaxError" in words or "CSSStyleSheet" in words:      # what a style put in wrongly would give
                raise PagesFailed(f"{PAGES}{url} has a script error ({words[:120]})")
    return len(pages)


class TopFailed(Failed):
    """All works but DadsFam's top bar."""


TOP = "DadsFam's top bar: "             # as in selftest.py
_BAR = "document.querySelector('toolbar-app').shadowRoot"
_ADDRESS = (_BAR + ".querySelector('location-bar').shadowRoot.querySelector('readonly-omnibox').shadowRoot"
            ".querySelector('cr-searchbox-input').shadowRoot.querySelector('input')")


def check_top(cdp, menu_id, shield_id, seconds):
    """7. the top bar: drawn with DadsFam's look and all its parts, has the Shield's button with its words (its number is
    made from them), shows the address of the tab, takes typing, goes back, and opens DadsFam's menu. (Whether Enter opens what was typed can't be asked of an engine without a window: the list
    under the address bar, which does it, isn't shown there. DadsFam tries that with every release.)"""
    end = time.monotonic() + seconds

    def until(what, test, atmost=12):
        try:
            return _wait_for(f"{TOP}{what}", test, max(1.0, min(atmost, end - time.monotonic())), every=0.2)
        except Failed as e:
            raise TopFailed(str(e)) from None

    def target(part):
        found = cdp.call("Target.getTargets", {"filter": [{}]})["targetInfos"]
        return next((t for t in found if part in t["url"] and t["type"] != "tab"), None)

    def click(session, element):
        x, y = cdp.evaluate(session, f"(() => {{ const b = ({element}).getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; }})()")
        for kind in ("mousePressed", "mouseReleased"):
            cdp.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1}, session)

    bar = cdp.attach(until("this engine has no toolbar page", lambda: target("chrome://webui-toolbar.top-chrome"))["targetId"])
    until("it isn't drawn", lambda: cdp.evaluate(bar, f"""(() => {{
        const bar = {_BAR}, wide = n => bar.querySelector(n)?.getBoundingClientRect().width || 0;
        return getComputedStyle(bar.host).getPropertyValue('--dadsfam-top').trim() === '1' && wide('#back') > 20
            && wide('#reload') > 20 && wide('location-bar') > 100 && wide('app-menu-button') > 20;
    }})()"""))
    until("the Shield's button isn't there with its words", lambda: cdp.evaluate(bar, f"""[...{_BAR}
        .querySelector('webui-toolbar-extensions').shadowRoot.querySelectorAll('webui-toolbar-extension')].some(e =>
            (e.state.id.extensionId ?? e.state.id) === {json.dumps(shield_id)}
            && (e.state.tooltip || e.state.accessibleName || '').startsWith('Shield'))"""))
    tab, page = cdp.open("chrome://version/")
    _ready_page(cdp, page)
    address = lambda: str(cdp.evaluate(bar, _ADDRESS + ".value"))  # noqa: E731
    until("it doesn't show the address", lambda: "version" in address())
    cdp.call("Page.navigate", {"url": "chrome://policy/"}, page)
    until("it doesn't show the next address", lambda: "policy" in address())
    until("there is no way back", lambda: cdp.evaluate(bar, f"!{_BAR}.querySelector('#back').shadowRoot.querySelector('[disabled]')"))
    click(bar, _BAR + ".querySelector('#back')")
    until("back doesn't go back", lambda: "version" in address() and any(
        t["targetId"] == tab and "version" in t["url"] for t in cdp.call("Target.getTargets")["targetInfos"]))
    click(bar, _ADDRESS)
    cdp.call("Input.insertText", {"text": "dadsfam"}, bar)
    until("it doesn't take typing", lambda: "dadsfam" in address())
    menu = f"chrome-extension://{menu_id}/menu.html"
    for tries in range(3):                 # the first click can be the one that ends the typing
        click(bar, _BAR + ".querySelector('app-menu-button')")
        try:
            shown = _wait_for("", lambda: target(menu), 3)
            break
        except Failed:
            shown = None
    if not shown:
        raise TopFailed(f"{TOP}its menu button doesn't open DadsFam's menu")
    inside = cdp.attach(shown["targetId"])
    until("DadsFam's menu is empty", lambda: cdp.evaluate(inside, "document.querySelectorAll('main button').length >= 10"))
    return True


# ---------------------------------------------------------------------------------------------- the whole test

def _start(cmd, log, env, prefix=()):
    """Starts the engine with a pipe each way for its debugging connection: (the process, a CDP on the pipes). On Linux
    the engine reads fd 3 and writes fd 4 (a small shell puts the pipes there); on Windows it is given the two pipes'
    handles, and only those (and its output) are passed on to it."""
    to_engine_r, to_engine_w = os.pipe()
    from_engine_r, from_engine_w = os.pipe()
    try:
        if WINDOWS:
            import msvcrt
            h_in, h_out = msvcrt.get_osfhandle(to_engine_r), msvcrt.get_osfhandle(from_engine_w)
            os.set_handle_inheritable(h_in, True)
            os.set_handle_inheritable(h_out, True)
            info = subprocess.STARTUPINFO()
            info.lpAttributeList = {"handle_list": [h_in, h_out]}
            proc = subprocess.Popen(cmd + ["--remote-debugging-pipe", f"--remote-debugging-io-pipes={h_in},{h_out}"],
                                    stdout=log, stderr=log, stdin=subprocess.DEVNULL, env=env, close_fds=True,
                                    startupinfo=info, creationflags=0x08000000)
        else:
            import fcntl
            # numbers above 9 first, so that putting them at 3 and 4 can't overwrite one of them; bash (which both
            # packages need) moves them, as /bin/sh may be dash, which takes only one-digit numbers there
            high = [fcntl.fcntl(fd, fcntl.F_DUPFD, 10) for fd in (to_engine_r, from_engine_w)]
            try:
                shell = 'r=$1 w=$2; shift 2; exec 3<&"$r" 4>&"$w" {r}<&- {w}>&- && exec "$@"'
                proc = subprocess.Popen([*prefix, BASH, "-c", shell, "dadsfam-meerkat-test", str(high[0]), str(high[1]),
                                         *cmd, "--remote-debugging-pipe"],
                                        stdout=log, stderr=log, stdin=subprocess.DEVNULL, env=env,
                                        pass_fds=tuple(high), start_new_session=True)
            finally:
                for fd in high:
                    os.close(fd)
    except BaseException:
        for fd in (to_engine_r, to_engine_w, from_engine_r, from_engine_w):
            os.close(fd)
        raise
    os.close(to_engine_r)
    os.close(from_engine_w)
    return proc, CDP(from_engine_r, to_engine_w)


def _stop(proc, wait=8):
    """Lets the engine finish closing by itself (it was asked to; a signal in the middle of that would make it write a
    crash report), then makes sure it and its helpers are gone."""
    try:
        proc.wait(wait)
    except subprocess.TimeoutExpired:
        pass
    try:
        if WINDOWS:
            if proc.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                               creationflags=0x08000000)
        else:
            # the engine's own helpers (its zygote, the GPU process) live in its process group, also after it ended
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                time.sleep(0.3)
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
        proc.wait(10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _no_network():
    """Linux: a network namespace of the engine's own (nothing but a loopback that is down), in a user namespace where
    this person keeps their own user number. [] where that can't be made."""
    if WINDOWS:
        return []
    unshare = shutil.which("unshare")
    if not unshare:
        return []
    prefix = [unshare, "--map-current-user", "--net"]
    try:
        ok = subprocess.run(prefix + ["true"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    return prefix if ok else []


BASH = "/bin/bash"
POLICY_DIR = "/etc/dadsfam-meerkat"        # the engine's policy place on Linux (brand.PATHS)
OWN = "dadsfam-meerkat.json"
# Run as "root" of a user namespace of its own (only there, and only to bind the folder), then, in a user namespace
# inside that one, as the person's own user number again, with no capabilities: the engine's sandbox works as usual.
_ISOLATE = ('f=$1 u=$2 g=$3 x=$4; shift 4; mount --bind "$f" ' + POLICY_DIR + ' || exit 97; '
            'exec "$x" --map-user="$u" --map-group="$g" -- "$@"')


class Isolation:
    """Linux: the start test's own namespaces. No network, and the engine's policy place (/etc/dadsfam-meerkat) is a
    folder of the test's own that holds only DadsFam's managed and recommended files, bound over it in a mount
    namespace nobody else sees. An administrator's own policy files there (local.json: DevTools or chrome:// pages
    switched off, Shield DNS off) then can't make an engine fail the test; the browser itself still reads them.
    .prefix is None where this can't be set up (no unprivileged user namespaces, an unshare older than util-linux
    2.38, no policy place): the test then runs as before, with what is in /etc/dadsfam-meerkat, and
    admin_files() names what an administrator added there."""

    def __init__(self, layer_dir):
        self.prefix, self.folder = None, None
        unshare = shutil.which("unshare")
        if WINDOWS or not unshare or not os.path.isdir(POLICY_DIR) or not os.path.isfile(BASH):
            return
        self.folder = tempfile.mkdtemp(prefix="dadsfam-meerkat-policies-")
        try:
            for level in ("managed", "recommended"):
                os.makedirs(os.path.join(self.folder, level))
                src = os.path.join(layer_dir, "policies", level, OWN)
                if os.path.isfile(src):
                    shutil.copyfile(src, os.path.join(self.folder, level, OWN))
                    os.chmod(os.path.join(self.folder, level, OWN), 0o644)
            os.chmod(self.folder, 0o755)
            prefix = [unshare, "--map-root-user", "--mount", "--net", "--", BASH, "-c", _ISOLATE,
                      "dadsfam-meerkat-test", self.folder, str(os.getuid()), str(os.getgid()), unshare]
            probe = 'test "$(id -u)" = "$1" && test -f ' + POLICY_DIR + '/managed/' + OWN + ' && test "$(ls -A ' \
                    + POLICY_DIR + '/managed)" = ' + OWN
            r = subprocess.run(prefix + [BASH, "-c", probe, "probe", str(os.getuid())], capture_output=True,
                               timeout=15, stdin=subprocess.DEVNULL)
            if r.returncode == 0:
                self.prefix = prefix
        except (OSError, subprocess.SubprocessError):
            pass
        if self.prefix is None:
            self.close()

    def close(self):
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def admin_files(layer_dir):
    """What an administrator put in the engine's policy place, besides DadsFam's own files (or DadsFam's own file,
    changed): files on Linux, DadsFam's policy key under HKEY_LOCAL_MACHINE on Windows (it wins over the person's)."""
    if WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\DadsFam\\Meerkat\\P"):
                return ["HKEY_LOCAL_MACHINE\\SOFTWARE\\DadsFam\\Meerkat\\P"]
        except OSError:
            return []
    out = []
    for level in ("managed", "recommended"):
        d = os.path.join(POLICY_DIR, level)
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            path = os.path.join(d, n)
            if n == OWN:
                try:
                    with open(path, "rb") as a, open(os.path.join(layer_dir, "policies", level, OWN), "rb") as b:
                        if a.read(1 << 20) == b.read(1 << 20):
                            continue
                except OSError:
                    pass
            out.append(path)
    return out


def read_policies(*files):
    """The policies DadsFam sets, from its policy files (managed and recommended): {name: value}."""
    out = {}
    for path in files:
        if path and os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                out.update(json.load(f))
    return out


def check(exe, extensions, ids, policies, first_prefs=None, extra=(), timeout=90, probe=None, essential=ESSENTIAL,
          prefix=None, pages=False, top=None):
    """(True, "n.n s") when DadsFam's layer works on the engine at exe, else (False, the reason in plain words).
    extensions: {"meerkat": folder, "look": folder, "ublock": folder}; ids: {"meerkat": id, "look": id};
    policies: {name: value} as DadsFam sets them (see read_policies); first_prefs: the Preferences a new profile starts
    with (already filled in), or None. probe, if given, is called with what was found (for the log and DadsFam's
    tests): uBlock Origin's answer, the advert addresses it stopped, the policies the engine refused that aren't
    essential, and where the policy test page went. essential: the policies that must be applied without an error.
    prefix: what the engine is started inside (Isolation.prefix); by default a network namespace of its own.
    pages: DadsFam's look is on the engine's own pages, so they are looked at too (last: a reason that starts with
    PAGES means that everything else works).
    top: the engine's switches for DadsFam's top bar, when that is on it: then its main menu is loaded too
    (extensions["menu"], ids["menu"]) and the bar is tried, before the pages (a reason that starts with TOP)."""
    started = time.monotonic()
    profile = tempfile.mkdtemp(prefix="dadsfam-meerkat-layertest-")
    proc = cdp = None
    log_path = os.path.join(profile, "engine.log")
    try:
        if first_prefs:
            os.makedirs(os.path.join(profile, "Default"))
            shutil.copyfile(first_prefs, os.path.join(profile, "Default", "Preferences"))
        cmd = [exe, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               "--disable-background-networking", "--disable-component-update", "--disable-sync", "--no-pings",
               f"--user-data-dir={profile}", "--host-resolver-rules=MAP * ~NOTFOUND",
               "--load-extension=" + ",".join(extensions[k] for k in ("meerkat", "look", "ublock", *(["menu"] if top else []))),
               *([f"--enable-features={top}"] if top else []), *extra, "about:blank"]
        # crash reports, if any, go in the throwaway profile (Linux: Chromium's config folder), never ~/.config/chromium
        env = dict(os.environ, CHROME_CONFIG_HOME=profile)
        with open(log_path, "wb") as log:
            proc, cdp = _start(cmd, log, env, _no_network() if prefix is None else prefix)

        def answers():
            if proc.poll() is not None:
                raise Failed(f"the engine stopped as soon as it started (exit {proc.returncode})")
            try:
                return cdp.call("Browser.getVersion", timeout=2)
            except Failed:
                if proc.poll() is not None:
                    raise Failed(f"the engine stopped as soon as it started (exit {proc.returncode})") from None
                return None
        _wait_for("the engine didn't start its test connection", answers, 30, every=0.25)
        left = lambda: max(5.0, timeout - (time.monotonic() - started))  # noqa: E731
        sw, _ = check_extensions(cdp, ids, min(30, left()))
        answer = check_ublock(cdp, sw, policies, extensions["ublock"], min(30, left()))
        blocked = check_blocking(cdp, min(25, left()))
        refused = check_policies(cdp, policies, essential)
        page = check_test_page_closed(cdp)
        if probe:
            probe({"ublock": answer, "blocked": blocked, "refused_policies": refused, "test_page": page})
        if top:
            try:
                check_top(cdp, ids["menu"], ids["meerkat"], 40)
            except TopFailed:
                raise
            except (Failed, RuntimeError) as e:
                raise TopFailed(f"{TOP}{e}") from None
        if pages:
            try:
                check_pages(cdp, 25)
            except PagesFailed:
                raise
            except (Failed, RuntimeError) as e:
                raise PagesFailed(f"{PAGES}{e}") from None
        return True, f"{time.monotonic() - started:.1f} s"
    except Failed as e:
        return False, str(e)
    except (OSError, RuntimeError, ValueError, KeyError) as e:
        return False, f"the layer test couldn't run ({type(e).__name__}: {str(e)[:160]})"
    finally:
        if cdp:
            try:
                cdp.call("Browser.close", timeout=5)
            except (Failed, RuntimeError, OSError):
                pass
            cdp.close()
        if proc:
            _stop(proc)
        shutil.rmtree(profile, ignore_errors=True)
