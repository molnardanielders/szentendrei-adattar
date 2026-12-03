# szentendrei.hu – adattár

> Ami nyilvános, az kereshető.

Független, állampolgári kezdeményezés: Szentendre nyilvános önkormányzati adatait gyűjti össze naponta,
és teszi kereshetővé weboldalon és nyílt API-n. **Nem az önkormányzat oldala.**

## Dokumentáció

- `docs/adatigenyles.md` – automatikus közérdekű adatigénylés
- `CLAUDE.md` – munkautasítások Claude Code-nak

## Hogyan működik

```
04:30  systemd időzítő
  │
  ├─ pipeline/rendeletek.py   rendeletlista letöltése (szentendre.hu)      → data/rendeletek/<év>.json
  ├─ pipeline/szovegek.py     PDF-ek letöltése (Nextcloud), szövegkinyerés → data/szoveg/<id>.txt
  ├─ pipeline/epites.py       SQLite + keresőindex, statikus API           → data/adattar.sqlite, site/api/v1/
  └─ deploy/napi-futas.sh     git commit, ha változott az adat; napló      → logs/, data/futasok/

Caddy (HTTPS) ── site/            weboldal és statikus API
              └─ 127.0.0.1:8000   api/app.py: /api/v1/kereses, /api/v1/kerdes
```

Minden adatváltozás egy git-commit, így bármelyik napi állapot visszakereshető: mikor jelent meg egy rendelet,
mikor változott egy link. Egy futás hibája nem rontja el az adattárat: üres vagy hibás letöltésnél a futás leáll,
és az előző állapot marad érvényben.

## Telepítés (RackForest VPS, Ubuntu 24.04)

1. Rendelj egy Linux SSD VPS 4 csomagot a RackForestnél (2 mag, 4 GB RAM, 40 GB SSD; Budapest), előtelepített Ubuntu 24.04-gyel és SSH-kulccsal.
2. Töltsd fel ezt a mappát egy git tárolóba (GitHub: molnardanielders/szentendrei-adattar).
3. A szerveren rootként:
   ```bash
   curl -O <a telepites.sh nyers URL-je>
   REPO_URL=https://github.com/molnardanielders/szentendrei-adattar.git bash telepites.sh
   ```
4. A domainszolgáltatónál állítsd a `szentendrei.hu` és `www.szentendrei.hu` A (és AAAA) rekordját a szerver IP-címére.
5. Írd be az API-kulcsot az `/etc/szentendrei/env` fájlba, majd `systemctl restart szentendrei-api`.
6. **Mentés másik EU-országba:** rendelj egy kis SFTP-tárhelyet egy másik EU-országban, add meg az `/etc/szentendrei/env` fájlban a `MENTES_REPO` (pl. `sftp:felhasznalo@tarhely.example.eu:/szentendrei`) és a `RESTIC_PASSWORD` értékét, majd a `szentendrei` felhasználó SSH-kulcsát (`sudo -u szentendrei ssh-keygen -t ed25519`) add hozzá a mentési tárhelyhez, és `systemctl enable --now szentendrei-mentes.timer`. A jelszót egy jelszókezelőben is őrizd meg: nélküle a mentés nem állítható vissza.

Hogy a napi futás vissza is tudjon tölteni a git tárolóba, adj a szerveren a `szentendrei` felhasználónak
egy csak ehhez a tárolóhoz tartozó telepítési kulcsot (deploy key) írási joggal.

## Helyi fejlesztés

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pipeline.napi            # teljes futás
uvicorn api.app:app --reload       # API: http://127.0.0.1:8000/api/v1/docs
```

## Napló és ellenőrzés a szerveren

```bash
systemctl list-timers szentendrei-napi.timer     # mikor fut legközelebb
tail -n 50 /srv/szentendrei/repo/logs/$(date +%F).log
cat /srv/szentendrei/repo/data/futasok/$(date -u +%F).json
journalctl -u szentendrei-api -n 50
```

## Adatvédelem

- A chat kérdéseit nem naplózzuk és nem tároljuk; a válasz elkészítéséhez a kérdés az MI-szolgáltatóhoz kerül.
- A webszerver-napló az IP-címet csonkolva tartalmazza, és 7 nap után törlődik.
- Az ülésleiratokban a lakossági felszólalók név nélkül, szerepükkel jelennek meg (a leirat-feldolgozás következő verzió).

## Licenc

- **Kód:** [EUPL-1.2](LICENSE) – az Európai Unió nyílt forráskódú licence, az EU minden hivatalos nyelvén hiteles.
  Magyar szöveg: https://joinup.ec.europa.eu/sites/default/files/custom-page/attachment/eupl_v1.2_hu.pdf
- **Adatok:** [CC BY 4.0](LICENSE-DATA) – szabadon felhasználhatók a forrás megjelölésével
  („Forrás: szentendrei.hu adattár”, és az eredeti dokumentum hivatkozása).
- A jogszabályok és más hivatalos iratok szövege nem áll szerzői jogi védelem alatt (Szjt. 1. § (4) bek.);
  a licenc arra vonatkozik, amit a projekt hozzátesz: a rendezett adattár, a metaadatok, a kinyert szövegek, a leiratok.

## Következő lépések

- A demó felület átültetése a `site/` mappába, a `/api/v1/kerdes` végpontra kötve.
- Határozatok és testületi jegyzőkönyvek feldolgozása.
- Ülésvideók leirata (Whisper-alapú, a szerveren), a felszólalók anonimizálásával.
- OCR a szkennelt PDF-ekhez.
