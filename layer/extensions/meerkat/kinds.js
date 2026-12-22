/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* What kind of thing a blocked address is, for the Shield's counters, from data/kinds.json (tools/kinds.py makes it
 * from uBlock Origin's own lists). uBlock Origin decides what is blocked; this only names it.
 *
 *  - A name with a rule for the whole site gets that rule's kind: scam site, cryptominer, fingerprinter, tracker,
 *    advert. Only these names count when AdsOff Shield DNS stops a name (kindOf()'s second answer).
 *  - Rules for some addresses of a site only (a scam file on github.com, a YouTube channel on uBlock's badware list, a
 *    fingerprinting script) are kept whole, as patterns for those very addresses: the rest of that site is never called
 *    a scam site or a fingerprinter.
 *  - A site with tracker or advert rules for some of its addresses (youtube.com/api/stats/ads) gives that kind to the
 *    blocks on it, but doesn't count for DNS.
 * This file has no browser parts, so DadsFam's tests run it as it is (tests/quick.py). */

const WHOLE = ["scam", "cryptominer", "fingerprinter", "tracker", "advert"];

export class Kinds {
  constructor(t = {}) {
    this.whole = new Map();
    for (const k of WHOLE) for (const n of String(t[k] || "").split("\n")) if (n && !this.whole.has(n)) this.whole.set(n, k);
    this.some = new Map();
    for (const k of ["tracker", "advert"]) for (const n of String(t[k + "_part"] || "").split("\n")) if (n && !this.some.has(n)) this.some.set(n, k);
    // "kind \t name \t pattern": tried only for a blocked address on that name (or below it); a pattern without a name
    // (a script's file name, wherever it is) is tried for every address
    this.patterns = new Map();
    const anywhere = new Map();          // kind -> the sources of its patterns without a name, tried as one
    for (const line of String(t.patterns || "").split("\n")) {
      const [kind, name, source] = line.split("\t");
      if (!kind || source === undefined) continue;
      if (!name) {
        (anywhere.get(kind) || anywhere.set(kind, []).get(kind)).push(source);
        continue;
      }
      let re;
      try { re = new RegExp(source, "i"); } catch (e) { continue; }
      const list = this.patterns.get(name) || [];
      list.push([kind, re]);
      this.patterns.set(name, list);
    }
    this.anywhere = [];
    for (const [kind, sources] of anywhere) {
      try { this.anywhere.push([kind, new RegExp(sources.map(x => `(?:${x})`).join("|"), "i")]); } catch (e) { /* skipped */ }
    }
    this.networks = new Map();
    for (const line of String(t.social || "").split("\n")) {
      const [network, addresses] = line.split("\t");
      if (network && addresses) for (const d of addresses.split(" ")) this.networks.set(d, network);
    }
  }

  /** The name itself first, then each parent name: ads.example.co.za, example.co.za, co.za. */
  static lookUp(map, host) {
    for (let h = host || ""; h;) {
      const v = map.get(h);
      if (v) return v;
      const dot = h.indexOf(".");
      if (dot < 0) break;
      h = h.slice(dot + 1);
    }
    return "";
  }

  /** The first pattern for this very address, tried on the name and each parent name, then the ones without a name. */
  pattern(url, host) {
    for (let h = host || ""; h;) {
      for (const [kind, re] of this.patterns.get(h) || []) if (re.test(url)) return kind;
      const dot = h.indexOf(".");
      if (dot < 0) break;
      h = h.slice(dot + 1);
    }
    for (const [kind, re] of this.anywhere) if (re.test(url)) return kind;
    return "";
  }

  /** [kind, whole]: what a blocked request was, and whether a list blocks its whole name (only then does a DNS failure
   *  count). Scam sites, cryptominers and fingerprinters by name first, then the rules for that very address, then a
   *  social network's address on another site's page, then the lists' adverts and trackers. */
  kindOf(url, host, pageHost) {
    const byName = Kinds.lookUp(this.whole, host);
    if (byName == "scam" || byName == "cryptominer" || byName == "fingerprinter") return [byName, true];
    const byRule = this.pattern(url, host);
    if (byRule) return [byRule, !!byName];
    const network = Kinds.lookUp(this.networks, host);
    if (network && network != Kinds.lookUp(this.networks, pageHost || "")) return ["social", !!byName];
    return [byName || Kinds.lookUp(this.some, host) || "other", !!byName];
  }
}
