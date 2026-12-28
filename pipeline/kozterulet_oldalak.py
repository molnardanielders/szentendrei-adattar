# SPDX-License-Identifier: EUPL-1.2
"""Közterület-oldalak: minden szentendrei közterületnek saját, statikus oldala (/kozterulet/<név>).

Egy oldalon minden, ami arra a közterületre vonatkozik:
  - kis térkép (az utca és a környező utcák, OpenStreetMap), linkkel a parkolási és a hulladéknaptár-térképre;
  - parkolás: zóna, díj és a rendelet sora, a ma érvényes és a kihirdetett új rendelet szerint;
  - hulladékszállítás: a szelektív és zöldhulladék körzete, napja, a kommunális hulladék napja;
  - a város dokumentumai (határozatok, rendeletek, előterjesztések, ülésanyagok), amelyek a közterületet a nevével
    említik, idézettel és a forrás linkjével.
A közterület neve csak a teljes, jelleggel együtt írt alakjában számít említésnek („Bükkös part”, ragozva is:
„Bükkös parton”), hogy egy közszó („fő tér”) ne hozzon téves találatot.

Az oldalak statikusak, mert a keresők és az MI-asszisztensek így találják meg őket a legjobban (belépési pontok):
egy oldal tartalma csak akkor változik, ha az adat változik (dátumfüggő rész, pl. a következő szállítási nap, a
böngészőben számolódik). Kimenet: <adattár>/kozterulet/<slug>.html, index.html és sitemap.xml; a Caddy szolgálja ki.
"""
import html
import json
import math
import re
import sqlite3
import unicodedata

from .kozteruletek import abc_betu, abc_kulcs, kulcs
from .parkolasi_zonak import FOUT, Utcak

ALAP = "https://szentendrei.hu"
MAX_DOK = 40  # dokumentum közterületenként (a legújabbak); a többi a kereső linkjén
# Az OpenStreetMap névvel ellátott, de nem közterület útjai (sport- és terepösvények): ezeknek nem készül oldal.
NEM_KOZTERULET = re.compile(r"^quad track|\bhajtás$", re.I)
# A teljes térképhez a saját tárhelyről: Leaflet, a közös térképalap és az oldal szkriptje.
FEJ = ('<link rel="stylesheet" href="/vendor/leaflet-1.9.4/leaflet.css">\n'
       '<script src="/vendor/leaflet-1.9.4/leaflet.js" defer></script>\n'
       '<script src="/terkep.js" defer></script>\n<script src="/kozterulet.js" defer></script>\n')
TIPUS_NEV = {"rendelet": "rendelet", "hatarozat": "határozat", "hatalyos": "hatályos rendelet", "tervezet": "rendelettervezet",
             "ulesanyag": "ülésanyag", "cegdok": "városi cég dokumentuma", "szervezet": "intézmény"}
e = html.escape


def slug(nev: str) -> str:
    """„Dr. Nagy Lajos utca” → „dr-nagy-lajos-utca” (ékezet nélkül, csak betű, szám és kötőjel)."""
    s = unicodedata.normalize("NFKD", nev.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


# --- a közterület említései a dokumentumokban -----------------------------------------------------------------------

def emlites_minta(nev: str) -> re.Pattern:
    """A név, ragozva is („Bükkös part”, „Bükkös parton”, „Bükkös-parti”), a tulajdonnév nagybetűjével: a „fő tér”
    közszóként nem találat. A név előtt nem állhat betű (szó közepén nem kezdődhet)."""
    szavak = re.split(r"[\s-]+", nev.strip())
    torzs = r"[\s-]+".join(re.escape(s) for s in szavak[:-1])
    utolso = re.escape(szavak[-1])
    # A szóvégi a és e a toldalék előtt megnyúlik: utca → utcában, utcán, utcát; Duna → Dunán (az „utcai” nem).
    if utolso[-1:] in "ae":
        utolso = utolso[:-1] + {"a": "[aá]", "e": "[eé]"}[utolso[-1]]
    return re.compile(rf"(?<![\w]){torzs + r'[\s-]+' if torzs else ''}{utolso}\w*")


def emlitesek(con: sqlite3.Connection, nev: str, limit: int = MAX_DOK) -> tuple[list[dict], int]:
    """(a legújabb említő dokumentumok, összes darab). Az FTS5 kifejezés-keresés gyors előszűrés, a pontos
    egyezést (név + rag) a szövegen ellenőrizzük, és onnan vesszük az idézetet is."""
    szavak = [s for s in re.findall(r"\w+", nev.lower())]
    if not szavak:
        return [], 0
    kif = '"' + " ".join(szavak[:-1] + [szavak[-1]]) + '"*' if len(szavak) > 1 else f'"{szavak[0]}"*'
    minta = emlites_minta(nev)
    sorok = con.execute(
        """SELECT d.id, d.tipus, d.szam, d.datum, d.cim, d.url, d.szoveg, d.extra FROM kereso
           JOIN dokumentum d ON d.id = kereso.id WHERE kereso MATCH ?""", (kif,)).fetchall()
    ki = []
    for azon, tipus, szam, datum, cim, url, szoveg, extra in sorok:
        m = minta.search(szoveg or "") or minta.search(cim or "")
        if not m:
            continue
        forras = m.string
        eleje, vege = max(0, m.start() - 140), min(len(forras), m.end() + 140)
        idezet = " ".join(forras[eleje:vege].replace("\f", " ").split())
        x = json.loads(extra) if extra else {}
        ki.append({"id": azon, "tipus": tipus, "szam": szam, "datum": datum or x.get("ules_honap", ""), "cim": cim,
                   "url": url, "idezet": ("… " if eleje else "") + idezet + (" …" if vege < len(forras) else ""),
                   "talalat": m.group(0)})
    ki.sort(key=lambda d: (d["datum"] or "", d["id"]), reverse=True)
    return ki[:limit], len(ki)


def emlitesek_nevekkel(con: sqlite3.Connection, nevek: list[str], limit: int = MAX_DOK) -> tuple[list[dict], int]:
    """Mint az emlitesek(), de több névalakra (pl. a térképi „Bogdányi utca” és a jegyzékbeli „Bogdányi út”):
    a találatok uniója, dokumentumonként egyszer, a legújabbak elöl."""
    if len(nevek) == 1:
        return emlitesek(con, nevek[0], limit)
    egyutt: dict[str, dict] = {}
    for n in nevek:
        for d in emlitesek(con, n, 100000)[0]:
            egyutt.setdefault(d["id"], d)
    ki = sorted(egyutt.values(), key=lambda d: (d["datum"] or "", d["id"]), reverse=True)
    return ki[:limit], len(ki)


UTCA_UT = {"utca", "ut"}


def testver_nevek(kozteruletek: list[dict]) -> dict[str, list[str]]:
    """{térképi név: [jegyzékbeli név]}: ugyanaz az utca a város jegyzékében „X út”, a térképen „X utca” (vagy fordítva).
    Csak ha a jegyzékbeli tétel nincs a térképen, és pontosan egy azonos nevű, utca ↔ út jellegű térképi tétel van
    (a névfeloldó is ezt veszi biztosnak); köz, tér, sor … eltérésnél nem, mert az gyakran két külön közterület."""
    alapok: dict[str, list[dict]] = {}
    for t in kozteruletek:
        r = kulcs(t["nev"]).split()
        if len(r) >= 2 and r[-1] in UTCA_UT:
            alapok.setdefault(" ".join(r[:-1]), []).append(t)
    ki: dict[str, list[str]] = {}
    for lista in alapok.values():
        terkep = [t for t in lista if t.get("osm")]
        if len(terkep) != 1:
            continue
        for t in lista:
            if not t.get("osm") and t["nev"] != terkep[0]["nev"]:
                ki.setdefault(terkep[0].get("nev_osm") or terkep[0]["nev"], []).append(t["nev"])
    return ki


# --- kis térkép (inline SVG, külső kérés és szkript nélkül) --------------------------------------------------------

def mini_terkep(k: str, utcak: Utcak, szelesseg: int = 640, magassag: int = 300) -> str:
    if k not in utcak.utak:
        return ""
    sajat = utcak.vonalak(k)
    pontok = [p for v in sajat for p in v]
    if not pontok:
        return ""
    lat0 = sum(p[0] for p in pontok) / len(pontok)
    kx = math.cos(math.radians(lat0))
    min_y, max_y = min(p[0] for p in pontok), max(p[0] for p in pontok)
    min_x, max_x = min(p[1] for p in pontok) * kx, max(p[1] for p in pontok) * kx
    # ráhagyás: legalább ~250 m, és a hosszabbik oldal 35%-a, hogy a környék is látsszon
    rah = max(0.0023, 0.35 * max(max_y - min_y, max_x - min_x))
    min_y, max_y, min_x, max_x = min_y - rah, max_y + rah, min_x - rah, max_x + rah
    arany = min(szelesseg / (max_x - min_x), magassag / (max_y - min_y))
    dx = (szelesseg - (max_x - min_x) * arany) / 2
    dy = (magassag - (max_y - min_y) * arany) / 2

    def xy(p):
        return f"{(p[1] * kx - min_x) * arany + dx:.1f},{(max_y - p[0]) * arany + dy:.1f}"

    def latszik(v):
        return any(min_y <= p[0] <= max_y and min_x <= p[1] * kx <= max_x for p in v)

    kornyek, nevek = [], []
    for kk in utcak.utak:
        if kk == k or kk in FOUT:
            continue
        for v in utcak.vonalak(kk):
            if latszik(v):
                kornyek.append(f'<polyline points="{" ".join(xy(p) for p in v)}"/>')
    vonalak = "".join(f'<polyline points="{" ".join(xy(p) for p in v)}"/>' for v in sajat)
    # A böngészőben ennek a helyére a teljes alaptérkép kerül (kozterulet.js, terkep.js): épületek, víz, zöld, nevek,
    # nagyítással. A rajz a tartalék (JavaScript nélkül, és a keresőknek); a vonal koordinátái a data-vonalak-ban.
    koord = [[[round(p[1], 6), round(p[0], 6)] for p in v] for v in sajat]
    return (f'<div class="kt-terkep-doboz" data-vonalak="{e(json.dumps(koord, separators=(",", ":")))}">'
            f'<svg class="kt-terkep" viewBox="0 0 {szelesseg} {magassag}" role="img" '
            f'aria-label="{e(utcak.nevek[k])} és környéke a térképen">'
            f'<g class="kt-kornyek">{"".join(kornyek)}</g><g class="kt-sajat">{vonalak}</g></svg></div>')


# --- parkolás és hulladék ------------------------------------------------------------------------------------------

def parkolas_resz(nev: str, zonak: dict) -> str:
    if not zonak:
        return ""
    sorok = []
    for r in zonak.get("rendeletek", []):
        mikor = f"{r['mettol'][:4]}. január 1-jétől" if r.get("mettol", "").endswith("-01-01") else (
            f"{r['mettol']}-tól" if r.get("mettol") else "Ma")
        sajat = [f["properties"] for f in r["features"] if f["properties"].get("hely") == nev]
        kezi = [k for k in r.get("kezi", []) if nev.lower() in (k.get("hely") or k.get("szoveg") or "").lower()]
        if sajat:
            elemek = []
            for p in {(p["zona"], p["szoveg"], p.get("megjegyzes", "")): p for p in sajat}.values():
                leiras = (r.get("info", {}).get("zonak") or {}).get(p["zona"], "")
                elemek.append(f"<li><b>{e(p['zona'])}</b>{': ' + e(leiras) if leiras else ''}"
                              f"{' – ' + e(p['megjegyzes']) if p.get('megjegyzes') else ''}"
                              f"<br><small>A rendelet sora: „{e(p['szoveg'])}”</small></li>")
            szoveg = f"<ul>{''.join(elemek)}</ul>"
        elif kezi:
            szoveg = ("<p>A rendelet említi, de a térképen még nem ábrázolt sorban: "
                      + "; ".join(f"„{e(k['szoveg'])}” ({e(k['zona'])})" for k in kezi) + ".</p>")
        else:
            szoveg = "<p>A rendelet 1. melléklete nem sorolja fel: nem díjköteles várakozási terület.</p>"
        sorok.append(f"<h3>{e(mikor)} – {e(r['rendelet'])} rendelet</h3>{szoveg}"
                     f"<p><small><a href=\"{e(r['forras'])}\">A rendelet szövege</a>. {e(r.get('info', {}).get('ido', ''))}</small></p>")
    return (f'<section class="kt-resz"><h2>Parkolás</h2>{"".join(sorok)}'
            f'<p><a href="/parkolas?utca={e(nev)}">Megnézem a parkolási térképen</a></p></section>')


def hulladek_resz(nev: str, hulladek: dict) -> str:
    sorok, adat = [], []
    for t in (hulladek or {}).get("evek", []):
        p = next((f["properties"] for f in t["utcak"]["features"] if f["properties"]["n"] == nev), None)
        if not p:
            continue
        korzetek = [t["korzetek"][i] for i in p["k"]]
        reszek = [f"szelektív és zöldhulladék: <b>{e(k['korzet'])}</b> körzet, {e(k['nap'].lower())}" for k in korzetek]
        if p.get("v"):
            reszek.append(f"kommunális hulladék: <b>{e(', '.join(x.lower() for x in p['v']))}</b>")
        if p.get("sz"):
            reszek.append(f"szakaszonként eltér: {e(p['sz'])}")
        sorok.append(f"<li><b>{t['ev']}</b>: {'; '.join(reszek)}. <small><a href=\"{e(t['forras'])}\">A szolgáltató naptára</a></small></li>")
        adat.append({"ev": t["ev"], "k": [{"korzet": k["korzet"], "szelektiv": k["szelektiv"], "zold": k["zold"]} for k in korzetek]})
    if not sorok:
        return ""
    # A következő időpontokat a böngésző számolja (így az oldal nem változik naponta): data-hulladek attribútum.
    return (f'<section class="kt-resz"><h2>Hulladékszállítás</h2><ul>{"".join(sorok)}</ul>'
            f'<p class="kt-kovetkezo" data-hulladek="{e(json.dumps(adat, ensure_ascii=False, separators=(",", ":")))}"></p>'
            f'<p><a href="/hulladek?utca={e(nev)}">Megnézem a hulladéknaptár-térképen</a></p></section>')


def dokumentum_resz(nev: str, doks: list[dict], osszes: int) -> str:
    if not doks:
        return ('<section class="kt-resz"><h2>A város dokumentumaiban</h2><p>A feldolgozott dokumentumok egyike sem '
                'említi ezen a néven.</p></section>')
    elemek = "".join(
        f'<li><a href="/dokumentum/{e(d["id"])}">{e(d["cim"])}</a><span class="kt-meta">'
        f'{e(TIPUS_NEV.get(d["tipus"], d["tipus"]))}{" · " + e(d["datum"]) if d["datum"] else ""}</span>'
        f'<span class="kt-idezet">{e(d["idezet"])}</span></li>' for d in doks)
    tobb = (f'<p>Összesen {osszes} dokumentum említi; itt a {len(doks)} legújabb. '
            f'<a href="/?q={e(nev)}">Az összes a keresőben</a>.</p>') if osszes > len(doks) else ""
    return f'<section class="kt-resz"><h2>A város dokumentumaiban</h2><ul class="kt-doklista">{elemek}</ul>{tobb}</section>'


def emberi_resz(nev: str, emberi: list[dict]) -> str:
    """Ha ehhez a közterülethez elfogadott emberi javítás érkezett (a webappból, api/fiok.py), azt jelezzük."""
    sajat = [t for t in emberi if t.get("kozterulet") == nev]
    if not sajat:
        return ""
    def bizonyitek(t):
        b = [x for x, van in (("helyadatos fotóval", t.get("helyadatos_fotoval")),
                              ("fotóval", t.get("fotoval") and not t.get("helyadatos_fotoval")),
                              ("szöveges leírással", t.get("szoveges"))) if van]
        return f" ({', '.join(b)})" if b else ""
    def mondat(t):
        if t.get("dontes") == "helyes":
            return f"a dokumentumokban szereplő „{e(t.get('eredeti', ''))}” név erre a közterületre vonatkozik"
        return "létező közterület, pontosan így hívják"
    elemek = "".join(f'<li>{e(t.get("elfogadva", ""))}: {mondat(t)}{bizonyitek(t)}.</li>' for t in sajat)
    return (f'<section class="kt-resz kt-emberi"><h2>Emberi javítás</h2><p>Ehhez a közterülethez a szentendrei.hu '
            f'felhasználói helyismeretük alapján javítást küldtek, és ellenőrzés után elfogadtuk:</p><ul>{elemek}</ul>'
            f'<p class="p-forras">Miért kell emberi javítás: <a href="/javitas">Javítás</a>.</p></section>')


NINCS_TERKEP = ('<p class="kt-nincs-terkep">Ez a közterület még nem szerepel az OpenStreetMap térképén, ezért itt '
                'nincs térkép. Ha ismeri, felrajzolhatja: <a href="https://www.openstreetmap.org/">openstreetmap.org</a>.</p>')


def elnevezes_resz(t: dict | None) -> str:
    """Ha a város határozata nevezte el (vagy át) a közterületet: melyik határozat, mikor, melyik helyrajzi számot."""
    if not t:
        return ""
    hatarozat = (t.get("cim") or t["hatarozat"]).split(" – ")[0]
    reszlet = "; ".join(x for x in (t.get("datum", "").replace("-", ". ") + "." if t.get("datum") else "",
                                    f"{', '.join(t['hrsz'])} hrsz" if t.get("hrsz") else "") if x)
    regi = f" Korábbi neve: {e(t['regi_nev'])}." if t.get("regi_nev") else ""
    return (f'<p class="kt-elnevezes">A nevét a <a href="{e(t["url"])}">{e(hatarozat)}</a> adta'
            f'{f" ({e(reszlet)})" if reszlet else ""}.{regi}</p>')


def oldal(nev: str, k: str, utcak: Utcak, zonak: dict, hulladek: dict, doks: list[dict], osszes: int,
          emberi: list[dict] | None = None, elnevezes: dict | None = None) -> tuple[str, str, str]:
    """(cím, leírás, tartalom) a tools/oldalak.lap() számára."""
    leiras = (f"{nev}, Szentendre: parkolási zóna és díj, hulladékszállítási napok, és a város határozatai, "
              f"előterjesztései, amelyek {'említik' if doks else 'a közterületre vonatkoznak'}.")
    ld = {"@context": "https://schema.org", "@type": "Place", "name": f"{nev}, Szentendre",
          "address": {"@type": "PostalAddress", "streetAddress": nev, "addressLocality": "Szentendre", "postalCode": "2000",
                      "addressCountry": "HU"},
          "url": f"{ALAP}/kozterulet/{slug(nev)}"}
    tartalom = (
        f'<div class="wrap page kozterulet">'
        f'<p class="kt-utvonal"><a href="/kozterulet/">Közterületek</a> › {e(nev)}</p>'
        f'<h1>{e(nev)}</h1>'
        f'<p class="alcim">Közterület Szentendrén. Minden egy helyen, ami rá vonatkozik a város nyilvános adataiból: '
        f'parkolás, hulladékszállítás, határozatok és előterjesztések.</p>'
        f'{elnevezes_resz(elnevezes)}'
        f'{mini_terkep(k, utcak) or NINCS_TERKEP}'
        f'{parkolas_resz(nev, zonak)}{hulladek_resz(nev, hulladek)}{dokumentum_resz(nev, doks, osszes)}'
        f'{emberi_resz(nev, emberi or [])}'
        f'<p class="p-forras">Térkép: © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap-közreműködők</a> '
        f'(ODbL). A parkolás a rendeletből, a hulladékszállítás a szolgáltató naptárából, gépi feldolgozással: az '
        f'irányadó mindig a forrás. Hibát lát? <a href="/javitas">Jelezze</a>.</p>'
        f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>'
        f'</div>')
    return f"{nev}, Szentendre", leiras, tartalom


ADATLAP_DOK = 10  # az adatlapba (és így az MI-kereső utcalapjába) ennyi említő dokumentum kerül, a legújabbak


def adatlap(nev: str, s: str, doks: list[dict], osszes: int) -> str:
    """A közterület-oldal adatai JSON-ban (<adattár>/kozterulet/<slug>.json, nyilvános: /kozterulet/<slug>.json).
    Az MI-kereső utcalapja ebből veszi a közterületet említő dokumentumokat."""
    return json.dumps({"nev": nev, "url": f"{ALAP}/kozterulet/{s}", "osszes": osszes,
                       "dokumentumok": [{k: d.get(k, "") for k in ("id", "tipus", "szam", "datum", "cim", "idezet")}
                                        for d in doks[:ADATLAP_DOK]]},
                      ensure_ascii=False, indent=1) + "\n"


def index_oldal(nevek: list[str]) -> str:
    betuk: dict[str, list[str]] = {}
    for n in sorted(nevek, key=abc_kulcs):
        betuk.setdefault(abc_betu(n), []).append(n)
    reszek = "".join(f'<h2 id="b-{e(b)}">{e(b)}</h2><ul class="kt-index">'
                     + "".join(f'<li><a href="/kozterulet/{slug(n)}">{e(n)}</a></li>' for n in lista) + "</ul>"
                     for b, lista in betuk.items())
    ugras = " ".join(f'<a href="#b-{e(b)}">{e(b)}</a>' for b in betuk)
    return (f'<div class="wrap page kozterulet"><h1>Közterületek</h1>'
            f'<p class="alcim">Szentendre {len(nevek)} közterülete. Mindegyik oldalán: parkolás, hulladékszállítás, '
            f'és a város dokumentumai, amelyek említik.</p><p class="kt-betuk">{ugras}</p>{reszek}</div>')


def run() -> dict:
    import sys

    from .common import ADATOK, DB_PATH, ROOT, SITE_API, ellenorzes_rogzit, log, read_json
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tools.oldalak import lap  # a weboldal közös fejléce, lábléce és arculata

    osm = read_json(ADATOK / "kozteruletek" / "osm.json")
    if not osm:
        return {"hiba": "nincs OpenStreetMap-utcaadat (pipeline.kozteruletek)"}
    utcak = Utcak(osm)
    zonak = read_json(SITE_API / "parkolasi-zonak.json") or {}
    hulladek = read_json(SITE_API / "hulladek-terkep.json") or {}
    emberi = (read_json(SITE_API / "emberi-javitasok.json") or {}).get("javitasok", [])
    testverek = testver_nevek((read_json(SITE_API / "kozteruletek.json") or {}).get("kozteruletek", []))
    elnev = {kulcs(t["nev"]): t for t in (read_json(SITE_API / "kozterulet-elnevezesek.json") or {})
             .get("elnevezesek", [])}   # időrendben: a legutóbbi határozat marad
    cel = ADATOK / "kozterulet"
    cel.mkdir(parents=True, exist_ok=True)
    nevek = {k: n for k, n in utcak.nevek.items() if k not in FOUT and not NEM_KOZTERULET.search(n)}
    # Ami nincs az OpenStreetMapben, de a város elnevező határozata vagy emberi döntés igazolja: térkép nélküli oldal.
    meglevo = {slug(n) for n in nevek.values()}
    for t in (read_json(SITE_API / "kozteruletek.json") or {}).get("kozteruletek", []):
        if not t.get("osm") and (t.get("elnevezes") or t.get("emberi_dontes")) and slug(t["nev"]) not in meglevo:
            nevek[f"igazolt:{kulcs(t['nev'])}"] = t["nev"]
    slugok: dict[str, str] = {}
    irt, valtozott, emlitett = 0, 0, 0
    with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as con:
        for k, nev in sorted(nevek.items(), key=lambda x: x[1]):
            s = slug(nev)
            if s in slugok:
                continue  # azonos nevű közterület (egy név, több OSM-darab): egy oldal
            slugok[s] = nev
            doks, osszes = emlitesek_nevekkel(con, [nev, *testverek.get(nev, [])])  # a jegyzékbeli alak említései is
            emlitett += bool(doks)
            cim, leiras, tartalom = oldal(nev, k, utcak, zonak, hulladek, doks, osszes, emberi, elnev.get(kulcs(nev)))
            szoveg = lap(cim, leiras, tartalom, f"/kozterulet/{s}", True, FEJ)
            ut = cel / f"{s}.html"
            if not ut.exists() or ut.read_text(encoding="utf-8") != szoveg:
                ut.write_text(szoveg, encoding="utf-8")
                valtozott += 1
            # Ugyanez géppel olvasható alakban: ebből dolgozik az MI-kereső utcalapja (api/utcalap.py), így az oldal
            # és az MI ugyanazokat az említéseket látja. Dátum nincs benne, hogy csak az adat változásakor változzon.
            adat = adatlap(nev, s, doks, osszes)
            jut = cel / f"{s}.json"
            if not jut.exists() or jut.read_text(encoding="utf-8") != adat:
                jut.write_text(adat, encoding="utf-8")
            irt += 1
    (cel / "index.html").write_text(lap("Közterületek", f"Szentendre {len(slugok)} közterülete: parkolás, "
                                        "hulladékszállítás és a város dokumentumai közterületenként.",
                                        index_oldal(list(slugok.values())), "/kozterulet/"), encoding="utf-8")
    for regi in [*cel.glob("*.html"), *cel.glob("*.json")]:  # megszűnt (átnevezett) közterület: ne maradjon elavult oldal
        if regi.stem != "index" and regi.stem not in slugok:
            regi.unlink()
    (cel / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + f"  <url><loc>{ALAP}/kozterulet/</loc></url>\n"
        + "".join(f"  <url><loc>{ALAP}/kozterulet/{s}</loc></url>\n" for s in sorted(slugok)) + "</urlset>\n",
        encoding="utf-8")
    ellenorzes_rogzit("kozterulet_oldalak", {"forras": "OpenStreetMap + adattár", "oldalak": irt})
    log.info("Közterület-oldalak: %s oldal (változott %s), %s közterületet említ dokumentum", irt, valtozott, emlitett)
    return {"oldalak": irt, "valtozott": valtozott, "emlitett": emlitett}


if __name__ == "__main__":
    from .common import setup_logging
    setup_logging()
    print(run())
