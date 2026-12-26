#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The Shield test site, for the test container only.

    python3 -I tests/shield-page/serve.py PORT LOG

The browser is started with --host-resolver-rules="MAP * 127.0.0.1:PORT, ...", so every name (doubleclick.net,
vlc.de...) comes here instead of the internet: nothing the test page asks for ever leaves the container. This server
answers every request with a harmless empty file and writes down each one it gets in LOG. A request in the log got
through; a request the Shield blocked never arrives.

Real adverts and trackers use https, and some names (google-analytics.com, facebook.net) can only be reached over
https, so the same port also speaks https, with a throwaway certificate made at start (the browser is started with
--ignore-certificate-errors for this test only).
"""
import base64
import http.server
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
# a page that sends beacons as it goes away (tests/private-check.py: a private window's last requests): one to a
# tracker that uBlock Origin blocks, one to an advert address kept alive past the page, and one to this server, which
# shows that the page really sent them
BEACON = b"""<!DOCTYPE html><meta charset="utf-8"><title>beacon page</title><p>Sends beacons as it closes.</p>
<script>
addEventListener('pagehide', () => {
  navigator.sendBeacon('https://www.google-analytics.com/collect?v=1&t=pageview&dadsfam=private-beacon');
  fetch('https://ad.doubleclick.net/pixel?dadsfam=private-keepalive',
        { keepalive: true, mode: 'no-cors' }).catch(() => {});
  navigator.sendBeacon('/beacon-control?dadsfam=private-beacon');
});
</script>
"""
GIF = bytes.fromhex("47494638396101000100800000ffffff00000021f90401000000002c00000000010001000002024401003b")
PORT, LOG = int(sys.argv[1]), sys.argv[2]
SEEN = set()


class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        local = host in ("127.0.0.1", "localhost")
        if local and self.path.startswith("/seen?"):
            # the test page asks: did this address reach the server? (how it tells a stopped frame from a loaded one)
            asked = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("b", [""])[0]
            u = urllib.parse.urlsplit(base64.b64decode(asked).decode("utf-8", "replace"))
            body = b"yes" if (u.hostname or "") + (u.path or "/") + ("?" + u.query if u.query else "") in SEEN else b"no"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if local and self.path in ("/", "/index.html"):
            SEEN.clear()   # a new visit to the test page: only what this visit asks for counts
        if not local and self.path.split("?")[0].endswith((".txt", ".dat", ".json", "serverlist.php")):
            # uBlock fetching fresh filter lists: say "not here", so it keeps the lists it came with
            self.send_error(404)
            return
        if local and self.path.startswith("/slow/"):
            time.sleep(int(self.path.rsplit("-", 1)[-1]) / 1000)      # a page that takes its time (tests/top-check.py)
        SEEN.add(host + self.path)
        with open(LOG, "a") as f:
            f.write(f"{host}{self.path}\n")
        if local and self.path in ("/", "/index.html"):
            body, kind = open(os.path.join(HERE, "index.html"), "rb").read(), "text/html; charset=utf-8"
        elif local and self.path == "/beacon.html":
            body, kind = BEACON, "text/html; charset=utf-8"
        elif host in ("127.0.0.1", "localhost") and self.path == "/test.js":
            body, kind = open(os.path.join(HERE, "test.js"), "rb").read(), "text/javascript"
        elif local and self.path.startswith("/download/"):
            body, kind = b"A file from the test server.", "application/octet-stream"
        elif self.path.split("?")[0].endswith((".gif", ".png", ".jpg")) or self.path.startswith("/p?"):
            body, kind = GIF, "image/gif"
        elif ".js" in self.path or "/ttj" in self.path or "/gtag/" in self.path:
            body, kind = b"/* an empty script from the test server */\n", "text/javascript"
        else:
            body, kind = b"<!DOCTYPE html><title>test</title><p>A page from the test server.</p>", "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if local and self.path.startswith("/download/"):
            self.send_header("Content-Disposition", "attachment")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # beacons: what they send is read and dropped; the request is written down like any other
        try:
            self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1 << 20))
        except (OSError, ValueError):
            pass
        self.do_GET()

    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    """Plain http, or https when the first byte the browser sends opens a TLS handshake."""

    def get_request(self):
        sock, addr = super().get_request()
        try:
            first = sock.recv(1, socket.MSG_PEEK)
        except OSError:
            first = b""
        if first == b"\x16":
            sock = TLS.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
        return sock, addr

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
            return   # the browser dropped a request it no longer needed (a page loaded again, a tab closed)
        super().handle_error(request, client_address)

    def finish_request(self, request, client_address):
        if isinstance(request, ssl.SSLSocket):
            try:
                request.do_handshake()
            except (ssl.SSLError, OSError):
                return
        super().finish_request(request, client_address)


with tempfile.TemporaryDirectory() as tmp:
    cert, key = os.path.join(tmp, "cert.pem"), os.path.join(tmp, "key.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert,
                    "-days", "2", "-subj", "/CN=shield-test"], check=True, capture_output=True)
    TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    TLS.load_cert_chain(cert, key)
Server(("127.0.0.1", PORT), Answer).serve_forever()
