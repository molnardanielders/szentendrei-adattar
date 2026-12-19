# Forrás-adatlapok

Minden bekötött adatforrásról egységes szempontok szerint: honnan jön az adat, milyen alapon közöljük újra, hogyan és
milyen gyakran frissül, mi védi a hibáktól, és mit tudunk a hiányairól. Az API-t használóknak is szól: ebből látszik,
mennyire lehet egy-egy adatra támaszkodni.

Állapot: 2026-12-08. A jogszabályhelyek tájékoztató jellegűek; a jogi átnézés a projekt nyitott feladata.

## Összefoglaló

| Forrás | Gazda | Módszer | Frissítés | Eredeti fájl archiválva | Ismert fő hiány |
| --- | --- | --- | --- | --- | --- |
| [Önkormányzati rendeletek 2004-től](#onkormanyzati-rendeletek) | Szentendre (szentendre.hu, Nextcloud; 2004–2025: archiv.szentendre.hu) | HTML-lista + PDF/DOC/DOCX | tárgyév naponta, korábbiak hetente | igen | a régi Word-fájlokhoz antiword kell a szerveren |
| [Képviselő-testületi határozatok 2003-tól](#kepviselo-testuleti-hatarozatok) | Szentendre (szentendre.hu, Nextcloud-mappák) | HTML-lista + mappalista (WebDAV) + PDF | tárgyév és előző év naponta, korábbiak hetente | igen | kb. 45 határozatnak a mappában sincs fájlja |
| [Testületi és bizottsági ülésanyagok](#testuleti-es-bizottsagi-ulesanyagok) | Szentendre (Nextcloud-megosztások) | WebDAV-lista + fájlok (főleg ZIP és PDF), kibontás, OCR | naponta, futásonként 3 GB letöltés, 150 fájl feldolgozás, 300 OCR-oldal | igen | a feldolgozás hetekig tart; az ülés és a határozat még nincs összekapcsolva |
| [Rendelettervezetek](#rendelettervezetek) | Szentendre | HTML-oldal + PDF | naponta | igen | – |
| [Hatályos rendeletek](#hatalyos-rendeletek) | Szentendre + Nemzeti Jogszabálytár | HTML-lista + NJT-oldal | lista naponta, szöveg hetente | igen (NJT-oldal is) | ahol a város nem az NJT-re linkel, ott a PDF a forrás |
| [Közterületek](#kozteruletek-openstreetmap) | OpenStreetMap + a 2/2019. rendelet melléklete | Overpass API | hetente | a nyers OSM-válasz igen | az egyirányúság nem hivatalos adat |
| [Hulladéknaptár](#hulladeknaptar) | MOHU Budapest Zrt. | PDF, kézi feldolgozás | évente; a figyelő naponta | nem (kézi) | a vegyes hulladék napja a korábbi szolgáltató 2025-ös naptárából |
| [Szervezetlista](#a-varos-szervezetei) | Szentendre + a cégek | kézi összeállítás | eseti; a forrásoldalak figyelése naponta | nem (kézi) | változáskor kézi átnézés kell |
| [Városi Szolgáltató – közzétételi lista](#varosi-szolgaltato-nonprofit-zrt) | VSZ (vszzrt.hu) | WordPress REST API + fájlok | naponta | igen | lásd a [VSZ-bekötési tervet](#varosi-szolgaltato-nonprofit-zrt) |

Minden forrásra érvényes:

- **Licenc:** az általunk közölt adat CC BY 4.0, a közterületi réteg ODbL 1.0 (OpenStreetMap). Minden tétel mellett ott az eredeti forrás linkje.
- **Kímélő letöltés:** saját User-Agent, szünet a kérések között, csak a szükséges oldalak.
- **Archívum:** a letöltött eredeti fájlok a `data/archiv/` alá kerülnek, felülírás nélkül; egy kicserélt dokumentum minden változata megmarad. Ez a napi titkosított mentés része (`pipeline/archiv.py`, `deploy/mentes.sh`).
- **Hibatűrés:** a napi futás (`pipeline/napi.py`) egy forrás hibájától nem áll le. Ha egy listaoldal üresen jön vissza, a korábbi adat megmarad (teszt: `test_ures_oldal_nem_uriti_ki_az_adattarat`). Minden futásról gépi napló készül: `<adattár>/futasok/<dátum>.json`.
- **Ellenőrzési időbélyeg:** minden forrás rögzíti, mikor néztük meg utoljára (`api/v1/ellenorzes.json`, `forrasok` alatt), akkor is, ha az adat nem változott; az Adatforrások oldal forrásonként kiírja.
- **Eltűnt tételek:** ha egy tétel lekerül a forrás listájáról, nálunk megmarad `forrasbol_eltunt` (dátum) jelzéssel (`common.eltunteket_megtart`); ha visszakerül, a jelzés lekerül.
- **Forrásfigyelő** (`pipeline/forrasfigyelo.py`, a napi futás végén): naponta megnézi a listaoldalakat és a cégek honlapját, a szervezetlista forrásoldalainak szövegét (változásfigyelés), és az archivált dokumentumok eredetijéből naponta 300-at (HEAD-kérés, 1 mp szünet; kb. havonta kerül sorra mindegyik). Két egymást követő hiba után a dokumentum „elérhetetlen” (`<adattár>/figyelo/elerhetetlen.json`); az oldalon és az API-ban `forras_elerhetetlen` és `sajat_masolat` jelzi, hogy a szöveg a saját másolatunkból származik. Ha egy kiszolgálón a mai ellenőrzések többsége hibás, az kiszolgálóhiba: ilyenkor a dokumentumokat nem jelöljük.
- **Riasztás nekünk** (`pipeline/riasztas.py`): új gond (elérhetetlen oldal vagy dokumentum, kiszolgálóhiba, hibás vagy üres lépés, megváltozott szervezet-forrásoldal, besorolatlan céges oldal) és egyszeri esemény (tételek eltűntek egy listáról) esetén egy összesítő levél; ugyanarról a gondról nem jön minden éjjel újabb, a helyreállásról viszont igen. Beállítás: `RIASZTAS_*` az env-fájlban; amíg nincs bekapcsolva, a levél a `data/figyelo/kimeno/` mappába kerül.
- **Személyes adat:** a közfeladatot ellátók neve közölhető; a lakossági felszólalókat szerepükkel jelöljük; a dokumentumokban szereplő magánszemélyek adatait nem emeljük ki külön mezőbe.

---

## Önkormányzati rendeletek

- **Forrás:** a tárgyév a [2026-os rendeletek](https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/2026-os-rendeletek) listája (dokumentumok a város Nextcloud-megosztásán); a 2004–2025-ös évfolyamok a város [régi honlapján](https://archiv.szentendre.hu/varoshaza/hivatali-kozerdeku-adatok/tevekenysegre-mukodesre-vonatkozo-adatok/kepviselo-testuleti-ulesek/rendeletek-eves-bontasban/), évenként egy táblázatban (`<év>-2`, a 2019-es `2019-4`), a dokumentumok .doc, .docx, .pdf és néhány .zip fájlban.
- **Jogalap, közzététel:** a rendeletet ki kell hirdetni, és közérdekű adat; az újraközlés a közadatok újrahasznosításának szabályai szerint történik (jogi átnézés: nyitott).
- **Módszer:** `pipeline/rendeletek.py` a listából számot, kihirdetési dátumot, címet és linket olvas (a régi honlapról: `parse_archiv`, a sorszám elírását a címből javítja, az „ÜRES” sorokat kihagyja); `pipeline/szovegek.py` letölti a fájlt és kinyeri a szöveget: PDF oldalhatárokkal, DOCX beépítve, DOC antiword-del (ha nincs: LibreOffice). Ami nem alakítható (ZIP, kép), az is archiválódik, és nem töltjük le újra.
- **Frissítés:** a tárgyév naponta, a régi honlap évfolyamai hetente (évfolyamonként egy kérés). A dokumentumok letöltése futásonként legfeljebb 400, a legújabb évfolyamoktól visszafelé: a kb. 9400 régi rendelet és határozat így néhány hét alatt töltődik le. A kihirdetett rendelet szövegét nem töltjük le újra; kényszerített újratöltés: `--force`.
- **Ellenőrzés:** tesztek (`test_rendeletlista_feldolgozasa`, `test_regi_rendeletek_tablazata`, `test_docx_szoveg_es_letoltes_forrasai`, `test_statikus_api`, `test_pdf_oldalhatar_megmarad`); a szkennelt PDF-et a futás jelzi („szkennelt”).
- **Hibamódok:** a lista szerkezete megváltozik → 0 tétel, a korábbi adat marad, a napló és a riasztás jelzi; a fájl kicserélődik → új változat az archívumban.
- **Ismert hiányok:** 2004–2025: 955 rendelet; néhány sorszám hiányzik a régi honlap táblázatából (pl. 22/2013, 16/2014, 47/2020), a 2020-as veszélyhelyzeti rendeleteknél nincs kihirdetési dátum a címben. 2004 előttről csak a ma is hatályos rendeletek vannak meg (a [Hatályos rendeletek](#hatalyos-rendeletek) között).

## Képviselő-testületi határozatok

- **Forrás:** a város [határozatok](https://szentendre.hu/varoshaza/onkormanyzat/hatarozatok/2026-os-hatarozatok) oldalai, évfolyamonként (2003–2026, plusz a 2020-as és 2021-es veszélyhelyzeti polgármesteri döntések). Minden évfolyam-oldalon a határozatok címe áll, és egy Nextcloud-mappa linkje („A határozatok teljes szövege”), amelyben határozatonként külön PDF van (`062-2026-Hatarozat-<tárgy>-<dátum>.pdf`, mellékletek: `062-2026-Melleklet-01-….pdf`).
- **Jogalap, közzététel:** az Infotv. 1. melléklet II. része (a működésre vonatkozó adatok, köztük a testületi döntések) szerint közzéteendő.
- **Módszer:** `pipeline/hatarozatok.py`: az évfolyamok a 2026-os oldal menüjéből, a címek az oldalakról, a fájlok a mappa listájából (WebDAV PROPFIND, egy kérés mappánként); a fájlnévből a sorszám, a dátum (2025-től) és a mellékletek. A 2026-os oldal határozatonkénti linkjeit is olvassuk; ahol ez üres („#”), a mappa fájlja pótolja (`osszefesul`). Ha a dátum nincs a fájlnévben, a szövegből olvassuk ki (`epites.datum_szovegbol`). Szöveg: `pipeline/szovegek.py`.
- **Frissítés:** a tárgyév és az előző év naponta, a korábbiak hetente; az ellenőrzés napját az `api/v1/ellenorzes.json` rögzíti.
- **Ellenőrzés:** `tests/test_hatarozatok.py` (évfolyamok, címek, mappatételek, összefésülés), `test_hatarozatlista_es_datum`, `test_kereses_tipus_szerint`.
- **Hibamódok:** az évfolyam üresen jön vissza → a korábbi adat marad; ahol a mappában sincs fájl, a határozat cím szerint kereshető, és jelezzük, hogy nincs dokumentum; zárt ülésről csak a közzétett kivonat van.
- **Ismert hiányok:** 26 évfolyam, 8490 határozat; ebből kb. 45-nek a mappában sincs fájlja (2026-ban 8). **Helyesbítés:** korábban úgy tűnt, hogy a 62/2026-tól a határozatok szövege nem érhető el; a város oldalán valóban üres a határozatonkénti link, de a fájlok a mappában megvannak. Ezt a jegyzőnek 2026-12-06-án küldött adatigénylésnél figyelembe kell venni.

## Testületi és bizottsági ülésanyagok

- **Forrás:** a város [Testületi ülések](https://szentendre.hu/varoshaza/onkormanyzat/kepviselo-testulet/testuleti-ulesek) és [Bizottsági ülések](https://szentendre.hu/varoshaza/onkormanyzat/kepviselo-testulet/bizottsagi-ulesek) oldalán hivatkozott nyilvános Nextcloud-megosztások: testületi meghívók és előterjesztések (2013-tól, 630 fájl, 11,8 GB), interpellációk (56 fájl), testületi jegyzőkönyvek (2016-tól, 302 fájl, 2,2 GB), bizottsági anyagok (2016-tól, 698 fájl, 10,2 GB), bizottsági jegyzőkönyvek (2017-től, 867 fájl, 3,0 GB). Állapot: 2026-12-08.
- **Jogalap, közzététel:** Infotv. 1. melléklet II. (a testületi ülések előterjesztései, jegyzőkönyvei), Mötv. 52. § (a jegyzőkönyv nyilvános része).
- **Módszer:** `pipeline/ulesanyagok.py`: megosztásonként egyetlen listázó kérés (WebDAV PROPFIND, Depth: infinity); a jegyzék nyilvános (`<adattár>/ulesanyagok/<gyűjtemény>.json`); az új és a megváltozott (más etagű) fájlok az archívumba kerülnek, memória nélküli mentéssel (`archiv.ment_folyamkent`), a legfrissebb évektől visszafelé. Futtatható fájlt (.exe stb.) nem töltünk le.
- **Frissítés:** naponta a lista; letöltés futásonként legfeljebb 3 GB (`ULESANYAG_NAPI_GB`), így a teljes állomány kb. 10 éjszaka.
- **Lemezvédelem:** `archiv.lemez_engedi`: nem tölt le, ha 10 GB-nál kevesebb maradna szabadon, vagy a lemez 85% fölé telne; ilyenkor riaszt, és bővítés után magától folytatja.
- **Ellenőrzés:** `tests/test_ulesanyagok.py`.
- **Szöveg:** `pipeline/ulesdokumentumok.py`: minden archivált fájlból, ZIP-nél a ZIP minden fájljából (a ZIP-ben lévő ZIP-pel együtt, a régi DOS-kódolású ékezetes nevekkel) egy „ulesanyag” dokumentum lesz: testület vagy bizottság, ülésnap (az útvonalból), a fájlnévből készített cím, a forrás linkje és a ZIP-en belüli útvonal (`belso_ut`). Formátumok: PDF, DOCX, XLSX, DOC; a szkennelt PDF-et szövegfelismeréssel (poppler + tesseract, magyar nyelv) dolgozzuk fel, futásonként legfeljebb 300 oldalt. A ZIP-beli fájlokat egyenként egy ideiglenes fájlba bontjuk, a PDF szövegét a lemezről olvassuk (pdftotext), így a nagy fájlok is kevés memóriával feldolgozhatók; a hosszú szkennelt anyag szövegfelismerése futásról futásra folytatódik. Ha a város kicseréli a fájlt, az új változat dokumentumai lépnek a régiek helyére.
- **Nincs csendes kihagyás:** minden fájlból dokumentum lesz (méretkorlát nélkül, a lemezről olvasva: PDF, DOCX, XLSX, PPTX, ODT/ODS, DOC, RTF, TXT, kép). Ami nem alakítható szöveggé, az a címével kereshető, az oka az állapotfájlban van (`python -m pipeline.ulesdokumentumok --kimaradt`), és a forrásfigyelő riaszt (új esetnél eseményként, amíg fennáll, gondként). Kivétel csak az operációs rendszer szemétfájlja és az Office zárolófájlja (`~$…`); a futtatható fájlt biztonsági okból nem töltjük le, de a riasztás felsorolja.
- **Közlés változtatás nélkül, négy biztosítékkal** (döntés: 2026-12-08). A város közzétételét nem takarjuk ki: ha jogszerűen tette közzé, az szabadon terjeszthető, a kitakarás az átláthatóságot csorbítaná. A NAIH szerint viszont a védett személyes adat attól, hogy közzétették, nem válik nyilvánossá, és a saját újraközlésünkért mi felelünk (GDPR, jogos érdek). Ezért:
  1. Minden ülésanyag mellett: „A város által közzétett formában, változtatás nélkül”, a forrás linkjével.
  2. „Személyes adatot jelzek” gomb: előre kitöltött levél nekünk, választhatóan másolatban a város jegyzőjének (az adatvédelmi tisztviselő elérhetőségét a város honlapján nem találtuk; ha meglesz, arra cseréljük). Jelzésre 3 munkanapon belül elrejtjük (`python -m pipeline.rejtes elrejt <azonosító>`, azonnal hat), megalapozott jelzésnél értesítjük a várost; a jelző adatait csak hozzájárulással adjuk tovább.
  3. Ha a város levesz egy ülésanyagot, nyilvánosan mi sem mutatjuk tovább (a többi dokumentumtípustól eltérően: ott a saját másolat látszik), mert a levétel oka adatvédelmi javítás is lehet; nálunk megmarad, és a forrásfigyelő riaszt.
  4. A nevekből nem készítünk külön mezőt, névlistát vagy személyre szűrést. Az MI-kereső magánszemély nevét nem írja le.
  Ezzel az oldal hibajelző csatorna is: a jelzésekből az önkormányzat a saját közzétételeit javíthatja. Az adatkezelési tájékoztató ezt leírja; a szöveg jogi átnézése nyitott feladat.
- **Nyilvánosság és git:** a dokumentumlista (`ulesdokumentumok/`) a nyilvános adattárban van, a szöveg (`szoveg/ules-*`, `api/v1/ulesdokumentumok/`) nem kerül a gitbe: az archívumból újra előáll, és egy elrejtett dokumentum szövege így a git-történetben sem marad meg.
- **Ismert hiányok:** az előterjesztés és a határozat, illetve a jegyzőkönyv és az ülés összekapcsolása, az ülésnézet és az Adattár-fül a következő lépés; a videók nincsenek archiválva.

## Rendelettervezetek

- **Forrás:** [Társadalmi vitára bocsátott rendelettervezetek](https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/tarsadalmi-vitara-bocsatott-rendelettervezetek).
- **Jogalap, közzététel:** a város társadalmi egyeztetési szabályai szerint közzétett tervezetek.
- **Módszer:** `pipeline/tervezetek.py`: tárgy, ülésnap, véleményezési határidő (budapesti idő), a vélemények címzettje és a dokumentum.
- **Frissítés:** naponta. A város oldaláról lekerült tervezetet megtartjuk „lezárult” állapottal.
- **Ellenőrzés:** `test_tervezetek`.
- **Hibamódok:** a határidő szövege szokatlan alakú → üres határidő; a napló jelzi.
- **Ismert hiányok:** a beérkezett véleményeket és a tervezet sorsát (elfogadott rendelet) még nem kapcsoljuk össze.

## Hatályos rendeletek

- **Forrás:** a város [hatályos rendeletek](https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/hatalyos-rendeletek) listája; a szöveg a [Nemzeti Jogszabálytárból](https://njt.jog.gov.hu) egységes szerkezetben, ahol a város oda linkel; máshol a városi PDF-ből.
- **Jogalap, közzététel:** a Nemzeti Jogszabálytár a hatályos önkormányzati rendeletek hivatalos, egységes szerkezetű közzétételi helye.
- **Módszer:** `pipeline/hatalyos.py`: a lista, az NJT-oldal letöltése (archiválva), a szöveg és a mellékletek kinyerése; az időállapotot (`idoallapot`) is közöljük.
- **Frissítés:** a lista naponta, az NJT-szöveg hetente (`UJRATOLTES_NAP = 7`), hogy a módosítások átvezetődjenek.
- **Ellenőrzés:** `test_hatalyos_lista_es_jogszabalytar`.
- **Hibamódok:** az NJT nem érhető el → a korábbi szöveg marad, a napló „hibás”-ként jelzi; a szöveg túl rövid → nem írjuk felül.
- **Ismert hiányok:** a régi időállapotokat mától archiváljuk, korábban nem.

## Közterületek (OpenStreetMap)

- **Forrás:** OpenStreetMap az Overpass API-n keresztül; kiegészítve a 2/2019. (I.22.) rendelet 1. mellékletének közterület-jegyzékével.
- **Jogalap, licenc:** ODbL 1.0, © OpenStreetMap-közreműködők; külön fájl (`api/v1/kozteruletek.json`), külön licenccel.
- **Módszer:** `pipeline/kozteruletek.py`: egyetlen lekérdezés; utcanév, csatlakozó utcák, egyirányúság, középpont; több Overpass-szerver, növekvő várakozással.
- **Frissítés:** hetente legfeljebb egyszer; a nyers válasz `<adattár>/kozteruletek/osm.json`.
- **Ellenőrzés:** `test_kozteruletek_feldolgozasa`, `test_overpass_tovabblep_masik_szerverre`, `test_kozterulet_kontextus`.
- **Hibamódok:** minden szerver hibát ad → a korábbi adat marad.
- **Ismert hiányok:** az egyirányúság az OSM szerkesztőinek adata, nem hivatalos forgalmi rend; az MI-kereső ezt így is mondja.
- **Az MI-keresőben:** az utcalap része (`api/utcalap.py`, leírás: `docs/utcalap.md`): minden utcás kérdésnél.

## Hulladéknaptár

- **Forrás:** a MOHU Budapest Zrt. [szentendrei oldala](https://mohubudapest.hu/szentendre) és a 2026-os naptár PDF-je; a vegyes hulladék napjai a korábbi szolgáltató (VSZ) 2025. II. félévi naptárából.
- **Jogalap:** a közszolgáltató lakossági tájékoztatója; mi a tényadatokat (körzet, nap, dátum) közöljük, forrásmegjelöléssel.
- **Módszer:** a naptár adatait évente egyszer, emberi ellenőrzéssel nyerjük ki: `pipeline/forrasok/hulladeknaptar-szentendre-<év>.json`. A `pipeline/hulladek_figyelo.py` naponta jelzi, ha új naptár jelent meg.
- **Ellenőrzés:** `test_hulladeknaptar_adatfajl_ellenorzese` (minden dátum a körzet napjára esik, kivéve a fenyőfagyűjtést), `test_hulladeknaptar_kontextus`.
- **Hibamódok:** az új évi naptár még nincs feldolgozva → az MI figyelmeztet, hogy a tavalyi adatot látja.
- **Ismert hiányok:** a vegyes hulladék utcánkénti napja a MOHU-tól nem érhető el; a 2025-ös adat a MOHU szerint 2026-ban is érvényes.
- **Az MI-keresőben:** az utcalap része (`docs/utcalap.md`): az utca–körzet kötést a hulladéknaptár-térképből veszi (ugyanaz, mint a közterület-oldalon), és csak ha ott nincs, a naptárfájl névkeresésével; ellenőrzés: `test_hulladek_a_terkep_kotese_elsobbseget_kap`.

## A város szervezetei

- **Forrás:** a város „Városi intézmények” oldalai és a testületi anyagok (üzleti tervek): `pipeline/forrasok/szervezetek-szentendre.json`.
- **Módszer:** kézi összeállítás, forrásonként hivatkozással; az Adatforrások oldalon jelenik meg.
- **Frissítés:** eseti; utolsó kézi ellenőrzés: a fájl `ellenorizve` mezője. A forrásfigyelő naponta megnézi a forrásoldalak (nem PDF) látható szövegét és a szervezetek honlapját; ha a szöveg megváltozik, riaszt, és a jelzés addig áll, amíg az átnézés után nyugtázzuk: `python -m pipeline.forrasfigyelo --nyugtaz`.
- **Ellenőrzés:** `test_szervezetlista_kotelezo_mezok_es_https` (kötelező mezők, https-linkek, nincs ismétlődő név), `test_szervezet_oldalak_pdf_nelkul`.
- **Ismert hiányok:** a változás tartalmát nem értelmezzük gépileg (pl. ha egy cég megszűnik vagy átalakul – a VSZ átszervezése napirenden van), csak jelzünk; a PDF-forrásokat (üzleti tervek) nem figyeljük.

## Városi Szolgáltató Nonprofit Zrt.

- **Forrás:** [vszzrt.hu](https://www.vszzrt.hu/kozerdeku-adatok/), a WordPress REST API-n keresztül.
- **Jogalap, közzététel:** az Infotv. 1. melléklete (általános közzétételi lista) és a 2009. évi CXXII. törvény 2. §-a (javadalmazás).
- **Módszer:** `pipeline/cegek/wordpress.py` (általános gyűjtő), `pipeline/forrasok/cegek/vsz.json` (az oldalak és a törvényi pontok összerendelése), `pipeline/cegek/dokumentumok.py` (lista, letöltés, szöveg).
- **Frissítés:** naponta; futásonként legfeljebb 60 új fájl.
- **Ellenőrzés:** `tests/test_cegek.py`; a besorolatlan új közérdekű oldalt a napló jelzi.
- **Ismert hiányok:** a szerződéstáblázat, a hírek és a közzétételi figyelő még készül; a honlapon talált hiányokat a bekötési terv sorolja fel.

---

## Javítandó, ami az adatlapok összeállításakor derült ki

- [x] A letöltött eredeti fájlok nem voltak a mentésben, és felülíródhattak → saját archívum (2026-12-08).
- [x] A napi futás a nyilvános adattárba nem commitolta a határozatok, a tervezetek és a hatályos rendeletek nyers listáit (`hatarozatok/`, `tervezetek/`, `hatalyos/`); az adat az API-n át nyilvános volt, de a verziótörténete nem → javítva (2026-12-08).
- [x] Ellenőrzési időbélyeg minden forrásnál (`ellenorzes.json`, Adatforrások oldal) (2026-12-08).
- [x] A szervezetlistához teszt és változásfigyelés (2026-12-08).
- [x] Visszamenőleges bekötés: rendeletek 2004-től (régi honlap), határozatok 2003-tól (évfolyam-oldalak és mappák) (2026-12-08).
- [x] Forrás eltűnésének jelzése az oldalon és az API-ban, belső riasztással (2026-12-08).
- [ ] A riasztó levél éles küldéséhez postafiók és `RIASZTAS_*` beállítás kell a szerveren.
- [x] A rendeletek és határozatok mellékletei is az archívumba kerülnek (kb. 3150 fájl, futásonként 300) (2026-12-08).
- [ ] A szerver lemezét bővíteni kell (kb. 44 GB kell most, évente +4–5 GB; javaslat: 100 GB).
- [x] Az ülésanyagok szövegének kereshetővé tétele, biztosítékokkal és jelzőgombbal (2026-12-08).
- [ ] A mellékletek szövegének kereshetővé tétele (archiválva már vannak).
- [ ] Az ülésanyagok adatkezelési szövegének jogi átnézése; a város adatvédelmi tisztviselőjének elérhetősége.
- [ ] A szerveren az OCR-hez: `tesseract-ocr tesseract-ocr-hun poppler-utils` (a `deploy/telepites.sh` már tartalmazza).
- [x] A szerveren telepíteni kell az antiword-öt a régi .doc rendeletekhez (`deploy/telepites.sh` már tartalmazza).
