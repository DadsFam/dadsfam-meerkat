/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */
"use strict";
// Each address is asked for the way a real page would. Afterwards the page asks the test server whether the request
// ever reached it: one that never arrived was stopped by the Shield, whatever the page itself could see (uBlock swaps
// some scripts for harmless stand-ins, which load fine, so "it loaded" alone proves nothing).
const ITEMS = [
  ["Advert", "script", "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js"],
  ["Advert", "script", "https://securepubads.g.doubleclick.net/tag/js/gpt.js"],
  ["Advert", "picture", "https://ad.doubleclick.net/ddm/trackimp/N123.gif"],
  ["Advert", "script", "https://ib.adnxs.com/ttj?id=123"],
  ["Advert", "frame", "https://googleads.g.doubleclick.net/pagead/ads?client=ca-pub-1"],
  ["Tracker", "script", "https://www.google-analytics.com/analytics.js"],
  ["Tracker", "script", "https://www.googletagmanager.com/gtag/js?id=G-TEST123"],
  ["Tracker", "script", "https://static.hotjar.com/c/hotjar-123.js?sv=6"],
  ["Tracker", "picture", "https://sb.scorecardresearch.com/p?c1=2&c2=123"],
  ["Social tracker", "script", "https://connect.facebook.net/en_US/fbevents.js"],
  ["Social tracker", "script", "https://static.ads-twitter.com/uwt.js"],
  ["Social tracker", "picture", "https://ct.pinterest.com/v3/?tid=2612345678901&event=init"],
  ["Fingerprinter", "script", "https://fpjscdn.net/v3/Ab12Cd34/iife.min.js"],
  ["Fingerprinter", "script", "https://cdn.example-shop.co.za/js/fingerprint2.min.js"],
  ["Cryptominer", "script", "https://webminepool.com/lib/base.js"],
  ["Cryptominer", "script", "https://bmst.pw/miner.js"],
  ["Scam", "frame", "https://tplinkextender.net/setup.html"],
  ["Ordinary", "picture", "/ok.gif"],
  ["Ordinary", "script", "https://cdn.example-shop.co.za/app.js"],
];
const rows = document.getElementById("rows");
let left = ITEMS.length, blocked = 0;
const bad = ITEMS.filter(i => i[0] != "Ordinary").length;

function verdict(tr, kind, url, loaded) {
  // the address goes as base64, so the question itself can't look like an advert to the Shield
  const asked = btoa(new URL(url, location.href).href);
  fetch("/seen?b=" + encodeURIComponent(asked)).then(r => r.text()).catch(() => "no").then(seen => {
    const cell = tr.children[3], ordinary = kind == "Ordinary", arrived = seen == "yes";
    if (arrived) {
      cell.textContent = ordinary ? "Loaded, as it should" : "Got through";
      cell.className = ordinary ? "fine" : "through";
    } else {
      cell.textContent = ordinary ? "Blocked by mistake" : loaded ? "Blocked (a harmless stand-in loaded instead)" : "Blocked";
      cell.className = ordinary ? "through" : "blocked";
      if (!ordinary) blocked++;
    }
    if (--left == 0) {
      document.getElementById("sum").textContent = `${blocked} of ${bad} adverts, trackers, social trackers, fingerprinters, cryptominers and scams blocked.`;
      document.title = `Shield test page: ${blocked} of ${bad} blocked`;
    }
  });
}

for (const [kind, what, url] of ITEMS) {
  const tr = document.createElement("tr");
  for (const t of [kind, what, url, "waiting"]) { const td = document.createElement("td"); td.textContent = t; tr.append(td); }
  tr.children[2].className = "addr";
  rows.append(tr);
  let el;
  if (what == "frame") {
    el = document.createElement("iframe");
    el.src = url;
    setTimeout(() => verdict(tr, kind, url, false), 3000);
  } else {
    el = what == "script" ? document.createElement("script") : new Image();
    el.onload = () => setTimeout(() => verdict(tr, kind, url, true), 300);
    el.onerror = () => setTimeout(() => verdict(tr, kind, url, false), 300);
    el.src = url;
  }
  document.body.append(el);
}
