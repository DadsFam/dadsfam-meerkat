/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* Small things the background, the Shield panel, the report, the start page and the rail all need. */

/** uBlock Origin, which does the blocking. Meerkat ships it with this fixed ID. */
export const UBO = "fkgkibajhfbepljeaefdnfnegdcjomkh";
/** DadsFam's main menu, which is there only with DadsFam's own top bar. */
export const MENU = "nflbfjclkdjjpeodlibngghijfafjjmc";

/** The kinds the Shield counts, in the order they are shown everywhere: the six of DadsFam Browser. */
export const KINDS = [
  { id: "advert", name: "Adverts", one: "advert", many: "adverts", glyph: "megaphone" },
  { id: "tracker", name: "Trackers", one: "tracker", many: "trackers", glyph: "eye" },
  { id: "social", name: "Social trackers", one: "social tracker", many: "social trackers", glyph: "thumb-up" },
  { id: "fingerprinter", name: "Fingerprinters", one: "fingerprinter", many: "fingerprinters", glyph: "fingerprint" },
  { id: "cryptominer", name: "Cryptominers", one: "cryptominer", many: "cryptominers", glyph: "pickaxe" },
  { id: "scam", name: "Scam sites", one: "scam site", many: "scam sites", glyph: "hook" },
];
/** Blocks that no list can name (a cookie notice, a script blocked by its file name alone). Counted, shown apart. */
export const OTHER = { id: "other", name: "Other blocked things", short: "Other", one: "other blocked thing", many: "other blocked things", glyph: "block" };
export const ALL = [...KINDS, OTHER];
export const kindOf = id => ALL.find(k => k.id == id) || OTHER;

export const HOW = {
  ublock: "uBlock Origin",
  swap: "uBlock Origin, swapped for a harmless stand-in",
  page: "uBlock Origin, whole page stopped",
  dns: "AdsOff Shield DNS",
};

export const zero = () => Object.fromEntries(ALL.map(k => [k.id, 0]));
export const total = c => c ? ALL.reduce((n, k) => n + (c[k.id] || 0), 0) : 0;

/** "2026-12-20" for the computer's own date. */
export function dayKey(d = new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** The last n days, oldest first, as day keys. */
export function lastDays(n, until = new Date()) {
  const out = [];
  for (let i = n - 1; i >= 0; i--) out.push(dayKey(new Date(until.getFullYear(), until.getMonth(), until.getDate() - i, 12)));
  return out;
}

/** Counts of several days added up. */
export function sum(days, keys) {
  const c = zero();
  for (const k of keys) {
    const d = days[k];
    if (d) for (const id in c) c[id] += d[id] || 0;
  }
  return c;
}

/** The name of the computer a web address points at, or "" for anything that isn't a web address. */
export function hostOf(url) {
  try {
    const u = new URL(url);
    return /^(https?|wss?):$/.test(u.protocol) ? u.hostname.replace(/\.$/, "") : "";
  } catch (e) {
    return "";
  }
}

/** The site's name the way people say it: news24.com, not www.news24.com. */
export const siteName = host => host.replace(/^www\d?\./, "");

/** "1 advert", "3 trackers". */
export const count = (n, k) => `${number(n)} ${n == 1 ? k.one : k.many}`;

const NUMBER = new Intl.NumberFormat("en-ZA");
export const number = n => NUMBER.format(n);

export function ago(t, now = Date.now()) {
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 5) return "just now";
  if (s < 60) return `${s} s ago`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  return new Date(t).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}

/** make("li.row", {title: "x"}, kids...): a small element maker. Text always goes in as text, never as markup. */
export function make(what, props = {}, ...kids) {
  const [tag, ...classes] = what.split(".");
  const e = document.createElement(tag);
  if (classes.length) e.className = classes.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat().filter(k => k != null));
  return e;
}

/** The kind of a request type, in words: "script", "picture"... */
export const TYPE = {
  main_frame: "page", sub_frame: "frame in the page", stylesheet: "style sheet", script: "script", image: "picture",
  font: "font", object: "plug-in", xmlhttprequest: "data request", ping: "ping", csp_report: "report", media: "video or sound",
  websocket: "live connection", webbundle: "bundle", other: "other request",
};

/** What the updater last wrote about the engine (status.json, next to this extension): its version, how far behind
 *  ungoogled-chromium's newest version it is, and how the last update went. Null when it has written nothing yet. */
export async function engineStatus() {
  try {
    const r = await fetch(chrome.runtime.getURL("status.json"), { cache: "no-store" });
    if (!r.ok) return null;
    const s = await r.json();
    return s && typeof s == "object" ? s : null;
  } catch (e) {
    return null;
  }
}

/** How the engine's updates stand, from status.json, for people: {level, short, words}.
 *    level "bad":  the engine is more than 14 days behind ungoogled-chromium's newest one;
 *          "warn": a newer engine was held back (it didn't pass DadsFam's checks), or the last look for updates had a
 *                  problem;
 *          "note": an update is in and needs DadsFam Meerkat to be opened again, or (Linux) is ready to install with the
 *                  system's password window;
 *          "good": all is well (or an update is on its way, or GitHub asked the updater to look a little later).
 *  short is a few words for a status chip; words is the updater's own sentence; brief is a shorter one for the Shield
 *  panel. Null when there is no status. */
export function engineState(s) {
  if (!s) return null;
  const u = s.update && typeof s.update == "object" ? s.update : {};
  const message = typeof u.message == "string" ? u.message : "";
  if (s.warn && s.strong) {
    // three weeks: the engine may now lack fixes for security holes that are known and used
    const days = Number(s.behind_days) || 0;
    return { level: "bad", short: `${days} days behind`,
      words: `DadsFam Meerkat's engine is ${days} days behind the newest one, so it may lack fixes for security holes ` +
        "that are known. " + (message ? message + " " : "") + "Until it catches up, use an up-to-date browser for " +
        "banking and other important sites.",
      brief: `This engine is ${days} days behind and may lack security fixes. Use an up-to-date browser for banking ` +
        "until it catches up." };
  }
  if (s.warn) {
    const days = Number(s.behind_days) || 0;
    return { level: "bad", short: `${days} ${days == 1 ? "day" : "days"} behind`,
      words: `DadsFam Meerkat's engine is ${days} ${days == 1 ? "day" : "days"} behind the newest one. ` +
        (message || "It updates by itself; if this stays, see Safety settings."),
      brief: `This engine is ${days} ${days == 1 ? "day" : "days"} behind the newest one. Safety settings says why.` };
  }
  if (u.state == "held") return { level: "warn", short: "Held back", words: message ||
    "A newer engine didn't pass DadsFam's checks, so DadsFam Meerkat keeps the one you have. It is still safe to use.",
    brief: "A newer engine didn't pass DadsFam's checks, so you keep this one. It is still safe to use." };
  if (u.state == "problem" || u.state == "failed") return { level: "warn", short: "Needs a look", words: message };
  if (u.state == "ready") return { level: "note", short: "Open again to finish", words: message };
  if (u.state == "offer") return { level: "note", short: "Ready to install", words: message };
  if (u.state == "working" || u.state == "waiting") return { level: "good", short: "Updating", words: message };
  if (u.state == "later") return { level: "good", short: "Looks again later", words: message };
  return { level: "good", short: "Up to date", words: message };
}

/** The sentence for the start page, the rail (where = "page") or the Shield panel (where = "panel") when the engine's
 *  updates need someone to know, or "". A held-back engine and an engine that is too far behind show everywhere; a
 *  problem with the last look for updates only in the panel (and on the safety page). */
export function engineWarning(s, where = "page") {
  const st = engineState(s);
  if (!st || !st.words) return "";
  const said = where == "panel" ? st.brief || st.words : st.words;
  if (st.level == "bad" || s.update?.state == "held") return said;
  if (where == "panel" && st.level == "warn") return said;
  return "";
}

/** One question to Meerkat's helper on this computer (app/dadsfam_meerkat/bringover.py); null when it doesn't answer. */
export async function helper(message) {
  try { return await chrome.runtime.sendNativeMessage("za.co.dadsfam.meerkat", message); } catch (e) { return null; }
}

/** Why uBlock Origin isn't answering: "removed", "off" (switched off) or "stopped" (on, but not running). */
export async function ublockGone() {
  const u = await chrome.management.get(UBO).catch(() => null);
  return !u ? "removed" : !u.enabled ? "off" : "stopped";
}

/** The same, in a few words for a list of checks. */
export async function ublockAbsence() {
  return {
    removed: "Removed: it's back the next time DadsFam Meerkat opens",
    off: "Switched off: it's back on the next time DadsFam Meerkat opens",
    stopped: "Not running: blocking on pages is off",
  }[await ublockGone()];
}

/** Whether uBlock Origin may work in private windows: true, false, or null when it doesn't answer. */
export async function ublockPrivate() {
  try {
    const r = await chrome.runtime.sendMessage({ what: "ublock" });
    return r?.ok && r.value.running && typeof r.value.incognito == "boolean" ? r.value.incognito : null;
  } catch (e) {
    return null;
  }
}

/** uBlock Origin's version when it answers, or null. Just after the browser starts it can take some seconds to answer,
 *  so it is asked a few times before it is called "not running". */
export async function ublockRunning(tries = 8, gap = 2000) {
  for (let i = 0; i < tries; i++) {
    try {
      const r = await chrome.runtime.sendMessage({ what: "ublock" });
      if (r?.ok && r.value.running) return r.value.version || "?";
    } catch (e) { /* the background is waking up */ }
    if (i < tries - 1) await new Promise(ok => setTimeout(ok, gap));
  }
  return null;
}
