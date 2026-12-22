# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# A throwaway Fedora computer for trying the real DadsFam Meerkat package: a private screen (X11 or a Wayland
# compositor), a window manager, polkit and sudo, a fake clock (libfaketime) and tools to see which addresses are used.
# Nothing of DadsFam Meerkat is in it: the tests install the package, and dnf brings what the package asks for.
#   podman build -t localhost/meerkat-upd-fedora -f tests/containers/fedora.Containerfile tests/containers
FROM registry.fedoraproject.org/fedora:latest
RUN dnf -y install --setopt=install_weak_deps=False \
      python3 python3-gobject gtk4 polkit sudo openssl ca-certificates libfaketime util-linux procps-ng psmisc \
      xorg-x11-server-Xvfb openbox xdotool xprop xwininfo ImageMagick dbus-daemon dbus-x11 dbus-tools \
      sway grim mesa-dri-drivers google-noto-sans-fonts dejavu-sans-fonts \
      tcpdump wireshark-cli bind-utils file which findutils jq diffutils \
    && dnf clean all \
    && useradd -m -u 1000 person
