/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* Asking AdsOff Shield DNS one question, the same test DadsFam Browser's Shield uses: "where is doubleclick.net?".
 * A Shield that works answers "nowhere" (0.0.0.0). */

export const SHIELD_DNS = "https://dns.dadsfam.co.za/dns-query/shield";

/** One DNS question, "what is the address of name?", written the way secure DNS wants it in a web address. */
export function question(name) {
  const b = [0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0];
  for (const part of name.split(".")) b.push(part.length, ...[...part].map(c => c.charCodeAt(0)));
  b.push(0, 0, 1, 0, 1);
  return btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** True when the answer means "blocked": no such name, no answer, or the address 0.0.0.0. */
export function isBlocked(buffer) {
  const v = new Uint8Array(buffer);
  if (v.length < 12) throw new Error("the answer is too short");
  const code = v[3] & 15, questions = (v[4] << 8) | v[5], answers = (v[6] << 8) | v[7];
  if (code == 3 || code == 5) return true;
  if (code) throw new Error("the server answered with error " + code);
  if (!answers) return true;
  const skipName = o => {
    while (o < v.length) {
      if (!v[o]) return o + 1;
      if ((v[o] & 0xc0) == 0xc0) return o + 2;
      o += v[o] + 1;
    }
    return o;
  };
  let o = 12;
  for (let i = 0; i < questions; i++) o = skipName(o) + 4;
  for (let i = 0; i < answers && o < v.length; i++) {
    o = skipName(o);
    const type = (v[o] << 8) | v[o + 1], len = (v[o + 8] << 8) | v[o + 9];
    o += 10;
    if ((type == 1 && len == 4) || (type == 28 && len == 16)) return v.subarray(o, o + len).every(x => !x);
    o += len;
  }
  return true;
}
