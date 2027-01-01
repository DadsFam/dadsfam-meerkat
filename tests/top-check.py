#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam's top bar and main menu in a real window, with a real mouse and keyboard (tests/top-run.sh starts it on a
private screen):

    python3 -I tests/top-check.py LAUNCHER PROFILE TEST_PORT OUT [SWITCH ...]

What the start test on people's computers (layercheck.check_top) can't try without a window, and every line of the menu:
an address typed and opened with Enter, back, forward, reload and home; the menu opens and closes on its button without
moving the address bar, takes the keys, and each of its lines does what it says; a right click, Alt+F and private windows
have the engine's own menu; a download shows in the bar; and "--classic-top" gives the engine's own bar for one start.
SWITCH: more switches for the browser (--force-device-scale-factor=2, for example).
Prints one line per check, writes pictures and OUT/top-check.json. Exit 0 when every check passes."""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdp  # noqa: E402

LAUNCHER, PROFILE, TEST_PORT, OUT, MORE = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5:]
DBG = 9361
BAR = "document.querySelector('toolbar-app').shadowRoot"
# all the words in the bar, those for screen readers included
EVERYTHING = """(() => { const all = [], walk = n => { for (const e of n.querySelectorAll('*')) {
    all.push(e.tagName, e.getAttribute('aria-label') || '', e.tooltip || ''); if (e.shadowRoot) walk(e.shadowRoot); } };
    walk(document); return all.filter(x => x).join(' '); })()"""
results = []


def check(what, ok, detail=""):
    results.append({"test": what, "ok": bool(ok), "detail": str(detail)})
    print(f"{'PASS' if ok else 'FAIL'}  top bar: {what}  {detail if not ok else ''}", flush=True)
    return bool(ok)


class Browser:
    """The running browser over its debugging port: every page, the toolbar and the menu's window included."""

    def __init__(self):
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{DBG}/json/version", timeout=10) as r:
            s, rest = cdp.connect(json.load(r)["webSocketDebuggerUrl"])
        self.s, self.reader, self.n = s, cdp.Reader(s, rest), 0
        self.only = None                    # the bar of this window, when there are more

    def call(self, method, params=None, session=None):
        self.n += 1
        cdp.send(self.s, json.dumps({"id": self.n, "method": method, "params": params or {}, **({"sessionId": session} if session else {})}))
        while True:
            m = json.loads(self.reader.message())
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"].get("message"))
                return m["result"]

    def targets(self, part=""):
        return [t for t in self.call("Target.getTargets", {"filter": [{}]})["targetInfos"] if part in t["url"] and t["type"] != "tab"]

    def ask(self, part, expression):
        """JavaScript in the page (or worker) whose address has `part` in it."""
        found = self.targets(part)
        if part == "webui-toolbar" and self.only:
            found = [x for x in found if x["targetId"] == self.only]
        if not found:
            raise RuntimeError(f"nothing with {part} is open")
        session = self.call("Target.attachToTarget", {"targetId": found[0]["targetId"], "flatten": True})["sessionId"]
        try:
            r = self.call("Runtime.evaluate", {"expression": expression, "awaitPromise": True, "returnByValue": True, "userGesture": True}, session)
        finally:
            try:
                self.call("Target.detachFromTarget", {"sessionId": session})
            except RuntimeError:
                pass
        if "exceptionDetails" in r:
            raise RuntimeError(json.dumps(r["exceptionDetails"])[:300])
        return r["result"].get("value")


def until(test, seconds=6):
    end = time.monotonic() + seconds
    while True:
        try:
            got = test()
        except (RuntimeError, EOFError, StopIteration):       # the page is just going or coming
            got = None
        if got or time.monotonic() > end:
            return got
        time.sleep(0.15)


def keys(*names):
    subprocess.run(["xdotool", "key", "--clearmodifiers", *names], check=True)
    time.sleep(0.35)


def words(text):
    subprocess.run(["xdotool", "type", "--delay", "15", text], check=True)
    time.sleep(0.35)


def mouse(x, y, button=1):
    subprocess.run(["xdotool", "mousemove", str(round(x)), str(round(y))], check=True)
    time.sleep(0.15)
    subprocess.run(["xdotool", "click", str(button)], check=True)
    time.sleep(0.35)


def picture(name):
    subprocess.run(["import", "-window", "root", os.path.join(OUT, name + ".png")], check=False)


def popups():
    """How many menus of the engine's own are up: X windows at the top, of a fair size, that no window manager looks
    after."""
    tree = subprocess.run(["xwininfo", "-root", "-children"], capture_output=True, text=True).stdout
    n = 0
    for line in tree.splitlines():
        if line.strip().startswith("0x"):
            i = subprocess.run(["xwininfo", "-id", line.split()[0]], capture_output=True, text=True).stdout
            size = [int(x.split(":")[1]) for x in i.splitlines() if x.strip().startswith(("Width:", "Height:"))]
            n += "Override Redirect State: yes" in i and "IsViewable" in i and len(size) == 2 and min(size) > 200
    return n


class Top:
    def __init__(self, b, ids):
        self.b, self.menu = b, f"chrome-extension://{ids['menu']}/menu.html"
        self.worker = f"chrome-extension://{ids['meerkat']}/background.js"
        self.scale = b.ask("webui-toolbar", "devicePixelRatio")
        self.find_bar()

    def find_bar(self):
        """Where the bar is on the screen: the page itself doesn't know, so the mouse is put on it and the page is asked
        where it saw it."""
        self.b.ask("webui-toolbar", "globalThis.sawMouse = null; addEventListener('mousemove', e => { globalThis.sawMouse = [e.clientX, e.clientY]; }, true)")
        self.corner = None
        for y in range(48, 80, 4):
            for x in (420, 424):
                subprocess.run(["xdotool", "mousemove", str(round(x * self.scale)), str(round(y * self.scale))], check=True)
                time.sleep(0.12)
            saw = self.b.ask("webui-toolbar", "globalThis.sawMouse")
            if saw:
                self.corner = 424 - saw[0], y - saw[1]
                return
        raise RuntimeError("the bar isn't where a mouse can find it")

    def place(self, selector):
        """The middle of a part of the bar on the screen, and its width."""
        x, y, w = self.b.ask("webui-toolbar", f"""(() => {{ const r = {BAR}.querySelector('{selector}').getBoundingClientRect();
            return [r.x + r.width / 2, r.y + r.height / 2, r.width]; }})()""")
        return (self.corner[0] + x) * self.scale, (self.corner[1] + y) * self.scale, w

    def click(self, selector, button=1):
        x, y, _ = self.place(selector)
        mouse(x, y, button)

    def tab(self):
        return self.b.ask(self.worker, "chrome.tabs.query({active: true, lastFocusedWindow: true}).then(t => ({url: t[0].pendingUrl || t[0].url, id: t[0].id, status: t[0].status}))")

    def at(self, part, seconds=8):
        return until(lambda: part in self.tab()["url"], seconds)

    def arrived(self, seconds=10):
        """The page in front is there, not only asked for. One that is still coming isn't in the history yet: back then
        counts from the page before it, on the engine's own bar too."""
        return until(lambda: self.b.ask(self.worker, "chrome.tabs.query({active: true, lastFocusedWindow: true}).then(t => !t[0].pendingUrl && t[0].status === 'complete')"), seconds)

    def tabs(self):
        return self.b.ask(self.worker, "chrome.tabs.query({}).then(t => t.length)")

    def windows(self):
        return self.b.ask(self.worker, "chrome.windows.getAll().then(w => w.length)")

    def shown(self):
        return bool(self.b.targets(self.menu))

    def open_menu(self):
        if self.shown():
            keys("Escape")
            until(lambda: not self.shown())
        self.click("app-menu-button")
        return until(lambda: self.shown() and self.b.ask(self.menu, "document.querySelectorAll('main button').length > 9"))

    def lines(self):
        return self.b.ask(self.menu, "[...document.querySelectorAll('main .row span, main .tiles button, main .note, main .top span')].map(e => e.textContent)")

    def press(self, *path, button=1, ctrl=False):
        """Opens the menu and clicks through it by its words, with the mouse."""
        if not self.open_menu():
            return False
        for word in path:
            find = f"""[...document.querySelectorAll('main button')].find(b => (b.querySelector('span')?.textContent ?? (b.title || b.textContent)) === {json.dumps(word)})"""
            if not until(lambda: self.b.ask(self.menu, f"!!{find}"), 4):
                return False
            time.sleep(0.25)                       # its small movement as it opens
            x, y = self.b.ask(self.menu, f"(() => {{ const e = {find}; e.scrollIntoView({{block: 'nearest'}}); const r = e.getBoundingClientRect(); return [screenX + r.x + r.width / 2, screenY + r.y + r.height / 2]; }})()")
            if ctrl:
                subprocess.run(["xdotool", "keydown", "ctrl"], check=True)
            mouse(x * self.scale, y * self.scale, button)
            if ctrl:
                subprocess.run(["xdotool", "keyup", "ctrl"], check=True)
        return True


def start(*more):
    os.makedirs(PROFILE, exist_ok=True)
    log = open(os.path.join(OUT, "browser.log"), "ab")
    p = subprocess.Popen([LAUNCHER, f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check", "--start-maximized",
                          f"--host-resolver-rules=MAP * 127.0.0.1:{TEST_PORT}, EXCLUDE localhost, EXCLUDE 127.0.0.1",
                          "--ignore-certificate-errors", "--no-proxy-server", f"--remote-debugging-port={DBG}", *MORE, *more], stdout=log, stderr=log)
    b = until(lambda: _connected(), 30)
    if not b:
        raise SystemExit("the browser didn't start")
    return p, b


def _connected():
    try:
        return Browser()
    except OSError:                          # not listening yet
        return None


def stop(p):
    p.terminate()
    try:
        p.wait(12)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def the_bar(t):
    page = f"http://127.0.0.1:{TEST_PORT}/"
    keys("ctrl+l")
    words(f"127.0.0.1:{TEST_PORT}/one")
    keys("Return")
    check("an address typed after Ctrl+L opens with Enter", t.at(page + "one"), t.tab())
    t.click("location-bar")
    words(f"127.0.0.1:{TEST_PORT}/two")
    keys("Return")
    check("an address typed after a click opens with Enter", t.at(page + "two"), t.tab())
    t.arrived()
    t.click("#back")
    check("back", t.at(page + "one"), t.tab())
    t.click("#forward")
    check("forward", t.at(page + "two"), t.tab())
    t.b.ask(page + "two", "globalThis.dadsfamMark = 1")
    t.click("#reload")
    check("reload", until(lambda: t.b.ask(page + "two", "globalThis.dadsfamMark === undefined")))
    # typing after Ctrl+L while the page before is still coming in replaces its address (layer/pages/top.js, 2)
    wrong = []
    for i in range(14):
        for key in ("ctrl+l", "F6") if i % 4 == 0 else ("ctrl+l",):
            next_ = f"next-{'abcdefghijklmn'[i]}{key[0].lower()}"        # no number at the end: the engine learns "1" as "127"
            now, late = f"slow/{i}{key[0]}-{150 + i * 97 % 1300}", 0.2 + i * 53 % 130 / 100
            keys(key)
            words(f"127.0.0.1:{TEST_PORT}/{now}")
            keys("Return")
            time.sleep(late)
            keys("ctrl+l")
            words(f"127.0.0.1:{TEST_PORT}/{next_}")
            keys("Return")
            if not until(lambda: t.tab()["url"] == page + next_, 4):
                wrong.append((key, now, round(late, 2), t.tab()["url"]))
                keys("Escape", "Escape")
    check("an address typed while another page comes in replaces that page's address", not wrong, wrong)
    if t.b.ask("webui-toolbar", f"!{BAR}.querySelector('#home').hidden"):
        t.click("#home")
        check("home", until(lambda: "newtab" in t.tab()["url"] or "start.html" in t.tab()["url"]), t.tab())
    picture("1-bar")


def the_menu(t):
    page = f"http://127.0.0.1:{TEST_PORT}/"
    keys("ctrl+l")
    words(f"127.0.0.1:{TEST_PORT}/menu-page")
    keys("Return")
    t.at("menu-page")
    before = t.place("location-bar")
    check("the menu button opens DadsFam's menu", t.open_menu(), t.b.targets("chrome-extension"))
    picture("2-menu")
    check("the address bar stays where it is while the menu is open", t.place("location-bar") == before, (before, t.place("location-bar")))
    room = t.b.ask(t.menu, "[document.documentElement.scrollHeight, innerHeight, document.documentElement.scrollWidth, innerWidth]")
    check("the whole menu shows, without scrolling", room[0] <= room[1] and room[2] <= room[3], room)
    broken = t.b.ask(t.menu, "Promise.all([...document.querySelectorAll('main .i')].map(e => fetch(e.style.getPropertyValue('--i').slice(4, -1)).then(r => r.ok ? '' : e.style.getPropertyValue('--i'), () => e.style.getPropertyValue('--i')))).then(a => a.filter(x => x))")
    check("all its pictures are there", broken == [], broken)
    t.click("app-menu-button")
    check("a second click on the button closes it", until(lambda: not t.shown(), 3))
    time.sleep(0.6)
    check("and it stays closed", not t.shown())
    t.open_menu()
    keys("Down", "Down", "Down", "Down", "Down")
    check("the arrow keys walk through it", t.b.ask(t.menu, "document.activeElement.textContent") == "Bookmarks", t.b.ask(t.menu, "document.activeElement.textContent"))
    keys("Right")
    check("the right arrow opens a list", until(lambda: t.b.ask(t.menu, "document.querySelector('.top span')?.textContent") == "Bookmarks"))
    keys("Left")
    check("the left arrow goes back", until(lambda: "New tab" in t.lines()))
    keys("Escape")
    check("Escape closes it", until(lambda: not t.shown(), 3))

    for words_, address in (("Downloads", "chrome://downloads"), ("Passwords", "chrome://password-manager"), ("Extensions", "chrome://extensions"),
                            ("Clear browsing data", "chrome://settings/clearBrowserData"), ("Settings", "chrome://settings")):
        check(f"menu: {words_}", t.press(words_) and t.at(address) and until(lambda: not t.shown(), 3), t.tab())
    n = t.tabs()
    check("a page of the browser that is open already isn't opened twice", t.press("Downloads") and t.at("chrome://downloads") and t.tabs() == n, (n, t.tabs()))
    for path, address in ((("Safety and more", "Shield report"), "report.html"), (("Safety and more", "Safety settings"), "safety.html"),
                          (("Safety and more", "Bring your things over"), "import.html"), (("Safety and more", "About DadsFam Meerkat"), "chrome://settings/help"),
                          (("Bookmarks", "Arrange bookmarks"), "chrome://bookmarks"), (("History", "All history"), "chrome://history")):
        check(f"menu: {', '.join(path)}", t.press(*path) and t.at(address), t.tab())
    check("DadsFam's own pages open from the menu", until(lambda: t.b.ask("report.html", "document.body.textContent.length > 50")))

    check("menu: New tab", t.press("New tab") and until(lambda: "newtab" in t.tab()["url"] or "start.html" in t.tab()["url"]), t.tab())
    n = t.tabs()
    check("a page opens in the empty tab in front", t.press("History", "All history") and t.at("chrome://history") and t.tabs() <= n, (n, t.tabs()))

    keys("ctrl+t")
    keys("ctrl+l")
    words(f"127.0.0.1:{TEST_PORT}/keep-me")
    keys("Return")
    t.at("keep-me")
    find = "chrome.runtime.id && 1"
    t.b.ask(t.worker, find)
    check("menu: Bookmark this page", t.press("Bookmarks", "Bookmark this page") and until(lambda: "Bookmark this page" not in t.lines() and "Bookmarks" in t.lines()), "")
    picture("3-bookmarks")
    keys("Escape")
    keys("ctrl+l")
    words(f"127.0.0.1:{TEST_PORT}/elsewhere")
    keys("Return")
    t.at("elsewhere")
    if t.open_menu():
        folder = t.b.ask(t.menu, "chrome.bookmarks.getChildren('0').then(f => f[0].title)")
        title = t.b.ask(t.menu, f"chrome.bookmarks.search({{url: '{page}keep-me'}}).then(b => b[0]?.title)")
        n = t.tabs()
        check("menu: a bookmark opens in this tab", title and t.press("Bookmarks", folder, title) and t.at("keep-me") and t.tabs() == n, (folder, title, t.tab()))
        check("menu: with Ctrl, a bookmark opens in a new tab", t.press("Bookmarks", folder, title, ctrl=True) and until(lambda: t.tabs() == n + 1), (n, t.tabs()))
        keys("Escape")
    keys("ctrl+t")
    keys("ctrl+l")
    words(f"127.0.0.1:{TEST_PORT}/closed-one")
    keys("Return")
    t.at("closed-one")
    time.sleep(1)
    keys("ctrl+w")
    until(lambda: "closed-one" not in t.tab()["url"])
    check("menu: History shows the last pages", t.open_menu() and t.press("History") and until(lambda: len(t.lines()) > 4), "")
    picture("4-history")
    check("menu: Reopen closed tab", t.press("History", "Reopen closed tab") and t.at("closed-one"), t.tab())

    zoom = lambda: t.b.ask(t.worker, "chrome.tabs.query({active: true, lastFocusedWindow: true}).then(t => chrome.tabs.getZoom(t[0].id))")  # noqa: E731
    check("menu: a bigger page", t.press("Bigger", "Bigger") is not None and until(lambda: abs(zoom() - 1.1) < 0.02 or abs(zoom() - 1.25) < 0.02), zoom())
    check("menu: a smaller page", t.press("Smaller") and until(lambda: zoom() < 1.2), zoom())
    check("menu: back to the usual size", t.press("Back to the usual size") and until(lambda: abs(zoom() - 1) < 0.01), zoom())
    check("menu: Print this page", t.press("Print this page") and until(lambda: t.b.targets("chrome://print"), 8))
    picture("5-print")
    keys("Escape")
    until(lambda: not t.b.targets("chrome://print"))
    state = lambda: t.b.ask(t.worker, "chrome.windows.getLastFocused().then(w => w.state)")  # noqa: E731
    check("menu: Full screen", t.press("Full screen (F11)") and until(lambda: state() == "fullscreen"), state())
    keys("F11")
    until(lambda: state() != "fullscreen")
    time.sleep(0.8)
    t.find_bar()                           # the window may have another place now


def the_shield(t):
    """The Shield's number beside its button (layer/pages/top.js, 2)."""
    number = f"""(() => {{ const e = [...{BAR}.querySelector('webui-toolbar-extensions').shadowRoot
        .querySelectorAll('webui-toolbar-extension')].find(e => (e.state.id.extensionId ?? e.state.id) === '{t.worker.split("/")[2]}');
        return [e.getAttribute('dadsfam-number'), e.getAttribute('dadsfam-colour'), getComputedStyle(e, '::after').content].join(' '); }})()"""
    address = f"http://127.0.0.1:{TEST_PORT}/"
    keys("ctrl+t")
    time.sleep(1)
    words(address)
    keys("Return")
    t.at(address)
    check("the Shield's button shows how many things it stopped", until(lambda: t.b.ask("webui-toolbar", number) == '17 on "17"', 12),
          t.b.ask("webui-toolbar", number))
    painted = "chrome.tabs.query({active: true}).then(([x]) => chrome.action.getBadgeText({tabId: x.id}))"
    check("the engine doesn't paint that number a second time", t.b.ask(t.worker, painted) == "")
    picture("5-shield")
    keys("ctrl+t")
    check("a tab with nothing stopped has no number", until(lambda: t.b.ask("webui-toolbar", number) == "  none"), t.b.ask("webui-toolbar", number))
    keys("ctrl+w", "ctrl+w")
    time.sleep(1)


def the_engines_menu(t):
    n = popups()
    t.click("app-menu-button", 3)
    check("a right click on the button opens the engine's own menu", until(lambda: popups() > n and not t.shown(), 4), (n, popups()))
    picture("6-engine-menu")
    keys("Escape")
    until(lambda: popups() == n, 3)
    keys("alt+f")
    check("Alt+F opens the engine's own menu", until(lambda: popups() > n and not t.shown(), 4), (n, popups()))
    keys("Escape")


def windows(t):
    n, old = t.windows(), {x["targetId"] for x in t.b.targets("webui-toolbar")}
    check("menu: New window", t.press("New window") and until(lambda: t.windows() == n + 1), (n, t.windows()))
    time.sleep(1.5)
    t.b.only = until(lambda: next(x["targetId"] for x in t.b.targets("webui-toolbar") if x["targetId"] not in old))
    t.find_bar()
    check("with two windows, the menu closes only the one in front", t.open_menu() and "Close this window" in t.lines() and
          t.press("Close this window") and until(lambda: t.windows() == n), (n, t.windows()))
    t.b.only = None
    time.sleep(0.8)
    t.find_bar()


def private(t):
    n, menus, old = t.windows(), popups(), {x["targetId"] for x in t.b.targets("webui-toolbar")}
    check("menu: Private window", t.press("Private window") and until(lambda: t.windows() == n + 1 or len(t.b.targets("webui-toolbar")) > 1), "")
    time.sleep(2)
    t.b.only = until(lambda: next(x["targetId"] for x in t.b.targets("webui-toolbar") if x["targetId"] not in old))
    t.find_bar()
    t.click("app-menu-button")
    check("a private window has the engine's own menu", until(lambda: popups() > menus and not t.shown(), 4), (menus, popups()))
    picture("7-private")
    keys("Escape")
    keys("ctrl+shift+w")
    t.b.only = None
    time.sleep(1)
    t.find_bar()


def download(t):
    keys("ctrl+l")
    words(f"127.0.0.1:{TEST_PORT}/download/dadsfam-test.zip")
    keys("Return")
    time.sleep(2.5)                        # it asks where to keep the file
    words(os.path.join(OUT, "kept"))         # the ending is there already
    keys("Return")
    check("a download is kept", until(lambda: os.path.exists(os.path.join(OUT, "kept.zip")), 8))
    check("and shows in the bar", until(lambda: "ownload" in str(t.b.ask("webui-toolbar", EVERYTHING))), "")
    picture("8-download")


def closing(t, p):
    check("menu: Close Meerkat", t.press("Close Meerkat") and _gone(p), "")


def _gone(p):
    try:
        p.wait(15)
        return True
    except subprocess.TimeoutExpired:
        return False


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(os.path.dirname(os.path.realpath(LAUNCHER)), "meerkat.json"), encoding="utf-8") as f:
        ids = json.load(f)["extensions"]
    p, b = start()
    try:
        until(lambda: b.targets("webui-toolbar") and b.targets(ids["meerkat"] + "/background.js"), 20)
        time.sleep(3)
        t = Top(b, ids)
        for part in (the_bar, the_shield, the_menu, the_engines_menu, download, windows, private):
            try:
                part(t)
            except (RuntimeError, EOFError, OSError, TypeError) as e:
                check(f"{part.__name__} ran to its end", False, f"{type(e).__name__}: {e}")
                picture(f"stopped-{part.__name__}")
        try:
            closing(t, p)
        except (RuntimeError, EOFError, OSError, TypeError) as e:
            check("closing", False, e)
    finally:
        if p.poll() is None:
            stop(p)
    p, b = start("--classic-top")
    try:
        time.sleep(4)
        check("--classic-top starts with the engine's own bar", not b.targets("webui-toolbar") and not b.targets(ids["menu"]))
        picture("9-classic")
    finally:
        stop(p)
    with open(os.path.join(OUT, "top-check.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
