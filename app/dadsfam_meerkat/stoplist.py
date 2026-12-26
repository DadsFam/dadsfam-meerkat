# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam's stop list: engine, uBlock Origin and DadsFam versions that must not be installed, for example a build that
turned out to be broken. It is a small JSON file in DadsFam Meerkat's public repository, signed with Meerkat's release
key (the same "ed25519 KEYID BASE64" lines as SHA256SUMS.sig):

    https://raw.githubusercontent.com/DadsFam/dadsfam-meerkat/main/updates/stoplist.json
    https://raw.githubusercontent.com/DadsFam/dadsfam-meerkat/main/updates/stoplist.json.sig

    {"product": "dadsfam-meerkat", "serial": 2, "issued": "2026-12-20T00:00:00Z",
     "engine": ["159.0.8154.58-2"], "ublock": [], "layer": [], "note": "why, in a few words"}

"top" (since 1.2.0; older ones pass it over) names engines that are used, but with their own top bar instead of
DadsFam's: a tag or number as in "engine", a whole Chromium version ("160"), or "all".

The serial number only goes up. The highest one seen is remembered, and a list with a lower number is refused, so an
old list can't be passed off as the new one. It fails closed: without a list that is signed, readable and not older than
the last one, no new engine and no new uBlock Origin is installed (what is installed keeps working).

One case is different: when GitHub itself answers that the list isn't there (404: DadsFam's repository isn't public
yet, or was moved), a signed copy is used, the newest that passes the same checks: the one saved at the last good
fetch, or the one that came with the package. Without that, every first start would wait for DadsFam's repository."""
import json
import os
import re

from . import net, sigfile

URL = "https://raw.githubusercontent.com/DadsFam/dadsfam-meerkat/main/updates/stoplist.json"
LIMIT = 256 * 1024


class StopListError(Exception):
    def __init__(self, text, offline=False, status=None, retry_at=None):
        super().__init__(text)
        self.offline = offline            # nothing could be reached (rather than: something answered wrongly)
        self.status = status              # GitHub's answer when it answered but had no list (such as 404)
        self.retry_at = retry_at          # when GitHub asked to wait (403, 429): not before then


class StopList:
    def __init__(self, obj):
        self.serial = obj["serial"]
        self.engine = set(obj.get("engine", []))
        self.ublock = set(obj.get("ublock", []))
        self.layer = set(obj.get("layer", []))
        self.top = set(obj.get("top", []))
        self.note = obj.get("note", "")
        self.data = self.sig = None       # the list as GitHub sent it, to keep a copy of
        self.copy = None                  # the kept copy that was used instead, when GitHub had none


def parse(data, sig, key_raw, highest):
    """Checks a stop list and its signature; StopListError says what is wrong."""
    if len(data) > LIMIT:
        raise StopListError("the stop list is bigger than it may be")
    if not sigfile.verify(data, sig, key_raw):
        raise StopListError("the stop list isn't signed with DadsFam Meerkat's key")
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise StopListError("the stop list can't be read") from None
    if not isinstance(obj, dict) or obj.get("product") != "dadsfam-meerkat":
        raise StopListError("the stop list isn't DadsFam Meerkat's")
    serial = obj.get("serial")
    if not isinstance(serial, int) or isinstance(serial, bool) or serial < 1:
        raise StopListError("the stop list has no serial number")
    for k in ("engine", "ublock", "layer", "top"):
        v = obj.get(k, [])
        if not isinstance(v, list) or not all(isinstance(x, str) and re.fullmatch(r"[0-9A-Za-z._-]{1,40}", x) for x in v):
            raise StopListError(f"the stop list's {k} part can't be read")
    if serial < highest:
        raise StopListError(f"the stop list is older (number {serial}) than one seen before (number {highest})")
    return StopList(obj)


def kept_copy(copies, key_raw, highest):
    """The newest of the kept copies ((list path, signature path), ...) that passes every check, or None."""
    best = None
    for path, sig_path in copies:
        try:
            with open(path, "rb") as f:
                data = f.read(LIMIT + 1)
            with open(sig_path, "rb") as f:
                sig = f.read(4096)
            found = parse(data, sig, key_raw, highest)
        except (OSError, StopListError):
            continue
        if best is None or found.serial > best.serial:
            best, best.copy = found, path
    return best


def fetch(key_raw, highest, url=URL, copies=()):
    try:
        data = net.get(url, LIMIT)
        sig = net.get(url + ".sig", 4096)
    except net.NetError as e:
        if e.status == 404:
            found = kept_copy(copies, key_raw, highest)
            if found is not None:
                return found
        raise StopListError(f"the stop list couldn't be fetched ({e})", offline=e.offline, status=e.status,
                            retry_at=e.retry_at) from None
    found = parse(data, sig, key_raw, highest)
    found.data, found.sig = data, sig
    return found


def keep(found, folder):
    """Saves the list GitHub sent (with its signature), for when GitHub has none."""
    if found.data is None:
        return
    from . import util
    util.atomic_write(os.path.join(folder, "stoplist.json.sig"), found.sig.decode("ascii", "replace"), 0o600)
    with open(os.path.join(folder, "stoplist.json.tmp"), "wb") as f:
        f.write(found.data)
    util.replace(os.path.join(folder, "stoplist.json.tmp"), os.path.join(folder, "stoplist.json"))
