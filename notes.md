# Notes for whoever works on DadsFam Meerkat next

How the less obvious parts work, why they are the way they are, and what is known not to be perfect.

## The six kinds in the Shield

Every block is put into one of six kinds, using only lists whose authors themselves tell the kinds apart. Firefox's
own kinds come from the Disconnect list, which is CC BY-NC-SA (non-commercial). That doesn't go with the other
licences, so Meerkat doesn't use it.

| Kind | Where the names come from |
|---|---|
| Scam sites | uBlock filters – Badware risks, and the Online Malicious URL Blocklist (URLhaus) |
| Cryptominers | EasyPrivacy's own cryptomining section (`easyprivacy_trackingservers_mining.txt`) |
| Fingerprinters | EasyPrivacy rules under its authors' "Fingerprinting" notes, and rules whose own pattern says "fingerprint" |
| Social trackers | `layer/kinds/social.txt`, written by DadsFam: which names belong to which social network |
| Trackers | the rest of EasyPrivacy |
| Adverts | EasyList |

- The kinds are tried in this order: scam, then cryptominer and fingerprinter (by name, then by pattern), then social,
  then the tracker and advert tables. Anything else is "other", for example cookie notices; it is counted but shown
  apart.
- A block only counts as **social** when the page is on a different network. Facebook's own scripts on facebook.com
  are Facebook's own site, not a social tracker.
- Cryptominers and fingerprinters are matched by host name, or by a pattern for rules that only cover part of an
  address (46 patterns). A whole site is never called a fingerprinter because one file on it is one.
- These two kinds are **counted low, never high**. EasyPrivacy marks only some of its rules this way. Something it
  doesn't mark stays a "tracker".
- DNS blocks (AdsOff Shield DNS) only count when one of the lists names the host. A name the DNS refuses for another
  reason isn't counted.
- `tools/kinds.py` makes the table at build time from the lists inside the uBlock Origin package that is shipped, so
  the table and the blocking always come from the same lists.
- **Scam means a scam list.** A whole site is only a scam site when a scam or malware list blocks the whole site. A
  rule for some addresses of a big shared site (a malware file on github.com, a scam channel on youtube.com) is kept as
  a pattern for those addresses only, and `NEVER_SCAM` lists the shared sites the build refuses to call scam sites at
  all. So a tracker blocked on YouTube counts as a tracker, not a scam (the first 1.0.0 build counted it as a scam).
  Rules are read as uBlock Origin reads them: the options start at the last "$". The rule
  `||blob.core.windows.net/$web/*index.html$doc` (Azure's folder for websites is called `$web`) was read as a rule for
  every address on blob.core.windows.net, which made every block there a scam; it is now a pattern for those index pages.
  `tools/kinds.py` refuses to make a table that calls one of those shared sites a scam site, by its name or by a pattern
  that matches any address on it, and `tests/quick.py` (scam_only_from_scam_lists) runs kinds.js on YouTube, GitHub
  and hosting addresses.
- **Peter Lowe's list isn't used**, here or in uBlock Origin: it is under the McRae General Public License, which
  forbids any use that could make anybody money. The first 1.0.0 build took about 2,000 advert names from it and
  called the table GPLv3; that was taken out before any release (`NOTICE.txt`).

## uBlock Origin and DadsFam's settings for it

- uBlock Origin reads its policy (lists, filters, trusted sites) from `chrome.storage.managed`, through a copy it keeps
  (`cachedManagedStorage`).
- The engine fills managed storage a few seconds after uBlock Origin has started. So at a first start the copy is
  saved empty, and it stayed empty at every later start. Measured: the lists stayed uBlock's defaults.
- Worse, at every start uBlock Origin writes that copy again, from the browser, before the engine has the policy
  ready, so the copy is emptied every time.
- The fix is in `layer/ublock/dadsfam-bridge.js`. Once uBlock Origin is ready, the bridge waits for managed storage and
  puts the copy right again, for the next start.
- Only when the policy is new to uBlock Origin (the very first start, or a DadsFam update that changed it) does the
  bridge restart uBlock Origin's background page, once, so that uBlock's own start applies it. It never restarts more
  than once a minute. What was applied is kept in uBlock's own settings.
- Measured over three starts of one profile (uBlock Origin 1.78.0, 22 December 2026): one restart, 3.8 s into the
  first start. At the second and third starts there is no restart, and uBlock Origin's page is up 0.3–0.5 s after the
  browser starts, with all 13 lists.
- After the fix, uBlock Origin has DadsFam's lists on from the first start.
- **No site is let through.** The first 1.0.0 build also told uBlock Origin to trust claude.ai, anthropic.com and
  claude.com (`trustedSiteDirectives`), and the layer test checked that they were trusted. That came from the first
  brief for this project ("claude.ai, anthropic.com and claude.com stay unfiltered"), which was later reversed: a
  browser for families has no business exempting any company's sites from its Shield. It was taken out before any
  release; the layer test now uses its own local test page.

## Why uBlock Origin's restart is changed

- Stock uBlock Origin calls `runtime.reload()` after its first start.
- For an extension loaded from a folder (`--load-extension`), the engine then reloads it as an "unpacked" extension
  and switches it off: "Turn on developer mode to use this extension". It records disable reason `1 << 24` and
  location 4.
- `restart()` therefore reloads uBlock Origin's background page instead. This change is in `app/dadsfam_meerkat/ublock.py`.
- The same thing is why stock ungoogled-chromium with stock uBlock Origin shows uBlock Origin switched off until
  developer mode is on. The stock comparison pictures were taken with developer mode on.

## Links from other programs

- **They are asked for once, after uBlock Origin is ready.** The starters (`linux/dadsfam-meerkat`,
  `windows/launcher.c`) send every http and https address they are given to Meerkat's hold page,
  `chrome-extension://MEERKAT/hold.html#ADDRESS`. That page asks uBlock Origin (through the bridge's `hello`) whether
  it is ready to filter with DadsFam's settings, every 150 ms, and then replaces itself with the address (at most 20 s
  later, whatever happens). On a new profile "ready" comes after the one restart in which uBlock Origin takes DadsFam's
  settings, so a link isn't opened just before that restart. So the page loads once, filtered, and isn't in the tab's history twice. Before this, the page loaded
  unfiltered at once and the bridge loaded it again when uBlock Origin was ready: a link that works only once (a
  sign-in or confirmation link) was used up by the first load. Private windows (`--incognito`) open addresses as
  they are; files are opened as they are.
- **Windows passes a clicked link or file "as it is".** The installer registers `"DadsFam Meerkat.exe"
  --single-argument %1`, as Chrome does: Windows puts the address or path in unquoted, and Chromium takes everything
  from one character after `--single-argument` as the one address (`base/command_line.cc`, ParseAsSingleArgument),
  spaces, `&` and quotes included. The starter must hand that on untouched: it finds the switch in its own raw command
  line (`GetCommandLineW()`) and appends it, and what follows, last. 1.0.0's first build quoted every piece again, so
  a path with spaces became several addresses, and `&` in a link was cut.
- `tests/startup-run.sh` (Linux) and `tests/wine/run.py` (Windows, through the registered command itself) check that
  a link with `&` and `%20` arrives unchanged and is asked for exactly once, and that a file whose path has spaces
  opens.

## Pages that open together with the browser

- Chromium starts the tabs brought back from the last session before any extension's code runs. uBlock Origin is
  ready about 1.5 s later.
- Measured: a page opened with the browser sent all 17 of its test adverts and trackers before uBlock Origin was
  running.
- So once uBlock Origin is ready, the bridge loads such pages again, once. It reloads every web page that was open
  before uBlock Origin started, plus the ones uBlock Origin itself saw unfiltered (its "!"). uBlock Origin 1.77 kept
  those in `vAPI.net.unprocessedTabs`; 1.78 made that list private and marks the page instead
  (`pageStore.hasUnprocessedRequest`). The bridge reads both.
- After the reload the same page shows 17 of 17 blocked, and nothing more reached the test server.
- The first load can't be filtered. AdsOff Shield DNS still stops known names at that moment when it is already
  answering.
- After the bridge's own restart (the first start only), the pages were filtered before it, so they aren't reloaded.
  That restart is marked in the background page's session storage, which lives through a reload of the page but not
  through a new start of the browser.
- `tests/startup-run.sh` checks this.

## Pages that load while uBlock Origin reloads its lists

- uBlock Origin reloads all its lists after an update: about 25 s after its first start (its own copies of the lists
  are old by then), and later whenever a list changes. It empties its filters first, then puts the lists back one by
  one.
- On Firefox it holds requests back meanwhile. Chromium has no way to, so stock uBlock Origin lets them through.
- Measured: the reload takes about 0.8 s with uBlock Origin 1.77.4, 0.3–0.4 s with 1.78.0. A page opened in that
  moment showed 0 of 17 blocked, and stayed that way.
  The Shield test caught it once: at a first start, its page loaded at the same moment as uBlock's first reload and
  showed 2 of 17.
- So the bridge watches for the reload. When the lists are back, it loads such pages again: the ones still loading
  when the reload began, and the ones opened during it. After that, the same page showed 17 of 17.
- Pages that had finished loading aren't loaded again. Measured: a page loaded before the reload was left alone, with
  no new request to the test server.
- A page sent by a form (anything but GET) isn't loaded again either, because that would send the form again.
- `tests/listreload-run.sh` checks both cases.

## The layer test (every new engine, every new uBlock Origin)

`app/dadsfam_meerkat/layercheck.py` starts the engine without a window, with a throwaway profile, DadsFam's extensions
and the installed policies. It talks to the engine over two pipes it hands to it (`--remote-debugging-pipe`; on
Windows the pipe handles are named with `--remote-debugging-io-pipes`), never over a network port, so no other account
or program on the computer can reach that engine; on Linux it also runs in a network namespace of its own when the
system allows one. The engine closes itself when the pipes close, so it ends with the updater, and the test waits for
it to close before anything is cleaned up (a killed engine used to leave a crash report in ~/.config/chromium).

It checks:
1. All extensions are on (the look is a theme, so it is checked with `chrome.management`), and Meerkat's
   background and uBlock Origin's background page are running.
2. uBlock Origin answers the bridge and has DadsFam's lists on.
3. A test page, answered by the test itself, asks for three advert addresses. At least one must fail with
   `ERR_BLOCKED_BY_CLIENT`.
4. Every DadsFam policy is on the engine's policy page. The essential ones (Shield DNS and the closed policy test page)
   must have no error.
5. `chrome://policy/test` lands on the normal policy page.
6. The engine's main pages open with DadsFam's look (`check_pages`).
7. DadsFam's top bar works, where it was put in (`check_top`): drawn with all its parts, the Shield's button with its
   words, the address of the tab, typing, back, and DadsFam's menu on its button.

6 and 7 are about looks: an engine that fails only there is tried again at the next level (see "The look, in levels").

Nothing leaves the computer: every name is made to fail to resolve. An engine that fails is "held back": the old one
stays, and people see the reason in plain words.

Measured on engine 159.0.8154.112-1: **pass in 18.9 s**. Engines that must be refused, and are:
- uBlock Origin not loaded (as an engine that refuses Manifest V2): "uBlock Origin isn't loaded by this engine".
- Extensions from folders refused (as an engine that drops `--load-extension`): "DadsFam Meerkat's own extension
  (start page, rail and Shield) isn't loaded by this engine".
- An engine that doesn't read DadsFam's policy place: "Shield's settings for uBlock Origin weren't applied on this
  engine (lists missing: …)".

ungoogled-chromium has no switch that turns Manifest V2 off. The first two cases are therefore made with engine
switches that leave out uBlock Origin, or all the extensions. People would see the same thing from an engine that
dropped Manifest V2 or `--load-extension`.

## What people see when an engine is held back

- **Start page, rail and Safety settings:** the updater's full sentence. For an engine on which the Shield doesn't
  work (no Manifest V2, no `--load-extension`, or DadsFam's policies not applied): "The newest engine (…) doesn't work
  with DadsFam's Shield yet, so DadsFam Meerkat keeps the one you have. It is tried again later." For any other failed
  start test: "… didn't pass DadsFam's start test, …". For a version on the stop list: "DadsFam has held back the
  newest engine (…) while it is checked, …".
- **Shield panel:** "A newer engine didn't pass DadsFam's checks, so you keep this one. It is still safe to use." The
  panel still says "You're protected", because the engine in use is fine.
- **More than 14 days behind:** the start page, rail and Safety settings say "DadsFam Meerkat's engine is N days
  behind the newest one" and give the reason. The panel says "Shield needs a look", and Safety settings shows a red
  "N days behind".

## The "page stopped" notice

- It is uBlock Origin's own page with DadsFam's HTML and CSS, plus `js/dadsfam-blocked.js`, which only picks the
  look. uBlock Origin's `document-blocked.js` still does everything else: the address, the rule, the list, going
  back, and opening the page anyway.
- **Red** (as DadsFam Browser's warning page) when the rule comes from a scam or malware list: uBlock's badware list,
  or uBlock's "malware" group (URLhaus, the phishing list).
- **DadsFam navy** with calmer words when the address is on an advert or tracking list. A link in an advert email is
  not a scam, and a red page for it would teach people to click through red pages.
- When uBlock Origin can't say which list stopped the page, the notice is red. Just after the browser starts (a stopped
  page brought back from the last session), uBlock Origin may not know its lists yet, so the page asks it again for up
  to 3 seconds before it settles on red.

## uBlock Origin switched off or removed

- Switched off on chrome://extensions: it stays off for the rest of that session. The toolbar button turns amber with
  "!". The panel's top says "Shield is only partly on": adverts and trackers get through, and uBlock Origin is back
  when DadsFam Meerkat opens again. The "Shield on this site" switch is greyed out, and Safety settings says
  "Switched off: it's back on the next time DadsFam Meerkat opens".
- At the next start, Meerkat's background switches it on again (the `management` permission). This happens at the
  first wake of the background in a browser session, marked in session storage, because `runtime.onStartup` didn't
  fire for extensions the starter loads.
- Removed: the panel says "Removed". The starter's `--load-extension` brings it back at the next start, with uBlock
  Origin's first-start settings.
- An extension the engine itself switched off (for example for new permissions) is left alone.

## Private windows on Windows

- A new profile starts with DadsFam Meerkat and uBlock Origin allowed in private windows (`first-preferences.json`).
- On Windows the engine signs such settings for the computer they were made on. It resets an unsigned one, so in a
  new profile on Windows both are left out of private windows. AdsOff Shield DNS still blocks there.
- DadsFam doesn't forge that signature: that is what browser hijackers do. Turning private windows off would take a
  feature away.
- Instead, Safety settings has a "Shield in private windows" row. It shows On when both are allowed. When one isn't,
  it says which, and how to switch on "Allow in private windows" under Extensions, with a button that opens the
  Extensions page.
- On Linux the setting is kept, and the row shows On.
- **Nothing from a private window is written down.** Meerkat's background knows which tabs are private (from the
  browser's own tab records) and counts their blocks only in the tab's list in memory: not in the day's numbers, the
  names, or the report. uBlock Origin runs a separate copy in private windows ("split"), and its "off for this site"
  there is kept in memory only (the bridge doesn't save it), so it ends when the last private window closes, and it
  really stops blocking there. `tests/private-run.sh` checks all of this.
- `tests/wine/run.py` reads the row under Wine, where Windows' reset happens just as on Windows: it must show Off with
  the way to switch it on (or On, should Windows ever keep the setting).

## Getting files from GitHub

Everything the updater fetches comes from GitHub: ungoogled-chromium's releases and its list of builds, uBlock Origin's
releases, DadsFam's stop list and DadsFam Meerkat's own releases.

**Redirects.** GitHub answers every download, `github.com/OWNER/REPO/releases/download/TAG/FILE` (and the API's
asset address with `Accept: application/octet-stream`), with a 302 to `release-assets.githubusercontent.com` (before
that `objects.githubusercontent.com`), with a signed query string. `net.py` follows at most five steps. On every step
it checks HTTPS, port 443, no user name in the address, and a host on its short list of GitHub's names. A redirect
without a `Location` is an error. The status, the size and the file are read from the last answer only. Range requests
(downloads that go on where they stopped) go to the last address too, and its `Content-Range` must give the size
GitHub's record gives.

The stand-in GitHub the tests use (`tests/updater/standin.py`) answers like GitHub: every download, the engine, uBlock
Origin and DadsFam's own, is a 302 to a second address on `release-assets.githubusercontent.com` that serves the file,
and its API can answer 403 and 429 the way api.github.com does when the limit is reached.

**GitHub's limit.** The API answers 60 questions an hour from one internet address without an account. Every computer
in the house shares that, and so do other programs. A question answered "304 Not Modified" still counts (measured on
22 December 2026: 45 left became 44). So the updater:

- looks about once a day (`CHECK_EVERY`, 20 hours, so a browser opened every morning still looks every morning). The
  watcher wakes every hour, but only to ask whether a look is due. Starting the browser again costs nothing;
- reads GitHub's Atom feeds first (`github.com/OWNER/REPO/releases.atom`, `…/tags.atom`). They are pages of
  github.com, not of the API, so they don't count against the 60. The API is only asked when a feed shows something
  newer than what is installed (or when there is no engine yet, or DadsFam's stop list names the one in use). On a
  normal day a look costs no API questions; a day with a new engine or uBlock Origin costs one or two. A first start
  costs one;
- keeps GitHub's answers with their ETags (`github-cache.json`) and asks "has it changed?". That saves downloading
  them again, though not the question;
- when GitHub answers 429, or 403 with its signs of the limit (no questions left, a `Retry-After`, or "rate limit" in
  its message), reads `Retry-After`, or `X-RateLimit-Reset` when `X-RateLimit-Remaining` is 0 (an hour when it gives
  neither, never less than a minute or more than a day), asks nothing more, and doesn't ask again before then, even
  when a look is forced. The look it put off comes soon after that time (the watcher wakes every hour), not a day
  later. Safety settings shows "Looks again later" with the time. A first start that meets the limit says: "GitHub,
  where the engine comes from, asked DadsFam Meerkat to wait a little. Please try again after 14:05." Any other 403
  (such as GitHub's file host refusing an address whose signature has run out) is an ordinary error, not a wait.

**DadsFam's own repository not there yet.** Until github.com/DadsFam/dadsfam-meerkat is public, GitHub answers 404
for its feed, its API and its stop list. A 404 for the feed or the API means "no DadsFam updates yet", said nowhere,
because nothing is wrong. A 404 for the stop list means the signed copy is used: the one saved at the last good fetch
from GitHub, or the one in the package (`stoplist.json` and `stoplist.json.sig`, beside `release-key.pem`), whichever
has the higher number. It must pass the same checks as one from GitHub (DadsFam's signature, a number at least the
highest seen). Any other failure (no internet, a bad certificate, a list that doesn't check out) still refuses, as
before: no new engine and no new uBlock Origin in that look. The kept copy (or, if no signed copy can be read at all,
what the last stop list named, noted in state.json) is still used for what it stops: the uBlock Origin in use, the next
folder made after a DadsFam update, and a DadsFam update already downloaded. It never lets anything new in.

**Checked against the real GitHub** (22 December 2026, `tests/real-github.py`, 4 API questions):

- The feeds of releases (engine for Linux and Windows, uBlock Origin, ungoogled-chromium's tags) answered 200 and cost
  no API questions. DadsFam Meerkat's own feed answered 404: no DadsFam updates yet.
- DadsFam's stop list answered 404, so the signed copy (number 1) was used.
- The engine the updater picks for Linux: 159.0.8154.112-1, out for 87 hours, the same file name and SHA-256 in
  GitHub's record and in ungoogled-chromium-binaries. Downloaded through GitHub's real 302 (github.com, then
  release-assets.githubusercontent.com with a signed query string): 167,768,944 bytes, SHA-256
  d80a20197637712e6d93d28803e7dc24fff72e567571284d6c6c5a5f3bceff1c, the same as both records, at 14.5 MB/s.
- For Windows: 159.0.8154.112-1.1, both records agree. Its first KB through the real 302 with a Range: 206, a zip, and
  the total size GitHub's record gives.
- uBlock Origin's newest release, 1.78.0: downloaded through the 302, signed by uBlock Origin's own key, and DadsFam's
  changes went in cleanly.
- DadsFam Meerkat's newest release from the API: 404, read as "no updates yet".

**Through AdsOff Shield DNS** (`curl --doh-url https://dns.dadsfam.co.za/dns-query/shield`): api.github.com,
github.com, raw.githubusercontent.com, release-assets.githubusercontent.com, objects.githubusercontent.com and
codeload.github.com all resolve to GitHub's own addresses and answer, and an engine download follows its 302 to the
file host and gets its 206. So do the hosts uBlock Origin updates its lists from (ublockorigin.github.io,
ublockorigin.pages.dev, cdn.jsdelivr.net, curbengh.github.io, malware-filter.gitlab.io, publicsuffix.org).

**What a new profile contacts on its own** (`tests/cold-start.sh`, 120 s, uBlock Origin 1.78.0, 22 December 2026):
dns.dadsfam.co.za (AdsOff Shield DNS) and the hosts uBlock Origin updates its lists from: ublockorigin.github.io,
ublockorigin.pages.dev, cdn.jsdelivr.net, curbengh.github.io (the URLhaus list, which uBlock Origin 1.78 fetches there
instead of malware-filter.gitlab.io) and publicsuffix.org. No Google name, in the network record or in the browser's
own log. pgl.yoyo.org isn't contacted any more: the first 1.0.0 build took Peter Lowe's list out of uBlock Origin's own
list of lists, but uBlock Origin fetches that list of lists from the web within a minute and switches on every list
there that is on by default and new to it, so it fetched Peter Lowe's list after all (measured: 90 s, pgl.yoyo.org
contacted). `js/assets.js` now drops it from every list of lists uBlock Origin reads (`ublock.drop_unshareable`).

## Windows home PCs

Chromium marks some policies "sensitive" and ignores them on a Windows PC that isn't joined to a company domain, MDM or
Entra (Chromium 159: `policy_loader_win.cc` filters them whenever the machine isn't "trusted",
`management_service.cc`; `policy_loader_common.cc` marks each one blocked). Almost every home PC is such a PC. 1.0.0's
first build set five of them on Windows, and they would have done this:

| Policy | What it would have done | Now |
|---|---|---|
| DefaultSearchProviderEnabled (with Name, Keyword, SearchURL, SuggestURL) | made DuckDuckGo the address bar's search | the engine's first run sets DuckDuckGo from `initial_preferences`; the start page searches DuckDuckGo directly |
| RestoreOnStartup (1) | "continue where you left off" | the first run sets `session.restore_on_startup` 1 |
| HomepageIsNewTabPage | the Home button opens the start page | the first run sets it (and it is Chromium's default) |
| MetricsReportingEnabled (false) | usage reports off | nothing needed: builds that aren't Google Chrome have no usage reporting at all |
| NTPFooterManagementNoticeEnabled (false) | no "managed" note under the new tab page | the note stays there on Windows, in DadsFam's words ("Safety settings set by DadsFam") |

Without the first, searches from the address bar went to ungoogled-chromium's "No Search" (`http://WORD/`), which fails.

**How it is done now.** `winpolicy.py` leaves every sensitive policy out on Windows (`HOME_PC_REFUSED`, taken from the
`sensitive: true` entries of Chromium 159's policy list, plus any DefaultSearchProvider*). The settings they made come
from the engine's own first run: the starter writes `initial_preferences` beside the engine (`layer.py`), and on
Windows it lets a new profile have its first run (no `--no-first-run` until `Default\Preferences` exists). Chromium
copies those settings into the profile itself and signs them for that computer, so a home PC's checks keep them, where
a Preferences file written beforehand by DadsFam would have been reset (Windows resets unsigned "tracked" settings,
such as the search engine). Meerkat closes the page ungoogled-chromium's first run opens (`chrome://ungoogled-first-run`)
and shows its own start page. On Linux there is no such filter; the policies stay as they were.

**Why the Wine tests missed it.** Wine answers "yes" when a program asks whether the PC is in a domain (shcore
`IsOS(OS_DOMAINMEMBER)` returns TRUE, `dlls/shcore/main.c`), and Chromium reads that (`base/win/win_util.cc`). So under
Wine the engine never filters policies and never resets unsigned settings, and every policy looked applied. The Wine
test now checks what a home PC would do instead: that no policy a home PC ignores is set at all, and that the new
profile's search engine and start-up setting were written and signed by the engine itself (a MAC beside each). What
still needs a real Windows 11 PC outside a domain: that the signed settings survive there as they should.

## The release key

DadsFam Meerkat's release key is Ed25519, key ID **f20f9a54aaf7d2b7** (the first 16 hex digits of the SHA-256 of its 32
public bytes), public half in `packaging/release-key.pem`. It signs SHA256SUMS of each release, DadsFam's updates and
the stop list. The private half is kept on DadsFam's own computer, outside every project folder and never in a
container; signing happens only there. The key used while 1.0.0 was first built (72f37c2f54782422) was retired before
anything was published, and nothing trusts it.

## Older AMD graphics cards on Wayland

`app/dadsfam_meerkat/graphics.py` says why. The starter runs it only on Wayland with an AMD card, and sets
`AMD_DEBUG=notiling` when the desktop offers one of the layouts that the engine trips over. Take it out once the engine
has Chromium's CL 8847181 ("Support DRM format modifiers" with bit 31): start the engine without it on such a card, and
look for crash dumps (`coredumpctl list chrome`). `tests/start-time.py` measures the start.

## Bringing things over from another browser

`bringover.py` (the helper and the job) and `olddata.py` and `edgedata.py` (read the old profile) say how it works. To know when changing it:

- The page may only talk to the helper through Chromium's native messaging. On Linux the starter puts the helper's
  record into the profile (`NativeMessagingHosts/`), on Windows the installer puts it under
  `HKCU\Software\Chromium\NativeMessagingHosts`. Only Meerkat's own extension ID is allowed in it.
- Passwords go in through the engine's own password page (`chrome.passwordsPrivate.addPassword`), started out of sight
  with no network, so the engine locks them with the keyring's or Windows account's key. A later engine may change that
  page: the job then says that the engine didn't take them, and nothing is lost.
- History goes into the engine's database directly, in one step, and only if its tables are as expected.
- Firefox changed the way a profile's key is made with a primary password (SHA-384 and 48 bytes of salt since NSS
  3.13x); both ways are read.
- Microsoft Edge 159 on Linux uses Chromium's own keyring entry (`application: chromium`, seen with the real Edge in
  `tests/bringover/edge_side.py`), so its "v11" passwords open with it. "v12" (the desktop's secret portal, for
  Flatpaks) was tested with the real Edge and a stand-in portal; Edge 159 doesn't write it unless a switch asks for it. On Windows Edge's
  passwords are bound to Edge; nothing here tries to get around that.
- `chrome://settings/importData` leads to Meerkat's page (background.js), whose "Other ways to import" opens the
  engine's own for Firefox and files.
- The start page offers it once. "Not now" and the cross are remembered; Safety settings keeps the button.

## The look, in levels

An engine is never held back for its looks. `layer.LEVELS` are tried in this order, each with the whole start test, and the
first that passes is kept (`meerkat-engine.json`, "level"):

| Level | Top bar and main menu | The engine's pages, menus' colours | Words and pictures |
|---|---|---|---|
| `full` | DadsFam's | DadsFam's | DadsFam's |
| `bar` | the engine's own, as in 1.1 | DadsFam's | DadsFam's |
| `words` | the engine's own | the engine's own | DadsFam's |
| `plain` | the engine's own | the engine's own | the engine's own |

`pages.py` says how the styles get into `resources.pak`. Nothing is found by number or short name, because those change
with every engine; what isn't found is written to the log ("not found in this engine: ..."), so look there after an
engine update. `layercheck.check_pages` opens the main pages in every start test.

`colours.py` changes the colours of the engine's menus and small windows. They are a table in the program itself (chrome,
chrome.dll), found by their values and only when all are there exactly once; otherwise they stay as they are, which is no
failure.

## The top bar and the main menu

Chromium can draw its toolbar as a page (`chrome://webui-toolbar.top-chrome`), with the features `InitialWebUI` and
`WebUIToolbar`. Google hasn't switched it on yet; DadsFam does (engines 158 and later have all its parts). That makes it
possible without compiling anything:

- `top.py` puts `layer/pages/top.css` into the parts of that page, found by their own names (`top.NEEDED`), and
  `layer/pages/top.js` at the end of its script. One part missing: no bar, level "bar".
- The menu is an extension, `layer/extensions/menu/`. top.js sends a click on the menu button to it. It has no rights on
  websites. Its own button is laid unseen over the menu button, because the engine hangs an extension's window on its
  button. The policies pin it. In private windows it isn't let in, and the engine's own menu opens there.
- The folder `extensions/menu` in an engine is the sign for the starters: only when it is there do they switch the two
  features on and load the menu. So the engine's own bar comes back by just leaving that folder out.
- The Shield's number: the engine paints an extension's number into the button's small picture, which covered the shield
  on this bar. So with DadsFam's menu there, `background.js` paints none, and top.js makes the number from the words of
  the button's title. Change those words in both (`tests/quick.py` checks that they fit).
- `--classic-top` (all starters) leaves the bar and the menu out for one start.
- **The emergency switch:** `"top"` in `updates/stoplist.json` is a list like `"engine"`: a release tag, an engine number,
  a whole version such as "160", or "all". Such engines get their own bar back at the next look for updates, without being
  held back. `python3 -I tools/sign_stoplist.py KEY --top all`, then push both files; `--allow all` takes it back. Meerkats
  before 1.2.0 ignore it.
- After an engine update, read the updater's log for "not found in this engine", and run `tests/top-run.sh`.
- Faults of the engine's new bar that top.js mends: the address not staying selected when a page comes in just after
  Ctrl+L, and F6 not selecting it (engine 159). Take them out when Chromium has mended them.

What can't be had this way: the shape of the tabs, the toolbar's height, and round corners on the menu and the Shield's
panel (the engine makes the windows of extensions square in compiled code, `ExtensionPopup`).

## Metered connections (planned)

An engine is 160–200 MB, and ungoogled-chromium brings out three to five a month. DadsFam Meerkat doesn't yet notice a
metered connection. The plan: no engine download in the background on a metered connection (GIO's network monitor on
Linux, `INetworkCostManager` on Windows), unless the engine in use is on the stop list or 7 days or more behind; the
first start always downloads.

## When Manifest V2 or --load-extension goes

uBlock Origin (the full version) is a Manifest V2 extension, and the starter loads DadsFam's extensions with
`--load-extension`. Both are kept in ungoogled-chromium for now, but Chromium is removing them. The layer test already
refuses an engine without them ("held back", the old engine stays), and the 14- and 21-day warnings follow. The plan for
that day, in order of preference:

1. Keep the last engine that has them while ungoogled-chromium or its patches bring them back, with the warnings above
   telling people the engine is behind (no engine without the Shield is ever used).
2. Move to uBlock Origin Lite (Manifest V3) with DadsFam's lists, and say plainly in the release notes what it can't
   do (no element picker, no per-site dynamic rules in the same way).
3. Load the extensions through the profile instead of `--load-extension` (policy-installed extensions from a local
   update manifest), if ungoogled-chromium keeps that working.

## Releases

Each release is published as a GitHub pre-release first, and only marked as the latest release after it has been
tried on real Fedora, Arch and Windows 11 computers. The updater reads only the latest (non-pre-release) release, so
people get it only then.

## Published

github.com/DadsFam/dadsfam-meerkat is public since 26 December 2026; 1.1.1 is its first release. For each release:

- `updates/stoplist.json` and `updates/stoplist.json.sig` on the `main` branch are what every DadsFam Meerkat reads: a
  new stop list reaches people as soon as it is pushed there.
- The release is tagged `vX.Y.Z`, on the commit its source package was made from, and carries the six release files.
- Afterwards, `python3 -I tests/real-github.py NEW_FOLDER --no-download` shows what the updater sees on GitHub, and the
  version before it, freshly installed, should offer the new one and install it.
- 1.1.1 went to everybody straight away, before it ran on a real Windows PC; its release page says so.

## Known limits

- The tabs, right-click menus and dialogs keep Chromium's shapes; only their colours, words and pictures are DadsFam's.
  The main menu and the Shield's panel have square corners. Changing that would mean compiling Chromium, which this
  project doesn't do.
- The top bar is a part of Chromium that isn't finished. It may change with any engine; then that engine has its own bar
  until DadsFam's fits again (see "The look, in levels").
- The number on the button of an extension that people add themselves sits closer to its picture than in Chromium's old
  bar, because the engine draws it that way in the new one.
- ungoogled-chromium doesn't sign its builds, so there is no signature to check. Each build is checked against two
  separate records: GitHub's checksum and ungoogled-chromium's list of builds. An attacker who controlled both, or
  ungoogled-chromium's own build machines, could still get a bad engine through. The 24-hour wait and DadsFam's
  signed stop list limit how long that could last.
- The Shield counts what uBlock Origin and AdsOff Shield DNS stop on pages. It can't see what an app outside the
  browser does.
- The very first load of a tab brought back from the last session isn't filtered by uBlock Origin. It is loaded
  again about a second and a half later (see "Pages that open together with the browser"). Links from other programs
  wait for uBlock Origin instead (see "Links from other programs").
- The first page of a new private window loads once before uBlock Origin's private copy is ready, and is loaded again
  filtered; a private window opened empty first filters every page.
- The same goes for a page that loads in the moment uBlock Origin reloads its lists: it is loaded again under a second
  later (see "Pages that load while uBlock Origin reloads its lists"). A page sent by a form is left as it is.
- On Windows, the Shield is off in private windows until the person switches "Allow in private windows" on (see
  "Private windows on Windows"). AdsOff Shield DNS still blocks there.
- On Windows, chrome.exe's own icon is still Chromium's: it is inside the engine's program file, which DadsFam doesn't
  change. The Start menu and desktop shortcuts carry DadsFam Meerkat's icon and the taskbar name Chromium gives the
  windows of this profile ("Chromium." and 26 letters from the person's account, cut to 31 characters, then
  ".UserData.Default"; `ShellUtil::BuildAppUserModelId`), so the taskbar should show the windows under DadsFam
  Meerkat's icon. Alt+Tab may still show Chromium's. Under Wine the starter works out the same name as the test does
  from Chromium's rules, but Wine doesn't save a shortcut's properties, so the shortcut itself and the taskbar need a
  real Windows computer.
- Nothing has run on a real Windows PC yet: Wine can't show a home PC's policy filter and setting checks, Smart App
  Control, Defender's file locks during the engine's first start, or a new PC's own list of root certificates (the
  updater brings GitHub's roots itself, `github-roots.crt`). Before the Windows installer is published, one run on a
  real Windows 11 PC that isn't in a domain, with Defender on and an account whose name isn't plain English letters.
- On Windows the engine asks once, over the first new tab, "Did you mean to change this page?", because an extension
  (Meerkat's start page) replaces its own. "Keep it" is the right answer. The question protects people from bad
  extensions and has the same words for all of them, so DadsFam neither hides nor rewords it.
- On a Windows PC, programs the person runs can change DadsFam's settings in the person's part of the registry (that
  is what lets DadsFam set them without an administrator). The watcher puts DadsFam's back at every start.
