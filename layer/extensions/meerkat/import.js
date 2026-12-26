/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* "Bring your things over". The page asks Meerkat's helper on this computer (app/dadsfam_meerkat/bringover.py) what
 * DadsFam Browser has, and to bring over what the person ticks. The helper closes Meerkat, does the work and opens it
 * again on this page with #done, which then says what came over. */

import { helper, make, number } from "./common.js";

const $ = id => document.getElementById(id);
const KINDS = ["bookmarks", "history", "passwords"];
const some = (n, one, many) => `${number(n)} ${n == 1 ? one : many}`;
let busy = false;

function say(words, waiting = false, again = false) {
  $("say").hidden = !words;
  $("say").classList.toggle("busy", waiting);
  $("say-words").textContent = words;
  $("look-again").hidden = !again;
}

/** What came over last time, in words. */
function show(last) {
  const rows = [], row = (glyph, title, words, state) => rows.push(make("li", { "data-state": state }, make("span.icon", {}, make(`span.glyph.g-${glyph}`)),
    make("span.words", {}, make("strong", {}, title), make("span", {}, words)), make("span.chip", {}, state == "good" ? "Done" : "Look")));
  const tell = parts => parts.filter(Boolean).join(". ") + ".";
  const b = last.bookmarks, h = last.history, p = last.passwords;
  if (b) row("bookmarks", "Bookmarks", tell([some(b.added, "bookmark", "bookmarks") + " came over",
    b.already && some(b.already, "was", "were") + " here already", b.bad && some(b.bad, "couldn't", "couldn't") + " be brought over"]), b.bad ? "warn" : "good");
  if (p) row("key", "Saved passwords", tell([some(p.added, "password", "passwords") + " came over",
    p.already && some(p.already, "was", "were") + " here already, and Meerkat's own was kept",
    p.windows && some(p.windows, "is", "are") + " for a router or server's own sign-in window: Meerkat can't store those, so look them up in DadsFam Browser",
    p.bad && some(p.bad, "couldn't", "couldn't") + " be brought over"]), p.bad ? "warn" : "good");
  if (h) row("history", "History", tell([some(h.added, "visit", "visits") + " came over",
    h.already && some(h.already, "was", "were") + " here already"]), "good");
  $("result-rows").replaceChildren(...rows);
  $("result-title").textContent = last.problem ? "Not everything came over" : "Your things are here";
  $("result-note").textContent = last.problem || "";
  $("result-note").hidden = !last.problem;
  $("see-bookmarks").hidden = !b?.added;
  $("see-passwords").hidden = !p?.added;
  $("result").hidden = false;
}

function offer(found) {
  const words = {
    bookmarks: some(found.bookmarks, "bookmark", "bookmarks"),
    history: some(found.history, "page", "pages") + " from the last 90 days",
    passwords: some(found.passwords, "password", "passwords") + (found.primary ? ", behind your primary password" : ""),
  };
  for (const k of KINDS) {
    $("n-" + k).textContent = found[k] ? words[k] : "None found";
    $("do-" + k).checked = $("do-" + k).dataset.has = !!found[k];
    $("do-" + k).disabled = !found[k];
  }
  $("primary-row").dataset.needed = found.primary ? "yes" : "";
  ticked();
  $("choose").hidden = false;
}

function ticked() {
  $("primary-row").hidden = !($("primary-row").dataset.needed && $("do-passwords").checked);
  $("go").disabled = busy || !KINDS.some(k => $("do-" + k).checked);
}

async function look() {
  $("choose").hidden = true;
  $("wrong").textContent = "";
  say("Looking for DadsFam Browser on this computer…", true);
  const r = await helper({ what: "look" });
  if (!r) return say("Meerkat's helper didn't answer. Close Meerkat, open it again and come back here.", false, true);
  if (!r.ok) return say(r.problem, false, true);
  if (!r.found) return say("DadsFam Browser wasn't found on this computer, for you. If you use it under another name on this computer, sign in with that name first.", false, true);
  if (!KINDS.some(k => r[k])) return say("DadsFam Browser is on this computer, but it has no bookmarks, history or passwords yet.", false, true);
  say("");
  offer(r);
}

$("choose").addEventListener("submit", async ev => {
  ev.preventDefault();
  if (busy) return;
  busy = true;
  ticked();
  $("wrong").textContent = "";
  const ask = { what: "start", primary: $("primary-row").hidden ? "" : $("primary").value };
  for (const k of KINDS) ask[k] = $("do-" + k).checked;
  const r = await helper(ask);
  ask.primary = "";
  if (r?.ok) {
    $("primary").value = "";
    $("choose").hidden = true;
    say("Meerkat closes now, and opens again by itself in a moment…", true);
    // this tab comes back too after the restart: it then makes room for the one with #done
    chrome.storage.local.set({ bringOver: "done", bringAway: Date.now() });
    // still here after a while: it couldn't close (the helper wrote down why)
    setTimeout(async () => { const p = await helper({ what: "peek" }); busy = false; say(""); if (p?.last) show(p.last); else look(); }, 60000);
    return;
  }
  busy = false;
  ticked();
  $("wrong").textContent = r?.problem || "Meerkat's helper didn't answer. Nothing was changed.";
  if (r?.primary) $("primary").select();
});
$("choose").addEventListener("change", ticked);
$("look-again").addEventListener("click", look);
$("once-more").addEventListener("click", () => { $("result").hidden = true; look(); });
$("not-now").addEventListener("click", async () => {
  await chrome.storage.local.set({ bringOver: "no" });
  location.href = "start.html";
});
$("see-bookmarks").addEventListener("click", () => chrome.tabs.create({ url: "chrome://bookmarks/" }));
$("see-passwords").addEventListener("click", () => chrome.tabs.create({ url: "chrome://password-manager/passwords" }));

/** After the restart: true when another tab says what came over, so this one isn't needed. */
async function elsewhere() {
  for (let i = 0; i < 20; i++) {
    const tabs = await chrome.runtime.getContexts({ contextTypes: ["TAB"] });
    if (tabs.some(c => c.documentUrl?.endsWith("/import.html#done"))) return true;
    await new Promise(r => setTimeout(r, 500));
  }
  return false;
}

(async () => {
  const { bringAway } = await chrome.storage.local.get("bringAway");
  if (location.hash == "#done") {
    if (bringAway) setTimeout(() => chrome.storage.local.remove("bringAway"), 15000);
    const r = await helper({ what: "peek" });
    if (r?.last) { say(""); return show(r.last); }
  } else if (Date.now() - (bringAway || 0) < 600000 && performance.getEntriesByType("navigation")[0]?.type != "navigate") {
    // brought back by the restart, not opened by the person just now
    if (await elsewhere()) return chrome.tabs.remove((await chrome.tabs.getCurrent()).id);
    chrome.storage.local.remove("bringAway");
  }
  look();
})();
