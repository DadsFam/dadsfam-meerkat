#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The quick tests that every release runs (tools/release.py), with no network and no screen:

    python3 -I tests/quick.py [--crx uBlock0_X.chromium.crx] [--layer LAYER] [--engine UNPACKED_LINUX_ENGINE]

Without the options, the tests that need uBlock Origin's file, a built layer or an engine are left out (and say so).
"""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "app"))

from dadsfam_meerkat import brand, crx3, ed25519, engine, layer, layerupdate, net, sigfile, stoplist, ublock, util, winpolicy  # noqa: E402
from dadsfam_meerkat import bringover, colours, edgedata, graphics, olddata, pages, pak, top, update  # noqa: E402
import array  # noqa: E402
import socket  # noqa: E402
import sqlite3  # noqa: E402
import struct  # noqa: E402
import threading  # noqa: E402
import types  # noqa: E402

TESTS = []
ARGS = {}


def test(fn):
    TESTS.append(fn)
    return fn


def needs(*names):
    missing = [n for n in names if not ARGS.get(n)]
    if missing:
        raise Skip(f"needs --{' --'.join(missing)}")


class Skip(Exception):
    pass


def openssl_key(tmp, name="k.pem"):
    path = os.path.join(tmp, name)
    subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", path], check=True, capture_output=True)
    pub = subprocess.run(["openssl", "pkey", "-in", path, "-pubout"], check=True, capture_output=True).stdout
    return path, sigfile.raw_public(pub)


def openssl_sign(key, data, tmp):
    src, sig = os.path.join(tmp, "data"), os.path.join(tmp, "sig")
    with open(src, "wb") as f:
        f.write(data)
    subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", src, "-out", sig], check=True)
    with open(sig, "rb") as f:
        return f.read()


def sig_line(raw, signature):
    return f"ed25519 {sigfile.key_id(raw)} {base64.b64encode(signature).decode()}\n"


# ------------------------------------------------------------------------------------------------ signatures

@test
def ed25519_rfc8032_vectors():
    vectors = [("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
                "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
               ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
                "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")]
    for pk, msg, sig in vectors:
        pk, msg, sig = bytes.fromhex(pk), bytes.fromhex(msg), bytes.fromhex(sig)
        assert ed25519.verify(pk, msg, sig)
        assert not ed25519.verify(pk, msg + b"x", sig)
        assert not ed25519.verify(pk, msg, sig[:63] + bytes([sig[63] ^ 1]))
        s = int.from_bytes(sig[32:], "little") + ed25519.L          # the same signature with s + L: refused
        assert not ed25519.verify(pk, msg, sig[:32] + s.to_bytes(32, "little"))


@test
def sigfile_lines_from_openssl():
    with tempfile.TemporaryDirectory() as tmp:
        key, raw = openssl_key(tmp)
        other, raw2 = openssl_key(tmp, "other.pem")
        data = os.urandom(3000)
        line = sig_line(raw, openssl_sign(key, data, tmp))
        assert sigfile.verify(data, line, raw)
        assert not sigfile.verify(data + b"!", line, raw)
        assert not sigfile.verify(data, line, raw2)                  # another key's id isn't ours
        forged = sig_line(raw2, openssl_sign(other, data, tmp)).replace(sigfile.key_id(raw2), sigfile.key_id(raw))
        assert not sigfile.verify(data, forged, raw)                 # our id on another key's signature
        assert not sigfile.verify(data, "ed25519 " + sigfile.key_id(raw) + " AAAA\n", raw)
        assert sigfile.verify(data, "# a comment\n" + sig_line(raw2, openssl_sign(other, data, tmp)) + line, raw)


@test
def release_key_is_ed25519():
    with open(os.path.join(ROOT, "packaging", "release-key.pem"), encoding="ascii") as f:
        raw = sigfile.raw_public(f.read())
    assert len(raw) == 32


@test
def sums_format():
    good = f"{'a' * 64}  dadsfam-meerkat-1.0.0-1.x86_64.rpm\n{'b' * 64}  SHA256SUMS.extra\n"
    assert sigfile.parse_sums(good)["dadsfam-meerkat-1.0.0-1.x86_64.rpm"] == "a" * 64
    for bad in (f"{'a' * 63}  x\n", f"{'a' * 64}  x\n{'b' * 64}  x\n", f"{'a' * 64}  ../x\n", "rubbish\n"):
        try:
            sigfile.parse_sums(bad)
            raise AssertionError(f"accepted: {bad!r}")
        except ValueError:
            pass


# ------------------------------------------------------------------------------------------------ the stop list

@test
def stop_list_rules():
    with tempfile.TemporaryDirectory() as tmp:
        key, raw = openssl_key(tmp)
        other, _ = openssl_key(tmp, "other.pem")

        def make(obj, k=key):
            data = json.dumps(obj).encode()
            return data, sig_line(raw, openssl_sign(k, data, tmp)).encode()
        ok = {"product": "dadsfam-meerkat", "serial": 5, "engine": ["159.0.8154.58-2"], "ublock": [], "layer": []}
        s = stoplist.parse(*make(ok), raw, 5)
        assert s.serial == 5 and "159.0.8154.58-2" in s.engine
        for obj, highest, k, why in ((ok, 6, key, "older"), (ok, 0, other, "signed"),
                                     (dict(ok, product="x"), 0, key, "isn't"), (dict(ok, serial="5"), 0, key, "serial"),
                                     (dict(ok, engine=["$(rm -rf /)"]), 0, key, "engine")):
            try:
                stoplist.parse(*make(obj, k), raw, highest)
                raise AssertionError(f"accepted ({why})")
            except stoplist.StopListError as e:
                assert why in str(e), (why, str(e))


@test
def published_stop_list_is_signed():
    path = os.path.join(ROOT, "updates", "stoplist.json")
    with open(os.path.join(ROOT, "packaging", "release-key.pem"), encoding="ascii") as f:
        raw = sigfile.raw_public(f.read())
    with open(path, "rb") as f, open(path + ".sig", "rb") as g:
        s = stoplist.parse(f.read(), g.read(), raw, 0)
    assert s.serial >= 1


@test
def stop_list_kept_copy_only_for_404():
    """GitHub's 404 (DadsFam's repository not public yet): the newest signed copy is used. Anything else fails closed."""
    with tempfile.TemporaryDirectory() as tmp:
        key, raw = openssl_key(tmp)
        copies = []
        for n, serial in (("a", 3), ("b", 4)):
            data = json.dumps({"product": "dadsfam-meerkat", "serial": serial, "engine": [], "ublock": [], "layer": []}).encode()
            with open(os.path.join(tmp, n), "wb") as f:
                f.write(data)
            with open(os.path.join(tmp, n + ".sig"), "wb") as f:
                f.write(sig_line(raw, openssl_sign(key, data, tmp)).encode())
            copies.append((os.path.join(tmp, n), os.path.join(tmp, n + ".sig")))
        real_get = net.get
        try:
            for error, used in ((net.NetError("404", status=404), True), (net.NetError("down", offline=True), False),
                                (net.NetError("500", status=500), False), (net.NetError("tls"), False)):
                def fail(*a, error=error, **kw):
                    raise error
                net.get = fail
                try:
                    found = stoplist.fetch(raw, 0, copies=copies)
                    assert used and found.serial == 4 and found.copy == copies[1][0], (error, found.serial)
                except stoplist.StopListError:
                    assert not used, error
            net.get = lambda *a, **kw: (_ for _ in ()).throw(net.NetError("404", status=404))
            try:
                stoplist.fetch(raw, 5, copies=copies)          # both copies older than the newest list seen
                raise AssertionError("an older copy was used")
            except stoplist.StopListError:
                pass
        finally:
            net.get = real_get


class FakeAnswer:
    def __init__(self, status, headers=None, body=b""):
        self.status, self.headers, self.body = status, {k.lower(): v for k, v in (headers or {}).items()}, body

    def getheader(self, name, default=None):
        return self.headers.get(name.lower(), default)

    def read(self, n=-1):
        return self.body


@test
def github_rate_limit_answers():
    """GitHub's own answers when its limit is reached (docs.github.com, "Rate limits for the REST API"), and others."""
    now = 1_800_000_000
    cases = [(FakeAnswer(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(now + 1200)}), now + 1200),
             (FakeAnswer(429, {"Retry-After": "90"}), now + 90),
             (FakeAnswer(403, {"Retry-After": "5"}), now + 60),                       # never less than a minute
             (FakeAnswer(429, {}), now + 3600),                                       # no hint: an hour
             (FakeAnswer(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(now + 9 * 86400)}), now + 86400),
             (FakeAnswer(403, {}, b'{"message":"You have exceeded a secondary rate limit."}'), now + 3600)]
    for answer, want in cases:
        assert net._limited(answer), answer.headers
        assert abs(net._retry_at(answer, now) - want) < 1, (answer.status, answer.headers, net._retry_at(answer, now), want)
    for answer in (FakeAnswer(403, {}, b"<Error><Code>AuthenticationFailed</Code></Error>"),   # the file host's 403
                   FakeAnswer(403, {"X-RateLimit-Remaining": "12"}, b'{"message":"Resource not accessible"}'),
                   FakeAnswer(404, {"X-RateLimit-Remaining": "0"}), FakeAnswer(500, {"Retry-After": "30"})):
        assert not net._limited(answer), (answer.status, answer.headers)
    e = net.NetError("x", status=429, retry_at=now + 60)
    assert e.wait and not net.NetError("x", status=403).wait


@test
def github_feeds_and_etags():
    """GitHub's Atom feeds of releases (they don't count against the API's 60 an hour), and answers kept by ETag."""
    feed = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/" xml:lang="en-US">
  <id>tag:github.com,2008:https://github.com/gorhill/uBlock/releases</id>
  <entry>
    <id>tag:github.com,2008:Repository/33263118/1.78.1b0</id>
    <updated>2026-12-22T01:32:41Z</updated>
    <link rel="alternate" type="text/html" href="https://github.com/gorhill/uBlock/releases/tag/1.78.1b0"/>
    <title>uBlock Origin 1.78.1b0 (a title that isn't the tag)</title>
  </entry>
  <entry>
    <id>tag:github.com,2008:Repository/33263118/1.78.0</id>
    <updated>2026-12-20T23:41:32Z</updated>
    <link rel="alternate" type="text/html" href="https://github.com/gorhill/uBlock/releases/tag/1.78.0"/>
    <title>1.78.0</title>
  </entry>
</feed>"""
    real_get = net.get
    try:
        net.get = lambda url, limit, accept_missing=False, cache=None: feed
        assert net.feed_tags(ublock.FEED) == ["1.78.1b0", "1.78.0"]
        net.get = lambda url, limit, accept_missing=False, cache=None: None
        assert net.feed_tags(layerupdate.FEED, accept_missing=True) is None
        assert layerupdate.latest(fetch=None) is None                # 404 from the API: no DadsFam updates yet
        net.get = lambda url, limit, accept_missing=False, cache=None: b"<html>not a feed"
        try:
            net.feed_tags(ublock.FEED)
            raise AssertionError("a page that isn't a feed was read as one")
        except net.NetError:
            pass
    finally:
        net.get = real_get
    with tempfile.TemporaryDirectory() as tmp:
        c = net.Cache(os.path.join(tmp, "cache.json"))
        c.put("https://github.com/x.atom", 'W/"abc"', feed)
        again = net.Cache(os.path.join(tmp, "cache.json"))
        assert again.etag("https://github.com/x.atom") == 'W/"abc"' and again.body("https://github.com/x.atom") == feed
        assert again.etag("https://github.com/other") is None and again.body("https://github.com/other") is None
        c.put("https://github.com/y", None, b"no etag, not kept")
        assert net.Cache(os.path.join(tmp, "cache.json")).etag("https://github.com/y") is None


@test
def github_redirects_are_checked():
    """Every step of GitHub's redirects is checked before anything is sent (no network needed to refuse these)."""
    for url in ("http://release-assets.githubusercontent.com/x", "https://example.org/x",
                "https://release-assets.githubusercontent.com:8443/x", "https://a:b@release-assets.githubusercontent.com/x",
                "https://github.com.example.org/x", "https://objects.githubusercontent.com.evil/x"):
        try:
            net._open(url)
            raise AssertionError(f"{url} was fetched")
        except net.NetError as e:
            assert "not one of GitHub's addresses" in str(e), (url, str(e))
    assert {"github.com", "api.github.com", "raw.githubusercontent.com", "release-assets.githubusercontent.com",
            "objects.githubusercontent.com"} <= net.HOSTS


# ------------------------------------------------------------------------------------------------ engine records

def release(tag, name=None, sha="a" * 64, published="2026-12-18T09:00:00Z", size=167_000_000, draft=False, digest=True):
    name = name or engine.file_name("linux", tag)
    return {"tag_name": tag, "draft": draft, "prerelease": False, "published_at": published,
            "assets": [{"name": name, "size": size, "digest": f"sha256:{sha}" if digest else None,
                        "updated_at": published, "created_at": published,
                        "browser_download_url": f"https://github.com/ungoogled-software/ungoogled-chromium-portablelinux/releases/download/{tag}/{name}"}]}


def ini(tag, name=None, sha="a" * 64, url=None, when="2026-12-18T09:05:00.1"):
    name = name or engine.file_name("linux", tag)
    url = url or f"https://github.com/ungoogled-software/ungoogled-chromium-portablelinux/releases/download/{tag}/{name}"
    return f"[_metadata]\npublication_time = {when}\n\n[{name}]\nurl = {url}\nsha256 = {sha}\n".encode()


@test
def engine_checks():
    now = util.parse_time("2026-12-20T12:00:00Z")
    rels = [release("159.0.8154.112-1", sha="1" * 64, published="2026-12-20T00:00:00Z"),
            release("159.0.8154.107-1", sha="2" * 64),
            release("159.0.8154.58-2", name=engine.file_name("linux", "159.0.8154.58-1"), sha="3" * 64),
            release("159.0.8154.58-1", sha="4" * 64),
            release("158.0.8127.107-1", digest=False),
            release("158.0.8127.88-1", draft=True)]
    found = {c.tag: c for c in engine.candidates("linux", rels)}
    assert list(found) == ["159.0.8154.112-1", "159.0.8154.107-1", "159.0.8154.58-2", "159.0.8154.58-1",
                           "158.0.8127.107-1", "158.0.8127.88-1"]
    assert not found["159.0.8154.112-1"].refused and not found["159.0.8154.107-1"].refused
    assert "name for another version" in found["159.0.8154.58-2"].refused[0]
    assert any("different checksums" in r for r in found["159.0.8154.58-1"].refused)
    assert "no checksum" in found["158.0.8127.107-1"].refused[0]
    assert "draft" in found["158.0.8127.88-1"].refused[0]
    c = found["159.0.8154.112-1"]
    engine.check_builds(c, engine.builds_record("linux", c.tag, lambda url: ini(c.tag, sha="1" * 64, when="2026-12-20T00:05:00.5")))
    assert not c.refused
    engine.check_time(c, now)
    assert c.refused and "24 hours" in c.refused[0]
    c = found["159.0.8154.107-1"]
    engine.check_builds(c, engine.builds_record("linux", c.tag, lambda url: ini(c.tag, sha="9" * 64)))
    assert "another checksum" in c.refused[0]
    c = engine.candidates("linux", rels)[1]
    engine.check_builds(c, engine.builds_record("linux", c.tag, lambda url: None))
    assert "doesn't have it" in c.refused[0]
    c = engine.candidates("linux", rels)[1]
    engine.check_builds(c, engine.builds_record("linux", c.tag, lambda url: ini(c.tag, sha="2" * 64, url="https://example.com/x")))
    assert "another address" in c.refused[0]
    c = engine.candidates("linux", rels, remembered={c.name: "f" * 64})[1]
    assert any("seen before" in r for r in c.refused)
    c = engine.candidates("linux", rels)[1]
    engine.check_builds(c, engine.builds_record("linux", c.tag, lambda url: ini(c.tag, sha="2" * 64)))
    engine.check_time(c, now)
    assert not c.refused
    assert engine.builds_names("159.0.8154.58-1.1") == ["159.0.8154.58-1.1", "159.0.8154.58-1"]


@test
def behind_days():
    t = util.parse_time
    tags = [("159.0.8154.112-1", t("2026-12-17T23:35:52Z")), ("159.0.8154.107-1", t("2026-12-17T16:50:43Z")),
            ("159.0.8154.58-1", t("2026-12-09T17:06:33Z")), ("158.0.8127.107-1", t("2026-12-02T18:06:02Z"))]
    now = t("2026-12-20T12:00:00Z")
    assert engine.behind("159.0.8154.112-1", tags, now) == (0, "159.0.8154.112-1")
    assert engine.behind("159.0.8154.107-1", tags, now)[0] == 2
    assert engine.behind("158.0.8127.107-1", tags, now)[0] == 10
    assert engine.behind("158.0.8127.107-1", tags, t("2027-01-01T00:00:00Z"))[0] == 22
    assert engine.behind("159.0.8154.58-1.1", tags, now)[0] == 2       # Windows builds carry one more number


@test
def unpack_refuses_strange_names():
    with tempfile.TemporaryDirectory() as tmp:
        def tar(members):
            path = os.path.join(tmp, "e.tar.xz")
            with tarfile.open(path, "w:xz") as t:
                for name, kind, target in members:
                    info = tarfile.TarInfo(name)
                    if kind == "file":
                        info.size = 1
                        info.mode = 0o755
                        t.addfile(info, io.BytesIO(b"x"))
                    else:
                        info.type, info.linkname = tarfile.SYMTYPE, target
                        t.addfile(info)
            return path
        good = tar([("e/chrome", "file", None), ("e/chromedriver", "file", None), ("e/locales/en-US.pak", "file", None)])
        dest = engine.unpack(good, os.path.join(tmp, "ok"), "linux")
        assert os.path.exists(os.path.join(dest, "chrome")) and not os.path.exists(os.path.join(dest, "chromedriver"))
        for bad in ([("e/chrome", "file", None), ("e/../evil", "file", None)],
                    [("e/chrome", "file", None), ("/etc/evil", "file", None)],
                    [("e/chrome", "file", None), ("e/l", "link", "/etc/passwd")],
                    [("e/chrome", "file", None), ("e/l", "link", "../../x")],
                    [("a/chrome", "file", None), ("b/chrome", "file", None)]):
            try:
                engine.unpack(tar(bad), os.path.join(tmp, "bad"), "linux")
                raise AssertionError(f"accepted {bad}")
            except ValueError:
                assert not os.path.exists(os.path.join(tmp, "bad"))
        for evil in ("e/../../evil.dll", "e/D:evil.dll", "e/sub/C:\\Windows\\evil.dll", "e/x::$DATA"):
            z = os.path.join(tmp, "e.zip")
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("e/chrome.exe", b"x")
                zf.writestr(evil, b"x")
            try:
                engine.unpack(z, os.path.join(tmp, "bad"), "windows")
                raise AssertionError(f"accepted a zip with {evil}")
            except ValueError:
                assert not os.path.exists(os.path.join(tmp, "bad"))


# ------------------------------------------------------------------------------------------------ uBlock Origin

@test
def ublock_signature_and_patch():
    needs("crx")
    with open(ARGS["crx"], "rb") as f:
        blob = f.read()
    version = ublock.version_of(ARGS["crx"])
    archive, key = ublock.check_file(blob, version)
    bad = bytearray(blob)
    bad[len(bad) // 2] ^= 0xFF
    for b, expected in ((bytes(bad), "signature"),):
        try:
            crx3.check_bytes(b, ublock.UBO_ID)
            raise AssertionError("a changed file was accepted")
        except ValueError as e:
            assert expected in str(e) or "can't" in str(e) or "isn't" in str(e)
    try:
        ublock.check_file(blob, "0.0.1")
        raise AssertionError("the wrong version was accepted")
    except ValueError:
        pass
    with tempfile.TemporaryDirectory() as tmp:
        lay = os.path.join(tmp, "layer")
        os.makedirs(os.path.join(lay, "ublock", "replace", "css"))
        for name in ("dadsfam-bridge.js", "dadsfam-filters.txt"):
            shutil.copyfile(os.path.join(ROOT, "layer", "ublock", name), os.path.join(lay, "ublock", name))
        with open(os.path.join(lay, "ublock", "replace", "document-blocked.html"), "w") as f:
            f.write("<p>ours</p>")
        with open(os.path.join(lay, "ublock", "replace", "css", "new.css"), "w") as f:
            f.write("p{}")
        # shield-rr-4: the package carries a plain archive made from the signed .crx, without Peter Lowe's list, with
        # uBlock's key in its manifest; it is taken from the package's own folder only, and a .crx still needs the
        # signature
        bundled, bv, left_out = ublock.bundle(blob, os.path.join(lay, "ublock"))
        assert bv == version and os.path.basename(bundled) == ublock.bundled_name(version), bundled
        assert left_out and all(n.startswith("assets/thirdparties/pgl.yoyo.org/") for n in left_out), left_out
        with zipfile.ZipFile(bundled) as z:
            names = z.namelist()
            assert not any("pgl.yoyo.org" in n for n in names) and "manifest.json" in names
            assert crx3.id_of(base64.b64decode(json.loads(z.read("manifest.json"))["key"])) == ublock.UBO_ID
        assert ublock.version_of(bundled, os.path.join(lay, "ublock")) == version
        elsewhere = os.path.join(tmp, "downloads")
        os.makedirs(elsewhere)
        shutil.copyfile(bundled, os.path.join(elsewhere, os.path.basename(bundled)))
        assert ublock.version_of(os.path.join(elsewhere, os.path.basename(bundled)), os.path.join(lay, "ublock")) is None
        assert ublock.version_of(bundled) is None                       # no package folder given: not taken
        again, _, _ = ublock.bundle(blob, elsewhere)                    # the same bytes each time (reproducible)
        assert open(again, "rb").read() == open(bundled, "rb").read()
        v = ublock.patch(bundled, os.path.join(tmp, "u"), "gcoddafgjllbchdobjffmkpfhhnkmolf", lay, "9.9.9", "2026-12-20", lambda s: None)
        assert v == version
        try:
            ublock.patch(os.path.join(elsewhere, os.path.basename(bundled)), os.path.join(tmp, "u3"), "x", lay, "9.9.9",
                         "2026-12-20", lambda s: None)
            raise AssertionError("a plain archive from outside the package was accepted")
        except ValueError:
            pass
        changes = util.read_text(os.path.join(tmp, "u", "DADSFAM-CHANGES.txt"))
        assert "document-blocked.html: replaced" in changes and "css/new.css: new" in changes and "2026-12-20" in changes
        assert "when DadsFam Meerkat was built" in changes
        # the critic: the person's own filters are theirs. DadsFam's three Google sign-in rules are a list of their own,
        # read from uBlock's folder, never fetched, and kept when uBlock fetches its list of lists
        policy = json.loads(util.read_text(os.path.join(ROOT, "layer", "policies", "managed", "dadsfam-meerkat.json")))
        over = policy["3rdparty"]["extensions"][ublock.UBO_ID]["toOverwrite"]
        assert "filters" not in over and ublock.OWN_LIST in over["filterLists"] and "user-filters" in over["filterLists"]
        own = util.read_text(os.path.join(tmp, "u", *ublock.OWN_LIST_FILE.split("/")))
        assert "||accounts.google.com/gsi/iframe/select$subdocument" in own and "##div#credential_picker_container" in own
        entry = json.loads(util.read_text(os.path.join(tmp, "u", "assets", "assets.json")))[ublock.OWN_LIST]
        assert entry["contentURL"] == [ublock.OWN_LIST_FILE] and not any("://" in u for u in entry["contentURL"])
        man = json.loads(util.read_text(os.path.join(tmp, "u", "manifest.json")))
        assert "update_url" not in man and crx3.id_of(base64.b64decode(man["key"])) == ublock.UBO_ID
        assert "gcoddafgjllbchdobjffmkpfhhnkmolf" in util.read_text(os.path.join(tmp, "u", "js", "dadsfam-bridge.js"))
        assert "self.location.reload()" in util.read_text(os.path.join(tmp, "u", "js", "vapi-background.js"))
        # Peter Lowe's list (McRae GPL, no use that makes money) isn't in the installed copy, nor offered by it
        assert not os.path.exists(os.path.join(tmp, "u", "assets", "thirdparties", "pgl.yoyo.org"))
        assets = json.loads(util.read_text(os.path.join(tmp, "u", "assets", "assets.json")))
        assert "plowe-0" not in assets and "easylist" in assets and "ublock-badware" in assets
        assert "pgl.yoyo.org/: removed" in changes and "plowe-0 (Peter Lowe's list) removed" in changes
        # ... nor let back in when uBlock Origin fetches its list of lists from the web: run its own registry code on
        # a list of lists that has it, and see what uBlock would keep
        code = util.read_text(os.path.join(tmp, "u", "js", "assets.js"))
        start = code.index("function updateAssetSourceRegistry(")
        body = code[start:code.index("const oldDict", start)]
        assert 'delete newDict[key]' in body and '"plowe-0"' in body and "js/assets.js: two lines added" in changes
        store = util.read_text(os.path.join(tmp, "u", "js", "storage.js"))
        start = store.index("        bin.selectedFilterLists = Array.from(new Set([")
        merge = store[store.rindex("\n", 0, store.rindex("const ownLists", 0, start)) + 1:store.index(";\n", start) + 2]
        if shutil.which("node"):
            probe = (body + "return newDict; }\nconst out = updateAssetSourceRegistry(JSON.stringify({'assets.json': {},"
                     " 'plowe-0': {content: 'filters'}, easylist: {content: 'filters'}}));\n"
                     "console.log(JSON.stringify(Object.keys(out).sort()));\n")
            r = subprocess.run(["node", "-e", probe], capture_output=True, text=True, timeout=60)
            assert r.stdout.strip() == '["assets.json","dadsfam-0","easylist"]', (r.stdout, r.stderr)
            # uBlock's own start with DadsFam's policy: DadsFam's lists on, the person's own extra list kept, Peter
            # Lowe's never
            probe = ("(async () => { const vAPI = { storage: { get: async () => ({ selectedFilterLists: "
                     "['user-filters', 'easylist', 'ublock-annoyances', 'plowe-0'] }) } };\n"
                     "const toOverwrite = { filterLists: ['user-filters', 'easylist', 'dadsfam-0'] }; const bin = {};\n"
                     + merge + "console.log(JSON.stringify(bin.selectedFilterLists)); })();\n")
            r = subprocess.run(["node", "-e", probe], capture_output=True, text=True, timeout=60)
            assert r.stdout.strip() == '["user-filters","easylist","dadsfam-0","ublock-annoyances"]', (r.stdout, r.stderr)
        with open(os.path.join(lay, "ublock", "replace", "manifest.json"), "w") as f:
            f.write("{}")
        try:
            ublock.patch(bundled, os.path.join(tmp, "u2"), "x", lay, "9.9.9", "2026-12-20", lambda s: None)
            raise AssertionError("a replacement manifest.json was accepted")
        except ValueError:
            pass


@test
def ublock_release_records():
    now = util.parse_time("2026-12-20T12:00:00Z")
    obj = {"tag_name": "1.77.4", "published_at": "2026-11-27T13:57:47Z", "assets": [
        {"name": "uBlock0_1.77.4.chromium.crx", "size": 6133658, "updated_at": "2026-11-27T13:58:15Z",
         "digest": "sha256:a61935b3d43bb6cae673aadb1f3ed25a26b6dcfa2b875d7b2fc97d8dafe2c807",
         "browser_download_url": "https://github.com/gorhill/uBlock/releases/download/1.77.4/uBlock0_1.77.4.chromium.crx"}]}
    r = ublock.latest(lambda: obj)
    ublock.check_time(r, now)
    assert not r.refused and r.sha256.startswith("a61935")
    young = json.loads(json.dumps(obj))
    young["published_at"] = young["assets"][0]["updated_at"] = "2026-12-20T01:00:00Z"
    r = ublock.latest(lambda: young)
    ublock.check_time(r, now)
    assert r.refused
    moved = json.loads(json.dumps(obj))
    moved["assets"][0]["browser_download_url"] = "https://example.com/u.crx"
    assert ublock.latest(lambda: moved).refused


# ------------------------------------------------------------------------------------------------ the fix round

@test
def no_unfiltered_vendor_sites():
    """No site is let through uBlock Origin by DadsFam (the 1.0.0 draft let claude.ai, anthropic.com and claude.com
    through, from an early brief; that was taken out before any release)."""
    pol = util.read_text(os.path.join(ROOT, "layer", "policies", "managed", "dadsfam-meerkat.json"))
    assert "trustedSiteDirectives" not in pol and "plowe-0" not in pol
    for name in ("claude.ai", "anthropic.com", "claude.com"):
        assert name not in pol
        assert name not in util.read_text(os.path.join(ROOT, "app", "dadsfam_meerkat", "layercheck.py"))


@test
def windows_home_pc_policies():
    """A Windows PC that isn't in a company domain ignores the policies Chromium marks "sensitive": DadsFam sets none of
    them on Windows (search, start-up pages and so on come from the engine's first run instead)."""
    for name in ("DefaultSearchProviderEnabled", "DefaultSearchProviderSearchURL", "HomepageIsNewTabPage", "RestoreOnStartup",
                 "MetricsReportingEnabled", "NTPFooterManagementNoticeEnabled", "HomepageLocation", "RestoreOnStartupURLs"):
        assert winpolicy.refused_at_home(name), name
    for name in ("DnsOverHttpsMode", "PolicyTestPageEnabled", "ExtensionSettings", "SyncDisabled", "BrowserSignin"):
        assert not winpolicy.refused_at_home(name), name
    plain = {"DnsOverHttpsMode": "automatic", "RestoreOnStartup": 1, "DefaultSearchProviderName": "DuckDuckGo"}
    assert winpolicy.home_pc(plain) == {"DnsOverHttpsMode": "automatic"}
    first = json.loads(util.read_text(os.path.join(ROOT, "layer", "first-preferences.json")))
    dse = first["default_search_provider_data"]["template_url_data"]
    assert dse["url"] == "https://duckduckgo.com/?q={searchTerms}" and first["session"]["restore_on_startup"] == 1
    # all 21 that Chromium 159 marks sensitive (WIN-1 round 2), not only the ones DadsFam set once
    assert len(winpolicy.HOME_PC_REFUSED) == 21
    for name in ("AutoOpenFileTypes", "SafeBrowsingEnabled", "SafeBrowsingForTrustedSourcesEnabled", "FirstPartySetsOverrides",
                 "EnterpriseCustomLabelForBrowser", "EnterpriseLogoUrlForBrowser", "WebAuthenticationRemoteDesktopAllowedOrigins"):
        assert winpolicy.refused_at_home(name), name
    # NEW-WIN-B: one profile per Windows account, and no Guest windows anywhere (no extensions run in them)
    written = {(sub, name): value for sub, name, _, value in winpolicy.plan(os.path.join(ROOT, "layer"))}
    assert written[("", "BrowserAddPersonEnabled")] == 0 and written[("", "BrowserGuestModeEnabled")] == 0, written
    assert not any(winpolicy.refused_at_home(name) for _, name in written)
    linux = json.loads(util.read_text(os.path.join(ROOT, "layer", "policies", "managed", "dadsfam-meerkat.json")))
    assert linux["BrowserGuestModeEnabled"] is False and "BrowserAddPersonEnabled" not in linux


@test
def github_hosts_on_redirects():
    for good in ("api.github.com", "github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com",
                 "new-files.githubusercontent.com"):
        assert net.github_host(good), good
    for bad in ("githubusercontent.com", "evil.com", "x.githubusercontent.com.evil.com", "a_b.githubusercontent.com",
                "github.com.evil.com", ""):
        assert not net.github_host(bad), bad
    with open(net.ROOTS, encoding="ascii") as f:
        assert f.read().count("BEGIN CERTIFICATE") == 8


@test
def windows_brings_github_roots():
    """WIN-6: Python on Windows only trusts the roots already in the Windows store and never makes Windows fetch a
    missing one, so the updater adds the roots GitHub's servers use (and their successors) itself. The bundle holds
    exactly those, each good for years yet, and the Windows code path reads it without a complaint."""
    import ssl
    want = {"ISRG Root X1", "ISRG Root X2", "USERTrust ECC Certification Authority",
            "USERTrust RSA Certification Authority", "Sectigo Public Server Authentication Root E46",
            "Sectigo Public Server Authentication Root R46", "DigiCert Global Root G2", "DigiCert Global Root G3"}
    with open(net.ROOTS, encoding="ascii") as f:
        pem = f.read()
    names = set()
    for block in re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", pem, re.S):
        r = subprocess.run(["openssl", "x509", "-noout", "-subject", "-checkend", str(5 * 365 * 86400)], input=block,
                           capture_output=True, text=True)
        assert r.returncode == 0, (r.stdout, r.stderr)        # still good in five years
        names.add(re.search(r"CN ?= ?([^,/\n]+)", r.stdout).group(1).strip())
    assert names == want, names ^ want
    alone = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    alone.load_verify_locations(cadata=pem)
    assert alone.cert_store_stats()["x509_ca"] == 8
    said, was = [], (util.WINDOWS, net._context, util.log)
    util.WINDOWS, net._context, util.log = True, None, lambda *a, **k: said.append(a)
    try:
        net.context()
    finally:
        util.WINDOWS, net._context, util.log = was
    assert not said, said


@test
def windows_renames_wait_for_a_busy_file():
    """WIN-5: on Windows a rename or replace that something holds for a moment (the antivirus looking at a new
    program, a test engine still closing) is tried again for a while; any other refusal fails at once. Every rename
    and replace of the engine's folders and files goes through it."""
    def refusal(code):
        e = PermissionError(13, "refused")
        e.winerror = code
        return e
    tries = []

    def busy_twice(src, dst):
        tries.append(1)
        if len(tries) <= 2:
            raise refusal(32)                         # "used by another process"
        return "done"

    def not_busy(src, dst):
        tries.append(1)
        raise refusal(1314)                           # a refusal that waiting can't change

    def always_busy(src, dst):
        tries.append(1)
        raise refusal(5)                              # "access is denied", as while a scanner holds a file

    was = util.WINDOWS
    util.WINDOWS = True
    try:
        assert util._again(busy_twice, "a", "b") == "done" and len(tries) == 3, tries
        for do, seconds in ((not_busy, 20.0), (always_busy, 0.6)):
            tries.clear()
            started = time.monotonic()
            try:
                util._again(do, "a", "b", seconds)
                raise AssertionError(f"{do.__name__}: no error")
            except PermissionError:
                pass
            took = time.monotonic() - started
            assert (len(tries) == 1) if do is not_busy else (len(tries) >= 3 and took >= seconds), (do.__name__, tries)
            assert took < seconds + 2, (do.__name__, took)
    finally:
        util.WINDOWS = was
    for name, call in (("engine.py", "util.rename(inner, dest)"), ("update.py", "util.rename(new, folder)"),
                       ("update.py", "util.rename(tmp, folder)"), ("brand.py", "util.replace(tmp, path)"),
                       ("layer.py", "util.replace(tmp, target)"), ("ublock.py", "util.rename(tmp, dest)"),
                       ("util.py", "        replace(tmp, path)")):
        with open(os.path.join(ROOT, "app", "dadsfam_meerkat", name), encoding="utf-8") as f:
            assert call in f.read(), (name, call)


@test
def shield_history_written_rarely():
    """ES-5: the Shield's history goes to disk at most every 10 seconds, not after every block, and the extension
    asks for no unlimited storage (the history is small and has a limit)."""
    ext = os.path.join(ROOT, "layer", "extensions", "meerkat")
    with open(os.path.join(ext, "manifest.json"), encoding="utf-8") as f:
        assert "unlimitedStorage" not in f.read()
    with open(os.path.join(ext, "background.js"), encoding="utf-8") as f:
        js = f.read()
    every = re.search(r"\bWRITE_EVERY = (\d+)", js)
    assert every and int(every.group(1)) >= 10000, every and every.group(0)
    assert "setTimeout(flushDays, WRITE_EVERY)" in js and js.count("setTimeout(flushDays") == 1


@test
def own_site_not_written_down():
    """extension-security-MISSED-1: a block on the page's own site (YouTube's own trackers on YouTube) is counted, but
    the name isn't written down, so the Shield's report never lists the sites a person visits; a page the Shield
    stopped is listed. The same-site rule of background.js is run under node."""
    node = shutil.which("node")
    if not node:
        raise Skip("needs node")
    ext = os.path.join(ROOT, "layer", "extensions", "meerkat")
    with open(os.path.join(ext, "background.js"), encoding="utf-8") as f:
        js = f.read()
    rule = re.search(r"function sameSite\(host, pageHost\) \{.*?\n\}", js, re.S)
    assert rule, "sameSite() isn't in background.js"
    assert 'if (how === "page" || !sameSite(host, pageHost)) {' in js
    cases = [["www.youtube.com", "youtube.com", True], ["youtube.com", "www.youtube.com", True],
             ["static.shop.co.za", "shop.co.za", True], ["shop.co.za", "m.shop.co.za", True],
             ["doubleclick.net", "www.youtube.com", False], ["notyoutube.com", "youtube.com", False],
             ["ads.example.org", "", False], ["", "example.org", False],
             # ES-MISSED-1: by registrable domain, from the Public Suffix List
             ["smetrics.bank.co.za", "online.bank.co.za", True], ["shop-a.github.io", "shop-b.github.io", False],
             ["a.b.example.co.uk", "www.example.co.uk", True], ["co.za", "shop.co.za", False]]
    # a few rules as the build makes them (tools/kinds.py psl()); the real list too, with --layer
    small = {"normal": "com\nza\nco.za\norg\nnet\nio\ngithub.io\nuk\nco.uk", "wild": "", "except": ""}
    tables = [small]
    if ARGS.get("layer"):
        tables.append(json.loads(util.read_text(os.path.join(ARGS["layer"], "extensions", "meerkat", "data", "psl.json"))))
    for table in tables:
        with tempfile.TemporaryDirectory() as tmp:
            driver = os.path.join(tmp, "run.mjs")
            with open(driver, "w", encoding="utf-8") as f:
                f.write(f"import {{ siteName }} from {json.dumps('file://' + os.path.join(ext, 'common.js'))};\n"
                        f"import {{ Suffixes }} from {json.dumps('file://' + os.path.join(ext, 'psl.js'))};\n"
                        f"const suffixes = new Suffixes({json.dumps(table)});\n"
                        f"const sameSite = new Function('siteName', 'suffixes', "
                        f"{json.dumps(rule.group(0) + '; return sameSite;')})(siteName, suffixes);\n"
                        f"console.log(JSON.stringify({json.dumps(cases)}.map(([h, p]) => sameSite(h, p))));\n")
            r = subprocess.run([node, driver], capture_output=True, text=True, timeout=120)
            assert r.returncode == 0, r.stderr[-800:]
            got = json.loads(r.stdout)
        assert got == [c[2] for c in cases], list(zip(cases, got))


@test
def words_say_what_is_true():
    """What the 1.0.0 review asked to put right in words: Shield DNS's privacy (AdsOff's policy, linked; no claim that
    nothing is reported anywhere), every switched-off thing on the Safety page, the Shield-off words (Shield DNS still
    blocks adverts too), streaming without Widevine, and a private way to report a security problem."""
    def read(*parts):
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
            return f.read()
    ext = ("layer", "extensions", "meerkat")
    safety, readme, shield = read(*ext, "safety.html"), read("README.md"), read(*ext, "shield.js")
    policy = "https://www.adsoff.co.za/privacy-policy/"
    assert policy in safety and policy in readme
    for top, _, files in os.walk(os.path.join(ROOT, "layer")):
        for name in files:
            if name.endswith((".html", ".js", ".json", ".map")):
                with open(os.path.join(top, name), encoding="utf-8", errors="replace") as f:
                    assert "nothing is reported anywhere" not in f.read().lower(), name
    assert "no promotions" in safety and "policy test page" in safety
    assert shield.count("AdsOff Shield DNS still blocks known advert and scam sites") == 2
    assert "Widevine" in readme
    assert "/security/advisories/new" in read("SECURITY.md") and "SECURITY.md" in readme
    # WIN-9: Smart App Control is explained where people read before installing, not by the unsigned installer (which
    # it blocks before any of its own words can show)
    assert "Smart App Control" in readme and "Smart App Control" in read("CHANGES.md")
    assert "VerifiedAndReputablePolicyState" not in read("windows", "dadsfam-meerkat.nsi")


@test
def update_question_never_holds_up_the_watcher():
    """US-5: the question before a DadsFam update is asked by a process of its own, so a question nobody answers never
    stops the watcher's looks (the watcher never waits for an answer), and it is asked again only a day later."""
    from dadsfam_meerkat import cli, gui
    started, asked, saved = [], [], []
    state = {"layer_update": {"version": "1.0.1", "kind": "rpm", "asked": 0}}
    fake = types.SimpleNamespace(state=state, save=lambda: saved.append(1), offer=False)

    def look(force=False, ask=False):
        # what Updater.check does under update.lock: the real offer_due notes the question in state.json
        fake.offer = ask and update.Updater.offer_due(fake)
        return "checked"
    fake.check = look
    was = (cli._updater, subprocess.Popen, gui.has_display, gui.ask, util.WINDOWS)
    cli._updater = lambda *a, **k: fake
    subprocess.Popen = lambda args, **kw: started.append((args, kw)) or types.SimpleNamespace(pid=1)
    gui.has_display = lambda: True

    def ask(*a, **k):
        asked.append(a)
        raise AssertionError("the watcher asked the question itself (and would wait for the answer)")
    gui.ask = ask
    util.WINDOWS = False
    try:
        begun = time.monotonic()
        assert cli.check(False) == 0 and cli.check(False) == 0          # the second look: asked less than a day ago
        took = time.monotonic() - begun
    finally:
        cli._updater, subprocess.Popen, gui.has_display, gui.ask, util.WINDOWS = was
    assert took < 5 and not asked, (took, asked)
    assert len(started) == 1, started
    args, kw = started[0]
    assert args[-1] == "offer-update" and kw.get("start_new_session") and kw.get("stdin") == subprocess.DEVNULL, started
    assert state["layer_update"]["asked"] > 0 and saved


@test
def stop_list_names_builds():
    def fake_updater(stop, state=None):
        fake = types.SimpleNamespace(stop=stop, state=state or {})
        fake.stopped = lambda kind: update.Updater.stopped(fake, kind)
        return fake
    fake = fake_updater(types.SimpleNamespace(engine={"159.0.8154.112-1"}))
    assert update.Updater.stopped_engine(fake, "159.0.8154.112-1")
    assert update.Updater.stopped_engine(fake, "159.0.8154.112-1.1")           # the Windows build of it
    assert not update.Updater.stopped_engine(fake, "159.0.8154.112-2")
    fake.stop.engine = {"159.0.8154.112"}
    assert update.Updater.stopped_engine(fake, "159.0.8154.112-2") and update.Updater.stopped_engine(fake, "159.0.8154.112-1.1")
    assert not update.Updater.stopped_engine(fake_updater(None), "159.0.8154.112-1")
    # and the engines that keep their own top bar, by build, number, Chromium version or all of them
    for named, tag, kept in (("159", "159.0.8154.112-1", True), ("159", "160.0.1.2-1", False), ("all", "160.0.1.2-1.1", True),
                             ("160.0.1.2-1", "160.0.1.2-1.1", True), ("160.0.1.2", "160.0.1.2-3", True), ("60", "160.0.1.2-3", False)):
        assert update.Updater.stopped_top(fake_updater(types.SimpleNamespace(top={named})), tag) is kept, (named, tag)
    assert not update.Updater.stopped_top(fake_updater(None), "159.0.8154.112-1")


@test
def stop_list_remembered():
    """What the last stop list named stays stopped when no signed copy of it can be read any more (it is noted in
    state.json): a stopped uBlock Origin isn't put in again, a stopped DadsFam update isn't installed."""
    seen = types.SimpleNamespace(stop=types.SimpleNamespace(serial=4, engine={"159.0.8154.112-1"}, ublock={"1.80.0"},
                                                            layer={"1.0.1"}, top={"159"}), state={})
    update.Updater.note_stop_list(seen)
    later = types.SimpleNamespace(stop=None, state=json.loads(json.dumps(seen.state)))
    later.stopped = lambda kind: update.Updater.stopped(later, kind)
    assert later.stopped("ublock") == {"1.80.0"} and later.stopped("layer") == {"1.0.1"}
    assert update.Updater.stopped_engine(later, "159.0.8154.112-1.1") and update.Updater.stopped_top(later, "159.0.8154.112-1")
    assert update.Updater.stopped(types.SimpleNamespace(stop=None, state={}), "ublock") == set()


@test
def update_path_is_utf8():
    """The starter reads the waiting installer's path as UTF-8, whatever Windows' code page (WIN-4)."""
    path = "C:\\Users\\Šárka Иван 文字\\AppData\\Local\\DadsFam Meerkat\\updates\\1.0.1\\DadsFam-Meerkat-Setup-1.0.1.exe"
    driver = ("import sys; sys.path.insert(0, sys.argv[1]); from dadsfam_meerkat import cli, util\n"
              "util.WINDOWS = True\n"
              "cli._updater = lambda: type('U', (), {'install_layer_update': lambda self: sys.argv[2]})()\n"
              "sys.exit(cli.main(['install-update']))\n")
    r = subprocess.run([sys.executable, "-I", "-B", "-c", driver, os.path.join(ROOT, "app"), path], capture_output=True,
                       env={"PATH": os.environ.get("PATH", ""), "LANG": "C", "LC_ALL": "C"})
    assert r.returncode == 0, r.stderr
    assert r.stdout == path.encode("utf-8") + b"\n", r.stdout


@test
def no_gtk_is_no_window_crash():
    """Another package's empty gi folder (at-spi2-core's gi/overrides) without PyGObject: no window, no crash (PI-1)."""
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "gi", "overrides"))
        with open(os.path.join(tmp, "gi", "overrides", "Atspi.py"), "w") as f:
            f.write("")
        # -S: no site-packages, so a PyGObject on this computer can't stand in for the missing one
        driver = ("import sys; sys.path.insert(0, sys.argv[2]); sys.path.insert(0, sys.argv[1])\n"
                  "from dadsfam_meerkat import gui\nprint(gui._gtk())\n")
        r = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", driver, tmp, os.path.join(ROOT, "app")],
                           capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.strip() == "None", (r.stdout, r.stderr)


@test
def licence_headers():
    """Every DadsFam source file says it is under the MPL 2.0 (or, for the uBlock Origin changes, the GPLv3)."""
    missing = []
    kinds = (".py", ".js", ".html", ".css", ".sh", ".c", ".nsi", ".spec", ".install", ".map", ".desktop", ".policy", ".xml",
             ".manifest", "Containerfile")
    for top, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "third_party", "__pycache__", "node_modules")]
        for n in files:
            if n.endswith(".metainfo.xml"):
                continue                     # AppStream data, which states its own licence (CC0) inside
            if n.endswith(kinds) or n in ("dadsfam-meerkat", "install-update", "remove-user-data"):
                path = os.path.join(top, n)
                with open(path, encoding="utf-8", errors="replace") as f:
                    head = "".join(f.readline() for _ in range(16))
                if "Mozilla Public License" not in head and "GNU General Public License" not in head:
                    missing.append(os.path.relpath(path, ROOT))
    assert not missing, missing


# ------------------------------------------------------------------------------------------------ the layer

@test
def windows_policies_in_the_registry_shape():
    needs("layer")
    values = winpolicy.plan(ARGS["layer"])
    by = {(sub, name): (kind, v) for sub, name, kind, v in values}
    assert by[("", "DnsOverHttpsMode")] == ("sz", "automatic")
    assert by[("", "SyncDisabled")] == ("dword", 1)
    assert by[("", "ExtensionSettings")][0] == "sz" and json.loads(by[("", "ExtensionSettings")][1])
    assert any(sub.startswith("3rdparty\\extensions\\" + ublock.UBO_ID + "\\policy") for sub, _, _, _ in values)
    assert any(sub.startswith("Recommended") for sub, _, _, _ in values)


@test
def release_day_is_the_same_everywhere():
    """The release's date is the same here and in the build container, in any time zone (a release made in South
    Africa once gave the layer, and uBlock Origin's list of DadsFam's changes, the day before)."""
    driver = ("import os, sys; sys.path.insert(0, sys.argv[1]); import release, build\n"
              "day, midnight = release.release_day(int(sys.argv[2]))\n"
              "os.environ['SOURCE_DATE_EPOCH'] = str(midnight)\n"
              "print(day, build.release_date())\n")
    for tz in ("SAST-2", "EST5", "UTC0", "NZDT-13"):               # POSIX rules: no time zone files needed
        for when in (1797897600, 1797897600 + 86399):             # 2026-12-22 at 00:00:00 and 23:59:59 UTC
            r = subprocess.run([sys.executable, "-I", "-B", "-c", driver, os.path.join(ROOT, "tools"), str(when)],
                               capture_output=True, text=True, timeout=120, env=dict(os.environ, TZ=tz))
            assert r.returncode == 0, r.stderr[-800:]
            day, inside = r.stdout.split()
            assert day == inside == "2026-12-22", (tz, when, day, inside)


@test
def no_empty_folders():
    """git keeps no empty folders, so a build from a clone of the repository must never need one (the build once
    wrote the Shield's table into an empty layer/extensions/meerkat/data that only this working copy had)."""
    empty = []
    for top, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        if not dirs and not [f for f in files if not f.endswith(".pyc")]:
            empty.append(os.path.relpath(top, ROOT))
    assert not empty, f"empty folders: {empty}"


@test
def no_shared_names_called_miners():
    """shield-verify-MISSED-1: Cloudflare's web analytics and duckdns.org names are never cryptominers, and only a rule
    without a limit to some kinds of requests names a whole site (so a DNS failure for it counts)."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import kinds
    assert kinds.whole_site("||cloudflareinsights.com^$third-party") == "cloudflareinsights.com"
    assert kinds.whole_site("||duckdns.org^$third-party,websocket") == ""
    assert kinds.whole_site("||coin.example^$doc") == "coin.example"           # a site's own pages: the site itself
    assert kinds.names(["||duckdns.org^$third-party,websocket"]) == (set(), {"duckdns.org"})
    if not ARGS.get("layer"):
        raise Skip("the rest needs --layer")
    table = json.loads(util.read_text(os.path.join(ARGS["layer"], "extensions", "meerkat", "data", "kinds.json")))
    whole = {n: k for k in kinds.ORDER for n in table[k].split("\n") if n}
    for host in ("cloudflareinsights.com", "static.cloudflareinsights.com", "duckdns.org", "myhouse.duckdns.org"):
        assert kinds.lookup(whole, host) != "cryptominer", host
    for line in table["patterns"].split("\n"):
        kind, name, source = line.split("\t")
        if kind == "cryptominer":
            for url in ("https://static.cloudflareinsights.com/beacon.min.js", "wss://myhouse.duckdns.org/"):
                assert not re.search(source, url, re.I), (url, source)


@test
def scam_only_from_scam_lists():
    """ES-3: a block on YouTube, GitHub or a hosting site counts as what it is (a tracker, an advert), never as a scam,
    unless a scam or malware list names that very address (a scam channel); a site such a list blocks whole is a scam
    site. kinds.js itself is run under node, with the table the build made from uBlock Origin's lists."""
    needs("layer")
    node = shutil.which("node")
    if not node:
        raise Skip("needs node")
    import importlib.util
    spec = importlib.util.spec_from_file_location("kinds_tool", os.path.join(ROOT, "tools", "kinds.py"))
    kinds_tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kinds_tool)
    table = os.path.join(ARGS["layer"], "extensions", "meerkat", "data", "kinds.json")
    with open(table, encoding="utf-8") as f:
        first_scam = json.load(f)["scam"].split("\n")[0]
    cases = [["https://www.youtube.com/api/stats/ads?ver=2", "www.youtube.com", "www.youtube.com"],
             ["https://www.youtube.com/watch?v=abc", "www.youtube.com", "www.youtube.com"],
             ["https://www.youtube.com/@pengwincheat/videos", "www.youtube.com", "www.youtube.com"],
             ["https://github.com/someone/project/releases", "github.com", "github.com"],
             [f"https://{first_scam}/", first_scam, first_scam]]
    for n in kinds_tool.NEVER_SCAM:
        cases += [[f"https://{n}/x.js", n, "example.org"], [f"https://dadsfam-test-0.{n}/x.js", f"dadsfam-test-0.{n}", n]]
    with tempfile.TemporaryDirectory() as tmp:
        driver = os.path.join(tmp, "run.mjs")
        with open(driver, "w") as f:
            f.write("import { readFileSync } from 'node:fs';\n"
                    f"import {{ Kinds }} from {json.dumps('file://' + os.path.join(ROOT, 'layer', 'extensions', 'meerkat', 'kinds.js'))};\n"
                    f"const k = new Kinds(JSON.parse(readFileSync({json.dumps(table)}, 'utf8')));\n"
                    f"const cases = {json.dumps(cases)};\n"
                    "console.log(JSON.stringify(cases.map(([u, h, p]) => k.kindOf(u, h, p))));\n")
        r = subprocess.run([node, driver], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        got = json.loads(r.stdout)
    yt_ads, yt_watch, yt_scam, gh, scam = got[:5]
    assert yt_ads[0] in ("advert", "tracker") and yt_ads[1] is False, yt_ads
    assert yt_watch[0] != "scam" and gh[0] != "scam" and gh[1] is False, (yt_watch, gh)
    assert yt_scam == ["scam", False], yt_scam            # a scam channel on badware: that address only, not for DNS
    assert scam == ["scam", True], scam
    shared = [c[1] for c, g in zip(cases[5:], got[5:]) if g[0] == "scam"]
    assert not shared, f"called scam sites: {shared}"


# ------------------------------------------------------------------------------------------------ the quick start on AMD

@test
def older_amd_cards_get_plain_buffers():
    trips = graphics.trips_engine
    assert trips(0x2000001D0D80400) and not trips(0) and not trips(0x00FFFFFFFFFFFFFF)
    assert not trips(0x2000001D0D80400 & ~0x80000000)                # bit 31 not set
    assert not trips(0x2000001D0D80404) and not trips(0x1000001D0D80400)       # a newer card's, another maker's

    def asked(rows):
        """graphics.layouts against a made-up desktop that takes these layouts."""
        with tempfile.TemporaryDirectory() as tmp:
            path, server = os.path.join(tmp, "wayland-9"), socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(path)
            server.listen(1)

            def desktop():
                s, _ = server.accept()
                with s, tempfile.TemporaryFile() as table:
                    s.recv(24, socket.MSG_WAITALL)                     # get_registry and sync, however they arrive
                    kind = b"zwp_linux_dmabuf_v1\0"
                    body = struct.pack("=II", 7, len(kind)) + kind + struct.pack("=I", 5)
                    s.sendall(struct.pack("=II", 2, (8 + len(body)) << 16) + body + struct.pack("=III", 3, 12 << 16, 0))
                    s.recv(56, socket.MSG_WAITALL)                     # bind and get_default_feedback
                    table.write(b"".join(struct.pack("=4sIQ", b"XR24", 0, m) for m in rows))
                    table.flush()
                    fds = array.array("i", [table.fileno()])
                    s.sendmsg([struct.pack("=III", 5, 12 << 16 | 1, 16 * len(rows))], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, fds)])
                    s.sendall(struct.pack("=II", 5, 8 << 16))
            t = threading.Thread(target=desktop, daemon=True)
            t.start()
            try:
                return graphics.layouts(path)
            finally:
                t.join(5)
                server.close()
    assert any(trips(m) for m in asked([0, 0x2000001D0D80400]))
    assert not any(trips(m) for m in asked([0, 0x0200000018601B04]))
    try:
        graphics.layouts("/nowhere/wayland-0")
        raise AssertionError("no desktop was no problem")
    except OSError:
        pass


@test
def the_watcher_waits_for_the_engine():
    from dadsfam_meerkat import cli
    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(os.path.realpath(tmp), "engines", "1.0_test")
        os.makedirs(folder)
        shutil.copy2(shutil.which("sleep"), os.path.join(folder, "chrome"))
        p = subprocess.Popen(["sh", "-c", 'sleep 0.6; exec "$0" 5', os.path.join(folder, "chrome")])       # a starter
        try:
            assert cli._engine_of(p.pid, os.path.dirname(folder)) is None
            assert cli._engine_soon(p.pid, os.path.dirname(folder)) == "1.0_test"
        finally:
            p.kill()
            p.wait()
        t = time.monotonic()
        assert cli._engine_soon(p.pid, os.path.dirname(folder)) is None and time.monotonic() - t < 1     # already gone


# ------------------------------------------------------------------------------------------------ bringing things over

@test
def old_password_ciphers():
    key, iv = "603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4", bytes(range(16))      # NIST SP 800-38A
    assert olddata.aes_cbc_decrypt(bytes.fromhex(key), iv, bytes.fromhex("f58c4c04d6e5f1ba779eabfb5f7bfbd6")).hex() \
        == "6bc1bee22e409f96e93d7e117393172a"
    # single DES's own test value, as triple DES with one key three times (NBS 500-20)
    assert olddata.des3_cbc_decrypt(bytes.fromhex("0101010101010101") * 3, bytes(8), bytes.fromhex("95f8a5e5dd31d900")).hex() \
        == "8000000000000000"
    for data, size in ((b"", 16), (b"a" * 16, 16), (b"a" * 15 + b"\0", 16), (b"a" * 14 + b"\x01\x02", 16)):
        try:
            olddata._unpad(data, size)
            raise AssertionError(f"bad padding taken: {data!r}")
        except ValueError:                                           # OldProblem or a plain one: never half a password
            pass
        except olddata.OldProblem:
            pass


@test
def history_goes_in_whole_or_not_at_all():
    urls = "CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT, visit_count INTEGER DEFAULT 0 NOT NULL, " \
           "typed_count INTEGER DEFAULT 0 NOT NULL, last_visit_time INTEGER NOT NULL, hidden INTEGER DEFAULT 0 NOT NULL%s)"
    visits = "CREATE TABLE visits (id INTEGER PRIMARY KEY, url INTEGER NOT NULL, visit_time INTEGER NOT NULL, from_visit INTEGER, " \
             "transition INTEGER DEFAULT 0 NOT NULL, segment_id INTEGER, visit_duration INTEGER DEFAULT 0 NOT NULL)"
    mine = [("https://a.example/", "A", 1700000000.5, olddata.TYPED), ("https://a.example/", "A", 1700000001.0, olddata.LINK),
            ("https://b.example/", "", 1700000002.0, olddata.LINK)]
    with tempfile.TemporaryDirectory() as tmp:
        for name, extra in (("good", ""), ("later", ", needed_later TEXT NOT NULL")):
            path = os.path.join(tmp, name)
            db = sqlite3.connect(path)
            db.executescript(urls % extra + ";" + visits + ";CREATE TABLE visit_source (id INTEGER PRIMARY KEY, source INTEGER NOT NULL)")
            if not extra:
                db.execute("INSERT INTO urls (url, title, visit_count, last_visit_time) VALUES ('https://b.example/', 'My B', 1, 5)")
            db.commit()
            db.close()
        good, later = os.path.join(tmp, "good"), os.path.join(tmp, "later")
        assert bringover.add_history(good, mine) == {"added": 3, "already": 0, "sites": 1}
        assert bringover.add_history(good, mine) == {"added": 0, "already": 3, "sites": 0}
        db = sqlite3.connect(good)
        assert db.execute("SELECT title, visit_count, typed_count FROM urls ORDER BY url").fetchall() == [("A", 2, 1), ("My B", 2, 0)]
        assert db.execute("SELECT min(visit_time) FROM visits").fetchone()[0] == int((1700000000.5 + 11644473600) * 1e6)
        db.close()
        for path in (later, os.path.join(tmp, "none")):              # an engine that wants more than we know; no file yet
            try:
                bringover.add_history(path, mine)
                raise AssertionError("history went into a database we don't know")
            except olddata.OldProblem:
                pass
        db = sqlite3.connect(later)
        assert db.execute("SELECT count(*) FROM urls").fetchone()[0] == 0
        db.close()


@test
def edges_ciphers_match_published_values():
    zero, iv = bytes(32), bytes(12)                   # the GCM paper's test cases 13, 14 and 15
    assert edgedata.aes_gcm_decrypt(zero, iv, bytes.fromhex("530f8afbc74536b9a963b4f1c4cb738b")) == b""
    good = bytes.fromhex("cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919")
    assert edgedata.aes_gcm_decrypt(zero, iv, good) == bytes(16)
    long = bytes.fromhex("522dc1f099567d07f47f37a32a84427d643a8cdcbfe5c0c97598a2bd2555d1aa8cb08e48590dbb3da7b08b1056828838"
                         "c5f61e6393ba7a0abcc9f662898015adb094dac5d93471bdec1a502270e3cc6c")
    plain = edgedata.aes_gcm_decrypt(bytes.fromhex("feffe9928665731c6d6a8f9467308308" * 2), bytes.fromhex("cafebabefacedbaddecaf888"), long)
    assert plain.startswith(bytes.fromhex("d9313225f88406e5a55909c5aff5269a")) and len(plain) == 64
    for bad in (good[:-1] + b"x", b"x" + good[1:], good[:9]):
        try:
            edgedata.aes_gcm_decrypt(zero, iv, bad)
        except ValueError:
            continue
        raise AssertionError("changed data was accepted")


@test
def helper_answers_only_what_it_knows():
    with tempfile.TemporaryDirectory() as tmp:
        names = ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "HOME", "LOCALAPPDATA")
        kept = {k: os.environ.get(k) for k in names}
        os.environ.update({k: tmp for k in names})
        try:
            started = []
            places = types.SimpleNamespace(data=tmp)

            def say(message):
                return bringover.answer(message, places, lambda p, choice: started.append(choice))
            assert say({"what": "peek"}) == {"ok": True, "sources": [], "last": None}
            assert say({"what": "list"}) == {"ok": True, "sources": [], "last": None}
            assert say({"what": "look", "source": "dadsfam"})["ok"] is False
            old = os.path.dirname(olddata.default_profile()) + "/profile"
            os.makedirs(old, exist_ok=True)
            open(os.path.join(old, "places.sqlite"), "w").close()
            for name in ("Default", "Profile 2", "System Profile"):
                folder = os.path.join(tmp, "microsoft-edge", name)
                os.makedirs(folder)
                with open(os.path.join(folder, "Bookmarks"), "w") as f:
                    json.dump({"roots": {"bookmark_bar": {"children": [{"type": "url", "name": "A", "url": "https://a.example/"},
                                                                       {"type": "url", "name": "B", "url": "edge://settings"}]}}}, f)
            assert say({"what": "peek"})["sources"] == ["dadsfam", "edge", "edge"]
            listed = say({"what": "list"})["sources"]
            assert [(x["browser"], x["profile"]) for x in listed] == [("DadsFam Browser", ""), ("Microsoft Edge", "Default"), ("Microsoft Edge", "Profile 2")]
            assert say({"what": "look", "source": listed[1]["id"]})["bookmarks"] == 1
            assert say({"what": "look", "source": os.path.join(tmp, "microsoft-edge", "Default")})["ok"] is False      # an id, never a folder
            for bad in ({}, {"what": "run"}, {"what": "start"}, {"what": "start", "bookmarks": True}, {"what": "start", "source": "dadsfam"},
                        {"what": "start", "source": "dadsfam", "bookmarks": True, "primary": ["x"]}):
                assert say(bad)["ok"] is False, bad
            assert not started
            assert say({"what": "start", "source": "dadsfam", "bookmarks": True, "other": "x"}) == {"ok": True}
            assert started == [{"bookmarks": True, "history": False, "passwords": False, "source": "dadsfam", "primary": ""}]
        finally:
            for k, v in kept.items():
                os.environ.pop(k, None) if v is None else os.environ.update({k: v})
    for raw in (b"", b"\1\0", struct.pack("=I", 1 << 20) + b"{}", struct.pack("=I", 2) + b"[]"):
        assert bringover._read_message(io.BytesIO(raw)) is None
    assert bringover._read_message(io.BytesIO(struct.pack("=I", 2) + b"{}")) == {}


@test
def passwords_are_waited_for_until_written():
    """The engine says "done" before a password is in its file, and keeps that file locked."""
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "Default"))
        want = {(f"https://s{i}.example/", "sam") for i in range(3)}
        assert bringover._written(tmp, set()) is True                                    # nothing was taken: no wait
        assert bringover._written(tmp, want, first=0.3, still=0.3) is False              # no file yet
        db = sqlite3.connect(os.path.join(tmp, "Default", "Login Data"), isolation_level=None, check_same_thread=False)
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("CREATE TABLE logins (signon_realm TEXT, username_value TEXT, blacklisted_by_user INTEGER)")

        def engine():
            for realm, name in sorted(want):
                time.sleep(0.25)
                db.execute("INSERT INTO logins VALUES (?, ?, 0)", (realm, name))
        t = threading.Thread(target=engine)
        t.start()
        assert bringover._written(tmp, want, first=5, still=3) is True
        t.join()
        assert bringover._written(tmp, want | {("https://never.example/", "sam")}, first=5, still=0.3) is False
        db.close()
        assert bringover._saved_logins(tmp) == want


# ------------------------------------------------------------------------------------------------ the look on pages

@test
def page_styles_can_only_be_styles():
    assert pages.style_text("/* `$ */ a { color : red ; }\n b{}", "x") == "a{color : red;}b{}"
    for bad in ("a{`}", "a{\\}", "a{${x}}", "</style>", "@import 'x';", "a{"):
        try:
            pages.style_text(bad, "x")
            raise AssertionError(f"taken: {bad}")
        except ValueError:
            pass
    look = pages.Look(os.path.join(ROOT, "layer", "pages"))
    assert look.parts and look.texts and look.sheets and pages.MARK in look.everywhere


@test
def menus_get_the_navy():
    """The scales of the engine's program are found wherever they are and however far apart, changed and put back
    exactly; anything unexpected is left alone."""
    for step in (110, 166):
        def table(names):
            return b"".join(colours._bytes(c).ljust(step, b"\x90") for c in names)
        stock = b"\0" * 5000 + table(colours.BLUES) + b"\x90" * 700 + table(colours.GREYS) + b"\xcc" * 3000
        ours = bytearray(stock)
        for at, new in colours.changes(stock):
            ours[at:at + len(new)] = new
        assert len(ours) == len(stock) and bytes(ours) != stock and colours.changes(bytes(ours)) == []
        back = bytearray(ours)
        for at, new in colours.changes(bytes(ours), False):
            back[at:at + len(new)] = new
        assert bytes(back) == stock and colours.changes(stock, False) == []
        assert colours.changes(stock + stock) is None                      # there twice: which one is it?
        assert colours.changes(stock.replace(colours._bytes("343535"), colours._bytes("343536"))) is None
    assert len(colours.GREYS) == len(colours.NAVY) and len(colours.BLUES) == len(colours.VIOLETS)


@test
def top_bar_is_whole_or_not_there():
    """DadsFam's top bar goes on an engine only when all it needs is in its toolbar page; the starters switch that page
    on when the engine has DadsFam's menu, which is only at the level that has the bar."""
    folder, menu_id = os.path.join(ROOT, "layer", "pages"), "a" * 32
    shield_id = "b" * 32
    parts, script = top.read(folder, menu_id, shield_id)
    assert set(top.NEEDED) <= set(parts) and menu_id in script and shield_id in script and "_ID@" not in script
    page = b"<!doctype html><style>x{}</style><script src='webui_toolbar.js'></script>" + b" " * 400
    names = [*top.NEEDED, "x-icon"]
    code = ("".join(f"const s{i}=css`:host{{color:red}}`;class E{i} extends L{{static get is(){{return\"{n}\"}}static get styles(){{return s{i}}}}}"
                    f"customElements.define(E{i}.is,E{i});" for i, n in enumerate(names)) + "/*" + "x" * 400 + "*/").encode()

    def packed(*texts):
        p = pak.Pak.__new__(pak.Pak)
        p.items = {100 + i: t for i, t in enumerate(texts)}
        return p
    for texts in ((page,), (code,), (page, page, code), (page, code.replace(b"location-bar", b"locatioN-bar")), (b"<p>" * 300,)):
        p = packed(*texts)
        before = dict(p.items)
        try:
            top.dress(p, folder, menu_id, shield_id, lambda s: None)
            raise AssertionError(f"a bar on an engine without it: {[t[:40] for t in texts]}")
        except top.NotThere:
            assert p.items == before                                      # nothing half done
    for starter in ("linux/dadsfam-meerkat", "windows/launcher.c", "tools/test-tree/dadsfam-meerkat"):
        text = util.read_text(os.path.join(ROOT, starter))
        assert top.FEATURES in text and "--classic-top" in text and "menu" in text, starter
    assert layer.LEVELS[:2] == ("full", "bar")


@test
def shield_number_is_read_from_its_words():
    """On DadsFam's top bar the Shield's number is made from its button's words: the two must fit."""
    background = util.read_text(os.path.join(ROOT, "layer", "extensions", "meerkat", "background.js"))
    bar = util.read_text(os.path.join(ROOT, "layer", "pages", "top.js"))
    said = background[background.index("const title ="):background.index("const done =", background.index("const title ="))]
    titles = [re.sub(r"\$\{n == 1 \? \"thing\" : \"things\"\}", "things", a or b).replace("${n}", "17")
              for a, b in re.findall(r'"(Shield: [^"]*)"|`(Shield: (?:[^`$]|\$\{[^}]*\})*)`', said)]
    assert len(titles) == 6, titles
    says = [re.compile(w.replace("\\/", "/")) for w in re.findall(r"^    \[/(\^Shield: .*?)/, ", bar, re.M)]
    assert len(says) == 5
    quiet = [t for t in titles if not any(w.search(t) for w in says)]
    assert len(quiet) == 1 and "nothing to stop" in quiet[0], quiet
    assert all(any(w.search(t) for t in titles) for w in says)
    with open(os.path.join(ROOT, "packaging", "keys", "menu.pub.der"), "rb") as f:
        assert f'export const MENU = "{crx3.id_of(f.read())}"' in util.read_text(os.path.join(ROOT, "layer", "extensions", "meerkat", "common.js"))


@test
def menu_has_its_pictures():
    """Every picture that the main menu names comes with it (tools/build.py copies the ones it shares)."""
    folder = os.path.join(ROOT, "layer", "extensions", "menu")
    text = util.read_text(os.path.join(folder, "menu.js"))
    named = set(re.findall(r'\b(?:icon|row|list|round|tile)\("([a-z-]+)"', text)) | {"full"}
    source = util.read_text(os.path.join(ROOT, "tools", "build.py"))
    shared = set(re.findall(r'"([a-z-]+)"', source[source.index("MENU_ICONS = ("):source.index(")", source.index("MENU_ICONS = ("))]))
    own = {n[:-4] for n in os.listdir(os.path.join(folder, "icons"))}
    assert len(named) > 15 and named == shared | own, (named - shared - own, (shared | own) - named)
    assert all(os.path.isfile(os.path.join(ROOT, "layer", "extensions", "meerkat", "icons", n + ".svg")) for n in shared)
    man = json.loads(util.read_text(os.path.join(folder, "manifest.json")).replace("@MENU_KEY@", "x"))
    assert "host_permissions" not in man and "content_scripts" not in man          # it has no rights on websites


@test
def layer_on_an_engine():
    needs("layer", "engine")
    lay = layer.Layer(ARGS["layer"])
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(ARGS["engine"]))) as tmp:
        e = os.path.join(tmp, "e")
        shutil.copytree(ARGS["engine"], e, copy_function=os.link, ignore=shutil.ignore_patterns("extensions", "chromedriver"))
        t = time.monotonic()
        info = layer.apply(e, "linux", lay, "full", lay.bundled_ublock(), {"engine": "test"}, lambda s: None)
        took = time.monotonic() - t
        assert brand.paths_are_ours(e, "linux")
        assert info["level"] == "full" and info["layer"] == lay.version
        assert len(layer.extension_dirs(e)) == 4
        for d in layer.extension_dirs(e):
            assert os.path.isfile(os.path.join(d, "manifest.json"))
        with open(os.path.join(e, "chrome"), "rb") as f:
            assert colours.changes(f.read()) == []
        man = json.loads(util.read_text(os.path.join(e, "extensions", "meerkat", "manifest.json")))
        assert man["version"] == lay.version
        # the engine's own files are kept, and a second folder made from this one starts from them
        orig = os.path.join(e, layer.ORIGINAL, "locales", "en-US.pak")
        assert os.path.exists(orig)
        with open(orig, "rb") as f, open(os.path.join(ARGS["engine"], "locales", "en-US.pak"), "rb") as g:
            assert hashlib.sha256(f.read()).digest() == hashlib.sha256(g.read()).digest()
        clone = layer.clone(e, os.path.join(tmp, "e2"))
        with open(os.path.join(clone, "locales", "en-US.pak"), "rb") as f, open(orig, "rb") as g:
            assert f.read() == g.read()
        # a file the layer rewrites is a copy of the original, not the running engine's file (Windows can't change a
        # file that is open in a running browser)
        assert os.stat(os.path.join(clone, "locales", "en-US.pak")).st_ino != os.stat(orig).st_ino
        assert os.stat(os.path.join(clone, "locales", "en-US.pak")).st_ino != os.stat(os.path.join(e, "locales", "en-US.pak")).st_ino
        assert not os.path.exists(os.path.join(clone, "extensions"))
        assert os.stat(os.path.join(clone, "chrome")).st_ino == os.stat(os.path.join(e, "chrome")).st_ino
        # the level for an engine without DadsFam's top bar: its own bar and menu, everything else as at "full"
        info = layer.apply(clone, "linux", lay, "bar", lay.bundled_ublock(), {"engine": "test"}, lambda s: None)
        assert info["level"] == "bar" and "menu" not in info["extensions"] and len(layer.extension_dirs(clone)) == 3
        look = os.path.join(clone, "extensions", "look")
        assert "images" not in json.loads(util.read_text(os.path.join(look, "manifest.json")))["theme"] and not os.listdir(os.path.join(look, "img"))
        with open(os.path.join(clone, "resources.pak"), "rb") as f, open(os.path.join(e, "resources.pak"), "rb") as g:
            assert f.read() != g.read()
        # an engine that has lost a part of its toolbar page says so, and keeps its own files
        broken = layer.clone(e, os.path.join(tmp, "e3"))
        path = os.path.join(broken, "resources.pak")
        p = pak.Pak.read(path)
        for n, blob in list(p.items.items()):
            opened = pages.open_text(blob) if len(blob) > 400 else None
            if opened and "toolbar-app" in opened[0]:
                p.items[n] = opened[0].replace('"app-menu-button"', '"app-menu-knob"').encode()
        os.unlink(path)
        p.write(path)
        try:
            layer.apply(broken, "linux", lay, "full", lay.bundled_ublock(), {"engine": "test"}, lambda s: None)
            raise AssertionError("DadsFam's bar on an engine without the menu button")
        except layer.TopFailed as why:
            assert "app-menu-button" in str(why)
        print(f"    (layer put on in {took:.1f} s)")


def main(argv):
    i = 1
    while i < len(argv):
        if argv[i] in ("--crx", "--layer", "--engine") and i + 1 < len(argv):
            ARGS[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            print(__doc__.strip())
            return 2
    failed = skipped = 0
    for fn in TESTS:
        try:
            fn()
            print(f"ok    {fn.__name__}")
        except Skip as e:
            skipped += 1
            print(f"skip  {fn.__name__} ({e})")
        except Exception:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {fn.__name__}")
            traceback.print_exc()
    print(f"{len(TESTS) - failed - skipped} passed, {failed} failed, {skipped} left out")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
