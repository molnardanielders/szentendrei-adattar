#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Napi futás: adatfrissítés, majd verziózott mentés gitbe. A systemd időzítő hívja.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs
NAPLO="logs/$(date +%F).log"
exec >>"$NAPLO" 2>&1
echo "=== $(date -Is) napi futás indul ==="

# shellcheck disable=SC1091
source .venv/bin/activate
python -m pipeline.napi

# Csak valódi adatváltozás esetén keletkezik commit (a meta.json is csak ilyenkor változik).
git add data/rendeletek data/szoveg site/api
if ! git diff --cached --quiet; then
  git add data/futasok
  UJ=$(python -c "import json,sys; d=json.load(open('data/futasok/$(date -u +%F).json')); r=d['lepesek'].get('rendeletek',{}); print(len(r.get('uj',[])))" 2>/dev/null || echo "?")
  git commit -q -m "adat: napi frissítés $(date +%F) (+${UJ} új rendelet)"
  # Az adatot csak a külön adattárolóba toljuk (remote neve: adatok); a kódtárolóba soha.
  if git remote get-url adatok >/dev/null 2>&1; then git push -q adatok HEAD:main || echo "A push nem sikerült (adatok)."; fi
  echo "Változás mentve gitbe."
else
  # A futás naplója akkor is megmarad, ha az adat nem változott.
  git add data/futasok && git commit -q -m "futás: $(date +%F), nincs adatváltozás" || true
fi

# Régi naplófájlok törlése (90 nap).
find logs -name '*.log' -mtime +90 -delete
echo "=== $(date -Is) kész ==="
