# szentendrei.hu – utasítások Claude Code-nak

Ez a szentendrei.hu projekt kódtárolója: nyílt API és weboldal, amelyen minden állampolgár hozzáférhet a nem titkos
önkormányzati és állami adatokhoz. Szlogen: „Ami nyilvános, az kereshető.” Első kísérleti terület: Szentendre.
Üzemeltető: Molnár Dániel Ders.

Mindig ezekből indulj ki:
- `README.md`, `CHANGELOG.md`, `docs/adatigenyles.md`
- A projekt belső kontextusa, naplója és a jóváhagyott demó felület a claude.ai-on, a projekt Claude Docjaiban van;
  ezek nem nyilvánosak, ezért nem kerülnek ebbe a tárolóba.

Nyelv: magyarul válaszolj, tömören és közérthetően. A kódban a meglévő magyar elnevezéseket kövesd.

## Verziókezelés és naplózás – minden munkamenetben kötelező

- Szemantikus verziózás: PATCH javítás, MINOR új funkció, MAJOR az API-t megtörő változás.
- Kódváltozásnál frissítsd a `VERSION` fájlt és a `CHANGELOG.md`-t.
- A döntéseket és a változásokat a claude.ai-on vezetett projektnapló rögzíti; ebben a tárolóban a `CHANGELOG.md` a nyilvános változásnapló.
- Kiadás = git címke (`vX.Y.Z`). A szerver csak címkére frissít, ezért címkét csak a felhasználó jóváhagyásával tegyél.
- Commit és push előtt mutasd meg, mi változik, és kérj jóváhagyást.

## Állandó elvek

- Minden oldalon jól látható jelzés: „Nem az önkormányzat oldala.” A design nem hasonlíthat a szentendre.hu-ra; a város címerét és hivatalos jelképeit nem használjuk.
- Minden válasz és adat mellett hivatkozás az eredeti forrásra.
- Tájékoztató oldalt (nyitvatartás, elérhetőség, menetrend, listák) csak bekötött forrással készítünk: minden adat naponta, gépi úton frissül a hivatalos forrásból, és ha a forrás nem frissül vagy megváltozik a szerkezete, a reggeli levél szól. Kézzel csak formázunk és kiegészítünk (csoportosítás, sorrend, magyarázó szöveg); változó adatot kézzel nem írunk be (2026-12-12). Ahol több megbízható forrás is közli ugyanazt, összevetjük őket; eltérésnél annak a forrásnak az adatát mutatjuk, amelyiké legutóbb változott (a látogató a nyitvatartást akarja tudni, nem összehasonlítani), és a reggeli levél szól. Egy magabiztos forrás is elég; a források számát az oldalon nem jelezzük (2026-12-12).
- Csak nyilvános, nem titkos adattal dolgozunk; letöltéskor udvariasan, a forrásszervert kímélve (saját User-Agent, szünet a kérések között).
- Személyes adatok: a közfeladatot ellátók neve közölhető, a lakossági felszólalóké nem (szerepükkel jelöljük őket). A chat kérdéseit nem naplózzuk és nem tároljuk.
- EU-s szolgáltatókat részesítünk előnyben (RackForest).
- Titok (API-kulcs, jelszó, telepítési kulcs) soha nem kerül a gitbe; a szerveren az `/etc/szentendrei/env` fájlban van.
- Jogi kérdésekben adj őszinte, tényszerű képet a kockázatokról, és jelezd, ha jogász átnézése kell.
- Tényeket, amelyek változhatnak (jogszabály, szolgáltatói feltételek, bírósági ügyek), keresd meg, mielőtt válaszolsz.
- Licenc: a kód EUPL-1.2 (`LICENSE`), az adatok CC BY 4.0 (`LICENSE-DATA`). Új forrásfájl elejére: `SPDX-License-Identifier: EUPL-1.2`.

## Arculat

Logó: Házsor. Betűk: Bricolage Grotesque (címek), Public Sans (szöveg). Színek: Művésztelep paletta, világos és sötét
változattal. Egyetlen 760 px-es tartalmi hasáb; fejlécben csak a logó, az „AI” gomb (vissza a címlapra, az AI-keresőhöz; 2026-12-13) és a „Megjelenés” menü (téma: automatikus, világos,
sötét, nagy kontraszt; betűméret; kocka mód), a menü a láblécben.

Megszólítás: **magázás** – az oldal minden szövege és az MI válaszai is (2026-12-06). Ez nyitott kérdés: ha kiderül,
hogy a tegezés lenne a jobb, az oldal szövegei (`tools/oldalak.py`, `site/app.js`, az API hibaüzenetei) és az MI
utasítása (`api/app.py`, `UTASITAS`) együtt állítandók át, hogy a kettő mindig egységes maradjon.

## A következő feladatok, ebben a sorrendben

1. ✅ (kód kész, szerveren `deploy/adattarolo-beallitas.sh`) **Két tároló a GitHubon.** A kód marad ebben a tárolóban (`szentendrei-adattar`); az adat (`data/rendeletek`, `data/szoveg`,
   `data/futasok`, `site/api/v1`) külön tárolóba kerül (`szentendrei-adatok`), amelyet csak a szerver ír. A napi futás
   oda commitol és pushol; a Caddy a statikus API-t onnan szolgálja ki.
2. ✅ (`deploy/frissites.sh`) **Automatikus frissítés címkére.** systemd időzítő tízpercenként: ha a GitHubon új `v*` címke van, `git checkout`
   a címkére, `pip install -r requirements.txt`, `systemctl restart szentendrei-api`, napló a `logs/` mappába;
   hiba esetén vissza az előző címkére.
3. ✅ (`tools/oldalak.py` → `site/`); MI-kereső kódja kész (Claude Haiku 5.5, havi 100 USD keret), élesítéshez API-kulcs kell. **Az első nyilvános oldal.** A jóváhagyott demó felülete (a claude.ai-on) kerüljön a `site/` mappába: az adatokat a
   `/api/v1/*.json` fájlokból olvassa, a chat a `POST /api/v1/kerdes` végpontot hívja, a letöltés sima böngészős
   letöltés legyen. A claude.ai-specifikus részek (`claude.use(...)`, beépített pillanatkép) kikerülnek.
4. **Adatigénylés (0.4.0):** a `pipeline/adatigenyles/` első változata kész és tesztelt, leírás: `docs/adatigenyles.md`.
   Élesítés előtt: postafiók és DNS, a levélsablonok jogi átnézése. Kimenő levél csak jóváhagyással.
   Ezután: webes jóváhagyó felület (/admin), az éles oldal Adatigénylések nézete a `site/api/v1/adatigenylesek*.json`-ból,
   dupla opt-in a szakértői jelentkezéshez.
5. A `VERSION` maradjon 0.3.0, amíg az első éles telepítés meg nem történik; utána `v0.3.0` címke.

## Telepítéshez a felhasználótól kell

RackForest Linux SSD VPS 4 (Ubuntu 24.04), GitHub-fiók és a két tároló, DNS A/AAAA rekord a szerverre, Anthropic API-kulcs, SFTP-mentési tárhely egy másik EU-országban.
A szerver beállítása: `deploy/telepites.sh`.
