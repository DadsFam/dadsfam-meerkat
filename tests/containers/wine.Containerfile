# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Wine on Fedora, for trying DadsFam Meerkat's Windows installer, starter, updater and uninstaller without Windows.
#   podman build -t localhost/meerkat-upd-wine -f tests/containers/wine.Containerfile tests/containers
FROM registry.fedoraproject.org/fedora:latest
RUN dnf -y install --setopt=install_weak_deps=False \
      wine xorg-x11-server-Xvfb xdotool ImageMagick python3 openssl ca-certificates procps-ng psmisc unzip file \
      google-noto-sans-fonts dejavu-sans-fonts \
    && dnf clean all \
    && useradd -m -u 1000 person
