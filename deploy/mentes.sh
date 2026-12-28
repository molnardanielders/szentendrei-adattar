#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Napi, titkosított mentés egy másik EU-országban lévő tárhelyre (restic).
# Mit ment: az adatigénylések nyilvántartását és levelezését, a szakértői jelentkezéseket (data/adatigenyles),
# az MI-kereső költségnyilvántartását (data/kerdes/keret.sqlite), az adattárat (data/adattar.sqlite) és a letöltött
# eredeti dokumentumok saját archívumát (data/archiv: a város és a városi cégek PDF-jei, minden változatukkal, a mellékletekkel és az ülésanyagokkal együtt) a forrásfigyelő állapotát (data/figyelo) és az elérhetőség-figyelő naplóját (data/elerhetoseg: mikor tűnt el egy
# fájl a forrásnál – bizonyíték).
# Hová: Hetzner Storage Box (Falkenstein, Németország), SFTP-n; beállítás: deploy/mentes-beallitas.sh.
# A kód és a nyilvános adat a GitHubon is megvan, azt innen nem kell menteni.
# A titkosítás a szerveren történik: a mentési tárhely szolgáltatója a tartalmat nem látja.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${MENTES_REPO:?Hiányzik a MENTES_REPO (pl. sftp:mentes:./szentendrei, lásd deploy/mentes-beallitas.sh) az /etc/szentendrei/env fájlból}"
: "${RESTIC_PASSWORD:?Hiányzik a RESTIC_PASSWORD az /etc/szentendrei/env fájlból}"
export RESTIC_REPOSITORY="$MENTES_REPO" RESTIC_PASSWORD

mkdir -p logs
NAPLO="logs/mentes-$(date +%F).log"
exec >>"$NAPLO" 2>&1
echo "=== $(date -Is) mentés indul ==="

# Ha a mentés bármiért megáll, e-mail-riasztás megy a napló végével (nincs csendes hiba).
riaszt() {
  kod=$?
  if [ "$kod" -ne 0 ]; then
    echo "=== $(date -Is) HIBA (kilépési kód: $kod) ==="
    .venv/bin/python -m pipeline.riasztas "[szentendrei.hu] A napi mentés nem sikerült (kód: $kod)" "$NAPLO" || true
  fi
}
trap riaszt EXIT

restic cat config >/dev/null 2>&1 || restic init

# Az SQLite-fájlokról konzisztens másolat készül, a futó API zavarása nélkül.
TMP=data/mentes-tmp
rm -rf "$TMP" && mkdir -p "$TMP"
for db in data/adatigenyles/allapot.sqlite data/kerdes/keret.sqlite data/adattar.sqlite data/fiokok/javitasok.sqlite; do  # a fiókok: a fotók nem (30 napos, átmeneti)
  [ -f "$db" ] && sqlite3 "$db" ".backup '$TMP/$(basename "$db")'"
done

mkdir -p data/figyelo data/elerhetoseg data/ugyintezes data/kozlekedes data/tajekoztatok  # a figyelők állapota; az első futás előtt még nincs meg
[ -f data/rejtett.json ] || echo "{}" > data/rejtett.json  # az elrejtett dokumentumok listája (pipeline/rejtes.py)
for f in data/karanten.json data/karanten-allapot.json; do [ -f $f ] || echo "{}" > $f; done  # karantén (pipeline/karanten.py)
restic backup "$TMP" data/adatigenyles data/archiv data/figyelo data/elerhetoseg data/ugyintezes data/kozlekedes data/tajekoztatok data/rejtett.json data/karanten.json data/karanten-allapot.json --exclude 'data/adatigenyles/allapot.sqlite' --tag napi
# Csoportosítás gép és címke szerint (nem a mappák listája szerint), hogy egy új mappa felvétele után a régi mentések
# is a megőrzési szabály alá essenek.
restic forget --group-by host,tags --keep-daily 14 --keep-weekly 8 --keep-monthly 12 --prune
rm -rf "$TMP"

# Havonta egyszer ellenőrizzük, hogy a mentés vissza is olvasható.
if [ "$(date +%d)" = "01" ]; then restic check --read-data-subset=5%; fi
echo "=== $(date -Is) kész ==="
