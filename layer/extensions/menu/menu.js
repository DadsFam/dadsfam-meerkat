/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* DadsFam Meerkat's main menu. The menu button of the engine's own top bar opens it (layer/pages/top.js). It keeps
 * nothing, sends nothing and has no rights on websites: it only opens the browser's own pages, and shows the bookmarks
 * and history that the browser keeps. The engine's own menu stays one right click (or Alt+F) away, and is the menu in
 * private windows, where this one isn't let in. */

const MEERKAT = "chrome-extension://@MEERKAT_ID@/";
// the sizes of the engine's own zoom
const SIZES = [.25, .33, .5, .67, .75, .8, .9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3, 4, 5];
const RECENT = 12, LONGEST = 300;       // pages in the history list, lines of a folder of bookmarks
const menu = document.getElementById("menu");

/* ---------------------------------------------------------------- the pieces */

function make(name, cls, ...inside) {
  const e = document.createElement(name);
  if (cls) e.className = cls;
  e.append(...inside.filter(x => x != null));
  return e;
}

function icon(name, cls = "") {
  const e = make("i", `i ${cls}`.trim());
  e.style.setProperty("--i", `url(icons/${name}.svg)`);
  return e;
}

function button(cls, press, ...inside) {
  const b = make("button", cls, ...inside);
  b.type = "button";
  b.addEventListener("click", press);
  return b;
}

/** A line of the menu: a picture, words, and its keys or an arrow when it opens a list. */
const row = (picture, words, press, keys = "") =>
  button("row", press, typeof picture == "string" ? icon(picture) : picture, make("span", "", words), keys ? make("kbd", "", keys) : null);

function list(picture, words, press) {
  const b = row(picture, words, press);
  b.append(icon("chevron-right", "more"));
  b.dataset.list = "";
  return b;
}

function round(name, words, press) {
  const b = button("round", press, icon(name));
  b.title = words;
  b.setAttribute("aria-label", words);
  return b;
}

const tile = (name, words, press, cls = "") => button(cls, press, icon(name), words);

function siteIcon(url) {
  const img = make("img");
  img.alt = "";
  img.src = chrome.runtime.getURL(`/_favicon/?pageUrl=${encodeURIComponent(url)}&size=32`);
  return img;
}

function show(...lines) {
  menu.replaceChildren(...lines.filter(x => x != null));
  scrollTo(0, 0);
  menu.focus({ preventScroll: true });
}

function heading(words, back) {
  const b = round("back", "Back", back);
  b.dataset.back = "";
  return make("div", "top", b, make("span", "", words));
}

/* ---------------------------------------------------------------- opening things */

const currentTab = async () => (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
const isNewTab = tab => /^chrome:\/\/newtab\b|\/start\.html$/.test(tab?.pendingUrl || tab?.url || "");

/** One of the browser's own pages: the tab that shows it already, the empty tab in front, or a tab next to this one. */
async function page(url) {
  const tabs = await chrome.tabs.query({ currentWindow: true });
  const there = tabs.find(t => t.url && t.url.replace(/[?#].*$/, "").replace(/\/$/, "") == url.replace(/\/$/, ""));
  const now = tabs.find(t => t.active);
  if (there) await chrome.tabs.update(there.id, { active: true });
  else if (isNewTab(now)) await chrome.tabs.update(now.id, { url });
  else await chrome.tabs.create({ url, index: now ? now.index + 1 : undefined });
  close();
}

/** A bookmark or a page from the history, in this tab; with Ctrl or the middle button in a new one. */
function site(url, words) {
  const visit = async event => {
    const aside = event.ctrlKey || event.metaKey || event.button == 1;
    const now = await currentTab();
    if (aside) await chrome.tabs.create({ url, active: false, index: now ? now.index + 1 : undefined });
    else {
      await chrome.tabs.update(now.id, { url });
      close();
    }
  };
  const b = row(siteIcon(url), words || url, visit);
  b.title = words ? `${words}\n${url}` : url;
  b.addEventListener("auxclick", event => { if (event.button == 1) visit(event); });
  return b;
}

const newWindow = incognito => chrome.windows.create({ incognito }).then(() => close());

/* ---------------------------------------------------------------- the first page */

async function pageSize(tab) {
  const now = button("now", () => set(0));
  now.title = "Back to the usual size";
  const say = size => { now.textContent = `${Math.round(size * 100)}%`; };
  const read = () => chrome.tabs.getZoom(tab.id);
  const set = async size => {
    await chrome.tabs.setZoom(tab.id, size).catch(() => {});       // 0 is the usual size
    say(await read());
  };
  say(await read().catch(() => 1));
  const smaller = async () => { const at = await read(); set(SIZES.findLast(s => s < at - .005) ?? SIZES[0]); };
  const bigger = async () => { const at = await read(); set(SIZES.find(s => s > at + .005) ?? SIZES.at(-1)); };
  const full = async () => {
    const w = await chrome.windows.getCurrent();
    await chrome.windows.update(w.id, { state: w.state == "fullscreen" ? "normal" : "fullscreen" });
    close();
  };
  return make("div", "size", icon("search"), make("span", "", "Page size"),
    make("div", "set", round("minus", "Smaller", smaller), now, round("plus", "Bigger", bigger)), round("full", "Full screen (F11)", full));
}

/** Prints the page in front, the way its own print button would. */
async function print(tab) {
  await Promise.race([
    chrome.scripting.executeScript({ target: { tabId: tab.id }, func: () => { setTimeout(() => window.print(), 50); } }),
    new Promise(done => setTimeout(done, 400)),
  ]).catch(() => {});
  close();
}

/** Closes the window. With one window open that closes DadsFam Meerkat. With more it says "this window": closing them
 *  one after the other would leave only the last one's tabs for "open where I left off". */
async function closing() {
  const windows = await chrome.windows.getAll();
  return row("power", windows.length > 1 ? "Close this window" : "Close Meerkat",
    async () => chrome.windows.remove((await chrome.windows.getCurrent()).id));
}

async function first() {
  const tab = await currentTab();
  const logo = make("img");
  logo.src = "img/meerkat-48.png";
  logo.alt = "";
  show(
    make("div", "head", logo, make("div", "", make("b", "", "DadsFam Meerkat"), make("small", "", "Main menu")),
      round("settings", "Settings", () => page("chrome://settings/"))),
    make("div", "tiles",
      tile("plus", "New tab", () => chrome.tabs.create({}).then(() => close()), "main"),
      tile("window", "New window", () => newWindow(false)),
      tile("ghost", "Private window", () => newWindow(true))),
    list("bookmarks", "Bookmarks", () => bookmarks()),
    list("history", "History", () => history()),
    row("download", "Downloads", () => page("chrome://downloads/"), "Ctrl+J"),
    row("key", "Passwords", () => page("chrome://password-manager/passwords")),
    row("puzzle", "Extensions", () => page("chrome://extensions/")),
    make("hr"),
    tab ? await pageSize(tab) : null,
    tab && /^(https?|file):/.test(tab.url || "") ? row("print", "Print this page", () => print(tab), "Ctrl+P") : null,
    row("trash", "Clear browsing data", () => page("chrome://settings/clearBrowserData"), "Ctrl+Shift+Del"),
    make("hr"),
    row("settings", "Settings", () => page("chrome://settings/")),
    list("shield-check", "Safety and more", () => more()),
    await closing());
}

/* ---------------------------------------------------------------- the lists */

async function bookmarks(folder = null, words = "Bookmarks", back = first) {
  const here = () => bookmarks(folder, words, back);
  const inside = await chrome.bookmarks.getChildren(folder || "0");
  const lines = inside.slice(0, LONGEST).flatMap(b => {
    if (!b.url) return [list("folder", b.title || "Folder", () => bookmarks(b.id, b.title || "Folder", here))];
    return /^javascript:/i.test(b.url) ? [] : [site(b.url, b.title)];       // small programs work from the bookmarks bar
  });
  const tab = folder ? null : await currentTab();
  const kept = tab && /^(https?|file):/.test(tab.url || "") ? await chrome.bookmarks.search({ url: tab.url }).catch(() => []) : null;
  show(heading(words, back),
    kept && !kept.length ? row("plus", "Bookmark this page", async () => {
      await chrome.bookmarks.create({ parentId: "1", title: tab.title || tab.url, url: tab.url });       // the bookmarks bar
      here();
    }) : null,
    folder ? null : row("pencil", "Arrange bookmarks", () => page("chrome://bookmarks/"), "Ctrl+Shift+O"),
    folder ? null : make("hr"),
    ...lines,
    lines.length ? null : make("p", "note", "Nothing here yet."),
    inside.length > LONGEST ? make("p", "note", "The rest is under Arrange bookmarks.") : null);
}

async function history() {
  const [closed, pages] = await Promise.all([
    chrome.sessions.getRecentlyClosed({ maxResults: 1 }).catch(() => []),
    chrome.history.search({ text: "", startTime: 0, maxResults: RECENT * 4 }),
  ]);
  const sites = pages.filter(p => /^(https?|file):/.test(p.url)).slice(0, RECENT);      // not the browser's own pages
  show(heading("History", first),
    closed.length ? row("sync", closed[0].window ? "Reopen closed window" : "Reopen closed tab",
      () => chrome.sessions.restore().then(() => close()), "Ctrl+Shift+T") : null,
    row("history", "All history", () => page("chrome://history/"), "Ctrl+H"),
    make("hr"),
    ...sites.map(p => site(p.url, p.title)),
    sites.length ? null : make("p", "note", "Nothing here yet."));
}

function more() {
  show(heading("Safety and more", first),
    row("chart", "Shield report", () => page(MEERKAT + "report.html")),
    row("lock", "Safety settings", () => page(MEERKAT + "safety.html")),
    row("sync", "Bring your things over", () => page(MEERKAT + "import.html")),
    row("info", "About DadsFam Meerkat", () => page("chrome://settings/help")),
    make("p", "note", "Looking for something else? Right click the menu button, or press Alt+F, for the engine's own menu."));
}

/* ---------------------------------------------------------------- the keys */

addEventListener("keydown", event => {
  if (event.ctrlKey || event.altKey || event.metaKey) return;
  const all = [...menu.querySelectorAll("button")], at = all.indexOf(document.activeElement);
  const inTiles = document.activeElement?.closest(".tiles, .set, .size") != null;
  let to = null;
  switch (event.key) {
    case "ArrowDown": to = all[at < 0 ? 0 : (at + 1) % all.length]; break;
    case "ArrowUp": to = all[at < 0 ? all.length - 1 : (at - 1 + all.length) % all.length]; break;
    case "Home": to = all[0]; break;
    case "End": to = all.at(-1); break;
    case "ArrowRight":
      if (inTiles) to = all[(at + 1) % all.length];
      else if (document.activeElement?.dataset.list != null) document.activeElement.click();
      else return;
      break;
    case "ArrowLeft":
      if (inTiles) to = all[(at - 1 + all.length) % all.length];
      else if (menu.querySelector("[data-back]")) menu.querySelector("[data-back]").click();
      else return;
      break;
    default: return;
  }
  event.preventDefault();
  to?.focus({ focusVisible: true });
});

first();
