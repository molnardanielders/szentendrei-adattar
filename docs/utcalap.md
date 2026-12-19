# Utcalap – hogyan tudja meg az MI-kereső, mit tudunk egy utcáról

Az MI-kereső a város nyilvános dokumentumaiból és a hozzájuk bekötött adatforrásokból válaszol. Ha a kérdés egy
szentendrei közterületről szól, a modell egy **utcalapot** is kap: minden forrásunk adatát az adott utcáról, a kérdés
fókusza szerint válogatva. Ez a leírás azt rögzíti, miért készült, hogyan működik, hogyan lehet új forrást bekötni,
és hogyan ellenőrizzük.

*Utoljára frissítve: 2026. december 19. (második hibajegy után). Kód: `api/utcalap.py`. Tesztek: `tests/test_utcalap.py`.*

## Miért kellett?

Hibajegy, 2026. december 19. Három kérdés egy beszélgetésben:

| Kérdés | Mi történt | Miért |
|---|---|---|
| „Mit tudsz a Tavasz utcáról?” | Csak a térkép- és a parkolási adat jött; a hulladékszállítás nem. | A hulladéknaptár csak akkor került a modell elé, ha a kérdésben hulladékszó (kuka, szemét …) volt. |
| „Biztos nem tudod, mikor viszik a kukát?” | „Igen, biztos: nem tudom megmondani.” | A kérdésben nem volt utcanév, az utcát a kód csak az aktuális kérdésből kereste. A modell az előzményből tudta, hogy a Tavasz utcáról van szó, de az adatát nem kapta meg, és magabiztosan állította, hogy nincs. |
| „Mikor viszik a kukát a Tavasz utcában?” | Helyes válasz (kedd, K1/K3, december 22.). | Hulladékszó és utcanév egyszerre: a régi szabály így működött. |

A régi működés a kérdés **témájából** indult ki: minden forráshoz külön kulcsszavas szabály tartozott. Ez az
első két hibát okozta, és minden új forrásnál újra előjött volna: egy később bekötött adat (pl. útfelújítás,
fakivágás, közvilágítás) csak akkor jelent volna meg, ha a kérdező épp a hozzá tartozó kulcsszót használja.

Második hibajegy, ugyanaznap: „Acél utcáról mondj valamit.” A válasz a belső lefedettségi sort ismételte
(„mindenről van adat, de nem küldtük el”), adat nélkül, és a közterület oldalának címe nem volt kattintható. Az ok:
a „mondj valamit” fordulatot a kód nem ismerte fel általános kérdésnek, ezért mellékes említésnek vette, és a modell
csak a lefedettségi sort kapta; a kulcsszavas keresés közben nyolc, a kérdéshez nem illő dokumentumot is mellé tett.
A javítás: minden forrás rövid sora **mindig** a modell elé kerül (a téma csak a részletes blokkot dönti el), az
általános fordulatok listája bővült („mondj”, „írj”, „mesélj”, „valamit”, „mi ez az”, „mit érdemes” …), az
utasítás tiltja a lefedettségi sor idézését, és a válaszokban a webcímek kattinthatók (`site/app.js`, `formaz`).

## A megoldás röviden

Az utcalap a kérdésben szereplő **közterületből** indul ki, nem a témából.

1. **Forrásnyilvántartás.** Minden közterületi adatforrás ugyanabban a formában jelentkezik be: egy *rövid sort*
   ad egy utcáról („Tavasz utca: K1/K3 körzet, kedd, a következő szelektív: december 22.”), és ha a kérdés róla
   szól, egy *részletes blokkot*. Új forrás bekötése: egy regisztráció; onnantól minden utcás kérdésnél benne van.
2. **Az utca a kiindulópont, a téma csak a részletességet dönti el** (lásd a fókusz táblázatot lent).
3. **Aktív utca.** Ha az új kérdésben nincs utcanév, rövid visszakérdezésnél az előző kérdés utcája marad érvényben.
4. **Lefedettségi sor.** Az utcalap első sora felsorolja, mely forrásokat néztük meg, és miről van adat. A modell
   így tudja, mit nem kapott meg, és nem állítja, hogy valami nem létezik.
5. **Az utcát említő dokumentumok** a közterület-oldal listájából jönnek: az oldal és az MI ugyanazt látja.
6. **A hulladékszállítás** a hulladéknaptár-térkép utca–körzet kötéséből jön, amiből a közterület-oldal is készül.

## A források (2026. december)

| Azonosító | Mit ad | Honnan | A forrásjelölés (link) | Részletes, ha a kérdésben … |
|---|---|---|---|---|
| `kozterulet` | létezik-e, mely utcákhoz csatlakozik, egyirányú-e (OSM) | `api/v1/kozteruletek.json` (OpenStreetMap, a város jegyzéke, NVI) | a közterület oldala (`/kozterulet/<név>`) | – (mindig benne van, röviden) |
| `parkolas` | a parkolási rendelet 1. mellékletének rá vonatkozó pontjai | a hatályos parkolási rendelet szövege az adatbázisban (`api/kozterulet.py`) | a rendelet dokumentumoldala | parkol, várakoz, zóna, behajt, pótdíj, bérlet … |
| `hulladek` | körzet, gyűjtési nap, a következő szelektív és zöldhulladék-gyűjtés, a kommunális nap | a hulladéknaptár-térkép (`api/v1/hulladek-terkep.json`), ha ott nincs, a naptárfájl (`api/hulladek.py`) | a szolgáltató naptára | kuka, szemét, hulladék, szelektív, lomtalanítás … |
| `dokumentumok` | a nevével említő városi dokumentumok (a legújabbak, idézettel) | a közterület-oldal adatlapja (`<adattár>/kozterulet/<név>.json`), ha nincs, az adatbázis | a közterület oldala | döntés, határozat, rendelet, előterjesztés, felújítás, ingatlan, pályázat … |

Utca nélküli témakérdésnél a forrás adhat általános blokkot is: a hulladékszállításnál a kihelyezés, a lomtalanítás,
a hulladékudvar és az ügyfélszolgálat adatai („Mikor lesz lomtalanítás?”), ugyanúgy, mint eddig.

## Fókusz: mennyi kerül a modell elé

A cél: az utcás kérdések teljes választ kapjanak, a többi kérdés ne kapjon fölösleges adatot.

| Fókusz | Példa | Mi kerül a modell elé |
|---|---|---|
| **általános** | „Mit tudsz a Tavasz utcáról?”, „Mi van a Bogdányi úton?”, „Tavasz utca?” | minden forrás rövid sora; a kulcsszavas dokumentumkeresés ilyenkor elmarad, mert csak zajt hozna („tavasz” mint évszak) – a dokumentumokat az utcát a nevével említők listája adja |
| **téma** | „Mikor viszik a kukát a Tavasz utcában?” | a témához illő forrás részletes blokkja, a többi forrás rövid sora |
| **mellékes** | „Mennyi a távhő díja a Tavasz utcában?” | minden forrás rövid sora; a kulcsszavas dokumentumkeresés megmarad, mert a kérdés másról szól |
| **nincs utca** | „Mennyibe kerül a parkolás a belvárosban?” | semmi változás: ugyanaz, mint az utcalap előtt (témakérdésnél a forrás általános blokkja) |

Egy kérdés akkor **általános**, ha általános kérdőfordulat van benne („mit tudsz”, „mi van”, „mit lehet tudni”,
„információ” …) és egyik forrás témájába sem vág, vagy ha az utcanéven kívül legfeljebb egy érdemi szó marad.
**Téma**, ha legalább egy forrás témájába vág (a „Mit tudsz a Tavasz utca parkolásáról?” is). **Mellékes**, ha egyik
sem. Az utcalap legfeljebb három közterületről ad adatot egy kérdéshez.

A rövid sorok mindig benne vannak: utcánként egy-egy mondat forrásonként, ez kevés szöveg, és így a fókusz hibás
felismerése (lásd a második hibajegyet) sem hagyhatja adat nélkül a modellt. Az első változatban a téma- és a
mellékes kérdésnél a nem kért források csak a lefedettségi sorban szerepeltek, attól tartva, hogy a modell
felhasználná a nem kért adatot (hulladéknap, parkolási zóna) egy döntésről szóló kérdésben. Ezt most az utasítás
kezeli: konkrét kérdésre csak arra válaszoljon, a többit legfeljebb egy mondatban, a közterület oldalára utalva;
általános kérdésnél viszont forrásonként mondja el a tényleges adatot.

## Aktív utca: mikor öröklődik az előző kérdés utcája

Csak akkor, ha a mostani kérdésben nincs utcanév, és az előzmény legutóbbi három kérdése közül valamelyikben volt.

| Eset | Példa | Öröklődik? |
|---|---|---|
| erős utalás a helyre | „És **ott** mikor viszik a szemetet?”, „Mit tudsz még **róla**?” | igen, mindig |
| új hely vagy téma | „És mikor van nyitva az **okmányiroda**?”, „Mit döntött a **testület** az egészségtervről?”, nagybetűs név a mondat belsejében („a Városháza”) | nem |
| folytatás vagy kétkedés | „**És** a zöldhulladékot?”, „**Biztos** nem tudod …?” | igen (ha nincs új hely) |
| rövid kérdés (legfeljebb 6 szó) egy forrás témájában | „Szelektív?” | igen |
| minden más | „Mennyi az idegenforgalmi adó?” | nem |

Ha az utca öröklődött, az utcalap ezt jelzi a modellnek („Az utcát a beszélgetés korábbi kérdéséből vettük”), és ha
a kérdés nem egyértelmű, a válasz egy mondatban megmondja, melyik utcára vonatkozik.

## A lefedettségi sor

Az első utcalap-blokk így kezdődik (példa):

```
Utcalap: Tavasz utca. Ellenőrzött források: közterület (térkép és jegyzék): van adat;
parkolás (a parkolási rendelet 1. melléklete): van adat; hulladékszállítás (a szolgáltató naptára): van adat
(részletesen); a közterületet említő városi dokumentumok: nincs adat erről a közterületről. Minden adat egy
helyen, a közterület oldalán: https://szentendrei.hu/kozterulet/tavasz-utca
```

Ez a sor a modellnek szól. Az utasítás szerint nem idézheti és nem magyarázhatja a kérdezőnek („van adat”,
„részletesen”), hanem az adatot kell elmondania.

Az MI utasítása szerint ha egy forrásnál „nincs adat” áll, azt kell mondania, hogy a szentendrei.hu adataiban nincs
róla adat, nem azt, hogy a dolog nem létezik. Általános szabályként is bekerült: ha valamit nem talál a
dokumentumokban, ne jelentse ki biztosra, hogy nem tudható; visszakérdezésnél („Biztos?”) nézze át újra a
dokumentumokat, és ha az előző válasza hibás volt, mondja ki és javítsa.

## Egy forrás, két felhasználás: a közterület-oldal és az MI

- **Említő dokumentumok:** a napi futás (`pipeline/kozterulet_oldalak.py`) a HTML-oldal mellé egy adatlapot is ír:
  `<adattár>/kozterulet/<név>.json` (nyilvános: `https://szentendrei.hu/kozterulet/<név>.json`) a 10 legújabb
  említő dokumentummal és az összes számával. Az utcalap ebből dolgozik; ha egy közterületnek még nincs adatlapja
  (új utca, a napi futás előtt), ugyanazzal a függvénnyel (`emlitesek`) közvetlenül az adatbázisból.
  Az adatlapban nincs dátum, így csak akkor változik, ha az adat változik.
- **Hulladékszállítás:** a hulladéknaptár-térkép (`pipeline/hulladek_terkep.py`) a névfeloldóval és a kézi
  döntésekkel köti a naptár sorait az utcákhoz; a közterület-oldal is ebből készül. Az MI eddig a naptárfájlban
  saját, hasonlóság alapú névkereséssel dolgozott, ami eltérhetett ettől. Mostantól először a térkép kötését
  használja (`api/hulladek.py`, `terkep_utca`), és csak ha ott nincs, a régi keresést.
- **Parkolás:** az oldal a parkolási zónatérképből (`parkolasi-zonak.json`), az MI a rendelet szövegéből dolgozik –
  mindkettő ugyanabból a rendeletből készül. Az MI-nél szándékosan a rendelet szövege marad, mert a modellnek a
  jogszabály szó szerinti pontjaira kell hivatkoznia.

## Jegyzékbeli és térképi név: ugyanaz az utca

A közterület-jegyzékben néha „X út” szerepel, a térképen „X utca” (pl. Bogdányi út / Bogdányi utca). Eddig a
kérdésben szereplő alak döntött, és ha az a csak a jegyzékben szereplő tétel volt, sem a csatlakozó utcák, sem a
parkolási besorolás nem jött ki (a „Mi van a Bogdányi úton?” kérdésre a modell azt kapta, hogy az utca nem szerepel
a parkolási rendeletben, pedig a Bogdányi utca az I. és a II. védett övezetben van). Az utcalap az ilyen párt egy
közterületnek veszi, ha pontosan egy térképi testvér van, és a jelleg utca ↔ út (a névfeloldó is ezt veszi
biztosnak); köz, tér, sor stb. eltérésnél nem, mert az gyakran két külön közterület. A dokumentumok mindkét
alakot használják, ezért az említéseket is mindkét névre keressük (`emlitesek_nevekkel`), a közterület-oldalon is
(`testver_nevek`): a Bogdányi utca oldala eddig 23 dokumentumot mutatott, most 48-at.

## Új forrás bekötése

```python
# api/utcalap.py (vagy a forrás saját moduljában, amit az utcalap betölt)
regisztral(Forras(
    azon="fakivagas",                                   # állandó azonosító
    cim="fakivágási engedélyek",                         # a lefedettségi sorban és a dokumentum jelzésében
    tema=re.compile(r"fakivag|\bfa\b|fak\b|platan"),     # a kulcs() alakú kérdésre (kisbetű, ékezet nélkül)
    rovid=lambda t, k: ...,                              # egy sor az utcáról; "" ha nincs adat
    reszletes=lambda utcak, k: ...,                      # a részletes blokk (None, ha a rövid sor a teljes adat)
    hivatkozas=lambda utcak, k: _hivatkozas(...),        # a válasz forráslistájának tétele (cím, link)
))
```

Ellenőrzőlista:

1. A `rovid` legyen rövid (egy sor, a lényeg: szám, nap, zóna), mert általános kérdésnél minden forrásé bekerül.
2. A `tema` csak a forrás saját szavaira illeszkedjen; túl tág minta (pl. „új”) témakérdéssé tenné az általános kérdéseket.
3. A forrásjelölés mutasson az eredetire vagy a saját oldalunkra, ahol a forrás meg van nevezve.
4. A `tests/test_utcalap.py` `lap` fixture-jébe kerüljön tesztadat a Tavasz utcához: az önbővülő teszt
   (`test_minden_regisztralt_forras_benne_van_az_altalanos_utcakerdesben`) minden regisztrált forrást ellenőriz.
5. Az MI utasításában (`api/app.py`, `UTASITAS`) csak akkor kell új szabály, ha a forrás értelmezése különleges
   (pl. a parkolásnál a „határolóként említve” pont nem besorolás).
6. Ha a forrás a közterület-oldalon is megjelenik, ugyanabból az adatból dolgozzon, mint az oldal.

## Ellenőrzés

- **Tesztek:** `python -m pytest tests/test_utcalap.py` (a hibajegy három kérdése, öröklés és témaváltás,
  fókusz, lefedettség, utca nélküli és ismeretlen utcás kérdés, név-összevonás, a hulladéktérkép elsőbbsége, a
  teljes végpont, az adatlap).
- **Kérdéssor:** `tools/kerdessor-utcalap.txt` – 21 kérdés 8 csoportban (a hibajegy, visszakérdezés, témaváltás,
  általános, egytémás, mellékes, ismeretlen és utca nélküli kérdések). Az üres sor beszélgetéseket választ el.
- **Ingyenes összevetés (modellhívás nélkül):** mi kerül a modell elé kérdésenként.

  ```
  ssh szh1 'cd /srv/szentendrei/repo && sudo -u szentendrei env SZENTENDREI_ADATOK=/srv/szentendrei/adatok \
    .venv/bin/python -m tools.mi_osszevetes --kerdesek tools/kerdessor-utcalap.txt --csak-kontextus'
  ```

- **Válaszok összevetése (modellel, a keretből fizetve, kb. 21 × 0,3 cent Haikuval):**

  ```
  ssh szh1 'cd /srv/szentendrei/repo && sudo -u szentendrei sh -c "set -a && . /etc/szentendrei/env && set +a && \
    .venv/bin/python -m tools.mi_osszevetes --kerdesek tools/kerdessor-utcalap.txt --modellek haiku"'
  ```

  Kimenet: `data/osszevetes/<időpont>.html`; a kártyákon az utcalap döntése is látszik (melyik utca, öröklődött-e,
  fókusz, mely blokkok).

### Az összevetés eredménye a fejlesztéskor (helyi adatokkal, modellhívás nélkül)

| Kérdés | Előtte | Utána |
|---|---|---|
| Mit tudsz a Tavasz utcáról? | 8 kulcsszavas találat (évszakról, interpellációkról) + közterület-adat, hulladék nélkül; 23 228 karakter | utcalap: közterület, parkolás, hulladékszállítás, röviden; kb. 1 400 karakter |
| Biztos nem tudod mikor viszik a kukát? | csak az általános hulladéknaptár, utca nélkül | utcalap: Tavasz utca (öröklődött), a hulladékszállítás részletesen |
| És a zöldhulladékot? (a Bolgár utca után) | csak az általános hulladéknaptár | utcalap: Bolgár utca (öröklődött), részletesen |
| És mikor van nyitva az okmányiroda? | – | változatlan (nem öröklődik) |
| Mi van a Bogdányi úton? | a jegyzékbeli „Bogdányi út”: parkolás szerint „nem szerepel” | a térképi „Bogdányi utca”: I. és II. védett övezet, 21 csatlakozó utca, 48 említő dokumentum (a „Bogdányi utca” és a „Bogdányi út” alak együtt) |
| Mit döntött a testület a Kossuth Lajos utca 4. ingatlanról? | kulcsszavas találatok + közterület-adat | ugyanazok a találatok + a közterületet említő dokumentumok idézettel (köztük az értékesítési pályázat és a döntésről szóló jelentés) |
| utca nélküli kérdések (4 db) | – | változatlan |

## Korlátok, ismert hiányok

- Az öröklés szabályalapú: egy szokatlan megfogalmazású témaváltást („És a fürdő?”) a rendszer visszakérdezésnek
  vehet. Ilyenkor a modell a lefedettségi sorból látja, hogy az utcát az előző kérdésből vettük, és a válaszában
  megmondja, melyik utcára válaszol.
- Témakérdésnél a kulcsszavas dokumentumkeresés megmarad (egy hulladékkérdésnél a hulladékrendelet is fontos lehet),
  ezért ott a modell továbbra is kaphat kevéssé illő dokumentumokat is.
- Az említő dokumentumok a név teljes, jelleggel együtt írt alakját keresik („Bükkös part”, ragozva is); a
  rövidített („Kossuth u.”) vagy elírt említéseket a névkereső (`pipeline/nevkereso.py`) gyűjti, ezek még nem
  kerülnek az utcalapba.
- Ugyanez a minta később intézményekre, cégekre vagy rendeletszámokra is kiterjeszthető („intézménylap”).
