# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# DadsFam Meerkat for Fedora. Built by tools/release.py from the folder packaging/stage.py made:
#   rpmbuild -bb --define "_topdir DIR" --define "mk_version 1.0.0" --define "mk_stage STAGE" dadsfam-meerkat.spec
# The engine is not in the package: each person's engine is downloaded from ungoogled-chromium and checked, in their
# own folder. The libraries below are the ones that engine needs.
%global debug_package %{nil}
%global __brp_mangle_shebangs_exclude_from ^/usr/lib/dadsfam-meerkat/
%global __brp_python_bytecompile %{nil}
%global _build_id_links none

Name:           dadsfam-meerkat
Version:        %{mk_version}
Release:        1
Summary:        Chromium-based web browser with the DadsFam Shield
License:        MPL-2.0 AND GPL-3.0-or-later AND BSD-3-Clause
URL:            https://www.dadsfam.co.za
ExclusiveArch:  x86_64

Requires:       bash
Requires:       coreutils
Requires:       util-linux
Requires:       python3 >= 3.9
Requires:       polkit
Requires:       openssl
Requires:       ca-certificates
Requires:       hicolor-icon-theme
Requires:       xdg-utils
Requires:       gtk3
Requires:       libglib-2.0.so.0()(64bit)
Requires:       libgobject-2.0.so.0()(64bit)
Requires:       libgio-2.0.so.0()(64bit)
Requires:       libnspr4.so()(64bit)
Requires:       libnss3.so()(64bit)
Requires:       libnssutil3.so()(64bit)
Requires:       libsmime3.so()(64bit)
Requires:       libatk-1.0.so.0()(64bit)
Requires:       libatk-bridge-2.0.so.0()(64bit)
Requires:       libatspi.so.0()(64bit)
Requires:       libdbus-1.so.3()(64bit)
Requires:       libcups.so.2()(64bit)
Requires:       libexpat.so.1()(64bit)
Requires:       libxcb.so.1()(64bit)
Requires:       libxkbcommon.so.0()(64bit)
Requires:       libasound.so.2()(64bit)
Requires:       libgbm.so.1()(64bit)
Requires:       libX11.so.6()(64bit)
Requires:       libXext.so.6()(64bit)
Requires:       libXcomposite.so.1()(64bit)
Requires:       libXdamage.so.1()(64bit)
Requires:       libXfixes.so.3()(64bit)
Requires:       libXrandr.so.2()(64bit)
Requires:       libcairo.so.2()(64bit)
Requires:       libpango-1.0.so.0()(64bit)
Requires:       libudev.so.1()(64bit)
# the "Getting DadsFam Meerkat ready" window and the update question, also where weak dependencies are left out
Requires:       python3-gobject
Requires:       gtk4
# that window needs this too; only recommended, because the updater's fallback without dnf (rpm) can't bring a new package
Recommends:     gobject-introspection
Recommends:     zenity
Recommends:     mesa-dri-drivers
Recommends:     google-noto-sans-fonts

%description
DadsFam Meerkat is a web browser with the DadsFam Shield: no adverts, no trackers, no AI
features, and a Shield that shows what it stopped. It is built on ungoogled-chromium, which
it downloads from the ungoogled-chromium project for each person and checks before using it,
and it keeps itself up to date. DadsFam is not part of, or endorsed by, Google, the Chromium
project or the ungoogled-chromium project.

%install
mkdir -p %{buildroot}
cp -a %{mk_stage}/. %{buildroot}/

%post
touch --no-create /usr/share/icons/hicolor >/dev/null 2>&1 || :
gtk-update-icon-cache -q /usr/share/icons/hicolor >/dev/null 2>&1 || :
update-desktop-database -q /usr/share/applications >/dev/null 2>&1 || :

%preun
if [ "$1" = 0 ]; then
  # every person's downloaded engines go too; their profiles (~/.config/dadsfam-meerkat) stay
  /usr/libexec/dadsfam-meerkat/remove-user-data || :
fi

%postun
if [ "$1" = 0 ]; then
  gtk-update-icon-cache -q /usr/share/icons/hicolor >/dev/null 2>&1 || :
  update-desktop-database -q /usr/share/applications >/dev/null 2>&1 || :
fi

%files
/usr/bin/dadsfam-meerkat
/usr/lib/dadsfam-meerkat/
/usr/libexec/dadsfam-meerkat/
%dir /etc/dadsfam-meerkat
/etc/dadsfam-meerkat/managed/
/etc/dadsfam-meerkat/recommended/
/usr/share/applications/dadsfam-meerkat.desktop
/usr/share/icons/hicolor/*/apps/dadsfam-meerkat.*
/usr/share/metainfo/za.co.dadsfam.meerkat.metainfo.xml
/usr/share/polkit-1/actions/za.co.dadsfam.meerkat.policy
/usr/share/licenses/dadsfam-meerkat/

%changelog
* Fri Jan 01 2027 DadsFam - 1.2.1-1
- Passwords brought over without bookmarks now arrive: the engine is closed only once it has written them down

* Fri Jan 01 2027 DadsFam - 1.2.0-1
- DadsFam's own top bar, address bar and main menu; an engine that doesn't take them is used at once with its own

* Sat Dec 26 2026 DadsFam - 1.1.1-1
- Brings bookmarks, history and passwords over from Microsoft Edge too; the engine's import page leads to DadsFam's

* Sat Dec 26 2026 DadsFam - 1.1.0-1
- Brings bookmarks, history and passwords over from DadsFam Browser; the DadsFam look on every page of the browser;
  opens fast again on older AMD graphics cards

* Tue Dec 22 2026 DadsFam - 1.0.0-1
- The first release: ungoogled-chromium with the DadsFam layer, the Shield and automatic, checked updates
