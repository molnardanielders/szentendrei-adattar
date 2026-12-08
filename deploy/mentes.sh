#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Napi, titkosított mentés egy másik EU-országban lévő tárhelyre (restic).
# Mit ment: az adatigénylések nyilvántartását és levelezését, a szakértői jelentkezéseket (data/adatigenyles),
# az MI-kereső költségnyilvántartását (data/kerdes/keret.sqlite), az adattárat (data/adattar.sqlite) és a letöltött
# eredeti dokumentumok saját archívumát (data/archiv: a város és a városi cégek PDF-jei, minden változatukkal, a mellékletekkel és az ülésanyagokkal együtt) és a forrásfigyelő állapotát (data/figyelo).
# Hová: Hetzner Storage Box (Falkenstein, Németország), SFTP-n; beállítás: deploy/mentes-beallitas.sh.
# A kód és a nyilvános adat a GitHubon is megvan, azt innen nem kell menteni.
# A titkosítás a szerveren történik: a mentési tárhely szolgáltatója a tartalmat nem látja.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${MENTES_REPO:?Hiányzik a MENTES_REPO (pl. sftp:mentes:./szentendrei, lásd deploy/mentes-beallitas.sh) az /etc/szentendrei/env fájlból}"
: "${RESTIC_PASSWORD:?Hiányzik a RESTIC_PASSWORD az /etc/szentendrei/env fájlból}"
export RESTIC_REPOSITORY="$MENTES_REPO" RESTIC_PASSWORD

mkdir -p logs
exec >>"logs/mentes-$(date +%F).log" 2>&1
echo "=== $(date -Is) mentés indul ==="

restic cat config >/dev/null 2>&1 || restic init

# Az SQLite-fájlokról konzisztens másolat készül, a futó API zavarása nélkül.
TMP=data/mentes-tmp
rm -rf "$TMP" && mkdir -p "$TMP"
for db in data/adatigenyles/allapot.sqlite data/kerdes/keret.sqlite data/adattar.sqlite; do
  [ -f "$db" ] && sqlite3 "$db" ".backup '$TMP/$(basename "$db")'"
done

mkdir -p data/figyelo  # a forrásfigyelő állapota; az első futás előtt még nincs meg
[ -f data/rejtett.json ] || echo "{}" > data/rejtett.json  # az elrejtett dokumentumok listája (pipeline/rejtes.py)
restic backup "$TMP" data/adatigenyles data/archiv data/figyelo data/rejtett.json --exclude 'data/adatigenyles/allapot.sqlite' --tag napi
restic forget --keep-daily 14 --keep-weekly 8 --keep-monthly 12 --prune
rm -rf "$TMP"

# Havonta egyszer ellenőrizzük, hogy a mentés vissza is olvasható.
if [ "$(date +%d)" = "01" ]; then restic check --read-data-subset=5%; fi
echo "=== $(date -Is) kész ==="
