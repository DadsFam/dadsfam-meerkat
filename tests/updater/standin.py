#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""A stand-in for GitHub (api.github.com, github.com, raw.githubusercontent.com and the download hosts), over HTTPS
with a test certificate, for the updater tests. Only inside a throwaway test container. It answers the way GitHub does
(seen on 22 December 2026), so that a test passes only if the updater copes with GitHub's real answers:

  - a release download, github.com/OWNER/REPO/releases/download/TAG/FILE, is a 302 to
    release-assets.githubusercontent.com/github-production-release-asset/ID/UUID?...&se=...&sig=..., a second address
    that serves the file. That address only works with its signed query string, for 5 minutes (403 otherwise, like
    GitHub's file host); a download that goes on later has to ask github.com again;
  - api.github.com counts questions: 60 an hour, each answer with X-RateLimit-Limit, -Remaining, -Reset, -Used and
    -Resource. With none left it answers 403 "API rate limit exceeded" with X-RateLimit-Remaining 0. A question
    answered 304 (If-None-Match) counts too, as on GitHub. A 404 answer is GitHub's JSON one;
  - every other answer carries an ETag and answers If-None-Match with 304.

    python3 -I standin.py SITE CERT KEY LOG [PORT]

SITE/<host>/<path> is served as https://<host>/<path> (a query string is ignored). The files are read on every
request, so a test changes what "GitHub" says by changing files. Optional files in SITE change the answers:
    files.json      {"host/path": "/real/file"}   a big file served from elsewhere, without copying it
    redirect.json   {"host/path": "https://..."}  answered with this 302 instead ("" for a 302 without a Location)
    tamper.json     {"host/path": OFFSET}         that byte is changed on its way out (a file spoiled on the way);
                                                  the path is the github.com download address
    limits.json     {"remaining": N, "reset": T}  the API's count from now on (read again whenever the file changes);
                    {"secondary": {"status": 429, "retry_after": 90}}  every API question is answered with GitHub's
                                                  secondary limit ("too many at once") while this is there
Range requests work (the updater continues broken downloads). Every request goes into LOG."""
import calendar
import hashlib
import hmac
import http.server
import json
import os
import ssl
import sys
import threading
import time
import urllib.parse
import uuid

SITE, CERT, KEY, LOG = sys.argv[1:5]
PORT = int(sys.argv[5]) if len(sys.argv) > 5 else 443
ASSETS = "release-assets.githubusercontent.com"
lock = threading.Lock()
SECRET = os.urandom(16)
tokens = {}                                   # the second address's path -> the github.com download it stands for
api = {"limit": 60, "used": 0, "reset": 0, "seen": None}


def table(name):
    try:
        with open(os.path.join(SITE, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def signature(path, expires):
    return hmac.new(SECRET, f"{path}|{expires}".encode(), hashlib.sha256).hexdigest()


def api_count():
    """The API's count for this question: (allowed, remaining, reset). limits.json, when it changes, sets the count."""
    with lock:
        now = int(time.time())
        lim = table("limits.json")
        mark = json.dumps({k: v for k, v in lim.items() if k != "secondary"}, sort_keys=True)
        if mark != api["seen"]:
            api["seen"] = mark
            if "remaining" in lim:
                api["used"] = api["limit"] - int(lim["remaining"])
                api["reset"] = int(lim.get("reset") or now + 3600)
        if now >= api["reset"]:
            api["used"], api["reset"] = 0, now + 3600
        if api["used"] >= api["limit"]:
            return False, 0, api["reset"]
        api["used"] += 1
        return True, api["limit"] - api["used"], api["reset"]


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def note(self, status, extra=""):
        with lock, open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{status} {self.headers.get('Host', '?')}{self.path} {extra}\n".rstrip() + "\n")

    def answer(self, status, body=b"", kind="text/plain", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        path, _, query = self.path.partition("?")
        key = host + path
        if ".." in path.split("/"):
            self.note(400)
            return self.answer(400)
        go = table("redirect.json").get(key)
        if go is not None:
            self.note(302, "-> " + (go or "(no Location)"))
            return self.answer(302, headers=[("Location", go)] if go else [])
        if host == "api.github.com":
            return self.api(key)
        if host == ASSETS:
            return self.asset(path, query)
        parts = path.split("/")
        if host == "github.com" and len(parts) == 7 and parts[3:5] == ["releases", "download"]:
            return self.download(key, parts)
        return self.serve(key)

    # ---------------------------------------------------------------------------------------- github.com downloads

    def real_file(self, key):
        real = table("files.json").get(key) or os.path.join(SITE, key)
        return real if os.path.isfile(real) else None

    def download(self, key, parts):
        if not self.real_file(key):
            self.note(404)
            return self.answer(404, b"Not Found", "text/html; charset=utf-8")
        repo_id = int(hashlib.sha256("/".join(parts[1:3]).encode()).hexdigest()[:8], 16) % 900000000 + 10000000
        asset = str(uuid.uuid5(uuid.NAMESPACE_URL, key))
        final = f"/github-production-release-asset/{repo_id}/{asset}"
        with lock:
            tokens[final] = key
        expires = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 300))
        name = urllib.parse.quote(parts[6])
        q = (f"sp=r&sv=2018-11-09&sr=b&spr=https&se={urllib.parse.quote(expires)}"
             f"&rscd=attachment%3B+filename%3D{name}&rsct=application%2Foctet-stream"
             f"&skoid=96c2d410-5711-43a1-aedd-ab1947aa7ab0&sks=b&skv=2018-11-09&sig={signature(final, expires)}"
             f"&jwt=standin.{asset[:8]}&response-content-disposition=attachment%3B%20filename%3D{name}"
             f"&response-content-type=application%2Foctet-stream")
        go = f"https://{ASSETS}{final}?{q}"
        self.note(302, "-> " + go[:110] + "…")
        return self.answer(302, b"", "text/html; charset=utf-8", headers=[("Location", go)])

    def asset(self, path, query):
        q = urllib.parse.parse_qs(query)
        expires = (q.get("se") or [""])[0]
        key = tokens.get(path)
        good = bool(key) and hmac.compare_digest((q.get("sig") or [""])[0], signature(path, expires))
        try:
            fresh = calendar.timegm(time.strptime(expires, "%Y-%m-%dT%H:%M:%SZ")) > time.time()
        except ValueError:
            fresh = False
        if not good or not fresh:
            self.note(403, "signature missing, wrong or run out")
            body = (b'<?xml version="1.0" encoding="utf-8"?><Error><Code>AuthenticationFailed</Code><Message>Server '
                    b'failed to authenticate the request. Make sure the value of Authorization header is formed '
                    b'correctly including the signature.</Message></Error>')
            return self.answer(403, body, "application/xml")
        return self.serve(key, etag=False)

    # ---------------------------------------------------------------------------------------- api.github.com

    def api(self, key):
        lim = table("limits.json")
        second = lim.get("secondary")
        if isinstance(second, dict):
            status = int(second.get("status", 429))
            body = json.dumps({"message": "You have exceeded a secondary rate limit. Please wait a few minutes before "
                               "you try again.", "documentation_url": "https://docs.github.com/rest/overview/rate-limits-"
                               "for-the-rest-api#about-secondary-rate-limits", "status": str(status)}).encode()
            heads = [("Retry-After", str(second["retry_after"]))] if second.get("retry_after") else []
            self.note(status, "secondary rate limit")
            return self.answer(status, body, "application/json; charset=utf-8", heads)
        allowed, remaining, reset = api_count()
        heads = [("X-RateLimit-Limit", str(api["limit"])), ("X-RateLimit-Remaining", str(remaining)),
                 ("X-RateLimit-Reset", str(reset)), ("X-RateLimit-Used", str(api["limit"] - remaining)),
                 ("X-RateLimit-Resource", "core"), ("X-GitHub-Api-Version-Selected", "2022-11-28")]
        if not allowed:
            body = json.dumps({"message": "API rate limit exceeded for 127.0.0.1. (But here's the good news: "
                               "Authenticated requests get a higher rate limit. Check out the documentation for more "
                               "details.)", "documentation_url": "https://docs.github.com/rest/overview/resources-in-"
                               "the-rest-api#rate-limiting", "status": "403"}).encode()
            self.note(403, "rate limit exceeded")
            return self.answer(403, body, "application/json; charset=utf-8", heads)
        if not self.real_file(key):
            body = json.dumps({"message": "Not Found", "documentation_url": "https://docs.github.com/rest",
                               "status": "404"}).encode()
            self.note(404, f"remaining {remaining}")
            return self.answer(404, body, "application/json; charset=utf-8", heads)
        return self.serve(key, extra=heads, weak=True, counted=f"remaining {remaining}")

    # ---------------------------------------------------------------------------------------- files

    def serve(self, key, etag=True, extra=(), weak=False, counted=""):
        real = self.real_file(key)
        if not real:
            self.note(404)
            return self.answer(404, b'{"message":"Not Found"}', "application/json")
        size = os.path.getsize(real)
        tag = None
        if etag and size < 8 << 20:
            with open(real, "rb") as f:
                tag = ('W/"' if weak else '"') + hashlib.sha256(f.read()).hexdigest()[:40] + '"'
            if self.headers.get("If-None-Match") == tag:
                self.note(304, counted)
                return self.answer(304, headers=[("ETag", tag), *extra])
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            start = int(a) if a else 0
            end = min(int(b), size - 1) if b else size - 1
            if start >= size:
                self.note(416)
                return self.answer(416, headers=[("Content-Range", f"bytes */{size}")])
            status = 206
        spoil = table("tamper.json").get(key)
        host = key.split("/", 1)[0]
        kind = "application/json" if real.endswith(".json") or host == "api.github.com" else "application/octet-stream"
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if tag:
            self.send_header("ETag", tag)
        for k, v in extra:
            self.send_header(k, v)
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        self.note(status, (f"{start}-{end} " if status == 206 else "") + counted)
        if self.command == "HEAD":
            return
        with open(real, "rb") as f:
            f.seek(start)
            at = start
            while at <= end:
                chunk = f.read(min(1 << 20, end - at + 1))
                if not chunk:
                    break
                if spoil is not None and at <= spoil < at + len(chunk):
                    b = bytearray(chunk)
                    b[spoil - at] ^= 0x5A
                    chunk = bytes(b)
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                at += len(chunk)


ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(CERT, KEY)
server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
server.socket = ctx.wrap_socket(server.socket, server_side=True)
print(f"stand-in ready on {PORT}", flush=True)
server.serve_forever()
