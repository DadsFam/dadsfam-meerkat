/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* The Shield panel: what was stopped on this page, today and in the last 7 days, live, and the switch for this site.
 * Every number here was counted by background.js as it happened; nothing is estimated. */

import { HOW, KINDS, OTHER, TYPE, UBO, ago, count, dayKey, engineState, engineStatus, engineWarning, hostOf, kindOf, lastDays,
  make, number, siteName, sum, total, ublockAbsence, ublockGone, ublockRunning, zero } from "./common.js";
import { question, isBlocked, SHIELD_DNS } from "./dns.js";

const $ = id => document.getElementById(id);
const ask = (what, extra = {}) => chrome.runtime.sendMessage({ what, ...extra }).then(r => {
  if (!r?.ok) throw new Error(r?.error || "no answer");
  return r.value;
});
const CLOCK = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

let tab = null, here = null, days = {}, period = "page", seen = 0, web = false;
let gone = "";   // uBlock Origin isn't running: "removed", "off" or "stopped" (see checkUblock)
const checks = { dns: "checking", ubo: "checking", eng: "checking" };

/* ---------------------------------------------------------------- drawing */

function head() {
  const top = $("top"), site = here?.site || siteName(hostOf(tab?.url || "")) || "this site";
  const n = total(here?.counts);
  let state, title, text;
  if (gone && !here?.off && !here?.stopped) {
    // only AdsOff Shield DNS is working: never "You're protected" while adverts and trackers get through
    state = "down"; title = "Shield is only partly on";
    text = [{
      off: "uBlock Origin is switched off, so adverts and trackers get through. It's back on when DadsFam Meerkat opens again.",
      removed: "uBlock Origin was removed, so adverts and trackers get through. It's back when DadsFam Meerkat opens again.",
      stopped: "uBlock Origin isn't running, so adverts and trackers inside pages get through. AdsOff Shield DNS still blocks known advert and scam sites.",
    }[gone]];
  } else if (!web) {
    state = "clear"; title = "You're protected";
    text = ["Open a website to see what Shield stops there, as it happens."];
  } else if (here?.off) {
    state = "off"; title = "Shield is off on this site";
    text = ["uBlock Origin lets everything through on ", make("b", {}, site), ". AdsOff Shield DNS still blocks known advert and scam sites there."];
  } else if (here?.stopped) {
    const words = { scam: "a list of scam and malware sites", advert: "a list of advert sites", tracker: "a list of tracker sites",
      social: "a list of tracker sites", fingerprinter: "a list of fingerprinters", cryptominer: "a list of cryptominers" };
    state = here.stopped == "scam" ? "alert" : "on";
    title = here.stopped == "scam" ? "Dangerous page stopped" : "Page stopped";
    text = [make("b", {}, site), ` is on ${words[here.stopped] || "one of Shield's lists"}, so it wasn't opened.`];
  } else if (n) {
    state = "on"; title = `${number(n)} ${n == 1 ? "thing" : "things"} stopped`;
    text = ["On ", make("b", {}, site), ", since it opened."];
  } else {
    state = "clear"; title = "You're protected";
    text = ["Nothing on ", make("b", {}, site), " needed stopping so far."];
  }
  top.dataset.state = state;
  $("state-glyph").className = "glyph " + ({ off: "g-shield-off", down: "g-shield-off", alert: "g-shield-alert" }[state] || "g-shield-check");
  $("state-title").textContent = title;
  $("state-text").replaceChildren(...text);

  $("site").hidden = !web || !!here?.stopped;
  $("site-title").textContent = `Shield on ${site}`;
  // in a private window the switch is for private windows only, and lasts until they are all closed (background.js)
  $("site-text").textContent = (here?.off ? "Off: everything on this site is let through."
    : gone ? "Only AdsOff Shield DNS is blocking here for now." : "Adverts, trackers and scams are blocked here.")
    + (tab?.incognito && !gone ? " In private windows, switching this changes them only, until they're all closed." : "");
  $("toggle").setAttribute("aria-checked", String(!here?.off && !gone));
  $("toggle").disabled = !!gone;
}

function counts() {
  if (period == "page") return here?.counts || zero();
  if (period == "today") return days[dayKey()] || zero();
  return sum(days, lastDays(7));
}

function kinds() {
  const c = counts();
  $("kinds").replaceChildren(...KINDS.map(k => {
    const n = c[k.id] || 0;
    return make("li" + (n ? "" : ".none"), { "data-kind": k.id, title: count(n, k) },
      make("span.kind-tile", { "aria-hidden": "true" }, make("span.glyph.g-" + k.glyph)),
      make("span.n", {}, number(n)),
      make("span.name", {}, k.name));
  }));
  $("kinds").setAttribute("aria-labelledby", "p-" + period);
  const other = c.other || 0;
  $("other").hidden = !other;
  $("other").textContent = `And ${count(other, OTHER)} that no list names, like cookie notices.`;
}

function live() {
  const rows = here?.live || [];
  $("empty").hidden = rows.length > 0;
  $("empty").textContent = !web ? "Open a website to see what is stopped there, as it happens."
    : here?.off ? "Shield is off on this site, so nothing is stopped."
    : "Nothing stopped on this page yet.";
  $("live-words").textContent = rows.length ? "Stopped on this page, newest first" : "Stopped on this page";
  const newest = rows[0]?.[0] || 0;
  $("list").replaceChildren(...rows.map(([t, host, kind, how, type, path]) => {
    const k = kindOf(kind);
    return make("li" + (t > seen && seen ? ".new" : ""), { "data-kind": k.id, title: `${host}${path || ""}\n${k.name}, ${TYPE[type] || "request"}\n${HOW[how] || ""}` },
      make("span.kind-tile", { "aria-hidden": "true" }, make("span.glyph.g-" + k.glyph)),
      make("span.addr", {},
        make("span.host", {}, make("b", {}, host), path ? make("span", {}, path) : null),
        make("span.what", {}, `${k.one[0].toUpperCase() + k.one.slice(1)} · ${HOW[how] || ""}`)),
      make("span.when", { "data-t": t }, when(t)));
  }));
  document.body.classList.toggle("moving", !!newest && Date.now() - newest < 60000);
  seen = Math.max(seen, newest);
}

const when = t => Date.now() - t < 60000 ? ago(t) : CLOCK.format(new Date(t));

function times() {
  for (const e of document.querySelectorAll("[data-t]")) e.textContent = when(Number(e.dataset.t));
  const newest = here?.live?.[0]?.[0] || 0;
  document.body.classList.toggle("moving", !!newest && Date.now() - newest < 60000);
}

function draw() {
  head();
  kinds();
  live();
}

/* ---------------------------------------------------------------- how Shield is doing */

function show(id, state, how) {
  checks[id] = state;
  $(id).dataset.state = state;
  $(id).querySelector(".how").textContent = how;
  summary();
}

function summary() {
  const all = Object.values(checks);
  const state = all.includes("bad") ? "bad" : all.includes("warn") ? "warn" : all.includes("checking") ? "checking" : "good";
  const s = $("status");
  s.dataset.state = state;
  $("status-glyph").className = "glyph " + ({ good: "g-check", checking: "g-clock" }[state] || "g-alert");
  const words = {
    good: ["You're protected", "Shield DNS and uBlock Origin are working"],
    checking: ["Checking…", "Testing your connection to Shield"],
    warn: ["Shield needs a look", "Open this for what isn't right"],
    bad: ["Shield needs a look", "Part of it isn't working: open this for what"],
  }[state];
  $("status-title").textContent = words[0];
  $("status-text").textContent = words[1];
}

async function checkDns() {
  const cached = (await chrome.storage.session.get("dns-check"))["dns-check"];
  let r = cached && Date.now() - cached.t < 5 * 60000 ? cached : null;
  if (!r) {
    const stop = new AbortController(), late = setTimeout(() => stop.abort(), 6000), t0 = performance.now();
    try {
      const a = await fetch(`${SHIELD_DNS}?dns=${question("doubleclick.net")}`,
        { headers: { accept: "application/dns-message" }, cache: "no-store", credentials: "omit", signal: stop.signal });
      r = a.ok ? { ok: true, ms: Math.round(performance.now() - t0), blocking: isBlocked(await a.arrayBuffer()) }
        : { ok: false, why: `it answered with error ${a.status}` };
    } catch (e) {
      r = { ok: false, why: e.name == "AbortError" ? "no answer within 6 seconds" : "it can't be reached right now" };
    } finally {
      clearTimeout(late);
    }
    r.t = Date.now();
    chrome.storage.session.set({ "dns-check": r }).catch(() => {});
  }
  if (r.ok && r.blocking) show("dns", "good", `Working, answered in ${r.ms} ms`);
  else if (r.ok) show("dns", "warn", "Answers, but let the test advert through");
  else show("dns", "bad", `Not connected: ${r.why}`);
}

async function checkUblock() {
  const version = await ublockRunning(3, 1500);
  gone = version ? "" : await ublockGone();
  show("ubo", version ? "good" : "bad", version ? `On, version ${version}` : await ublockAbsence());
  head();
}

async function checkEngine() {
  const s = await engineStatus(), st = engineState(s), warning = engineWarning(s, "panel");
  if (!s) {                          // the updater hasn't written anything yet: nothing to say about the engine
    $("eng").hidden = true;
    checks.eng = "good";
    return summary();
  }
  $("engine").hidden = !warning;
  $("engine").textContent = warning;
  // a held-back engine leaves the one in use, which is safe: only an engine too far behind (or a problem) needs a look
  const held = s.update?.state == "held" && st.level != "bad";
  const level = held ? "good" : { bad: "warn", warn: "warn", note: "good", good: "good" }[st.level];
  show("eng", level, `${s.engine || "?"}: ${held ? "newest one held back, this one is safe" :
    st.level == "good" ? "up to date" : st.short.toLowerCase()}`);
}

/* ---------------------------------------------------------------- what can be clicked */

function choose(p) {
  period = p;
  for (const b of document.querySelectorAll("#periods button")) {
    const on = b.dataset.period == p;
    b.setAttribute("aria-selected", on);
    b.tabIndex = on ? 0 : -1;
  }
  kinds();
}

$("periods").addEventListener("click", ev => {
  const b = ev.target.closest("button");
  if (b) choose(b.dataset.period);
});
$("periods").addEventListener("keydown", ev => {
  const order = ["page", "today", "week"], i = order.indexOf(period);
  const j = ev.key == "ArrowRight" ? (i + 1) % 3 : ev.key == "ArrowLeft" ? (i + 2) % 3 : -1;
  if (j < 0) return;
  ev.preventDefault();
  choose(order[j]);
  $("p-" + order[j]).focus();
});

$("toggle").addEventListener("click", async () => {
  const off = !here?.off;
  $("toggle").disabled = true;
  try {
    await ask("setSite", { tabId: tab.id, url: tab.url, off });
    $("toggle-note").hidden = true;
    await chrome.tabs.reload(tab.id);
  } catch (e) {
    $("toggle-note").textContent = "uBlock Origin didn't answer, so nothing was changed.";
    $("toggle-note").hidden = false;
  } finally {
    $("toggle").disabled = false;
  }
});

$("status").addEventListener("click", () => {
  const open = $("status").getAttribute("aria-expanded") != "true";
  $("status").setAttribute("aria-expanded", String(open));
  $("checks").hidden = !open;
  $("live").hidden = open;          // the panel can't grow past 600 pixels, so the checks take the live list's place
});

const openPage = page => {
  chrome.tabs.create({ url: chrome.runtime.getURL(page) });
  window.close();
};
$("report").addEventListener("click", () => openPage("report.html"));
$("settings").addEventListener("click", () => openPage("safety.html"));

/* ---------------------------------------------------------------- start, then follow every change as it happens */

(async () => {
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  // a website, or uBlock's notice in place of a page it stopped
  web = /^https?:/.test(tab?.url || "") || (tab?.url || "").startsWith(`chrome-extension://${UBO}/document-blocked.html`);
  const key = "tab:" + tab?.id;
  const [s, l] = await Promise.all([chrome.storage.session.get(key), chrome.storage.local.get("days")]);
  here = s[key] || null;
  days = l.days || {};
  draw();
  chrome.storage.session.onChanged.addListener(ch => {
    if (ch[key]) {
      here = ch[key].newValue || null;
      draw();
    }
  });
  chrome.storage.local.onChanged.addListener(ch => {
    if (ch.days) {
      days = ch.days.newValue || {};
      if (period != "page") kinds();
    }
  });
  setInterval(times, 5000);
  checkUblock();
  checkDns();
  checkEngine();
})();
