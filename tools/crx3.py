#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks and makes extension packages in the CRX3 format that the engine installs.

    python3 -I tools/crx3.py check FILE.crx [EXPECTED_ID]   prove that FILE.crx is signed by the key its ID comes from
    python3 -I tools/crx3.py id PUBLIC_KEY.der               the extension ID that belongs to a public key
    python3 -I tools/crx3.py unzip FILE.crx OUT.zip           the ZIP inside, after a successful check
    python3 -I tools/crx3.py pack DIR KEY.pem OUT.crx         pack a folder and sign it with KEY.pem (RSA; tests only)
    python3 -I tools/crx3.py key FILE.crx                      the signer's public key, as a manifest "key" value

An extension's ID is made from its public key, so "signed by the key its ID comes from" means: whoever holds the private
key behind this ID made exactly this file. The RSA signature is checked here in plain Python (PKCS #1 v1.5 with
SHA-256, the kind the engine itself checks), so the same check runs on Windows, where there is no openssl.

The code lives in app/dadsfam_meerkat/crx3.py, which the updater on people's computers uses too; this is the
command for DadsFam's own use.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from dadsfam_meerkat.crx3 import *  # noqa: E402,F401,F403
from dadsfam_meerkat import crx3 as _code  # noqa: E402

if __name__ == "__main__":
    sys.exit(_code.main(sys.argv))
