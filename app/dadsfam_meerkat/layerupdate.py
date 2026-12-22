# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam's own updates (our code, the theme, the words, the uBlock Origin that comes with the package): releases on
DadsFam Meerkat's GitHub page, signed with Meerkat's release key. The package is downloaded and checked here, as the
person; installing it takes the system's password window on Linux (the install-update helper checks everything again
as the administrator) and the silent per-person installer on Windows."""
import os
import re
import shutil

from . import net, sigfile, util

REPO = "DadsFam/dadsfam-meerkat"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
FEED = f"https://github.com/{REPO}/releases.atom"
DOWNLOAD = f"https://github.com/{REPO}/releases/download/{{tag}}/{{name}}"
MAX = 150 * 1000 * 1000


def package_name(kind, version):
    return {"rpm": f"dadsfam-meerkat-{version}-1.x86_64.rpm",
            "pacman": f"dadsfam-meerkat-{version}-1-x86_64.pkg.tar.zst",
            "exe": f"DadsFam-Meerkat-Setup-{version}.exe"}[kind]


class Release:
    def __init__(self, version, tag, assets):
        self.version, self.tag, self.assets = version, tag, assets
        self.refused = []


def latest(fetch=None, cache=None):
    """DadsFam Meerkat's newest release on GitHub; None when there is none yet (GitHub answers 404 when the project has
    no release, or isn't public yet)."""
    obj = fetch() if fetch else net.get_json(LATEST, cache=cache, accept_missing=True)
    if obj is None:
        return None
    tag = obj.get("tag_name") if isinstance(obj, dict) else None
    m = re.fullmatch(r"v?(\d{1,4}\.\d{1,4}\.\d{1,4})", tag or "")
    if not m:
        raise net.NetError("DadsFam Meerkat's newest release can't be read")
    assets = {a["name"]: a for a in obj.get("assets") or [] if isinstance(a, dict) and isinstance(a.get("name"), str)}
    r = Release(m.group(1), tag, assets)
    if obj.get("draft") or obj.get("prerelease"):
        r.refused.append("it is a test release")
    return r


def fetch(release, kind, folder, key_raw, progress=None):
    """SHA256SUMS, its signature and the package into folder, all checked. Returns the three paths."""
    name = package_name(kind, release.version)
    for n in ("SHA256SUMS", "SHA256SUMS.sig", name):
        if n not in release.assets:
            raise ValueError(f"the release has no {n}")
    os.makedirs(folder, exist_ok=True)
    sums = net.get(DOWNLOAD.format(tag=release.tag, name="SHA256SUMS"), 64 * 1024)
    sig = net.get(DOWNLOAD.format(tag=release.tag, name="SHA256SUMS.sig"), 4096)
    if not sigfile.verify(sums, sig, key_raw):
        raise ValueError("the update isn't signed with DadsFam Meerkat's key")
    table = sigfile.parse_sums(sums.decode("ascii"))
    if name not in table:
        raise ValueError(f"{name} isn't in the signed list")
    size = release.assets[name].get("size")
    if not isinstance(size, int) or not 0 < size < MAX:
        raise ValueError("the package has a size that can't be right")
    util.atomic_write(os.path.join(folder, "SHA256SUMS"), sums)
    util.atomic_write(os.path.join(folder, "SHA256SUMS.sig"), sig)
    path = net.download(DOWNLOAD.format(tag=release.tag, name=name), os.path.join(folder, name), size, table[name], progress)
    return path, os.path.join(folder, "SHA256SUMS"), os.path.join(folder, "SHA256SUMS.sig")


def verify(folder, kind, version, key_raw):
    """The three files in folder, checked once more. Returns the package's path or raises ValueError."""
    name = package_name(kind, version)
    with open(os.path.join(folder, "SHA256SUMS"), "rb") as f:
        sums = f.read(64 * 1024 + 1)
    with open(os.path.join(folder, "SHA256SUMS.sig"), "rb") as f:
        sig = f.read(4097)
    if not sigfile.verify(sums, sig, key_raw):
        raise ValueError("the update isn't signed with DadsFam Meerkat's key")
    table = sigfile.parse_sums(sums.decode("ascii"))
    path = os.path.join(folder, name)
    if table.get(name) != net.sha256_file(path):
        raise ValueError("the update doesn't match its checksum")
    return path


def tidy(updates, keep_version=None):
    if not os.path.isdir(updates):
        return
    for n in os.listdir(updates):
        if n != keep_version and os.path.isdir(os.path.join(updates, n)):
            shutil.rmtree(os.path.join(updates, n), ignore_errors=True)
