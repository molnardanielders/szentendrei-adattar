#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Napi futás: adatfrissítés, majd verziózott mentés a külön adattárolóba (szentendrei-adatok).
# A systemd időzítő hívja. A kódtárolóba soha nem commitol.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs
NAPLO="logs/$(date +%F).log"
exec >>"$NAPLO" 2>&1
echo "=== $(date -Is) napi futás indul ==="

ADATOK="${SZENTENDREI_ADATOK:-$PWD/adatok}"
export SZENTENDREI_ADATOK="$ADATOK"
if [ ! -d "$ADATOK/.git" ]; then
  echo "Nincs adattároló itt: $ADATOK (lásd deploy/adattarolo-beallitas.sh)."
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate
SIKER=0
python -m pipeline.napi || SIKER=$?

cd "$ADATOK"
# Csak valódi adatváltozás esetén keletkezik adat-commit (a meta.json is csak ilyenkor változik).
# Az api/v1/ellenorzes.json (mikor néztük meg a forrásoldalakat) naponta változik, ezért nem számít adatváltozásnak.
# Az ülésanyagok szövege (kb. 1 GB, sok ezer fájl) nem kerül a gitbe: az archívumból bármikor újra előáll, és így egy
# elrejtett (személyesadat-jelzés miatt levett) dokumentum szövege sem marad meg a nyilvános git-történetben.
git add -A rendeletek hatarozatok tervezetek hatalyos cegdokumentumok figyelo ulesanyagok ulesdokumentumok szervezetek szoveg api \
  ':!api/v1/ellenorzes.json' ':!api/v1/idojaras.json' ':!szoveg/ules-*' ':!api/v1/ulesdokumentumok/*' 2>/dev/null || true
if ! git diff --cached --quiet; then
  git add -A futasok api/v1/ellenorzes.json 2>/dev/null || true
  UJ=$(python3 -c "import json; d=json.load(open('futasok/$(date -u +%F).json')); r=d['lepesek'].get('rendeletek',{}); print(len(r.get('uj',[])))" 2>/dev/null || echo "?")
  git commit -q -m "adat: napi frissítés $(date +%F) (+${UJ} új rendelet)"
  echo "Adatváltozás mentve."
else
  # A futás gépi naplója akkor is megmarad, ha az adat nem változott.
  git add -A futasok api/v1/ellenorzes.json 2>/dev/null; { git diff --cached --quiet || git commit -q -m "futás: $(date +%F), nincs adatváltozás"; }
fi
# Feltöltés a GitHubra (a telepítési kulcs csak ehhez a tárolóhoz ad írási jogot).
git push -q origin HEAD:main || echo "A feltöltés nem sikerült (szentendrei-adatok); a következő futás újrapróbálja."
# Kiegészítő tükör az EU-ban (Codeberg), ha be van állítva: git remote add codeberg git@codeberg.org:<fiók>/szentendrei-adatok.git
if git remote | grep -qx codeberg; then
  git push -q codeberg HEAD:main || echo "A Codeberg-tükör frissítése nem sikerült; a következő futás újrapróbálja."
fi
cd - >/dev/null

# Régi naplófájlok törlése (90 nap).
find logs -name '*.log' -mtime +90 -delete
echo "=== $(date -Is) kész (kilépési kód: $SIKER) ==="
exit "$SIKER"
