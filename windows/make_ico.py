#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The starter's icon from the layer's pictures: one .ico with PNG images (Windows Vista and later read those at every
size).   python3 -I windows/make_ico.py PICTURES_FOLDER OUT.ico"""
import os
import struct
import sys

SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
folder, out = sys.argv[1:3]
images = []
for n in SIZES:
    path = os.path.join(folder, f"meerkat-{n}.png")
    if os.path.exists(path):
        with open(path, "rb") as f:
            data = f.read()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            sys.exit(f"{path} isn't a PNG")
        w, h = struct.unpack(">II", data[16:24])
        if (w, h) != (n, n):
            sys.exit(f"{path} is {w}x{h}, not {n}x{n}")
        images.append((n, data))
if not any(n == 256 for n, _ in images) or not any(n == 16 for n, _ in images):
    sys.exit("the 16 and 256 pixel pictures are needed")
head = struct.pack("<HHH", 0, 1, len(images))
offset = 6 + 16 * len(images)
table, body = b"", b""
for n, data in images:
    table += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), offset + len(body))
    body += data
with open(out, "wb") as f:
    f.write(head + table + body)
print(f"{out}: {len(images)} sizes ({', '.join(str(n) for n, _ in images)})")
