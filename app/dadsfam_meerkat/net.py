# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Getting files from the internet: HTTPS only, to GitHub only, with the computer's own list of trusted certificates,
never more than a file may be, and downloads that go on where they stopped. Nothing about the person goes with a
request: the program says only that it is DadsFam Meerkat's updater.

GitHub answers every download (github.com/OWNER/REPO/releases/download/TAG/FILE) with a 302 to one of its file servers
(release-assets.githubusercontent.com, before that objects.githubusercontent.com), whose address carries a signed query
string. Every step of the way is checked (HTTPS, one of GitHub's names, at most a few steps), and the status, the size
and the file are read from the last answer only.

GitHub's API allows 60 questions an hour from one internet address, shared by every computer behind it. When GitHub
says to wait (429, or 403 with its rate-limit signs), NetError.retry_at says until when, and the updater doesn't ask
again before then."""
import base64
import email.utils
import hashlib
import http.client
import json
import os
import socket
import ssl
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from . import util

# Engines and uBlock Origin come from GitHub's release pages, DadsFam's own updates too. A download from github.com is
# sent on to one of GitHub's file servers, any name under githubusercontent.com (GitHub has moved its file servers to a
# new name before; every file is checked by its checksum or signature anyway).
HOSTS = {"api.github.com", "github.com", "raw.githubusercontent.com", "objects.githubusercontent.com",
         "release-assets.githubusercontent.com", "codeload.github.com"}
FILE_SERVERS = ".githubusercontent.com"
ROOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "github-roots.crt")


def github_host(host):
    host = (host or "").lower()
    return host in HOSTS or (host.endswith(FILE_SERVERS) and len(host) > len(FILE_SERVERS)
                             and all(c.isalnum() or c in "-." for c in host))
AGENT = "DadsFam-Meerkat-Updater/1"
TIMEOUT = 30


class NetError(Exception):
    """offline: the internet (or GitHub) couldn't be reached at all, as opposed to an answer that was wrong.
    retry_at: when GitHub asked to wait (its rate limits), the time (seconds since 1970) not to ask again before."""

    def __init__(self, text, offline=False, status=None, retry_at=None):
        super().__init__(text)
        self.offline = offline
        self.status = status
        self.retry_at = retry_at

    @property
    def wait(self):
        """GitHub asked to slow down (its limit for questions, or a moment of too many)."""
        return self.retry_at is not None


def _retry_at(r, now=None):
    """Until when GitHub asked to wait, from its answer: Retry-After (seconds), or the time its hourly allowance starts
    again (X-RateLimit-Reset, when X-RateLimit-Remaining is 0). At least a minute, at most a day."""
    now = time.time() if now is None else now
    after = (r.getheader("Retry-After") or "").strip()
    if after.isdigit():
        return now + min(max(int(after), 60), 86400)
    reset = (r.getheader("X-RateLimit-Reset") or "").strip()
    if reset.isdigit() and (r.getheader("X-RateLimit-Remaining") or "").strip() == "0":
        return min(max(float(reset), now + 60), now + 86400)
    return now + 3600                          # no hint: GitHub's advice is to wait, so an hour


def _limited(r):
    """Is this answer GitHub saying "too many questions"? Always for 429. A 403 only with GitHub's signs of it (no
    questions left this hour, a Retry-After, or "rate limit" in its message): other 403s mean no, not later (such as a
    file host refusing an address whose signature has run out)."""
    if r.status == 429:
        return True
    if r.status != 403:
        return False
    if (r.getheader("X-RateLimit-Remaining") or "").strip() == "0" or (r.getheader("Retry-After") or "").strip():
        return True
    try:
        return b"rate limit" in r.read(4096).lower()
    except (OSError, http.client.HTTPException):
        return False


def _refusal(url, r):
    """The NetError for an answer that isn't the file: url is the address that gave it (after GitHub's redirects),
    named without its query string (a file host's address carries a signature that belongs in no log)."""
    status = r.status
    url = getattr(r, "_dadsfam_url", url).split("?")[0]
    host = urllib.parse.urlsplit(url).hostname
    return NetError(f"{host} answered {status} for {url}", status=status, retry_at=_retry_at(r) if _limited(r) else None)


_context = None


def context():
    global _context
    if _context is None:
        _context = ssl.create_default_context()
        _context.minimum_version = ssl.TLSVersion.TLSv1_2
        if util.WINDOWS:
            # Python only sees the roots already in the Windows store, and never makes Windows fetch a missing one (which
            # Windows' own programs do): a new PC may not have GitHub's yet. Ours are added to the store's.
            try:
                with open(ROOTS, encoding="ascii") as f:
                    _context.load_verify_locations(cadata=f.read())
            except (OSError, ssl.SSLError, ValueError) as e:
                util.log(f"GitHub's root certificates couldn't be added: {e}")
    return _context


# The time GitHub's servers gave (the Date of their last answer, over the checked connection), and this computer's
# clock then. A clock that runs ahead can't shorten the 24-hour wait (trusted_now).
_server_time = None


def _note_time(r):
    global _server_time
    try:
        when = email.utils.parsedate_to_datetime(r.getheader("Date") or "").timestamp()
    except (TypeError, ValueError, IndexError, OverflowError):
        return
    _server_time = (when, time.time())


def trusted_now(now):
    """The earlier of this computer's time and GitHub's (as of its last answer): an engine's or uBlock Origin's 24 hours
    only count as gone by when both clocks say so."""
    if _server_time is None:
        return now
    when, seen = _server_time
    return min(now, when + max(0.0, time.time() - seen))


def _connect(host):
    proxy = urllib.request.getproxies().get("https")
    if proxy and not urllib.request.proxy_bypass(host):
        p = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
        conn = http.client.HTTPSConnection(p.hostname, p.port or 8080, timeout=TIMEOUT, context=context())
        conn.set_tunnel(host, 443)
        return conn
    return http.client.HTTPSConnection(host, 443, timeout=TIMEOUT, context=context())


def _open(url, headers=None, hops=5):
    """The response to a GET, after following GitHub's redirects to its file servers. Every address on the way has to
    be HTTPS and one of GitHub's."""
    for _ in range(hops + 1):
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or not github_host(u.hostname) or u.port not in (None, 443) or u.username or u.password:
            raise NetError(f"refused to fetch {u.scheme}://{u.hostname}: not one of GitHub's addresses")
        conn = _connect(u.hostname)
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        h = {"User-Agent": AGENT, "Accept-Encoding": "identity"}
        if u.hostname == "api.github.com":
            h.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        h.update(headers or {})
        try:
            conn.request("GET", path, headers=h)
            r = conn.getresponse()
        except (OSError, ssl.SSLError, http.client.HTTPException) as e:
            conn.close()
            offline = not isinstance(e, ssl.SSLCertVerificationError)
            raise NetError(f"couldn't reach {u.hostname}: {e}", offline=offline) from None
        _note_time(r)
        if r.status in (301, 302, 303, 307, 308):
            where = r.getheader("Location") or ""
            r.close()
            conn.close()
            if not where:
                raise NetError(f"{u.hostname} sent us on without saying where")
            url = urllib.parse.urljoin(url, where)
            continue
        r._dadsfam_conn = conn
        r._dadsfam_url = url
        return r
    raise NetError("too many redirects")


class Cache:
    """GitHub's answers kept with their ETag, so the next question can be "has it changed?" (If-None-Match); a 304
    answer means the kept copy is still right. That saves the download (GitHub still counts the question)."""

    def __init__(self, path):
        self.path = path
        self.table = util.read_json(path, {}, limit=8 << 20) or {}
        if not isinstance(self.table, dict):
            self.table = {}

    def etag(self, url):
        e = self.table.get(url)
        return e.get("etag") if isinstance(e, dict) and isinstance(e.get("etag"), str) else None

    def body(self, url):
        try:
            return base64.b64decode(self.table[url]["body"])
        except (KeyError, TypeError, ValueError):
            return None

    def put(self, url, etag, data):
        if not etag or len(data) > 2 << 20:
            return
        self.table[url] = {"etag": etag, "body": base64.b64encode(data).decode("ascii")}
        try:
            util.write_json(self.path, self.table, 0o600)
        except OSError:
            pass


def get(url, limit, accept_missing=False, cache=None):
    """The whole answer as bytes, never more than limit. A missing page is None when accept_missing. With a Cache, a
    copy kept from before is used when GitHub says it hasn't changed."""
    etag = cache.etag(url) if cache is not None else None
    r = _open(url, {"If-None-Match": etag} if etag else None)
    try:
        if r.status == 304 and etag:
            kept = cache.body(url)
            if kept is not None:
                return kept
            raise NetError(f"{url}: GitHub said nothing changed, but the copy from before is gone")
        if r.status == 404 and accept_missing:
            return None
        if r.status != 200:
            raise _refusal(url, r)
        length = r.getheader("Content-Length")
        if length and length.isdigit() and int(length) > limit:
            raise NetError(f"{url} is bigger than it may be")
        data = b""
        while True:
            try:
                chunk = r.read(65536)
            except (OSError, http.client.HTTPException) as e:
                raise NetError(f"the connection broke: {e}", offline=True) from None
            if not chunk:
                break
            data += chunk
            if len(data) > limit:
                raise NetError(f"{url} is bigger than it may be")
        if cache is not None:
            cache.put(url, r.getheader("ETag"), data)
        return data
    finally:
        r.close()
        r._dadsfam_conn.close()


def get_json(url, limit=4 << 20, cache=None, accept_missing=False):
    """The answer read as JSON; None for a missing page when accept_missing."""
    data = get(url, limit, accept_missing=accept_missing, cache=cache)
    if data is None:
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise NetError(f"{url} didn't answer with JSON") from None


def feed_tags(url, cache=None, accept_missing=False):
    """The tags in GitHub's feed of a project's releases (github.com/OWNER/REPO/releases.atom), newest first. The feed
    is a page of github.com, not of the API, so reading it costs nothing from the API's hourly allowance: the updater
    reads it to see whether anything new is out, and only then asks the API. None when the project or its feed doesn't
    exist and accept_missing."""
    data = get(url, 1 << 20, accept_missing=accept_missing, cache=cache)
    if data is None:
        return None
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise NetError(f"GitHub's feed {url} can't be read") from None
    ns = {"a": "http://www.w3.org/2005/Atom"}
    tags = []
    for entry in root.findall("a:entry", ns):
        tag = None
        for link in entry.findall("a:link", ns):
            href = link.get("href") or ""
            if "/releases/tag/" in href:
                tag = urllib.parse.unquote(href.rsplit("/releases/tag/", 1)[1])
                break
        tag = tag or (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
        if tag:
            tags.append(tag)
    return tags


def download(url, dest, size, sha256, progress=None, should_stop=None):
    """A file of exactly size bytes with this SHA-256, into dest. A part that is there from an earlier try is kept and
    the rest asked for, as long as it was for the same file. The file is only renamed to dest after the checksum is
    right; a wrong one is deleted. Returns dest."""
    part, note = dest + ".part", dest + ".part.json"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest):
        if os.path.getsize(dest) == size and sha256_file(dest) == sha256:
            return dest
        os.unlink(dest)
    want = {"url": url, "size": size, "sha256": sha256}
    if util.read_json(note) != want:
        for p in (part, note):
            if os.path.exists(p):
                os.unlink(p)
        util.write_json(note, want, 0o600)
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have > size:
        os.unlink(part)
        have = 0
    if have < size:
        headers = {"Range": f"bytes={have}-"} if have else {}
        r = _open(url, headers)
        try:
            if r.status == 206 and have:
                got_range = r.getheader("Content-Range") or ""
                if not got_range.startswith(f"bytes {have}-") or not got_range.endswith(f"/{size}"):
                    raise NetError("the server sent another part than the one asked for")
                mode = "ab"
            elif r.status == 200:
                have, mode = 0, "wb"
            elif r.status == 416 and have:
                os.unlink(part)
                raise NetError("the download has to start again", offline=True)
            else:
                raise _refusal(url, r)
            length = r.getheader("Content-Length")
            if length and length.isdigit() and have + int(length) != size:
                raise NetError("the file on the server isn't the size that GitHub gives for it")
            with open(part, mode) as f:
                while True:
                    if should_stop and should_stop():
                        raise NetError("stopped", offline=True)
                    try:
                        chunk = r.read(1 << 20)
                    except (OSError, http.client.HTTPException) as e:
                        raise NetError(f"the connection broke: {e}", offline=True) from None
                    if not chunk:
                        break
                    have += len(chunk)
                    if have > size:
                        break
                    f.write(chunk)
                    if progress:
                        progress(have, size)
        finally:
            r.close()
            r._dadsfam_conn.close()
    have = os.path.getsize(part)
    if have < size:
        raise NetError("the download stopped before the end; it goes on from there next time", offline=True)
    digest = sha256_file(part)
    if have != size or digest != sha256:
        os.unlink(part)
        os.unlink(note)
        raise BadFile(f"the downloaded file doesn't match its checksum (got {digest[:16]}…, expected {sha256[:16]}…); "
                      "it was deleted")
    util.replace(part, dest)
    os.unlink(note)
    return dest


class BadFile(Exception):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def is_offline_error(e):
    return isinstance(e, NetError) and e.offline or isinstance(e, (socket.timeout, ConnectionError))
