#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Reads and writes the engine's resource packs (.pak, the "grit data pack" format, versions 4 and 5).

A pack is a table of numbered resources: texts in the language packs (locales/*.pak), pictures and web pages in
chrome_100_percent.pak, chrome_200_percent.pak and resources.pak. Version 5 stores identical resources once and lets
other numbers point at them ("aliases"); this module resolves those on reading and makes them again on writing, so a
change to one number never changes another number by accident.

    python3 -I tools/pak.py list FILE.pak [--names FILE.pak.info]      numbers, sizes and (with --names) names
    python3 -I tools/pak.py find FILE.pak TEXT                          the texts that contain TEXT
    python3 -I tools/pak.py get FILE.pak ID OUT                         one resource into a file
    python3 -I tools/pak.py check FILE.pak                              read it, write it again, compare

Only the standard library is used.
"""
import os
import struct
import sys

from . import util

UTF8 = 1


class Pak:
    def __init__(self, version=5, encoding=UTF8, items=None):
        self.version = version
        self.encoding = encoding
        self.items = dict(items or {})     # number -> bytes

    @classmethod
    def read(cls, path):
        with open(path, "rb") as f:
            data = f.read()
        return cls.parse(data)

    @classmethod
    def parse(cls, data):
        if len(data) < 12:
            raise ValueError("too short to be a resource pack")
        version = struct.unpack_from("<I", data, 0)[0]
        if version == 4:
            count, encoding = struct.unpack_from("<IB", data, 4)
            pos, aliases = 9, 0
        elif version == 5:
            encoding, count, aliases = struct.unpack_from("<B3xHH", data, 4)
            pos = 12
        else:
            raise ValueError(f"resource pack version {version} isn't known")
        table = [struct.unpack_from("<HI", data, pos + 6 * i) for i in range(count + 1)]
        pos += 6 * (count + 1)
        items = {}
        for i in range(count):
            number, start = table[i]
            end = table[i + 1][1]
            if not (0 <= start <= end <= len(data)):
                raise ValueError(f"resource {number} points outside the file")
            items[number] = data[start:end]
        for i in range(aliases):
            number, index = struct.unpack_from("<HH", data, pos + 4 * i)
            if index >= count:
                raise ValueError(f"alias {number} points at a resource that isn't there")
            items[number] = items[table[index][0]]
        return cls(version, encoding, items)

    def to_bytes(self):
        numbers = sorted(self.items)
        if self.version == 4:
            out = bytearray(struct.pack("<IIB", 4, len(numbers), self.encoding))
            start = len(out) + 6 * (len(numbers) + 1)
            body = bytearray()
            for n in numbers:
                out += struct.pack("<HI", n, start + len(body))
                body += self.items[n]
            out += struct.pack("<HI", 0, start + len(body))
            return bytes(out + body)
        # version 5: the first number with given contents owns them, later numbers with the same contents are aliases
        owner, own, alias = {}, [], []
        for n in numbers:
            blob = self.items[n]
            if blob in owner:
                alias.append(n)
            else:
                owner[blob] = len(own)
                own.append(n)
        out = bytearray(struct.pack("<IB3xHH", 5, self.encoding, len(own), len(alias)))
        start = len(out) + 6 * (len(own) + 1) + 4 * len(alias)
        body = bytearray()
        for n in own:
            out += struct.pack("<HI", n, start + len(body))
            body += self.items[n]
        out += struct.pack("<HI", 0, start + len(body))
        for n in alias:
            out += struct.pack("<HH", n, owner[self.items[n]])
        return bytes(out + body)

    def write(self, path):
        """A new file in the old one's place. The old file is never changed in place: another engine folder may share
        it (a hard link), and that one has to stay as it is."""
        data = self.to_bytes()
        tmp = path + ".dadsfam-new"
        with open(tmp, "wb") as f:
            f.write(data)
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        except OSError:
            pass
        util.replace(tmp, path)

    def text(self, number):
        blob = self.items[number]
        return blob.decode("utf-16-le" if self.encoding == 2 else "utf-8")

    def set_text(self, number, words):
        self.items[number] = words.encode("utf-16-le" if self.encoding == 2 else "utf-8")


def read_names(path):
    """name -> number, from the .pak.info file that the engine's build leaves next to a language pack."""
    names = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split(",")
            if len(parts) >= 2 and parts[1].isdigit():
                names[parts[0]] = int(parts[1])
    return names


def main(argv):
    if len(argv) < 3:
        print(__doc__.strip())
        return 2
    what, path = argv[1], argv[2]
    pak = Pak.read(path)
    if what == "list":
        names = {}
        if len(argv) > 4 and argv[3] == "--names":
            names = {v: k for k, v in read_names(argv[4]).items()}
        print(f"# version {pak.version}, encoding {pak.encoding}, {len(pak.items)} resources")
        for n in sorted(pak.items):
            print(n, len(pak.items[n]), names.get(n, ""), sep="\t")
    elif what == "find":
        needle = argv[3]
        for n in sorted(pak.items):
            try:
                t = pak.text(n)
            except UnicodeDecodeError:
                continue
            if needle in t:
                print(n, t.replace("\n", "\\n"), sep="\t")
    elif what == "get":
        with open(argv[4], "wb") as f:
            f.write(pak.items[int(argv[3])])
    elif what == "check":
        with open(path, "rb") as f:
            original = f.read()
        again = Pak.parse(pak.to_bytes())
        same = again.items == pak.items
        print(f"{len(pak.items)} resources, read back {'the same' if same else 'DIFFERENT'};"
              f" {len(original)} bytes before, {len(pak.to_bytes())} after")
        return 0 if same else 1
    else:
        print(__doc__.strip())
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
