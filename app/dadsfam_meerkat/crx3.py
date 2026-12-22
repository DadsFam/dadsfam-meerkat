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
"""
import hashlib
import io
import os
import struct
import subprocess
import sys
import zipfile

MAGIC = b"Cr24"
SIGN_CONTEXT = b"CRX3 SignedData\x00"


# ---- the little bit of protobuf that a CRX3 header needs ----

def _varint(data, pos):
    shift = value = 0
    while True:
        if pos >= len(data):
            raise ValueError("the header ends in the middle of a number")
        b = data[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, pos
        shift += 7
        if shift > 63:
            raise ValueError("a number in the header is too long")


def _fields(data):
    pos = 0
    while pos < len(data):
        key, pos = _varint(data, pos)
        number, kind = key >> 3, key & 7
        if kind == 0:
            value, pos = _varint(data, pos)
        elif kind == 2:
            size, pos = _varint(data, pos)
            if pos + size > len(data):
                raise ValueError("a field runs past the end of the header")
            value, pos = data[pos:pos + size], pos + size
        elif kind == 1:
            value, pos = data[pos:pos + 8], pos + 8
        elif kind == 5:
            value, pos = data[pos:pos + 4], pos + 4
        else:
            raise ValueError(f"field kind {kind} isn't expected in a CRX header")
        yield number, value


def _put_varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _put_bytes(number, blob):
    return _put_varint(number << 3 | 2) + _put_varint(len(blob)) + blob


# ---- IDs ----

def id_of(public_key_der):
    digest = hashlib.sha256(public_key_der).digest()[:16]
    return "".join(chr(ord("a") + (b >> 4)) + chr(ord("a") + (b & 15)) for b in digest)


def _crx_id(public_key_der):
    return hashlib.sha256(public_key_der).digest()[:16]


# ---- reading ----

def parse(blob):
    if blob[:4] != MAGIC:
        raise ValueError("this isn't a CRX file")
    version, size = struct.unpack_from("<II", blob, 4)
    if version != 3:
        raise ValueError(f"CRX version {version}; only version 3 is accepted")
    header = blob[12:12 + size]
    if len(header) != size:
        raise ValueError("the file ends inside its header")
    archive = blob[12 + size:]
    rsa, ecdsa, signed = [], [], None
    for number, value in _fields(header):
        if number in (2, 3):
            proof = dict(_fields(value))
            (rsa if number == 2 else ecdsa).append((proof.get(1, b""), proof.get(2, b"")))
        elif number == 10000:
            signed = value
    if signed is None:
        raise ValueError("the header has no signed part")
    crx_id = dict(_fields(signed)).get(1)
    if not crx_id or len(crx_id) != 16:
        raise ValueError("the header doesn't say which extension this is")
    return {"rsa": rsa, "ecdsa": ecdsa, "signed": signed, "crx_id": crx_id, "archive": archive}


def _der_items(data):
    """The items of one DER SEQUENCE's contents: (tag, contents)."""
    pos, out = 0, []
    while pos < len(data):
        tag = data[pos]
        if pos + 1 >= len(data):
            raise ValueError("the key ends too early")
        n = data[pos + 1]
        pos += 2
        if n & 0x80:
            width = n & 0x7F
            if width == 0 or width > 4 or pos + width > len(data):
                raise ValueError("the key has a length that can't be right")
            n = int.from_bytes(data[pos:pos + width], "big")
            pos += width
        if pos + n > len(data):
            raise ValueError("the key ends too early")
        out.append((tag, data[pos:pos + n]))
        pos += n
    return out


RSA_OID = bytes.fromhex("2a864886f70d010101")
SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def _rsa_numbers(public_key_der):
    """n and e from a SubjectPublicKeyInfo holding an RSA key."""
    (tag, top), = _der_items(public_key_der)
    if tag != 0x30:
        raise ValueError("that isn't a public key")
    parts = _der_items(top)
    if len(parts) != 2 or parts[0][0] != 0x30 or parts[1][0] != 0x03:
        raise ValueError("that isn't a public key")
    algorithm = _der_items(parts[0][1])
    if not algorithm or algorithm[0] != (0x06, RSA_OID):
        raise ValueError("only RSA keys are accepted here")
    bits = parts[1][1]
    if not bits or bits[0] != 0:
        raise ValueError("that isn't a public key")
    (tag, seq), = _der_items(bits[1:])
    numbers = _der_items(seq)
    if tag != 0x30 or len(numbers) != 2 or numbers[0][0] != 0x02 or numbers[1][0] != 0x02:
        raise ValueError("that isn't an RSA key")
    return int.from_bytes(numbers[0][1], "big"), int.from_bytes(numbers[1][1], "big")


def rsa_verify(public_key_der, signature, message):
    """PKCS #1 v1.5 with SHA-256: the signature, raised to the key's power, has to be exactly the padded digest."""
    try:
        n, e = _rsa_numbers(public_key_der)
    except ValueError:
        return False
    k = (n.bit_length() + 7) // 8
    if n.bit_length() < 2048 or e < 3 or len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    digest = hashlib.sha256(message).digest()
    want = b"\x00\x01" + b"\xff" * (k - 3 - len(SHA256_INFO) - len(digest)) + b"\x00" + SHA256_INFO + digest
    return em == want


def check(path, expected=None):
    with open(path, "rb") as f:
        blob = f.read()
    return check_bytes(blob, expected)


def check_bytes(blob, expected=None):
    crx = parse(blob)
    message = SIGN_CONTEXT + struct.pack("<I", len(crx["signed"])) + crx["signed"] + crx["archive"]
    owner = None
    for key, sig in crx["rsa"]:
        if _crx_id(key) == crx["crx_id"]:
            owner = (key, sig)
    if owner is None:
        raise ValueError("no RSA key in the file matches the extension ID it claims")
    ext_id = id_of(owner[0])
    if expected and ext_id != expected:
        raise ValueError(f"this is extension {ext_id}, not {expected}")
    if not rsa_verify(owner[0], owner[1], message):
        raise ValueError("the signature doesn't match the contents")
    others = [id_of(k) for k, s in crx["rsa"] + crx["ecdsa"] if _crx_id(k) != crx["crx_id"]]
    return ext_id, others, crx["archive"], owner[0]


# ---- making ----

def _zip_folder(folder):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(folder):
            dirs.sort()
            for name in sorted(files):
                full = os.path.join(root, name)
                rel = os.path.relpath(full, folder).replace(os.sep, "/")
                info = zipfile.ZipInfo(rel, (2020, 1, 1, 0, 0, 0))   # the same bytes every time
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                with open(full, "rb") as f:
                    z.writestr(info, f.read())
    return out.getvalue()


def public_der(private_pem):
    r = subprocess.run(["openssl", "pkey", "-in", private_pem, "-pubout", "-outform", "DER"], capture_output=True, check=True)
    return r.stdout


def pack(folder, private_pem, out):
    archive = _zip_folder(folder)
    key = public_der(private_pem)
    signed = _put_bytes(1, _crx_id(key))
    message = SIGN_CONTEXT + struct.pack("<I", len(signed)) + signed + archive
    r = subprocess.run(["openssl", "dgst", "-sha256", "-sign", private_pem], input=message, capture_output=True, check=True)
    proof = _put_bytes(1, key) + _put_bytes(2, r.stdout)
    header = _put_bytes(2, proof) + _put_bytes(10000, signed)
    with open(out, "wb") as f:
        f.write(MAGIC + struct.pack("<II", 3, len(header)) + header + archive)
    return id_of(key)


def main(argv):
    if len(argv) < 3:
        print(__doc__.strip())
        return 2
    what = argv[1]
    try:
        if what == "check":
            ext_id, others, archive, _ = check(argv[2], argv[3] if len(argv) > 3 else None)
            print(f"good: signed by the key of extension {ext_id}" + (f"; also signed by {', '.join(others)}" if others else ""))
            names = zipfile.ZipFile(io.BytesIO(archive)).namelist()
            print(f"{len(names)} files inside")
        elif what == "id":
            with open(argv[2], "rb") as f:
                print(id_of(f.read()))
        elif what == "unzip":
            ext_id, others, archive, _ = check(argv[2])
            with open(argv[3], "wb") as f:
                f.write(archive)
            print(f"good: {ext_id}, ZIP written to {argv[3]}")
        elif what == "key":
            import base64
            print(base64.b64encode(check(argv[2])[3]).decode())
        elif what == "pack":
            print(pack(argv[2], argv[3], argv[4]))
        else:
            print(__doc__.strip())
            return 2
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        print(f"NOT GOOD: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
