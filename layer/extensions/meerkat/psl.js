/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* Which site a name belongs to: its registrable domain (online.bank.example and smetrics.bank.example are both
 * bank.example; shop-a.github.io and shop-b.github.io are two sites), from the Public Suffix List that uBlock Origin
 * ships (data/psl.json, made compact by tools/build.py: normal rules, wildcard rules without their "*.", exception
 * rules without their "!", one per line each). The Shield uses it so that a block on the page's own site is counted
 * without writing that site's name down. This file has no browser parts, so DadsFam's tests run it as it is. */

export class Suffixes {
  constructor(t = {}) {
    const set = text => new Set(String(text || "").split("\n").filter(Boolean));
    this.normal = set(t.normal);
    this.wild = set(t.wild);
    this.except = set(t.except);
  }

  /** The registrable domain of a name (eTLD+1); a name that is itself a public suffix, or an address made of numbers,
   *  stays as it is. */
  site(host) {
    host = String(host || "").toLowerCase().replace(/\.$/, "");
    if (!host || /^[\d.]+$/.test(host) || host.includes(":")) return host;
    const labels = host.split(".");
    for (let i = 0; i < labels.length; i++) {
      const suffix = labels.slice(i).join(".");
      if (this.except.has(suffix)) return suffix;                        // "!www.ck": www.ck is a site
      const wild = i + 1 < labels.length && this.wild.has(labels.slice(i + 1).join("."));
      if (this.normal.has(suffix) || wild) return i > 0 ? labels.slice(i - 1).join(".") : host;
    }
    return labels.slice(-2).join(".");                                 // no rule: the last label is the suffix
  }

  /** Whether two names belong to the same site. */
  same(a, b) {
    const x = this.site(a), y = this.site(b);
    return !!x && x === y;
  }
}
