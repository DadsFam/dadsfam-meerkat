/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* The side rail. Each button opens one of the browser's own pages; the browser keeps them, Meerkat only points. */

import { dayKey, engineStatus, engineWarning, make, number, total, ublockRunning } from "./common.js";

const $ = id => document.getElementById(id);

async function open(url) {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  // a new, empty tab is used for the page; otherwise the page opens in a tab of its own
  const blank = tab && (tab.url == "" || tab.url.startsWith("chrome://newtab") || tab.url.startsWith(chrome.runtime.getURL("start.html")));
  if (blank) chrome.tabs.update(tab.id, { url });
  else chrome.tabs.create({ url, index: tab ? tab.index + 1 : undefined });
}

const BUTTONS = [
  ["g-home", "Start page", "Your sites and search", () => open(chrome.runtime.getURL("start.html"))],
  ["g-bookmarks", "Bookmarks", "The pages you kept", () => open("chrome://bookmarks/")],
  ["g-history", "History", "The pages you visited", () => open("chrome://history/")],
  ["g-download", "Downloads", "The files you saved", () => open("chrome://downloads/")],
  ["g-key", "Passwords", "Saved on this computer", () => open("chrome://password-manager/passwords")],
  ["g-chart", "Shield report", "What was stopped, day by day", () => open(chrome.runtime.getURL("report.html"))],
  ["g-lock", "Safety settings", "What keeps you safe here", () => open(chrome.runtime.getURL("safety.html"))],
  ["g-eye-off", "Private window", "Forgets everything when closed", () => chrome.windows.create({ incognito: true })],
  ["g-settings", "Settings", "Everything else", () => open("chrome://settings/")],
];

$("buttons").replaceChildren(...BUTTONS.map(([glyph, title, words, go]) => make("li", {},
  make("button", { type: "button", onclick: go },
    make("span.icon", {}, make("span.glyph." + glyph)),
    make("span.label", {}, make("strong", {}, title), make("span", {}, words))))));

$("shield").addEventListener("click", () => open(chrome.runtime.getURL("report.html")));

const show = days => { $("today").textContent = number(total(days?.[dayKey()])); };
chrome.storage.local.get("days").then(v => show(v.days));
chrome.storage.local.onChanged.addListener(ch => { if (ch.days) show(ch.days.newValue); });

ublockRunning().then(version => {
  if (version) return;
  $("shield").dataset.level = "warn";
  $("shield-glyph").className = "glyph g-shield-alert";
  $("shield-title").textContent = "Shield needs a look";
  $("shield-words").textContent = "uBlock Origin isn't running";
});
engineStatus().then(s => {
  const warning = engineWarning(s);
  $("engine-note").hidden = !warning;
  $("engine-note").textContent = warning;
});
