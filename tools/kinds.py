#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Makes the Shield's table of what kind of thing each blocked address is.

    python3 -I tools/kinds.py UBLOCK_FOLDER OUT.json

uBlock Origin decides what is blocked; this table only gives each block a name for the Shield's counters
(layer/extensions/meerkat/kinds.js reads it). It is made from the lists that come inside uBlock itself, so it needs no
download, and from one small table of DadsFam's own:
  scam           URLhaus (sites that spread malware) and uBlock's own badware list
  cryptominer    EasyPrivacy's own part for cryptomining ("easyprivacy_trackingservers_mining")
  fingerprinter  the EasyPrivacy rules its authors marked "Fingerprinting", and its rules for addresses that say so
  tracker        the rest of EasyPrivacy
  advert         EasyList
  social         layer/kinds/social.txt: the social networks' own addresses. The Shield only calls a block a social
                 tracker when the page that asked for it is not on that network itself.
A name found in more than one list gets the most telling kind, in the order above. Only a rule for a whole site names
the whole site, and only one without a limit to some kinds of requests ("$websocket", "$script"): such a rule is kept
as a pattern for that site's addresses, or for trackers and adverts as a site with rules for some of its addresses.
Some shared names are never called cryptominers whatever EasyPrivacy's mining part says of them (NEVER_MINER). Scam, cryptomining and fingerprinting rules for some addresses of a site (a malware file on github.com, a
channel on youtube.com, bankofamerica.com/cookie-id.js) are kept whole, as patterns for those very addresses, so the rest
of that site is never called a scam site or a fingerprinter. A site with tracker or advert rules for some of its
addresses only goes in a list of its own ("tracker_part", "advert_part"): its blocks get that kind, but AdsOff Shield
DNS failures for it don't count. Blocks that none of this can name are counted as "other".

Peter Lowe's list (pgl.yoyo.org), which uBlock Origin's own package also carries, is not used: its terms forbid any use
that could make anybody money, which the GNU GPL this table is under doesn't allow (NOTICE.txt).

    python3 -I tools/kinds.py --psl UBLOCK_FOLDER OUT.json
        the Public Suffix List that uBlock Origin carries, made compact for the Shield (layer/extensions/meerkat/psl.js):
        which site a name belongs to.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SOCIAL = os.path.join(HERE, "..", "layer", "kinds", "social.txt")

NAME = r"(?:(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z][a-z0-9-]{0,62}|(?:\d{1,3}\.){3}\d{1,3})"
FILTER = re.compile(r"^\|\|(" + NAME + r")\^(?:\$(.*))?$")
PART = re.compile(r"^\|\|(" + NAME + r")(?:\^|/)[^$]*?(?:\$(.*))?$")
HOSTS = re.compile(r"^(?:0\.0\.0\.0|127\.0\.0\.1)\s+(" + NAME + r")\s*$")

ORDER = ("scam", "cryptominer", "fingerprinter", "tracker", "advert")
EASYPRIVACY = "assets/thirdparties/easylist/easyprivacy.txt"
LISTS = [
    ("scam", "assets/thirdparties/urlhaus-filter/urlhaus-filter-online.txt"),
    ("scam", "assets/ublock/badware.min.txt"),
    ("tracker", EASYPRIVACY),
    ("advert", "assets/thirdparties/easylist/easylist.txt"),
]
# Big shared sites that lists name only by some of their addresses (a malware file on github.com, a scam channel on
# youtube.com): the table must never call the whole site a scam site, or every tracker blocked there would count as one
NEVER_SCAM = ("youtube.com", "www.youtube.com", "github.com", "raw.githubusercontent.com", "github.io", "google.com",
              "sites.google.com", "drive.google.com", "docs.google.com", "storage.googleapis.com", "amazonaws.com",
              "s3.amazonaws.com", "cloudfront.net", "netlify.app", "vercel.app", "pages.dev", "workers.dev",
              "dropbox.com", "cdn.discordapp.com", "discord.com", "mediafire.com", "blob.core.windows.net",
              "azureedge.net", "azurewebsites.net", "firebaseapp.com", "web.app", "cdn.jsdelivr.net", "unpkg.com",
              "wixsite.com", "tinyurl.com", "bit.ly", "glitch.me", "r2.dev", "b-cdn.net")
MINING = "easyprivacy_trackingservers_mining.txt"
# Names EasyPrivacy's mining part blocks (some of their requests, or from other sites) that are no cryptominers:
# Cloudflare's web analytics, and a dynamic DNS service whose names are people's own computers (a public suffix)
NEVER_MINER = ("cloudflareinsights.com", "duckdns.org")
# options that limit a rule to some kinds of requests: such a rule doesn't name the whole site. (A rule for a site's
# own pages, "$doc", does: it says the site itself is one not to open.)
TYPES = {"script", "image", "stylesheet", "css", "object", "xmlhttprequest", "xhr", "subdocument", "frame", "ping",
         "beacon", "websocket", "webrtc", "font", "media", "other", "inline-script", "inline-font", "object-subrequest",
         "popup", "popunder"}
# options of rules that change a request rather than block it, or take another rule away: they say nothing of the name
NOT_BLOCKING = {"badfilter", "redirect", "redirect-rule", "removeparam", "csp", "permissions", "header", "replace",
                "urltransform", "uritransform", "urlskip", "cname"}


OPTIONS = re.compile(r"^~?[a-z0-9_-]+(?:=[^,]*)?(?:,~?[a-z0-9_-]+(?:=[^,]*)?)*$", re.I)


def split_rule(rule):
    """A network rule's address and its options. The options start at the last "$", as uBlock Origin reads them, and
    only when what follows reads as options: in "||blob.core.windows.net/$web/*index.html$doc" the first "$" is part of
    the address (Azure's folder for websites is called $web), so the rule is for those index pages only, not for every
    address on blob.core.windows.net."""
    i = rule.rfind("$")
    if i > 0 and OPTIONS.match(rule[i + 1:]):
        return rule[:i], rule[i + 1:]
    return rule, ""


def useful(options):
    """A rule that applies on every site, or on every site but a few, says what the name is. A rule for some sites only
    (domain=news24.com) doesn't, and neither does one that doesn't block."""
    for opt in (options or "").split(","):
        key, _, value = opt.strip().partition("=")
        key = key.lstrip("~")
        if key in ("domain", "from") and any(d and not d.startswith("~") for d in value.split("|")):
            return False
        if key in NOT_BLOCKING:
            return False
    return True


def typed(options):
    """Whether a rule is limited to some kinds of requests (scripts, websockets...)."""
    return any(o.strip().partition("=")[0] in TYPES for o in (options or "").split(","))


def whole_site(line):
    """The name a rule blocks as a whole site ("||name^" with no limit to some kinds of requests), or ""."""
    m = FILTER.match(line.strip().lower())
    return m.group(1) if m and useful(m.group(2)) and not typed(m.group(2)) else ""


def names(lines):
    """Names with a rule for the whole site, and names with rules for some of their addresses (or kinds of requests)."""
    whole, part = set(), set()
    for line in lines:
        line = line.strip().lower()
        m = FILTER.match(line)
        if m:
            if useful(m.group(2)):
                (part if typed(m.group(2)) else whole).add(m.group(1))
            continue
        m = PART.match(line)
        if m:
            if useful(m.group(2)):
                part.add(m.group(1))
            continue
        m = HOSTS.match(line)
        if m and m.group(1) not in ("localhost", "local", "broadcasthost"):
            whole.add(m.group(1))
    return whole, part


def pattern(rule):
    """A network rule ("||cdn.example.com^*/fp.js") as a regular expression for the whole web address, or None for a
    rule that isn't a plain address rule (exceptions, rules written as regular expressions, rules for some sites)."""
    if rule.startswith(("@@", "!", "[")) or any(s in rule for s in ("##", "#@#", "#?#", "#$#", "#%#")):
        return None
    body, options = split_rule(rule)
    if not body or (body.startswith("/") and body.endswith("/") and len(body) > 2) or not useful(options):
        return None
    out = ""
    if body.startswith("||"):
        out, body = r"^[a-z][a-z0-9+.-]*:/+(?:[^/?#]*\.)?", body[2:]
    elif body.startswith("|"):
        out, body = "^", body[1:]
    end = ""
    if body.endswith("|"):
        end, body = "$", body[:-1]
    if len(body.replace("*", "")) < 4:          # too short to say anything
        return None
    for ch in body:
        if ch == "*":
            out += ".*"
        elif ch == "^":
            out += r"(?:[^\w.%-]|$)"
        elif ch in ".+?()[]{}\\|$/":
            out += "\\" + ch
        else:
            out += ch
    return out + end


def easyprivacy_parts(lines):
    """EasyPrivacy's cryptomining part, and the rules its authors put under a "Fingerprinting" note or that are about
    fingerprinting scripts by their own words."""
    mining, fingerprint = [], []
    section, note = "", ""
    for raw in lines:
        line = raw.strip()
        if line.startswith("! ***"):
            section, note = line, ""
            continue
        if line.startswith("!"):
            note = line
            continue
        if not line:
            note = ""
            continue
        if line.startswith("@@"):
            continue
        if MINING in section:
            mining.append(line)
        elif re.search(r"(?i)fingerprint", note) or re.search(r"(?i)fingerprint", line.partition("$")[0]):
            fingerprint.append(line)
    return mining, fingerprint


def social_table(path=SOCIAL):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            network, _, addresses = line.partition("\t")
            domains = addresses.split()
            if not network or not domains or any(not re.fullmatch(NAME, d) for d in domains):
                raise SystemExit(f"{path}: a line needs a name, a tab and addresses: {line!r}")
            rows.append(network + "\t" + " ".join(domains))
    return rows


# options that make a rule depend on more than the address (the server's IP address, a header, the method...): such a
# rule, written as a pattern for the address alone, would name far more than it blocks
CONDITIONAL = {"ipaddress", "header", "method", "denyallow", "strict1p", "strict3p"}


def rule_name(rule):
    """The name a "||name/..." rule is for, or "" for a rule that isn't tied to one name ("/fp.js")."""
    m = PART.match(rule.lower())
    return m.group(1) if m else ""


def address_rule(rule):
    """Whether a rule for some addresses can be kept as a pattern: no condition beyond the address, and a rule that
    starts with "||" but has no full name ("||com^", "||top^$doc,ipaddress=...") only when it names a path."""
    body, options = split_rule(rule)
    if any(o.strip().lstrip("~").partition("=")[0] in CONDITIONAL for o in options.split(",") if o.strip()):
        return False
    if body.startswith("||") and not rule_name(rule):
        return "/" in body[2:]
    return True


def build(folder):
    found, counts, texts = [], {}, {}
    for kind, rel in LISTS:
        path = os.path.join(folder, rel)
        if not os.path.exists(path):
            raise SystemExit(f"missing: {rel}")
        with open(path, encoding="utf-8", errors="replace") as f:
            texts[rel] = f.read().splitlines()
    mining, fingerprint = easyprivacy_parts(texts[EASYPRIVACY])
    if len(mining) < 20:
        raise SystemExit("EasyPrivacy's cryptomining part wasn't found; the list has changed and needs a look")
    never_miner = lambda rule: any(n == rule_name(rule) or rule_name(rule).endswith("." + n) for n in NEVER_MINER)
    mining = [rule for rule in mining if not never_miner(rule)]
    found.append(("cryptominer", "EasyPrivacy, cryptomining", *names(mining)))
    found.append(("fingerprinter", "EasyPrivacy, fingerprinting", *names(fingerprint)))
    for kind, rel in LISTS:
        found.append((kind, rel, *names(texts[rel])))
    found.sort(key=lambda item: ORDER.index(item[0]))        # the most telling kind first; the lists keep their order

    whole, some = {}, {}
    for kind, rel, w, part in found:                      # rules for a whole site
        n = 0
        for name in w:
            if name not in whole:
                whole[name] = kind
                n += 1
        counts[rel] = counts.get(rel, 0) + n
    for kind, rel, w, part in found:                      # sites with tracker or advert rules for some addresses only
        if kind not in ("tracker", "advert"):
            continue                                      # scam, cryptominer, fingerprinter: patterns, below
        n = 0
        for name in part:
            if name not in whole and name not in some:
                some[name] = kind
                n += 1
        counts[rel + " (some addresses)"] = n

    patterns = []
    scam_rules = [line.strip() for kind, rel in LISTS if kind == "scam" for line in texts[rel]]
    for kind, rules in (("scam", scam_rules), ("cryptominer", mining), ("fingerprinter", fingerprint)):
        seen = set()
        for rule in rules:
            if not rule or whole_site(rule) or HOSTS.match(rule.lower()):
                continue                      # a whole site: already in the table by its name
            if not address_rule(rule):
                continue
            p = pattern(rule)
            name = rule_name(rule)
            if p and (name, p) not in seen:
                seen.add((name, p))
                patterns.append(kind + "\t" + name + "\t" + p)
        counts[f"{kind} patterns for some addresses"] = len(seen)

    wrong = [n for n in NEVER_SCAM if whole.get(n) == "scam"]
    # a pattern that matches any address of such a site would do the same (a rule read wrongly, or written too wide)
    for line in patterns:
        kind, name, source = line.split("\t")
        if kind == "scam" and name and any(n == name or n.endswith("." + name) or name.endswith("." + n) for n in NEVER_SCAM):
            rx = re.compile(source, re.I)
            if rx.search(f"https://{name}/") or rx.search(f"https://{name}/a/b.js?x=1"):
                wrong.append(f"{name} (pattern {source})")
    if wrong:
        raise SystemExit("the table would call these whole sites scam sites: " + ", ".join(wrong))
    # and these never cryptominers: not by name, nor by a pattern for their addresses
    for n in NEVER_MINER:
        for host in (n, "static." + n, "myhouse." + n):
            url = f"https://{host}/beacon.min.js"
            if lookup(whole, host) == "cryptominer" or any(
                    line.split("\t")[0] == "cryptominer" and re.search(line.split("\t")[2], url, re.I) for line in patterns):
                wrong.append(host)
    if wrong:
        raise SystemExit("the table would call these cryptominers: " + ", ".join(wrong))
    table = {k: sorted(n for n, v in whole.items() if v == k) for k in ORDER}
    for k in ("tracker", "advert"):
        table[k + "_part"] = sorted(n for n, v in some.items() if v == k)
    table["patterns"] = patterns
    table["social"] = social_table()
    return table, counts


def lookup(table, host):
    """The kind of a name, or of the nearest parent name in the table (as kinds.js looks it up)."""
    while host:
        if host in table:
            return table[host]
        host = host.partition(".")[2]
    return ""


def _ascii(label):
    return label if label.isascii() else "xn--" + label.encode("punycode").decode("ascii")


def psl(folder):
    """The Public Suffix List uBlock Origin carries, as kinds.js's companion psl.js reads it: normal rules, wildcard
    rules without their "*.", exception rules without their "!", in ASCII (as the browser gives names)."""
    path = os.path.join(folder, "assets", "thirdparties", "publicsuffix.org", "list", "effective_tld_names.dat")
    normal, wild, exceptions = set(), set(), set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            rule = line.strip().split()[0] if line.strip() else ""
            if not rule or rule.startswith("//"):
                continue
            target = normal
            if rule.startswith("!"):
                target, rule = exceptions, rule[1:]
            elif rule.startswith("*."):
                target, rule = wild, rule[2:]
            name = ".".join(_ascii(label) for label in rule.lower().split("."))
            if not re.fullmatch(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*", name):
                raise SystemExit(f"the Public Suffix List has a rule that can't be read: {line.strip()!r}")
            target.add(name)
    if len(normal) < 5000 or "com" not in normal or "co.za" not in normal:
        raise SystemExit("uBlock Origin's Public Suffix List looks wrong; it needs a look")
    return {"normal": sorted(normal), "wild": sorted(wild), "except": sorted(exceptions)}


def main(argv):
    if len(argv) == 4 and argv[1] == "--psl":
        table = psl(argv[2])
        with open(argv[3], "w", encoding="utf-8") as f:
            json.dump({k: "\n".join(v) for k, v in table.items()}, f, separators=(",", ":"))
        print(" ".join(f"{k}: {len(v)}" for k, v in table.items()))
        return 0
    if len(argv) != 3:
        print(__doc__.strip())
        return 2
    table, counts = build(argv[1])
    out = {"made_from": "uBlock Origin's own lists", **{k: "\n".join(v) for k, v in table.items()}}
    with open(argv[2], "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    for rel, n in counts.items():
        print(f"{n:7d} from {rel}")
    print(" ".join(f"{k}: {len(v)}" for k, v in table.items()), f"({os.path.getsize(argv[2]) // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
