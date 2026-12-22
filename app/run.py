# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam Meerkat's updater and first-start window. Started by the Linux starter (/usr/bin/dadsfam-meerkat) and by
DadsFam Meerkat.exe on Windows, always as  python3 -I run.py COMMAND  (see dadsfam_meerkat/cli.py)."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dadsfam_meerkat.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
