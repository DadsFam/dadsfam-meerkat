#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Asks a running test browser one question over its debugging port, for the tests in the test container only.

    python3 -I tests/cdp.py PORT MATCH EXPRESSION

The browser must have been started with --remote-debugging-port=PORT and a throwaway profile. MATCH picks the page or
worker whose address contains it (such as "report.html"); EXPRESSION is JavaScript run there, and may be a promise.
Its value is printed as JSON. Only the Python standard library is used: a tiny WebSocket client is written out here.
"""
import base64
import json
import os
import socket
import struct
import sys
import time
import urllib.parse
import urllib.request


def targets(port):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as r:
        return json.load(r)


def connect(url):
    u = urllib.parse.urlsplit(url)
    s = socket.create_connection((u.hostname, u.port), timeout=60)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = s.recv(4096)
        if not chunk:
            raise SystemExit("the browser closed the connection")
        data += chunk
    head, rest = data.split(b"\r\n\r\n", 1)
    if b" 101 " not in head.split(b"\r\n")[0]:
        raise SystemExit("the browser refused: " + head.decode(errors="replace"))
    return s, rest


def send(s, text):
    data = text.encode()
    head = bytearray([0x81])
    n = len(data)
    if n < 126:
        head.append(0x80 | n)
    elif n < 65536:
        head.append(0x80 | 126)
        head += struct.pack(">H", n)
    else:
        head.append(0x80 | 127)
        head += struct.pack(">Q", n)
    mask = os.urandom(4)
    s.sendall(bytes(head) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


class Reader:
    def __init__(self, s, buf):
        self.s, self.buf = s, buf

    def need(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise EOFError("closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def message(self):
        parts = []
        while True:
            b1, b2 = self.need(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self.need(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self.need(8))[0]
            if b2 & 0x80:
                self.need(4)
            payload = self.need(n)
            op = b1 & 0x0F
            if op == 8:
                raise EOFError("closed")
            if op in (9, 10):
                continue
            parts.append(payload)
            if b1 & 0x80:
                return b"".join(parts).decode()


def evaluate(port, match, expression, wait=20):
    end = time.time() + wait
    while True:
        found = [t for t in targets(port) if match in t.get("url", "") and t.get("webSocketDebuggerUrl")]
        if found or time.time() > end:
            break
        time.sleep(0.5)
    if not found:
        raise SystemExit(f"no page or worker with {match!r} in its address")
    s, rest = connect(found[0]["webSocketDebuggerUrl"])
    reader = Reader(s, rest)
    send(s, json.dumps({"id": 1, "method": "Runtime.evaluate",
                        "params": {"expression": expression, "awaitPromise": True, "returnByValue": True,
                                   "userGesture": True}}))
    while True:
        msg = json.loads(reader.message())
        if msg.get("id") == 1:
            break
    s.close()
    result = msg.get("result", {})
    if "exceptionDetails" in result:
        raise SystemExit("the expression failed: " + json.dumps(result["exceptionDetails"])[:600])
    return result.get("result", {}).get("value")


def main(argv):
    if len(argv) != 4:
        print(__doc__.strip())
        return 2
    print(json.dumps(evaluate(int(argv[1]), argv[2], argv[3]), indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
