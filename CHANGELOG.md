# Változásnapló

A projekt szemantikus verziózást követ (MAJOR.MINOR.PATCH). A verziószám a `VERSION` fájlban van;
kiadáskor git címke is készül: `git tag v0.3.0 && git push --tags`.

Az adat napi változásai nem verziók: azok a git-történetben látszanak („adat: napi frissítés …” commitok),
a futások gépi naplója pedig a `futasok/` mappában – mindkettő a külön [szentendrei-adatok](https://github.com/molnardanielders/szentendrei-adatok) tárolóban.

## 0.4.0 – fejlesztés alatt (adatigénylés)
- Új oldal: Célok (`/celok`, a láblécben) – a fejlesztő célkérdései az MI-keresőhöz, mindegyik mellett az éles kipróbálás alapján megállapított állapottal (2026-12-09: a hulladékos kérdések működnek, a személyes adatos kettő javítás alatt).
- MI-kereső: ha a kérdező a saját vagy más magánszemély nevére kérdez, nem állítja, hogy „nem szerepel”, hanem a keresőre és a jelzés lehetőségére irányít; a kitakartatás menetét (jelzőgomb, 3 munkanap, az önkormányzat értesítése) elmondja; nem írja, hogy a dokumentumokat a kérdező adta meg.
- A főoldal bemutatkozó szövege az ülésanyagokat is említi.
- Visszamenőleges bekötés. Határozatok 2003-tól: a város évfolyam-oldalairól a címek, a Nextcloud-mappákból (WebDAV-listázás) a határozatonkénti PDF-ek, dátummal és mellékletekkel, a 2020–2021-es veszélyhelyzeti polgármesteri döntésekkel együtt (26 évfolyam, 8490 határozat; azonosító: `hatarozat-2020-vh-001`). A 2026-os „üres link” határozatok fájlja is előkerült a mappából. Rendeletek 2004–2025: a város régi honlapjáról (archiv.szentendre.hu, 955 rendelet). A régi évfolyamokat hetente nézzük meg. A szövegkinyerés a DOCX-et és (antiword vagy LibreOffice segítségével) a DOC-ot is kezeli; a letöltés futásonként legfeljebb 400 fájl, a legújabbaktól visszafelé.
- Ellenőrzési időbélyeg minden forrásnál (`api/v1/ellenorzes.json`, `forrasok` alatt); az Adatforrások oldal forrásonként kiírja, mikor néztük meg utoljára.
- Forrásfigyelő (`pipeline/forrasfigyelo.py`) a napi futás végén: a listaoldalak és a cégek honlapjának elérhetősége, a szervezetlista forrásoldalainak változása (nyugtázás: `--nyugtaz`), és naponta 300 archivált dokumentum eredetijének elérhetősége. A forrásból eltűnt dokumentum nálunk megmarad: az oldalon és az API-ban (`forras_elerhetetlen`, `forrasbol_eltunt`, `sajat_masolat`) jelezzük, mióta nem érhető el, és hogy a szöveg a saját másolatunkból származik. Belső riasztás (`pipeline/riasztas.py`): új gondnál és helyreálláskor egy összesítő levél nekünk (`RIASZTAS_*` beállítás; addig a levél fájlba kerül). A mentés a figyelő állapotát is tartalmazza.
- A szervezetlista tesztet kapott (kötelező mezők, https-linkek).
- Az ülésanyag-feldolgozás a lemezről dolgozik: a ZIP-beli fájlokat egyenként ideiglenes fájlba bontja, a PDF szövegét a poppler `pdftotext`-je olvassa, így a fájlmérettől függetlenül kevés memória kell (valódi anyagon mérve kb. 60 MB). Javítva: a szkennelt PDF szövegfelismerése eddig csak az első futás keretéig (pl. 300 oldal) jutott el, a többi oldal elmaradt; most futásról futásra folytatódik a következő oldaltól. A napi futás naplója a Python-folyamat memóriacsúcsát is rögzíti (`memoria_csucs_mb`).
- Nincs csendes kihagyás. Az ülésanyagoknál minden fájlból dokumentum lesz, méretkorlát nélkül: a Word-, Excel-, PowerPoint- és OpenDocument-fájlokat darabonként olvassuk a lemezről, a régi Word-fájlt az antiword, a képeket és a szkennelt PDF-et szövegfelismerés dolgozza fel. Ami mégsem alakítható szöveggé (ismeretlen formátum, sérült vagy üres fájl), az a címével kereshető marad, az oka rögzítve van (`python -m pipeline.ulesdokumentumok --kimaradt`), és a forrásfigyelő riaszt róla; ugyanígy a nem letölthető ülésanyagról és mellékletről, a szöveggé nem alakítható rendeletről és határozatról, és a biztonsági okból nem archivált futtatható fájlról. Csak az operációs rendszer szemétfájljai és az Office zárolófájljai (`~$…`) nem lesznek dokumentumok. A szövegfelismerés hibája (pl. hiányzó magyar nyelvi csomag) nem üres szövegként, hanem hibaként jelenik meg.
- Az ülésanyagok kereshetők (`pipeline/ulesdokumentumok.py`): kibontás az archívumból (ZIP a ZIP-ben, régi ékezetes fájlnevek), szövegkinyerés PDF-ből, DOCX-ből, XLSX-ből és DOC-ból, szkennelt PDF-nél szövegfelismeréssel (futásonként 300 oldal). Új dokumentumtípus: `ulesanyag` (API: `/api/v1/ulesdokumentumok.json`, keresés: `tipus=ulesanyag`), testülettel, ülésnappal és a ZIP-en belüli útvonallal. Közlés változtatás nélkül, ahogy a város közzétette, négy biztosítékkal: jelölés, „Személyes adatot jelzek” gomb (levél nekünk, kérésre a jegyzőnek is), elrejtés jelzésre (`pipeline/rejtes.py`, azonnal hat) és ha a város leveszi az anyagot, névlista és névre szűrés nélkül. Az adatkezelési tájékoztató és az impresszum kiegészült; az ülésanyagok szövege nem kerül a nyilvános gitbe. Az MI-kereső új szabályt kapott: az előterjesztés javaslat, nem döntés. A kereső típusválasztója kiegészült (ülésanyagok, városi cégek).
- Az adatkezelési tájékoztatóból kikerült a „Tervezet, jogi átnézés alatt” jelzés; a leírásban a tegező „jogaid” magázóra javítva.
- Ülésanyagok archiválása (`pipeline/ulesanyagok.py`): a testületi és bizottsági ülések meghívói, előterjesztései, jegyzőkönyvei és az interpellációk (öt megosztás, kb. 2550 fájl, 27 GB) a saját archívumba kerülnek, futásonként legfeljebb 3 GB, a legfrissebb évektől. Nyilvános jegyzék: `<adattár>/ulesanyagok/`. A rendeletek és határozatok mellékletei is archiválódnak (futásonként 300). Lemezvédelem (`archiv.lemez_engedi`) és riasztás, ha fogy a hely vagy a lemez 80% fölött van; nagy fájlok memória nélküli mentése (`archiv.ment_folyamkent`).
- Forrás-adatlapok (`docs/forrasok.md`): minden bekötött forrásról egységesen a gazda, a jogalap, a módszer, a frissítés, az ellenőrzés, a hibamódok és az ismert hiányok. Közben javítva: a napi futás most a határozatok, a tervezetek és a hatályos rendeletek nyers listáit is commitolja a nyilvános adattárba (eddig csak az API-n át voltak elérhetők, verziótörténet nélkül).
- A városi cégek közzétett dokumentumai, elsőként a Városi Szolgáltató Nonprofit Zrt.: általános WordPress-gyűjtő (`pipeline/cegek/wordpress.py`), cégleíró (`pipeline/forrasok/cegek/vsz.json`: az oldalak ↔ Infotv. 1. melléklet pontjai), dokumentumtár (`pipeline/cegek/dokumentumok.py`, ma 281 dokumentum). A fájlok az archívumba kerülnek, a PDF-ek szövege kereshető, az MI-kereső is használja. Kímélő letöltés: futásonként legfeljebb 60 új fájl, így az első teljes letöltés kb. öt éjszaka. Új dokumentumtípus: `cegdok`, API: `/api/v1/cegdokumentumok.json`. Az Adatforrások oldalon új sor.
- Saját archívum a letöltött eredeti dokumentumokról (`pipeline/archiv.py`, `data/archiv/`): a fájl neve a tartalom SHA-256 lenyomata, semmi nem íródik felül, így ha a forrás törli vagy kicseréli a dokumentumot, minden változata megmarad (index: `data/archiv/index.jsonl`, letöltési idővel és forrás-URL-lel). A régi `data/cache/` fájljai az első futáskor átkerülnek. A Nemzeti Jogszabálytárból letöltött oldalak is archiválódnak. Az archívum bekerült a napi titkosított mentésbe; a nyilvános adattárba továbbra is csak a szöveg kerül. A napi futás naplója rögzíti a lemez telítettségét, és 80% felett figyelmeztet. A napi futás és a mentés alacsonyabb processzor- és lemezprioritással fut (`Nice=10`, `IOSchedulingClass=idle`), hogy az API közben is gyors maradjon.
- Napi titkosított mentés a Hetzner Storage Boxra (Németország): egyszeri beállító szkript (`deploy/mentes-beallitas.sh`: SSH-kulcs, tárhely-bejegyzés, mentési jelszó), a mentés kiegészült az MI-kereső költségnyilvántartásával (`data/kerdes/keret.sqlite`).
- MI-kereső, modellválasztás: az alapmodell a Claude (Haiku); a választóban a Mistral „Mistral Large (EU, lassabb)” címkével szerepel. Lassabb modellnél türelemkérő sor a várakozás alatt; hibánál „Kérdezze meg a Claude-ot” gomb, amely ugyanazt a kérdést az alapmodellnek küldi. Az `/api/v1/kerdes/allapot` modelljei új mezőt kaptak: `cimke`, `lassu`.
- „Hibát jelzek” gomb minden MI-válasz alatt: előre kitöltött levelet nyit a látogató saját levelezőjében (johogy@szentendrei.hu, tárgy: „Hibajegy – MI-kereső”) a kérdéssel, a válasszal (a levélben legfeljebb kb. 1500 karakterre rövidítve), a modell nevével, a források azonosítójával, a verzióval és az időponttal; választható, hogy csak az adott kérdés-válasz vagy az egész beszélgetés menjen. Kocka módban technikai adatok is (modellazonosító, token, válaszidő, átnézett dokumentumok). „Másolás” gomb a teljes, rövidítés nélküli szöveggel. A szerver semmit nem kap és nem tárol; az adatkezelési tájékoztató kiegészült.
- Automatikus közérdekű adatigénylés, félautomata működéssel (`pipeline/adatigenyles/`, leírás: `docs/adatigenyles.md`).
- Szentendrére szabott katalógus: 37 tétel 6 kategóriában, adatkezelőnként címmel; ellenőrizetlen címre nem tervez.
- Levélsablonok az Infotv. szerint: új igénylés, emlékeztető, formátum-hiánypótlás, indokoláskérés, hiányzó pontok, adatkezelő megnevezése, pontos link; NAIH-bejelentés tervezete.
- Válaszelemzés (Claude API, kulcs nélkül kulcsszavas szabályok), határidő-számítás munkaszüneti napokkal.
- Jelzések: visszatartás (pontozás) és rossz minőségű átadás (kereshetőség, felbontás, OCR); „fontos” megjelölés.
- Továbbítás szakértőknek, személyesadat-ellenőrzés megerősítésével.
- Adatforrások oldal: új szakasz az önkormányzati cégekről (4 gazdasági társaság, tulajdoni adatokkal) és intézményekről (7 költségvetési szerv), feladataikkal, honlapjukkal és forrással (`pipeline/forrasok/szervezetek-szentendre.json`); a közzétett adataik bekötése tervezett.
- Hulladéknaptár az MI-keresőhöz: hulladékkérdésnél a modell megkapja a szolgáltató (MOHU Budapest Zrt.) tudnivalóit (kihelyezés, lomtalanítás, hulladékudvar, ügyfélszolgálat), és utcanévnél az utca körzetét, a szelektív és zöldhulladék gyűjtési napját és következő dátumait, valamint a kommunális hulladék gyűjtési napját (ez utóbbit a korábbi szolgáltató 2025. II. félévi naptárából, mert a MOHU szerint nem változott) (`api/hulladek.py`, adat: `pipeline/forrasok/hulladeknaptar-szentendre-2026.json`, a naptár PDF-jéből, ellenőrzött dátumokkal). A napi futás jelzi, ha a szolgáltató új naptárt tesz közzé (`pipeline/hulladek_figyelo.py`).
- Közterület-adat az MI-keresőhöz: ha a kérdésben utcanév van, a modell megkapja, hogy az utca létezik-e (OpenStreetMap és a város közterület-jegyzéke), mely utcákhoz csatlakozik, és szó szerint a parkolási rendelet (29/2018.) 1. mellékletének rá vonatkozó pontjait, a szerepével (érintett, határoló, kivétel, „csatlakozó mellékutca”). Ismeretlen utcanévnél ezt jelzi. Új lépés a napi futásban (`pipeline/kozteruletek.py`, hetente egy Overpass-lekérdezés; telítettségnél újrapróbálás és másik szerver), új végpont: `/api/v1/kozteruletek.json` (ODbL 1.0, © OpenStreetMap-közreműködők); az Adatforrások és a Nyílt adat oldal kiegészült.
- Üres link a határozatoknál: pontosabb szöveg („a város határozatok oldalán nincs feltöltve fájl”), az utolsó ellenőrzés napjával és a város oldalának linkjével (`api/v1/ellenorzes.json`; a napi ellenőrzés nem számít adatváltozásnak).
- Korlátok: heti 3 új igénylés, egy éven belül nincs ismétlés, minden kimenő levél emberi jóváhagyással.
- systemd időzítő félóránként (`szentendrei-adatigenyles.timer`); új függőség: pillow.
- Nyilvános oldal: `publikal` → `site/api/v1/adatigenylesek.json`; kimenő levelek azonnal, bejövők átnézés után (`nyilvanos`); gépi kitakarás biztonsági hálóként.
- Szakértői jelentkezés: `POST /api/v1/szakerto`, jóváhagyási és törlési parancsok; a továbbítás a jóváhagyott jelentkezőket is ismeri.
- Igénylő szervezet az aláírásban (`igenylo.szervezet`).
- Sürgetés: az emlékeztető a szerv saját vállalására hivatkozik (a hosszabbító értesítés dátuma, `vallalt_datum`), minősítés nélkül rögzíti a mulasztást, részleges teljesítést ajánl; jogorvoslatot nem említ.
- Igénylésfigyelő előkészítése: három tervezett katalógustétel (`igenylesek-nyilvantartasa`, `elutasitasok-nyilvantartasa`, `kiadott-adatok`) `tervezett` dátummal; a `tervez` parancs addig nem engedi őket.
- Metaadatok (`metaadat.py`): létrehozási és módosítási idő, munkalapok, előállító szoftver, szerző, aláírás; tényszerű megfigyelésként az ügy eseményei között, pontozás nélkül.

## 0.3.0 – tervezett (éles alap, RackForest)
- MI-kereső a kezdőlapon (Claude Haiku 5.5): kérdés-válasz a dokumentumokból, számozott forrásmegjelöléssel; a releváns bekezdéseket adja a modell elé; visszakérdezés az előzménnyel.
- Költségkeret: havi 100 és napi 5 USD felső határ (`KERDES_HAVI_KERET_USD`, `KERDES_NAPI_KERET_USD`), napi összesítő SQLite-ban, kérdésszöveg nélkül; elfogyáskor a panel elrejtőzik, a kulcsszavas kereső működik. Látogatónként napi 40 kérdés.
- `GET /api/v1/kerdes/allapot`: működik-e most a MI-kereső. Találat nélkül nem hívjuk a modellt.
- Két MI-szolgáltató, beállítással váltható (`KERDES_SZOLGALTATO=anthropic|mistral`): Claude Haiku 5.5 vagy Mistral Large 4 az EU-végponton (`api.eu.mistral.ai`); a költségkeret szolgáltatónkénti árral számol.
- Codeberg-tükör (EU): a kódtároló GitHub Actionsszel (`.github/workflows/codeberg-tukor.yml`, `CODEBERG_TOKEN`), az adattároló a napi futásból (`codeberg` remote, ha be van állítva).
- `KERDES_NYILVANOS=1` kapcsolja be a kezdőlapi panelt; addig a kulcsokkal csak a parancssori összevetés fut.
- Modellválasztó a kérdezőmező alatt: Claude Haiku 5.5, Sonnet 5.5, Mistral Large 4 (EU) nyilvánosan (`KERDES_MODELLEK`), Claude Opus 5.5 később kutatóknak; modellenkénti ár, gondolkodási szint (`*_EFFORT`) és költéskimutatás.
- Nagyobb dokumentumrészletek (dokumentumonként 9000 karakter), 8000 tokenes válaszkeret; a válaszok magáznak.
- Adatkezelési tájékoztató: modellek és szolgáltatók, GitHub és Codeberg.
- Javítás: a költségkeret adatbázisa a `data/kerdes/` mappába került, mert az API (systemd: ProtectSystem=strict) csak a kijelölt mappákat írhatja.
- Letisztultabb felület: ragadós fejléc (a logó és a Megjelenés gomb görgetéskor is látszik, a „Nem az önkormányzat oldala” sáv elgördül); a Megjelenés gomb csak felirat; eltűntek a példagombok, az „MI ki van kapcsolva” sor és az ékezetes megjegyzés. A Megjelenés menüben „Kiegészítők”: a kocka mód (most már világos és sötét témával is, kódszerkesztő-színekkel) és az új jogász mód, amely a dokumentumtípus szerinti szűrőt kapcsolja be.
- Oldalszám a forrásoknál: a PDF-ek szövege oldalhatárokkal (lapdobás) készül, az MI-válasz forráslistája megmutatja, hányadik oldalon vannak a releváns részek („3., 7. és 9. oldal”); a Jogszabálytár szövegeinél a szakaszt („5. §”). A TXT-letöltésben „— 2. oldal —” jelöli az oldalhatárt. A meglévő szövegek a `python -m pipeline.szovegek --oldalak` futtatással, letöltés nélkül dolgozhatók fel újra.
- Az oldal minden szövege magáz (a cím: „Keressen Szentendre nyilvános adataiban.”), egységesen az MI válaszaival. A megszólítás nyitott kérdés; ha a tegezés bizonyul jobbnak, az oldal és az MI együtt állítható át (lásd CLAUDE.md).
- „Megjelenés” menü a fejlécben (a három témagomb helyett): téma (automatikus, világos, sötét, nagy kontraszt), betűméret három fokozatban (nagyobb gombokkal, tágasabb sorközzel), „kocka mód” (kódszerkesztő-színek sötét alapon, az API-hívások és a színezett nyers JSON láthatók). Az MI-válasz a tokenszámot is visszaadja.
- Kezdőlap csevegő elrendezésben: a beszélgetés és a találatok a bevezetés alatt gördülnek, a beviteli mező (fülekkel) alul rögzítve marad; a mező a szöveggel nő, Enter küld.
- Kezdőlap: egy keresőfelület két móddal (fülek: „Kérdezz” MI és „Kulcsszó”); elfogadás után az MI az alapértelmezett, `?q=` link a kulcsszavas fület nyitja, MI nélküli módban csak a kulcsszavas látszik. Az MI-válasz forráslistái összecsukva jelennek meg; a [n] hivatkozás kinyitja és odagörget.
- „Kísérleti oldal” tájékoztató ablak az első látogatáskor: Elfogadom / MI nélkül használom (csak kulcsszavas kereső, az MI-panel nem jelenik meg) / kilépés a szentendre.hu-ra. A döntést a böngésző jegyzi meg, verzióval; a lábléc „Kísérleti beállítás” linkje újra megnyitja. Az adatkezelési tájékoztató és az impresszum a döntés előtt is olvasható.
- `docs/mi-modellvalasztas.md`: a modellválasztás módszere, eredményei és indoklása.
- `tools/mi_osszevetes.py`: a két szolgáltató válaszai egymás mellett, ugyanazokon a kérdéseken (belső HTML-jelentés).
- Adatkezelési tájékoztató: az Anthropic mint adatfeldolgozó, adattovábbítás az USA-ba.
- Napi adatfrissítés: rendeletek letöltése a szentendre.hu-ról, szövegkinyerés a Nextcloud PDF-ekből.
- Adattár: SQLite, ékezetfüggetlen teljes szöveges kereséssel.
- Statikus API: `/api/v1/meta.json`, `/api/v1/rendeletek.json`, `/api/v1/rendeletek/<id>.json`.
- Élő API: `/api/v1/kereses`, `/api/v1/kerdes`, dokumentáció: `/api/v1/docs`.
- Szerver: RackForest VPS (Budapest), Caddy (HTTPS, csonkolt IP-naplózás), systemd időzítő, telepítő szkript.
- Napi titkosított mentés egy másik EU-országba (restic, `deploy/mentes.sh`, `szentendrei-mentes.timer`): adatigénylések és adattár, 14 napi, 8 heti, 12 havi megőrzés, havi visszaolvasási ellenőrzés.
- Licenc: a kód EUPL-1.2 (`LICENSE`), az adatok CC BY 4.0 (`LICENSE-DATA`); SPDX-azonosító a forrásfájlokban.
- `meta.json`: új mezők `licenc_kod` és `licenc_adat` (a meglévő `licenc` mező megmarad, visszafelé kompatibilis).
- Két tároló: a nyilvános adat (`rendeletek/`, `szoveg/`, `futasok/`, `api/v1/`) a `szentendrei-adatok` tárolóba kerül, amelyet csak a szerver ír (telepítési kulccsal); a kódtárolóba adat nem kerül. Beállítás: `SZENTENDREI_ADATOK`, egyszeri átállás: `deploy/adattarolo-beallitas.sh`.
- Automatikus frissítés címkére: `deploy/frissites.sh`, `szentendrei-frissites.timer` (tízpercenként); függőségek, rendszerfájlok, API-újraindítás és ellenőrzés, hiba esetén visszaállás az előző címkére.
- Weboldal: kezdőlap kulcsszavas keresővel (MI nélkül), Adatforrások, Nyílt adat és API, Adatkezelési tájékoztató (tervezet), Impresszum; a lapokat a `tools/oldalak.py` állítja elő.
- Saját tárhelyről betöltött betűk (Public Sans, Bricolage Grotesque, OFL-1.1), szigorú tartalombiztonsági szabály (CSP), süti nélkül.
- A webszerver-napló a keresett szót (`q`) nem rögzíti.
- A külső linkek (eredeti dokumentumok, források) új lapon nyílnak, képernyőolvasónak jelezve; az oldal saját menüje ugyanabban az ablakban marad.
- Letöltés: minden rendelet szövege egy kattintással .txt fájlként (fejléccel: cím, szám, dátum, eredeti dokumentum, forrás, licenc), az adata .json fájlként.
- `/api/v1/kereses`: új mező a találatokban: `van_szoveg` (visszafelé kompatibilis).
- Indulás előtti ellenőrzés: valódi 404-es hibaoldal, `robots.txt`, `sitemap.xml`, megosztási kép és Open Graph adatok (Facebook, Messenger előnézet), kanonikus címek.
- Gyorsítótár: a betűk egy évig, minden más mindig ellenőrizve (egy frissítés azonnal látszik).
- Akadálymentesség (axe, WCAG 2 AA): a görgethető táblázatok billentyűzettel is elérhetők és megnevezettek; mobilon nincs vízszintes kilógás (impresszum, adatforrások).
- Új forrás: a 2026-os képviselő-testületi határozatok (`pipeline/hatarozatok.py`): szám, tárgy, Nextcloud-link, szöveg; a dátumot a határozat szövegéből olvassuk ki. Ahol a város oldalán a link üres („#”), a határozat a tárgya szerint kereshető, és ezt jelezzük. Statikus API: `/api/v1/hatarozatok.json`, `/api/v1/hatarozatok/<id>.json`; `meta.json`: `hatarozatok`, `hatarozatok_szoveggel`.
- Új forrás: társadalmi vitára bocsátott rendelettervezetek (`pipeline/tervezetek.py`): tárgy, ülésnap, véleményezési határidő, a vélemények címzettje, a tervezet szövege; a városi oldalról lekerült tervezeteket is megőrizzük. Kezdőlap: „Most véleményezhető” doboz, amíg van nyitott határidő. API: `/api/v1/tervezetek.json`, `/api/v1/tervezetek/<id>.json`.
- Új forrás: a hatályos rendeletek (`pipeline/hatalyos.py`): a város listája (56 rendelet, 2001-től), a szöveg a Nemzeti Jogszabálytárból egységes szerkezetben, a módosításokat jelző lábjegyzetekkel és a mellékletek linkjeivel (hetente frissítve, időállapottal), ahol pedig a város a saját fájlmegosztójára linkel, ott a PDF-ből. API: `/api/v1/hatalyos.json`, `/api/v1/hatalyos/<id>.json`; `meta.json`: `hatalyos`, `hatalyos_szoveggel`.
- Új oldal: Adattár (`/adattar/`), fülekkel típusonként (Rendeletek, Határozatok, Hatályos rendeletek, Tervezetek); minden fül saját címen, gyorsszűrővel (a link megőrzi: `?szukit=`) és 25-ös lapozással. Az Adatforrások oldalon csak a források listája maradt, darabszámmal és linkkel az Adattárba. A lábléc menüjében új pont: Adattár.
- Kereső: szűrés típusra legördülő listával (Mindenben / Rendeletek / Hatályos rendeletek / Határozatok / Rendelettervezetek), `/api/v1/kereses?tipus=`; több témacímke (közbeszerzés, ingatlan, egészségügy, oktatás, kultúra, turizmus, sport, cégek, pályázat, képviselő-testület).
- Tesztek: `tests/` (rendeletlista-feldolgozás, adattár-építés, ékezetfüggetlen keresés, furcsa bemenetek), GitHub Actions minden feltöltésnél.

## 0.2.1–0.2.10 – teszt
- 0.2.10: Impresszum: tárhelyszolgáltató RackForest Zrt. (Budapest).
- 0.2.9: Impresszum pontosítása.
- 0.2.8: Impresszum: szervezet és kapcsolati cím.
- 0.2.7: Adatigénylések oldal a láblécben, szakértői jelentkezési űrlap.
- 0.2.6: Új beszélgetés gomb (visszavonható) és morzsamenü az aloldalakon.
- 0.2.5: Licencek (EUPL-1.2, CC BY 4.0) az ÁSZF-ben és a láblécben.
- 0.2.4: Egységes belső margó, háromállású megjelenésváltó.
- 0.2.3: Sötét/világos váltó, menü a láblécben, kilenc adatforrás, beépített pillanatkép.
- 0.2.2: Működő menü és belső linkek, kitöltött impresszum.
- 0.2.1: Arculat: Házsor logó, Bricolage Grotesque + Public Sans, Művésztelep paletta.

## 0.2.0 – teszt
- A szentendrei.hu demó weboldala a claude.ai-on: chates kereső, letölthető válaszok, jogi oldalak.

## 0.1.0 – teszt
- Projektindítás: vezérlőpult, verziókezelés, napló, első források.
