# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam's signature files, the same format as DadsFam Browser's: one line per signature,

    ed25519 KEYID BASE64

where KEYID is the first 16 hex digits of the SHA-256 of the 32 bytes of the public key and BASE64 the 64-byte
signature. Meerkat has a key of its own (packaging/release-key.pem); DadsFam Browser's key is never accepted here.
"""
import base64
import hashlib
import re

from . import ed25519

ED25519_DER = bytes.fromhex("302a300506032b6570032100")
LINE = re.compile(r"ed25519 ([0-9a-f]{16}) ([A-Za-z0-9+/]{86}==)")


def raw_public(pem):
    """The 32 bytes of an Ed25519 public key in a PEM file's text."""
    if isinstance(pem, bytes):
        pem = pem.decode("ascii")
    lines = [ln.strip() for ln in pem.splitlines() if ln.strip() and not ln.startswith("-----")]
    der = base64.b64decode("".join(lines), validate=True)
    if len(der) != 44 or not der.startswith(ED25519_DER):
        raise ValueError("that isn't an Ed25519 public key")
    return der[12:]


def key_id(raw):
    return hashlib.sha256(raw).hexdigest()[:16]


def verify(data, sig_text, raw):
    """True when one line of sig_text is a good signature of data by this key."""
    if isinstance(sig_text, bytes):
        if len(sig_text) > 4096:
            return False
        try:
            sig_text = sig_text.decode("ascii")
        except UnicodeDecodeError:
            return False
    want = key_id(raw)
    for line in sig_text.splitlines():
        m = LINE.fullmatch(line.strip())
        if not m or m.group(1) != want:
            continue
        signature = base64.b64decode(m.group(2))
        if len(signature) == 64 and ed25519.verify(raw, data, signature):
            return True
    return False


def parse_sums(text):
    """SHA256SUMS: name -> sha256. Every line has to look right, and no name may be there twice."""
    sums = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        m = re.fullmatch(r"([0-9a-f]{64})[ \t]+\*?([A-Za-z0-9._+-]{1,200})", line.strip())
        if not m:
            raise ValueError("SHA256SUMS doesn't look right")
        if m.group(2) in sums:
            raise ValueError("SHA256SUMS names a file twice")
        sums[m.group(2)] = m.group(1)
    return sums
