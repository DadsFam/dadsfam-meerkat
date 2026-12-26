# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# The Fedora test computer with a keyring and what the Meerkat package needs, for tests/bringover.
#   podman build -t localhost/meerkat-bring -f tests/containers/bringover.Containerfile tests/containers
FROM localhost/meerkat-upd-fedora
RUN dnf -y install --setopt=install_weak_deps=False gnome-keyring libsecret gtk3 nss nspr at-spi2-atk cups-libs alsa-lib \
      libXcomposite libXdamage libXrandr mesa-libgbm libxkbcommon xdg-utils hicolor-icon-theme polkit python3-gobject gtk4 gobject-introspection \
    && dnf clean all
