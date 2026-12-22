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

The code lives in app/dadsfam_meerkat/pak.py, which the updater on people's computers uses too; this is the
command for DadsFam's own use.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from dadsfam_meerkat.pak import *  # noqa: E402,F401,F403
from dadsfam_meerkat import pak as _code  # noqa: E402

if __name__ == "__main__":
    sys.exit(_code.main(sys.argv))
