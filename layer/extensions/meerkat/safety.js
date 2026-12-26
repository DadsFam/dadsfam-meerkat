/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* The safety page. The engine's "managed" page opens this one instead (background.js); it says what Meerkat's policies
 * do, checks the two that block, and says how the engine's updates are going. */

import { UBO, engineState, engineStatus, ublockAbsence, ublockPrivate, ublockRunning } from "./common.js";
import { question, isBlocked, SHIELD_DNS } from "./dns.js";

const $ = id => document.getElementById(id);
const AGO = new Intl.RelativeTimeFormat("en-GB", { numeric: "auto" });

function state(row, s, words) {
  $(row).dataset.state = s;
  $(row).querySelector(".chip").textContent = words;
}

async function dns() {
  const stop = new AbortController(), late = setTimeout(() => stop.abort(), 6000), t0 = performance.now();
  try {
    const a = await fetch(`${SHIELD_DNS}?dns=${question("doubleclick.net")}`,
      { headers: { accept: "application/dns-message" }, cache: "no-store", credentials: "omit", signal: stop.signal });
    if (!a.ok) return state("row-dns", "bad", `Error ${a.status}`);
    const blocking = isBlocked(await a.arrayBuffer());
    state("row-dns", blocking ? "good" : "warn", blocking ? `Working, ${Math.round(performance.now() - t0)} ms` : "Lets adverts through");
  } catch (e) {
    state("row-dns", "bad", e.name == "AbortError" ? "No answer" : "Can't be reached");
  } finally {
    clearTimeout(late);
  }
}

async function ublock() {
  const version = await ublockRunning(4, 1500);
  state("row-ubo", version ? "good" : "bad", version ? `On, ${version}` : await ublockAbsence());
}

/** Both halves of the Shield must be allowed in private windows. A new profile allows them, but on Windows the engine
 *  takes that away (it only keeps the setting when the person makes it), so this says how to switch it on. */
async function privateWindows() {
  const meerkat = await chrome.extension.isAllowedIncognitoAccess(), ubo = await ublockPrivate();
  if (ubo === null) {
    state("row-private", "info", "Not known");
    $("private-text").textContent = "This can be checked once uBlock Origin is running.";
    return;
  }
  if (meerkat && ubo) return state("row-private", "good", "On");
  state("row-private", "warn", "Off");
  const which = !ubo && !meerkat ? ["uBlock Origin and DadsFam Meerkat aren't", "each of them"]
    : !ubo ? ["uBlock Origin isn't", "uBlock Origin"] : ["DadsFam Meerkat isn't", "DadsFam Meerkat"];
  $("private-text").textContent = `${which[0]} allowed in private windows, so there only AdsOff Shield DNS blocks. To ` +
    `switch it on, open Extensions, choose Details under ${which[1]} and switch on "Allow in private windows".`;
  $("open-extensions").hidden = false;
}

function since(t) {
  const s = (Date.parse(t) - Date.now()) / 1000;
  if (!isFinite(s)) return "";
  const m = s / 60, h = m / 60, d = h / 24;
  return Math.abs(m) < 60 ? AGO.format(Math.round(m), "minute") : Math.abs(h) < 24 ? AGO.format(Math.round(h), "hour") : AGO.format(Math.round(d), "day");
}

async function updates() {
  const s = await engineStatus(), layer = chrome.runtime.getManifest().version;
  if (!s) {
    $("updates-text").textContent = `DadsFam Meerkat ${layer}. It checks for a newer engine every day and only uses one that passes its checks.`;
    return;
  }
  const st = engineState(s);
  const checked = s.checked ? ` Last checked ${since(s.checked)}.` : "";
  const words = st.words && st.words != "Up to date." ? " " + st.words : " It only uses an engine that passes its checks.";
  // a new engine on which DadsFam's top bar and main menu don't work is used at once, with its own (app/dadsfam_meerkat/top.py)
  const top = s.own_top === false ? " DadsFam's top bar doesn't work with this engine yet, so you have the engine's own for now." : "";
  $("updates-text").textContent = `DadsFam Meerkat ${s.layer || layer} on engine ${s.engine || "?"}.` + checked + words + top;
  state("row-updates", { bad: "bad", warn: "warn", note: "good", good: "good" }[st.level], st.short);
}

const tab = url => chrome.tabs.create({ url });
$("open-settings").addEventListener("click", () => tab("chrome://settings/"));
$("open-import").addEventListener("click", () => { location.href = "import.html"; });
$("open-search").addEventListener("click", () => tab("chrome://settings/search"));
$("open-extensions").addEventListener("click", () => tab("chrome://extensions/"));
$("open-ublock").addEventListener("click", () => tab(`chrome-extension://${UBO}/dashboard.html`));
$("open-policy").addEventListener("click", () => tab("chrome://policy/"));

chrome.runtime.getPlatformInfo().then(info => { $("windows-note").hidden = info.os != "win"; }).catch(() => {});

dns();
ublock().then(privateWindows);
updates();
