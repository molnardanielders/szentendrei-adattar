# SPDX-License-Identifier: EUPL-1.2
"""A weboldal statikus HTML-lapjainak előállítása közös fejléccel és lábléccel.

Futtatás a tároló gyökeréből:  python3 tools/oldalak.py
A kimenet a site/*.html; a lapok tartalmát itt kell szerkeszteni, nem a kész HTML-ben.
"""
import pathlib

SITE = pathlib.Path(__file__).resolve().parents[1] / "site"

LOGO = """<svg viewBox="0 0 89 72" aria-hidden="true"><path class="l1" d="M4 64 V41 L11 34 L18 41 V64 Z"/><rect class="lw" x="9" y="46" width="4" height="5"/><path class="l2" d="M21 64 V25 L28 18 L35 25 V64 Z"/><rect class="lw" x="26" y="30" width="4" height="5"/><path class="l3" d="M38 64 V35 L45 28 L52 35 V64 Z"/><rect class="lw" x="43" y="40" width="4" height="5"/><path class="l4" d="M55 64 V17 L62 10 L69 17 V64 Z"/><rect class="lw" x="60" y="22" width="4" height="5"/><path class="l5" d="M72 64 V31 L79 24 L86 31 V64 Z"/><rect class="lw" x="77" y="36" width="4" height="5"/><rect class="l3" x="2" y="67" width="85" height="3"/></svg>"""

FEJLEC = f"""<a class="skip" href="#tartalom">Ugrás a tartalomra</a>
<header class="top">
  <div class="notofficial"><div class="wrap"><b>Nem az önkormányzat oldala.</b> Független, állampolgári kezdeményezés – a város nyilvános adatait teszi kereshetővé.</div></div>
  <div class="wrap bar">
    <a class="logo" href="/" aria-label="szentendrei.hu – kezdőlap">
      {LOGO}
      <span><span class="word">szentendrei.hu</span><span class="slogan">Ami nyilvános, az kereshető.</span></span>
    </a>
    <div class="theme" role="group" aria-label="Megjelenés" id="themeSw">
      <button type="button" data-t="auto" aria-label="Automatikus: a készülék beállítása szerint" title="Automatikus"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v17a8.5 8.5 0 0 0 0-17z" fill="currentColor"/></svg></button>
      <button type="button" data-t="light" aria-label="Világos mód" title="Világos"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.5"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>
      <button type="button" data-t="dark" aria-label="Sötét mód" title="Sötét"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg></button>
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
    <p>Az MI-kereső válaszait mesterséges intelligencia írja, és tévedhet. Az oldalt <b>saját felelősségedre</b> használod: a válaszok és az adatok pontosságáért, teljességéért nem vállalunk felelősséget. Döntés előtt mindig nézd meg az eredeti dokumentumot.</p>
    <p>Ahogy az interneten általában, itt is utat járnak be az adatok: az MI-keresőnek feltett kérdésed a válasz elkészítéséhez a kiválasztott szolgáltatóhoz kerül (az Európai Unióba vagy az USA-ba). Mi a kérdéseket nem tároljuk, de ne írj bele személyes adatot. Részletek: <a href="/adatkezeles">Adatkezelés</a>.</p>
    <p><b>MI nélkül</b> is használhatod az oldalt: a kulcsszavas kereső és az Adattár működik, és a kérdéseid nem jutnak el külső szolgáltatóhoz.</p>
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
    <a href="/adatforrasok">Adatforrások</a>
    <a href="/nyilt-adat">Nyílt adat és API</a>
    <a href="/adatkezeles">Adatkezelés</a>
    <a href="/impresszum">Impresszum</a>
    <a href="https://github.com/molnardanielders/szentendrei-adattar">Forráskód</a>
    <a href="#kiserleti" id="kiserletiBeallitas">Kísérleti beállítás</a>
  </nav>
  <div class="foot-meta">
    <span>szentendrei.hu <span data-verzio></span>. Kód: <a href="https://github.com/molnardanielders/szentendrei-adattar/blob/main/LICENSE">EUPL-1.2</a>, adatok: <a href="https://creativecommons.org/licenses/by/4.0/deed.hu">CC BY 4.0</a>.</span>
    <span>A hivatalos oldal: <a href="https://szentendre.hu/">szentendre.hu</a></span>
  </div>
</div></footer>"""


ALAP = "https://szentendrei.hu"


def lap(cim: str, leiras: str, tartalom: str, utvonal: str = "/", indexelheto: bool = True) -> str:
    teljes = cim if cim.startswith("szentendrei.hu") else f"{cim} – szentendrei.hu"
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
</head>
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
    <h1>Keress Szentendre nyilvános adataiban.</h1>
    <p>Az önkormányzati rendeletekben (a ma hatályosakban is, 2001-ig visszamenőleg), a képviselő-testület határozataiban és a véleményezhető rendelettervezetekben keresünk, és minden találat mellé odatesszük az eredeti dokumentumot. Ülések és adatigénylések hamarosan.</p>
  </div>
  <div class="status" id="status" aria-live="polite"><span>Adattár betöltése…</span></div>
  <section class="kiemelt" id="velemenyezheto" hidden aria-live="polite"></section>
  <!-- A beszélgetés és a találatok a bevezetés alatt gördülnek; a beviteli mező alul, rögzítve marad. -->
  <section class="kerdezz" id="kerdezz" role="tabpanel" aria-labelledby="fulMi" hidden>
    <div class="beszelgetes" id="beszelgetes" aria-live="polite"></div>
    <div class="ideas peldak" id="kerdesPeldak" aria-label="Példakérdések">
      <a href="#kerdezz" data-k="Mennyi az idegenforgalmi adó?">Mennyi az idegenforgalmi adó?</a>
      <a href="#kerdezz" data-k="Mennyibe kerül a parkolás a belvárosban?">Mennyibe kerül a parkolás?</a>
      <a href="#kerdezz" data-k="Milyen szabályok vonatkoznak a tűzijátékra?">Szabad tűzijátékozni?</a>
      <a href="#kerdezz" data-k="Mire költ a város a legtöbbet idén?">Mire költ a város?</a>
    </div>
  </section>
  <section id="kulcsPanel" role="tabpanel" aria-labelledby="fulKulcs">
    <section class="results" id="talalatok" aria-live="polite"></section>
    <div class="ideas peldak" aria-label="Példák">
      <a href="/?q=parkol%C3%A1s" data-q="parkolás">parkolás</a>
      <a href="/?q=k%C3%B6lts%C3%A9gvet%C3%A9s" data-q="költségvetés">költségvetés</a>
      <a href="/?q=%C3%A9p%C3%ADt%C3%A9si%20szab%C3%A1lyzat" data-q="építési szabályzat">építési szabályzat</a>
      <a href="/?q=tiszteletd%C3%ADj" data-q="tiszteletdíj">tiszteletdíj</a>
      <a href="/?q=t%C3%A1vh%C5%91" data-q="távhő">távhő</a>
      <a href="/?q=k%C3%B6zbeszerz%C3%A9s" data-q="közbeszerzés">közbeszerzés</a>
      <a href="/?q=aquapalace" data-q="aquapalace">Aquapalace</a>
    </div>
    <p class="mi-ki" id="miKi" hidden>Az MI-kereső ki van kapcsolva. <button type="button" class="link-gomb" id="miBe">Bekapcsolom</button></p>
  </section>
  <div class="bevitel" id="bevitel">
    <div class="mod-valto" id="modValto" role="tablist" aria-label="Keresési mód" hidden>
      <button type="button" role="tab" id="fulMi" aria-controls="kerdezz" aria-selected="true">Kérdezz <span class="pill be">MI · próba</span></button>
      <button type="button" role="tab" id="fulKulcs" aria-controls="kulcsPanel" aria-selected="false" tabindex="-1">Kulcsszó</button>
    </div>
    <div id="kerdesBevitel" hidden>
      <form class="kerdes-form" id="kerdesForm">
        <label for="kerdesMezo" class="sr">Kérdésed</label>
        <textarea id="kerdesMezo" rows="1" maxlength="1000" required placeholder="Írd be a kérdésed…"></textarea>
        <button class="btn kuld" type="submit" aria-label="Kérdezek">Kérdezek</button>
      </form>
      <div class="bevitel-sor">
        <span class="modell-valaszto" id="modellDoboz" hidden><label for="modellValaszto">Modell</label>
          <select id="modellValaszto"></select></span>
        <button class="link-gomb" type="button" id="ujBeszelgetes" hidden>Új beszélgetés</button>
        <span class="bevitel-megj">Az MI (<span id="miSzolgaltato">Claude, Anthropic</span>) tévedhet: nézd meg a forrást. A kérdést nem tároljuk, de ne írj bele személyes adatot. <a href="/adatkezeles">Adatkezelés</a></span>
      </div>
    </div>
    <div id="kulcsBevitel">
      <form class="search" id="keresoForm" role="search" action="/" method="get">
        <label for="q" class="sr">Keresett szó</label>
        <input id="q" name="q" type="search" placeholder="Pl. parkolás, költségvetés, építési szabályzat" autocomplete="off" enterkeyhint="search">
        <button class="btn" type="submit">Keresés</button>
      </form>
      <div class="bevitel-sor szuro">
        <label for="tipus">Miben keressünk:</label>
        <select id="tipus" name="tipus" form="keresoForm">
          <option value="">Mindenben</option>
          <option value="rendelet">Rendeletek (2026)</option>
          <option value="hatalyos">Hatályos rendeletek</option>
          <option value="hatarozat">Határozatok</option>
          <option value="tervezet">Rendelettervezetek</option>
        </select>
        <span class="bevitel-megj">Ékezet nélkül is kereshetsz. A keresett szót nem tároljuk.</span>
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
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/2026-os-rendeletek"><strong>2026-os önkormányzati rendeletek</strong></a><span class="src-what">A rendeletek száma, kihirdetési dátuma, címe és dokumentumlinkje – naponta frissítve.</span></td><td><span class="pill be">Bekötve</span></td><td><a href="/adattar/rendeletek" data-darab="rendeletek">megnézem</a></td></tr>
      <tr><td><a href="https://ph.szentendre.hu/nextcloud/"><strong>A Polgármesteri Hivatal fájlmegosztója</strong></a><span class="src-what">A rendeletek PDF-jei; ezekből nyerjük ki a teljes szöveget.</span></td><td><span class="pill be">Bekötve</span></td><td>–</td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/hatalyos-rendeletek"><strong>Hatályos rendeletek</strong></a><span class="src-what">A ma érvényes rendeletek listája, a korábbi évekből is (a legrégebbi 2001-es); a szövegük a Nemzeti Jogszabálytárból vagy a város fájlmegosztójáról.</span></td><td><span class="pill be">Bekötve</span></td><td><a href="/adattar/hatalyos" data-darab="hatalyos">megnézem</a></td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/hatarozatok/2026-os-hatarozatok"><strong>2026-os képviselő-testületi határozatok</strong></a><span class="src-what">A testület döntései: számuk, tárgyuk, dátumuk és szövegük – naponta frissítve. A 62/2026-tól a város oldalán a határozatok linkje üres, ezekből egyelőre csak a tárgy kereshető.</span></td><td><span class="pill reszben">Részben</span></td><td><a href="/adattar/hatarozatok" data-darab="hatarozatok">megnézem</a></td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/tarsadalmi-vitara-bocsatott-rendelettervezetek"><strong>Társadalmi vitára bocsátott rendelettervezetek</strong></a><span class="src-what">A még el nem fogadott rendeletek tervezete, a véleményezési határidővel és a vélemények címzettjével; a lekerült tervezeteket is megőrizzük.</span></td><td><span class="pill be">Bekötve</span></td><td><a href="/adattar/tervezetek" data-darab="tervezetek">megnézem</a></td></tr>
      <tr><td><a href="https://szentendre.hu/varoshaza/onkormanyzat/kepviselo-testulet"><strong>Képviselő-testület</strong></a><span class="src-what">Képviselők, bizottságok, tisztségviselők – a közfeladatot ellátók nyilvános adatai.</span></td><td><span class="pill terv">Tervezett</span></td><td>–</td></tr>
      <tr><td><strong>Testületi ülések videói</strong><span class="src-what">Leirat készül belőlük, a lakossági felszólalók neve nélkül.</span></td><td><span class="pill terv">Tervezett</span></td><td>–</td></tr>
      <tr><td><a href="https://njt.jog.gov.hu/"><strong>Nemzeti Jogszabálytár</strong></a><span class="src-what">A hatályos rendeletek egységes szerkezetű szövege, a módosításokat jelző lábjegyzetekkel; hetente frissítjük.</span></td><td><span class="pill be">Bekötve</span></td><td>–</td></tr>
    </tbody>
  </table></div>
  <p>A begyűjtött dokumentumok típusonként az <a href="/adattar/">Adattár</a> oldalon böngészhetők és tölthetők le.</p>
</div>"""),

    "nyilt-adat.html": ("Nyílt adat és API", "A szentendrei.hu adatai gépileg olvasható formában: statikus JSON, keresési API, teljes git-előzmény.",
                        """<div class="wrap page">
  <h1>Nyílt adat és API</h1>
  <p>Minden, amit az oldalon látsz, gépileg olvasható formában is elérhető, ingyen, regisztráció nélkül. Építs rá saját elemzést, alkalmazást, hírlevelet.</p>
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
      <tr><td><a href="/api/v1/kereses?q=parkol%C3%A1s"><code>/api/v1/kereses?q=…</code></a></td><td>Teljes szöveges keresés (ékezet nélkül is), legfeljebb 50 találat (<code>limit</code>); csak egy típusban: <code>tipus=rendelet</code>, <code>tipus=hatarozat</code>, <code>tipus=hatalyos</code> vagy <code>tipus=tervezet</code>.</td></tr>
      <tr><td><a href="/api/v1/docs"><code>/api/v1/docs</code></a></td><td>Az élő API interaktív leírása (OpenAPI).</td></tr>
    </tbody>
  </table></div>
  <h2>Az egész adattár letöltése</h2>
  <p>A teljes adattár, minden napi változással, egy nyilvános git-tárolóban van: <a href="https://github.com/molnardanielders/szentendrei-adatok">github.com/molnardanielders/szentendrei-adatok</a>. Az előzményből látszik, mi változott és mikor.</p>
  <h2>Felhasználási feltételek</h2>
  <p>Az adatok a <a href="https://creativecommons.org/licenses/by/4.0/deed.hu">CC BY 4.0</a> licenc szerint szabadon felhasználhatók, akár üzleti célra is, a forrás megjelölésével: „Forrás: szentendrei.hu”. A jogszabályok és más hivatalos iratok szövege nem áll szerzői jogi védelem alatt; a licenc arra vonatkozik, amit a projekt hozzátesz (rendezés, metaadatok, kinyert szövegek). Vitás esetben az eredeti, hivatalos dokumentum az irányadó.</p>
  <p>Kérjük, ne terheld túl a szervert: ha sokat kérdezel, töltsd le inkább a git-tárolót. A forráskód az <a href="https://github.com/molnardanielders/szentendrei-adattar">EUPL-1.2</a> nyílt licenc alatt bárkinek szabadon átvehető, más településre is.</p>
</div>"""),

    "adatkezeles.html": ("Adatkezelési tájékoztató", "Milyen adatot kezel a szentendrei.hu a látogatókról, és milyen jogaid vannak.",
                         """<div class="wrap page">
  <h1>Adatkezelési tájékoztató</h1>
  <p class="draft">Tervezet, jogi átnézés alatt. Hatályos: az oldal indulásától.</p>
  <h2>Röviden</h2>
  <p>Nem kell regisztrálnod, nem használunk sütit, nem mérjük a látogatottságot külső szolgáltatóval, és nem töltünk be semmit más szerverről (a betűtípusokat is magunk szolgáljuk ki). A keresett szavakat és az MI-keresőnek feltett kérdéseket nem tároljuk.</p>
  <h2>Az adatkezelő</h2>
  <p>Molnár Dániel Ders magánszemély, az oldal üzemeltetője. Kapcsolat: <a href="mailto:johogy@szentendrei.hu">johogy@szentendrei.hu</a>.</p>
  <h2>Milyen adatot kezelünk rólad</h2>
  <div class="tbl" tabindex="0" role="region" aria-label="Kezelt adatok (táblázat)"><table>
    <thead><tr><th>Adat</th><th>Cél és jogalap</th><th>Meddig</th></tr></thead>
    <tbody>
      <tr><td>Szervernapló: csonkított IP-cím (IPv4 esetén az utolsó két szám nélkül), időpont, a lekért oldal (a keresett szó nélkül), a böngésző típusa</td><td>Az üzemeltetés biztonsága, hibakeresés, a túlterhelés kivédése; jogos érdek (GDPR 6. cikk (1) f)</td><td>7 nap, utána automatikusan törlődik</td></tr>
      <tr><td>A keresett szó</td><td>A találatok előállítása; csak a kérés idejére</td><td>Nem tároljuk</td></tr>
      <tr><td>Az MI-keresőnek feltett kérdés és a beszélgetés előzménye</td><td>A válasz elkészítése: a kérdés a releváns dokumentumrészletekkel együtt az MI-szolgáltatóhoz kerül (lásd lent), amely a választ megírja; a te kérésedre</td><td>Mi nem tároljuk. A szolgáltató a saját feltételei szerint törli (az Anthropic alapesetben 30 napon belül)</td></tr>
      <tr><td>A „Kísérleti oldal” ablakban hozott döntésed (mindent elfogadtál, vagy MI nélkül használod), a saját böngésződben</td><td>Hogy ne kérdezzük meg minden oldalon újra, és MI nélküli módban ne jelenjen meg az MI-kereső; a szerverre nem jut el</td><td>Amíg a böngészőben nem törlöd</td></tr>
      <tr><td>A választott MI-modell, a saját böngésződben</td><td>A kérésedre jegyezzük meg, hogy legközelebb is az legyen kiválasztva; a szerverre csak a kérdéssel együtt jut el</td><td>Amíg a böngészőben nem törlöd</td></tr>
      <tr><td>Az MI-kereső napi költsége (összeg és a kérdések száma naponta)</td><td>A költségkeret betartása; személyes adatot nem tartalmaz</td><td>Az elszámoláshoz szükséges ideig</td></tr>
      <tr><td>A választott megjelenés (világos/sötét), a saját böngésződben</td><td>A kérésedre jegyezzük meg; a szerverre nem jut el</td><td>Amíg a böngészőben nem törlöd</td></tr>
    </tbody>
  </table></div>
  <p>Ha e-mailt írsz nekünk, a leveledet és a címedet csak a válaszhoz használjuk, és az ügy lezárása után legfeljebb egy évig őrizzük.</p>
  <h2>Adatfeldolgozók és más szolgáltatók</h2>
  <h3>Tárhely</h3>
  <p>A szerver a RackForest Zrt. budapesti adatközpontjában fut (1132 Budapest, Victor Hugo utca 11.); az adatok az Európai Unióban maradnak.</p>
  <h3>Az MI-kereső modelljei</h3>
  <p>Az MI-kereső válaszát az a modell írja, amelyet a kérdezőmező alatt kiválasztasz; a figyelmeztetés mindig megnevezi a szolgáltatót. A választott szolgáltatóhoz csak a kérdésed, a beszélgetés előzménye és a nyilvános dokumentumok részletei jutnak el, az IP-címed és más azonosító nem.</p>
  <ul>
    <li><b>Mistral Large</b> – Mistral AI (Franciaország), az EU-s végponton: a feldolgozás az Európai Unióban marad.</li>
    <li><b>Claude Haiku</b> és <b>Claude Sonnet</b> – Anthropic (Anthropic PBC, USA, és európai leányvállalata): az adattovábbítás az Európai Unión kívülre (az USA-ba) az Anthropic adatfeldolgozási feltételei és általános szerződési feltételek alapján történik.</li>
    <li><b>Claude Opus</b> – Anthropic: később, bejelentkezett kutatók számára. A bejelentkezéshez szükséges adatok kezeléséről a funkció indulása előtt kiegészítjük ezt a tájékoztatót.</li>
  </ul>
  <p>Ha nem szeretnéd, ne használd az MI-keresőt: a kulcsszavas kereső nélküle is működik.</p>
  <h3>A forráskód és az adattár nyilvános tárolói</h3>
  <p>A szentendrei.hu forráskódja és nyilvános adattára két helyen is elérhető: a <a href="https://github.com/molnardanielders">GitHubon</a> (GitHub Inc., a Microsoft leányvállalata, USA) és tükörként a <a href="https://codeberg.org/molnardanielders">Codebergen</a> (Codeberg e.V., Berlin, Németország). Ezekre a tárolókra csak nyilvános dokumentumok, a belőlük készült adatok és a program kódja kerül; a látogatók adatai (keresések, kérdések, naplók) nem. Ha a tárolókat felkeresed, ott az adott szolgáltató saját adatkezelési tájékoztatója vonatkozik rád. A változtatások mellett az üzemeltető neve szerepel.</p>
  <h2>A közzétett dokumentumokban szereplő személyek</h2>
  <p>A forrásdokumentumokban nevek is szerepelhetnek. A közfeladatot ellátók (polgármester, képviselők, hivatali vezetők) feladatkörükkel összefüggő adatai közérdekből nyilvánosak. Más magánszemélyek nevét a később készülő ülésleiratokban nem közöljük, szerepükkel jelöljük őket. Ha úgy látod, hogy rólad olyan adat jelenik meg, aminek nem kellene, írj, és soron kívül intézkedünk.</p>
  <h2>Jogaid</h2>
  <p>Kérhetsz tájékoztatást arról, milyen adatodat kezeljük, kérheted a helyesbítését, törlését vagy kezelésének korlátozását, és tiltakozhatsz a kezelés ellen. Írj a fenti címre; egy hónapon belül válaszolunk.</p>
  <p>Panaszt tehetsz a Nemzeti Adatvédelmi és Információszabadság Hatóságnál (1055 Budapest, Falk Miksa utca 9–11.; postacím: 1363 Budapest, Pf. 9.; <a href="https://naih.hu">naih.hu</a>), és bírósághoz is fordulhatsz.</p>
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
  <p>Az oldal nyilvánosan elérhető önkormányzati dokumentumokat gyűjt, rendez és tesz kereshetővé. A gépi feldolgozás tévedhet; jogi, pénzügyi vagy hivatalos ügyben mindig a hivatkozott eredeti dokumentum az irányadó. Ha hibát találsz, írj nekünk.</p>
</div>"""),
}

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
        (SITE / nev).write_text(lap(cim, leiras, tartalom, utvonal, nev != "404.html"), encoding="utf-8")
        if nev not in ("404.html", "adattar/index.html"):
            terkep.append(f"  <url><loc>{ALAP}{utvonal}</loc></url>")
        print("kész:", nev)
    (SITE / "robots.txt").write_text(ROBOTS, encoding="utf-8")
    (SITE / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "\n".join(terkep) + "\n</urlset>\n", encoding="utf-8")
    (SITE / "favicon.svg").write_text(FAVICON, encoding="utf-8")
