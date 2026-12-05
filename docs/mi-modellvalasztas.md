# Melyik MI válaszol? – a modellválasztás indoklása

A szentendrei.hu MI-keresője a város nyilvános dokumentumaiból válaszol, minden állítás mellett a forrással.
A választ egy nagy nyelvi modell fogalmazza meg. Ez a leírás azt rögzíti, hogyan választottuk ki a modellt,
milyen adatok alapján, és miért. A mérés bárki által megismételhető (lásd lent).

*Utoljára frissítve: 2026. december 5.*

## A döntés röviden

- **Az első nyilvános változatban a Claude Haiku 5.5 válaszol.** Mind a 18 próbakérdésre válaszolt,
  pontosan és forrásjelöléssel, kérdésenként kb. 0,3 cent költséggel.
- A **Claude Sonnet 5.5** lenne az ideális a gyorsasága miatt, de kérdésenként kb. 16-szor drágább; később
  választható modellként jöhet szóba.
- A **Claude Opus 5.5** a legalaposabb, de kérdésenként kb. 11 cent; bejelentkezett kutatóknak szánjuk.
- A **Mistral Large 4** (Mistral AI, Franciaország) az egyetlen jelölt, amelynél a feldolgozás az Európai Unióban
  marad. A kód támogatja, de a mérésben jóval lassabb volt, és egy kérdésre (szerverhiba miatt) nem válaszolt.

A modell beállítással cserélhető (`KERDES_MODELLEK`), a kód több modellt is felkínálhat a kérdezőmező alatt.

## Hogyan mértünk

- **18 hétköznapi kérdés** Szentendréről: parkolás, tűzijáték, távhő, költségvetés, állattartás, fakivágás,
  idegenforgalmi adó, közterület-használat, homlokzatszín, egészségterv, hulladék, civil támogatás,
  polgármesteri hatáskör, díszpolgári cím, rendelettervezetek véleményezése, zajos kerti gépek,
  gázbeszerzés, sírhely. A kérdések listája a `tools/mi_osszevetes.py` fájlban van.
- **Ugyanazok a dokumentumok minden modellnek:** a kulcsszavas kereső a kérdéshez legjobban illő legfeljebb
  8 dokumentumot választja ki, mindegyikből legfeljebb 9000 karakternyi releváns részt. A modellek
  párhuzamosan, ugyanazzal az utasítással kapták meg a kérdést.
- **Mért adatok:** hány kérdésre válaszolt, megszakadt-e a válasz, mennyi ideig tartott, mennyibe került
  (a szolgáltatók által visszaadott tokenszám és a nyilvános árlista alapján).
- **A tartalmat egyetlen ember ítélte meg** (lásd a korlátoknál): pontos-e az adat, stimmel-e a hivatkozott
  dokumentummal, érthető-e a magyar szöveg, következetes-e a magázás.

## Eredmények (2026. december 5.)

| Modell | Szolgáltató | Válaszolt | Megszakadt | Átlagidő | Egy válasz kb. | 100 USD-ből kb. |
|---|---|---|---|---|---|---|
| Claude Haiku 5.5 | Anthropic, USA | 18 / 18 | 0 | 10,0 mp | 0,3 cent | 31 000 kérdés |
| Claude Sonnet 5.5 | Anthropic, USA | 18 / 18 | 0 | 6,5 mp | 5,2 cent | 1 900 kérdés |
| Claude Opus 5.5 | Anthropic, USA | 18 / 18 | 0 | 11,4 mp | 11 cent | 900 kérdés |
| Mistral Large 4 | Mistral AI, Franciaország (EU-s végpont) | 17 / 18 | 0 | 27,0 mp | 2,0 cent | 5 000 kérdés |

A 18 kérdés teljes költsége a négy modellel együtt 3,32 USD volt.

**Ami közös volt:** a számokat, díjakat és határidőket mind a négy modell a dokumentumokkal egyezően adta meg,
kitalált adatot egyik sem írt, és ahol a dokumentumokban nem volt válasz, ezt kimondták, és megmondták,
hol lehet utánanézni.

### Példák

- **„Mennyi az idegenforgalmi adó?”** – Mind a négy modell: 500 Ft személyenként és vendégéjszakánként,
  a helyi adókról szóló 22/2024. (XI. 26.) rendelet alapján.
- **„Mennyibe kerül egy sírhely a köztemetőben?”** – Mind a négy modell: egyes sírhely 77 685 Ft + áfa
  25 évre, a temetőrendelet 1. melléklete szerint.
- **„Mennyibe kerül a parkolás a belvárosban?”** – Mindegyik helyesen adta meg a zónadíjakat
  (II. zóna 600 Ft/óra, III. zóna 780 Ft/óra). A Sonnet a legfrissebb, 31/2026-os rendeletet is felhozta
  (díjfizetés 9 és 20 óra között); ez jól mutatja, hogy a drágább modell néha teljesebb választ ad.

## Amit útközben tanultunk

- **Elég nagy részlet kell a dokumentumokból.** Az első mérésnél dokumentumonként csak 3500 karaktert
  adtunk át, és több válasz azt írta, hogy „a kivonatból hiányzik” – pedig az adat benne volt a rendeletben.
  9000 karakterrel ugyanezekre a kérdésekre már pontos válasz jött.
- **A modellek válasz előtt „gondolkodnak”, és ez is a tokenkeretből fogy.** Túl szűk kerettel (900 token)
  több válasz üres maradt vagy megszakadt; 8000 tokennel egy sem.
- **Ritkán egy-egy cirill betű kerülhet egy magyar szóba.** Ezt a program a válasz után kijavítja, de csak
  a vegyes írású szavakban: a dokumentumokban szereplő cirill betűs nevek, feliratok érintetlenek maradnak.

## Korlátok

- 18 kérdés kis minta, és egyetlen nap mérése; a modellek és az áraik változnak.
- A tartalmi értékelés egyetlen ember olvasata: nem képzett kutatóé, és munkaidőn kívül, önkéntesként
  készült. Nem pontozott, nem vak teszt.
- Ezért ez tájékozódó mérés, nem tudományos eredmény: **a teszteket mindenképp meg kell ismételni
  professzionálisabb környezetben**, több értékelővel, nagyobb kérdéssorral és előre rögzített szempontokkal.
- A költségek USD-ben, áfa nélkül, a 2026. decemberi nyilvános árlisták szerint értendők.
- A nyers próbaválaszokat nem tesszük közzé: próbaválaszok, néhol hiányosak, és kiragadva félrevezetők
  lehetnek. A mérés bárki által megismételhető.

## A mérés megismétlése

Saját API-kulcsokkal (`ANTHROPIC_API_KEY`, `MISTRAL_API_KEY`) és egy felépített adattárral:

```
python -m tools.mi_osszevetes --modellek haiku,sonnet,opus,mistral
python -m tools.mi_osszevetes --kerdesek sajat-kerdesek.txt
```

A program HTML-jelentést készít a `data/osszevetes/` mappába: a válaszok egymás mellett, összesítő táblázattal.

## Források

- [Claude API árlista](https://platform.claude.com/docs/en/about-claude/pricing)
- [Mistral API árlista](https://docs.mistral.ai/inference/pricing?region=eu) és
  [regionális (EU-s) feldolgozás](https://docs.mistral.ai/inference/regional-inference)
- Az MI-kereső adatkezelése: [szentendrei.hu/adatkezeles](https://szentendrei.hu/adatkezeles)
