#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Puts DadsFam Meerkat's name, words and pictures into an engine folder, without compiling anything.

    python3 -I tools/brand.py words ENGINE MAP              layer/brand/strings.map into ENGINE/locales/*.pak
    python3 -I tools/brand.py pictures ENGINE MAP PNGDIR    layer/brand/pictures.map: the engine's logos become ours
    python3 -I tools/brand.py paths ENGINE [windows]        the engine reads DadsFam's policy place (and on Linux no
                                                            shared extension folder)
    python3 -I tools/brand.py audit ENGINE [WORD...]        texts that still say WORD (default: Chromium, Google)

Every step changes the folder, so give it a copy of the engine (tools/build.py does). The code lives in
app/dadsfam_meerkat/brand.py, which the updater on people's computers uses too.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
from dadsfam_meerkat.brand import *  # noqa: E402,F401,F403
from dadsfam_meerkat import brand as _code  # noqa: E402


def main(argv):
    if len(argv) < 3:
        print(__doc__.strip())
        return 2
    what, engine = argv[1], argv[2]
    if what == "words" and len(argv) == 4:
        _code.brand_words(engine, argv[3])
    elif what == "pictures" and len(argv) == 5:
        _code.brand_pictures(engine, argv[3], argv[4])
    elif what == "paths":
        _code.set_paths(engine, argv[3] if len(argv) > 3 else "linux")
    elif what == "audit":
        _code.audit(engine, argv[3:] or ["Chromium", "Google"])
    else:
        print(__doc__.strip())
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
