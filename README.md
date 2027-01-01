# DadsFam Meerkat

DadsFam's browser on the Chromium engine. It uses ungoogled-chromium, which is Chromium with Google's online services
taken out, and adds DadsFam's look, plain words, start page, side rail and a Shield that shows what it stops, live.

**Free and open source.** DadsFam's parts are under the Mozilla Public License 2.0. The engine, uBlock Origin and
the block lists keep their own licences (see `NOTICE.txt`).

Version 1.2.0, for Fedora, Arch and Windows 10 and 11 (64-bit).

## Installing

| Computer | File | How |
|---|---|---|
| Fedora | `dadsfam-meerkat-1.2.0-1.x86_64.rpm` | `sudo dnf install ./dadsfam-meerkat-1.2.0-1.x86_64.rpm` |
| Arch | `dadsfam-meerkat-1.2.0-1-x86_64.pkg.tar.zst` | `sudo pacman -U dadsfam-meerkat-1.2.0-1-x86_64.pkg.tar.zst` |
| Windows 10 and 11 | `DadsFam-Meerkat-Setup-1.2.0.exe` | open it. It installs for you only, without asking for an administrator |

`SHA256SUMS` lists every file's checksum. `SHA256SUMS.sig` is DadsFam Meerkat's signature on that list.

**The first start takes a few minutes.** The browser engine isn't in these files. On the first start a
"Getting DadsFam Meerkat ready" window downloads it straight from ungoogled-chromium: about 160 MB on Linux, about
200 MB on Windows. The window shows the download as it goes. If the computer is offline, or something doesn't check
out, the window says so in plain words and offers to try again. DadsFam Meerkat never starts an engine that hasn't
passed its checks.

**Private windows on Windows.** Windows starts DadsFam Meerkat with its Shield switched off in private windows.
Safety settings shows how to switch it on: open Extensions, choose Details under uBlock Origin and under DadsFam
Meerkat, and switch on "Allow in private windows".

**"Did you mean to change this page?"** On Windows the engine asks this over the first new tab, because DadsFam
Meerkat's start page takes the place of its own. Choose "Keep it".

**Windows warns about new programs.** DadsFam Meerkat isn't signed with a paid certificate, so Windows' SmartScreen
shows "Windows protected your PC" the first time. Click "More info", then "Run anyway".

**Smart App Control.** Some Windows 11 PCs have Smart App Control switched on (Windows Security > App & browser
control). It only lets signed programs, or programs Microsoft already knows, run. Neither DadsFam Meerkat's installer
nor ungoogled-chromium's engine is signed, so on such a PC Windows blocks them without offering "Run anyway", and
DadsFam Meerkat can't be used there. Smart App Control can be switched off in Windows Security, but some versions of
Windows can't switch it back on afterwards without installing Windows again, so think about that first.

**Streaming services.** ungoogled-chromium has no Widevine, the part that plays protected video and music, so Netflix,
Showmax, Disney+ and Spotify's web player won't play in DadsFam Meerkat. YouTube and other unprotected video play.

**Data.** The engine is about 160 MB (Linux) or 200 MB (Windows), and ungoogled-chromium usually brings out three to
five new ones a month, so the updates come to about 0.7 GB a month on Linux and 1 GB on Windows. DadsFam Meerkat
doesn't yet hold them back on a metered connection (a phone's hotspot, for example).

## What it does

- **DadsFam's look**, in light and dark: the navy window frame with a soft violet light, blue-to-violet buttons, rounded
  cards. The engine's own pages have it too: settings, history, bookmarks, downloads, passwords, extensions, the side
  panel, print preview and the error pages.
- **DadsFam's top bar.** Rounded back, forward, reload and home buttons in one group, a round address bar that glows when
  you type in it, and a list under it in DadsFam's colours. The engine's own menus (right click, bookmark folders) and
  small windows ("Bookmark added", site details) are navy or light, with DadsFam's accent.
- **DadsFam's main menu.** Big buttons for a new tab, a new window and a private window; your bookmarks and history as
  lists; downloads, passwords, extensions, page size, printing, clearing browsing data, settings, the Shield report and
  closing. The arrow keys work in it. The engine's own menu, with everything else, is one right click on the same button
  (or Alt+F) away, and is the menu in private windows, where extensions such as DadsFam's menu aren't let in.
- **The engine's own bar for one start:** close DadsFam Meerkat and start it with `dadsfam-meerkat --classic-top` (on
  Windows, `"DadsFam Meerkat.exe" --classic-top`), should DadsFam's ever be in the way.
- **Your things from DadsFam Browser or Microsoft Edge.** If one of them is on the same computer, the start page offers to bring
  your bookmarks, history and saved passwords over; "Safety settings" has the same button. It shows what it found,
  you choose, Meerkat closes for a moment and opens again with your tabs, and then says what came over.
  - The other browser's own data is only read, never changed.
  - On Windows, Edge lets no other program read its passwords. Meerkat leaves that protection alone, and shows how to
    take them out with Edge's own export. Favourites and history come over by themselves.
  - On Linux, Edge's passwords need its key in your open keyring (GNOME and others with the Secret Service).
  - Passwords go straight into the engine's own password store. No file with readable passwords is made.
  - If DadsFam Browser has a primary password, it is asked for once and not kept.
  - What is in Meerkat already stays as it is, and doing it twice adds nothing twice.
  - History comes from the last 90 days, which is as long as the engine keeps it.
  - Passwords for a router's or server's own sign-in window can't be stored by Meerkat; it says how many there are.
- **Plain words**: "New private window" instead of Incognito, "Safety settings set by DadsFam" instead of "Managed by
  your organization", and so on.
- **The start page**: greeting and clock, search, your own sites, and the Shield's count for today.
- **A side rail** with the everyday places: start page, bookmarks, history, downloads, passwords, the Shield report, a
  private window and Settings. Open it from the start page or with Alt+Shift+M.
- **A live Shield.**
  - The toolbar button counts what is stopped on the page as it happens. It is green when there was nothing to stop,
    blue with a number, red when a scam page was stopped, and grey when the Shield is off for the site. It turns amber
    with "!" if uBlock Origin is switched off or removed. uBlock Origin comes back the next time DadsFam Meerkat
    opens.
  - Its panel (Alt+Shift+S) sorts everything into six kinds: adverts, trackers, social trackers, fingerprinters,
    cryptominers and scam sites. It shows them for this page, today and the last 7 days.
  - A live list shows each thing stopped, with where it came from and which part of the Shield stopped it.
  - The panel also has a "Shield on this site" switch, and says whether AdsOff Shield DNS, uBlock Origin and the
    engine are all right.
  - The report shows the last 7, 30 or 90 days as a chart or a table, with the names stopped most often.
  - The numbers stay on the computer.
- **Pages that are stopped say why.** A page on a scam or malware list gets a deep red warning, with "Go back to
  safety". An advert or tracking address gets a calmer DadsFam notice. Both can show the details, and both let you open
  the page anyway.
- **Blocking**: uBlock Origin (the full version) with DadsFam's list choice, and AdsOff Shield DNS over https, which is
  always on.
- **Where web address lookups go.** Every web address is looked up through AdsOff Shield DNS, run by AdsOff in
  Johannesburg. AdsOff's privacy policy (https://www.adsoff.co.za/privacy-policy/, "Our free apps") says these lookups
  aren't linked to an account, the detailed list of them is kept for no more than 24 hours, and they are never sold or
  used to advertise. If Shield DNS can't be reached, the computer's own lookups are used.
- **Links from other programs wait for the Shield.** A link opened from another program while DadsFam Meerkat is
  closed goes to a small "Opening…" page first, and is asked for only once uBlock Origin is ready to filter, usually
  within a second. So it is filtered from the start and asked for once: a sign-in or confirmation link that works only
  once still works.
- **Tabs brought back from the last session are filtered too.** They start loading before any extension can run. As
  soon as uBlock Origin is ready, about a second and a half later, DadsFam Meerkat loads such pages again. Only that very
  first load isn't filtered.
- **So are pages caught by a list update.** uBlock Origin reloads its lists after an update. For that moment (under a
  second) Chromium can't hold requests back, so they go through unfiltered. A page that was loading then is loaded
  again once the lists are back. Pages sent by a form are left as they are.
- **Private windows**: the Shield works there too, and nothing from them is written down: the panel counts in memory
  only, and "off for this site" there lasts only until the private windows close. The first page of a new private
  window loads once before uBlock Origin is ready there, and is then loaded again filtered; a private window opened
  empty first (as the side rail's button does) filters every page from the start. Safety settings shows whether the
  Shield works there, and how to switch it on where it doesn't (see "Private windows on Windows" above).
- **Switched off and locked**: AI features, Google sign-in and sync, translation and spelling services, usage and crash
  reports, promotions and the engine's policy test page. Safety settings lists them.
- **DuckDuckGo search.** The start page searches with DuckDuckGo. A new profile starts with DuckDuckGo for the address
  bar too, and with "continue where you left off"; both can be changed in the browser's settings. On Windows these come
  from the engine's own first start (Windows PCs outside a company network ignore such settings when they are set as
  policies).

## How it keeps itself up to date

DadsFam Meerkat looks for updates about once a day while it is open. Updates arrive quietly and are used from the next
start.

**The engine** comes straight from ungoogled-chromium, never from DadsFam. A new engine is only used when:

1. Its checksum is the one GitHub keeps for that file on ungoogled-chromium's release page.
2. The same release, file name and checksum are in ungoogled-chromium's own list of builds (ungoogled-chromium-binaries).
3. It has been out for at least 24 hours, and it isn't on DadsFam's stop list. The stop list is signed with DadsFam
   Meerkat's key.
4. It passes DadsFam's test, run on your computer: DadsFam Meerkat's extensions load and run, uBlock Origin really
   blocks, and DadsFam's settings apply. The top bar and the main menu are tried too: an engine on which only they don't
   work is used at once, with its own bar and menu, so a security update never waits for DadsFam's looks. Safety settings
   says so when that is the case.

DadsFam Meerkat then switches to the new engine, keeping the previous one to fall back on. An engine that fails the test
is held back, and the start page says so in plain words. You keep the engine you have, which is still safe to use. If
your engine falls more than 14 days behind ungoogled-chromium's newest version, the start page, the Shield and Safety
settings tell you. That comparison is made against ungoogled-chromium's own list of versions on GitHub, never against
a Google server.

**The limits, honestly:**

- ungoogled-chromium doesn't sign its builds, so there is no signature to check. The two checks above compare each
  engine with two records, but both are kept by the same GitHub organisation (ungoogled-software). Someone who
  controlled that organisation, or ungoogled-chromium's own build computers, could still slip a bad engine through. The
  24-hour wait and the stop list limit how long that could last.
- ungoogled-chromium is made by volunteers. A new engine comes when they publish it, sometimes weeks after Google
  fixes a security hole in Chrome. After 14 days behind, the start page, the Shield and Safety settings say so; after
  21 days they say plainly that the engine may lack security fixes, and to use an up-to-date browser for banking and
  other important sites until it catches up.

The engine lives in your own folder, `~/.local/share/dadsfam-meerkat/engines` on Linux and
`%LOCALAPPDATA%\DadsFam Meerkat\engines` on Windows. It is downloaded once for each person on the computer.

**Removing DadsFam Meerkat** removes each person's engines, updates and browser cache; profiles (bookmarks,
passwords, settings, the Shield's counts) stay, as with any browser. On Linux, the engines of an account that logs in
over the network and has its home folder outside /home stay too.

**Your own settings (Linux administrators).** DadsFam's policies are in `/etc/dadsfam-meerkat/managed/dadsfam-meerkat.json`,
which every update replaces. To change one, put your own file next to it, named so that it sorts after DadsFam's (for
example `local.json`): updates never touch it, and where both set the same thing, the engine uses yours. On Windows the
policies are in `HKEY_CURRENT_USER\SOFTWARE\DadsFam\Meerkat\P`; programs the person runs could change them there, so
DadsFam Meerkat puts DadsFam's back at every start.

**DadsFam's own part** (the start page, the Shield, the look and the settings) updates from DadsFam Meerkat's release page.
Every update is signed with DadsFam Meerkat's own key (Ed25519, key ID f20f9a54aaf7d2b7, `packaging/release-key.pem`),
and the signature is checked before anything is installed. On Linux, a window asks whether to install it, then the
computer's password window. On Windows, it installs without asking at the next start of the browser (not when the
browser is opened with a link or a file: that opens at once, and the update waits).

**uBlock Origin** updates its own lists. New versions of uBlock Origin itself come from its author's release page on
GitHub, checked against uBlock Origin's own signature, and must pass the same test.

**Getting files from GitHub.** Everything the updater fetches comes from GitHub, and GitHub sends every download on to
its file servers (release-assets.githubusercontent.com). DadsFam Meerkat follows that only over HTTPS and only to
GitHub's own addresses, checks every step, and judges the download by the file it finally gets.

GitHub answers at most 60 questions an hour from one internet address, shared by every computer in the house. So the
updater first reads GitHub's lists of releases, which don't count, and only asks when something new is out. On a normal
day that costs no questions at all; an update costs one or two. Starting the browser again doesn't add any. If GitHub
still asks it to wait, it waits until the time GitHub gives, and Safety settings says when it looks again.

## What can't be changed

These are built into the engine's program, and changing them would mean compiling Chromium, which DadsFam Meerkat
doesn't do. They do get DadsFam's colours, pictures and words:

- the shape and height of the tabs, and the height of the toolbar;
- the corners of the main menu and of the Shield's panel: the engine draws every extension's window with square ones;
- the shape of the right-click menus, the bookmark folders and the drop-down lists on web sites;
- the buttons of the window;
- the shape of the engine's small windows: "Save password?", site permissions, the bookmark star's window, "Clear
  browsing data" when it opens as a window, and file pickers (those are the desktop's own);
- a few small pictures (the private window's hat and glasses, the symbol beside "DadsFam Meerkat" in the address bar)
  and words written into the program (such as "Chrome Policies" on the technical policy page);
- the built-in PDF reader's page area and the developer tools.

Other languages than English keep the engine's words, with "Chromium" and "Chrome" replaced by the name.

The look on the engine's pages, the top bar and the menu's colours are put on again for every new engine and tested
before that engine is used. If a new engine's top bar or pages don't work with it, that engine keeps its own, and
everything else works as before. The top bar is a part of the engine that Google is still working on (a toolbar that is a
page of its own, off unless it is asked for), so that day may come; DadsFam can also give an engine its own bar back
through the signed stop list.

## How it is made

Nothing of Chromium is compiled. `tools/build.py` puts four things together:

1. **The engine**: ungoogled-chromium's ready-made build, checked as above. It is used for building and testing, but
   is never put in the packages.
2. **uBlock Origin**: the file its author publishes, whose signature `tools/crx3.py` checks against uBlock Origin's
   own ID before anything is unpacked.
3. **DadsFam's layer** (this folder): words, pictures and styles for the engine's packs, the colours of its menus, the
   extensions, the settings and the starter.
4. **The extension keys**, which fix the DadsFam extensions' IDs. They are never in the source.

`tools/release.py` makes every release file (rpm, Arch package, Windows installer, source archive) in a container,
with the checksums and their signature. `tools/sign_stoplist.py` signs the stop list in `updates/`.

## The source

| Folder | What is in it |
|---|---|
| `app/dadsfam_meerkat/` | the starter, the engine updater and its checks, the layer test, the "Getting ready" window |
| `art/` | the meerkat logo, the Shield badges, the word marks and the pictures of the window, drawn as SVG |
| `layer/brand/` | the word changes and the picture changes for the engine |
| `layer/extensions/meerkat/` | start page, side rail, Shield panel, report, Safety settings and the Shield's counter |
| `layer/extensions/menu/` | the main menu |
| `layer/extensions/theme/` | the DadsFam look of the window |
| `layer/pages/` | the look of the engine's own pages, and the top bar (`top.css`, `top.js`) |
| `layer/kinds/` | DadsFam's own list of social networks, for the Shield's kinds |
| `layer/ublock/` | DadsFam's changes to uBlock Origin (see `DADSFAM-CHANGES.txt` in the built extension) |
| `layer/policies/` | the locked settings and the starting settings people can change |
| `linux/`, `windows/` | the starter, the desktop file, the update helper, the Windows installer |
| `packaging/` | the rpm, Arch and Windows package recipes, and the build container |
| `third_party/ublock/` | uBlock Origin exactly as DadsFam Meerkat ships it, with DadsFam's changes: its GPLv3 source |
| `tools/` | the build, the release, the language-pack reader and writer, the Shield kinds table |
| `updates/` | the signed stop list |
| `tests/` | the test containers, the picture taker, the Shield test page and the tests |

To report a security problem, see `SECURITY.md` (GitHub's private reporting; please not a public issue).

## Testing

Everything runs in podman containers, never on the computer itself. The browser tests use a throwaway Fedora desktop
with the source read-only at /src and a work folder at /work:

```
podman build -t localhost/meerkat-test -f tests/Containerfile tests
podman run -d --init --userns=keep-id --name meerkat-run --user 1000:1000 --shm-size=1g --cap-add=NET_ADMIN,NET_RAW \
  -v "$PWD":/src:ro,z -v "$PWD/../dadsfam-meerkat-work":/work:z localhost/meerkat-test sleep infinity
```

`--init` matters: every test starts browsers, and without it the finished ones are never cleaned up. `--userns=keep-id`
lets the test person write to the work folder as you. Put a build in
the container as root (`podman exec -u root`): `tools/build.py` makes a `root` folder whose `opt/dadsfam-meerkat` and
`etc/dadsfam-meerkat` go to `/opt` and `/etc`. Then run the tests below with `podman exec meerkat-run`.

- `tests/top-run.sh OUT` works through the top bar and every line of the main menu in a real window, with a real mouse
  and keyboard. Give it `/opt/dadsfam-meerkat/dadsfam-meerkat --force-device-scale-factor=2` with `SIZE=2880x1800` for a
  sharp screen.
  It saves a file, and Fedora's "save file" window needs a container of its own kind for that: start one as above, but
  with `--security-opt label=disable` instead of `--cap-add=NET_ADMIN,NET_RAW`.
- `tests/shield-run.sh OUT` opens a test page full of known adverts, trackers, social trackers, fingerprinters,
  cryptominers and a scam site, all answered by a test server inside the container. It checks the exact counts, the
  live list, the site switch, a stopped scam page, numbers kept across a restart, uBlock Origin switched off and
  removed, and the report's 7, 30 and 90 days.
- `tests/private-run.sh OUT` checks that the Shield blocks in a private window too, that nothing from it is written to
  disk or shown in the report, and that "off for this site" there stays in that private window and really lets the site
  through.
- `tests/startup-run.sh OUT` checks that a link given to the starter is asked for once, after uBlock Origin is ready,
  and that a page opened together with the browser is loaded again once uBlock Origin is ready,
  then 17 of 17 blocked.
- `tests/listreload-run.sh OUT` checks a page that loads while uBlock Origin reloads its lists: loaded again once they
  are back, then 17 of 17 blocked. It also checks that a page that had finished loading is left alone.
- `tests/dns-count-check.py` checks that a page whose name doesn't exist (and the engine's own retries of it) isn't
  counted as a Shield DNS block.
- `tests/layercheck-run.py` runs DadsFam's engine test on the installed browser, and
  `tests/layercheck-port-check.py` checks that the test's engine has no debugging port (only a pair of pipes, in a
  network of its own) and closes by itself when the program running the test is killed.
- `tests/wayland-run.sh OUT` takes pictures on Wayland (no X server at all) at 1x and 2x, and on X11 at 2x.
- `tests/speed.sh OUT RUNS ...` measures the time to the first window and the memory used, against stock
  ungoogled-chromium with and without uBlock Origin.
- `tests/look-run.sh` and `tests/sheets.sh` take pictures of every page in light and dark, next to stock
  ungoogled-chromium and DadsFam Browser.
- `tests/cold-start.sh OUT SECONDS BROWSER` records every name a new profile contacts on its own.
- `python3 -I tests/pages.py` takes pictures of the engine's own pages in light and dark.
- `tests/bringover/` makes DadsFam Browser and Microsoft Edge profiles of a made-up person (`make_old.py`, `edge_side.py`), and brings their things over in
  a throwaway container, from the start page's button to what is in Meerkat afterwards (`run.sh`).
- `tests/start-time.py LAUNCHER` measures the time from the start to the drawn start page, with throwaway profiles.
- `tests/userfilters-run.sh OUT` checks that a person's own lists and filters in uBlock Origin are kept and used.
- `tests/admin-policies-check.py` checks that DadsFam's settings leave an administrator's own alone.
- `tests/updater/` tests the engine and layer updates on Fedora and Arch, `tests/wine/` the Windows version. Their
  stand-in GitHub answers the way GitHub does: every download is a 302 to a signed address on GitHub's file host, and
  its API counts 60 questions an hour and answers 403 or 429 when they run out. With `ONLY_UPDATE=1` and an older and
  a newer release they test only that update, with a person's bookmarks, password, history and settings in it.
- `python3 -I tests/real-github.py NEW_FOLDER` runs the updater's own code against the real GitHub: the feeds, the
  engine it would pick today (downloaded through GitHub's real redirect and checked), uBlock Origin's newest release
  with DadsFam's changes made to it, and DadsFam's own repository. It asks GitHub's API 4 questions.
- `python3 -I tests/quick.py` runs the quick tests that every release runs, with no network.

## Licences

DadsFam's parts are under the Mozilla Public License 2.0 (`LICENSE`). The engine, uBlock Origin and the block lists keep
their own licences; see `NOTICE.txt`.
