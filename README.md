# szentendrei.hu – adattár

> Ami nyilvános, az kereshető.

Független, állampolgári kezdeményezés: Szentendre nyilvános önkormányzati adatait gyűjti össze naponta,
és teszi kereshetővé weboldalon és nyílt API-n. **Nem az önkormányzat oldala.**

## Dokumentáció

- `docs/forrasok.md` – forrás-adatlapok: minden bekötött forrás honnan jön, hogyan frissül, mik az ismert hiányai
- `docs/adatigenyles.md` – automatikus közérdekű adatigénylés
- `docs/mi-modellvalasztas.md` – melyik MI válaszol, és miért (mérés, eredmények, döntés)
- `docs/app.md` – a szentendrei API webapp (`/app/`): javítási feladatok séta közben, a legközelebbi először
- `docs/utcalap.md` – hogyan tudja meg az MI-kereső, mit tudunk egy utcáról (források, fókusz, visszakérdezés, új forrás bekötése)
- `CLAUDE.md` – munkautasítások Claude Code-nak

## Hogyan működik

```
04:30  systemd időzítő
  │
  ├─ pipeline/rendeletek.py   rendeletlista letöltése (szentendre.hu)      → adatok/rendeletek/<év>.json
  ├─ pipeline/szovegek.py     PDF-ek letöltése (Nextcloud), szövegkinyerés → adatok/szoveg/<id>.txt
  ├─ pipeline/epites.py       SQLite + keresőindex, statikus API           → data/adattar.sqlite, adatok/api/v1/
  └─ deploy/napi-futas.sh     commit és push a szentendrei-adatok tárolóba → logs/, adatok/futasok/

Caddy (HTTPS) ── site/                    weboldal (kódtároló)
              ├─ /srv/szentendrei/adatok  statikus API (adattároló)
              └─ 127.0.0.1:8000           api/app.py: /api/v1/kereses, /api/v1/kerdes

Tízpercenként: deploy/frissites.sh – ha a GitHubon új vX.Y.Z címke van, átáll rá; hiba esetén vissza az előzőre.
```

Két tároló van: a kód ([szentendrei-adattar](https://github.com/molnardanielders/szentendrei-adattar)) és a nyilvános
adat ([szentendrei-adatok](https://github.com/molnardanielders/szentendrei-adatok)), amelyet csak a szerver ír
(`SZENTENDREI_ADATOK`, alapból helyben `./adatok`). A belső munkaadat (gyorsítótár, SQLite, adatigénylések) a `data/`
mappában marad, és nem kerül gitbe.

Minden adatváltozás egy git-commit az adattárolóban, így bármelyik napi állapot visszakereshető: mikor jelent meg egy rendelet,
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
6. **Mentés másik EU-országba:** Hetzner Storage Box BX11 (Falkenstein, Németország), a Console-ban bekapcsolt SSH-hozzáféréssel. Rootként: `bash deploy/mentes-beallitas.sh u123456` (a tárhely felhasználónevével; egyszer a tárhely jelszavát kéri, és kiírja a mentés jelszavát – ezt jelszókezelőben is őrizd meg, nélküle a mentés nem állítható vissza), majd `systemctl start szentendrei-mentes.service` és `systemctl enable --now szentendrei-mentes.timer`.

A telepítő a végén lefuttatja a `deploy/adattarolo-beallitas.sh` szkriptet: ez kulcsot készít, amelyet a
`szentendrei-adatok` tárolóban telepítési kulcsként (deploy key, írási joggal) kell felvenni, majd bekapcsolja az
automatikus frissítést. Új kiadás: `git tag vX.Y.Z && git push --tags` – a szerver tíz percen belül átáll rá.

## Helyi fejlesztés

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pipeline.napi            # teljes futás (kimenet: ./adatok)
python3 tools/oldalak.py           # a site/*.html lapok újraépítése
pip install -r requirements-dev.txt && python -m pytest -q   # tesztek
uvicorn api.app:app --reload       # API: http://127.0.0.1:8000/api/v1/docs
```

## Napló és ellenőrzés a szerveren

```bash
systemctl list-timers 'szentendrei-*'           # mikor fut legközelebb
tail -n 50 /srv/szentendrei/repo/logs/$(date +%F).log
cat /srv/szentendrei/adatok/futasok/$(date -u +%F).json
tail -n 20 /srv/szentendrei/repo/logs/frissites.log   # automatikus frissítések
journalctl -u szentendrei-api -n 50
```

## Adatvédelem

- A chat kérdéseit nem naplózzuk és nem tároljuk; a válasz elkészítéséhez a kérdés az MI-szolgáltatóhoz kerül.
- A webszerver-napló az IP-címet csonkolva, a keresett szót pedig egyáltalán nem tartalmazza, és 7 nap után törlődik.
- Nincs süti, nincs külső szkript vagy betűszolgáltató; a böngésző csak a választott megjelenést jegyzi meg.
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
