# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Finding, checking, downloading and unpacking the browser engine: ungoogled-chromium's own builds, from its own
GitHub pages. Nothing here talks to a Google server.

An engine is only used when two independent records agree on it, each for the same three things together - the tag,
the file name and the SHA-256:
  1. GitHub's record of the release (the API gives the checksum GitHub computed for every file), and
  2. ungoogled-chromium-binaries, the project's list of builds, where each build has a file of its own.
On top of that: the file name has to be the one for that tag, a name that is seen with two different checksums is
never trusted, the build has to be out for 24 hours (time for anybody to notice a bad one), and it may not be on
DadsFam's stop list. The download has to have that same checksum."""
import configparser
import os
import re
import shutil
import tarfile
import xml.etree.ElementTree as ET
import zipfile

from . import net, util

OWNER = "ungoogled-software"
REPO = {"linux": "ungoogled-chromium-portablelinux", "windows": "ungoogled-chromium-windows"}
BUILDS = {"linux": "linux_portable/64bit", "windows": "windows/64bit"}
RELEASES = "https://api.github.com/repos/{owner}/{repo}/releases?per_page=15"
FEED = "https://github.com/{owner}/{repo}/releases.atom"
BUILDS_URL = "https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium-binaries/master/config/platforms/{dir}/{name}.ini"
SOURCE_TAGS = "https://github.com/ungoogled-software/ungoogled-chromium/tags.atom"
DOWNLOAD = "https://github.com/{owner}/{repo}/releases/download/{tag}/{name}"
WAIT = 24 * 3600
MAX_SIZE = 450 * 1000 * 1000


def file_name(platform, tag):
    if platform == "windows":
        return f"ungoogled-chromium_{tag}_windows_x64.zip"
    return f"ungoogled-chromium-{tag}-x86_64_linux.tar.xz"


def program(platform):
    return "chrome.exe" if platform == "windows" else "chrome"


class Candidate:
    def __init__(self, tag, platform):
        self.tag = tag
        self.platform = platform
        self.name = file_name(platform, tag)
        self.url = DOWNLOAD.format(owner=OWNER, repo=REPO[platform], tag=tag, name=self.name)
        self.size = None
        self.sha256 = None
        self.ready_at = None          # when the last of the records about it was made
        self.published = None
        self.refused = []             # reasons, in words

    def key(self):
        return util.version_key(self.tag)

    def __repr__(self):
        return f"<{self.tag} {'ok' if not self.refused else '; '.join(self.refused)}>"


def list_releases(platform, cache=None):
    return net.get_json(RELEASES.format(owner=OWNER, repo=REPO[platform]), cache=cache)


def feed_tags(platform, cache=None):
    """The engine tags in GitHub's feed of releases, newest first (costs nothing from the API's hourly allowance)."""
    return [t for t in net.feed_tags(FEED.format(owner=OWNER, repo=REPO[platform]), cache=cache) if util.version_key(t)]


def candidates(platform, releases, remembered=None):
    """Every release that looks like an engine build, newest first, with what GitHub says about its file. Reasons to
    refuse one are collected in .refused rather than raised, so the next one can be looked at."""
    remembered = remembered or {}
    names = {}                                        # file name -> the checksums GitHub gives it, in any release
    for rel in releases if isinstance(releases, list) else []:
        for a in rel.get("assets") or []:
            d = a.get("digest") or ""
            if isinstance(a.get("name"), str) and d.startswith("sha256:"):
                names.setdefault(a["name"], set()).add(d[7:].lower())
    out = []
    for rel in releases if isinstance(releases, list) else []:
        tag = rel.get("tag_name")
        if not isinstance(tag, str) or util.version_key(tag) is None:
            continue
        c = Candidate(tag, platform)
        out.append(c)
        if rel.get("draft") or rel.get("prerelease"):
            c.refused.append("it is a draft or a test release")
            continue
        assets = {a.get("name"): a for a in rel.get("assets") or [] if isinstance(a, dict)}
        a = assets.get(c.name)
        if a is None:
            ending = "-x86_64_linux.tar.xz" if platform == "linux" else "_windows_x64.zip"
            others = [n for n in assets if isinstance(n, str) and n.endswith(ending)]
            if others:
                c.refused.append(f"its file is called {others[0]}, which is the name for another version")
            else:
                c.refused.append("it has no file for this computer")
            continue
        digest = (a.get("digest") or "").lower()
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            c.refused.append("GitHub gives no checksum for its file")
            continue
        c.sha256 = digest[7:]
        if len(names.get(c.name, ())) > 1:
            c.refused.append("its file name is used for files with different checksums")
        if c.name in remembered and remembered[c.name] != c.sha256:
            c.refused.append("its file name was seen before with another checksum")
        if a.get("browser_download_url") != c.url:
            c.refused.append("its download address isn't the one for this release")
        size = a.get("size")
        if not isinstance(size, int) or not 50 * 1000 * 1000 < size < MAX_SIZE:
            c.refused.append("its file has a size that can't be right")
        c.size = size
        times = [util.parse_time(rel.get("published_at")), util.parse_time(a.get("updated_at")),
                 util.parse_time(a.get("created_at"))]
        if None in times[:2]:
            c.refused.append("GitHub gives no time for it")
        else:
            c.published = times[0]
            c.ready_at = max(t for t in times if t is not None)
    out.sort(key=lambda c: c.key(), reverse=True)
    return out


def builds_names(tag):
    """The file of the builds list that describes this tag. Windows tags may carry one more number (159.0.8154.58-1.1)
    that the builds list leaves out of the file's name, but never out of the address inside it."""
    names = [tag]
    m = re.fullmatch(r"(.+-\d+)\.\d+", tag)
    if m:
        names.append(m.group(1))
    return names


def builds_record(platform, tag, fetch=None):
    """(name -> (url, sha256), publication time) from the builds list, or None when it has no file for this tag."""
    fetch = fetch or (lambda url: net.get(url, 64 * 1024, accept_missing=True))
    for name in builds_names(tag):
        data = fetch(BUILDS_URL.format(dir=BUILDS[platform], name=name))
        if data is None:
            continue
        cp = configparser.ConfigParser(interpolation=None, strict=True)
        try:
            cp.read_string(data.decode("utf-8"))
        except (UnicodeDecodeError, configparser.Error):
            raise net.NetError("the builds list can't be read") from None
        files = {}
        for section in cp.sections():
            if section == "_metadata":
                continue
            files[section] = (cp.get(section, "url", fallback=""), cp.get(section, "sha256", fallback="").lower())
        published = cp.get("_metadata", "publication_time", fallback="")
        when = util.parse_time(published if re.search(r"(Z|[+-]\d\d:\d\d)$", published) else published + "Z")
        return files, when
    return None


def check_builds(c, record):
    """Adds to c.refused what the builds list says against it."""
    if record is None:
        c.refused.append("ungoogled-chromium's list of builds doesn't have it")
        return
    files, when = record
    if c.name not in files:
        c.refused.append("ungoogled-chromium's list of builds doesn't have its file")
        return
    url, sha = files[c.name]
    if url != c.url:
        c.refused.append("ungoogled-chromium's list of builds gives another address for its file")
    if sha != c.sha256:
        c.refused.append("ungoogled-chromium's list of builds gives another checksum than GitHub")
    for other, (u, s) in files.items():
        if other != c.name and s == c.sha256:
            c.refused.append("its checksum is listed for another file name too")
    if when is not None and c.ready_at is not None:
        c.ready_at = max(c.ready_at, when)


def check_time(c, now):
    if c.ready_at is not None and now - c.ready_at < WAIT:
        hours = max(1, int((WAIT - (now - c.ready_at)) / 3600 + 0.999))
        c.refused.append(f"it came out less than 24 hours ago (usable in about {hours} hours)")


# ------------------------------------------------------------------------------------------------ "behind"

def source_tags(fetch=None, cache=None):
    """(tag, time) of ungoogled-chromium's newest source tags, from GitHub's feed of them."""
    fetch = fetch or (lambda url: net.get(url, 2 << 20, cache=cache))
    data = fetch(SOURCE_TAGS)
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise net.NetError("the list of ungoogled-chromium's tags can't be read") from None
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for entry in root.findall("a:entry", ns):
        title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
        when = util.parse_time((entry.findtext("a:updated", default="", namespaces=ns) or "").strip())
        if util.version_key(title) and when:
            out.append((title, when))
    if not out:
        raise net.NetError("the list of ungoogled-chromium's tags is empty")
    return out


def behind(installed_tag, tags, now):
    """(days, newest tag): days since the first source tag newer than the installed engine appeared; 0 if none is."""
    mine = util.version_key(installed_tag)
    newest = max(tags, key=lambda t: util.version_key(t[0]))[0]
    if mine is None:
        return 0, newest
    newer = [when for tag, when in tags if util.version_key(tag)[:5] > mine[:5]]
    if not newer:
        return 0, newest
    return max(0, int((now - min(newer)) // 86400)), newest


# ------------------------------------------------------------------------------------------------ unpacking

SKIP = {"chromedriver", "chrome-wrapper", "chromedriver.exe"}


def unpack(archive, dest, platform, progress=None):
    """The engine from its archive into dest (which must not exist yet), with every name checked: one top folder, no
    absolute names, no "..", no links that lead out, nothing but files, folders and links. The engine's test-automation
    driver is left out; nobody browsing needs it."""
    tmp = dest + ".unpacking"
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(tmp)
    try:
        if platform == "windows":
            _unzip(archive, tmp, progress)
        else:
            _untar(archive, tmp, progress)
        tops = os.listdir(tmp)
        if len(tops) != 1 or not os.path.isdir(os.path.join(tmp, tops[0])):
            raise ValueError("the engine's archive doesn't have the one folder it should have")
        inner = os.path.join(tmp, tops[0])
        if not os.path.isfile(os.path.join(inner, program(platform))):
            raise ValueError("the engine's archive has no browser in it")
        util.rename(inner, dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return dest


def _safe_name(name):
    """The parts of a name in the archive, refused when it could lead outside the folder: absolute, "..", or a ":" in any
    part (on Windows a drive letter there starts a new path, and no file of the engine has one)."""
    parts = name.replace("\\", "/").split("/")
    if name.startswith(("/", "\\")) or ".." in parts or any(":" in p for p in parts) or "\0" in name:
        raise ValueError(f"the engine's archive has a strange name in it: {name!r}")
    return [p for p in parts if p not in ("", ".")]


def _inside(tmp, parts):
    """The path for these parts, made sure to be inside tmp."""
    target = os.path.join(tmp, *parts)
    base = os.path.realpath(tmp)
    if os.path.commonpath([base, os.path.realpath(target)]) != base:
        raise ValueError(f"the engine's archive has a name that leads elsewhere: {'/'.join(parts)!r}")
    return target


def _untar(archive, tmp, progress):
    total = os.path.getsize(archive)
    with open(archive, "rb") as raw, tarfile.open(fileobj=raw, mode="r|xz") as tar:
        for m in tar:
            parts = _safe_name(m.name)
            if not parts:
                continue
            if len(parts) == 2 and parts[1] in SKIP:
                continue
            target = _inside(tmp, parts)
            if m.isdir():
                os.makedirs(target, exist_ok=True)
            elif m.isfile():
                os.makedirs(os.path.dirname(target), exist_ok=True)
                src = tar.extractfile(m)
                with open(target, "wb") as f:
                    shutil.copyfileobj(src, f, 1 << 20)
                os.chmod(target, 0o755 if m.mode & 0o111 else 0o644)
            elif m.issym():
                link = m.linkname
                if link.startswith("/") or ".." in link.split("/") or "/" in link:
                    raise ValueError(f"the engine's archive has a link that leads elsewhere: {m.name}")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                os.symlink(link, target)
            else:
                raise ValueError(f"the engine's archive has something that isn't a file: {m.name}")
            if progress:
                progress(raw.tell(), total)


def _unzip(archive, tmp, progress):
    with zipfile.ZipFile(archive) as zf:
        infos = zf.infolist()
        total = sum(i.file_size for i in infos) or 1
        done = 0
        for i in infos:
            parts = _safe_name(i.filename)
            if not parts:
                continue
            if len(parts) == 2 and parts[1] in SKIP:
                continue
            target = _inside(tmp, parts)
            if i.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            if (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f"the engine's archive has a link in it: {i.filename}")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zf.open(i) as src, open(target, "wb") as f:
                shutil.copyfileobj(src, f, 1 << 20)
            done += i.file_size
            if progress:
                progress(done, total)
