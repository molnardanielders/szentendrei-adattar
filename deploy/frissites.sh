#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Automatikus frissítés címkére. A szentendrei-frissites.timer tízpercenként hívja, rootként.
# Ha a GitHubon új vX.Y.Z címke van: átáll rá, telepíti a függőségeket és a rendszerfájlokat, újraindítja az API-t,
# és ellenőrzi, hogy válaszol. Ha bármi hibázik, visszaáll az előző címkére.
# Kézi futtatás: systemctl start szentendrei-frissites.service; napló: /srv/szentendrei/repo/logs/frissites.log
set -euo pipefail

# Az egész szkript egy függvényben van: a bash így előre beolvassa, és a git checkout nem írja át futás közben.
main() {
  local REPO=/srv/szentendrei/repo
  local SU="sudo -u szentendrei"
  cd "$REPO"
  mkdir -p logs && chown szentendrei:szentendrei logs
  exec >>logs/frissites.log 2>&1

  $SU git fetch -q --tags --prune --prune-tags origin
  local UJ REGI
  UJ=$($SU git tag -l 'v[0-9]*' --sort=-v:refname | head -n1)
  REGI=$($SU git describe --tags --exact-match 2>/dev/null || echo "")
  [ -n "$UJ" ] || exit 0          # még nincs kiadás
  [ "$UJ" != "$REGI" ] || exit 0  # már a legújabbon vagyunk

  echo "=== $(date -Is) frissítés: ${REGI:-$($SU git rev-parse --short HEAD)} → $UJ ==="
  if telepit "$UJ"; then
    echo "Kész: $UJ fut."
  else
    echo "HIBA a(z) $UJ telepítésekor."
    if [ -n "$REGI" ]; then
      echo "Visszaállás: $REGI"
      telepit "$REGI" || echo "A visszaállás is hibázott – kézi beavatkozás kell!"
    else
      echo "Nincs előző címke, amire vissza lehetne állni – kézi beavatkozás kell!"
    fi
    exit 1
  fi
}

telepit() {
  local CEL=$1 SU="sudo -u szentendrei"
  $SU git checkout -q --force "$CEL" || return 1
  $SU .venv/bin/pip install -q -r requirements.txt || return 1
  # Rendszerfájlok: systemd-egységek és Caddy (csak ellenőrzött beállítással).
  cp deploy/szentendrei-*.service deploy/szentendrei-*.timer /etc/systemd/system/ || return 1
  systemctl daemon-reload || return 1
  if ! cmp -s deploy/Caddyfile /etc/caddy/Caddyfile; then
    caddy validate --config deploy/Caddyfile --adapter caddyfile >/dev/null || return 1
    cp deploy/Caddyfile /etc/caddy/Caddyfile && systemctl reload caddy || return 1
  fi
  systemctl restart szentendrei-api || return 1
  # Az API-nak 30 másodpercen belül válaszolnia kell.
  local i
  for i in $(seq 1 15); do
    curl -fsS -o /dev/null "http://127.0.0.1:8000/api/v1/kereses?q=rendelet" && return 0
    sleep 2
  done
  return 1
}

main "$@"
