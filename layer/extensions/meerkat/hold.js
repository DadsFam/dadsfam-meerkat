// This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
// distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
//
// A link from another program, or an address given when the browser starts, comes here first (the starters send
// http and https addresses as hold.html#ADDRESS). The page is only asked for once uBlock Origin is ready to filter,
// usually within a second. Without this, a page opened together with the browser would load before uBlock is ready
// and be loaded again once it is, which asks the site for it twice: a one-time sign-in or confirmation link would be
// used up by the first load. This page replaces itself, so it isn't in the tab's history.

const UBO = "fkgkibajhfbepljeaefdnfnegdcjomkh";
const LONGEST = 20000;           // whatever happens, the page is opened after this long

const target = (() => {
  try {
    const u = new URL(location.hash.slice(1));
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch {
    return null;
  }
})();

const ready = () => new Promise(done => {
  try {
    chrome.runtime.sendMessage(UBO, { what: "hello" }, r => {
      void chrome.runtime.lastError;
      done(r instanceof Object && r.ok === true && r.ready === true);
    });
  } catch {
    done(false);
  }
});

(async () => {
  if (!target) {
    document.getElementById("words").textContent = "That address can't be opened here.";
    return;
  }
  document.title = new URL(target).host || "Opening…";
  const until = Date.now() + LONGEST;
  while (Date.now() < until && !(await ready())) {
    await new Promise(ok => setTimeout(ok, 150));
  }
  location.replace(target);
})();
