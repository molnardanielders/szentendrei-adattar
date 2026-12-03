#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Napi, titkosított mentés egy másik EU-országban lévő tárhelyre (restic).
# Mit ment: az adatigénylések nyilvántartását és levelezését (data/adatigenyles) és az adattárat (data/adattar.sqlite).
# A kód és a nyilvános adat a GitHubon is megvan, azt innen nem kell menteni.
# A titkosítás a szerveren történik: a mentési tárhely szolgáltatója a tartalmat nem látja.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${MENTES_REPO:?Hiányzik a MENTES_REPO (pl. sftp:felhasznalo@tarhely.example.eu:/szentendrei) az /etc/szentendrei/env fájlból}"
: "${RESTIC_PASSWORD:?Hiányzik a RESTIC_PASSWORD az /etc/szentendrei/env fájlból}"
export RESTIC_REPOSITORY="$MENTES_REPO" RESTIC_PASSWORD

mkdir -p logs
exec >>"logs/mentes-$(date +%F).log" 2>&1
echo "=== $(date -Is) mentés indul ==="

restic cat config >/dev/null 2>&1 || restic init

# Az SQLite-fájlokról konzisztens másolat készül, a futó API zavarása nélkül.
TMP=data/mentes-tmp
rm -rf "$TMP" && mkdir -p "$TMP"
for db in data/adatigenyles/allapot.sqlite data/adattar.sqlite; do
  [ -f "$db" ] && sqlite3 "$db" ".backup '$TMP/$(basename "$db")'"
done

restic backup "$TMP" data/adatigenyles --exclude 'data/adatigenyles/allapot.sqlite' --tag napi
restic forget --keep-daily 14 --keep-weekly 8 --keep-monthly 12 --prune
rm -rf "$TMP"

# Havonta egyszer ellenőrizzük, hogy a mentés vissza is olvasható.
if [ "$(date +%d)" = "01" ]; then restic check --read-data-subset=5%; fi
echo "=== $(date -Is) kész ==="
