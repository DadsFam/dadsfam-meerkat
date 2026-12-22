# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# What DadsFam Meerkat's release is built with (tools/release.py starts it): rpmbuild, the mingw-w64 compiler and
# makensis for Windows, rsvg-convert for the pictures, zstd for the Arch package, osslsigncode to check the signature
# on the Python that goes into the Windows package, and node, so tests/quick.py runs the Shield's own JavaScript.
#   podman build -t localhost/meerkat-upd-build -f packaging/containers/build.Containerfile packaging/containers
FROM registry.fedoraproject.org/fedora:latest
RUN dnf -y install --setopt=install_weak_deps=False \
      rpm-build python3 librsvg2-tools zstd bsdtar tar gzip xz unzip file binutils openssl osslsigncode nodejs \
      mingw64-gcc mingw64-crt mingw64-headers mingw64-winpthreads-static mingw32-nsis \
    && dnf clean all
