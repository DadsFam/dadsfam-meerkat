/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* The Shield report. Every number comes from what background.js counted; days with nothing stopped show as nothing. */

import { ALL, KINDS, OTHER, count, dayKey, kindOf, lastDays, make, number, sum, total, zero } from "./common.js";

const $ = id => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const node = (tag, attrs = {}, text = null) => {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  return e;
};
const LONG = new Intl.DateTimeFormat("en-ZA", { weekday: "long", day: "numeric", month: "long" });
const ROW = new Intl.DateTimeFormat("en-ZA", { weekday: "short", day: "numeric", month: "short" });
const SHORT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const WEEKDAY = new Intl.DateTimeFormat("en-GB", { weekday: "short" });
const dateOf = key => new Date(key + "T12:00:00");
const NAME_DAYS = 14;

let days = {}, names = {}, span = 30, focus = -1, rows = [];

/* ---------------------------------------------------------------- totals */

function figures() {
  const t = k => number(total(sum(days, lastDays(k))));
  $("k-today").textContent = number(total(days[dayKey()]));
  $("k-week").textContent = t(7);
  $("k-month").textContent = t(30);
  $("k-ever").textContent = t(90);
}

/* ---------------------------------------------------------------- the chart: one column a day */

/** Clean numbers for the left edge: 0 and up to four steps of 1, 2 or 5 times a power of ten; never less than 1. */
function ticks(max) {
  if (max <= 0) return [0, 1];
  const raw = max / 4, p = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, [1, 2, 5, 10].map(m => m * p).find(s => s >= raw));
  const out = [];
  for (let v = 0; v <= max + step * 0.001; v += step) out.push(v);
  if (out.at(-1) < max) out.push(out.at(-1) + step);
  return out;
}

/** A column: rounded at the top, square where it stands on the line. */
function column(x, y, w, h) {
  const r = Math.min(4, w / 2, h);
  return `M${x} ${y + h}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${y + h}Z`;
}

const compact = v => v >= 10000 ? `${Math.round(v / 1000)}K` : number(v);

function chart() {
  const box = $("chart"), W = Math.max(320, box.clientWidth), H = box.clientHeight || 260;
  const totals = rows.map(r => total(r.c)), max = Math.max(0, ...totals), scale = ticks(max), top_ = scale.at(-1);
  const left = 16 + 8 * Math.max(...scale.map(v => compact(v).length)), right = 8, top = 22, bottom = 30;
  const pw = W - left - right, ph = H - top - bottom;
  const svg = node("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": `Stopped per day, the last ${rows.length} days` });
  for (const v of scale) {
    const y = top + ph - (v / top_) * ph;
    if (v) svg.append(node("line", { class: "grid", x1: left, x2: W - right, y1: Math.round(y) + .5, y2: Math.round(y) + .5 }));
    svg.append(node("text", { class: "tick", x: left - 8, y: y + 4, "text-anchor": "end" }, compact(v)));
  }
  svg.append(node("line", { class: "base", x1: left, x2: W - right, y1: top + ph + .5, y2: top + ph + .5 }));
  const band = pw / rows.length, w = Math.min(24, Math.max(3, band * .62)), last = rows.length - 1;
  const maxAt = totals.lastIndexOf(max);
  rows.forEach((r, i) => {
    const x = left + i * band + (band - w) / 2, h = top_ ? (totals[i] / top_) * ph : 0;
    const slot = node("g", { class: "slot", "data-i": i });
    if (totals[i]) slot.append(node("path", { class: "col", d: column(x, top + ph - h, w, h) }));
    // a number on two columns only: today and the busiest day; the rest are in the hint and the table
    if (totals[i] && (i == last || i == maxAt) && band >= 14) {
      slot.append(node("text", { class: "value", x: x + w / 2, y: top + ph - h - 6, "text-anchor": "middle" }, number(totals[i])));
    }
    const hit = node("rect", { class: "hit", x: left + i * band, y: top - 8, width: band, height: ph + 8,
      tabindex: i == (focus < 0 ? last : focus) ? "0" : "-1", role: "img",
      "aria-label": `${LONG.format(dateOf(r.key))}: ${number(totals[i])} stopped` });
    hit.addEventListener("pointerenter", () => tip(i));
    hit.addEventListener("pointerleave", hideTip);
    hit.addEventListener("focus", () => { focus = i; tip(i); });
    hit.addEventListener("blur", hideTip);
    slot.append(hit);
    svg.append(slot);
    const d = dateOf(r.key), weekly = rows.length > 10;
    const label = i == last || (weekly ? d.getDay() == 1 && last - i >= 3 && band * 7 >= 46 : last - i >= 1);
    if (label) {
      svg.append(node("text", { class: "day" + (i == last ? " today" : ""), x: x + w / 2, y: H - 8, "text-anchor": i == last ? "end" : "middle" },
        i == last ? "Today" : weekly ? SHORT.format(d) : WEEKDAY.format(d)));
    }
  });
  if (!max) svg.append(node("text", { class: "empty-words", x: left + pw / 2, y: top + ph / 2, "text-anchor": "middle" },
    "Nothing stopped yet. Browse a little and come back."));
  box.replaceChildren(svg);
}

function tip(i, fromKeys = false) {
  const r = rows[i], t = $("tip"), box = $("chart");
  if (!r) return hideTip();
  for (const s of box.querySelectorAll(".slot")) s.classList.toggle("on", Number(s.dataset.i) == i);
  const kinds = ALL.filter(k => r.c[k.id]).map(k => make("li", {}, k.name, make("b", {}, number(r.c[k.id]))));
  t.replaceChildren(make("div.tip-value", {}, `${number(total(r.c))} stopped`), make("div.tip-day", {}, LONG.format(dateOf(r.key))),
    ...(kinds.length ? [make("ul", {}, ...kinds)] : []));
  t.hidden = false;
  const hit = box.querySelector(`.slot[data-i="${i}"] .hit`), slot = hit.getBoundingClientRect(), card = t.parentElement.getBoundingClientRect();
  const x = slot.left + slot.width / 2 - card.left, w = t.offsetWidth;
  t.style.left = `${Math.min(Math.max(8, x - w / 2), card.width - w - 8)}px`;
  t.style.top = `${box.offsetTop + 4}px`;
  if (fromKeys) hit.focus();
}

function hideTip() {
  $("tip").hidden = true;
  for (const s of $("chart").querySelectorAll(".slot.on")) s.classList.remove("on");
}

$("chart").addEventListener("keydown", ev => {
  const i = focus < 0 ? rows.length - 1 : focus;
  const j = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: rows.length - 1 }[ev.key];
  if (j == null || j < 0 || j >= rows.length) return;
  ev.preventDefault();
  for (const h of $("chart").querySelectorAll(".hit")) h.tabIndex = -1;
  const next = $("chart").querySelector(`.slot[data-i="${j}"] .hit`);
  next.tabIndex = 0;
  focus = j;
  tip(j, true);
});

function table() {
  const head = make("tr", {}, make("th", { scope: "col" }, "Day"), ...ALL.map(k => make("th.n", { scope: "col" }, k.short || k.name)),
    make("th.n", { scope: "col" }, "All"));
  const body = rows.slice().reverse().map(r => make("tr", {}, make("th", { scope: "row" }, ROW.format(dateOf(r.key))),
    ...ALL.map(k => make("td.n", {}, number(r.c[k.id] || 0))), make("td.n", {}, number(total(r.c)))));
  $("table-box").replaceChildren(make("table", {}, make("thead", {}, head), make("tbody", {}, ...body)));
}

/* ---------------------------------------------------------------- by kind, and the addresses stopped most */

function meters() {
  const c = sum(days, lastDays(span)), max = Math.max(1, ...KINDS.map(k => c[k.id] || 0));
  $("kinds-title").textContent = `Last ${span} days, by kind`;
  $("kinds").replaceChildren(...KINDS.slice().sort((a, b) => (c[b.id] || 0) - (c[a.id] || 0)).map(k => {
    const fill = make("div.fill");
    fill.style.width = `${((c[k.id] || 0) / max) * 100}%`;
    return make("li.meter", { "data-kind": k.id },
      make("span.kind-tile", { "aria-hidden": "true" }, make("span.glyph.g-" + k.glyph)),
      make("span.name", {}, k.name), make("span.count", {}, number(c[k.id] || 0)),
      make("div.track", { "aria-hidden": "true" }, fill));
  }));
  $("other-line").hidden = !c.other;
  $("other-line").textContent = `And ${count(c.other || 0, OTHER)} that no list names, like cookie notices.`;
}

function hosts() {
  const n = Math.min(span, NAME_DAYS), all = new Map();
  for (const k of lastDays(n)) for (const [host, [kind, times]] of Object.entries(names[k] || {})) {
    const e = all.get(host) || [kind, 0];
    e[1] += times;
    all.set(host, e);
  }
  const list = [...all].sort((a, b) => b[1][1] - a[1][1]).slice(0, 12);
  $("hosts-title").textContent = `Stopped most in the last ${n} days`;
  $("hosts").tBodies[0].replaceChildren(...list.map(([host, [kind, times]]) =>
    make("tr", { "data-kind": kindOf(kind).id }, make("td", { title: host }, host),
      make("td", {}, kindOf(kind).one[0].toUpperCase() + kindOf(kind).one.slice(1)), make("td.n", {}, number(times)))));
  $("hosts").hidden = !list.length;
  $("hosts-empty").hidden = !!list.length;
}

/* ---------------------------------------------------------------- putting it together */

function draw() {
  rows = lastDays(span).map(key => ({ key, c: days[key] || zero() }));
  if (focus >= rows.length) focus = -1;
  $("chart-sub").textContent = `The last ${span} days. Point at a day, or move along with the arrow keys, for what it was.`;
  figures();
  chart();
  if ($("table-view").open) table();
  meters();
  hosts();
}

$("range").addEventListener("click", ev => {
  const b = ev.target.closest("button");
  if (!b) return;
  span = Number(b.dataset.days);
  focus = -1;
  for (const x of $("range").children) x.setAttribute("aria-pressed", x == b);
  draw();
});
$("table-view").addEventListener("toggle", () => { if ($("table-view").open) table(); });

$("clear").addEventListener("click", () => $("sure").showModal());
$("sure").addEventListener("close", async () => {
  if ($("sure").returnValue != "yes") return;
  await chrome.runtime.sendMessage({ what: "clear" });
});

new ResizeObserver(() => chart()).observe($("chart"));

(async () => {
  // each day's stopped names are kept under a key of their own, "names:2026-12-22" (background.js)
  const v = await chrome.storage.local.get(null);
  days = v.days || {};
  names = {};
  for (const [k, list] of Object.entries(v)) if (k.startsWith("names:")) names[k.slice(6)] = list || {};
  draw();
  chrome.storage.local.onChanged.addListener(ch => {
    let again = false;
    if (ch.days) {
      days = ch.days.newValue || {};
      again = true;
    }
    for (const [k, c] of Object.entries(ch)) {
      if (!k.startsWith("names:")) continue;
      if (c.newValue) names[k.slice(6)] = c.newValue;
      else delete names[k.slice(6)];
      again = true;
    }
    if (again) draw();
  });
})();
