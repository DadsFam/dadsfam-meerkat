# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Linux, on Wayland with an AMD graphics card: would this engine's graphics process crash on it? The starter asks this
before each start on such a computer; it takes a few hundredths of a second. It prints "notiling" when it would, and nothing when all is well
or when it can't tell.

Since Mesa 26.3 the older AMD cards (GFX6 to GFX8: Radeon HD 7000 up to RX 590) offer picture buffers in layouts whose
number has bit 31 set. Chromium's NativePixmapEGLBinding puts that number through a check for whole numbers with a sign,
and stops the graphics process (https://github.com/electron/electron/issues/56129). It does that three times, the system
writes a crash dump each time (4 to 5 seconds), and only then does the window come, drawn without the graphics card.
Mesa's own AMD_DEBUG=notiling makes Mesa use plain (linear) buffers instead, which every program takes, and the window
is drawn by the graphics card. This can go once the engine has Chromium's own fix (CL 8847181).

Only the desktop is asked, over its Wayland socket: which layouts does it take (zwp_linux_dmabuf_v1)? Nothing is made
or shown. This file is run by itself (python3 -I graphics.py), so that nothing else has to be read."""
import array
import os
import socket
import struct
import sys

SECONDS = 1.0                     # a desktop that doesn't answer in time: start as usual


def trips_engine(modifier):
    """A layout of AMD's (vendor 2 in the top byte) for its older cards (tile version 0 in the lowest byte), with bit
    31 set. Plain (0) and "not known" (all ones but the top byte) are never one."""
    return modifier >> 56 == 0x02 and modifier & 0xFF == 0 and bool(modifier & 0x80000000)


def layouts(path):
    """Every layout the desktop says it takes, as a set of numbers. Raises OSError or ValueError when it doesn't say."""
    found, fds, data = set(), [], b""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(SECONDS)

    def ask(obj, op, body=b""):
        s.sendall(struct.pack("=II", obj, (8 + len(body)) << 16 | op) + body)

    try:
        s.connect(path)
        ask(1, 1, struct.pack("=I", 2))                     # wl_display.get_registry: 2
        ask(1, 0, struct.pack("=I", 3))                     # wl_display.sync: 3 (it has listed everything by then)
        while True:
            got, extra, _, _ = s.recvmsg(65536, socket.CMSG_LEN(16 * 4))
            if not got:
                raise ValueError("the desktop hung up")
            for level, kind, body in extra:
                if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                    a = array.array("i")
                    a.frombytes(body[:len(body) - len(body) % a.itemsize])
                    fds.extend(a)
            data += got
            while len(data) >= 8:
                obj, word = struct.unpack_from("=II", data)
                size, op = word >> 16, word & 0xFFFF
                if size < 8:
                    raise ValueError("not a Wayland message")
                if len(data) < size:
                    break
                body, data = data[8:size], data[size:]
                if obj == 1 and op == 0:
                    raise ValueError("the desktop refused")
                if obj == 2 and op == 0:                    # wl_registry.global
                    name, n = struct.unpack_from("=II", body)
                    kind = body[8:8 + n - 1]
                    version = struct.unpack_from("=I", body, 8 + (n + 3) // 4 * 4)[0]
                    if kind == b"zwp_linux_dmabuf_v1" and version >= 4:
                        text = kind + b"\0" * (4 - len(kind) % 4)
                        ask(2, 0, struct.pack("=II", name, len(kind) + 1) + text + struct.pack("=II", 4, 4))
                        ask(4, 2, struct.pack("=I", 5))     # get_default_feedback: 5
                        found.add(0)
                elif obj == 3 and op == 0 and not found:
                    return found                            # it has no such list
                elif obj == 5 and op == 1:                  # format_table: a file of 16 bytes a row
                    table = os.pread(fds.pop(0), min(struct.unpack("=I", body)[0], 1 << 20), 0)
                    found.update(m for _, _, m in struct.iter_unpack("=4sIQ", table[:len(table) // 16 * 16]))
                elif obj == 5 and op == 0:                  # done
                    return found
    finally:
        s.close()
        for fd in fds:
            os.close(fd)


def main():
    name = os.environ.get("WAYLAND_DISPLAY")
    if not name:
        return 0
    try:
        if any(trips_engine(m) for m in layouts(os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/", name))):
            print("notiling")
    except (OSError, ValueError, IndexError, struct.error):
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
