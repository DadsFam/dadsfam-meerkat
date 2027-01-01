# What changed in DadsFam Meerkat

## 1.2.1 (1 January 2027)

- **Fixed: saved passwords that were brought over without bookmarks mostly didn't arrive** (from DadsFam Browser and
  Microsoft Edge, since 1.1.0). The engine was closed before it had written them down. Meerkat now waits until they are
  really there. Nothing was lost in the other browser: if some were missing, bring your passwords over once more.

## 1.2.0 (1 January 2027)

**The whole top of the window is DadsFam's now**, in light and dark:

- Back, forward, reload and home are one rounded group, the address bar is round and glows when you type in it, and the
  list under it has DadsFam's colours. The window frame, the tabs and the bookmarks bar are navy with a violet light.
- A new main menu: big buttons for a new tab, a new window and a private window, your bookmarks and history as lists,
  downloads, passwords, extensions, page size, printing, clearing browsing data, settings, the Shield report and closing.
  It works with the arrow keys. Right click the menu button (or press Alt+F) for the engine's own menu with everything
  else; private windows always have that one.
- Right-click menus, bookmark folders, site details, "Bookmark added", permission questions and the other small windows
  have DadsFam's colours.
- The Shield's number stands beside its shield.

**Security updates don't wait for the looks.** Every new engine is tried with the new top bar and menu before it is used.
If only they don't work with it, that engine is used straight away with its own bar and menu, and Safety settings says
so. `dadsfam-meerkat --classic-top` starts with the engine's own bar once.

**Fixed in the engine's new address bar:** an address typed after Ctrl+L while another page was still coming in could end
up mixed with that page's address.

## 1.1.1 (26 December 2026)

- **Bring your things over from Microsoft Edge too**: favourites, history and, on Linux, saved passwords. With more than
  one browser on the computer you pick which. On Windows, Edge lets no other program read its passwords: the page shows
  how to take them out with Edge's own export.
- "Import bookmarks and settings" in the engine's settings now opens DadsFam's import page, which knows DadsFam Browser
  and Edge. The engine's own import (Firefox, or a file) is one button further.

## 1.1.0 (26 December 2026)

**Bring your things over from DadsFam Browser.** One button on the start page (and in Safety settings) brings
bookmarks, history and saved passwords over from DadsFam Browser on the same computer, on Linux and Windows. It shows
what it found first, never changes DadsFam Browser's own data, and makes no file with readable passwords.

**DadsFam's look on every page.** Settings, history, bookmarks, downloads, passwords, extensions, the side panel, print
preview and the error pages now look like DadsFam Browser, in light and dark. Every new engine is tested with it, and
an engine that doesn't work with it keeps its own pages.

**Opens fast on older AMD graphics cards.** Since Mesa 26.3, the engine's graphics process crashed three times at every
start on Wayland with a Radeon HD 7000 to RX 590 (https://github.com/electron/electron/issues/56129), which took about
14 seconds. DadsFam Meerkat now sees this beforehand and asks the graphics driver for plain buffers. The window opens
in about a second, and is drawn by the graphics card again.

**Fixed.**

- What a page sent at the very moment its private window closed could still land in the Shield's kept numbers. Now
  only what surely comes from a normal window is written down.
- Guest windows are off: extensions, and so the Shield, can't run in them.
- Filters people add to uBlock Origin themselves ("My filters") are kept and used.
- On a Fedora without a certain small package, the "Getting DadsFam Meerkat ready" window didn't show. The package now
  recommends it, so dnf brings it along.
- On Windows, the line under a new tab says "Safety settings set by DadsFam" instead of "Managed by your organization".
- When a new engine closes straight after starting, twice, DadsFam Meerkat goes back to the one that last worked, also
  when it was opened again right after closing.

## 1.0.0 (22 December 2026)

The first release, for Fedora, Arch and Windows 10 and 11 (64-bit).

**The look.** DadsFam Meerkat now looks like DadsFam Browser 3.0.0's sibling, in light and dark:

- the navy window frame and address bar, with DadsFam's blue-to-violet buttons;
- a new start page, side rail, Shield report and "Safety settings" page;
- a new Shield panel;
- a new "page stopped" notice. It is deep red when the page is on a scam or malware list, and DadsFam navy when it is
  an advert or tracking address.

Chromium's own tabs, address bar and menus keep their shapes: those are built into the engine, and DadsFam Meerkat
doesn't change the engine's code.

**The Shield shows what it stops, live.**

- The toolbar button counts what was stopped on the page as it happens. It is green when there is nothing to stop,
  blue with a number, red when a scam page was stopped, and grey when the Shield is off for the site.
- The panel sorts everything into six kinds: adverts, trackers, social trackers, fingerprinters, cryptominers and scam
  sites. It shows them for this page, today and the last 7 days, with a live list of each thing stopped: where it came
  from, its kind, and which part of the Shield stopped it.
- The report shows the last 7, 30 or 90 days as a chart or a table, by kind, with the names stopped most often.
- If uBlock Origin is switched off or removed, the button turns amber and the panel says that adverts and trackers get
  through. uBlock Origin comes back the next time DadsFam Meerkat opens.
- A link from another program waits for uBlock Origin before it is asked for, so it is filtered from the start and
  asked for once (a one-time sign-in link still works). Tabs from the last session are loaded again as soon as uBlock
  Origin is ready, so what you see is filtered.
- So are pages that load in the moment uBlock Origin reloads its lists after an update. Chromium can't hold requests
  back meanwhile, so stock uBlock Origin leaves such a page unfiltered.
- Safety settings says whether the Shield works in private windows, and how to switch it on where it doesn't
  (Windows). Nothing from a private window is written down, and "off for this site" there lasts only until the private
  windows close.
- A block is only counted as a scam when a scam or malware list made it.
- The numbers stay on the computer.

**It keeps itself up to date.**

- The engine, ungoogled-chromium, comes straight from ungoogled-chromium's own release pages on first start and with
  every update. DadsFam never ships or hosts it.
- Before any engine is used, DadsFam Meerkat checks it twice: against GitHub's record of the file and against
  ungoogled-chromium's list of builds.
- It only takes an engine that has been out for at least 24 hours and isn't on DadsFam's signed stop list.
- It then tests that DadsFam's layer really works on that engine: all three extensions load and run, uBlock Origin
  blocks, and DadsFam's settings apply. Only then does it switch over, keeping the previous engine to fall back on.
- An engine that fails is held back, and the browser says so in plain words. If the engine falls more than 14 days
  behind, the start page, the Shield and Safety settings say so, and after 21 days they say plainly that it may lack
  security fixes. A new engine that closes straight after starting, twice, is put aside for the one before it.
- A problem with a new uBlock Origin never holds up a new engine or DadsFam's stop list: the engine comes with the
  uBlock Origin that works.
- DadsFam's own updates are signed with DadsFam Meerkat's own key (Ed25519, key ID f20f9a54aaf7d2b7). DadsFam's stop
  list also reaches the uBlock Origin in use and a DadsFam update already downloaded.
- It looks about once a day. It follows GitHub's downloads on to GitHub's file servers, checking every step, and judges
  each download by the file it finally gets.
- It stays within GitHub's limit of 60 questions an hour per internet address, even in a house with several
  computers: it reads GitHub's lists of releases first, which don't count, and only asks when something new is out.
  When GitHub asks it to wait, it waits until the time GitHub gives.

**Safer by default.**

- It comes with uBlock Origin 1.78.0, its newest release, with DadsFam's changes. Their source is in
  `third_party/ublock`.
- AdsOff Shield DNS is always on. Safety settings says where web address lookups go, and what AdsOff's privacy policy
  promises about them.
- uBlock Origin now really uses DadsFam's list choice from the very first start. Before this, uBlock Origin missed
  those settings. It starts blocking at once at every start, without restarting. No site is exempt from it.
- The policy test page stays closed.
- Private windows no longer say they hide things "including Google".

**Windows.**

- On a Windows PC outside a company domain, DuckDuckGo search and "continue where you left off" come from the engine's
  own first start, which Windows keeps; Windows ignores them when they are set as policies.
- Links and .html files opened from other programs arrive as they are, also with spaces, `&` or `%20` in them.
- The taskbar groups the browser's windows under the DadsFam Meerkat icon.
- Quiet DadsFam updates work for people whose user folder has letters outside Latin (Š, Cyrillic, Chinese and so on),
  and a start with a link opens it at once and leaves the update for the next start.
- The installer always uses its own folder, and the uninstaller removes only the files it put there.
- The updater brings GitHub's root certificates, for a new PC that doesn't have them yet, and tries again when the
  antivirus briefly holds a new file.
- Windows' SmartScreen warns the first time, because the installer isn't signed with a paid certificate: "More info",
  then "Run anyway". On a PC with Smart App Control switched on, Windows blocks programs that aren't signed without
  offering that, so DadsFam Meerkat can't be used there (see the README, "Smart App Control", before switching it off).

**Linux.** The "Getting DadsFam Meerkat ready" window works on every desktop (GTK 4 is now required). A DadsFam update
that couldn't be installed says why. Removing DadsFam Meerkat also removes each person's browser cache, and engines
kept under a different XDG_DATA_HOME.

**Good to know.** Netflix, Showmax, Disney+ and Spotify's web player don't play in DadsFam Meerkat: ungoogled-chromium
has no Widevine, the part that plays protected video and music. An engine download is 160 to 200 MB, a few times a
month (about 1 GB a month on Windows, 0.7 GB on Linux); DadsFam Meerkat doesn't yet hold back on a metered connection.
