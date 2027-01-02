# szentendrei API – javítás séta közben (webapp)

A [Javítás](https://szentendrei.hu/javitas) oldal feladatai telefonra szabva: kártyánként egy feladat, a látogatóhoz
legközelebbi először. Telepíthető webapp (PWA): Androidon a Chrome felajánlja a telepítést, iPhone-on a Safari
„Főképernyőhöz adás” menüje teszi a kezdőképernyőre. Play Áruház nem kell hozzá.

*Első változat: 2026. december 20. Cím: `https://szentendrei.hu/app/`. Egyelőre nem linkeljük a menüből, és a
keresők nem indexelik (`noindex`); próbaüzem.*

## Mit tud?

- **Kérek egy feladatot a közelemben:** a telefon a helye alapján a legközelebbi, még el nem végzett feladatot adja.
  A kártyán: mi a kérdés, hol szerepel a név (link a forrásra), térkép a jelöltekkel és a saját helyével, távolság és
  irány („Kb. 350 m-re, északkeletre”), és egy link, amely a telefon térképalkalmazásában nyitja meg a helyet.
- **Válasz:** egy lehetőség kiválasztása, a hely megjelölése a térképen (koppintással), megjegyzés; ha választ kér,
  e-mail-cím a hozzájárulással. „Beküldöm” vagy „Kihagyom”, utána „Következő a közelben”.
- **Lista:** az összes feladat, a legközelebbiek elöl (hely nélkül név szerint), szűrővel: hátralévők, mind,
  elvégzettek.
- **Számláló:** hány feladat vár, ebből mennyi egy kilométeren belül, és hány javaslatot küldött be erről a
  telefonról.
- **Net nélkül is:** az app az első megnyitás után net nélkül is elindul az utoljára letöltött feladatokkal és
  térképpel. A net nélkül beküldött javaslatot a telefon félreteszi, és elküldi, amint lesz kapcsolat (amikor az app
  nyitva van).
- A szentendrei.hu-n választott megjelenés (téma, betűméret) az appban is érvényes.

## Fiók, tárolt javítások, jóváhagyás, pontok (2026-12-28)

Kód: `api/fiok.py`, tesztek: `tests/test_fiok.py`. A funkció embereknek készül, nem gépeknek: nincs jelszó.

- **Belépés:** a Fiók lapon az e-mail-cím megadása; a levélben link (`/app/?belepes=…`) és egy 6 jegyű kód, 60 percig,
  egyszer használható. Belépés után 30 napig érvényes munkamenet (a token a telefonon). A kód iPhone miatt kell: ott
  a főképernyős app és a Safari külön tárol, a link a böngészőben nyílik meg. Korlát: IP-címenként óránként 6,
  e-mail-címenként óránként 3 belépő levél; kódból 5 próbálkozás.
- **Név:** alapból „Javító #123456”; átírható becenévre vagy a valódi névre (2–40 betű, e-mail-cím és link nélkül).
  Később a fórum modul is ezt használja.
- **Beküldés:** csak belépve, e-mail-cím nélkül: `POST /api/v1/javitas`. Böngészni belépés nélkül is lehet. Ha a beküldéskor
  derül ki, hogy be kell lépni, a kitöltött javítás (fotókkal együtt) a telefonon félrekerül (`szentendrei-app-piszkozat`,
  24 óra), és belépés után az app visszavisz a feladathoz, minden kitöltve. A javítás az adatbázisba kerül
  („ellenőrzésre vár”), az adminisztrátorok (`ADMIN_EMAILS`) értesítő levelet kapnak.
- **Jóváhagyás:** a webapp Jóváhagyás lapján (`#jovahagyas`, csak adminisztrátornak): válasz, leírás, jelölt pont,
  fotó a helyadattal; „Elfogadom” vagy „Elvetem”, megjegyzéssel a beküldőnek.
- **Elfogadás után:** a javítás név és e-mail nélkül bekerül a nyilvános `api/v1/emberi-javitasok.json` fájlba (az API a
  saját mappájába, `data/fiokok/` írja, mert a nyilvános adattárat nem írhatja; onnan a napi futás másolja ki). A
  névfeloldó (`pipeline/nevfeloldas.py`) emberi döntésként használja (a kézi döntési fájl az erősebb), a közterület
  oldala „Emberi javítás” szakaszban jelzi. Mindkettő a következő napi futással frissül.
- **Pontok, a befektetett munka szerint:** választás vagy pont a térképen 1, szöveges leírás (legalább 20 betű) 3,
  fotó 5; egy javításban összeadódnak (mind a három: 9). Csak az elfogadott javítás pontja számít; a pontokat csak a
  felhasználó látja (Fiók lap).

### Fotó és helyadat

- Feladatonként legfeljebb 3 kép, kamerából vagy galériából; ujjal kitakarható (pixelezés). Küldés előtt meg kell
  erősíteni, hogy nincs a képen felismerhető ember vagy rendszám.
- **A helyadat megmarad (2026-12-28-tól):** a telefon az eredeti fájlból kiolvassa a GPS-koordinátát és a készítés
  idejét (EXIF), és külön mezőben elküldi. A kép kicsinyítve, metaadat nélkül újrakódolva megy, a szerver még
  egyszer ellenőrzi és újrakódolja (`kep_feldolgoz`), és a `data/fiokok/fotok/` mappába menti.
- **A telefon helye a fotózáskor (2027-01-02-től):** a böngésző a kiválasztott fájlból gyakran kiveszi a helyadatot
  (iPhone Safari, újabb Android Chrome), a készítés idejét viszont meghagyja. Ha a fotó az app „Fotót készítek”
  gombjával készül, és nincs benne helyadat, az app a fotózás pillanatában lekérdezi a telefon helyét (ha a látogató
  engedélyezi, és ±100 m-nél pontosabb), és azt küldi el a fotó helyeként, `hely_forras: "telefon"` jelöléssel; a
  fájlból kiolvasott hely `"foto"`. A jóváhagyó felület és a fotó alatti szöveg megmondja, melyik. Ha egyik sincs, az
  app kéri, hogy a helyet a térképen jelölje meg.
- **Törlés:** a képfájl a döntés után, legkésőbb 30 nap múlva törlődik (`takarit`); a metaadat (helyadatos fotó
  volt, hol, mikor) megmarad, így később is értelmezhető: „koordinátával ellátott fotó, rajta a közterület táblája”.
- A fotó a `JAVASLAT_KEP=1` kapcsolóval érhető el (a webapp a `GET /api/v1/javaslat` válaszából tudja).

## Adatvédelem

- A látogató tartózkodási helyét **csak a telefon** használja (a legközelebbi feladathoz), a szerverre nem jut el.
  Kivétel: ha az app kamerájával fotóz, és a fotóban nincs helyadat, a fotózás pillanatának helyét a fotóval együtt
  elküldjük, a fotó helyeként (ezt a fotó alatt ki is írjuk). A fotó saját helyadata más: azt a felhasználó küldi el
  a fotóval, bizonyítékként.
- Tárolás: SQLite, `data/fiokok/javitasok.sqlite` (vagy `JAVITAS_ADAT`); a gitbe és a nyilvános adattárba soha nem
  kerül (`.gitignore`). A belépő linkből, a kódból és a munkamenetből csak a SHA-256 lenyomat.
- A nyilvános kivonatban nincs név és e-mail-cím. Az adatkezelési tájékoztató öt sora írja le a fiókot, a javítást,
  a fotót, a tartózkodási helyet és a telefonon tárolt adatokat.
- A régi, belépés nélküli `POST /api/v1/javaslat` (e-mailben, tárolás nélkül) megmaradt a korábbi app-példányok
  miatt; az új app már nem használja.

### Élesítés

```
ssh szh1 'echo "ADMIN_EMAILS=<a te címed>" | sudo tee -a /etc/szentendrei/env && cd /srv/szentendrei/repo && sudo -u szentendrei mkdir -p data/fiokok/fotok'   # egyszer
ssh szh1 'cd /srv/szentendrei/repo && sudo -u szentendrei git fetch origin main && sudo -u szentendrei git merge --ff-only origin/main && sudo caddy validate --config deploy/Caddyfile --adapter caddyfile && sudo cp deploy/Caddyfile /etc/caddy/Caddyfile && sudo systemctl reload caddy && sudo systemctl restart szentendrei-api'
```

A Caddy azért kell, mert az új végpontok (`/api/v1/javitas`, `/api/v1/fiok`, `/api/v1/admin/*`) az élő API-hoz mennek.

## Felépítés

| Fájl | Mi ez |
|---|---|
| `pipeline/feladatok.py` | A napi futás lépése: a parkolási tételekből (`parkolasi-zonak.json`) és a nem biztos közterületnevekből (`kozterulet-nevek.json`) egy kártyalista, `api/v1/feladatok.json`. Minden feladathoz pont: a fő jelölt közepe, a forrás szerinti környék, vagy a hasonló nevű utcák közepe. |
| `site/app/index.html` | Az app oldala: kezdőképernyő, feladat, lista (egy oldal, a hash szerint: `#f-<azonosító>`, `#lista`, így a telefon Vissza gombja működik). |
| `site/app/javito.js` | A működés: hely, legközelebbi feladat, térkép, beküldés, félretett javaslatok. |
| `site/app/sw.js` | Service worker: a héj (oldal, stílus, betűk, Leaflet) a telefonon marad; a feladatlista és a térképalap hálózatról, net nélkül a mentett. Új változatnál a `VALTOZAT` átírandó. |
| `site/app/manifest.webmanifest`, `ikon-*.png` | Név („szentendrei API”), ikon (Házsor), színek. |
| `site/app/app.css`, `tema.js` | Mobilos elrendezés; a választott téma betöltése villanás nélkül. |

A beküldési korlát óránként 12 javaslat (eddig 5), mert séta közben egy órában több feladat is elkészülhet.

## Kipróbálás

1. Telefonon: `https://szentendrei.hu/app/` → Chrome menü → „Alkalmazás telepítése” (vagy a lap alján megjelenő
   „Telepítés” gomb).
2. „Kérek egy feladatot a közelemben” → a helyengedély megadása.
3. A feladatlista a szerveren azonnal elkészíthető (a napi futás is elkészíti):

   ```
   ssh szh1 'cd /srv/szentendrei/repo && sudo -u szentendrei env SZENTENDREI_ADATOK=/srv/szentendrei/adatok .venv/bin/python -m pipeline.feladatok'
   ```

## Következő lépések

- Fiók törlése a felhasználó kérésére a webappból (most e-mailben kérhető).
- Fórum modul a felhasználónevekkel; a parkolási tételek emberi javításának jelzése a térképen.
- A Javítás oldal is a `feladatok.json`-ból dolgozhat (egy helyen a kérdések és a válaszlehetőségek).
- Ha kell a Play Áruház: a kész webapp csomagolható (TWA), újraírás nélkül.
