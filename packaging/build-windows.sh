#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# The Windows installer, in the build container (tools/release.py runs this):
#   packaging/build-windows.sh OUT WORK
# WORK has the made layer (layer/) and python.org's embeddable Python (dl-python-*/), whose SHA-256 was checked
# against python.org when it was downloaded. Here the Python Software Foundation's signature on python.exe is checked,
# the starter is compiled (mingw-w64) and NSIS makes DadsFam-Meerkat-Setup-VERSION.exe in OUT.
set -euo pipefail
out="$1" work="$2"
src="$(cd "$(dirname "$0")/.." && pwd)"
v="$(cat "$src/VERSION")"
IFS=. read -r a b c <<<"$v"
w="$work/windows"
rm -rf "$w"
mkdir -p "$w/stage/python" "$w/stage/app"

# python.org's Windows builds are signed through Microsoft's Trusted Signing service, whose root (Microsoft Identity
# Verification Root Certificate Authority 2020) isn't among the web's roots. Its certificate comes with this source,
# fetched from Microsoft's own PKI site (https://www.microsoft.com/pkiops/certs/), and has to have this fingerprint.
# The signature is checked at its timestamp (the signing certificates live for days); revocation lists aren't
# fetched (the build has no network).
root="$src/packaging/windows/microsoft-identity-verification-root-2020.pem"
[ "$(openssl x509 -in "$root" -noout -fingerprint -sha256 | cut -d= -f2)" = \
  "53:67:F2:0C:7A:DE:0E:2B:CA:79:09:15:05:6D:08:6B:72:0C:33:C1:FA:2A:26:61:AC:F7:87:E3:29:2E:12:70" ] ||
  { echo "Microsoft's root certificate in this source isn't the right one"; exit 1; }
zip="$(ls "$work"/dl-python-*/python-*-embed-amd64.zip)"
bsdtar -xf "$zip" -C "$w/stage/python"
for p in "$w/stage/python/python.exe" "$w/stage/python/pythonw.exe" "$w/stage/python"/python3*.dll; do
  f="$(basename "$p")"
  osslsigncode verify -ignore-crl -in "$p" -CAfile "$root" -TSA-CAfile "$root" >"$w/sig-$f.txt" 2>&1 ||
    { cat "$w/sig-$f.txt"; echo "$f: the Python Software Foundation's signature doesn't check out"; exit 1; }
  grep -q "Subject: CN=Python Software Foundation," "$w/sig-$f.txt" || { echo "$f isn't signed by the Python Software Foundation"; exit 1; }
done
echo "* embedded Python $(basename "$zip"): signed by the Python Software Foundation"

python3 -I "$src/windows/make_ico.py" "$work/layer/pictures" "$w/app.ico"
sed "s/@VERSION@/$v/" "$src/windows/app.manifest" > "$w/app.manifest"
sed -e "s/MK_NUMBERS/$a,$b,$c/g" -e "s/MK_TEXT/\"$v\"/g" "$src/windows/app.rc" > "$w/app.rc"
x86_64-w64-mingw32-windres -I "$w" "$w/app.rc" -O coff -o "$w/app.o"
x86_64-w64-mingw32-gcc -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter -municode -mwindows -D_WIN32_WINNT=0x0A00 \
  -DWINVER=0x0A00 -DUNICODE -D_UNICODE "-DMK_TEXT=L\"$v\"" -o "$w/stage/DadsFam Meerkat.exe" "$src/windows/launcher.c" "$w/app.o" \
  -lshell32 -lole32 -luuid -lcomctl32 -lgdi32 -luser32 -ladvapi32 -lbcrypt -static
x86_64-w64-mingw32-strip "$w/stage/DadsFam Meerkat.exe"

cp "$src/app/run.py" "$w/stage/app/"
cp "$src/windows/bring-host.bat" "$w/stage/"
cp -r "$src/app/dadsfam_meerkat" "$w/stage/app/"
rm -rf "$w/stage/app/dadsfam_meerkat/__pycache__"
cp -r "$work/layer" "$w/stage/layer"
cp "$src/packaging/release-key.pem" "$src/VERSION" "$w/stage/"
cp "$src/updates/stoplist.json" "$src/updates/stoplist.json.sig" "$w/stage/"   # for when GitHub has no stop list
printf 'exe\n' > "$w/stage/PACKAGE"
cp "$src/LICENSE" "$w/stage/LICENSE.txt"
cp "$src/NOTICE.txt" "$w/stage/NOTICE.txt"
makensis -V2 "-DVERSION=$v" "-DSTAGE=$w/stage" "-DICON=$w/app.ico" "-DOUTFILE=$out/DadsFam-Meerkat-Setup-$v.exe" \
  "$src/windows/dadsfam-meerkat.nsi"
echo "* DadsFam-Meerkat-Setup-$v.exe: $(stat -c %s "$out/DadsFam-Meerkat-Setup-$v.exe") bytes"
