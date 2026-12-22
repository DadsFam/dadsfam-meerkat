# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# A throwaway Arch Linux computer for trying the real DadsFam Meerkat package (pacman brings what it asks for).
#   podman build -t localhost/meerkat-upd-arch -f tests/containers/arch.Containerfile tests/containers
FROM docker.io/library/archlinux:latest
RUN pacman -Syu --noconfirm --needed python polkit sudo openssl ca-certificates libfaketime util-linux procps-ng \
      xorg-server-xvfb xdotool which file diffutils libarchive \
    && pacman -Scc --noconfirm \
    && useradd -m -u 1000 person
