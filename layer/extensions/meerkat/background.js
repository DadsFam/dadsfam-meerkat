/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* The Shield's counter. It counts only what was really stopped, tab by tab and day by day.
 *
 *  - uBlock Origin does the blocking. Every request it stops ends with the error net::ERR_BLOCKED_BY_CLIENT, and every
 *    script it swaps for a harmless stand-in is redirected to uBlock's own files. Both are counted.
 *  - A whole page that uBlock refuses to open (a scam or malware site) is counted as a scam stop.
 *  - Requests that fail because AdsOff Shield DNS answered "no such name" are counted too, but only for names that
 *    uBlock's lists block as a whole site, and a page that keeps failing in the same tab counts once: a mistyped
 *    address or a site that is down never counts.
 *  - What kind each block was (advert, tracker, social tracker, fingerprinter, cryptominer, scam site) comes from a table
 *    made from uBlock's own lists and DadsFam's short table of social networks (kinds.js, tools/kinds.py). A block none
 *    of them can name is counted as "other", never guessed.
 *
 * Nothing leaves the computer. Each day's numbers are kept for 92 days, and the names of what was stopped for 14 days;
 * the names of the sites themselves aren't kept (a block on a page's own site is counted, without its name). Nothing
 * from a private window is ever written down: its counts live in memory only, for the panel, and are gone with it. The
 * live list of a tab, and the name of the page it belongs to, live in memory only and are gone when the browser closes.
 *
 * uBlock Origin runs a separate copy of itself in private windows. Meerkat's own messages only reach the copy for
 * normal windows, so the private copy calls Meerkat (dadsfam-bridge.js) and keeps that line open while private windows
 * are open: the Shield's "off for this site" switch in a private window goes to it, and lasts only as long as the
 * private windows. */

import { UBO, dayKey, hostOf, siteName, total, zero } from "./common.js";
import { Kinds } from "./kinds.js";

const UBO_FILES = `chrome-extension://${UBO}/`;
const STOPPED_PAGE = UBO_FILES + "document-blocked.html";
// what the engine says when Shield DNS answers that a name doesn't exist (or gives the address 0.0.0.0)
const DNS_ERRORS = new Set(["net::ERR_NAME_NOT_RESOLVED", "net::ERR_ADDRESS_INVALID"]);
const LIVE = 50, KEEP_DAYS = 92, KEEP_NAME_DAYS = 14, NAMES_PER_DAY = 300, WRITE_EVERY = 10000;
// the button: green when nothing needed stopping, the DadsFam accent with a count, red for a scam site, grey when off
const COLOUR = { clear: "#127a52", on: "#4f55ee", alert: "#d23a2f", off: "#6b7a99", down: "#a85f08" };
const ICON = state => ({ 16: `img/shield-${state}-16.png`, 24: `img/shield-${state}-24.png`, 32: `img/shield-${state}-32.png` });

/* ---------------------------------------------------------------- what kind of thing a blocked name is */

let kinds = new Kinds();
const kindsReady = fetch(chrome.runtime.getURL("data/kinds.json"))
  .then(r => r.json())
  .then(t => { kinds = new Kinds(t); })
  .catch(e => console.warn("Meerkat: no kinds table", e));

/** Whether a blocked name belongs to the site of the page itself (www.youtube.com on youtube.com). */
function sameSite(host, pageHost) {
  const a = siteName(host || ""), b = siteName(pageHost || "");
  return !!a && !!b && (a == b || a.endsWith("." + b) || b.endsWith("." + a));
}

/** Where a blocked thing was: the address without what follows a "?", short enough to read. */
function where(url) {
  try {
    const u = new URL(url), p = u.pathname == "/" ? "" : u.pathname;
    return p.length > 72 ? p.slice(0, 70) + "…" : p;
  } catch (e) {
    return "";
  }
}

/* ---------------------------------------------------------------- private windows */

const privateTabs = new Map();         // tab id -> whether it is in a private window, as the browser said
const privateWindows = new Set();      // the private windows open now

function noteTab(tab) {
  if (tab && tab.id >= 0) privateTabs.set(tab.id, !!tab.incognito);
}
chrome.tabs.onCreated.addListener(noteTab);
chrome.tabs.onUpdated.addListener((id, info, tab) => noteTab(tab));
chrome.windows.onCreated.addListener(w => { if (w.incognito) privateWindows.add(w.id); });
chrome.windows.onRemoved.addListener(id => { privateWindows.delete(id); });

/** Whether what happened in this tab is private. A request without a tab (a page's worker, say) counts as private
 *  while any private window is open, and so does a tab the browser can't say anything about any more. */
async function isPrivate(tabId) {
  if (!(tabId >= 0)) return privateWindows.size > 0;
  if (privateTabs.has(tabId)) return privateTabs.get(tabId);
  try {
    const tab = await chrome.tabs.get(tabId);
    noteTab(tab);
    return !!tab.incognito;
  } catch (e) {
    return privateWindows.size > 0;
  }
}

/* ---------------------------------------------------------------- what is kept */

const tabs = new Map();        // tab id -> { site, host, counts, stopped, off, live: [[time, host, kind, how, type, path]] }
// "2026-12-20" -> counts, all in one; and each day's stopped names under a key of its own, "names:2026-12-20" ->
// { host: [kind, count] }, so a block only rewrites that day's names
let days = {};
const names = new Map();
const dirtyTabs = new Set(), badgeTabs = new Set(), dirtyNames = new Set();
const failedAt = new Map();    // tab id -> the address of the page that failed there for Shield DNS (counted once)
let dirtyDays = false, timer = 0, daysTimer = 0;
const NAMES = "names:";

const ready = Promise.all([
  kindsReady,
  chrome.storage.session.get(null).then(all => {
    for (const [k, v] of Object.entries(all)) if (k.startsWith("tab:")) tabs.set(Number(k.slice(4)), v);
  }),
  chrome.windows.getAll().then(all => { for (const w of all) if (w.incognito) privateWindows.add(w.id); }).catch(() => {}),
  chrome.tabs.query({}).then(all => all.forEach(noteTab)).catch(() => {}),
  chrome.storage.local.get(null).then(async v => {
    days = v.days || {};
    for (const [k, list] of Object.entries(v)) if (k.startsWith(NAMES)) names.set(k.slice(NAMES.length), list || {});
    if (v.names && typeof v.names == "object") {
      // Meerkat 1.0.0 kept every day's names under one key: each day gets its own now
      const put = {};
      for (const [day, list] of Object.entries(v.names)) if (!names.has(day)) { names.set(day, list); put[NAMES + day] = list; }
      await chrome.storage.local.set(put);
      await chrome.storage.local.remove("names");
    }
    tidy();
  }),
]);

function tidy() {
  const cut = n => dayKey(new Date(Date.now() - n * 86400000));
  for (const k of Object.keys(days)) if (k < cut(KEEP_DAYS)) delete days[k];
  const old = [...names.keys()].filter(k => k < cut(KEEP_NAME_DAYS));
  for (const k of old) names.delete(k);
  if (old.length) chrome.storage.local.remove(old.map(k => NAMES + k)).catch(() => {});
}

// stopped: false, or the kind of the page uBlock refused to open ("scam", "tracker", "other"...)
function fresh(tabId, url) {
  const host = hostOf(url);
  const t = { site: siteName(host), host, counts: zero(), stopped: false, off: false, live: [], since: Date.now() };
  tabs.set(tabId, t);
  shown.delete(tabId);   // the browser puts the button's own picture back on a new page
  dirtyTabs.add(tabId);
  badgeTabs.add(tabId);
  return t;
}

/** One block. keep: false for a private window (only the tab's own list, in memory, knows of it); pageHost: the site
 *  of the page it belongs to, whose own names aren't written down. */
function record(tabId, host, kind, how, type, path = "", keep = true, pageHost = "") {
  if (keep) {
    const day = dayKey();
    const c = days[day] ||= zero();
    c[kind] = (c[kind] || 0) + 1;                // days kept by an older Meerkat have fewer kinds
    dirtyDays = true;
    if (how === "page" || !sameSite(host, pageHost)) {
      const list = names.get(day) || names.set(day, {}).get(day);
      const e = list[host] ||= [kind, 0];
      e[1]++;
      dirtyNames.add(day);
    }
  }
  if (tabId >= 0) {
    const t = tabs.get(tabId) || fresh(tabId, "");
    t.counts[kind] = (t.counts[kind] || 0) + 1;
    if (how === "page") t.stopped = kind;
    t.live.unshift([Date.now(), host, kind, how, type, path]);
    if (t.live.length > LIVE) t.live.length = LIVE;
    dirtyTabs.add(tabId);
    badgeTabs.add(tabId);
  }
  soon();
}

function soon() {
  if (!timer) timer = setTimeout(flush, 250);
  // the day's numbers are written at most every 10 seconds (well before the browser lets this background rest)
  if (dirtyDays && !daysTimer) daysTimer = setTimeout(flushDays, WRITE_EVERY);
}

function flush() {
  timer = 0;
  const put = {};
  for (const id of dirtyTabs) if (tabs.has(id)) put["tab:" + id] = tabs.get(id);
  dirtyTabs.clear();
  if (Object.keys(put).length) chrome.storage.session.set(put).catch(() => {});
  for (const id of badgeTabs) paint(id);
  badgeTabs.clear();
}

function flushDays() {
  daysTimer = 0;
  if (!dirtyDays && !dirtyNames.size) return;
  dirtyDays = false;
  const put = { days };
  for (const day of dirtyNames) {
    const list = names.get(day);
    if (!list) continue;
    // only the names blocked most often are kept for each day, so the file stays small however much is blocked
    const keys = Object.keys(list);
    if (keys.length > NAMES_PER_DAY * 1.5) {
      keys.sort((a, b) => list[b][1] - list[a][1]);
      for (const k of keys.slice(NAMES_PER_DAY)) delete list[k];
    }
    put[NAMES + day] = list;
  }
  dirtyNames.clear();
  chrome.storage.local.set(put).catch(() => {});
}

/* ---------------------------------------------------------------- the button on the toolbar */

const shown = new Map();   // tab id -> icon state now on the button, so the picture is only set when it changes

function paint(tabId) {
  const t = tabs.get(tabId);
  const n = t ? total(t.counts) : 0;
  const down = uboDown && !t?.off && !t?.stopped;
  const state = t?.off ? "off" : t?.stopped === "scam" ? "alert" : down ? "down" : n ? "on" : "clear";
  const text = t?.off ? "off" : down ? "!" : n > 999 ? "999+" : n ? String(n) : "";
  const title = t?.off ? `Shield: blocking is off on ${t.site || "this site"}`
    : down ? "Shield: uBlock Origin isn't on, so adverts and trackers get through"
    : t?.stopped === "scam" ? "Shield: a dangerous page was stopped"
    : t?.stopped ? "Shield: this page was stopped"
    : n ? `Shield: ${n} ${n == 1 ? "thing" : "things"} stopped on this page` : "Shield: nothing to stop on this page so far";
  const done = () => {};
  chrome.action.setBadgeText({ tabId, text }).catch(done);
  chrome.action.setBadgeBackgroundColor({ tabId, color: COLOUR[state] }).catch(done);
  chrome.action.setBadgeTextColor?.({ tabId, color: "#ffffff" })?.catch(done);
  chrome.action.setTitle({ tabId, title }).catch(done);
  if (shown.get(tabId) !== state) {
    shown.set(tabId, state);
    chrome.action.setIcon({ tabId, path: ICON(state == "down" ? "off" : state) }).catch(done);
  }
}

// Whether uBlock Origin is switched off or removed: the button then says so on every tab, in amber
let uboDown = false;
function uboChanged(down) {
  if (down === uboDown) return;
  uboDown = down;
  chrome.tabs.query({}).then(all => { for (const x of all) paint(x.id); }).catch(() => {});
}
chrome.management.get(UBO).then(u => uboChanged(!u.enabled), () => uboChanged(true));
for (const [event, down] of [["onEnabled", false], ["onInstalled", false], ["onDisabled", true]])
  chrome.management[event].addListener(e => { if (e.id === UBO) uboChanged(down); });
chrome.management.onUninstalled.addListener(id => { if (id === UBO) uboChanged(true); });

/* ---------------------------------------------------------------- uBlock's "off for this site" switch */

// uBlock Origin's copy for private windows calls in here (dadsfam-bridge.js) while private windows are open
let privateUbo = null, asked = 0;
const waiting = new Map();
chrome.runtime.onConnectExternal.addListener(port => {
  if (port.sender?.id !== UBO || port.name !== "dadsfam-private") {
    port.disconnect();
    return;
  }
  privateUbo = port;
  port.onMessage.addListener(m => {
    const done = waiting.get(m?.id);
    if (done) {
      waiting.delete(m.id);
      done(m);
    }
  });
  port.onDisconnect.addListener(() => {
    if (privateUbo === port) privateUbo = null;
  });
});

/** A question for uBlock Origin: its copy for private windows when priv, else its copy for normal windows. */
function askUbo(msg, priv) {
  if (!priv) return chrome.runtime.sendMessage(UBO, msg).catch(() => null);
  return new Promise(answer => {
    if (!privateUbo) return answer(null);
    const id = ++asked;
    waiting.set(id, answer);
    setTimeout(() => { if (waiting.delete(id)) answer(null); }, 4000);
    try {
      privateUbo.postMessage({ ...msg, id });
    } catch (e) {
      waiting.delete(id);
      answer(null);
    }
  });
}

async function siteOff(tabId, url) {
  if (!hostOf(url)) return false;
  const r = await askUbo({ what: "siteState", tabId, url }, await isPrivate(tabId));
  return !!r?.off;
}

async function setSite(tabId, url, off) {
  const priv = await isPrivate(tabId);
  const r = await askUbo({ what: "setSite", tabId, url, off }, priv);
  if (!r?.ok) throw new Error("uBlock Origin didn't answer");
  const t = tabs.get(tabId);
  if (t) {
    t.off = !!r.off;
    dirtyTabs.add(tabId);
    badgeTabs.add(tabId);
    soon();
  }
  return { ...r, private: priv };
}

/* ---------------------------------------------------------------- the events that are counted */

const filter = { urls: ["<all_urls>"] };

function ours(d) {
  // requests of extensions themselves (uBlock fetching its lists, the Shield checking its DNS) aren't blocks on a page
  return d.url.startsWith("chrome-extension:") || (d.initiator || "").startsWith("chrome-extension:");
}

async function blocked(d, how) {
  await ready;
  const host = hostOf(d.url);
  if (!host) return;
  const page = d.type === "main_frame";
  // the page the request belongs to: the tab's own page, or for requests without a tab, whoever asked
  const pageHost = page ? host : tabs.get(d.tabId)?.host || hostOf(d.initiator || "");
  const [kind, whole] = kinds.kindOf(d.url, host, pageHost);
  if (how === "dns" && !whole) return;
  const keep = !(await isPrivate(d.tabId));
  if (page && how === "ublock") return pageStopped(d.tabId, d.url, host, false, keep);
  if (page && d.tabId >= 0) {
    // the engine tries a page that failed again by itself, over and over while its tab is shown: counted once
    if (how === "dns" && failedAt.get(d.tabId) === d.url) return;
    if (how === "dns") failedAt.set(d.tabId, d.url);
    fresh(d.tabId, d.url);   // the page in the tab is now the one that failed
  }
  record(d.tabId, host, kind, how, d.type, where(d.url), keep, pageHost);
}

/** A whole page that uBlock refused to open. uBlock shows its "page blocked" notice in the tab instead, and the stop
 *  can be seen two ways (the request's error, and the notice opening), so it is only counted once. */
async function pageStopped(tabId, url, host, again = false, keep = true) {
  await ready;
  shown.delete(tabId);   // the notice is a new page: the browser put the button's own picture back
  badgeTabs.add(tabId);
  const [kind] = kinds.kindOf(url, host, host);
  const t = tabs.get(tabId);
  const counted = t?.stopped && t.live[0]?.[1] === host && Date.now() - t.live[0][0] < 10000;
  if (counted) return soon();
  if (again) {
    // the notice was opened again (reloaded, or reached with Back): show it as stopped without counting it twice
    if (!(t?.stopped && t.site === siteName(host))) fresh(tabId, url).stopped = kind;
    soon();
    return;
  }
  fresh(tabId, url);
  record(tabId, host, kind, "page", "main_frame", where(url), keep, host);
}

chrome.webRequest.onErrorOccurred.addListener(d => {
  if (ours(d)) return;
  if (d.error === "net::ERR_BLOCKED_BY_CLIENT") blocked(d, "ublock");
  else if (DNS_ERRORS.has(d.error)) blocked(d, "dns");
}, filter);

chrome.webRequest.onBeforeRedirect.addListener(d => {
  if (!ours(d) && d.redirectUrl.startsWith(UBO_FILES) && !d.redirectUrl.startsWith(STOPPED_PAGE)) blocked(d, "swap");
}, filter);

chrome.webNavigation.onCommitted.addListener(async d => {
  if (d.frameId !== 0) return;
  await ready;
  if (d.url.startsWith(STOPPED_PAGE)) {
    // uBlock's "page blocked" notice: it names the page it stopped
    let stopped = "";
    try {
      stopped = JSON.parse(new URL(d.url).searchParams.get("details") || "{}").url || "";
    } catch (e) { /* not a notice uBlock filled in */ }
    const host = hostOf(stopped);
    const again = d.transitionType === "reload" || (d.transitionQualifiers || []).includes("forward_back");
    if (host) pageStopped(d.tabId, stopped, host, again, !(await isPrivate(d.tabId)));
    return;
  }
  failedAt.delete(d.tabId);       // (an error page doesn't commit: this page really opened)
  const t = fresh(d.tabId, d.url);
  soon();
  const off = await siteOff(d.tabId, d.url);
  if (off && tabs.get(d.tabId) === t) {
    t.off = true;
    dirtyTabs.add(d.tabId);
    badgeTabs.add(d.tabId);
    soon();
  }
});

chrome.tabs.onRemoved.addListener(tabId => {
  tabs.delete(tabId);
  shown.delete(tabId);
  failedAt.delete(tabId);
  privateTabs.delete(tabId);
  chrome.storage.session.remove("tab:" + tabId).catch(() => {});
});

/* ---------------------------------------------------------------- the panel, the report, the rail */

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return;
  (async () => {
    await ready;
    switch (msg?.what) {
      case "setSite": return setSite(msg.tabId, msg.url, !!msg.off);
      case "siteState": return { off: await siteOff(msg.tabId, msg.url) };
      case "ublock": {
        const r = await askUbo({ what: "hello" }, false);
        return r?.ok ? { running: true, version: r.version || "", incognito: r.incognito } : { running: false };
      }
      case "clear": {
        days = {};
        const gone = [...names.keys()].map(k => NAMES + k);
        names.clear();
        dirtyNames.clear();
        dirtyDays = false;
        await chrome.storage.local.remove(["days", "names", ...gone]);
        return { ok: true };
      }
      case "rail": return chrome.sidePanel.open({ windowId: msg.windowId });
      default: throw new Error("unknown question");
    }
  })().then(v => reply({ ok: true, value: v }), e => reply({ ok: false, error: String(e?.message || e) }));
  return true;
});

/* ---------------------------------------------------------------- the engine's "managed" page, in plain words */

// The engine says Meerkat is "managed" because its safety settings are set as policies, and its own page lists them in
// technical words. Meerkat's safety page says what they are and do; the technical list stays at chrome://policy.
const MANAGEMENT = /^chrome:\/\/management\/?(#.*)?$/;
chrome.tabs.onUpdated.addListener((tabId, info) => {
  if (info.url && MANAGEMENT.test(info.url)) chrome.tabs.update(tabId, { url: chrome.runtime.getURL("safety.html") }).catch(() => {});
});

chrome.commands.onCommand.addListener((command, tab) => {
  if (command === "open-rail" && tab) chrome.sidePanel.open({ windowId: tab.windowId }).catch(() => {});
});

chrome.runtime.onInstalled.addListener(details => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: false }).catch(() => {});
  if (details.reason === "install") {
    chrome.storage.local.set({ firstRunUntil: Date.now() + FIRST_RUN_TIME })
      .then(() => chrome.tabs.query({})).then(all => all.forEach(firstRunPage)).catch(() => {});
  }
});

/* ---------------------------------------------------------------- the engine's own first-run page */

// On Windows a new profile goes through the engine's own first run (the starter lets it, so that the engine itself
// takes on and signs DadsFam's first settings, such as DuckDuckGo search). ungoogled-chromium's first run opens a page
// about ungoogled-chromium; a new DadsFam Meerkat opens on its own start page instead. Only in the first two minutes
// of a new profile: a person who opens that page later gets it.
const FIRST_RUN_PAGE = /^chrome:\/\/ungoogled-first-run\b/i, FIRST_RUN_TIME = 120000;
async function firstRunPage(tab) {
  if (!tab || !FIRST_RUN_PAGE.test(tab.url || tab.pendingUrl || "")) return;
  const { firstRunUntil = 0 } = await chrome.storage.local.get("firstRunUntil");
  if (Date.now() > firstRunUntil) return;
  const inWindow = await chrome.tabs.query({ windowId: tab.windowId });
  if (inWindow.length > 1) await chrome.tabs.remove(tab.id);
  else await chrome.tabs.update(tab.id, { url: "chrome://newtab/" });
}
chrome.tabs.onCreated.addListener(tab => { firstRunPage(tab).catch(() => {}); });
chrome.tabs.onUpdated.addListener((tabId, info, tab) => { if (info.url) firstRunPage(tab).catch(() => {}); });

// uBlock Origin is half of the Shield. Switched off on chrome://extensions, it stays off for the rest of that session
// (the panel says so) and is switched on again the next time the browser opens; removed, the starter loads it again by
// itself. runtime.onStartup doesn't reliably reach extensions the starter loads, so this is done at the first wake of
// this background in a browser session, marked in session storage (which the browser empties when it closes). An
// extension the engine switched off for a reason of its own (new permissions) is left as it is.
chrome.storage.session.get("uboChecked").then(async v => {
  if (v.uboChecked) return;
  await chrome.storage.session.set({ uboChecked: true });
  const u = await chrome.management.get(UBO);
  if (!u.enabled && u.disabledReason !== "permissions_increase") await chrome.management.setEnabled(UBO, true);
}).catch(() => {});
