# SPDX-License-Identifier: EUPL-1.2
"""A weboldal statikus HTML-lapjainak előállítása közös fejléccel és lábléccel.

Futtatás a tároló gyökeréből:  python3 tools/oldalak.py
A kimenet a site/*.html; a lapok tartalmát itt kell szerkeszteni, nem a kész HTML-ben.
"""
import pathlib

try:  # csomagként (api, tesztek) és szkriptként (python3 tools/oldalak.py) is
    from tools.mukodes import KOZTERULETEK as MUKODES_KOZTERULETEK
    from tools.mukodes import TARTALOM as TARTALOM_MUKODES
except ImportError:
    from mukodes import KOZTERULETEK as MUKODES_KOZTERULETEK
    from mukodes import TARTALOM as TARTALOM_MUKODES

SITE = pathlib.Path(__file__).resolve().parents[1] / "site"

LOGO = """<svg viewBox="0 0 89 72" aria-hidden="true"><path class="l1" d="M4 64 V41 L11 34 L18 41 V64 Z"/><rect class="lw" x="9" y="46" width="4" height="5"/><path class="l2" d="M21 64 V25 L28 18 L35 25 V64 Z"/><rect class="lw" x="26" y="30" width="4" height="5"/><path class="l3" d="M38 64 V35 L45 28 L52 35 V64 Z"/><rect class="lw" x="43" y="40" width="4" height="5"/><path class="l4" d="M55 64 V17 L62 10 L69 17 V64 Z"/><rect class="lw" x="60" y="22" width="4" height="5"/><path class="l5" d="M72 64 V31 L79 24 L86 31 V64 Z"/><rect class="lw" x="77" y="36" width="4" height="5"/><rect class="l3" x="2" y="67" width="85" height="3"/></svg>"""

FEJLEC = f"""<a class="skip" href="#tartalom">Ugrás a tartalomra</a>
<div class="notofficial"><div class="wrap"><b>Nem az önkormányzat oldala.</b> Független, állampolgári kezdeményezés – a város nyilvános adatait teszi kereshetővé.</div></div>
<header class="top">
  <div class="wrap bar">
    <a class="logo" href="/" aria-label="szentendrei.hu – kezdőlap">
      {LOGO}
      <span><span class="word">szentendrei.hu</span><span class="slogan">Ami nyilvános, az kereshető.</span></span>
    </a>
    <div class="fej-gombok">
    <a class="ai-gomb" href="/" aria-label="AI-kereső a címlapon" title="Vissza a címlapra, az AI-keresőhöz">AI</a>
    <div class="megjelenes">
      <button type="button" class="megjelenes-gomb" id="megjelenesGomb" aria-expanded="false" aria-controls="megjelenesPanel">Megjelenés</button>
      <div class="megjelenes-panel" id="megjelenesPanel" role="group" aria-label="Megjelenési beállítások" hidden>
        <fieldset><legend>Téma</legend>
          <div class="valaszto" data-beallitas="tema">
            <button type="button" data-ertek="auto">Automatikus</button>
            <button type="button" data-ertek="light">Világos</button>
            <button type="button" data-ertek="dark">Sötét</button>
            <button type="button" data-ertek="kontraszt">Nagy kontraszt</button>
          </div>
        </fieldset>
        <fieldset><legend>Betűméret</legend>
          <div class="valaszto" data-beallitas="betu">
            <button type="button" data-ertek="normal" aria-label="Normál betűméret">A</button>
            <button type="button" data-ertek="nagy" aria-label="Nagy betűméret"><span class="a-nagy">A</span></button>
            <button type="button" data-ertek="nagyobb" aria-label="Még nagyobb betűméret, tágasabb elrendezés"><span class="a-nagyobb">A</span></button>
          </div>
        </fieldset>
        <fieldset class="kiegeszitok"><legend>Kiegészítők</legend>
          <label class="kapcsolo"><input type="checkbox" id="kockaMod"> <span><b>Kocka mód</b><br><small>Technikai részletek: API-hívás, nyers JSON, modell, tokenek</small></span></label>
          <label class="kapcsolo"><input type="checkbox" id="jogaszMod"> <span><b>Jogász mód</b><br><small>Keresés dokumentumtípus szerint (rendelet, határozat, tervezet)</small></span></label>
        </fieldset>
      </div>
    </div>
    </div>
  </div>
</header>"""

# Kísérleti oldal: tájékoztató ablak az első látogatáskor. A döntést (mindent elfogad / MI nélkül használja)
# a böngésző jegyzi meg (localStorage, verziózva: ha a szöveg érdemben változik, a KISERLETI_VERZIO emelésével
# újra megkérdezzük). A lábléc „Kísérleti beállítás” linkje bármikor újra megnyitja.
KISERLETI_VERZIO = "1"
KISERLETI = f"""<dialog class="kiserleti" id="kiserleti" data-kiserleti-verzio="{KISERLETI_VERZIO}" aria-labelledby="kiserletiCim" aria-describedby="kiserletiSzoveg">
  <h2 id="kiserletiCim">Kísérleti oldal</h2>
  <div id="kiserletiSzoveg">
    <p>A szentendrei.hu egy magánszemély önkéntes, <b>kísérleti</b> projektje, nem az önkormányzat oldala. Az adatokat gép gyűjti a város nyilvános oldalairól, ezért hiányosak vagy hibásak lehetnek. A hiteles forrás mindig az eredeti dokumentum: minden tételnél belinkeljük.</p>
    <p>Az MI-kereső válaszait mesterséges intelligencia írja, és tévedhet. Az oldalt <b>saját felelősségére</b> használja: a válaszok és az adatok pontosságáért, teljességéért nem vállalunk felelősséget. Döntés előtt mindig nézze meg az eredeti dokumentumot.</p>
    <p>Ahogy az interneten általában, itt is utat járnak be az adatok: az MI-keresőnek feltett kérdése a válasz elkészítéséhez a kiválasztott szolgáltatóhoz kerül (az Európai Unióba vagy az USA-ba). Mi a kérdéseket nem tároljuk, de ne írjon bele személyes adatot. Részletek: <a href="/adatkezeles">Adatkezelés</a>.</p>
    <p><b>MI nélkül</b> is használhatja az oldalt: a kulcsszavas kereső és az Adattár működik, és a kérdései nem jutnak el külső szolgáltatóhoz.</p>
  </div>
  <div class="kiserleti-gombok">
    <button type="button" class="btn" id="kiserletiIgen" autofocus>Elfogadom</button>
    <button type="button" class="btn masodlagos" id="kiserletiMiNelkul">MI nélkül használom</button>
  </div>
  <p class="kiserleti-megj"><a id="kiserletiNem" href="https://szentendre.hu/">Kilépés a város hivatalos oldalára (szentendre.hu)</a></p>
</dialog>"""

LABLEC = """<footer><div class="wrap">
  <nav class="foot" aria-label="Oldalak">
    <a href="/">Kereső</a>
    <a href="/adattar/">Adattár</a>
    <a href="/ugyintezes">Ügyintézés</a>
    <a href="/hev">HÉV</a>
    <a href="/idojaras">Időjárás</a>
    <a href="/parkolas">Parkolás</a>
    <a href="/hulladek">Hulladéknaptár</a>
    <a href="/kozterulet/">Közterületek</a>
    <a href="/javitas">Javítás</a>
    <a href="/mukodes">Működés</a>
    <a href="/adatkezeles">Adatkezelés</a>
    <a href="/impresszum">Impresszum</a>
    <a href="#kiserleti" id="kiserletiBeallitas">Kísérleti beállítás</a>
  </nav>
  <div class="foot-meta">
    <span>szentendrei.hu <span data-verzio></span>. Kód: <a href="https://github.com/molnardanielders/szentendrei-adattar/blob/main/LICENSE">EUPL-1.2</a>, adatok: <a href="https://creativecommons.org/licenses/by/4.0/deed.hu">CC BY 4.0</a>.</span>
    <span>A hivatalos oldal: <a href="https://szentendre.hu/">szentendre.hu</a></span>
  </div>
</div></footer>"""


ALAP = "https://szentendrei.hu"
# A térkép: Leaflet (BSD-2) a saját tárhelyről, külső szolgáltató nélkül.
PARKOLAS_FEJ = """<link rel="stylesheet" href="/vendor/leaflet-1.9.4/leaflet.css">
<script src="/vendor/leaflet-1.9.4/leaflet.js" defer></script>
<script src="/parkolas.js" defer></script>
<script src="/tajekoztato.js" defer></script>
"""
JAVITAS_FEJ = '<script src="/javitas.js" defer></script>\n'  # 2026-12-28: magyarázó oldal, térkép nélkül; a feladatok az /app/-ban
HIANYLISTA_FEJ = '<script src="/hianylista.js" defer></script>\n'
HULLADEK_FEJ = PARKOLAS_FEJ.replace('<script src="/parkolas.js" defer></script>',
                                    '<script src="/terkep.js" defer></script>\n<script src="/hulladek.js" defer></script>')


# A Működés rovat (2027-01-02): az Áttekintés, a modulok leírása és a rendszerről szóló oldalak. A láblécben csak a
# Működés link van; a rovat minden oldalának tetején ugyanaz a menü. A régi oldalak címe nem változott.
MUKODES_MENU = {"/mukodes": "Áttekintés", "/mukodes/kozteruletek": "Közterületek modul", "/adatforrasok": "Adatforrások",
                "/nyilt-adat": "Nyílt adat és API", "/celok": "Célok", "/hianylista": "Hiánylista", "/javitas": "Javítás"}
MUKODES_RESZEI = {k: v for k, v in MUKODES_MENU.items() if k != "/mukodes"}


def mukodes_menu(utvonal: str) -> str:
    if utvonal not in MUKODES_MENU:
        return ""
    jelol = ' aria-current="page"'
    elemek = "".join(f'<li><a href="{ut}"{jelol if ut == utvonal else ""}>{nev}</a></li>' for ut, nev in MUKODES_MENU.items())
    return (f'<nav class="wrap mukodes-menu" aria-label="A szentendrei.hu működése">'
            f'<a class="mm-cim" href="/mukodes">A szentendrei.hu működése</a><ul>{elemek}</ul></nav>\n')


def lap(cim: str, leiras: str, tartalom: str, utvonal: str = "/", indexelheto: bool = True, fej: str = "") -> str:
    teljes = cim if cim.startswith("szentendrei.hu") else f"{cim} – szentendrei.hu"
    tartalom = mukodes_menu(utvonal) + tartalom
    robot = "" if indexelheto else '<meta name="robots" content="noindex">\n'
    return f"""<!DOCTYPE html>
<!-- SPDX-License-Identifier: EUPL-1.2 – a tools/oldalak.py állítja elő, ne kézzel szerkeszd. -->
<html lang="hu">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{teljes}</title>
<meta name="description" content="{leiras}">
<meta name="color-scheme" content="light dark">
{robot}<link rel="canonical" href="{ALAP}{utvonal}">
<meta property="og:type" content="website">
<meta property="og:locale" content="hu_HU">
<meta property="og:site_name" content="szentendrei.hu">
<meta property="og:title" content="{teljes}">
<meta property="og:description" content="{leiras}">
<meta property="og:url" content="{ALAP}{utvonal}">
<meta property="og:image" content="{ALAP}/megosztas.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="preload" href="/fonts/public-sans-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/style.css">
<script src="/app.js" defer></script>
{fej}</head>
<body>
{FEJLEC}
<main id="tartalom">
{tartalom}
</main>
{LABLEC}
{KISERLETI}
</body>
</html>
"""


OLDALAK = {
    "index.html": ("szentendrei.hu – ami nyilvános, az kereshető",
                   "Szentendre nyilvános önkormányzati adatai egy helyen, kereshetően. Független, állampolgári kezdeményezés.",
                   """<div class="wrap csevego">
  <div class="hello">
    <h1>Keressen Szentendre nyilvános adataiban.</h1>
    <p>Az önkormányzati rendeletekben (a ma hatályosakban is, 2001-ig visszamenőleg), a képviselő-testület határozataiban, a véleményezhető rendelettervezetekben a testületi és bizottsági ülések anyagaiban és a városi cégek közzétett dokumentumaiban keresünk, és minden találat mellé odatesszük az eredeti dokumentumot. A régebbi évek feldolgozása éjszakánként halad; az adatigénylések hamarosan.</p>
  </div>
  <div class="status" id="status" aria-live="polite"><span>Adattár betöltése…</span></div>
  <section class="kiemelt" id="velemenyezheto" hidden aria-live="polite"></section>
  <!-- A beszélgetés és a találatok a bevezetés alatt gördülnek; a beviteli mező alul, rögzítve marad. -->
  <section class="kerdezz" id="kerdezz" role="tabpanel" aria-labelledby="fulMi" hidden>
    <div class="beszelgetes" id="beszelgetes" aria-live="polite"></div>
  </section>
  <section id="kulcsPanel" role="tabpanel" aria-labelledby="fulKulcs">
    <section class="results" id="talalatok" aria-live="polite"></section>
  </section>
  <div class="bevitel" id="bevitel">
    <div class="mod-valto" id="modValto" role="tablist" aria-label="Keresési mód" hidden>
      <button type="button" role="tab" id="fulMi" aria-controls="kerdezz" aria-selected="true">Kérdezzen <span class="pill be">MI · próba</span></button>
      <button type="button" role="tab" id="fulKulcs" aria-controls="kulcsPanel" aria-selected="false" tabindex="-1">Kulcsszó</button>
    </div>
    <div id="kerdesBevitel" hidden>
      <form class="kerdes-form" id="kerdesForm">
        <label for="kerdesMezo" class="sr">Kérdése</label>
        <textarea id="kerdesMezo" rows="1" maxlength="1000" required placeholder="Írja be a kérdését…"></textarea>
        <button class="btn kuld" type="submit" aria-label="Kérdezek">Kérdezek</button>
      </form>
      <div class="bevitel-sor">
        <span class="modell-valaszto" id="modellDoboz" hidden><label for="modellValaszto">Modell</label>
          <select id="modellValaszto"></select></span>
        <button class="link-gomb" type="button" id="ujBeszelgetes" hidden>Új beszélgetés</button>
        <span class="bevitel-megj">Az MI (<span id="miSzolgaltato">Claude, Anthropic</span>) tévedhet: nézze meg a forrást. A kérdést nem tároljuk, de ne írjon bele személyes adatot. <a href="/adatkezeles">Adatkezelés</a></span>
      </div>
    </div>
    <div id="kulcsBevitel">
      <form class="search" id="keresoForm" role="search" action="/" method="get">
        <label for="q" class="sr">Keresett szó</label>
        <input id="q" name="q" type="search" placeholder="Pl. parkolás, költségvetés, építési szabályzat" autocomplete="off" enterkeyhint="search">
        <button class="btn" type="submit">Keresés</button>
      </form>
      <div class="bevitel-sor szuro jogasz-csak">
        <label for="tipus">Miben keressünk:</label>
        <select id="tipus" name="tipus" form="keresoForm">
          <option value="">Mindenben</option>
          <option value="rendelet">Rendeletek (2004-től)</option>
          <option value="hatalyos">Hatályos rendeletek</option>
          <option value="hatarozat">Határozatok</option>
          <option value="tervezet">Rendelettervezetek</option>
          <option value="ulesanyag">Ülésanyagok (előterjesztések, jegyzőkönyvek)</option>
          <option value="cegdok">Városi cégek dokumentumai</option>
        </select>
      </div>
    </div>
  </div>
  <noscript><p class="err">A kereséshez JavaScript kell. Az adatok enélkül is elérhetők: <a href="/adatforrasok">Adatforrások</a>.</p></noscript>
</div>"""),

    "adatforrasok.html": ("Adatforrások", "Honnan származnak a szentendrei.hu adatai, és mi van már az adattárban.",
                          """<div class="wrap page">
  <h1>Adatforrások</h1>
  <p>Innen gyűjtjük az adatokat. Minden forrás nyilvános; letöltéskor kíméljük a forrás szerverét (saját azonosító, szünet a kérések között), és minden tételnél hivatkozunk az eredeti dokumentumra. Vitás esetben mindig az eredeti, hivatalos dokumentum az irányadó.</p>
  <div class="tbl" tabindex="0" role="region" aria-label="Adatforrások (táblázat)"><table>
    <thead><tr><th>Forrás</th><th>Állapot</th><th>Az adattárban</th></tr></thead>
    <tbody>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/2026-os-rendeletek"><strong>Önkormányzati rendeletek, 2004-től</strong></a><span class="src-what">A rendeletek száma, kihirdetési dátuma, címe és dokumentuma. A tárgyév a város honlapjáról jön (naponta), a 2004–2025-ös évfolyamok a város <a href="https://archiv.szentendre.hu/varoshaza/hivatali-kozerdeku-adatok/tevekenysegre-mukodesre-vonatkozo-adatok/kepviselo-testuleti-ulesek/rendeletek-eves-bontasban/">régi honlapjáról</a> (hetente ellenőrizve); a régi Word-fájlok szövegét is kinyerjük.</span><span class="src-what" data-ellenorzes="rendeletek"></span></td><td><span class="pill be">Bekötve</span></td><td><a href="/adattar/rendeletek" data-darab="rendeletek">megnézem</a></td></tr>
      <tr><td><a href="https://ph.szentendre.hu/nextcloud/"><strong>A Polgármesteri Hivatal fájlmegosztója</strong></a><span class="src-what">A rendeletek és határozatok PDF-jei; ezekből nyerjük ki a teljes szöveget. Az eredeti fájlokat saját archívumban is megőrizzük, így akkor is kereshetők maradnak, ha a forrásból eltűnnek.</span></td><td><span class="pill be">Bekötve</span></td><td>–</td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/hatalyos-rendeletek"><strong>Hatályos rendeletek</strong></a><span class="src-what">A ma érvényes rendeletek listája, a korábbi évekből is (a legrégebbi 2001-es); a szövegük a Nemzeti Jogszabálytárból vagy a város fájlmegosztójáról.</span><span class="src-what" data-ellenorzes="hatalyos"></span></td><td><span class="pill be">Bekötve</span></td><td><a href="/adattar/hatalyos" data-darab="hatalyos">megnézem</a></td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/hatarozatok/2026-os-hatarozatok"><strong>Képviselő-testületi határozatok, 2003-tól</strong></a><span class="src-what">A testület döntései (és a 2020–2021-es veszélyhelyzeti polgármesteri döntések): számuk, tárgyuk, dátumuk és szövegük. A város évfolyamonként közli a határozatok címét, a szövegüket pedig egy fájlmegosztó-mappában; mindkettőt bekötöttük. A tárgyévet naponta, a korábbiakat hetente nézzük meg; a régebbi évfolyamok szövege fokozatosan, éjszakánként töltődik le. Ahol a mappában sincs fájl, csak a tárgy kereshető.</span><span class="src-what" data-ellenorzes="hatarozatok"></span></td><td><span class="pill be">Bekötve</span></td><td><a href="/adattar/hatarozatok" data-darab="hatarozatok">megnézem</a></td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/tarsadalmi-vitara-bocsatott-rendelettervezetek"><strong>Társadalmi vitára bocsátott rendelettervezetek</strong></a><span class="src-what">A még el nem fogadott rendeletek tervezete, a véleményezési határidővel és a vélemények címzettjével; a lekerült tervezeteket is megőrizzük.</span><span class="src-what" data-ellenorzes="tervezetek"></span></td><td><span class="pill be">Bekötve</span></td><td><a href="/adattar/tervezetek" data-darab="tervezetek">megnézem</a></td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/kepviselo-testulet/testuleti-ulesek"><strong>Testületi és bizottsági ülések anyagai</strong></a><span class="src-what">Meghívók, előterjesztések, jegyzőkönyvek és interpellációk a város fájlmegosztójáról (2013-tól, kb. 2550 fájl, sok ZIP-ben). Saját archívumba mentjük őket, kibontjuk, és a szövegüket kereshetővé tesszük – a szkennelt anyagokat szövegfelismeréssel; a feldolgozás éjszakánként halad, a legfrissebb évektől. A szöveget változtatás nélkül közöljük, ahogy a város közzétette; ha egy anyagban jogellenesen közzétett személyes adat szerepel, a „Személyes adatot jelzek” gombbal jelezheti (lásd az <a href="/adatkezeles#ulesanyagok">adatkezelési tájékoztatót</a>).</span><span class="src-what" data-ellenorzes="ulesanyagok" data-cimke="A fájlmegosztó utoljára ellenőrizve"></span><span class="src-what" data-ellenorzes="ulesdokumentumok" data-cimke="A szövegfeldolgozás utoljára futott"></span></td><td><span class="pill reszben">Részben</span></td><td>–</td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/kepviselo-testulet"><strong>Képviselő-testület</strong></a><span class="src-what">Képviselők, bizottságok, tisztségviselők – a közfeladatot ellátók nyilvános adatai.</span></td><td><span class="pill terv">Tervezett</span></td><td>–</td></tr>
      <tr><td><strong>Testületi ülések videói</strong><span class="src-what">Leirat készül belőlük, a lakossági felszólalók neve nélkül.</span></td><td><span class="pill terv">Tervezett</span></td><td>–</td></tr>
      <tr><td><a href="https://njt.jog.gov.hu/"><strong>Nemzeti Jogszabálytár</strong></a><span class="src-what">A hatályos rendeletek egységes szerkezetű szövege, a módosításokat jelző lábjegyzetekkel; hetente frissítjük.</span></td><td><span class="pill be">Bekötve</span></td><td>–</td></tr>
      <tr><td><a href="https://mohubudapest.hu/szentendre"><strong>Hulladéknaptár (MOHU Budapest Zrt.)</strong></a><span class="src-what">A házhoz menő szelektív és zöldhulladék-gyűjtés körzetei, napjai és utcái 2026-ra, valamint a lomtalanítás, a hulladékudvar és az ügyfélszolgálat adatai. A kommunális hulladék utcánkénti napja a korábbi szolgáltató (Városi Szolgáltató Zrt.) 2025. II. félévi naptárából származik, mert a MOHU szerint 2026-ban nem változott, és a 2026-os naptár csak térképen közli. Évente frissítjük; hogy megjelent-e új naptár, naponta nézzük. Térképen, utcánként: <a href="/hulladek">Hulladéknaptár térképen</a>.</span><span class="src-what" data-ellenorzes="hulladeknaptar"></span></td><td><span class="pill be">Bekötve</span></td><td>–</td></tr>
      <tr><td><a href="/ugyintezes"><strong>Ügyintézési helyek és egészségügy</strong></a><span class="src-what">A kormányablakok, a járási hivatal osztályai, a városháza és a városi ügyfélszolgálatok, a szakrendelő, az orvosi ügyelet és a gyógyszertárak címe, telefonszáma és nyitvatartása. Naponta töltjük le a <a href="https://kormanyhivatalok.hu/kormanyhivatalok/pest/megye/szentendre">kormányhivatal</a>, a <a href="https://szentendre.hu/kapcsolat">város</a> és a <a href="https://www.szeirendelo.hu/kapcsolat/">szakrendelő</a> oldaláról, a kormányhivatal és a város ügyfélfogadást érintő közleményeivel együtt; minden hely mellett ott a forrása.</span><span class="src-what" data-ellenorzes="ugyintezes"></span></td><td><span class="pill be">Bekötve</span></td><td><a href="/ugyintezes">megnézem</a></td></tr>
      <tr><td><a href="/hev"><strong>HÉV (H5)</strong></a><span class="src-what">A H5-ös HÉV szentendrei indulásai a következő hét napra a <a href="https://bkk.hu/bkk-partnerek/egyeb/gtfs-menetrendi-adatok-programozoknak/">BKK nyilvános menetrend-adatbázisából</a> (csak akkor töltjük le, ha változott), a HÉV-et érintő hírek a BKK, a MÁVINFORM és a város oldaláról, valamint a város HÉV-ről szóló döntései a saját adattárunkból.</span><span class="src-what" data-ellenorzes="hev"></span></td><td><span class="pill be">Bekötve</span></td><td><a href="/hev">megnézem</a></td></tr>
      <tr><td><a href="/idojaras"><strong>Időjárás</strong></a><span class="src-what">A mostani idő, az óránkénti és a 7 napos előrejelzés az <a href="https://open-meteo.com/">Open-Meteo</a> nyílt szolgáltatásából (CC BY 4.0), a riasztás a Szentendrei járásra és a figyelmeztető előrejelzés Pest megyére a <a href="https://odp.met.hu/">HungaroMet nyílt adattárából</a>, változtatás nélkül. Negyedóránként frissül; ha egy forrás egy óránál tovább nem válaszol, az üzemeltető levelet kap.</span><span class="src-what" data-ellenorzes="idojaras"></span></td><td><span class="pill be">Bekötve</span></td><td><a href="/idojaras">megnézem</a></td></tr>
      <tr><td><a href="https://www.vszzrt.hu/kozerdeku-adatok/"><strong>Városi Szolgáltató Nonprofit Zrt. – közérdekű adatok</strong></a><span class="src-what">A város cégének közzétett dokumentumai a törvényi közzétételi lista szerint: beszámolók, üzleti tervek, 5 millió Ft feletti szerződések, javadalmazás, közbeszerzés, távhő-adatok – szöveggel kereshetően, naponta frissítve. Az eredeti fájlokat saját archívumban is megőrizzük. A szerződések táblázata és a hírek később jönnek.</span><span class="src-what" data-ellenorzes="ceg-vsz"></span></td><td><span class="pill reszben">Részben</span></td><td><a href="/?q=VSZ">megnézem</a></td></tr>
      <tr><td><a href="https://www.openstreetmap.org/copyright"><strong>OpenStreetMap</strong></a><span class="src-what">Szentendre közterületei: utcanevek, csatlakozó utcák, egyirányúság. Az MI-kereső ebből tudja, hogy egy utca létezik-e, és melyik parkolási szabály vonatkozhat rá; kiegészíti a város saját közterület-jegyzéke. Hetente frissítjük. © OpenStreetMap-közreműködők, ODbL 1.0 licenccel: a <a href="/api/v1/kozteruletek.json">közterület-adat</a> is ezzel a licenccel használható.</span><span class="src-what" data-ellenorzes="kozteruletek"></span></td><td><span class="pill be">Bekötve</span></td><td>–</td></tr>
    </tbody>
  </table></div>
  <p>A begyűjtött dokumentumok típusonként az <a href="/adattar/">Adattár</a> oldalon böngészhetők és tölthetők le.</p>
  <h2 id="forrasfigyeles">Forrásfigyelés</h2>
  <p>Minden forrásnál feltüntetjük, mikor néztük meg utoljára. Naponta ellenőrizzük, hogy a forrásoldalak elérhetők-e, és a már begyűjtött dokumentumok eredetijét is sorra nézzük (naponta néhány százat, kímélő módon). Ha egy dokumentum eltűnik a forrásból, vagy a város már nem sorolja fel, nálunk megmarad: mellette jelezzük, mióta nem érhető el, és hogy a szöveg a saját, megnevezett napon készült másolatunkból származik.</p>
  {SZERVEZETEK}
</div>"""),

    "nyilt-adat.html": ("Nyílt adat és API", "A szentendrei.hu adatai gépileg olvasható formában: statikus JSON, keresési API, teljes git-előzmény.",
                        """<div class="wrap page">
  <h1>Nyílt adat és API</h1>
  <p>Minden, amit az oldalon lát, gépileg olvasható formában is elérhető, ingyen, regisztráció nélkül. Építsen rá saját elemzést, alkalmazást, hírlevelet.</p>
  <h2>Végpontok</h2>
  <div class="tbl" tabindex="0" role="region" aria-label="Végpontok (táblázat)"><table>
    <thead><tr><th>Cím</th><th>Mit ad</th></tr></thead>
    <tbody>
      <tr><td><a href="/api/v1/meta.json"><code>/api/v1/meta.json</code></a></td><td>Verzió, a legutóbbi frissítés ideje, darabszámok, források.</td></tr>
      <tr><td><a href="/api/v1/rendeletek.json"><code>/api/v1/rendeletek.json</code></a></td><td>Minden rendelet adatai (szöveg nélkül).</td></tr>
      <tr><td><code>/api/v1/rendeletek/&lt;id&gt;.json</code></td><td>Egy rendelet a teljes szöveggel, pl. <a href="/api/v1/rendeletek/rendelet-2026-04.json"><code>rendelet-2026-04</code></a>.</td></tr>
      <tr><td><a href="/api/v1/hatarozatok.json"><code>/api/v1/hatarozatok.json</code></a></td><td>Minden képviselő-testületi határozat adatai (szöveg nélkül).</td></tr>
      <tr><td><code>/api/v1/hatarozatok/&lt;id&gt;.json</code></td><td>Egy határozat a szövegével, pl. <a href="/api/v1/hatarozatok/hatarozat-2026-001.json"><code>hatarozat-2026-001</code></a>.</td></tr>
      <tr><td><a href="/api/v1/hatalyos.json"><code>/api/v1/hatalyos.json</code></a></td><td>A ma hatályos rendeletek (a város listája szerint), a Jogszabálytár időállapotával (<code>idoallapot</code>); egy rendelet egységes szerkezetű szövege: <code>/api/v1/hatalyos/&lt;id&gt;.json</code>.</td></tr>
      <tr><td><a href="/api/v1/tervezetek.json"><code>/api/v1/tervezetek.json</code></a></td><td>A társadalmi vitára bocsátott rendelettervezetek: tárgy, ülésnap, véleményezési határidő (<code>hatarido</code>, budapesti idő), a vélemények címzettje.</td></tr>
      <tr><td><a href="/api/v1/kozteruletek.json"><code>/api/v1/kozteruletek.json</code></a></td><td>Szentendre közterületei: név, csatlakozó közterületek, egyirányúság az OpenStreetMap szerint (<code>egyiranyu_osm</code>, nem hivatalos), és hogy szerepel-e a város közterület-jegyzékében (<code>varosi_jegyzek</code>). Licenc: ODbL 1.0, © OpenStreetMap-közreműködők.</td></tr>
      <tr><td><a href="/api/v1/kereses?q=parkol%C3%A1s"><code>/api/v1/kereses?q=…</code></a></td><td>Teljes szöveges keresés (ékezet nélkül is), legfeljebb 50 találat (<code>limit</code>); csak egy típusban: <code>tipus=rendelet</code>, <code>tipus=hatarozat</code>, <code>tipus=hatalyos</code>, <code>tipus=tervezet</code>, <code>tipus=cegdok</code> vagy <code>tipus=ulesanyag</code>.</td></tr>
      <tr><td><a href="/api/v1/ulesdokumentumok.json"><code>/api/v1/ulesdokumentumok.json</code></a></td><td>A testületi és bizottsági ülések anyagai (szöveg nélkül): testület vagy bizottság (<code>testulet</code>), ülésnap (<code>datum</code>, ha ismert, különben <code>ules_honap</code>), a forrás (<code>url</code>, ZIP-nél a ZIP-en belüli útvonal: <code>belso_ut</code>). Egy anyag a szövegével: <code>/api/v1/ulesdokumentumok/&lt;id&gt;.json</code>. A szöveg változtatás nélkül, ahogy a város közzétette.</td></tr>
      <tr><td><code>forras_elerhetetlen</code>, <code>forrasbol_eltunt</code>, <code>sajat_masolat</code></td><td>Ha egy dokumentum eredetije már nem érhető el a forrásnál (dátum: mióta), vagy a forrás már nem sorolja fel (dátum: mióta), a tétel mellett ezek a mezők jelzik; a <code>sajat_masolat</code> a saját archivált másolatunk napja, ebből származik a szöveg.</td></tr>
      <tr><td><a href="/api/v1/ellenorzes.json"><code>/api/v1/ellenorzes.json</code></a></td><td>Forrásonként a legutóbbi ellenőrzés napja (<code>forrasok</code>), akkor is, ha az adat nem változott.</td></tr>
      <tr><td><a href="/api/v1/docs"><code>/api/v1/docs</code></a></td><td>Az élő API interaktív leírása (OpenAPI).</td></tr>
    </tbody>
  </table></div>
  <h2>Az egész adattár letöltése</h2>
  <p>A teljes adattár, minden napi változással, egy nyilvános git-tárolóban van: <a href="https://github.com/molnardanielders/szentendrei-adatok">github.com/molnardanielders/szentendrei-adatok</a>. Az előzményből látszik, mi változott és mikor.</p>
  <h2>Felhasználási feltételek</h2>
  <p>Az adatok a <a href="https://creativecommons.org/licenses/by/4.0/deed.hu">CC BY 4.0</a> licenc szerint szabadon felhasználhatók, akár üzleti célra is, a forrás megjelölésével: „Forrás: szentendrei.hu”. A jogszabályok és más hivatalos iratok szövege nem áll szerzői jogi védelem alatt; a licenc arra vonatkozik, amit a projekt hozzátesz (rendezés, metaadatok, kinyert szövegek). Vitás esetben az eredeti, hivatalos dokumentum az irányadó.</p>
  <p>Kérjük, ne terhelje túl a szervert: ha sokat kérdez, töltse le inkább a git-tárolót. A forráskód az <a href="https://github.com/molnardanielders/szentendrei-adattar">EUPL-1.2</a> nyílt licenc alatt bárkinek szabadon átvehető, más településre is.</p>
</div>"""),

    "adatkezeles.html": ("Adatkezelési tájékoztató", "Milyen adatot kezel a szentendrei.hu a látogatókról, és milyen jogai vannak.",
                         """<div class="wrap page">
  <h1>Adatkezelési tájékoztató</h1>
  <h2>Röviden</h2>
  <p>Nem kell regisztrálnia, nem használunk sütit, nem mérjük a látogatottságot külső szolgáltatóval, és nem töltünk be semmit más szerverről (a betűtípusokat is magunk szolgáljuk ki). A keresett szavakat és az MI-keresőnek feltett kérdéseket nem tároljuk.</p>
  <h2>Az adatkezelő</h2>
  <p>Molnár Dániel Ders magánszemély, az oldal üzemeltetője. Kapcsolat: <a href="mailto:johogy@szentendrei.hu">johogy@szentendrei.hu</a>.</p>
  <h2>Milyen adatot kezelünk Önről</h2>
  <div class="tbl" tabindex="0" role="region" aria-label="Kezelt adatok (táblázat)"><table>
    <thead><tr><th>Adat</th><th>Cél és jogalap</th><th>Meddig</th></tr></thead>
    <tbody>
      <tr><td>Szervernapló: csonkított IP-cím (IPv4 esetén az utolsó két szám nélkül), időpont, a lekért oldal (a keresett szó nélkül), a böngésző típusa</td><td>Az üzemeltetés biztonsága, hibakeresés, a túlterhelés kivédése; jogos érdek (GDPR 6. cikk (1) f)</td><td>7 nap, utána automatikusan törlődik</td></tr>
      <tr><td>A keresett szó</td><td>A találatok előállítása; csak a kérés idejére</td><td>Nem tároljuk</td></tr>
      <tr><td>Az MI-keresőnek feltett kérdés és a beszélgetés előzménye</td><td>A válasz elkészítése: a kérdés a releváns dokumentumrészletekkel együtt az MI-szolgáltatóhoz kerül (lásd lent), amely a választ megírja; az Ön kérésére</td><td>Mi nem tároljuk. A szolgáltató a saját feltételei szerint törli (az Anthropic alapesetben 30 napon belül)</td></tr>
      <tr><td>A „Kísérleti oldal” ablakban hozott döntése (mindent elfogadott, vagy MI nélkül használja), a saját böngészőjében</td><td>Hogy ne kérdezzük meg minden oldalon újra, és MI nélküli módban ne jelenjen meg az MI-kereső; a szerverre nem jut el</td><td>Amíg a böngészőben nem törli</td></tr>
      <tr><td>A választott MI-modell, a saját böngészőjében</td><td>Az Ön kérésére jegyezzük meg, hogy legközelebb is az legyen kiválasztva; a szerverre csak a kérdéssel együtt jut el</td><td>Amíg a böngészőben nem törli</td></tr>
      <tr><td>Az MI-kereső napi költsége (összeg és a kérdések száma naponta)</td><td>A költségkeret betartása; személyes adatot nem tartalmaz</td><td>Az elszámoláshoz szükséges ideig</td></tr>
      <tr><td>„Segítek!” hozzászólás a <a href="/hianylista">Hiánylista</a> oldalon: a téma, hogy hol látta a dokumentumot, a megjegyzés, és ha választ kér, az e-mail-címe</td><td>A hiányzó dokumentumok felkutatása és a keresés módszerének javítása; a szerver a hozzászólást e-mailben továbbítja nekünk, és nem tárolja. Az e-mail-címet csak a válaszhoz használjuk, az Ön hozzájárulásával (GDPR 6. cikk (1) a), amelyet bármikor visszavonhat. Az IP-címét csak a memóriában számoljuk (hány üzenet érkezett), sehová nem írjuk</td><td>A levél a postafiókunkban a feldolgozás után legfeljebb egy évig; az IP-alapú számláló legfeljebb egy napig, a memóriában</td></tr>
      <tr><td>Fiók a szentendrei API webappban (<a href="/app/">/app/</a>): az e-mail-címe, a választott neve (becenév, valódi név vagy az alapértelmezett „Javító #számsor”), a belépések ideje</td><td>Belépés jelszó nélkül (az e-mail-címére küldött linkkel vagy kóddal), a beküldött javítások ellenőrzött feldolgozása, és ha egy javítással kapcsolatban kérdésünk van, a kapcsolatfelvétel. Jogalap: az Ön hozzájárulása (GDPR 6. cikk (1) a), amelyet a fiók létrehozásával ad meg, és bármikor visszavonhat. Az e-mail-címét nem adjuk tovább, nem tesszük közzé, és hírlevelet nem küldünk. A belépő linkből, a kódból és a munkamenetből csak a lenyomatukat (SHA-256) tároljuk. A visszaélések kivédésére az IP-címét csak a memóriában számoljuk, sehová nem írjuk</td><td>Amíg kéri a fiók törlését (johogy@szentendrei.hu); a belépő link 60 percig, a munkamenet 30 napig érvényes, a lejártakat töröljük</td></tr>
      <tr><td>A webappban beküldött javítás: a választott lehetőség, a leírás, a térképen jelölt pont, a beküldés ideje, és hogy elfogadtuk-e</td><td>A térképek és a közterületnevek pontosítása. A javítást ellenőrizzük; az elfogadott javítás név és e-mail-cím nélkül bekerül a nyilvános adatok közé (<a href="/api/v1/emberi-javitasok.json">emberi-javitasok.json</a>), és a közterület oldalán jelezzük, hogy emberi javítás történt. A pontjait csak Ön látja. (A korábbi, belépés nélküli javaslatküldés e-mailben jutott el hozzánk, a szerver azt nem tárolta; a levelet a feldolgozás után legfeljebb egy évig őrizzük.)</td><td>A szentendrei.hu adatainak részeként megőrizzük; ha törli a fiókját, a javítás név nélkül marad meg</td></tr>
      <tr><td>A javításhoz csatolt fotó (pl. utcatábla, kereszteződés), és ha a telefon rögzítette, a fotó helyadata (GPS-koordináta) és készítési ideje; ha a fotó az alkalmazás kamerájával készül, és nincs benne helyadat, a telefon helye a fotózás pillanatában</td><td>A javítás bizonyítéka: a helyadatos fotó megmutatja, hol áll a tábla. Kérjük, ne legyen rajta felismerhető ember vagy rendszám; ha mégis, küldés előtt kitakarhatja. A telefon kicsinyíti a képet, a szerver metaadat nélkül újrakódolva tárolja, a helyadatot és a készítés idejét külön rögzíti. A fotót nem tesszük közzé, csak a javítás ellenőrzéséhez nézzük meg</td><td>A képfájlt a javítás elbírálása után, legkésőbb 30 nap múlva töröljük; utána csak az marad meg, hogy helyadatos fotó készült, és hol</td></tr>
      <tr><td>A webappban a tartózkodási helye, ha engedélyezi</td><td>Csak a telefonján használjuk, hogy a legközelebbi feladatot ajánljuk; ehhez a szerverre nem jut el. Kivétel: ha az alkalmazás „Fotót készítek” gombjával fotóz, és a fotóba nem kerül helyadat, a fotózás pillanatának helyét a fotóval együtt, a fotó helyeként elküldjük (a fotó alatt ki is írjuk). (A fotó saját helyadata más: azt Ön küldi el a fotóval.)</td><td>Nem tároljuk; a telefon csak az app használata közben kérdezi le</td></tr>
      <tr><td>A webappban, a saját böngészőjében: a belépés (munkamenet-azonosító), mely feladatokat végezte el vagy hagyta ki, és a net nélkül beküldött, még el nem ment javítások</td><td>Hogy ne kelljen mindig belépnie, ne kapja újra ugyanazt a feladatot, és a javítás elmenjen, amint lesz internet</td><td>A munkamenet 30 napig vagy a kilépésig; a többi, amíg a böngészőben nem törli; a félretett javítás az elküldéséig</td></tr>
      <tr><td>A választott megjelenés (téma, betűméret, kocka és jogász mód), a saját böngészőjében</td><td>A kérésére jegyezzük meg; a szerverre nem jut el</td><td>Amíg a böngészőben nem törli</td></tr>
    </tbody>
  </table></div>
  <p>Ha e-mailt ír nekünk, a levelét és a címét csak a válaszhoz használjuk, és az ügy lezárása után legfeljebb egy évig őrizzük.</p>
  <p>Ugyanez vonatkozik a hibajegyre: az MI-válasz alatti „Hibát jelzek” gomb csak egy előre kitöltött levelet nyit meg az Ön saját levelezőprogramjában (a kérdéssel, a válasszal, a modell nevével és a források azonosítójával); az oldal ebből semmit nem küld el és nem tárol, a levelet Ön nézi át és Ön küldi el, ha akarja. A beérkezett hibajegyet a hiba kijavításához használjuk.</p>
  <h2>Adatfeldolgozók és más szolgáltatók</h2>
  <h3>Tárhely</h3>
  <p>A szerver a RackForest Zrt. budapesti adatközpontjában fut (1132 Budapest, Victor Hugo utca 11.); az adatok az Európai Unióban maradnak.</p>
  <h3>Mentés</h3>
  <p>A szerverről naponta titkosított mentés készül a Hetzner Online GmbH németországi (falkensteini) adatközpontjába, hogy egy meghibásodás után vissza tudjuk állítani az adatokat. A mentés a szerveren titkosítódik, a Hetzner a tartalmát nem látja. Látogatói adatot nem tartalmaz (a szervernaplót nem mentjük), csak a hozzánk írt adatigénylési levelezést és a szakértői jelentkezéseket. A régi mentések legkésőbb egy év után törlődnek.</p>
  <h3>Az MI-kereső modelljei</h3>
  <p>Az MI-kereső válaszát alapesetben a Claude írja; a kérdezőmező alatt másik modell is választható; a figyelmeztetés mindig megnevezi a szolgáltatót. A választott szolgáltatóhoz csak a kérdése, a beszélgetés előzménye és a nyilvános dokumentumok részletei jutnak el, az IP-címe és más azonosító nem.</p>
  <ul>
    <li><b>Mistral Large</b> – Mistral AI (Franciaország), az EU-s végponton: a feldolgozás az Európai Unióban marad.</li>
    <li><b>Claude Haiku</b> és <b>Claude Sonnet</b> – Anthropic (Anthropic PBC, USA, és európai leányvállalata): az adattovábbítás az Európai Unión kívülre (az USA-ba) az Anthropic adatfeldolgozási feltételei és általános szerződési feltételek alapján történik.</li>
    <li><b>Claude Opus</b> – Anthropic: később, bejelentkezett kutatók számára. A bejelentkezéshez szükséges adatok kezeléséről a funkció indulása előtt kiegészítjük ezt a tájékoztatót.</li>
  </ul>
  <p>Ha nem szeretné, ne használja az MI-keresőt: a kulcsszavas kereső nélküle is működik.</p>
  <h3>A forráskód és az adattár nyilvános tárolói</h3>
  <p>A szentendrei.hu forráskódja és nyilvános adattára két helyen is elérhető: a <a href="https://github.com/molnardanielders">GitHubon</a> (GitHub Inc., a Microsoft leányvállalata, USA) és tükörként a <a href="https://codeberg.org/molnardanielders">Codebergen</a> (Codeberg e.V., Berlin, Németország). Ezekre a tárolókra csak nyilvános dokumentumok, a belőlük készült adatok és a program kódja kerül; a látogatók adatai (keresések, kérdések, naplók) nem. Ha a tárolókat felkeresi, ott az adott szolgáltató saját adatkezelési tájékoztatója vonatkozik Önre. A változtatások mellett az üzemeltető neve szerepel.</p>
  <h2>A közzétett dokumentumokban szereplő személyek</h2>
  <p>A forrásdokumentumokban nevek is szerepelhetnek. Háromféleképpen kezeljük őket:</p>
  <ul>
    <li><b>Közfeladatot ellátók</b> (polgármester, alpolgármester, jegyző, képviselők, a hivatal munkatársai): a feladatkörükkel összefüggő adataik közérdekből nyilvánosak (Infotv. 26. § (2)), a nevüket közöljük.</li>
    <li><b>Akik a hivatásuk gyakorlása közben szerepelnek</b> (például az önkormányzat megbízásából dolgozó ingatlan-értékbecslő vagy egy köztéri műalkotás alkotója): a nevüket csak ott közöljük, ahol a szakmájuk mellett állnak. Ezek az adatok a közpénzek felhasználásával, illetve az önkormányzati vagyonnal való gazdálkodással kapcsolatosak, ezért közérdekből nyilvánosak (Infotv. 27. § (3)). Ha ugyanez a személy egy másik dokumentumban a saját ügyében szerepel, ott a nevét nem közöljük.</li>
    <li><b>Magánszemélyek a saját ügyükben</b> (kérelmező, bérlő, vevő, fellebbező): a magánügyre utaló dokumentumokban (kérelem, bérlet, tartozás, fellebbezés és hasonló) a nevüket gépileg „magánszemély” szóra cseréljük a címben és a szövegben is. Ez a kereső, a dokumentumoldalak és a nyilvános adattár szövegeiben is így van. Az eredeti a város közzétételében olvasható, ahová mindig linkelünk. A később készülő ülésleiratokban a magánszemélyeket a szerepükkel jelöljük.</li>
  </ul>
  <p>A gépi csere nem tökéletes. Ha mégis olyan név jelenik meg, aminek nem kellene, jelezze a „Személyes adatot jelzek” gombbal vagy írjon nekünk, és soron kívül intézkedünk.</p>
  <h3 id="ulesanyagok">A testületi és bizottsági ülések anyagai</h3>
  <p>Az önkormányzat a nyilvános ülések meghívóit, előterjesztéseit és jegyzőkönyveit a saját fájlmegosztóján közzéteszi; ezek a törvény szerint közérdekű vagy közérdekből nyilvános adatok, amelyek szabadon megismerhetők és terjeszthetők. Ezeket mindig a forrás linkjével tesszük kereshetővé. A tartalmukon nem változtatunk, kivéve a magánszemélyek nevét a magánügyes anyagokban, a fenti módon. Az egyéb kitakarás a közzétevő önkormányzat feladata.</p>
  <p>Ha egy ilyen anyagban magánszemély személyes adata szerepel, azt a városi közzétételből vesszük át; ebben az esetben a kezelés célja a közügyek átláthatósága, jogalapja a jogos érdek (GDPR 6. cikk (1) bekezdés f) pont). Érdekmérlegelésünk szerint a közvagyonnal és a közpénzekkel kapcsolatos döntések ellenőrizhetősége erős közérdek, a magánszemélyek saját ügyeiben viszont a személyiségi jogaik elsőbbséget élveznek: ezért közöljük a szerepükben eljárók nevét, és cseréljük a magánszemélyekét. A neveket nem emeljük ki külön mezőbe, és névlistát vagy személyre szűrést nem készítünk.</p>
  <ul>
    <li><b>Ha jogellenesen közzétett személyes adatot talál</b> (például egy kitakarás elmaradt), a dokumentum alatti „Személyes adatot jelzek” gombbal, vagy a <a href="mailto:johogy@szentendrei.hu">johogy@szentendrei.hu</a> címen jelezheti. A dokumentumot <strong>3 munkanapon belül</strong> levesszük a nyilvános oldalról, és ha a jelzés megalapozott, értesítjük az önkormányzatot is, hogy a saját közzétételét javíthassa. A jelző adatait csak az ő hozzájárulásával adjuk tovább; a gombbal a levél másolatát maga is elküldheti a város jegyzőjének.</li>
    <li><b>Ha a város levesz vagy kicserél egy anyagot</b>, mi is követjük: a levett anyag a nyilvános oldalon nem jelenik meg tovább, a kicserélt (például kitakart) változat szövege lép a régi helyébe.</li>
    <li>A levett anyagok eredeti fájlját a saját archívumunkban megőrizzük, de nyilvánosan nem tesszük elérhetővé.</li>
  </ul>
  <p>A jelzéseket a jelzés kezeléséhez használjuk, és az ügy lezárása után legfeljebb egy évig őrizzük.</p>
  <h2>Az Ön jogai</h2>
  <p>Kérhet tájékoztatást arról, milyen adatát kezeljük, kérheti a helyesbítését, törlését vagy kezelésének korlátozását, és tiltakozhat a kezelés ellen. Írjon a fenti címre; egy hónapon belül válaszolunk.</p>
  <p>Panaszt tehet a Nemzeti Adatvédelmi és Információszabadság Hatóságnál (1055 Budapest, Falk Miksa utca 9–11.; postacím: 1363 Budapest, Pf. 9.; <a href="https://naih.hu">naih.hu</a>), és bírósághoz is fordulhat.</p>
</div>"""),

    "celok.html": ("Célok", "Kérdések, amelyekre a szentendrei.hu-nak válaszolnia kellene – és hogy most hol tartunk.",
                   """<div class="wrap page">
  <h1>Célok</h1>
  <p>Ezek nem mások kérdései – kérdéseket nem tárolunk –, hanem a fejlesztőé: ezekre szeretnénk, hogy az oldal jól, a forrás megjelölésével válaszoljon. Mellettük őszintén leírjuk, hol tartunk. Az állapotot az MI-kereső éles kipróbálásával állapítjuk meg (legutóbb: 2026. december 9., Claude Haiku modellel).</p>
  <div class="tbl" tabindex="0" role="region" aria-label="Célok és állapotuk (táblázat)"><table>
    <thead><tr><th>Kérdés</th><th>Állapot</th></tr></thead>
    <tbody>
      <tr><td><strong>Mikor viszik el a szemetet az XY utcában?</strong></td><td><span class="pill be">Működik</span><span class="src-what">Megmondja a kommunális hulladék napját, a szelektív gyűjtés dátumait és a körzetet, a MOHU hulladéknaptárából. Fenntartás: a kommunális hulladék napja a korábbi szolgáltató naptárán alapul, a MOHU szerint 2026-ban nem változott; ezt a válasz is jelzi.</span></td></tr>
      <tr><td><strong>Mikor van lomtalanítás?</strong></td><td><span class="pill be">Működik</span><span class="src-what">Elmondja, hogy évente egyszer, házhoz menő rendszerben, előre egyeztetett időpontban van, hogyan lehet időpontot kérni, és mik a feltételek (a hulladékgazdálkodási rendeletből). Közös, városszintű lomtalanítási nap nincs.</span></td></tr>
      <tr><td><strong>Szombaton nyitva van a hulladékudvar?</strong></td><td><span class="pill be">Működik</span><span class="src-what">Megmondja a nyitvatartást és a címet a MOHU hulladéknaptárából. Ünnepnapi eltérést még nem ismer.</span></td></tr>
      <tr><td><strong>Szerepelek valamilyen dokumentumban, amit a város nyilvánosságra hozott?</strong></td><td><span class="pill be">Működik</span><span class="src-what">Az MI személyekről szándékosan nem ad listát, és nem is állítja, hogy valaki szerepel vagy nem szerepel, mert csak néhány dokumentumot lát. Ehelyett elmondja, hogy a nevére a keresőben maga is rákereshet (a teljes szöveg kereshető), és ha olyat talál, aminek nem kellene nyilvánosnak lennie, hogyan jelezheti. (Az első tesztben még félrevezetően „nem szerepel”-t mondott; december 9-én javítottuk.)</span></td></tr>
      <tr><td><strong>Hogyan tudom kitakartatni a nevemet egy nyilvános dokumentumból, ha nem vagyok közszereplő?</strong></td><td><span class="pill be">Működik</span><span class="src-what">Az MI elmondja a menetét: a dokumentum alatti „Személyes adatot jelzek” gomb vagy e-mail, 3 munkanapon belül levesszük, megalapozott jelzésnél értesítjük az önkormányzatot, és az eredeti közzétételt csak az önkormányzat javíthatja (<a href="/adatkezeles#ulesanyagok">adatkezelési tájékoztató</a>). (Az első tesztben még csak általános tanácsot adott; december 9-én javítottuk.)</span></td></tr>
      <tr><td><strong>Mennyibe kerül a parkolás az XY utcában?</strong></td><td><span class="pill be">Működik</span><span class="src-what">A ma hatályos parkolási rendeletből megmondja az utca zónáját és díját (pl. Duna korzó szakaszonként: 780 Ft/óra, 600 Ft/óra, 2 400 Ft/alkalom; Dumtsa Jenő utca: 2 400 Ft/alkalom), a pótdíjat, és külön kezeli a KRESZ szerinti bírságot. (Az első tesztekben egy 2022-es módosító rendelet elavult díját mondta, a Dumtsa Jenő utcát pedig díjmentesnek; december 9-én javítottuk, és a hatályos szöveggel összevetve ellenőriztük.)</span></td></tr>
      <tr><td><strong>Behajthatok az XY utcába az AB utca felől?</strong></td><td><span class="pill reszben">Részben</span><span class="src-what">Megmondja, melyik védett övezetbe tartozik az utca, és hogy oda behajtási hozzájárulással lehet behajtani. Hogy egy utca melyik irányból járható (egyirányúság, behajtani tilos tábla), az nincs a város dokumentumaiban; ehhez forgalmi adat kell, például az OpenStreetMapből. Ez későbbi feladat.</span></td></tr>
      <tr><td><strong>Kérhetek méltányosságot, ha megbüntettek parkolásért?</strong></td><td><span class="pill reszben">Részben</span><span class="src-what">A rendeletben szereplő mentesítéseket elmondja (pl. a jegy utólagos bemutatása 3 munkanapon belül, a rendszám elírása), és külön kezeli a pótdíjat és a KRESZ szerinti bírságot. Hivatalt már nem nevez meg a dokumentumokon kívüli tudásból. Hogy van-e külön méltányossági eljárás a pótdíjra, azt a dokumentumokból nem tudja megállapítani; ez lehet, hogy adathiány.</span></td></tr>
      <tr><td><strong>Hány óvoda van Szentendrén, és hol van még szabad hely?</strong></td><td><span class="pill reszben">Részben</span><span class="src-what">Az első felére jól válaszol: egy intézmény, a Szentendre Városi Óvodák, nyolc feladatellátási hellyel, a tagóvodák nevével. Szabad férőhelyről nincs nyilvános, friss adat: a 2025-ös előterjesztés várható létszámait elmondja, de jelzi, hogy ebből nem számolható szabad hely. Ehhez adatigénylés kell; a beiratkozási hirdetményt is figyelni szeretnénk.</span></td></tr>
      <tr><td><strong>Mikor lesz a következő testületi ülés, és mi lesz a napirenden?</strong></td><td><span class="pill be">Működik</span><span class="src-what">Megmondja a következő ülés napját, kezdését és helyét (legutóbb: 2026. december 17., 15 óra, Városháza, Díszterem), és összefoglalja a napirendet a meghívóból, forrással. Ha a következő ülés meghívója még nincs kint, ezt kimondja, és nem találgat. (Az első változat még nem tudta, melyik nap a „ma”; december 9-én javítottuk.)</span></td></tr>
    </tbody>
  </table></div>
  <h2>Későbbi célok</h2>
  <p>Egészségügyi kérdéseket (például hogy rendel-e ma a háziorvos) egyelőre szándékosan nem veszünk fel: egy ilyen kérdés maga is érzékeny adatot árulhat el a kérdezőről. Akkor térünk vissza rá, amikor az MI a saját szerverünkön fut, és a kérdés nem hagyja el azt.</p>
  <p>Ha egy válasz hibás vagy hiányos, az MI-válasz alatti „Hibát jelzek” gombbal szólhat; a javítás után itt is frissítjük az állapotot.</p>
</div>"""),

    "impresszum.html": ("Impresszum", "A szentendrei.hu üzemeltetője és tárhelyszolgáltatója.",
                        """<div class="wrap page">
  <h1>Impresszum</h1>
  <dl class="imp">
    <dt>Üzemeltető</dt><dd>Molnár Dániel Ders, magánszemély</dd>
    <dt>Kapcsolat</dt><dd><a href="mailto:johogy@szentendrei.hu">johogy@szentendrei.hu</a></dd>
    <dt>Tárhelyszolgáltató</dt><dd>RackForest Zrt., 1132 Budapest, Victor Hugo utca 11.; <a href="mailto:info@rackforest.hu">info@rackforest.hu</a>, +36 1 211 0044</dd>
    <dt>Jelleg</dt><dd>Független, nem kereskedelmi célú állampolgári kezdeményezés. <strong>Nem Szentendre Város Önkormányzatának oldala</strong>, és nem helyettesíti azt; a hivatalos oldal: <a href="https://szentendre.hu/">szentendre.hu</a>.</dd>
    <dt>Forráskód</dt><dd><a href="https://github.com/molnardanielders/szentendrei-adattar">github.com/molnardanielders/szentendrei-adattar</a> (EUPL-1.2)</dd>
    <dt>Verzió</dt><dd data-verzio>–</dd>
  </dl>
  <h2>A tartalomról</h2>
  <p>Az oldal nyilvánosan elérhető önkormányzati dokumentumokat gyűjt, rendez és tesz kereshetővé. A gépi feldolgozás tévedhet; jogi, pénzügyi vagy hivatalos ügyben mindig a hivatkozott eredeti dokumentum az irányadó. Ha hibát talál, írjon nekünk.</p>
  <p>Az ülésanyagokat változtatás nélkül közöljük, ahogy a város közzétette. Ha bennük olyan személyes adat szerepel, amelynek nem kellene nyilvánosnak lennie, a dokumentum alatti gombbal jelezheti nekünk és az önkormányzatnak is: így a jelzések az önkormányzati közzétételek minőségét is segítik (részletek az <a href="/adatkezeles#ulesanyagok">adatkezelési tájékoztatóban</a>).</p>
</div>"""),
}

def szervezetek_szakasz() -> str:
    """Az önkormányzati cégek és intézmények táblázata a pipeline/forrasok/szervezetek-szentendre.json alapján."""
    import html
    import json
    adat = json.loads((pathlib.Path(__file__).resolve().parents[1] / "pipeline" / "forrasok" / "szervezetek-szentendre.json").read_text(encoding="utf-8"))
    e = html.escape

    def sor(t: dict, tulajdon: bool) -> str:
        forras = " ".join(f'<a href="{e(u)}">[{i}]</a>' for i, u in enumerate(t["forras"], 1))
        regi = t.get("korabbi_forras") or []
        if regi:
            forras += " Korábbi forrás, már nem elérhető: " + " ".join(
                f'<a href="{e(k["url"])}" title="{e(k.get("megjegyzes", ""))}">[{i}]</a> (eltűnése észlelve: {e(k["eltunt_eszlelve"])})'
                for i, k in enumerate(regi, len(t["forras"]) + 1))
        return (f'<tr><td><a href="{e(t["honlap"])}"><strong>{e(t["nev"])}</strong></a><span class="src-what">{e(t["feladatok"])}'
                f'{" Tulajdonos: " + e(t["tulajdon"]) + "." if tulajdon else ""} Forrás: {forras}</span></td>'
                f'<td><span class="pill terv">Tervezett</span></td><td>–</td></tr>')

    def tabla(cim: str, sorok: str) -> str:
        return (f'<div class="tbl" tabindex="0" role="region" aria-label="{cim} (táblázat)"><table>'
                f'<thead><tr><th>{cim}</th><th>Állapot</th><th>Az adattárban</th></tr></thead><tbody>{sorok}</tbody></table></div>')

    return (f'<h2 id="szervezetek">Önkormányzati cégek és intézmények</h2>'
            f'<p>Ezek a szervezetek közfeladatot látnak el, ezért közérdekű adataikat maguk is közzéteszik (díjak, nyitvatartás, '
            f'szolgáltatási feltételek, beszámolók). Ezeket az adatokat a következő lépésekben kötjük be. A lista ellenőrizve: '
            f'{e(adat["ellenorizve"])}; a forrásoldalait naponta figyeljük, és változás esetén átnézzük; a PDF-forrásokat el is mentjük, hogy akkor is megmaradjanak, ha a forrás leveszi őket. A tulajdoni adatok a megjelölt forrás szerintiek, változás esetén a cégjegyzék az irányadó.</p>'
            + tabla("Gazdasági társaságok", "".join(sor(t, True) for t in adat["gazdasagi_tarsasagok"]))
            + tabla("Költségvetési szervek", "".join(sor(t, False) for t in adat["koltsegvetesi_szervek"])))


OLDALAK["parkolas.html"] = ("Parkolási zónák", "Szentendre parkolási zónái térképen: a mai rend és a 2027. január 1-jétől érvényes, díjakkal és a rendelet soraival.", """<div class="wrap page parkolas">
  <h1>Parkolási zónák</h1>
  <p class="alcim" id="pAlcim">A térkép betöltése…</p>
  <div class="p-vezerlo">
    <div class="p-kapcsolo" id="pKapcsolo" role="group" aria-label="Melyik rendelet szerint"></div>
    <form class="p-kereso" id="pKereso" role="search">
      <label class="sr" for="pUtca">Utca</label>
      <input id="pUtca" list="pUtcalista" placeholder="Utca keresése, pl. Bolgár utca" autocomplete="off">
      <datalist id="pUtcalista"></datalist>
      <button class="btn masodlagos" type="submit">Keres</button>
    </form>
    <button class="btn masodlagos" id="pHol" type="button">Hol vagyok?</button>
  </div>
  <p class="p-uzenet" id="pUzenet" role="status" aria-live="polite" hidden></p>
  <div id="pTerkep" class="p-terkep" role="region" aria-label="A parkolási zónák térképe"></div>
  <div class="p-jm" id="pJelmagyarazat"></div>
  <div class="p-figy" id="pFigyelmeztetes"></div>
  <details class="p-lista" id="pValtozas" hidden><summary></summary><ul></ul></details>
  <details class="p-lista" id="pKezi"><summary></summary><ul></ul></details>
  <p class="p-javitas"><a class="btn masodlagos" href="/javitas">Hibát lát, vagy tudja, hol van egy hiányzó tétel? Segítsen javítani</a></p>
  <section class="kt-resz tajekoztato" id="tajekoztato" data-kulcs="parkolas" hidden></section>
  <p class="p-forras">Térképadat: © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap-közreműködők</a> (ODbL). A zónák besorolása a rendelet 1. mellékletéből, gépi feldolgozással; a területeket a zóna utcáiból számoljuk. Letölthető: <a href="/api/v1/parkolasi-zonak.json">parkolasi-zonak.json</a>, <a href="/api/v1/terkepalap.json">terkepalap.json</a> (ODbL).</p>
</div>""")

OLDALAK["hulladek.html"] = ("Hulladéknaptár térképen", "Szentendre hulladéknaptára utcánként, térképen: melyik napon viszik a szelektív, a zöld és a kommunális hulladékot, a következő időpontokkal.", """<div class="wrap page hulladek">
  <h1>Hulladéknaptár térképen</h1>
  <p class="alcim" id="hAlcim">A térkép betöltése…</p>
  <div class="p-vezerlo">
    <div class="p-kapcsolo" id="hMod" role="group" aria-label="Melyik hulladék">
      <button type="button" data-mod="korzet" aria-pressed="true">Szelektív és zöld</button>
      <button type="button" data-mod="vegyes" aria-pressed="false">Kommunális</button>
    </div>
    <div class="p-kapcsolo" id="hEv" role="group" aria-label="Melyik év" hidden></div>
    <form class="p-kereso" id="hKereso" role="search">
      <label class="sr" for="hUtca">Utca</label>
      <input id="hUtca" list="hUtcalista" placeholder="Utca keresése, pl. Bükkös part" autocomplete="off">
      <datalist id="hUtcalista"></datalist>
      <button class="btn masodlagos" type="submit">Keres</button>
    </form>
    <button class="btn masodlagos" id="hHol" type="button">Hol vagyok?</button>
  </div>
  <p class="p-uzenet" id="hUzenet" role="status" aria-live="polite" hidden></p>
  <div id="hTerkep" class="p-terkep" role="region" aria-label="A hulladékgyűjtési körzetek térképe"></div>
  <div class="p-jm" id="hJelmagyarazat"></div>
  <div class="p-figy" id="hFigyelmeztetes"></div>
  <details class="p-lista" id="hNemRajzolt"><summary></summary><ul></ul></details>
  <section class="kt-resz tajekoztato" id="tajekoztato" data-kulcs="hulladek" hidden></section>
  <p class="p-forras">Térképadat: © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap-közreműködők</a> (ODbL). A körzetek és a napok a szolgáltató hulladéknaptárából, gépi feldolgozással; a területeket a körzet utcáiból számoljuk. Letölthető: <a href="/api/v1/hulladek-terkep.json">hulladek-terkep.json</a> (ODbL). Az MI-kereső is tud válaszolni: „Mikor viszik a szelektívet a … utcában?”</p>
</div>""")

OLDALAK["hianylista.html"] = ("Hiánylista", "Szentendrei önkormányzati dokumentumok, amelyekről tudjuk, hogy léteznek, de a szövegüket sehol nem találjuk – és hogy hol kerestük őket. Segítsen megtalálni!", """<div class="wrap page hianylista">
  <h1>Hiánylista</h1>
  <p class="alcim">Dokumentumok, amelyekről tudjuk, hogy léteznek, mert a város közli a címüket, de a szövegüket sehol nem találjuk. Mielőtt bármit adatigényléssel kérnénk ki, minden ismert helyen megkeressük; itt látszik, hol és mikor kerestük, és mit találtunk. Ha tudja, hol van valamelyik, vagy jobb módszert ismer: <a href="#segitek">segítsen!</a></p>
  <p class="p-uzenet" id="hlBetolt" role="status">A lista betöltése…</p>
  <div id="hlOsszesites"></div>
  <section class="kt-resz" id="modszertan"><h2>Hogyan keresünk</h2><ol id="hlModszertan"></ol>
    <p><small>A lista nem állítja, hogy a dokumentum nem létezik vagy jogellenesen hiányzik: csak azt, hogy ezzel a módszerrel nem találtuk. Állapotok: <b>nem találtuk</b> (sehol); <b>csak hivatkozás</b> (egy dokumentum a számával és dátumával hivatkozik rá, de a szövegét nem közli); <b>csak melléklete van fent</b> (a sorszámával csak melléklet nevű fájl van a mappában – lehet, hogy az maga a határozat, csak más a neve); <b>megvan a jegyzőkönyvben</b> (az ülés jegyzőkönyve szó szerint közli, tehát nyilvános, csak a hivatalos helyről hiányzik). Az „ÜRES” címmel szereplő sorszámok kimaradt számok, nem hiányok.</small></p></section>
  <div id="hlLista"></div>
  <section class="kt-resz" id="segitek"><h2>Segítek!</h2>
    <p>Tudja, hol van egy hiányzó dokumentum? Ismer egy helyet, ahol nem kerestük? Írja meg, és utánanézünk.</p>
    <form id="hlUrlap" class="hl-urlap" novalidate>
      <label for="hlTema">Téma</label>
      <select id="hlTema"><option value="modszertan">A keresés módszertana</option></select>
      <label for="hlHol">Hol látta a dokumentumot? <small>(link vagy leírás)</small></label>
      <input id="hlHol" maxlength="500" autocomplete="off">
      <label for="hlSzoveg">Megjegyzés</label>
      <textarea id="hlSzoveg" rows="4" maxlength="3000"></textarea>
      <label for="hlEmail">E-mail-cím, ha választ kér <small>(nem kötelező)</small></label>
      <input id="hlEmail" type="email" maxlength="200" autocomplete="email">
      <label class="hl-hozzajarulas"><input id="hlHozzajarulas" type="checkbox"> Hozzájárulok, hogy az e-mail-címemet a válaszhoz használják.</label>
      <div class="hl-csapda" aria-hidden="true"><label for="hlWeboldal">Weboldal</label><input id="hlWeboldal" tabindex="-1" autocomplete="off"></div>
      <button class="btn" type="submit">Elküldöm</button>
      <p class="p-uzenet" id="hlUzenet" role="status" aria-live="polite" hidden></p>
    </form>
    <p class="j-adatvedelem">Az üzenetet e-mailben kapjuk meg; a szerver nem tárolja. Részletek: <a href="/adatkezeles">adatkezelés</a>.</p>
  </section>
  <p class="p-forras">Adat: <a href="/api/v1/hianylista.json">hianylista.json</a> (CC BY 4.0). A lista éjjelente frissül.</p>
</div>""")

OLDALAK["javitas.html"] = ("Javítás", "Miért kell javítani a szentendrei.hu térképeit és közterületneveit? Honnan vesszük a közterületeket, milyen eltérésekbe futunk bele a város dokumentumaiban, mit javít a gép, és miért kell hozzá ember.", """<div class="wrap page javitas">
  <h1>Javítás</h1>
  <p class="j-bev">A szentendrei.hu minden adatot hivatalos forrásból vesz át, és gép köti össze őket: melyik rendelet melyik utcáról szól, melyik utcában mikor viszik a szemetet, hol kezdődik egy parkolási zóna. Ehhez minden forrásban fel kell ismerni a közterületek nevét. A források azonban nem egyformán írják ugyanazt az utcát, néha el is írják, és van, amit egyik sem tartalmaz. Ezen az oldalon elmagyarázzuk, hol és miért nem egyeznek a források, mit tud ebből a gép kijavítani, és miért kell a többihez helyismeret.</p>
  <div class="kiemelt j-most" id="jMost"><h2>Most</h2><p>Az adatok betöltése…</p></div>
  <p class="p-javitas"><a class="btn" href="/app/">Segítek javítani: a szentendrei API alkalmazás</a></p>

  <h2 id="forrasok">Honnan tudjuk, milyen közterületek vannak?</h2>
  <p>Szentendrének nincs egyetlen, mindenki által használt, géppel olvasható utcalistája. Öt forrásból rakjuk össze, és mindegyik más célra készült:</p>
  <ul class="j-lista">
    <li><b>A város elnevező határozatai.</b> Amikor a képviselő-testület (vagy veszélyhelyzetben a polgármester) elnevez vagy átnevez egy közterületet, a határozat kimondja az új nevet és a helyrajzi számot. Ezeket a gép az adattárunkban lévő határozatokból gyűjti ki (<a href="/api/v1/kozterulet-elnevezesek.json">kozterulet-elnevezesek.json</a>). Ez a leghitelesebb forrás: az így elnevezett közterület akkor is felkerül a listánkra, ha a többi forrásban még nem szerepel. A régebbi elnevezések azonban nem mind vannak meg az adattárban.</li>
    <li><b>OpenStreetMap.</b> Önkéntesek által szerkesztett, nyílt térkép: ebből tudjuk, hol fut egy utca, melyik utcákhoz csatlakozik, és egyirányú-e. Hetente frissítjük. Az új vagy ritkán járt utcák hiányozhatnak belőle, és a nevet sem mindig a hivatalos alakban írja.</li>
    <li><b>A Nemzeti Választási Iroda szavazóköri címjegyzéke.</b> A Központi Címregiszterből készül, ezért a lakott közterületek nevét hitelesen írja. Ha az OpenStreetMap másképp írja ugyanazt a nevet, ezt az alakot tekintjük mérvadónak. A lakatlan közterületek (terek, sétányok, külterületi utak) viszont hiányoznak belőle.</li>
    <li><b>A város saját közterület-jegyzéke:</b> a <a href="/dokumentum/hatalyos-2019-02">2/2019. (I. 22.) behajtási rendelet</a> 1. melléklete, egy táblázatos utcalista. Ez a város hivatalos felsorolása, de nem térkép: nem derül ki belőle, hol van az utca. A rendeletet 2027. január 1-jétől új rendelet váltja fel; a jegyzék utolsó változatát megőrizzük, mert a közterületek nevei ettől nem változnak.</li>
    <li><b>A tankerület iskolai felvételi körzetei.</b> A Váci Tankerületi Központ tanévenként utcánként felsorolja, melyik utca melyik általános iskola körzetébe tartozik (<a href="https://kk.gov.hu/download/4/a8/53000/VTK_Szentendre.pdf">PDF</a>). Ezt csak megerősítésnek használjuk: ha egy név itt szerepel, de a többi forrásban nem, azt külön megnézzük.</li>
  </ul>
  <p>Ha egy név egyik forrásban sem szerepel, az még nem jelenti, hogy nem létezik: lehet új utca, külterületi út vagy egy régi, azóta átnevezett közterület.</p>

  <h2 id="elteresek">Hol nem egyeznek a nevek?</h2>
  <p>A közterületneveket a város rendeleteiben, határozataiban, előterjesztéseiben és a szolgáltatók anyagaiban (például a hulladéknaptárban) keressük. Ezeket emberek írják, sietve, sokszor évtizedes sablonokból; a beszkennelt dokumentumok szövegét pedig gép olvassa ki. Mindkettő hibázik. A leggyakoribb eltérések, valódi példákkal a város dokumentumaiból:</p>
  <dl class="imp j-peldak">
    <dt>Elütés</dt><dd>„Dózsa Görgy út” (Dózsa György út), „Igantovity Jakov utca” (Ignatovity Jakov utca), „Szentlászálói út” (Szentlászlói út).</dd>
    <dt>Szövegfelismerési hiba</dt><dd>A beszkennelt oldalról a gép rosszul olvas ki betűket vagy szóközöket: „Piapcs utca” (Pipacs utca), „Szilvafa so r”.</dd>
    <dt>Régi vagy más írásmód</dt><dd>„Toldy köz” és „Toldi F. köz” (Toldi köz), „Vastag György utca” (Vastagh György utca), „Bogdáni út” (Bogdányi út).</dd>
    <dt>Más vagy hiányzó jelleg</dt><dd>„Ady Endre utca” és „Ady utca”, holott a hivatalos neve Ady Endre út; „Derecske utca” (Derecskei utca), „Boldogtanya út” (Boldogtanyai út).</dd>
    <dt>Rövid és hosszú alak</dt><dd>„Hunyadi János utca” (Hunyadi utca), „Ljubojevics utca” (Ljubojevics Demeter utca), „Ilosvai Varga I. utca” (Ilosvai Varga István utca).</dd>
    <dt>Két utca egy névben</dt><dd>„Bolgár-Kertész utca”, „Tegez-Táltos utca”, „Réti utca/ sétány”: két közterület közti hely vagy a kettő együtt. Hogy melyikről szól a dokumentum, az a szövegből vagy a helyszínről derül ki.</dd>
    <dt>Nem közterület</dt><dd>Városrészek, dűlők, telepek, külterületek: „Annavölgy”, „Kadacsúcs”, „Papsziget”, „Külterület (Kőhegy)”. Ezek valódi helyek, de nem utcák, ezért az utcalistában nem szerepelnek. Amelyik településrészként szerepel a <a href="https://www.ksh.hu/apps/hntr.main">KSH helységnévtárában</a> (például Annavölgy, Kőhegy, Sztaravoda), azt a gép felismeri.</dd>
    <dt>Nem ismert név</dt><dd>Olyan név, amelyhez hasonlót sem találunk a listákban, például a hulladéknaptárban szereplő „Marx Károly tér”. Lehet régi, azóta megváltozott név, új utca, vagy annyira elírt, hogy nem ismerhető fel.</dd>
  </dl>

  <h2 id="miert-nehez">Miért nehéz ezt gépi úton eldönteni?</h2>
  <ul class="j-lista">
    <li><b>Ugyanaz a név több közterületé.</b> Szentendrén van például Körte utca és Körte köz is. Ha a dokumentum csak annyit ír, „Körte”, vagy rossz jelleget ír, a gép nem tudja, melyikről van szó.</li>
    <li><b>A rövid nevek könnyen összetéveszthetők.</b> Egy-két betű eltéréssel a rövid névből egy másik, valóban létező utca lesz: „Vár utca” betűre közel áll az Avar utcához, „Róna utca” a Róka utcához. A gép ilyenkor csak javasolni tud, és a javaslat sokszor téves. Méréseink szerint négy–hét betűs neveknél minden negyedik elírásra egynél több létező utca illik.</li>
    <li><b>A döntéshez környezet kell.</b> Hogy a „Dózsa György utca” a Dózsa György út-e, azt a dokumentum tárgya, a környező utcák vagy a hulladéknaptár körzete segít eldönteni. Ezt a gép csak részben látja.</li>
    <li><b>A hiány nem bizonyíték.</b> Ha egy név egyik listában sincs, a gép nem tudja, hogy új utcáról, régi névről vagy hibáról van szó. Ezt csak az tudja, aki ismeri a helyet, vagy utánanéz.</li>
    <li><b>A dokumentum szövegét nem írjuk át.</b> A rendelet és a határozat jogi szöveg: a javított név mellett mindig látszik az eredeti, ahogy a forrásban áll. A javítás a keresést és a kapcsolatokat segíti, a forrást nem változtatja meg.</li>
  </ul>
  <p>A pontos közterületnév közérdek: ha egy rendeletben elírt név több helyre is illhet, az egy vitás ügyben gondot okozhat. Ezért ahol bizonytalanok vagyunk, inkább kérdezünk, mint hogy rosszul kössük össze.</p>

  <h2 id="parkolas">A parkolási zónatérkép</h2>
  <p>A parkolási rendelet a díjköteles szakaszokat szövegesen írja le, például „Alkotmány utca a Templom domb feljáró és a Kívánság tér között”. Ezt a gép az OpenStreetMap utcáira rajzolja. Ahol a rendeletben használt név a térképen másképp szerepel, vagy a szakasz határa nem egyértelmű, ott a térképre rajzolt változat bizonytalan, és helyismeret kell hozzá.</p>

  <h2 id="gep-es-ember">Mit javít a gép, és mit az ember?</h2>
  <p>Vannak és lesznek gépi javítások. Rögzített, ellenőrizhető szabályok szerint a gép kijavítja, amiben biztos lehet: az ékezet- és írásjel-eltérést, a kiírt rövidítést („u.” – utca), a rövid és hosszú alakot, ha csak egy jelölt van, és a hosszú nevek egybetűs elütését, ha nincs hozzá hasonló másik utca. Ilyenkor is megmarad az eredeti alak, és a javítás oka is látszik.</p>
  <p>A gépi javítás azonban nem helyettesíti az emberi döntést, csak kiegészíti, és átmenetileg kisegíti a funkciókat: hogy az utca oldala, a hulladéknaptár vagy a kereső addig se maradjon üres, amíg valaki el nem dönti. Ahol a szabályok szerint a gép nem lehet biztos, ott csak javasol, és a végső szó az emberé. Az emberi döntés minden gépi javítást felülír, és később sem írja felül a gép.</p>

  <h2 id="segitseg">Hogyan segíthet?</h2>
  <p>A javítási feladatokat a <a href="/app/">szentendrei API alkalmazásban</a> lehet elvégezni. Telefonra telepíthető, séta közben a legközelebbi feladatot ajánlja, és egy feladat egy-két perc. Ha arra jár, egy utcatábla vagy egy pillantás a helyszínre gyakran többet ér minden gépi szabálynál.</p>
  <h2 id="miert-nem-masolunk">Miért nem másoljuk át a nagy térképekről?</h2>
  <p>Kézenfekvőnek tűnhet, hogy a hiányzó vagy vitás neveket egyszerűen kikeressük a Google, az Apple vagy a Microsoft (Bing, Azure) térképén. Ezt nem tesszük. Ezeknek a szolgáltatásoknak a felhasználási feltételei nem engedik, hogy az adataikat lekérdezve saját adatbázisba mentsük, abból továbbadjuk, vagy egy másik térkép javítására használjuk. A szentendrei.hu közterület-adata pedig pontosan ilyen, szabadon továbbadható adatbázis.</p>
  <p>Ezért van szükség javításra. A „saját” térképünk az OpenStreetMap, amelyet bárki szabadon használhat és javíthat, és ezt egészítjük ki hiteles, nyilvános forrásokkal (a Nemzeti Választási Iroda címjegyzéke, a város rendeletei) és helyismerettel. Gépi megerősítésnek csak az ilyen forrásokat számítjuk: egy hiteles lista egy megerősítés, és ha további hiteles forrás válik szabadon elérhetővé, azt is bekötjük.</p>
  <p>A célunk, hogy a kijavított közterületeket visszaadjuk az OpenStreetMapnek, az ott érvényes szabályok szerint és a helyi térképezőkkel egyeztetve. Így mindenki hasznát veheti, és az önkormányzat is onnan frissítheti a saját nyilvántartását. Az OpenStreetMap is tiltja, hogy zárt térképekről másoljanak bele. Ezért kérjük, hogy a javításhoz Ön se a nagy térképeket használja, hanem azt, amit a helyszínen lát, egy utcatáblát vagy egy hivatalos dokumentumot.</p>

  <p class="p-forras">Gépi formában: <a href="/api/v1/kozterulet-nevek.json">kozterulet-nevek.json</a> (CC BY 4.0): minden nem pontosan egyező név, a javításunk és annak oka; a feladatok: <a href="/api/v1/feladatok.json">feladatok.json</a>. A szabályok részletesen: <a href="https://github.com/molnardanielders/szentendrei-adattar/blob/main/pipeline/nevfeloldas.py">nevfeloldas.py</a>.</p>
  <p class="p-forras">Térképadat: © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap-közreműködők</a> (ODbL). Ha valami az OpenStreetMapben hiányzik vagy hibás, azt ott is javíthatja: <a href="https://www.openstreetmap.org/">openstreetmap.org</a>.</p>
</div>""")

OLDALAK["ugyintezes.html"] = ("Ügyintézés Szentendrén",
                              "Szentendrei kormányablak, városháza, szakrendelő, orvosi ügyelet és gyógyszertárak: cím, telefon, nyitvatartás, naponta frissítve a hivatalos forrásokból.",
                              """<div class="wrap page ugyintezes">
  <h1>Ügyintézés Szentendrén</h1>
  <p class="alcim">Kormányablak, városháza, szakrendelő, orvosi ügyelet és gyógyszertárak egy helyen: cím, telefon, nyitvatartás. Az adatokat minden éjjel a hivatalos oldalakról töltjük le; minden hely mellett ott a forrása.</p>
  <p class="p-uzenet" id="uBetolt" role="status" aria-live="polite">Betöltés…</p>
  <div id="uTartalom"></div>
  <noscript><p class="err">Az oldalhoz JavaScript kell. Az adatok enélkül is elérhetők: <a href="/api/v1/ugyintezes.json">ugyintezes.json</a>.</p></noscript>
  <p class="p-forras">Gépi formában: <a href="/api/v1/ugyintezes.json" download>ugyintezes.json</a> (CC BY 4.0). Hibát talált? Írjon: <a href="mailto:johogy@szentendrei.hu">johogy@szentendrei.hu</a>.</p>
</div>""")
UGYINTEZES_FEJ = '<script src="/ugyintezes.js" defer></script>\n'

def _hev_utas(tipus: str, x: float, y: float, i: int) -> str:
    """Egy mosolygós utas az ablakban (x, y: a fej közepe)."""
    bor = ["hv-b1", "hv-b2", "hv-b3", "hv-b4"][i % 4]

    def arc(x, y, b, ruha="", r=8):
        return (f'<path class="hv-ruha {ruha}" d="M{x-12} {y+22} q0-12 12-12 q12 0 12 12 z"/>'
                f'<circle class="{b}" cx="{x}" cy="{y}" r="{r}"/>'
                f'<circle class="hv-szem" cx="{x-2.9}" cy="{y-0.8}" r="1.1"/><circle class="hv-szem" cx="{x+2.9}" cy="{y-0.8}" r="1.1"/>'
                f'<path class="hv-szaj" d="M{x-2.7} {y+2.8} q2.7 2.4 5.4 0"/>')
    if tipus == "konty":
        return f'<circle class="hv-haj2" cx="{x}" cy="{y-10}" r="4"/>' + arc(x, y, bor, "hv-r2") + \
               f'<path class="hv-haj2" d="M{x-8} {y-1} a8 8 0 0 1 16 0 q-8-5-16 0 z"/>'
    if tipus == "sapka":
        return arc(x, y, bor, "hv-r1") + f'<path class="hv-sapka" d="M{x-8} {y-2.5} a8 8 0 0 1 16 0 z M{x+5} {y-3.5} h6 v2.2 h-6 z"/>'
    if tipus == "kalap":
        return arc(x, y, bor, "hv-r3") + f'<path class="hv-haj1" d="M{x-12} {y-5} h24 v2.2 h-24 z M{x-6.5} {y-5} v-6 h13 v6 z"/>'
    if tipus == "olvas":
        return arc(x, y, bor, "hv-r1") + f'<path class="hv-haj1" d="M{x-8} {y-2} a8 8 0 0 1 16 0 q-4-3.5-8-3.5 q-4 0-8 3.5 z"/>' + \
               f'<path class="hv-konyv" d="M{x-9} {y+8} l9 2.6 l9-2.6 v7 l-9 2.6 l-9-2.6 z"/>'
    if tipus == "fulhallgato":
        return arc(x, y, bor, "hv-r2") + f'<path class="hv-haj2" d="M{x-8} {y-2} a8 8 0 0 1 16 0 z"/>' + \
               f'<path class="hv-fejhall" d="M{x-9} {y} a9 9 0 0 1 18 0"/><rect class="hv-fejhall-k" x="{x-11}" y="{y-2}" width="3.6" height="6" rx="1.8"/><rect class="hv-fejhall-k" x="{x+7.4}" y="{y-2}" width="3.6" height="6" rx="1.8"/>'
    if tipus == "szemuveg":
        return arc(x, y, bor, "hv-r3") + f'<path class="hv-haj3" d="M{x-8} {y-2} a8 8 0 0 1 16 0 q-5-2.5-16 0 z"/>' + \
               f'<circle class="hv-szemuveg" cx="{x-3}" cy="{y-0.8}" r="2.5"/><circle class="hv-szemuveg" cx="{x+3}" cy="{y-0.8}" r="2.5"/>'
    if tipus == "gyerekek":
        b2, b3 = ["hv-b1", "hv-b2", "hv-b3", "hv-b4"][(i + 1) % 4], ["hv-b1", "hv-b2", "hv-b3", "hv-b4"][(i + 2) % 4]
        return arc(x - 7, y + 5, b2, "hv-r2", 6) + arc(x + 7, y + 4, b3, "hv-r1", 6) + f'<path class="hv-haj1" d="M{x-13} {y+3.5} a6 6 0 0 1 12 0 z"/>'
    if tipus == "kutya":
        return (arc(x - 6, y, bor, "hv-r3") + f'<path class="hv-haj1" d="M{x-14} {y-2} a8 8 0 0 1 16 0 z"/>'
                f'<ellipse class="hv-kutya" cx="{x+9}" cy="{y+9}" rx="6" ry="5.2"/>'
                f'<ellipse class="hv-kutya-ful" cx="{x+4}" cy="{y+8}" rx="2" ry="4"/><ellipse class="hv-kutya-ful" cx="{x+14}" cy="{y+8}" rx="2" ry="4"/>'
                f'<circle class="hv-szem" cx="{x+7.2}" cy="{y+8}" r="1"/><circle class="hv-szem" cx="{x+10.8}" cy="{y+8}" r="1"/><circle class="hv-szem" cx="{x+9}" cy="{y+10.6}" r="1.3"/>')
    if tipus == "ures":
        return f'<path class="hv-kapaszkodo" d="M{x-6} {y-9} v6 a2.6 2.6 0 0 0 5.2 0 M{x+4} {y-9} v6 a2.6 2.6 0 0 0 5.2 0"/>'
    return arc(x, y, bor)


def hev_rajz() -> str:
    """Díszrajz a HÉV-oldal tetejére: a szentendrei HÉV kétkocsis, zöld (retró festésű) szerelvénye oldalról, az
    ablakokban utasokkal. Csak dísz (aria-hidden); a színek a style.css .hv-* osztályaiból jönnek."""
    W = 34                                                    # ablakszélesség
    kocsik = [(40, 392), (402, 754)]
    ajtok = [104, 220, 336, 446, 562, 678]
    ablakok = [140, 178, 256, 294, 482, 520, 598, 636]
    utasok = ["konty", "sapka", "olvas", "kutya", "fulhallgato", "gyerekek", "kalap", "szemuveg"]
    talpfak = "".join(f'<rect class="hv-talpfa" x="{x}" y="134" width="18" height="5" rx="1"/>' for x in range(4, 760, 34))
    test = "".join(f'<rect class="hv-teto" x="{a+4}" y="34" width="{b-a-8}" height="8" rx="3"/>'
                   f'<rect class="hv-test" x="{a}" y="40" width="{b-a}" height="78" rx="6"/>'
                   f'<rect class="hv-feher-sav" x="{a+1.2}" y="90" width="{b-a-2.4}" height="16"/>' for a, b in kocsik)
    klip = "".join(f'<rect x="{x}" y="52" width="{W}" height="34" rx="3"/>' for x in ablakok)
    uveg = "".join(f'<rect class="hv-uveg" x="{x}" y="52" width="{W}" height="34" rx="3"/>' for x in ablakok)
    nepek = "".join(_hev_utas(t, x + W / 2, 70, i) for i, (x, t) in enumerate(zip(ablakok, utasok)))
    keretek = "".join(f'<rect class="hv-keret" x="{x}" y="52" width="{W}" height="34" rx="3"/>' for x in ablakok)
    ajto = "".join(f'<rect class="hv-ajto" x="{x}" y="48" width="32" height="68" rx="2"/>'
                   f'<rect class="hv-uveg" x="{x+4}" y="54" width="10" height="28" rx="2"/><rect class="hv-uveg" x="{x+18}" y="54" width="10" height="28" rx="2"/>'
                   f'<line class="hv-keret-v" x1="{x+16}" y1="48" x2="{x+16}" y2="116"/>' for x in ajtok)
    kerekek = "".join(f'<rect class="hv-forgo" x="{x-22}" y="116" width="44" height="6" rx="3"/>'
                      f'<circle class="hv-kerek" cx="{x-12}" cy="125" r="8"/><circle class="hv-agy" cx="{x-12}" cy="125" r="2.4"/>'
                      f'<circle class="hv-kerek" cx="{x+12}" cy="125" r="8"/><circle class="hv-agy" cx="{x+12}" cy="125" r="2.4"/>'
                      for x in (90, 344, 452, 706))
    return (
        '<svg class="hev-rajz" viewBox="0 0 760 144" aria-hidden="true" focusable="false">'
        f'<defs><clipPath id="hvAblak">{klip}</clipPath></defs>'
        '<line class="hv-vezetek" x1="0" y1="8" x2="760" y2="8"/>'
        '<path class="hv-aramszedo" d="M150 34 h44 M156 34 l22-13 l-12-12 M156 9 h22"/>'
        f'{talpfak}<line class="hv-sin" x1="0" y1="134" x2="760" y2="134"/>{test}'
        '<rect class="hv-kapcsolo" x="392" y="88" width="10" height="16"/>'
        # vezetőfülkék: elöl a vezetővel, hátul üresen; sárga figyelmeztető csík a homlokon
        '<rect class="hv-uveg" x="44" y="50" width="44" height="38" rx="3"/>'
        '<path class="hv-ruha hv-r1" d="M56 88 q0-11 11-11 q11 0 11 11 z"/><circle class="hv-b2" cx="67" cy="69" r="7.5"/>'
        '<path class="hv-sapka" d="M59.5 67 a7.5 7.5 0 0 1 15 0 z M56 66 h6 v2 h-6 z"/><circle class="hv-szem" cx="64" cy="69" r="1"/><path class="hv-szaj" d="M62 72.5 q2.4 2 4.8 0"/>'
        '<rect class="hv-keret" x="44" y="50" width="44" height="38" rx="3"/>'
        '<rect class="hv-uveg" x="714" y="50" width="36" height="38" rx="3"/><rect class="hv-keret" x="714" y="50" width="36" height="38" rx="3"/>'
        '<circle class="hv-zarofeny" cx="45" cy="98" r="2.6"/><circle class="hv-lampa" cx="52" cy="98" r="2.6"/><circle class="hv-lampa" cx="744" cy="98" r="2.6"/><circle class="hv-zarofeny" cx="751" cy="98" r="2.6"/>'
        f'{uveg}<g clip-path="url(#hvAblak)">{nepek}</g>{keretek}{ajto}'
        '<g class="hv-felirat"><rect x="44" y="42" width="44" height="7" rx="1.5"/><text x="66" y="48" text-anchor="middle">H5</text></g>'
        f'{kerekek}</svg>')


def hev_ikon() -> str:
    """A szentendrei HÉV szemből, kerek ikonként: zöld homlok, fehér sáv a jellegzetes dupla lámpákkal és szárnyas
    kerékkel, középen ülő vezető, fölül a célkijelző. aria-hidden: a felirat a környező szövegben van."""
    return (
        '<svg class="hev-ikon" viewBox="0 0 120 120" aria-hidden="true" focusable="false">'
        '<circle class="hi-hatter" cx="60" cy="60" r="58"/>'
        '<path class="hv-aramszedo" d="M44 21 h32 M48 21 l16-9 l-12-7 M46 5 h18"/>'
        '<rect class="hv-teto" x="34" y="18" width="52" height="6" rx="2"/>'
        # a kocsiszekrény: lekerekített teteje, fehér sáv, zöld alja
        '<path class="hv-test" d="M24 40 q0-17 17-17 h38 q17 0 17 17 v54 h-70 z"/>'
        '<rect class="hv-feher-sav" x="25.2" y="68" width="69.6" height="15"/>'
        '<rect class="hi-kijelzo" x="44" y="28" width="32" height="6" rx="3"/><text class="hi-szoveg" x="60" y="33" text-anchor="middle">Szentendre</text>'
        # szélvédő három táblával, középen a vezető
        '<rect class="hi-szelvedo" x="29" y="38" width="62" height="27" rx="4"/>'
        '<rect class="hv-uveg" x="31" y="40" width="15" height="23" rx="2"/><rect class="hv-uveg" x="48" y="40" width="24" height="23" rx="2"/><rect class="hv-uveg" x="74" y="40" width="15" height="23" rx="2"/>'
        '<path class="hv-ruha hv-r1" d="M51 63 q0-10 9-10 q9 0 9 10 z"/><circle class="hv-b2" cx="60" cy="50" r="6.2"/>'
        '<path class="hv-sapka" d="M53.8 48.5 a6.2 6.2 0 0 1 12.4 0 z M56 48 h8 v1.6 h-8 z"/>'
        '<circle class="hv-szem" cx="57.6" cy="50.6" r="0.9"/><circle class="hv-szem" cx="62.4" cy="50.6" r="0.9"/><path class="hv-szaj" d="M57.8 53.4 q2.2 1.8 4.4 0"/>'
        '<path class="hv-ablaktorlo" d="M38 62 l6-9 M80 62 l6-9"/>'
        # dupla lámpák és a szárnyas kerék
        '<circle class="hv-zarofeny" cx="33" cy="75.5" r="3"/><circle class="hv-lampa" cx="41" cy="75.5" r="3"/>'
        '<circle class="hv-lampa" cx="79" cy="75.5" r="3"/><circle class="hv-zarofeny" cx="87" cy="75.5" r="3"/>'
        '<path class="hi-szarny" d="M58 75.5 q-5-4-13-3 q4 2 6 3 q-2 1-6 3 q8 1 13-3 z M62 75.5 q5-4 13-3 q-4 2-6 3 q2 1 6 3 q-8 1-13-3 z"/>'
        '<circle class="hi-kerek" cx="60" cy="75.5" r="3.6"/><circle class="hv-agy" cx="60" cy="75.5" r="1.2"/>'
        '<rect class="hv-kapcsolo" x="54" y="88" width="12" height="10" rx="1.5"/>'
        '<rect class="hv-forgo" x="30" y="94" width="60" height="5" rx="2"/>'
        '<line class="hv-sin" x1="12" y1="101" x2="108" y2="101"/><path class="hv-sin" d="M44 101 l-10 14 M76 101 l10 14"/>'
        '</svg>')


OLDALAK["hev.html"] = ("HÉV Szentendrén (H5)",
                       "A H5-ös HÉV indulásai Szentendréről és Pannóniatelepről, valamint a vonal minden megállójáról Szentendre felé a következő hét napra, a HÉV-et érintő forgalmi hírek és a város HÉV-ről szóló döntései, naponta frissítve.",
                       """<div class="wrap page hev">
  <h1>HÉV Szentendrén (H5)</h1>
  <p class="p-uzenet" id="hBetolt" role="status" aria-live="polite">Betöltés…</p>
  <section class="kt-resz h-hirek-resz" id="hHirekResz" aria-labelledby="hHirekCim" hidden>""" + hev_ikon() + """<div><h2 id="hHirekCim">Hírek a HÉV-ről</h2><div id="hHirek"></div></div></section>
  <section class="kt-resz" aria-labelledby="hMenetrendCim"><h2 id="hMenetrendCim">Menetrend</h2><div id="hMenetrend"></div></section>
  """ + hev_rajz() + """
  <section class="kt-resz" aria-labelledby="hDontesekCim"><h2 id="hDontesekCim">A város döntései a HÉV-ről</h2><div id="hDontesek"></div></section>
  <section class="kt-resz" aria-labelledby="hForrasCim"><h2 id="hForrasCim">Honnan jön az adat?</h2>
    <p>A menetrend a BKK nyilvános menetrend-adatbázisából (GTFS) jön, a hírek a BKK, a MÁVINFORM és a város oldaláról; minden éjjel frissítjük. Késésekről és élő helyzetről a <a href="https://futar.bkk.hu/">BKK FUTÁR</a> és a MÁV alkalmazása tájékoztat.</p>
    <p>A hírek közül azt, amelyiknek a címe megnevezi az esemény napját, a nap elmúltával levesszük. A döntések az adattárunk rendeletei, határozatai és ülésanyagai, amelyek címében szerepel a HÉV.</p>
  </section>
  <noscript><p class="err">Az oldalhoz JavaScript kell. Az adatok enélkül is elérhetők: <a href="/api/v1/hev.json">hev.json</a>.</p></noscript>
  <p class="h-frissitve" id="hFrissitve"></p>
  <p class="p-forras">Forrás: <a href="https://bkk.hu/bkk-partnerek/egyeb/gtfs-menetrendi-adatok-programozoknak/">BKK menetrendi adatok (GTFS)</a>, <a href="https://bkk.hu/menetrend-utazastervezes/forgalmi-hirek/">BKK forgalmi hírek</a>, <a href="https://www.mavcsoport.hu/mavinform">MÁVINFORM</a>, <a href="https://szentendre.hu/hirek">szentendre.hu</a>. Gépi formában: <a href="/api/v1/hev.json" download>hev.json</a>. Hibát talált? Írjon: <a href="mailto:johogy@szentendrei.hu">johogy@szentendrei.hu</a>.</p>
</div>""")
HEV_FEJ = '<script src="/hev.js" defer></script>\n'

OLDALAK["idojaras.html"] = ("Időjárás Szentendrén",
                            "Időjárás Szentendrén: a mostani idő, óránkénti és 7 napos előrejelzés, valamint a HungaroMet figyelmeztetései a Szentendrei járásra és Pest megyére, negyedóránként frissítve.",
                            """<div class="wrap page idojaras">
  <h1>Időjárás Szentendrén</h1>
  <p class="p-uzenet" id="iBetolt" role="status" aria-live="polite">Betöltés…</p>
  <div id="iFigyelmeztetes"></div>
  <section class="i-most" id="iMost" aria-labelledby="iMostCim" hidden></section>
  <section class="kt-resz" aria-labelledby="iOrakCim"><h2 id="iOrakCim">Óránként</h2><div id="iOrak"></div></section>
  <section class="kt-resz" aria-labelledby="iNapokCim"><h2 id="iNapokCim">A következő 7 nap</h2><div id="iNapok"></div></section>
  <section class="kt-resz" aria-labelledby="iSzovegesCim"><h2 id="iSzovegesCim">A HungaroMet figyelmeztető előrejelzése</h2><p class="u-megj">Az egész országra szóló szöveges előrejelzés, szó szerint.</p><div id="iSzoveges"></div></section>
  <section class="kt-resz" aria-labelledby="iForrasCim"><h2 id="iForrasCim">Honnan jön az adat?</h2>
    <p>Az előrejelzés az <a href="https://open-meteo.com/">Open-Meteo</a> nyílt időjárási szolgáltatásából jön (európai időjárási modellek, köztük a német DWD ICON-modelljei; licenc: CC BY 4.0), Szentendre Fő terének környékére. A szerverünk negyedóránként kérdezi le és tárolja, így a látogatások száma nem terheli a forrást; ha egy lekérés elmarad, a legutóbbi adat látszik, a korával együtt.</p>
    <p>A figyelmeztetéseket a HungaroMet Nonprofit Zrt. nyílt adattárából vesszük: a riasztást a Szentendrei járásra a következő órákra, a figyelmeztető előrejelzést Pest megyére mára és holnapra. Ezeket a HungaroMet feltételei szerint csak változtatás nélkül közölhetjük, ezért a jelenség nevét és a fokozatot úgy írjuk ki, ahogy a fájlban áll. Adatbázis: Meteorológiai Adattár, HungaroMet Nonprofit Zrt. Vitás esetben a <a href="https://www.met.hu/idojaras/veszelyjelzes/">HungaroMet oldala</a> a mérvadó.</p>
  </section>
  <noscript><p class="err">Az oldalhoz JavaScript kell. Az adatok enélkül is elérhetők: <a href="/api/v1/idojaras.json">idojaras.json</a>.</p></noscript>
  <p class="i-frissitve" id="iFrissitve"></p>
  <p class="p-forras">Forrás: <a href="https://open-meteo.com/">Open-Meteo</a> (CC BY 4.0), <a href="https://odp.met.hu/">HungaroMet – Meteorológiai Adattár</a>. Gépi formában: <a href="/api/v1/idojaras.json" download>idojaras.json</a>. Hibát talált? Írjon: <a href="mailto:johogy@szentendrei.hu">johogy@szentendrei.hu</a>.</p>
</div>""")
IDOJARAS_FEJ = '<script src="/idojaras.js" defer></script>\n'

OLDALAK["mukodes.html"] = ("A szentendrei.hu működése",
                           "Hogyan működik a szentendrei.hu: honnan jönnek az adatok, hogyan dolgozik a gép, milyen modulokból áll, "
                           "és hol lehet segíteni.", TARTALOM_MUKODES)
OLDALAK["mukodes/kozteruletek.html"] = ("Közterületek modul – a szentendrei.hu működése",
                                        "A szentendrei.hu közterület-modulja: hét forrásból egy közterületlista, névfeloldás, "
                                        "döntések, bizonytalanságok, és hol kérünk segítséget.", MUKODES_KOZTERULETEK)

_c, _l, _t = OLDALAK["adatforrasok.html"]
OLDALAK["adatforrasok.html"] = (_c, _l, _t.replace("{SZERVEZETEK}", szervezetek_szakasz()))

OLDALAK["404.html"] = ("Nincs ilyen oldal", "A keresett oldal nem található a szentendrei.hu-n.", """<div class="wrap page">
  <h1>Nincs ilyen oldal</h1>
  <p>Ezt a címet nem találjuk. Lehet, hogy elírás, vagy az oldal már máshol van.</p>
  <p><a href="/">Vissza a keresőhöz</a> · <a href="/adatforrasok">Adatforrások</a></p>
</div>""")

UTVONAL = {"index.html": "/", "404.html": "/404", "adattar/index.html": "/adattar/rendeletek"}

ROBOTS = f"""# szentendrei.hu – a keresőrobotok szívesen látottak; a kereső végpontot kérjük nem bejárni.
User-agent: *
Disallow: /api/v1/kereses
Disallow: /*?q=
Sitemap: {ALAP}/sitemap.xml
Sitemap: {ALAP}/kozterulet/sitemap.xml
Sitemap: {ALAP}/dokumentum/sitemap.xml
"""

FULEK = [('rendeletek', 'rendelet', 'Rendeletek', 'A 2026-ban kihirdetett önkormányzati rendeletek, a város rendeletlistája szerint.'), ('hatarozatok', 'hatarozat', 'Határozatok', 'A képviselő-testület 2026-os határozatai. A 62/2026-tól a város oldalán a határozatok linkje üres: ezeknek egyelőre csak a tárgya ismert.'), ('hatalyos', 'hatalyos', 'Hatályos rendeletek', 'A ma érvényes rendeletek, 2001-ig visszamenőleg. A szöveg a Nemzeti Jogszabálytárból egységes szerkezetben (minden módosítással), ahol a város oda linkel; máshol a város fájlmegosztójáról.'), ('tervezetek', 'tervezet', 'Tervezetek', 'A társadalmi vitára bocsátott rendelettervezetek, a véleményezési határidővel. A város oldaláról lekerülteket is megőrizzük.')]


def adattar_lap(aktiv: str) -> str:
    fulek = "".join(
        f'<a href="/adattar/{ut}"{' aria-current="page"' if ut == aktiv else ""}>{nev}</a>'
        for ut, _, nev, _ in FULEK)
    ut, tipus, nev, leiras = next(f for f in FULEK if f[0] == aktiv)
    return f"""<div class="wrap page">
  <h1>Adattár</h1>
  <nav class="fulek" aria-label="Dokumentumtípusok">{fulek}</nav>
  <section class="adattar" data-tipus="{tipus}" data-mappa="{ut}">
    <h2 class="sr">{nev}</h2>
    <p class="hint">{leiras}</p>
    <div class="szukito">
      <label for="szukit">Szűkítés</label>
      <input id="szukit" type="search" placeholder="szám, tárgy vagy téma, pl. parkolás" autocomplete="off">
      <span class="darab" aria-live="polite">Betöltés…</span>
    </div>
    <div class="tbl" tabindex="0" role="region" aria-label="{nev} (táblázat)"><table>
      <thead><tr></tr></thead><tbody></tbody>
    </table></div>
    <p><button class="btn masodlagos tobb" type="button" hidden>Még 25</button></p>
    <p class="hint">Teljes szöveges keresés mindenben: <a href="/">Kereső</a>. Az egész lista gépi formában: <a href="/api/v1/{ut}.json" download="{ut}.json">{ut}.json</a></p>
  </section>
</div>"""

for _ut, _, _nev, _leiras in FULEK:
    OLDALAK[f"adattar/{_ut}.html"] = (f"Adattár – {_nev}", _leiras, adattar_lap(_ut))
OLDALAK["adattar/index.html"] = ("Adattár", "A szentendrei.hu adattára: rendeletek, határozatok, hatályos rendeletek, tervezetek.", adattar_lap("rendeletek"))

FAVICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 89 72"><path d="M4 64V41l7-7 7 7v23z" fill="#E2B007"/><path d="M21 64V25l7-7 7 7v39z" fill="#C0392B"/><path d="M38 64V35l7-7 7 7v29z" fill="#23408E"/><path d="M55 64V17l7-7 7 7v47z" fill="#7D7D78"/><path d="M72 64V31l7-7 7 7v33z" fill="#161616"/><rect x="2" y="67" width="85" height="3" fill="#23408E"/></svg>
"""

if __name__ == "__main__":
    terkep = []
    for nev, (cim, leiras, tartalom) in OLDALAK.items():
        utvonal = UTVONAL.get(nev, "/" + nev.removesuffix(".html"))
        (SITE / nev).parent.mkdir(parents=True, exist_ok=True)
        fej = {"parkolas.html": PARKOLAS_FEJ, "javitas.html": JAVITAS_FEJ, "hulladek.html": HULLADEK_FEJ, "hianylista.html": HIANYLISTA_FEJ,
               "ugyintezes.html": UGYINTEZES_FEJ, "hev.html": HEV_FEJ, "idojaras.html": IDOJARAS_FEJ}.get(nev, "")
        (SITE / nev).write_text(lap(cim, leiras, tartalom, utvonal, nev != "404.html", fej), encoding="utf-8")
        if nev not in ("404.html", "adattar/index.html"):
            terkep.append(f"  <url><loc>{ALAP}{utvonal}</loc></url>")
        print("kész:", nev)
    (SITE / "robots.txt").write_text(ROBOTS, encoding="utf-8")
    (SITE / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "\n".join(terkep) + "\n</urlset>\n", encoding="utf-8")
    (SITE / "favicon.svg").write_text(FAVICON, encoding="utf-8")
