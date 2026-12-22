#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Signs a release: writes SHA256SUMS and SHA256SUMS.sig in OUTDIR.

    python3 -I tools/sign_release.py OUTDIR PRIVATE_KEY [--public packaging/release-key.pem]

Made from DadsFam Browser's tool of the same name; DadsFam Meerkat has a release key of its own (Ed25519), kept at
../dadsfam-meerkat-keys/release-ed25519.pem next to this source folder (folder 0700, file 0600), never in the source, a
package or any folder a container mounts. Sign on DadsFam's own computer only, never inside a container.

SHA256SUMS is written first (one line per file, sha256sum's own format; .md files and the two signature files are left
out), then signed with the private key. The private key stays where it is: it is only handed to openssl by its path,
never read, copied or shown here. The signature is checked with this program's own Ed25519 code (the same that the
updater uses) and with openssl, against the public key in the source, before this ends, so a release can't go out
signed with the wrong key.

SHA256SUMS.sig has one line per signature: "ed25519 KEYID BASE64". KEYID is the first 16 hex digits of the SHA-256 of
the 32 bytes of the public key.
"""
import argparse
import base64
import hashlib
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "app"))
from dadsfam_meerkat import sigfile  # noqa: E402

NAMES = ("SHA256SUMS", "SHA256SUMS.sig")


def sign_file(path, private_key, public_pem, sig_path):
    """Signs one file (SHA256SUMS, or the stop list) and writes the "ed25519 KEYID BASE64" line to sig_path."""
    if os.stat(private_key).st_mode & 0o077:
        sys.exit(f"{private_key} can be read by others; it has to be mode 0600")
    derived = subprocess.run(["openssl", "pkey", "-in", private_key, "-pubout"], capture_output=True, check=True).stdout
    raw = sigfile.raw_public(public_pem)
    if sigfile.raw_public(derived) != raw:
        sys.exit("that private key doesn't belong to the public key in the source")
    with tempfile.TemporaryDirectory() as tmp:
        sig = os.path.join(tmp, "sig")
        subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", private_key, "-rawin", "-in", path, "-out", sig], check=True)
        pub = os.path.join(tmp, "pub.pem")
        with open(pub, "wb") as f:
            f.write(public_pem)
        subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", pub, "-rawin", "-in", path, "-sigfile", sig],
                       check=True, capture_output=True)
        with open(sig, "rb") as f:
            signature = f.read()
    if len(signature) != 64:
        sys.exit("openssl made a signature of the wrong size")
    line = f"ed25519 {sigfile.key_id(raw)} {base64.b64encode(signature).decode()}\n"
    with open(path, "rb") as f:
        if not sigfile.verify(f.read(), line, raw):
            sys.exit("the signature doesn't check out with DadsFam Meerkat's own code")
    with open(sig_path, "w", encoding="ascii", newline="\n") as f:
        f.write(line)
    return sigfile.key_id(raw)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("private_key")
    ap.add_argument("--public", default=os.path.join(ROOT, "packaging", "release-key.pem"))
    a = ap.parse_args(argv)
    with open(a.public, "rb") as f:
        public = f.read()
    files = sorted(n for n in os.listdir(a.outdir)
                   if n not in NAMES and not n.endswith(".md") and os.path.isfile(os.path.join(a.outdir, n)))
    if not files:
        sys.exit("nothing to sign")
    sums = os.path.join(a.outdir, "SHA256SUMS")
    with open(sums, "w", encoding="ascii", newline="\n") as f:
        for n in files:
            h = hashlib.sha256()
            with open(os.path.join(a.outdir, n), "rb") as g:
                for chunk in iter(lambda: g.read(1 << 20), b""):
                    h.update(chunk)
            f.write(f"{h.hexdigest()}  {n}\n")
    keyid = sign_file(sums, a.private_key, public, os.path.join(a.outdir, "SHA256SUMS.sig"))
    print(f"signed {len(files)} files with key {keyid}")


if __name__ == "__main__":
    main()
