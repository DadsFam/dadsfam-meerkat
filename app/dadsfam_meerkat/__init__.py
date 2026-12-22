# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam Meerkat's own program. It gets the browser engine from ungoogled-chromium, checks it, puts DadsFam's layer
on it (name, words, pictures, safety settings, the Shield) and keeps all of that up to date, as the person who uses the
computer: no administrator, no service running as root, and nothing downloaded is ever handled as root.

Only Python's standard library is used, on Linux and on Windows alike.
"""
