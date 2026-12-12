#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# A LibreDWG (GNU, GPL-3.0) telepítése forrásból: a tervrajzok feldolgozása (pipeline/tervrajzok.py) a dwg2dxf
# programját hívja (DWG → DXF). Ubuntu 24.04-ben nincs csomagja. Rootként, egyszer (és új változatnál újra):
#   bash deploy/libredwg-telepites.sh
# A letöltött forrást a rögzített SHA-256 lenyomattal ellenőrizzük: csak pontosan ezt a kiadást fordítjuk le.
# A fordítás 4 magon kb. 15–30 perc.
set -euo pipefail

VALTOZAT=0.15
LENYOMAT=0be320387464f1ef272cd0fdfe89ef3cebe2f9e01de53371a98e4baf6e7784ac
CEL=/usr/local

if command -v dwg2dxf >/dev/null && dwg2dxf --version 2>&1 | grep -q "$VALTOZAT"; then
  echo "A LibreDWG $VALTOZAT már telepítve: $(command -v dwg2dxf)"
  exit 0
fi

apt-get install -y build-essential pkg-config xz-utils curl
MUNKA=$(mktemp -d)
trap 'rm -rf "$MUNKA"' EXIT
cd "$MUNKA"
curl -fsSLO "https://ftp.gnu.org/gnu/libredwg/libredwg-$VALTOZAT.tar.xz"
echo "$LENYOMAT  libredwg-$VALTOZAT.tar.xz" | sha256sum -c -
tar xf "libredwg-$VALTOZAT.tar.xz"
cd "libredwg-$VALTOZAT"
./configure --prefix="$CEL" --disable-bindings --disable-docs
make -j"$(nproc)"
make install
ldconfig
dwg2dxf --version
echo "Kész: $(command -v dwg2dxf)"
