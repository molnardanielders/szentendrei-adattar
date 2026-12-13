# SPDX-License-Identifier: EUPL-1.2
"""1b. lépés: a képviselő-testületi határozatok a szentendre.hu-ról, 2003-tól.

A város minden évfolyamhoz külön oldalt tart fenn (2003-as-hatarozatok … 2026-os-hatarozatok, plusz a 2020–2021-es
veszélyhelyzeti döntések). Az oldalon a határozatok címe áll, és egy Nextcloud-mappa („A határozatok teljes szövege”),
amelyben minden határozat külön PDF-ben van („062-2026-Hatarozat-….pdf”, mellékletei „062-2026-Melleklet-01-….pdf”).
A 2026-os oldalon ezen felül határozatonként külön link is van; ahol ez üres („#”), a mappából pótoljuk.

Kímélő: a tárgyév és az előző év oldalát naponta, a régebbieket hetente nézzük meg (2 kérés évfolyamonként: az oldal és
a mappa listája). A dokumentumok letöltése a 2. lépésben (szovegek.py), futásonként korlátozott számban.

Kimenet: <adattár>/hatarozatok/<év>.json (veszélyhelyzeti döntések: <év>-vh.json).
A határozat dátuma a fájlnévből (2025-től) vagy a szövegből (epites.datum_szovegbol).
"""
import datetime
import html as htmlmod
import re
import sys
from urllib.parse import quote, unquote

import requests
from bs4 import BeautifulSoup

from .anonim import dontesek as anonim_dontesek
from .anonim import tetel_anonimizalasa
from .common import ADATOK, UA, ellenorzes_rogzit, eltunteket_megtart, http_get, log, read_json, setup_logging, write_json
from .rendeletek import temak

ALAP = "https://szentendre.hu/varoshaza/onkormanyzat/hatarozatok/"
INDEX = ALAP + "2026-os-hatarozatok"  # ennek a menüje sorolja fel az összes évfolyamot
NEXTCLOUD = "https://ph.szentendre.hu/nextcloud"
FORRASOK = {2026: INDEX}  # az egyedi linkes (régi) feldolgozás; a többi évfolyam a mappából jön
REGI_EVFOLYAM_NAP = 7  # a lezárt évfolyamokat ennyi naponta nézzük meg újra
SLUG_RE = re.compile(r"/varoshaza/onkormanyzat/hatarozatok/((\d{4})-[a-z]+-(?:veszelyhelyzettel-kapcsolatos-)?hatarozatok)")
# „062-2026-Hatarozat-….pdf”, mellékletei „062-2026-Melleklet-01-….pdf”. Van, ahol a határozat fájlja más szóval
# kezdődik („198-2026-Interpellacio-elfogadasa-….pdf”): ami nem melléklet, az a határozat szövege (3. csoport üres).
FAJL_RE = re.compile(r"^(\d{3})-(\d{4})-(Hatarozat|Melleklet|(?=[^\W\d_]))(?:-?(\d+))?-?(.*?)(?:-(\d{4}-\d{2}-\d{2}))?"
                     r"\.(pdf|docx?|xlsx?|odt)$", re.I)
CIM_RE = re.compile(r"^(\d+)/(\d{4})\.\s*(.+)$", re.S)


def parse(html: str, forras_url: str, ev: int) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    gyoker = soup.find("main") or soup
    tetelek: dict[str, dict] = {}
    aktualis = None
    for el in gyoker.find_all(["strong", "b", "a"]):
        if el.name in ("strong", "b"):
            szoveg = " ".join(el.get_text(" ").split())
            m = CIM_RE.match(szoveg)
            if not m or int(m.group(2)) != ev:
                continue
            sorszam, _, targy = m.groups()
            azon = f"hatarozat-{ev}-{int(sorszam):03d}"
            if azon in tetelek:  # ugyanaz a cím kétszer (pl. <p><strong>) – az elsőt tartjuk meg
                aktualis = tetelek[azon]
                continue
            aktualis = tetelek[azon] = {
                "id": azon, "tipus": "hatarozat", "szam": f"{sorszam}/{ev}", "datum": "",
                "cim": f"{sorszam}/{ev}. Kt. határozat – {targy.strip()}", "url": "", "mellekletek": [],
                "temak": temak(targy), "forras": forras_url, "ures_link": False,
            }
        elif aktualis is not None:
            href = el.get("href") or ""
            felirat = el.get_text(" ", strip=True).lower()
            if href.strip() == "#":
                aktualis["ures_link"] = True
            elif "nextcloud" in href:
                if "melléklet" in felirat:
                    aktualis["mellekletek"].append(href)
                elif not aktualis["url"]:
                    aktualis["url"] = href
    lista = sorted(tetelek.values(), key=lambda t: t["id"])
    for t in lista:
        t["ures_link"] = t["ures_link"] and not t["url"]
    return lista


def evfolyamok(index_html: str) -> list[tuple[str, int, bool]]:
    """Az évfolyam-oldalak a menüből: [(slug, év, veszélyhelyzeti-e)], évszám szerint csökkenő sorrendben."""
    s = index_html.replace("\\u002F", "/")
    talalt = {(m.group(1), int(m.group(2)), "veszelyhelyzet" in m.group(1)) for m in SLUG_RE.finditer(s)}
    return sorted(talalt, key=lambda x: (-x[1], x[2]))


def cimek(oldal_html: str, ev: int) -> dict[int, str]:
    """A határozatok címe az évfolyam oldaláról: „<strong>12/2015.</strong> – tárgy”. {sorszám: tárgy}"""
    s = (oldal_html.replace("\\u003C", "<").replace("\\u003E", ">").replace("\\u002F", "/")
         .replace('\\"', '"').replace("\\n", " "))
    ki: dict[int, str] = {}
    for m in re.finditer(r"<strong>\s*(\d{1,3})\s*/\s*" + str(ev) + r"\.?\s*</strong>\s*[–\-:]?\s*(.*?)</p>", s, re.S):
        targy = " ".join(htmlmod.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).split())
        ki.setdefault(int(m.group(1)), targy)
    return ki


def mappa_tokenek(oldal_html: str) -> list[str]:
    """Az oldal Nextcloud-megosztásai, a legvalószínűbb évfolyam-mappával kezdve.

    A honlap 2026 vége óta minden oldalon hoz menübeli megosztásokat is (pl. a vagyonnyilatkozatokét), ezek az oldal
    elején állnak. Az évfolyam saját mappája a „teljes szövege” felirat mellett van; ha ilyen nincs, az oldal saját
    megosztásai a menü után, tehát hátulról előre próbáljuk őket. Hogy melyik a jó, a mappa tartalma dönti el (run)."""
    s = oldal_html.replace("\\u002F", "/")
    talalt = [(m.group(1), m.start()) for m in re.finditer(r"nextcloud/index\.php/s/([A-Za-z0-9]+)", s)]
    felirat = [m.start() for m in re.finditer(r"teljes szövege", s)]
    kozeli = sorted(((min(abs(p - f) for f in felirat), t) for t, p in talalt if felirat and min(abs(p - f) for f in felirat) < 400))
    sorrend = [t for _, t in kozeli] + [t for t, _ in reversed(talalt)]
    return list(dict.fromkeys(sorrend))


def mappa_token(oldal_html: str) -> str | None:
    """A legvalószínűbb évfolyam-mappa (ellenőrzés nélkül)."""
    t = mappa_tokenek(oldal_html)
    return t[0] if t else None


KOZZETETEL_TURELEM = 30  # nap: ennyi idő után számít egy fájl nélküli határozat „nem közzétettnek” (feltöltési késés)


def kozzetetel_jelol(tetelek: list[dict], regi: dict[str, dict], ma: str) -> None:
    """Ha egy határozat címét a város közli, de a szövegét nem tette fel a fájlmegosztóra, ezt rögzítjük: a
    „nincs_kozzeteve_ota” az első nap, amikor fájl nélkül láttuk (így derül ki, mióta hiányzik). Ha a fájl
    megjelenik, a jelzés lekerül. Ezekből lesz a közérdekű adatigénylés listája."""
    for t in tetelek:
        if t.get("url"):
            t.pop("nincs_kozzeteve_ota", None)
            t.pop("becsult_datum", None)
        else:
            t["nincs_kozzeteve_ota"] = regi.get(t["id"], {}).get("nincs_kozzeteve_ota") or ma
    becsult_datumok(tetelek)


def _sorszam(t: dict) -> int | None:
    m = re.match(r"(\d+)/", t.get("szam", ""))
    return int(m.group(1)) if m else None


def becsult_datumok(tetelek: list[dict]) -> None:
    """A fájl nélküli határozat dátuma a fájlból nem derül ki, de a sorszámok időrendben nőnek: a döntés legkésőbb az
    utána következő, dátummal ismert határozat napján, legkorábban az előtte lévőén született. Becslésnek az előtte
    lévő (korábbi) dátumot vesszük („becsult_datum”), mert az biztosan nem későbbi a valóságosnál."""
    ismert = sorted((n, t["datum"]) for t in tetelek if (n := _sorszam(t)) is not None and t.get("datum"))
    for t in tetelek:
        if t.get("url") or t.get("datum"):
            continue
        n = _sorszam(t)
        elotte = [d for m, d in ismert if n is not None and m < n]
        if elotte:
            t["becsult_datum"] = max(elotte)
        else:
            t.pop("becsult_datum", None)


def nem_kozzetettek(tetelek: list[dict], ma: datetime.date, turelem: int = KOZZETETEL_TURELEM) -> list[str]:
    """A legalább `turelem` napja fájl nélküli határozatok száma (pl. „12/2026”). Késik, ha a döntés (becsült)
    napja vagy az első észlelés legalább `turelem` napja volt, vagy ha egy korábbi évfolyamé: ezek biztosan nem
    feltöltési késések."""
    hatar = ma - datetime.timedelta(days=turelem)

    def kesik(t: dict) -> bool:
        ev = int(t["szam"].split("/")[1][:4])
        nap = t.get("datum") or t.get("becsult_datum")
        return (ev < hatar.year or datetime.date.fromisoformat(t["nincs_kozzeteve_ota"]) <= hatar
                or bool(nap and datetime.date.fromisoformat(nap[:10]) <= hatar))
    return [t["szam"] for t in tetelek if t.get("nincs_kozzeteve_ota") and not t.get("forrasbol_eltunt")
            and not ures_sorszam(t) and kesik(t)]


def ures_sorszam(t: dict) -> bool:
    """A város oldalán „ÜRES” címmel szereplő sorszám: kihagyott vagy fel nem használt szám, nem hiányzó határozat."""
    return bool(re.search(r"–\s*ÜRES\s*$", t.get("cim", "")))


MAPPA_PROBA = 4  # ennyi megosztást nézünk meg évfolyamonként, mire megtaláljuk a határozatok mappáját


def evfolyam_mappa(oldal_html: str, ev: int) -> tuple[str | None, list[str]]:
    """(token, fájlok): az első olyan megosztás, amelyben az évfolyam határozatai vannak („062-2026-Hatarozat-…”).
    Ha egyikben sincs: (None, []) – ilyenkor a hívó megtartja a korábbi adatot és jelez."""
    for token in mappa_tokenek(oldal_html)[:MAPPA_PROBA]:
        try:
            fajlok = mappa_lista(token)
        except requests.RequestException as e:
            log.warning("Határozatok: a(z) %s megosztás nem listázható (%s)", token, e)
            continue
        if any((m := FAJL_RE.match(n)) and int(m.group(2)) == ev for n in fajlok):
            return token, fajlok
    return None, []


def mappa_lista(token: str) -> list[str]:
    """A nyilvános Nextcloud-mappa fájljai (WebDAV PROPFIND, egy kérés)."""
    r = requests.request("PROPFIND", f"{NEXTCLOUD}/public.php/dav/files/{token}/",
                         headers={"User-Agent": UA, "Depth": "1"}, timeout=120)
    r.raise_for_status()
    nevek = [unquote(h).rstrip("/").rsplit("/", 1)[-1] for h in re.findall(r"<d:href>([^<]+)</d:href>", r.text)]
    return [n for n in nevek[1:] if n]


def fajl_url(token: str, nev: str) -> str:
    return f"{NEXTCLOUD}/public.php/dav/files/{token}/{quote(nev)}"


def mappa_tetelek(ev: int, vh: bool, cim: dict[int, str], fajlok: list[str], token: str | None, forras: str) -> list[dict]:
    """Az évfolyam határozatai a címlistából és a mappa fájljaiból."""
    fo: dict[int, tuple[str, str]] = {}
    mell: dict[int, list[str]] = {}
    for nev in sorted(fajlok):
        m = FAJL_RE.match(nev)
        if not m or int(m.group(2)) != ev:
            continue
        sorszam = int(m.group(1))
        if m.group(3).lower() == "melleklet":
            mell.setdefault(sorszam, []).append(nev)
        elif m.group(3).lower() == "hatarozat" or sorszam not in fo:
            if sorszam in fo:  # a „Hatarozat-” nevű az elsődleges; az előbb talált másik fő fájl mellékletként marad
                mell.setdefault(sorszam, []).append(fo[sorszam][0])
            fo[sorszam] = (nev, m.group(6) or "")
        else:
            mell.setdefault(sorszam, []).append(nev)  # egy második, nem „Hatarozat-” nevű fő fájl: mellékletként
    tetelek = []
    for sorszam in sorted(set(cim) | set(fo)):
        nev, datum = fo.get(sorszam, ("", ""))
        targy = cim.get(sorszam) or nev_targy(nev)
        jelzo = " (veszélyhelyzet)" if vh else ""
        tetelek.append({
            "id": f"hatarozat-{ev}-{'vh-' if vh else ''}{sorszam:03d}", "tipus": "hatarozat",
            "szam": f"{sorszam}/{ev}" + (" vh" if vh else ""), "datum": datum,
            "cim": (f"{sorszam}/{ev}. polgármesteri döntés{jelzo} – {targy}" if vh else f"{sorszam}/{ev}. Kt. határozat – {targy}"),
            "url": fajl_url(token, nev) if token and nev else "",
            "mellekletek": [fajl_url(token, n) for n in mell.get(sorszam, [])] if token else [],
            "temak": temak(targy), "forras": forras, "ures_link": not nev,
        })
    return tetelek


def nev_targy(nev: str) -> str:
    """Ha a címlistában nincs tárgy: a fájlnévből („Egeszsegterv-Cselekvesi-Program” → „Egeszsegterv Cselekvesi Program”)."""
    m = FAJL_RE.match(nev or "")
    return m.group(5).replace("-", " ") if m else ""


def osszefesul(egyedi: list[dict], mappabol: list[dict]) -> list[dict]:
    """A 2026-os egyedi linkes lista kiegészítése a mappából: ahol nincs link, a mappa fájlja kerül be."""
    m = {t["id"]: t for t in mappabol}
    ki = []
    for t in egyedi:
        t = dict(t)
        mt = m.pop(t["id"], None)
        if mt:
            if not t["url"] and mt["url"]:
                t["url"], t["ures_link"] = mt["url"], False
            t["mellekletek"] = t["mellekletek"] or mt["mellekletek"]
            t["datum"] = t["datum"] or mt["datum"]
        ki.append(t)
    ki.extend(m.values())  # ami csak a mappában van
    return sorted(ki, key=lambda t: t["id"])


def run(minden: bool = False) -> dict:
    """minden: a lezárt évfolyamokat is most nézi meg (különben hetente)."""
    osszesito = {"uj": [], "modositott": [], "osszes": 0, "link_nelkul": 0, "evfolyamok": 0, "kihagyva": 0, "eltunt": [],
                 "mappa_nincs": [], "nincs_kozzeteve": [], "nev_dontesre_var": []}
    allapot_ut = ADATOK / "hatarozatok" / "_allapot.json"
    allapot = read_json(allapot_ut, {})
    nev_dontesek = anonim_dontesek()
    ma = datetime.date.today()
    index_html = http_get(INDEX).text
    lista = evfolyamok(index_html)
    if not lista:
        raise RuntimeError(f"Nem találom a határozatok évfolyamait itt: {INDEX} – megváltozott az oldal szerkezete?")
    for slug, ev, vh in lista:
        kulcs = f"{ev}-vh" if vh else str(ev)
        utolso = allapot.get(kulcs, {}).get("ellenorizve")
        friss = utolso and (ma - datetime.date.fromisoformat(utolso)).days < REGI_EVFOLYAM_NAP
        path = ADATOK / "hatarozatok" / f"{kulcs}.json"
        # Ha egy kétes névkitakarásban azóta döntés született, az évfolyamot újra letöltjük: a „marad” döntéshez
        # az eredeti cím kell, a tárolt már eltakart.
        dontesre_var = [t["id"] for t in read_json(path, []) if t.get("nev_dontesre_var")] if path.exists() else []
        uj_dontes = any(i in nev_dontesek for i in dontesre_var)
        if ev < ma.year - 1 and friss and path.exists() and not minden and not uj_dontes:
            osszesito["kihagyva"] += 1
            tetelek = read_json(path, [])
        else:
            url = ALAP + slug
            oldal = index_html if url == INDEX else http_get(url).text
            token, fajlok = evfolyam_mappa(oldal, ev)
            tetelek = mappa_tetelek(ev, vh, cimek(oldal, ev), fajlok, token, url)
            if ev in FORRASOK and not vh:
                tetelek = osszefesul(parse(oldal, url, ev), tetelek)
            regi_lista = read_json(path, [])
            if not tetelek:
                log.warning("Határozatok: üres évfolyam (%s) – a korábbi adat marad.", url)
                tetelek = regi_lista
            elif not token and any(t.get("url") for t in regi_lista):
                # Nincs csendes kihagyás: ha a mappát nem találjuk, a meglévő linkek nem vesznek el, és jelzünk.
                log.warning("Határozatok: nem találom a(z) %s évfolyam mappáját (%s) – a korábbi adat marad.", kulcs, url)
                osszesito["mappa_nincs"].append(kulcs)
                tetelek = regi_lista
            allapot[kulcs] = {"ellenorizve": ma.isoformat(), "mappa": token or "", "fajlok": len(fajlok),
                              "tetelek": len(tetelek)}
            regi = {t["id"]: t for t in read_json(path, [])}
            tetelek = [tetel_anonimizalasa(t, nev_dontesek) for t in tetelek]
            kozzetetel_jelol(tetelek, regi, ma.isoformat())
            for t in tetelek:
                if t["id"] not in regi:
                    osszesito["uj"].append(t["szam"])
                elif regi[t["id"]] != t:
                    osszesito["modositott"].append(t["szam"])
            tetelek, eltunt = eltunteket_megtart(list(regi.values()), tetelek, ma.isoformat())
            osszesito["eltunt"] += eltunt
            tetelek = [tetel_anonimizalasa(t, nev_dontesek) for t in tetelek]  # magánszemély neve: „magánszemély”
            write_json(path, tetelek)
        osszesito["evfolyamok"] += 1
        osszesito["osszes"] += len(tetelek)
        osszesito["link_nelkul"] += sum(1 for t in tetelek if not t["url"])
        osszesito["nincs_kozzeteve"] += nem_kozzetettek(tetelek, ma)
        osszesito["nev_dontesre_var"] += [t["id"] for t in tetelek if t.get("nev_dontesre_var")]
    write_json(allapot_ut, allapot)
    # Mikor néztük meg utoljára a város oldalát: az „üres link” jelzés ehhez a naphoz igaz.
    ellenorzes_rogzit("hatarozatok", {"forras": INDEX, "link_nelkul": osszesito["link_nelkul"],
                                      "osszes": osszesito["osszes"]})
    log.info("Határozatok: %s évfolyam, %s db (link nélkül: %s), új: %s, módosult: %s", osszesito["evfolyamok"],
             osszesito["osszes"], osszesito["link_nelkul"], len(osszesito["uj"]), len(osszesito["modositott"]))
    osszesito["uj"] = osszesito["uj"][:50]  # a napi naplóba ne kerüljön több ezer sorszám az első futáskor
    osszesito["modositott"] = osszesito["modositott"][:50]
    osszesito["eltunt_db"], osszesito["eltunt"] = len(osszesito["eltunt"]), osszesito["eltunt"][:50]
    osszesito["nincs_kozzeteve_db"] = len(osszesito["nincs_kozzeteve"])
    osszesito["nincs_kozzeteve"] = sorted(osszesito["nincs_kozzeteve"],
                                          key=lambda sz: (-int(sz.split("/")[1][:4]), int(sz.split("/")[0])))[:50]
    return osszesito


if __name__ == "__main__":
    setup_logging()
    try:
        print(run(minden="--minden" in sys.argv))
    except Exception as e:  # noqa: BLE001
        log.error("%s", e)
        sys.exit(1)
