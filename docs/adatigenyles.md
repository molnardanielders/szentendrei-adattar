# Automatikus közérdekű adatigénylés

Állapot: első változat (0.4.0, fejlesztés alatt). Kód: `pipeline/adatigenyles/`.

## Cél

Minden közérdekű adat, ami létrejött, a közé. A rendszer szisztematikusan kikéri azt, ami nincs közzétéve,
nyilvántartja a választ, kéri a hiányzót, és jelzi, ha az adatot visszatartják vagy használhatatlan formában adják át.

## Működési elv: félautomata

A gép **megírja, nyilvántartja, figyeli és elemzi** a leveleket. **Ember hagyja jóvá**, ami kimegy: új igénylést,
hiánypótlást, emlékeztetőt, továbbítást. Ennek három oka van:

1. Az igénylő jogilag egy valós személy (Infotv.: név és elérhetőség kell). A nevében küldött leveleknek vállalhatónak kell lenniük.
2. Egy önmagát ismétlő gép nem visz közelebb az adathoz. A törvény a makacsság helyett más utat ad: NAIH-bejelentés és bírósági út.
3. A hivatal válaszát a gép félreértheti. Egy rossz automatikus levél rontja a projekt hitelességét.

## A folyamat

```
tervez ─► jóváhagyás ─► elküldve ──► válasz érkezik ──► elemzés + minőségvizsgálat + jelzések
                          │                                 │
                          │                                 ├─► teljesítve / részben / elutasítva / hosszabbítva
                          │                                 └─► követőlevél-tervezet (jóváhagyásra)
                          ▼
                   határidő lejárt ─► jelzés + emlékeztető-tervezet ─► (8 nap után) eszkaláció:
                                                                        NAIH-bejelentés tervezete, a bírósági
                                                                        út határidejével, emberi döntésre
```

Követőlevél-fajták, mindegyikből igénylésenként **legfeljebb egy**: `emlekezteto` (határidő lejárt; tényszerű, jogorvoslat említése nélkül, lásd lent), `formatum`
(szkennelt vagy rossz minőségű átadás, Infotv. 30. § (2)), `indokolas` (elutasítás jogalap nélkül), `hianyzo`
(pontok kimaradtak), `kezelo` (nem ők kezelik, de nem nevezik meg, ki), `honlap` (honlapra utalás pontos link nélkül).
Ha ezek után sincs eredmény, a következő lépés jogi, nem levél.

## Jelzések

### Visszatartás (pontozás; 5 pont felett: **fontos**)

| Esemény | Pont |
|---|---|
| A törvényi határidő válasz nélkül eltelt | 3 |
| Elutasítás jogalap megjelölése nélkül | 3 |
| Döntés-előkészítő jellegre hivatkozás, pedig a döntés megszületett | 3 |
| Elutasítás (részben vagy egészben) | 2 |
| „Nem mi kezeljük”, de nem nevezik meg, ki | 2 |
| Költségtérítés megállapítása | 2 |
| Ismételt pontosításkérés ugyanarra az igénylésre | 2 |
| Hosszabbítás | 1 |
| Honlapra utalás pontos link nélkül | 1 |
| Kimaradt pontok | 1 |

### Rossz minőségű átadás (egy 3 pontos jelzés önmagában **fontos**)

| Mérés | Pont |
|---|---|
| Gépelt, elektronikusan készült szöveg beszkennelve (OCR igazolja) | 3 |
| Nagyon alacsony felbontás (100 dpi alatt) | 3 |
| Képes PDF, kereshető szöveg nélkül | 2 |
| Képfájl dokumentum helyett | 2 |
| Jelszóval vagy korlátozással védett PDF | 2 |
| Táblázatot kértünk, PDF jött | 2 |
| Alacsony felbontás (150 dpi alatt) | 1 |

A gép **tényeket mér**, szándékot nem állapít meg. A „szándékosan rontott” minősítés emberi döntés, a jelzések
alapján. Minden levél kéri az eredeti elektronikus formátumot, így a szkennelt átadás eltérés a kért formától, és erre
a `formatum` követőlevél hivatkozik.

## Nyilvános oldal

A szentendrei.hu láblécében az **Adatigénylések** oldal mutatja az igényléseket, állapotukat, a jelzéseket és a levelezést
(`publikal` parancs → `site/api/v1/adatigenylesek.json` és `adatigenylesek/<azonosító>.json`).

- **Kimenő leveleink** azonnal nyilvánosak.
- **Bejövő levelek és kapott iratok** csak emberi átnézés után: `nyilvanos <igénylés> [--fajlokkal]`. A gépi kitakarás
  (nem hivatalos e-mail címek, telefonszámok) csak biztonsági háló: magánszemélyek nevét a gép nem ismeri fel megbízhatóan.
- A közfeladatot ellátók és a hivatal munkatársainak neve, hivatali szerepe közérdekből nyilvános, ezt nem takarjuk ki.

## Szakértői jelentkezés

Űrlap az Adatigénylések oldal alján → `POST /api/v1/szakerto`. A jelentkezés a nem nyilvános `szakerto` táblába kerül
(név, szervezet, e-mail, szakterület, bemutatkozás, a hozzájárulás időpontja), és csak jóváhagyás után kap anyagot:
`szakertok`, `szakerto-jovahagy <id>`, `szakerto-elutasit <id>`, `szakerto-torol <id>` (hozzájárulás visszavonása).
Robotok ellen: rejtett csapdamező és percenkénti korlát. Későbbi lépés: e-mailes megerősítés (dupla opt-in).

## Sürgetés a határidő után

A válasz elmaradása nem feltétlenül elzárkózás: az adatszolgáltatás gyakran elkészül, csak az elküldése marad el.
Egy másik projekt tapasztalata (Napenergia Plusz Program): a megküldött munkafüzet beágyazott időbélyege szerint a
kimutatás négy nappal a vállalt határidő előtt elkészült, a levél viszont csak a határidő után, a sürgetést követő napon érkezett.

Az emlékeztető ezért három elemre épül:
1. **Hivatkozás a szerv saját vállalására:** ha hosszabbított, a hosszabbító értesítésben megjelölt dátumra (a válaszelemző
   kiolvassa: `vallalt_datum`), különben a törvényi határidőre.
2. **A mulasztás tárgyszerű rögzítése, minősítés nélkül:** „a válasz nem érkezett meg hozzám”.
3. **Részleges teljesítés felajánlása:** a kész részeket előre, a többit a várható időpont megjelölésével.

A jogorvoslati utak (NAIH, bíróság) az első sürgetésben nem szerepelnek: azok a következő lépés eszközei
(eszkaláció, emberi döntésre).

## Metaadatok mint önálló információforrás

A kapott iratok beágyazott tulajdonságait a `metaadat.py` olvassa ki (PDF, xlsx, docx, pptx), és tényszerű
megfigyelésként rögzíti az ügy eseményei között (`megfigyeles`), pontozás nélkül:

- **Létrehozás és utolsó módosítás ideje:** mikor készült ténylegesen a kimutatás, és mennyi idő telt el a megküldésig
  (például: elkészült a határidő előtt, de csak utána érkezett).
- **Munkalapok, fejezetek:** mely kérdésekhez készült adatkör; ha egy kérdéshez nincs lap, az rendszerint egybevág azzal,
  hogy ilyen nyilvántartás nincs.
- **Előállító szoftver és verziója, dokumentumtárra utaló egyedi tulajdonságok:** a szervezeti folyamatra engednek következtetni.
- **Szerzői mező:** több dokumentum összevetésében érdekes (ugyanaz a név különböző ügyintézők leveleiben sablonalapú
  előállításra utal).
- **Elektronikus aláírás vagy aláírási mező:** a hitelesség kérdésében lehet releváns.

**Amit nem értelmezünk túl:** az üres szerzői mező nem jelent szándékos törlést; a létrehozási idő olykor a sablon
másolásáé; a módosítási idő minden mentéskor frissül; az időzónák miatt órás eltérés lehet (a rendszer UTC-re hozza,
ahol van időzóna-adat); és a metaadat nem bizonyít szándékot, csak a folyamat időbeli lefutását mutatja. A következtetések
a bizonyítható tényekre korlátozódnak.

## Igénylésfigyelő (tervezett: 2027. február–március)

Rendszeres adatigénylés arról, milyen témákban kértek a szentendreiek közérdekű adatot, és mi lett az eredmény.

- **Katalógustételek** (`tervezett` mezővel, addig a `tervez` parancs nem engedi): `igenylesek-nyilvantartasa` (az igénylések
  listája név nélkül, a meglévő iktatási adatokból), `elutasitasok-nyilvantartasa` (az Infotv. 30. § (3) szerinti nyilvántartás,
  amelyet a hivatal kötelezően vezet, és amelyről január 31-éig tájékoztatja a NAIH-ot), `kiadott-adatok` (igénylésre már
  kiadott, de közzé nem tett adatok, témánként).
- **Ritmus:** évente a teljes kép közvetlenül január 31. után, negyedévente rövid frissítés; minden kérés más időszakra szól.
- **Elvek:** az igénylők személye nem kell; új adat előállítását nem kérjük; a kiadott adatok újrakérése témánként, fontossági
  sorrendben, a heti korláton belül.
- **Felhívás a közzétételre:** ha egy kiadott adatot csak az igénylő kapott meg, előbb udvarias javaslat a proaktív közzétételre
  (új követőlevél-fajta, még elkészítendő); ha ez nem történik meg, kikérjük, és mi tesszük közzé.
- **Nézet:** „Igénylésfigyelő” az Adatigénylések oldalon (miről kérdeznek, mi lett kiadva, mi lett visszatartva, hol érhető el);
  ugyanez az adat a „Kérd ki!” keresőjének első lépése.

## Továbbítás szakértőknek

`tovabbit <igénylés> <szakértő> --szemelyes-adat-ellenorizve`. A szakértő a jóváhagyott jelentkezés száma, vagy egy kézzel
felvett bejegyzés a `szakertok.json` fájlban (nem kerül gitbe). A csomagban benne van az összefoglaló, a jelzések, az eseménytörténet és a kapott iratok.
A közérdekű adat szabadon terjeszthető, a benne maradt magánszemélyek személyes adata nem: ezért kell a kézi ellenőrzés.

## Korlátok, amelyeket a rendszer betart

- **Heti korlát:** alapból legfeljebb 3 új igénylés hetente (`konfig.json`). A Szentendrei Közös Önkormányzati Hivatal
  2022-ben egész évben 36 kérelmet kapott. Ha ennek sokszorosát küldjük, a hivatal költségtérítést állapíthat meg
  (Infotv. 29. § (3)), és a projekt is támadhatóvá válik.
- **Egy éven belül nem ismétlünk:** azonos adatkörre az igénylés megtagadható (Infotv. 29. § (1a)).
- **Döntés-előkészítő adatot csak a döntés után kérünk.**
- **Pontonként független kérdések,** pontonkénti elutasítást kérünk jogalappal.
- **Átláthatóság:** minden levél alján szerepel, hogy a szentendrei.hu rendszerével, az igénylő jóváhagyásával készült.

## Csatornák és címek (Szentendre)

- **Hivatal:** Szentendrei Közös Önkormányzati Hivatal, Jegyzői Iroda, `jegyzo@szentendre.hu`. A hivatal közzétételi
  listája szerint ez az illetékes cím. A válaszokat a jegyző nevében, PDF-mellékletként küldik. Első küldés előtt újra ellenőrizendő.
- **Kormányhivatal, építésügyi hatóság, önkormányzati cégek, MNV:** a címek ellenőrizendők, addig a rendszer nem tervez nekik igénylést.
- **Saját postafiók:** `adatigenyles@szentendrei.hu`, EU-s szolgáltatónál, IMAP/SMTP hozzáféréssel, SPF/DKIM/DMARC beállítással.
- **KiMitTud** (az Átlátszó platformja): a szentendrei hivatalnak ott 67 nyilvános igénylése van. Érdemes elolvasni őket,
  mielőtt ugyanazt kérnénk, és mérlegelni, hogy a mi igényléseink is nyilvánosak legyenek-e.

## A postafiók beállítása

1. **Szolgáltató:** EU-s levelezőszolgáltató, saját domain támogatással és IMAP/SMTP hozzáféréssel (például mailbox.org,
   Németország; vagy egy magyar tárhelyszolgáltató levelezése). A választás előtt nézd meg az aktuális feltételeket.
2. **Postafiók:** `adatigenyles@szentendrei.hu`, erős jelszóval, és ha a szolgáltató engedi, külön alkalmazásjelszóval a géphez.
3. **DNS a szentendrei.hu-hoz:** MX (a szolgáltató szerint), SPF (`v=spf1 include:<szolgáltató> -all`), DKIM (a szolgáltató
   adja), DMARC (`v=DMARC1; p=quarantine; rua=mailto:adatigenyles@szentendrei.hu`). Enélkül a hivatal levelezője spamnek nézheti a leveleket.
4. **Szerver:** a hozzáférés az `/etc/szentendrei/env` fájlba kerül (lent), majd `systemctl enable --now szentendrei-adatigenyles.timer`.
5. **Próba:** `AI_KULDES=0` mellett egy tervezet `.eml` fájlként készül; nézd át. Az első éles levél előtt küldj egyet saját magadnak.

## Webes jóváhagyó felület (terv)

A parancssori lépések böngészőből: `/admin`, a Caddy jelszavas védelme (basic auth) és csak HTTPS mögött.
- **Sor:** jóváhagyásra váró levelek, teljes szöveggel, Jóváhagyás / Szerkesztés / Elvetés gombbal.
- **Igénylések:** állapot, határidő, jelzések; Fontos-szűrő; az eseménytörténet.
- **Átnézés:** bejövő levelek és iratok, kitakarás jelöléssel, Közzététel gomb.
- **Új igénylés:** katalógusból választva, a heti korlát kijelzésével.
- **Szakértők:** jelentkezések jóváhagyása, törlése; Továbbítás gomb a fontos igényléseknél, a személyesadat-ellenőrzés jelölőnégyzetével.
Minden művelet ugyanazokat a függvényeket hívja, mint a parancssor, így a szabályok (korlátok, egyszeri követés) ott is érvényesek.

## Beállítás a szerveren

Az `/etc/szentendrei/env` fájlban:

```
AI_EMAIL=adatigenyles@szentendrei.hu
AI_SMTP_HOST=...   AI_SMTP_PORT=465   AI_SMTP_USER=...   AI_SMTP_PASS=...
AI_IMAP_HOST=...   AI_IMAP_USER=...   AI_IMAP_PASS=...
AI_KULDES=0        # 1 = éles küldés; 0 = a levelek .eml fájlként a data/adatigenyles/kimeno mappába kerülnek
```

Időzítő: a `szentendrei-adatigenyles.timer` félóránként lefuttatja a `beolvas` és az `ellenoriz` parancsot.
Az OCR-hez opcionális: `apt install tesseract-ocr tesseract-ocr-hun` és `pip install pytesseract`.

## Parancsok

```
python -m pipeline.adatigenyles katalogus
python -m pipeline.adatigenyles tervez testulet-szavazasi-naplo
python -m pipeline.adatigenyles sor
python -m pipeline.adatigenyles mutat 1
python -m pipeline.adatigenyles jovahagy 1
python -m pipeline.adatigenyles beolvas
python -m pipeline.adatigenyles ellenoriz
python -m pipeline.adatigenyles allapot
python -m pipeline.adatigenyles tovabbit SZH-2026-0001 pelda-szerkesztoseg --szemelyes-adat-ellenorizve
```

## Döntések (2026. október 31.)

- **Igénylő:** Molnár Dániel Ders. Később szervezet is szerepelhet az aláírásban (`konfig.json` → `igenylo.szervezet`,
  a nyilvántartásba vétel után); addig az igénylő a természetes személy marad, mert jogi személyiség
  nélküli csoport nem lehet fél egy esetleges perben.
- **A levelezés nyilvános**, a láblécben „Adatigénylések” oldallal.
- **Saját postafiók kell:** `adatigenyles@szentendrei.hu`.
- **Szakértők űrlapon jelentkeznek** a szentendrei.hu-n, jóváhagyás után kapnak anyagot.
- **Webes jóváhagyó felület készül** (terv fent).

## Nyitott kérdések

- Melyik EU-s levelezőszolgáltató?

A jogi minősítések általános tájékoztatók; éles indulás előtt jogász nézze át a levélsablonokat és a jelzések leírását.
