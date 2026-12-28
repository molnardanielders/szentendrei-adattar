#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Egyszeri szerverbeállítás friss Ubuntu 24.04 VPS-en (RackForest, Budapest), rootként futtatva:
#   REPO_URL=https://github.com/molnardanielders/szentendrei-adattar.git bash telepites.sh
set -euo pipefail
: "${REPO_URL:?Add meg a REPO_URL változót (a git tároló címe).}"

apt-get update && apt-get -y upgrade
apt-get install -y git python3-venv python3-pip ufw unattended-upgrades fail2ban restic sqlite3 antiword tesseract-ocr tesseract-ocr-hun poppler-utils \
  debian-keyring debian-archive-keyring apt-transport-https curl gpg

# Automatikus biztonsági frissítések
dpkg-reconfigure -f noninteractive unattended-upgrades

# Tűzfal: csak SSH és web
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw --force enable

# Caddy (hivatalos csomagtároló)
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
apt-get update && apt-get install -y caddy

# Szolgáltatásfelhasználó és kód
id szentendrei >/dev/null 2>&1 || useradd --system --create-home --home-dir /srv/szentendrei --shell /bin/bash szentendrei
chmod 755 /srv/szentendrei  # a Caddy is olvashassa a site/ mappát
sudo -u szentendrei git clone "$REPO_URL" /srv/szentendrei/repo
cd /srv/szentendrei/repo
sudo -u szentendrei python3 -m venv .venv
sudo -u szentendrei .venv/bin/pip install -r requirements.txt
bash deploy/libredwg-telepites.sh  # DWG → DXF a tervrajzokhoz (forrásból, ellenőrzött lenyomattal)
sudo -u szentendrei git config user.name "szentendrei.hu adatrobot"
sudo -u szentendrei git config user.email "adat@szentendrei.hu"
sudo -u szentendrei mkdir -p data/adatigenyles data/kerdes data/fiokok/fotok  # az API szolgáltatásfájlja írási jogot ad rájuk

# Titkok (az API-kulcs ide kerül, a gitbe soha)
mkdir -p /etc/szentendrei
if [ ! -f /etc/szentendrei/env ]; then
  printf 'SZENTENDREI_ADATOK=/srv/szentendrei/adatok\nANTHROPIC_API_KEY=\nANTHROPIC_MODEL=claude-haiku-5-5\nKERDES_MODELLEK=haiku,sonnet,mistral\nKERDES_NYILVANOS=0\nMISTRAL_API_KEY=\nMISTRAL_MODEL=mistral-large-4-0\nKERDES_LIMIT_PER_PERC=6\nKERDES_LIMIT_PER_NAP=40\nKERDES_HAVI_KERET_USD=100\nKERDES_NAPI_KERET_USD=5\n# adatigenyles (docs/adatigenyles.md)\nAI_EMAIL=adatigenyles@szentendrei.hu\nAI_SMTP_HOST=\nAI_SMTP_PORT=465\nAI_SMTP_USER=\nAI_SMTP_PASS=\nAI_IMAP_HOST=\nAI_IMAP_USER=\nAI_IMAP_PASS=\nAI_KULDES=0\n# mentés másik EU-országba (deploy/mentes.sh)\nMENTES_REPO=\nRESTIC_PASSWORD=\n# riasztás nekünk (pipeline/riasztas.py); SMTP: RIASZTAS_SMTP_*, különben az AI_SMTP_*\nRIASZTAS_CIMZETT=\nRIASZTAS_KULDES=0\n' > /etc/szentendrei/env
fi
chown root:szentendrei /etc/szentendrei/env && chmod 640 /etc/szentendrei/env

# systemd egységek és Caddy
cp deploy/szentendrei-*.service deploy/szentendrei-*.timer /etc/systemd/system/
cp deploy/Caddyfile /etc/caddy/Caddyfile
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy
systemctl daemon-reload
systemctl enable --now szentendrei-api.service szentendrei-napi.timer szentendrei-idojaras.timer
# Az adatigénylés időzítője csak a postafiók beállítása után: systemctl enable --now szentendrei-adatigenyles.timer
# A mentés időzítője a MENTES_REPO és a RESTIC_PASSWORD beállítása után: systemctl enable --now szentendrei-mentes.timer
systemctl reload caddy

# A nyilvános adattároló (szentendrei-adatok) bekötése, automatikus frissítés címkére és első napi futás.
bash deploy/adattarolo-beallitas.sh

echo
echo "Kész. Hátralévő teendők:"
echo " 1. A DNS-ben a szentendrei.hu és www.szentendrei.hu A/AAAA rekordja mutasson erre a szerverre."
echo " 2. Írd be az API-kulcsot: nano /etc/szentendrei/env, majd: systemctl restart szentendrei-api"
echo " 3. Mentés: töltsd ki a MENTES_REPO és RESTIC_PASSWORD sort, a jelszót egy jelszókezelőben is őrizd meg, majd: systemctl enable --now szentendrei-mentes.timer"
echo " 4. Ellenőrzés: systemctl list-timers 'szentendrei-*'; journalctl -u szentendrei-api; tail logs/frissites.log"
