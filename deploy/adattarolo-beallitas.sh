#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Egyszeri átállás: a nyilvános adat a külön szentendrei-adatok tárolóba kerül (/srv/szentendrei/adatok),
# a kódtároló klónja tiszta marad, és bekapcsol az automatikus frissítés címkére. Rootként futtatandó:
#   bash /srv/szentendrei/repo/deploy/adattarolo-beallitas.sh
set -euo pipefail
ADAT_REMOTE="git@github.com:molnardanielders/szentendrei-adatok.git"
HAZ=/srv/szentendrei
REPO=$HAZ/repo
ADATOK=$HAZ/adatok
KULCS=$HAZ/.ssh/adatok_ed25519
SU="sudo -u szentendrei"

# 1. Telepítési kulcs: csak ehhez az egy tárolóhoz ad írási jogot.
$SU mkdir -p $HAZ/.ssh && chmod 700 $HAZ/.ssh
[ -f $KULCS ] || $SU ssh-keygen -q -t ed25519 -N "" -C "szentendrei.hu adatrobot (szh1)" -f $KULCS
ssh-keyscan -t ed25519 github.com 2>/dev/null | $SU tee $HAZ/.ssh/known_hosts >/dev/null
echo
echo "Ezt a nyilvános kulcsot kell felvenni a GitHubon (szentendrei-adatok → Settings → Deploy keys → Add deploy key,"
echo "név: szh1 adatrobot, „Allow write access” bepipálva):"
echo
cat $KULCS.pub
echo
read -r -p "Ha felvetted, nyomj Entert… " _
SSHCMD="ssh -i $KULCS -o IdentitiesOnly=yes"
if ! $SU env GIT_SSH_COMMAND="$SSHCMD" git ls-remote "$ADAT_REMOTE" >/dev/null; then
  echo "A kulcs még nem működik – ellenőrizd a GitHubon, majd futtasd újra a szkriptet."; exit 1
fi

# 2. Az adattároló klónja; üres tárolónál az eddigi adat lesz a kezdő állapot.
if [ ! -d $ADATOK/.git ]; then
  if [ -n "$($SU env GIT_SSH_COMMAND="$SSHCMD" git ls-remote "$ADAT_REMOTE" refs/heads/main)" ]; then
    $SU env GIT_SSH_COMMAND="$SSHCMD" git clone -q "$ADAT_REMOTE" $ADATOK
  else
    $SU mkdir -p $ADATOK && cd $ADATOK && $SU git init -q -b main && $SU git remote add origin "$ADAT_REMOTE"
  fi
fi
cd $ADATOK
$SU git config core.sshCommand "$SSHCMD"
$SU git config user.name "szentendrei.hu adatrobot"
$SU git config user.email "adat@szentendrei.hu"
# Az eddigi adat átmásolása (meglévő fájlt nem ír felül; újrafuttatható).
for d in rendeletek szoveg futasok; do
  if [ -d $REPO/data/$d ]; then $SU mkdir -p $d && $SU cp -a --update=none $REPO/data/$d/. $d/; fi
done
if [ -d $REPO/site/api/v1 ]; then $SU mkdir -p api/v1 && $SU cp -a --update=none $REPO/site/api/v1/. api/v1/; fi
# README és licenc a kódtároló friss változatából (a helyi klón ekkor még régi lehet).
for f in README.md LICENSE; do
  [ -f $f ] || $SU git -C $REPO show origin/main:deploy/adatok/$f | $SU tee $f >/dev/null
done
$SU git add -A
$SU git diff --cached --quiet || $SU git commit -q -m "adat: kezdő állapot (átköltözés a kódtárolóból)"
$SU git push -q -u origin main
echo "Adattároló kész: $($SU git log --oneline -1)"

# 3. Beállítás az env fájlba.
grep -q '^SZENTENDREI_ADATOK=' /etc/szentendrei/env || echo "SZENTENDREI_ADATOK=$ADATOK" >> /etc/szentendrei/env

# 4. A kódtároló klónja tiszta lesz: a szerveren keletkezett helyi adat-commitok eldobása, a régi adatmásolat törlése.
cd $REPO
$SU git fetch -q --tags origin
$SU git checkout -q main
$SU git reset -q --hard origin/main
rm -rf data/rendeletek data/szoveg data/futasok site/api

# 5. Rendszerfájlok, majd próbafutás.
cp deploy/szentendrei-*.service deploy/szentendrei-*.timer /etc/systemd/system/
caddy validate --config deploy/Caddyfile --adapter caddyfile
cp deploy/Caddyfile /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl restart szentendrei-api
systemctl reload caddy
systemctl enable --now szentendrei-frissites.timer
echo "Próbafutás (pár perc)…"
systemctl start szentendrei-napi.service || true
tail -n 5 "logs/$(date +%F).log"
curl -fsS -o /dev/null -w "meta.json: %{http_code}\n" https://szentendrei.hu/api/v1/meta.json
curl -fsS -o /dev/null -w "kereses: %{http_code}\n" "https://szentendrei.hu/api/v1/kereses?q=parkolas"
echo "Kész."
