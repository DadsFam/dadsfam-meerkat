/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */
// Older Shield numbers for the report test: 89 earlier days of counts and 13 days of stopped addresses, the way an
// older Meerkat leaves them. Today's real numbers are kept. Run on a Meerkat page with tests/cdp.py, before the
// background has counted anything in this session (it keeps the numbers in memory and writes them back).
(async () => {
  const key = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const now = new Date(), days = {}, names = {};
  const old = await chrome.storage.local.get(["days", "names"]);
  for (let i = 1; i < 90; i++) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i, 12);
    const base = 40 + ((i * 37) % 90) + ([0, 6].includes(d.getDay()) ? 70 : 0);
    days[key(d)] = { advert: Math.round(base * .46), tracker: Math.round(base * .34), social: Math.round(base * .09),
      fingerprinter: Math.round(base * .03), cryptominer: i % 9 == 0 ? 1 : 0, scam: i % 13 == 0 ? 1 : 0, other: Math.round(base * .05) };
  }
  // one day kept by an older Meerkat, with only the first four kinds: it must still add up
  const four = key(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 40, 12));
  days[four] = { advert: 30, tracker: 20, scam: 1, other: 2 };
  const hosts = [["ad.doubleclick.net", "advert", 9], ["www.google-analytics.com", "tracker", 7], ["connect.facebook.net", "social", 4],
    ["securepubads.g.doubleclick.net", "advert", 6], ["static.hotjar.com", "tracker", 3], ["fpjscdn.net", "fingerprinter", 1],
    ["sb.scorecardresearch.com", "tracker", 3], ["ib.adnxs.com", "advert", 4], ["webminepool.com", "cryptominer", 1]];
  for (let i = 1; i < 14; i++) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i, 12);
    names[key(d)] = Object.fromEntries(hosts.map(([h, k, n]) => [h, [k, n + (i % 4)]]));
  }
  Object.assign(days, old.days || {});
  Object.assign(names, old.names || {});
  await chrome.storage.local.set({ days, names });
  return { days: Object.keys(days).length, names: Object.keys(names).length };
})()
