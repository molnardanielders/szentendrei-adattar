# SPDX-License-Identifier: EUPL-1.2
"""Dokumentumoldalak: minden rendeletnek, határozatnak, tervezetnek és ülésanyagnak saját, szerver által előállított
HTML-oldala (/dokumentum/<azonosító>), hogy a keresők és az MI-asszisztensek közvetlenül megtalálják.

Az oldal az adattár adatbázisából készül, kérésre (nem tároljuk kétszer a sok ezer dokumentum szövegét):
cím, típus, szám, dátum, a hatályosság jelzése, az eredeti forrás és a mellékletek linkje, a teljes szöveg, és a
szövegben említett szentendrei közterületek oldalai.

Indexelés: a rendeletek, határozatok, hatályos rendeletek és tervezetek indexelhetők. Az ülésanyagok és a városi cégek
dokumentumai egyelőre „noindex”: ezekben lakossági nevek is lehetnek (pl. interpelláció, beadvány), és a teljes szöveg
keresőben való megjelenése más kockázat, mint a saját keresőnkben. Erről külön döntés kell (jogi átnézéssel).
"""
import datetime
import html
import json
import re
from functools import lru_cache
from pathlib import Path

ALAP = "https://szentendrei.hu"
INDEXELHETO = {"rendelet", "hatarozat", "hatalyos", "tervezet"}
TIPUS_NEV = {"rendelet": "Önkormányzati rendelet", "hatarozat": "Képviselő-testületi határozat",
             "hatalyos": "Hatályos rendelet (egységes szerkezet)", "tervezet": "Rendelettervezet",
             "ulesanyag": "Ülésanyag", "cegdok": "Városi cég dokumentuma", "szervezet": "Intézmény"}
API_MAPPA = {"rendelet": "rendeletek", "hatarozat": "hatarozatok", "tervezet": "tervezetek", "hatalyos": "hatalyos",
             "cegdok": "cegdokumentumok", "ulesanyag": "ulesdokumentumok", "szervezet": "szervezetek"}
MAX_SZOVEG = 200_000  # karakter; a hosszabb szöveg vége az API-fájlban
SITEMAP_MERET = 40_000  # URL webhelytérképenként (a szabvány legfeljebb 50 000-et enged)
AZON_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,160}$")
HONAPOK = ["január", "február", "március", "április", "május", "június", "július", "augusztus", "szeptember",
           "október", "november", "december"]
e = html.escape


def nap_hu(nap: str) -> str:
    try:
        d = datetime.date.fromisoformat(nap[:10])
    except ValueError:
        return nap
    return f"{d.year}. {HONAPOK[d.month - 1]} {d.day}."


# --- a szövegben említett közterületek ----------------------------------------------------------------------------

@lru_cache(maxsize=2)
def _kozteruletek(mappa: str, _jel: float) -> tuple[re.Pattern | None, dict[str, str]]:
    """A közterület-oldalak (/kozterulet/<slug>) nevei egyetlen kifejezésben (a hosszabb név elöl, hogy a „Fő tér”
    ne nyelje el a „Fő téri…”-t), és név → slug. A neveket a generált oldalak címéből olvassuk."""
    nevek: dict[str, str] = {}
    for f in Path(mappa).glob("*.html"):
        if f.stem == "index":
            continue
        m = re.search(r"<h1>(.*?)</h1>", f.read_text(encoding="utf-8"))
        if m:
            nevek[html.unescape(m.group(1))] = f.stem
    if not nevek:
        return None, {}
    reszek = []
    for n in sorted(nevek, key=len, reverse=True):
        szavak = re.split(r"[\s-]+", n)
        reszek.append(r"[\s-]+".join(re.escape(s) for s in szavak))
    return re.compile(r"(?<!\w)(" + "|".join(reszek) + r")\w*"), {re.sub(r"[\s-]+", " ", n): s for n, s in nevek.items()}


def emlitett_kozteruletek(szoveg: str, kozterulet_mappa: Path) -> list[tuple[str, str]]:
    if not kozterulet_mappa.exists():
        return []
    minta, slugok = _kozteruletek(str(kozterulet_mappa), kozterulet_mappa.stat().st_mtime)
    if not minta:
        return []
    talalt = {re.sub(r"[\s-]+", " ", m.group(1)) for m in minta.finditer(szoveg or "")}
    return sorted(((n, slugok[n]) for n in talalt if n in slugok), key=lambda x: x[0])


# --- tervrajz (DWG/DXF) előnézete és nyílt formátumai ------------------------------------------------------------

@lru_cache(maxsize=2)
def _tervrajzok(utvonal: str, _jel: float) -> dict[str, dict]:
    """A nyilvános tervrajz-leltár (pipeline/tervrajzok.py) dokumentum szerint. A rejtett (érzékeny épület) rajzok nincsenek
    benne, így az oldaluk sem kap előnézetet."""
    try:
        adat = json.loads(Path(utvonal).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {t["dokumentum"]: t for t in adat.get("fajlok", []) if t.get("dokumentum") and t.get("svg")}


def tervrajz(azon: str, leltar: Path) -> dict | None:
    if not leltar.exists():
        return None
    return _tervrajzok(str(leltar), leltar.stat().st_mtime).get(azon)


def tervrajz_html(r: dict, cim: str) -> str:
    """A rajz előnézete (SVG, képként: szkriptet nem futtathat) és letöltései."""
    letolt = [f'<a href="{e(r["svg"])}">Rajz (SVG)</a>']
    if r.get("dxf"):
        letolt.append(f'<a href="{e(r["dxf"])}" download>DXF</a>')
    if r.get("geojson"):
        letolt.append(f'<a href="{e(r["geojson"])}" download>GeoJSON (térképre)</a>')
    adatok = [x for x in (r.get("formatum"), r.get("dwg_verzio"),
                          f"{len(r['retegek'])} réteg" if r.get("retegek") else "",
                          f"{r['feliratok_szama']} felirat" if r.get("feliratok_szama") else "") if x]
    eov = (" A rajz EOV-koordinátákban készült: a GeoJSON WGS84-re átszámolva, rétegenként és a feliratokkal, "
           "térképre tehető." if r.get("eov") else "")
    return ('<section class="dok-resz dok-rajz"><h2>Tervrajz</h2>'
            f'<a href="{e(r["svg"])}"><img src="{e(r["svg"])}" alt="A tervrajz előnézete: {e(cim)}" loading="lazy" '
            'decoding="async"></a>'
            f'<p class="dok-linkek">{" · ".join(letolt)}</p>'
            f'<p class="p-forras">{e(", ".join(adatok))}. Az előnézet és a nyílt formátumok a szentendrei.hu gépi '
            'átalakításai (LibreDWG, ezdxf): fekete-fehér, a kitöltések körvonallal; a betűtípusok eltérhetnek. '
            f'Az irányadó az eredeti.{eov}</p></section>')


# --- az oldal -------------------------------------------------------------------------------------------------------

def szoveg_html(szoveg: str) -> str:
    """A kinyert szöveg olvasható HTML-ként: oldalanként (lapdobás), bekezdésenként; a sortörések megmaradnak."""
    levagva = len(szoveg) > MAX_SZOVEG
    szoveg = szoveg[:MAX_SZOVEG]
    oldalak = [o.strip() for o in szoveg.split("\f")]
    ki = []
    for i, o in enumerate(oldalak, 1):
        if not o:
            continue
        bekezdesek = [b.strip() for b in re.split(r"\n\s*\n", o) if b.strip()]
        jel = f'<p class="dok-oldalszam">{i}. oldal</p>' if len(oldalak) > 1 else ""
        ki.append(jel + "".join(f"<p>{e(b)}</p>" for b in bekezdesek))
    return "".join(ki), levagva


def ld_json(t: dict, url: str) -> str:
    adat = {"@context": "https://schema.org", "url": url, "name": t["cim"], "inLanguage": "hu",
            "isAccessibleForFree": True, "sourceOrganization": "Szentendre Város Önkormányzata"}
    if t["tipus"] in ("rendelet", "hatalyos", "hatarozat"):
        adat |= {"@type": "Legislation", "legislationIdentifier": t.get("szam") or t["id"],
                 "legislationJurisdiction": "Szentendre",
                 "legislationType": "önkormányzati rendelet" if t["tipus"] != "hatarozat" else "képviselő-testületi határozat"}
        if t.get("datum"):
            adat["legislationDate"] = t["datum"]
    else:
        adat["@type"] = "DigitalDocument"
        if t.get("datum"):
            adat["datePublished"] = t["datum"]
    if t.get("url"):
        adat["sameAs"] = t["url"]
    return json.dumps(adat, ensure_ascii=False).replace("</", "<\\/")


def oldal(t: dict, jelzes: str, kozteruletek: list[tuple[str, str]], kapcsolodo: dict | None,
          rajz: dict | None = None) -> tuple[str, str, str, bool]:
    """(cím, leírás, tartalom, indexelhető) a tools/oldalak.lap() számára. t: a dokumentum (szöveggel)."""
    url = f"{ALAP}/dokumentum/{t['id']}"
    tipus = TIPUS_NEV.get(t["tipus"], t["tipus"])
    szoveg, levagva = szoveg_html(t.get("szoveg") or "")
    elso = " ".join((t.get("szoveg") or "").split())[:150]
    leiras = f"{tipus}, Szentendre{', ' + nap_hu(t['datum']) if t.get('datum') else ''}. " + (elso or t["cim"])
    meta = [e(tipus)]
    if t.get("szam"):
        meta.append(f"szám: {e(t['szam'])}")
    if t.get("datum"):
        meta.append(e(nap_hu(t["datum"])))
    if t.get("testulet"):
        meta.append(e(t["testulet"]))
    linkek = []
    if t.get("url"):
        linkek.append(f'<a href="{e(t["url"])}" rel="noopener">{"Eredeti (ZIP a város fájlmegosztóján)" if t.get("belso_ut") else "Eredeti dokumentum"}</a>')
    for i, m in enumerate(t.get("mellekletek") or [], 1):
        linkek.append(f'<a href="{e(m)}" rel="noopener">Melléklet{" " + str(i) if len(t["mellekletek"]) > 1 else ""}</a>')
    if t.get("forras"):
        linkek.append(f'<a href="{e(t["forras"])}" rel="noopener">A forrás oldala</a>')
    linkek.append(f'<a href="/api/v1/{API_MAPPA.get(t["tipus"], t["tipus"])}/{e(t["id"])}.json">Adat (JSON, CC BY 4.0)</a>')
    figy = []
    if jelzes:
        figy.append(e(jelzes.lstrip(" –,")))
    if t.get("forras_elerhetetlen"):
        figy.append(f"Az eredeti {e(nap_hu(t['forras_elerhetetlen']))} óta nem érhető el a forrásnál; a szöveg a saját másolatunkból.")
    if t.get("forrasbol_eltunt"):
        figy.append(f"A forrás {e(nap_hu(t['forrasbol_eltunt']))} óta nem sorolja fel ezt a dokumentumot.")
    if t.get("nincs_kozzeteve_ota") and not t.get("url"):
        figy.append(f"A város nem tette közzé ennek a határozatnak a szövegét (a címét közli); {e(nap_hu(t['nincs_kozzeteve_ota']))} óta észleljük."
                    + (f" A döntés napja legkorábban: {e(nap_hu(t['becsult_datum']))} (az előtte lévő határozat napja)."
                       if t.get("becsult_datum") else ""))
    if t.get("nev_eltakarva"):
        figy.append("A magánszemélyek nevét „magánszemély” szóra cseréltük (a lakossági nevet nem közöljük; a "
                    "közfeladatot ellátókét igen); az eredeti a forrásnál olvasható."
                    + (" Ebben az esetben döntésre vár, hogy a név közfeladatot ellátó személyé-e (akkor közölhető); "
                       "a döntésig eltakarva marad." if t.get("nev_dontesre_var") else ""))
    if kapcsolodo:
        figy.append(f'Helyébe lépett: <a href="/dokumentum/{e(kapcsolodo["id"])}">{e(kapcsolodo["cim"])}</a>.')
    kt = ""
    if kozteruletek:
        kt = ('<section class="dok-resz"><h2>Említett közterületek</h2><p class="dok-kt">'
              + " ".join(f'<a href="/kozterulet/{e(s)}">{e(n)}</a>' for n, s in kozteruletek) + "</p></section>")
    szoveg_resz = (f'<section class="dok-resz"><h2>A dokumentum szövege</h2><div class="dok-szoveg">{szoveg}</div>'
                   + (f'<p class="p-figy">A szöveg hosszú: itt az első {MAX_SZOVEG // 1000} ezer karaktere látszik; a teljes '
                      f'szöveg az adatfájlban.</p>' if levagva else "")
                   + "</section>") if szoveg else (
        '<section class="dok-resz"><h2>A dokumentum szövege</h2><p>Ennek a dokumentumnak a szövege nincs meg nálunk '
        '(a forrás nem közölte, vagy nem alakítható szöveggé). A címe kereshető; az eredeti a fenti linken.</p></section>')
    tartalom = (
        f'<div class="wrap page dokumentum">'
        f'<p class="kt-utvonal"><a href="/adattar/">Adattár</a> › {e(tipus)}</p>'
        f'<h1>{e(t["cim"])}</h1>'
        f'<p class="alcim">{" · ".join(meta)}</p>'
        + "".join(f'<p class="p-figy">{x}</p>' for x in figy)
        + f'<p class="dok-linkek">{" · ".join(linkek)}</p>'
        f'{tervrajz_html(rajz, t["cim"]) if rajz else ""}{kt}{szoveg_resz}'
        f'<p class="p-forras">A szöveget változtatás nélkül közöljük, ahogy a város közzétette (gépi szövegkinyeréssel; '
        f'szkennelt anyagnál szövegfelismeréssel, amely hibázhat). Az irányadó mindig az eredeti. Ha jogellenesen '
        f'közzétett személyes adatot lát, <a href="/adatkezeles#ulesanyagok">jelezze</a>.</p>'
        f'<script type="application/ld+json">{ld_json(t, url)}</script>'
        f'</div>')
    return f"{t['cim']}", leiras, tartalom, t["tipus"] in INDEXELHETO


def sitemap_index(tipusok: dict[str, int]) -> str:
    sorok = []
    for tipus, db in sorted(tipusok.items()):
        if tipus not in INDEXELHETO:
            continue
        for lap in range((db + SITEMAP_MERET - 1) // SITEMAP_MERET):
            sorok.append(f"  <sitemap><loc>{ALAP}/dokumentum/sitemap-{tipus}-{lap + 1}.xml</loc></sitemap>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(sorok) + "\n</sitemapindex>\n")


def sitemap(azonositok: list[tuple[str, str]]) -> str:
    """azonositok: [(azonosító, dátum)]."""
    sorok = [f"  <url><loc>{ALAP}/dokumentum/{e(a)}</loc></url>" for a, _ in azonositok]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(sorok) + "\n</urlset>\n")
