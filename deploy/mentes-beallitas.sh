#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Egyszeri beállítás a napi mentéshez (Hetzner Storage Box, SFTP a 23-as porton). Rootként futtasd:
#   bash /srv/szentendrei/repo/deploy/mentes-beallitas.sh u123456
# ahol u123456 a Storage Box felhasználóneve (a Hetzner Console-ban látszik). Előtte a Console-ban kapcsold be
# az SSH-hozzáférést (SSH support); pár percbe telik, mire él. A szkript:
#   1. SSH-kulcsot készít a szentendrei felhasználónak (ha még nincs),
#   2. „mentes” néven bejegyzi a tárhelyet az SSH-beállításba, és elmenti a szerver ujjlenyomatát,
#   3. feltölti a kulcsot a tárhelyre (ehhez egyszer a Storage Box jelszavát kéri),
#   4. beírja az /etc/szentendrei/env fájlba a MENTES_REPO-t és egy véletlen RESTIC_PASSWORD-öt (ha még üres).
# A jelszót a végén kiírja: ezt egy jelszókezelőben is őrizd meg, nélküle a mentés nem állítható vissza.
set -euo pipefail
FELH=${1:?Add meg a Storage Box felhasználónevét, pl.: bash deploy/mentes-beallitas.sh u123456}
GEP="$FELH.your-storagebox.de"
HAZ=/srv/szentendrei
ENV=/etc/szentendrei/env
SU="sudo -u szentendrei"

$SU mkdir -p "$HAZ/.ssh" && chmod 700 "$HAZ/.ssh"
[ -f "$HAZ/.ssh/id_ed25519" ] || $SU ssh-keygen -q -t ed25519 -N "" -C "szentendrei-mentes" -f "$HAZ/.ssh/id_ed25519"

if ! grep -q "^Host mentes$" "$HAZ/.ssh/config" 2>/dev/null; then
  $SU tee -a "$HAZ/.ssh/config" >/dev/null <<KONF
Host mentes
  HostName $GEP
  User $FELH
  Port 23
  IdentityFile $HAZ/.ssh/id_ed25519
  ServerAliveInterval 60
KONF
  chmod 600 "$HAZ/.ssh/config"
fi
$SU sh -c "ssh-keyscan -p 23 -t ed25519 $GEP 2>/dev/null >> $HAZ/.ssh/known_hosts"

echo "A kulcs feltöltése a tárhelyre: most a Storage Box JELSZAVÁT kéri (csak ez az egy alkalom)."
# A Hetzner ajánlott módja: a meglévő kulcsokat nem törli (docs.hetzner.com/storage/storage-box/ssh-keys/add-ssh-keys)
$SU sh -c "ssh -p 23 $FELH@$GEP install-ssh-key < $HAZ/.ssh/id_ed25519.pub"
$SU ssh mentes ls >/dev/null && echo "Kapcsolat rendben, jelszó nélkül."

sed -i "s|^MENTES_REPO=.*|MENTES_REPO=sftp:mentes:./szentendrei|" "$ENV"
grep -q '^MENTES_REPO=' "$ENV" || echo "MENTES_REPO=sftp:mentes:./szentendrei" >> "$ENV"
if ! grep -q '^RESTIC_PASSWORD=.' "$ENV"; then
  JELSZO=$(openssl rand -base64 33 | tr -d '/+=' | cut -c1-40)
  sed -i "/^RESTIC_PASSWORD=/d" "$ENV" && echo "RESTIC_PASSWORD=$JELSZO" >> "$ENV"
  echo
  echo "=== A MENTÉS JELSZAVA – most másold be a jelszókezelődbe, aztán töröld a képernyőt (clear): ==="
  echo "$JELSZO"
  echo "==="
fi
echo "Következő: systemctl start szentendrei-mentes.service (első mentés), majd systemctl enable --now szentendrei-mentes.timer"
