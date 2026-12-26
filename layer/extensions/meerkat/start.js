/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* The start page. Your sites are kept in this browser only (chrome.storage.local); their pictures are the ones the
 * browser already has from earlier visits, so nothing is fetched to draw them. */

import { dayKey, engineStatus, engineWarning, helper, make, number, total, ublockRunning } from "./common.js";

const $ = id => document.getElementById(id);
const FIRST = [
  ["Gmail", "https://mail.google.com/"], ["Outlook", "https://outlook.live.com/"], ["YouTube", "https://www.youtube.com/"],
  ["WhatsApp", "https://web.whatsapp.com/"], ["DadsFam", "https://www.dadsfam.co.za/"], ["AdsOff", "https://adsoff.co.za/"],
  ["Plugins", "https://plugins.dadsfam.co.za/"], ["Facebook", "https://www.facebook.com/"],
].map(([title, url]) => ({ title, url }));
const MOST = 24;

/* ---- time of day ---- */
function tick() {
  const now = new Date(), h = now.getHours();
  $("hello").textContent = h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  $("date").textContent = now.toLocaleDateString("en-ZA", { weekday: "long", day: "numeric", month: "long" });
  $("clock").textContent = now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  setTimeout(tick, 60000 - (now.getSeconds() * 1000 + now.getMilliseconds()) + 50);
}
tick();

/* ---- search, or go straight to an address ---- */
function address(text) {
  text = text.trim();
  if (!/^[a-z][a-z0-9+.-]*:/i.test(text) || /^[^/]*:\d+(\/|$)/.test(text)) text = "https://" + text;
  const u = new URL(text);
  if (!/^https?:$/.test(u.protocol) || !u.hostname) throw new Error("not a web address");
  if (!u.hostname.includes(".") && u.hostname != "localhost" && !u.hostname.startsWith("[")) throw new Error("not a web address");
  return u.href;
}

$("search").addEventListener("submit", async ev => {
  ev.preventDefault();
  const text = $("q").value.trim();
  if (!text) { $("q").focus(); return; }
  if (!/\s/.test(text) && /\.[a-z]{2,}(\/|:|$)/i.test(text)) {
    try { location.href = address(text); return; } catch (e) { /* not an address after all: search for it */ }
  }
  // straight to DuckDuckGo: the engine's own search setting is the person's (and Windows ignores a search policy on a
  // computer that no organisation looks after), so the start page doesn't depend on it
  location.href = "https://duckduckgo.com/?q=" + encodeURIComponent(text);
});

/* ---- your sites ---- */
const COLOURS = [["#5aa2ff", "#1d5fd1"], ["#34d3ee", "#0b7fa8"], ["#8d7bff", "#5136c9"], ["#4ad2a0", "#128157"], ["#ff9a6a", "#c94f1d"],
  ["#ff7d9c", "#c12d56"], ["#f2bd3c", "#a86a00"], ["#7f95bd", "#465a84"]];
let list = [], editing = false, at = -1, plain = null;

function clean(l) {
  const out = [];
  for (const t of Array.isArray(l) ? l.slice(0, MOST) : []) {
    try {
      const u = new URL(String(t?.url).slice(0, 2000));
      if (!/^https?:$/.test(u.protocol)) continue;
      const title = String(t.title ?? "").replace(/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g, "").trim().slice(0, 40);
      out.push({ title: title || u.hostname.replace(/^www\./, ""), url: u.href });
    } catch (e) { /* not an address: left out */ }
  }
  return out;
}

const favicon = url => chrome.runtime.getURL("/_favicon/") + "?pageUrl=" + encodeURIComponent(url) + "&size=64";

/** The browser's own picture for a site it has seen, or nothing: its plain globe means it hasn't seen the site. */
async function picture(url) {
  try {
    plain ??= fetch(favicon("https://never-visited.invalid/")).then(r => r.arrayBuffer()).then(b => new Uint8Array(b));
    const [a, b] = await Promise.all([fetch(favicon(url)).then(r => r.arrayBuffer()).then(x => new Uint8Array(x)), plain]);
    const same = a.length == b.length && a.every((x, i) => x == b[i]);
    return same ? "" : favicon(url);
  } catch (e) {
    return "";
  }
}

function face(t) {
  const letter = [...(t.title || "?")][0].toUpperCase();
  let n = 0;
  for (const c of t.url) n = (n * 31 + c.codePointAt(0)) % 9973;
  const [a, b] = COLOURS[n % COLOURS.length], f = make("span.face.letter", { "aria-hidden": "true" }, letter);
  f.style.background = `linear-gradient(160deg, ${a}, ${b})`;
  picture(t.url).then(src => {
    if (!src) return;
    f.className = "face";
    f.style.background = "";
    f.replaceChildren(make("img", { src, alt: "", width: 30, height: 30 }));
  });
  return f;
}

function draw() {
  $("tiles").replaceChildren(...list.map((t, i) => {
    const li = make("li", { draggable: editing ? "true" : null });
    if (editing) {
      const b = make("button.tile", { type: "button", title: "Change " + t.title }, face(t), make("span.name", {}, t.title),
        make("span.glyph.g-pencil.pen"));
      b.addEventListener("click", () => change(i));
      li.append(b);
      dragging(li, i);
    } else li.append(make("a.tile", { href: t.url, title: t.title }, face(t), make("span.name", {}, t.title)));
    return li;
  }));
  if (editing || !list.length) {
    const add = make("button.tile.add", { type: "button" }, make("span.face", {}, make("span.glyph.g-plus")), make("span.name", {}, "Add a site"));
    add.addEventListener("click", () => change(-1));
    $("tiles").append(make("li", {}, add));
  }
  $("edit").textContent = editing ? "Done" : "Edit";
  $("reset").hidden = $("edit-words").hidden = !editing;
}

let from = -1;
function dragging(li, i) {
  li.addEventListener("dragstart", ev => { from = i; ev.dataTransfer.effectAllowed = "move"; ev.dataTransfer.setData("text/plain", list[i].url); li.classList.add("lifted"); });
  li.addEventListener("dragend", () => { from = -1; li.classList.remove("lifted"); });
  li.addEventListener("dragover", ev => { if (from >= 0) { ev.preventDefault(); li.classList.toggle("here", from != i); } });
  li.addEventListener("dragleave", () => li.classList.remove("here"));
  li.addEventListener("drop", ev => {
    ev.preventDefault();
    if (from < 0 || from == i) return;
    const [t] = list.splice(from, 1);
    list.splice(i, 0, t);
    keep();
  });
}

function keep() {
  list = clean(list);
  draw();
  return chrome.storage.local.set({ tiles: list });
}

function change(i) {
  at = i;
  const t = list[i] || { title: "", url: "" };
  $("editor-title").textContent = i < 0 ? "Add a site" : "Change this site";
  $("tile-title").value = t.title;
  $("tile-url").value = t.url;
  $("editor-error").textContent = "";
  $("move").hidden = i < 0;
  $("earlier").disabled = i <= 0;
  $("later").disabled = i < 0 || i >= list.length - 1;
  $("editor").showModal();
  (i < 0 ? $("tile-url") : $("tile-title")).focus();
}

$("editor").querySelector("form").addEventListener("submit", ev => {
  let url;
  try { url = address($("tile-url").value); } catch (e) {
    ev.preventDefault();
    $("editor-error").textContent = "That doesn't look like a web address. Try something like example.co.za";
    $("tile-url").focus();
    return;
  }
  const t = { title: $("tile-title").value.trim() || new URL(url).hostname.replace(/^www\./, ""), url };
  if (at < 0) list.push(t);
  else list[at] = t;
  keep();
});
$("cancel").addEventListener("click", () => $("editor").close());
$("editor").addEventListener("click", ev => { if (ev.target == $("editor")) $("editor").close(); });
$("remove").addEventListener("click", () => { list.splice(at, 1); $("editor").close(); keep(); });
const shift = by => () => { const [t] = list.splice(at, 1); list.splice(at + by, 0, t); $("editor").close(); keep(); };
$("earlier").addEventListener("click", shift(-1));
$("later").addEventListener("click", shift(1));
$("edit").addEventListener("click", () => { editing = !editing; draw(); $("edit").focus(); });
$("reset").addEventListener("click", () => { list = FIRST.map(t => ({ ...t })); keep(); });

/* ---- the Shield, with today's real count ---- */
function shield(days) {
  const n = total(days?.[dayKey()]);
  $("blocked-today").hidden = false;
  $("shield-count").textContent = number(n);
}
$("shield").addEventListener("click", () => { location.href = chrome.runtime.getURL("report.html"); });

/* ---- the side rail: the browser only opens it when someone asks, so it has a button ---- */
let windowId = null;
chrome.windows.getCurrent().then(w => { windowId = w.id; }, () => {});
$("open-rail").addEventListener("click", () => {
  // called straight from the click: the browser only opens the rail for something the person did
  if (windowId != null) chrome.sidePanel.open({ windowId }).catch(() => {});
});

/* ---- things to bring over from another browser: offered until the person takes it or closes the card. The helper is
 *      asked only once for each version of Meerkat (a quick "is there anything?"), so a new tab costs nothing ---- */
const NAMES = { dadsfam: "DadsFam Browser", edge: "Microsoft Edge" };
async function bring() {
  const version = chrome.runtime.getManifest().version;
  let { bringOver, bringSeen, bringOffer, bringAsked } = await chrome.storage.local.get(["bringOver", "bringSeen", "bringOffer", "bringAsked"]);
  // 1.1.0 knew DadsFam Browser only, and kept "no" or "done" for it
  bringSeen ??= bringOver == "no" || bringOver == "done" ? ["dadsfam"] : [];
  if (bringAsked != version) {
    const r = await helper({ what: "peek" });
    if (!r?.ok) return;
    const all = [...new Set(r.sources)];
    if (r.last && !r.last.browser && !bringSeen.includes("dadsfam")) bringSeen.push("dadsfam");
    bringOffer = all.filter(k => NAMES[k] && !bringSeen.includes(k));
    await chrome.storage.local.set({ bringSeen, bringOffer, bringAsked: version });
  }
  $("bring").hidden = !bringOffer?.length;
  if (bringOffer?.length) $("bring-title").textContent = `You have ${bringOffer.map(k => NAMES[k]).join(" and ")} on this computer`;
}
$("bring-go").addEventListener("click", () => { location.href = chrome.runtime.getURL("import.html"); });
$("bring-no").addEventListener("click", async () => {
  $("bring").hidden = true;
  const { bringSeen = [], bringOffer = [] } = await chrome.storage.local.get(["bringSeen", "bringOffer"]);
  chrome.storage.local.set({ bringSeen: [...new Set([...bringSeen, ...bringOffer])], bringOffer: [] });
});
bring();

(async () => {
  const v = await chrome.storage.local.get(["tiles", "days"]);
  list = v.tiles ? clean(v.tiles) : FIRST.map(t => ({ ...t }));
  draw();
  shield(v.days);
  chrome.storage.local.onChanged.addListener(ch => {
    if (ch.days) shield(ch.days.newValue);
    if (ch.tiles && !editing && !$("editor").open) { list = clean(ch.tiles.newValue); draw(); }
  });
  ublockRunning().then(version => {
    if (version) return;
    $("shield").dataset.level = "warn";
    $("shield").querySelector(".badge .glyph").className = "glyph g-shield-alert";
    $("shield-title").textContent = "Shield needs a look";
    $("shield-text").textContent = "uBlock Origin isn't running, so adverts on pages aren't blocked. Open the report for more.";
  });
  const warning = engineWarning(await engineStatus());
  $("engine-note").hidden = !warning;
  $("engine-note").textContent = warning;
})();
