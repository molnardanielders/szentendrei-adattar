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

## Fotó a javaslathoz

*2026. december 20. Kikapcsolva érkezik: a szerveren a `JAVASLAT_KEP=1` sor kapcsolja be az `/etc/szentendrei/env`
fájlban (utána `systemctl restart szentendrei-api`). Nyilvános bekapcsolás előtt jogi átnézés kell.*

- A kártyán „Fotót készítek” (kamera) és „Galériából”, feladatonként legfeljebb 3 kép. Csak fotó is elég válasznak.
- **Kitakarás:** a gomb után az ujjal áthúzott téglalap elhomályosodik (pixelezés); „Visszavonás”, „Törlés”.
- Küldés előtt kötelező megerősíteni: nincs a képen felismerhető ember vagy rendszám (vagy kitakarta), és
  hozzájárul a felhasználáshoz.
- **A telefon** a hosszabb oldalt 1600 képpontra kicsinyíti, és JPEG-ként újrakódolja: a helyadat (EXIF) így nem
  megy át. **A szerver** (`kep_feldolgoz`) ellenőrzi (JPEG, PNG vagy WebP, legfeljebb 2,5 MB), még egyszer
  metaadat nélkül újrakódolja, és e-mail-mellékletként (`foto-1.jpg` …) továbbítja; nem tárolja.
- A levél emlékeztet: a fotót a javaslat feldolgozása után törölni kell, legfeljebb 30 napon belül. Ezt az
  adatkezelési tájékoztató ígéri.
- Net nélkül a fotós javaslat is a várólistára kerül; ha nem fér el a telefon tárhelyén, az app szól, és nem teszi el.
- A webapp a `GET /api/v1/javaslat` válaszából tudja, kínálhat-e fotót (`{"kep": true, "kep_db": 3, "kep_oldal": 1600}`).

## Adatvédelem

- A látogató helyét **csak a telefon** használja: letölti a teljes feladatlistát, és maga számolja a távolságot. A
  helyet nem küldjük el sehova. A térképen jelölt pontot csak akkor kapjuk meg, ha a látogató megjelöli és elküldi.
- A beküldés ugyanaz, mint a Javítás oldalon: `POST /api/v1/javaslat`, a szerver e-mailben továbbítja, nem tárolja.
  A levél jelzi, hogy az appból jött (`honnan: "app"`).
- A telefon megjegyzi (localStorage), mely feladatokat végezte el vagy hagyta ki, és a még el nem ment javaslatokat
  (ha választ kért, az e-mail-címmel együtt, az elküldésig). Az adatkezelési tájékoztató két új sorban írja le.
- Külső szolgáltató nincs: a térképalap a saját `terkepalap.json` (OpenStreetMap-adat), a betűk és a Leaflet a
  saját szerverről jönnek.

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

- A fotó nyilvános bekapcsolása a jogi átnézés után.
- A Javítás oldal is a `feladatok.json`-ból dolgozhat (egy helyen a kérdések és a válaszlehetőségek).
- Ha kell a Play Áruház: a kész webapp csomagolható (TWA), újraírás nélkül.
