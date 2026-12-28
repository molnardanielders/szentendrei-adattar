# SPDX-License-Identifier: EUPL-1.2
"""Szentendre közterületei: utcanevek, csatlakozó utcák és egyirányúság az OpenStreetMapből,
kiegészítve a város saját közterület-jegyzékével (a behajtási rendelet 1. melléklete) és a Nemzeti Választási Iroda
szavazóköri címjegyzékével (a Központi Címregiszterből; a lakott közterületek hiteles neve és írásmódja).

A név írásmódjában az állami forrás (NVI) a mérvadó (Molnár Dániel Ders döntése, 2026-12-13): ha az OpenStreetMap
másképp írja („Vanilia” – „Vanília”), az NVI-alak kerül a „nev” mezőbe, az OSM-alak a „nev_osm”-ba, és az új eltérésekről
a reggeli levél szól. Ha az NVI rövidítve írja a nevet („Apáti Abkarovics B. utca”), és a térképen vagy a
jegyzékben pontosan egy teljes alak illik rá, ugyanaz a közterület: a teljes alak a név, a rövidített a „nev_nvi”-ben.

Kimenet: <adattár>/api/v1/kozteruletek.json – ODbL 1.0 licenccel (© OpenStreetMap-közreműködők),
külön a CC BY 4.0 alatti dokumentumadatoktól. Az MI-kereső ebből tudja, hogy egy utca létezik-e,
és mely utcákhoz csatlakozik (pl. a parkolási rendelet „csatlakozó mellékutcák” szabályához).

Az OpenStreetMapet kímélve: hetente legfeljebb egyszer kérdezzük le (Overpass API), egyetlen kéréssel.
Futtatás kézzel:  python -m pipeline.kozteruletek [--friss]
"""
import datetime
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

import requests

from .common import ADATOK, DB_PATH, SITE_API, UA, ellenorzes_rogzit, log, read_json, setup_logging, write_json

# Több nyilvános Overpass-szerver: ha az egyik telített vagy hibás, a következővel próbálkozunk. Az első kettő EU-s
# és egymástól független üzemeltetésű (német, francia); a másik kettő közös háttérrel fut, egyszerre szokott kiesni.
OVERPASS_URLOK = [u.strip() for u in os.environ.get(
    "OVERPASS_URL", "https://overpass-api.de/api/interpreter,https://overpass.openstreetmap.fr/api/interpreter,"
                    "https://overpass.private.coffee/api/interpreter,https://overpass.kumi.systems/api/interpreter"
).split(",") if u.strip()]
VARAKOZAS = [0, 60, 180]  # mp: fokozatosan növekvő várakozás körönként (a szerverek ezt kérik telítettségnél)
FRISSITES_NAP = 7
OSM_CACHE = ADATOK / "kozteruletek" / "osm.json"
KIMENET = SITE_API / "kozteruletek.json"
JEGYZEK_DOK = "hatalyos-2019-02"
# NVI: a legutóbbi választás szavazókör-keresőjének adata (közterületek kapunként). Új választásnál az azonosítót itt
# vagy a NVI_VALASZTAS környezeti változóban kell átírni; a településkód Pest vármegye (14) / Szentendre (126).
NVI_VALASZTAS = os.environ.get("NVI_VALASZTAS", "ogy2026")
NVI_ALAP = "https://vtr.valasztas.hu"
NVI_MAZ, NVI_TAZ = "14", "126"
NVI_CACHE = ADATOK / "kozteruletek" / "nvi.json"  # Szentendre védett és korlátozott forgalmú övezeteibe történő behajtás rendjéről
# A Váci Tankerületi Központ általános iskolai felvételi körzetei (Szentendre): utcánként felsorolt, hivatalos lista,
# tanévenként új PDF. Új tanévnél a cím változhat: ilyenkor itt vagy a TANKERULET_URL környezeti változóban kell átírni;
# ha a lista tanéve elmúlt, a reggeli levél szól (a nevek attól még érvényesek, csak új utca nem kerül bele).
TANKERULET_URL = os.environ.get("TANKERULET_URL", "https://kk.gov.hu/download/4/a8/53000/VTK_Szentendre.pdf")
TANKERULET_CACHE = ADATOK / "kozteruletek" / "tankerulet.json"
# A KSH helységnévtára (évente, január 1-jei állapot): Szentendre településrészei (Annavölgy, Kőhegy, Sztaravoda…).
# Ezek valódi helyek, de nem közterületek; a névfeloldó ebből ismeri fel őket.
KSH_URL = "https://www.ksh.hu/docs/helysegnevtar/hnt_letoltes_{ev}.xlsx"
KSH_KOD = "15440"   # Szentendre KSH-kódja
KSH_CACHE = ADATOK / "kozteruletek" / "ksh_telepulesreszek.json"
# A város elnevező határozatai (a saját adattárunkból): „a 898 hrsz-ú közterületet »Deim Pál tér«-nek nevezi el”.
ELNEVEZES_KIMENET = SITE_API / "kozterulet-elnevezesek.json"

LEKERDEZES = """[out:json][timeout:180];
area["boundary"="administrative"]["admin_level"="8"]["name"="Szentendre"]->.a;
(
  way(area.a)["highway"]["name"];
  way(area.a)["place"="square"]["name"];
);
out body geom;"""

# Közterület-jellegek (a név utolsó szava), a toldalékos alakok felismeréséhez is.
JELLEGEK = ("utca", "út", "útja", "tér", "tere", "köz", "sor", "sétány", "körút", "part", "korzó", "lépcső", "dűlő",
            "park", "liget", "átjáró", "ösvény", "udvar", "sánc", "hegy", "lejtő", "árok", "rakpart", "telep", "kert")


def kulcs(nev: str) -> str:
    """Összevetéshez: kisbetű, ékezet nélkül, egyszerű szóközökkel, pont és kötőjel nélkül."""
    s = unicodedata.normalize("NFD", nev.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[.\-–]", " ", s)
    return " ".join(s.split())


# A magyar ábécé betűi sorrendben; az egy csoportban lévők elsődlegesen egyenrangúak (a = á), a kettős és hármas
# betűk (cs, dzs, gy, ly, ny, sz, ty, zs) önálló betűk.
ABC = ["a á", "b", "c", "cs", "d", "dz", "dzs", "e é", "f", "g", "gy", "h", "i í", "j", "k", "l", "ly", "m", "n", "ny",
       "o ó", "ö ő", "p", "q", "r", "s", "sz", "t", "ty", "u ú", "ü ű", "v", "w", "x", "y", "z", "zs"]
_BETU = {b: (i, j) for i, csop in enumerate(ABC) for j, b in enumerate(csop.split())}
_HOSSZAK = (3, 2, 1)


def _betuk(nev: str) -> list[str]:
    """A név betűi a magyar ábécé szerint („Kossuth” → k o s s u t h; „Csokonai” → cs o k o n a i)."""
    s, ki, i = nev.lower(), [], 0
    while i < len(s):
        for h in _HOSSZAK:
            if s[i:i + h] in _BETU or h == 1:
                ki.append(s[i:i + h])
                i += h
                break
    return ki


def abc_kulcs(nev: str) -> tuple:
    """Rendezési kulcs a magyar ábécé szerint: előbb a betűk (a = á, de o < ö), szavanként; egyezésnél az ékezet
    nélküli áll elöl. Szóköz és kötőjel szóhatár; szám és egyéb jel a betűk elé kerül."""
    elso, masod = [], []
    for b in _betuk(nev):
        if b in _BETU:
            r, ekezet = _BETU[b]
            elso.append(r + 2)
            masod.append(ekezet)
        elif b in " -–.":
            if elso and elso[-1] != 0:
                elso.append(0)  # szóhatár: „Kada köz” < „Kadarka utca”
        else:
            elso.append(1)
            masod.append(ord(b))
    return tuple(elso), tuple(masod)


def abc_betu(nev: str) -> str:
    """A név kezdőbetűje a magyar ábécé szerinti fejléchez: „Ádám” → „A”, „Ősz” → „Ö”, „Csokonai” → „Cs”."""
    for b in _betuk(nev):
        if b in _BETU:
            alap = ABC[_BETU[b][0]].split()[0]
            return alap[:1].upper() + alap[1:]
        if not b.isspace():
            return "#"
    return "#"


def _cim_eset(szo: str) -> str:
    """„ÁPRILY LAJOS” → „Áprily Lajos”; „ALSÓ-DUNA” → „Alsó-Duna”."""
    return "-".join(r[:1].upper() + r[1:].lower() for r in szo.split("-"))


def jegyzek_feldolgoz(szoveg: str) -> list[str]:
    """A behajtási rendelet táblázatos jegyzéke: „472\\nTAVASZ\\nutca” → „Tavasz utca”."""
    nevek = []
    for m in re.finditer(r"\n\d{1,4}\n([A-ZÁÉÍÓÖŐÚÜŰ][A-ZÁÉÍÓÖŐÚÜŰ .\-]+?)\n([a-záéíóöőúüű]+)(?=\n)", szoveg):
        nev, jelleg = m.group(1).strip(), m.group(2)
        if jelleg in JELLEGEK:
            nevek.append(" ".join(_cim_eset(s) for s in nev.split()) + " " + jelleg)
    return sorted(set(nevek), key=kulcs)


def osm_feldolgoz(adat: dict) -> dict[str, dict]:
    """Overpass-válasz → {kulcs: közterület}. Az azonos nevű vonalakat összevonjuk."""
    utcak: dict[str, dict] = {}
    pont_nevek: dict[int, set[str]] = {}
    for el in adat.get("elements", []):
        if el.get("type") != "way" or not el.get("tags", {}).get("name"):
            continue
        tags = el["tags"]
        nev = " ".join(tags["name"].split())
        k = kulcs(nev)
        u = utcak.setdefault(k, {"nev": nev, "osm_utak": [], "_lat": [], "_lon": [], "_egyir": [], "_tipus": set()})
        u["osm_utak"].append(el["id"])
        u["_tipus"].add(tags.get("highway") or tags.get("place") or "")
        if tags.get("highway") and tags.get("highway") not in ("footway", "steps", "path", "pedestrian", "cycleway"):
            u["_egyir"].append(tags.get("oneway") in ("yes", "1", "-1"))
        for g in el.get("geometry", []):
            u["_lat"].append(g["lat"])
            u["_lon"].append(g["lon"])
        for n in el.get("nodes", []):
            pont_nevek.setdefault(n, set()).add(k)
    szomszedok: dict[str, set[str]] = {k: set() for k in utcak}
    for n_nevek in pont_nevek.values():  # közös csomópont = a két utca csatlakozik
        if len(n_nevek) > 1:
            for k in n_nevek:
                szomszedok[k] |= n_nevek - {k}
    for k, u in utcak.items():
        u["csatlakozik"] = sorted((utcak[s]["nev"] for s in szomszedok[k]), key=kulcs)
        u["kozeppont"] = ([round(sum(u["_lat"]) / len(u["_lat"]), 6), round(sum(u["_lon"]) / len(u["_lon"]), 6)]
                          if u["_lat"] else None)
        e = u["_egyir"]
        u["egyiranyu_osm"] = ("igen" if e and all(e) else "részben" if any(e) else "nem") if e else None
        u["osm_tipus"] = sorted(t for t in u["_tipus"] if t)
        u["osm_utak"].sort()
        for x in ("_lat", "_lon", "_egyir", "_tipus"):
            del u[x]
    return utcak


def nvi_nevek(adat: dict | None) -> list[str]:
    """A szavazókör-kereső adatából a közterületnevek jelleggel („Ábrányi Emil utca”). Hiányzó jelleg („undefined”)
    esetén csak a név („Kőhegy”)."""
    nevek = []
    for k in ((adat or {}).get("data") or {}).get("kozteruletek", []):
        nev, jelleg = (k.get("kt_nev") or "").strip(), (k.get("kt_jelleg") or "").strip()
        if not nev:
            continue
        nevek.append(nev if jelleg in ("", "undefined", "null") else f"{nev} {jelleg}")
    return list(dict.fromkeys(nevek))


def nvi_letolt() -> dict:
    """Két kérés, szünettel: a választás aktuális adatverziója, majd Szentendre szavazókör-keresője."""
    fej = {"User-Agent": UA}
    cfg = requests.get(f"{NVI_ALAP}/{NVI_VALASZTAS}/data/config.json", headers=fej, timeout=60)
    cfg.raise_for_status()
    ver = cfg.json()["ver"]
    time.sleep(2)
    url = f"{NVI_ALAP}/{NVI_VALASZTAS}/data/{ver}/ver/{NVI_MAZ}/SzavkorKereso-{NVI_MAZ}-{NVI_TAZ}.json"
    r = requests.get(url, headers=fej, timeout=120)
    r.raise_for_status()
    adat = r.json()
    if not nvi_nevek(adat):
        raise RuntimeError("az NVI-válaszban nincs közterület – megváltozott a szerkezet?")
    adat["_url"] = url
    return adat


def rovidites_parja(nev: str, kulcsok) -> str | None:
    """Ha a név rövidített szót tartalmaz („Apáti Abkarovics B. utca”), és pontosan egy kulcs illik rá, amelyben a
    rövidítés helyén azzal kezdődő teljes szó áll, a többi szó pedig azonos („apati abkarovics bela utca”), azt adja
    vissza. Csak a ponttal jelölt, legfeljebb 3 betűs rövidítést oldjuk fel; a rövid és hosszú alakot („Stromfeld
    utca” ↔ Stromfeld Aurél utca) nem, mert az két külön közterület is lehet."""
    szavak = nev.split()
    rovid = {i for i, w in enumerate(szavak) if w.endswith(".") and 1 <= len(w.rstrip(".")) <= 3
             and not (i == len(szavak) - 1 and re.fullmatch(r"[IVXLC]+", w.rstrip(".")))}
    # a név végén álló római szám („Quad track I.”) nem rövidítés; a közbülső monogram („Szőke L. utca”) igen
    if not rovid:
        return None
    ks = kulcs(nev).split()
    if len(ks) != len(szavak):
        return None
    jo = [k for k in kulcsok if len(k.split()) == len(ks) and k != kulcs(nev)
          and all(a == b or (i in rovid and b.startswith(a) and len(b) > len(a))
                  for i, (a, b) in enumerate(zip(ks, k.split())))]
    return jo[0] if len(jo) == 1 else None


def egyesit(osm: dict[str, dict], jegyzek: list[str], nvi: list[str] | None = None,
            tankerulet: list[str] | None = None, ismeretlen: list | None = None,
            elnevezes: list[dict] | None = None, dontesek: dict | None = None) -> list[dict]:
    """A források egyesítése egy közterületlistává. A tankerületi lista csak megerősít (tankerulet mező): új tételt
    nem hoz létre, mert iskolai körzetlista, nem címnyilvántartás; amit nem tudunk egy meglévő tételhez kötni, az az
    „ismeretlen” listába kerül (a reggeli levélbe), nem a közterületek közé."""
    hivatalos = {kulcs(n): n for n in jegyzek}
    allami = {kulcs(n): n for n in (nvi or [])}
    # Az NVI néha rövidítve írja a nevet („Apáti Abkarovics B. utca”); ha a térképen vagy a jegyzékben pontosan egy
    # teljes alak illik rá, ugyanaz a közterület: a teljes alakot mutatjuk, a rövidítettet a „nev_nvi” mezőben (2026-12-28).
    nvi_rovid = {}
    for k, n in list(allami.items()):
        if k in osm or k in hivatalos:
            continue
        par = rovidites_parja(n, set(osm) | set(hivatalos))
        if par and par not in allami:
            nvi_rovid[par] = allami.pop(k)
    osszes = set(osm) | set(hivatalos) | set(allami) | set(nvi_rovid)
    elnev: dict[str, dict] = {}
    for t in elnevezes or []:   # időrendben: a későbbi felülírja a korábbit
        k = kulcs(t["nev"])
        elnev[rovidites_parja(t["nev"], osszes) or k if k not in osszes else k] = t
    elnev_nev = {k: t["nev"] for k, t in elnev.items() if k not in osszes}
    osszes |= set(elnev)
    dont = {k.lower(): v for k, v in (dontesek or {}).items() if not k.startswith("_")}
    emberi_nev: dict[str, str] = {}
    tk = set()
    for n in tankerulet or []:
        d = dont.get(n.lower()) or {}
        if d.get("valodi") and kulcs(n) not in osszes:
            emberi_nev[kulcs(n)] = n
            tk.add(kulcs(n))
            continue
        cel = d.get("helyes") or n
        k = kulcs(cel)
        k = k if k in osszes else rovidites_parja(cel, osszes)
        if k:
            tk.add(k)
        elif ismeretlen is not None:
            ismeretlen.append(n)
    osszes |= set(emberi_nev)
    tetelek = []
    for k in sorted(osszes):
        o = osm.get(k)
        nev = allami.get(k) or (o or {}).get("nev") or hivatalos.get(k) or elnev_nev.get(k) or emberi_nev[k]
        tetel = {
            "nev": nev,
            "osm": bool(o),
            "varosi_jegyzek": k in hivatalos,
            "nvi": k in allami or k in nvi_rovid,
            "tankerulet": k in tk,
            "elnevezes": ({x: elnev[k][x] for x in ("hatarozat", "datum", "hrsz")} if k in elnev else None),
            "emberi_dontes": k in emberi_nev,
            "csatlakozik": (o or {}).get("csatlakozik", []),
            "egyiranyu_osm": (o or {}).get("egyiranyu_osm"),
            "kozeppont": (o or {}).get("kozeppont"),
            "osm_utak": (o or {}).get("osm_utak", []),
        }
        if o and o.get("nev") != nev:
            tetel["nev_osm"] = o["nev"]   # írásmód-eltérés: az állami alak a mérvadó
        if k in nvi_rovid:
            tetel["nev_nvi"] = nvi_rovid[k]   # az NVI rövidített alakja
        tetelek.append(tetel)
    return tetelek


def nvi_adat(friss: bool = False) -> tuple[dict | None, str | None]:
    """Az NVI-adat hetente frissítve (mint az OSM); hiba esetén a korábbi. (adat, hiba)."""
    regi = read_json(NVI_CACHE)
    kora = (time.time() - NVI_CACHE.stat().st_mtime) / 86400 if NVI_CACHE.exists() else None
    if not friss and regi is not None and kora is not None and kora < FRISSITES_NAP:
        return regi, None
    try:
        adat = nvi_letolt()
        NVI_CACHE.parent.mkdir(parents=True, exist_ok=True)
        NVI_CACHE.write_text(json.dumps(adat, ensure_ascii=False), encoding="utf-8")
        return adat, None
    except Exception as e:  # noqa: BLE001 – egy forrás hibája ne állítsa meg a napi futást
        log.warning("NVI: a letöltés nem sikerült (%s); a korábbi adattal dolgozunk.", e)
        return regi, str(e)


_TK_ZAJ = re.compile(r"TANKERÜLETI KÖZPONT|Székhely|Telefon|E-mail|Köznevelési intézmény|Felvételi körzet|"
                     r"FELVÉTELI KÖRZETE|TANÉVBEN|^SZENTENDRE$|^\d{4} |Iskola|Gimnázium|Tanoda|tanítási|Általános$|"
                     r"közigazgatási területe|^_+$|^\d+$")
_TK_ROVID = {"u.": "utca", "u": "utca", "krt.": "körút", "ltp.": "lakótelep", "stny.": "sétány"}


def tankerulet_feldolgoz(szoveg: str) -> tuple[str | None, list[str]]:
    """A felvételi körzetek PDF-jének szövege (pdftotext -layout) → (tanév, közterületnevek). Az utcák három hasábban
    állnak; egy hasábon belül a sortörés folytatása („Apáti Abkarovics Béla” / „u.”, „… közötti” / „szakasza”) az
    előző tételhez tartozik. A házszám-tartomány („Ady Endre út 91-től”) és a szakasz-leírás („János u.: Deli Antal
    u. és … közötti szakasza”) nem része a névnek; a rövidítést („u.”) kiírjuk."""
    m = re.search(r"A (\d{4}/\d{4})\. TANÉVBEN", szoveg)
    tetelek: list[str] = []
    for oldal in szoveg.split("\f"):
        hasabok: dict[int, list[str]] = {}
        for sor in oldal.splitlines():
            for c in re.finditer(r"\S+(?: \S+)*", sor):
                cella = c.group(0).strip()
                if _TK_ZAJ.search(cella):
                    continue
                hasab = min((k for k in hasabok if abs(k - c.start()) <= 6), default=c.start(),
                            key=lambda k: abs(k - c.start()))
                lista = hasabok.setdefault(hasab, [])
                if lista and ((cella[:1].islower() and not re.match(r"dr\.?\s?", cella)) or cella in _TK_ROVID):
                    lista[-1] += " " + cella   # folytatás: „u.”, „és … közötti”, „szakasza”
                else:
                    lista.append(cella)
        for hasab in sorted(hasabok):
            tetelek += hasabok[hasab]
    nevek = []
    for t in tetelek:
        t = t.split(":")[0].rstrip(",; ")                               # „János u.: … szakasza” → „János u.”
        t = re.sub(r"\s+\d+\S*(\s*[-–]\s*\S*)?$", "", t).strip()       # házszám-tartomány
        szavak = t.split()
        if len(szavak) < 2:
            continue
        if szavak[-1] in _TK_ROVID:
            szavak[-1] = _TK_ROVID[szavak[-1]]
        nevek.append(" ".join(szavak))
    return (m.group(1) if m else None), list(dict.fromkeys(nevek))


def tankerulet_adat(friss: bool = False) -> tuple[dict | None, str | None]:
    """A tankerületi lista hetente ellenőrizve (mint az OSM); hiba esetén a korábbi. (adat, hiba). Az adat:
    {url, tanev, letoltve, nevek}."""
    regi = read_json(TANKERULET_CACHE)
    kora = (time.time() - TANKERULET_CACHE.stat().st_mtime) / 86400 if TANKERULET_CACHE.exists() else None
    if not friss and regi is not None and kora is not None and kora < FRISSITES_NAP:
        return regi, None
    try:
        r = requests.get(TANKERULET_URL, headers={"User-Agent": UA}, timeout=60)
        r.raise_for_status()
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(r.content)
            f.flush()
            szoveg = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True,
                                    check=True, timeout=60).stdout
        tanev, nevek = tankerulet_feldolgoz(szoveg)
        if len(nevek) < 100:
            raise RuntimeError(f"csak {len(nevek)} közterületnév olvasható ki – megváltozott a PDF szerkezete?")
        adat = {"url": TANKERULET_URL, "tanev": tanev, "letoltve": datetime.date.today().isoformat(), "nevek": nevek}
        write_json(TANKERULET_CACHE, adat)
        return adat, None
    except Exception as e:  # noqa: BLE001 – egy forrás hibája ne állítsa meg a napi futást
        log.warning("Tankerületi körzetlista: a letöltés nem sikerült (%s); a korábbi adattal dolgozunk.", e)
        return regi, str(e)


def xlsx_lap(tartalom: bytes, lapnev_eleje: str) -> list[list[str]]:
    """Egy xlsx-munkalap sorai szövegként, külső csomag nélkül (a munkafüzet XML-jéből)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    with zipfile.ZipFile(__import__("io").BytesIO(tartalom)) as z:
        kozos = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                kozos.append("".join(t.text or "" for t in si.iter(f"{{{ns['m']}}}t")))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        lap = next((s for s in wb.find("m:sheets", ns) if (s.get("name") or "").startswith(lapnev_eleje)), None)
        if lap is None:
            raise RuntimeError(f"nincs „{lapnev_eleje}…” munkalap")
        cel = rels[lap.get(f"{{{ns['r']}}}id")].lstrip("/")
        xml = ET.fromstring(z.read(cel if cel.startswith("xl/") else "xl/" + cel))
    sorok = []
    for row in xml.iter(f"{{{ns['m']}}}row"):
        sor: dict[int, str] = {}
        for c in row.findall("m:c", ns):
            ref = re.match(r"[A-Z]+", c.get("r") or "A").group(0)
            oszlop = 0
            for b in ref:
                oszlop = oszlop * 26 + ord(b) - 64
            v = c.find("m:v", ns)
            szoveg = c.find("m:is/m:t", ns)
            ertek = (kozos[int(v.text)] if c.get("t") == "s" and v is not None else
                     szoveg.text if szoveg is not None else v.text if v is not None else "")
            sor[oszlop - 1] = (ertek or "").strip()
        sorok.append([sor.get(i, "") for i in range(max(sor) + 1)] if sor else [])
    return sorok


KSH_JELLEG = {"Lh.": "lakóhely", "Kt.": "lakatlan külterület", "Üd.": "üdülőterület", "Ki.": "intézmény",
              "Mgl.": "mezőgazdasági lakóhely"}


def ksh_feldolgoz(tartalom: bytes, kod: str = KSH_KOD) -> list[dict]:
    """A helységnévtár „Településrészek” lapjából a település részei (a központi belterület nélkül)."""
    ki = []
    for sor in xlsx_lap(tartalom, "Településrészek"):
        if len(sor) > 8 and sor[0] == kod and sor[3] not in ("", "Központi belterület", "Külterület"):
            ki.append({"nev": sor[3], "kulterulet": KSH_JELLEG.get(sor[6], sor[6]) or None,
                       "nepesseg": int(float(sor[8])) if re.fullmatch(r"\d+(\.0)?", sor[8] or "") else None})
    return ki


def ksh_adat(friss: bool = False) -> tuple[dict | None, str | None]:
    """A KSH-településrészek hetente ellenőrizve: az idei helységnévtár, ha már megjelent, különben a tavalyi."""
    regi = read_json(KSH_CACHE)
    kora = (time.time() - KSH_CACHE.stat().st_mtime) / 86400 if KSH_CACHE.exists() else None
    if not friss and regi is not None and kora is not None and kora < FRISSITES_NAP:
        return regi, None
    hiba = None
    for ev in (datetime.date.today().year, datetime.date.today().year - 1):
        url = KSH_URL.format(ev=ev)
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=60)
            if r.status_code == 404:
                continue
            r.raise_for_status()
            reszek = ksh_feldolgoz(r.content)
            if not reszek:
                raise RuntimeError("Szentendre településrészei nem találhatók – megváltozott a táblázat?")
            adat = {"url": url, "allapot": f"{ev}-01-01", "telepulesreszek": reszek}
            write_json(KSH_CACHE, adat)
            return adat, None
        except Exception as e:  # noqa: BLE001 – egy forrás hibája ne állítsa meg a napi futást
            hiba = str(e)
            break
        finally:
            time.sleep(1)
    log.warning("KSH helységnévtár: a letöltés nem sikerült (%s); a korábbi adattal dolgozunk.", hiba or "nincs fájl")
    return regi, hiba or "a helységnévtár fájlja nem található"


_EL_JELL = set(JELLEGEK) | {"dűlő", "tanya", "villasor", "fasor", "lakótelep", "sor"}
_EL_JELL_RE = "|".join(sorted(_EL_JELL, key=len, reverse=True))
_NAGY = "A-ZÁÉÍÓÖŐÚÜŰ"
_ELNEVEZ = re.compile(r"nevezi\s*el")
_IDEZETT = re.compile(r"„\s*([^”„]+?)\s*”\s*[–-]?\s*-?\s*(?:nak|nek)?\s*$")
_IDEZETLEN = re.compile(rf"((?:[{_NAGY}][\w.\-]*\s+(?:[a-záéíóöőúüű]+\s+)?){{0,5}}?[{_NAGY}]?[\w.\-]*?)\s*[-–]?\s*"
                        r"([a-záéíóöőúüű]+(?:-?(?:nak|nek)))\s*$")
_ATNEVEZ = re.compile(r"(\d{1,5}(?:/\d{1,4})?) hrsz-ú közterület elnevezését ([^„]+?)(?:ról|ről) „\s*([^”]+?)\s*”"
                      r"\s*-?\s*(?:ra|re) módosítja")


def _toldalek_nelkul(szo: str) -> str:
    """A szóvégi á/é visszaállítása: „utcá” (az „utcának”, „utcáról” tövéből) → „utca”."""
    return szo[:-1] + {"á": "a", "é": "e"}.get(szo[-1:], szo[-1:])


def _jelleg_alap(szo: str) -> str | None:
    """„utcának” → „utca”, „köznek” → „köz”, „útnak” → „út”, „partnak” → „part”."""
    s = re.sub(r"-?(?:nak|nek)$", "", szo)
    return next((j for j in sorted(_EL_JELL, key=len, reverse=True) if j in (s, _toldalek_nelkul(s))), None)


def elnevezes_kinyer(szoveg: str) -> list[dict]:
    """Egy határozat szövegéből a közterület-elnevezések: [{nev, hrsz, (regi_nev)}]. Két mondatforma:
    „a 898 hrsz-ú közterületet »Deim Pál tér«-nek nevezi el” (régebben idézőjel nélkül: „Pálma utcának nevezi el”),
    és „a 7791 hrsz-ú közterület elnevezését Szivárvány utcáról »Bodza utca«-ra módosítja”. Ami nem közterület
    (csónakház, sporttelep), az kimarad: a név utolsó szava közterület-jelleg kell legyen, és hrsz vagy közterület,
    út szerepeljen a mondatban."""
    s = re.sub(r"\s+", " ", szoveg)
    s = re.sub(r"\s*[–-]\s*(nak|nek)\b", r"\1", s)   # „Modok Mária tér – nek” → „térnek”
    ki = []
    for m in _ELNEVEZ.finditer(s):
        elotte = s[max(0, m.start() - 500):m.start()]
        # a döntés tagmondata: az utolsó „úgy dönt”, „testülete:” vagy pontszám után
        vag = max([x.end() for x in re.finditer(r"úgy dönt(?:, hogy|:)?|testülete:?|(?<![\d/])\d\.\s", elotte)] or [0])
        tag = elotte[vag:]
        q = _IDEZETT.search(tag)
        if q:
            nev, elo = q.group(1).strip(), tag[:q.start()]
        else:
            u = _IDEZETLEN.search(tag)
            if not u:
                continue
            alap = _jelleg_alap(u.group(2).lstrip("-"))
            elotag = u.group(1).strip().rstrip("-– ")
            m2 = re.match(rf"(.*?)[-\s]?({_EL_JELL_RE})$", elotag)
            if alap is None and m2:
                alap, elotag = m2.group(2), m2.group(1)
            if alap is None or not elotag or not elotag[:1].isupper():
                continue
            nev, elo = f"{elotag.rstrip('- ')} {alap}", tag[:u.start()]
        nev = re.sub(r"\s*-\s*", "-", nev).strip()
        if not nev.split() or nev.split()[-1] not in _EL_JELL:
            continue
        if "hrsz" not in elo and not re.search(r"közterület|utat|utakat|közutat|közutakat|magánutat|szakasz", elo):
            continue
        hrsz = re.findall(r"(?<![\d./])(\d{1,5}(?:/\d{1,4})?)(?![\d./-])", elo[:elo.rfind("hrsz")] if "hrsz" in elo else "")
        ki.append({"nev": nev, "hrsz": list(dict.fromkeys(hrsz))})
    for m in _ATNEVEZ.finditer(s):
        ki.append({"nev": m.group(3), "hrsz": [m.group(1)], "regi_nev": _toldalek_nelkul(m.group(2).strip())})
    return ki


def elnevezesek() -> list[dict]:
    """A város határozataiból (az adattár adatbázisából) minden közterület-elnevezés, időrendben."""
    if not DB_PATH.exists():
        return []
    ki = []
    with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as con:
        sorok = con.execute("SELECT id, datum, cim, szoveg FROM dokumentum WHERE id LIKE 'hatarozat-%' AND "
                            "(szoveg LIKE '%nevezi%el%' OR szoveg LIKE '%elnevezését%')").fetchall()
    for id_, datum, cim, szoveg in sorok:
        for t in elnevezes_kinyer(szoveg or ""):
            ki.append({**t, "hatarozat": id_, "datum": datum or "", "cim": cim or "", "url": f"/dokumentum/{id_}"})
    return sorted(ki, key=lambda t: (t["datum"], t["hatarozat"]))


def tanev_elmult(tanev: str | None, ma: datetime.date | None = None) -> bool:
    """A „2025/2026” tanév augusztus 31-én véget ér."""
    if not tanev:
        return True
    ma = ma or datetime.date.today()
    return ma > datetime.date(int(tanev[-4:]), 8, 31)


def overpass_hiba(status: int, szoveg: str) -> str:
    """Az Overpass hibaválaszából a lényeg: a HTML-hibaoldal „Error: …” sora, vagy a szöveg eleje."""
    tiszta = re.sub(r"<[^>]+>", " ", szoveg or "")
    hibasor = next((" ".join(s.split()) for s in tiszta.splitlines() if re.search(r"\berror\b", s, re.I)), "")
    return f"HTTP {status}: {hibasor or ' '.join(tiszta.split())[:200]}"


def osm_letolt(lekerdezes: str = LEKERDEZES, mit: str = "a közterületek") -> dict:
    """Egyetlen lekérdezés; telítettség vagy hibás szerver esetén másik szerver, majd várakozás és újra."""
    hibak = []
    for kor, varj in enumerate(VARAKOZAS, 1):
        if varj:
            log.info("Overpass: %s mp várakozás az újrapróbálás előtt…", varj)
            time.sleep(varj)
        for url in OVERPASS_URLOK:
            log.info("Az OpenStreetMapből %s letöltése (%s, %s. kör)…", mit, url, kor)
            try:
                r = requests.post(url, data={"data": lekerdezes}, headers={"User-Agent": UA}, timeout=300)
                if r.status_code != 200 or "json" not in r.headers.get("Content-Type", ""):
                    raise RuntimeError(overpass_hiba(r.status_code, r.text))
                adat = r.json()
                if not adat.get("elements"):
                    raise RuntimeError("üres válasz – a lekérdezés vagy a terület neve hibás lehet")
                return adat
            except Exception as e:  # noqa: BLE001
                hibak.append(f"{url}: {e}")
                log.warning("Overpass: %s", hibak[-1])
    raise RuntimeError("Egyik Overpass-szerver sem válaszolt használhatóan. " + " | ".join(hibak[-3:]))


JEGYZEK_MENTES = ADATOK / "kozteruletek" / "varosi_jegyzek.json"


def varosi_jegyzek() -> list[str]:
    """A behajtási rendelet (2/2019.) közterület-jegyzéke. A rendeletet 2027. január 1-jétől a 31/2026. hatályon kívül
    helyezi, és a város hatályos-listájáról idővel kikerül: ezért az utolsó kiolvasott jegyzéket megőrizzük, és ha a
    forrás már nincs meg, abból dolgozunk (a közterületek nevei a rendelet hatályvesztésével nem változnak)."""
    jegyzek = []
    if DB_PATH.exists():
        with sqlite3.connect(DB_PATH) as con:
            sor = con.execute("SELECT szoveg FROM dokumentum WHERE id = ?", (JEGYZEK_DOK,)).fetchone()
        jegyzek = jegyzek_feldolgoz(sor[0]) if sor and sor[0] else []
    if jegyzek:
        write_json(JEGYZEK_MENTES, jegyzek)
        return jegyzek
    mentett = read_json(JEGYZEK_MENTES, [])
    if mentett:
        log.warning("Közterületek: a 2/2019. rendelet jegyzéke már nincs az adatbázisban; a megőrzött változattal dolgozunk.")
    return mentett


def run(friss: bool = False) -> dict:
    regi = read_json(OSM_CACHE)
    kora = (time.time() - OSM_CACHE.stat().st_mtime) / 86400 if OSM_CACHE.exists() else None
    letoltve = None
    if friss or regi is None or kora is None or kora >= FRISSITES_NAP:
        try:
            regi = osm_letolt()
            OSM_CACHE.parent.mkdir(parents=True, exist_ok=True)
            OSM_CACHE.write_text(json.dumps(regi, ensure_ascii=False), encoding="utf-8")
            letoltve = datetime.date.today().isoformat()
        except Exception as e:  # noqa: BLE001 – a térképadat hibája ne állítsa meg a napi futást
            log.warning("OpenStreetMap: a letöltés nem sikerült (%s); a korábbi adattal dolgozunk.", e)
            if regi is None:
                return {"hiba": str(e)}
    osm = osm_feldolgoz(regi)
    jegyzek = varosi_jegyzek()
    nvi, nvi_hiba = nvi_adat(friss)
    tk, tk_hiba = tankerulet_adat(friss)
    ksh, ksh_hiba = ksh_adat(friss)
    tk_ismeretlen: list[str] = []
    elnev = elnevezesek()
    from .nevfeloldas import DONTESEK, emberi_dontesek, osszevon
    dontesek = osszevon(read_json(DONTESEK, {}) or {}, emberi_dontesek())
    tetelek = egyesit(osm, jegyzek, nvi_nevek(nvi), (tk or {}).get("nevek"), tk_ismeretlen, elnev, dontesek)
    regi_elnev = {(t["hatarozat"], t["nev"]) for t in (read_json(ELNEVEZES_KIMENET, {}) or {}).get("elnevezesek", [])}
    write_json(ELNEVEZES_KIMENET, {
        "leiras": "Szentendre közterület-elnevezései és -átnevezései a város határozataiból, gépi kinyeréssel "
                  "(pipeline/kozteruletek.py): az új név, a helyrajzi szám(ok), a határozat és a dátuma. Az irányadó "
                  "mindig a határozat szövege.",
        "licenc": "CC-BY-4.0",
        "darab": len(elnev),
        "elnevezesek": elnev})
    elozo = read_json(KIMENET, {})
    ki = {
        "leiras": "Szentendre közterületei: név, csatlakozó utcák, egyirányúság (OpenStreetMap), és hogy szerepel-e "
                  "a város behajtási rendeletének közterület-jegyzékében, illetve a Nemzeti Választási Iroda "
                  "szavazóköri címjegyzékében (nvi). A név írásmódja az NVI szerinti, ha ott szerepel; az eltérő "
                  "OpenStreetMap-alak a nev_osm mezőben; ha az NVI rövidítve írja („B.”), a teljes alak a név, a rövidített a "
                  "nev_nvi mezőben. A tankerulet mező: szerepel-e a Váci Tankerületi Központ általános iskolai "
                  "felvételi körzeteinek utcalistájában (megerősítés; új tételt ez a lista nem hoz létre, a hozzá nem "
                  "köthető nevek a tankerulet_ismeretlen listában vannak). Az elnevezes mező: a város elnevező "
                  "határozata (azonosító, dátum, helyrajzi szám), ha van; az ilyen közterület akkor is a listában "
                  "van, ha más forrásban még nem szerepel. Az emberi_dontes mező: létező közterület, amelyet ember "
                  "igazolt, de a gépi források egyikében sem szerepel (pipeline/forrasok/kozterulet-nevek.json).",
        "licenc": "ODbL-1.0",
        "forras": "© OpenStreetMap-közreműködők (https://www.openstreetmap.org/copyright); "
                  "Szentendre 2/2019. (I.22.) önkormányzati rendelet 1. melléklete; "
                  f"Nemzeti Választási Iroda, szavazóköri címjegyzék ({NVI_VALASZTAS}): {(nvi or {}).get('_url', NVI_ALAP)}; "
                  f"Váci Tankerületi Központ, az általános iskola felvételi körzete ({(tk or {}).get('tanev') or '?'}. tanév): "
                  f"{(tk or {}).get('url', TANKERULET_URL)}",
        "tankerulet_tanev": (tk or {}).get("tanev"),
        "elnevezesek": "/api/v1/kozterulet-elnevezesek.json",
        "telepulesreszek": (ksh or {}).get("telepulesreszek", []),
        "telepulesreszek_forras": (f"KSH, Magyarország helységnévtára ({(ksh or {}).get('allapot')}): {ksh.get('url')}"
                                   if ksh else None),
        "tankerulet_ismeretlen": sorted(set(tk_ismeretlen), key=kulcs),
        "nvi_allapot": ((nvi or {}).get("PvOnHeader") or {}).get("generated"),
        "osm_letoltve": letoltve or elozo.get("osm_letoltve"),
        "darab": len(tetelek),
        "kozteruletek": tetelek,
    }
    valtozott = write_json(KIMENET, ki)
    eltero = {t["nev"]: t["nev_osm"] for t in tetelek if t.get("nev_osm")}
    regi_eltero = {t["nev"] for t in elozo.get("kozteruletek", []) if t.get("nev_osm")}
    uj_eltero = [f"{n} (OSM: {o})" for n, o in eltero.items() if n not in regi_eltero]
    gondok = {}
    if nvi_hiba:
        gondok["kozteruletek:nvi"] = (f"A Nemzeti Választási Iroda címjegyzéke nem tölthető le ({nvi_hiba}); a korábbi "
                                      f"adattal dolgozunk. Új választásnál az NVI_VALASZTAS azonosítót át kell írni.")
    uj_elnev = [t for t in elnev if (t["hatarozat"], t["nev"]) not in regi_elnev]
    if uj_elnev and regi_elnev:
        gondok["kozteruletek:elnevezes"] = ("Új közterület-elnevezés a város határozataiban: " + "; ".join(
            f"{t['nev']} ({t['hatarozat']})" for t in uj_elnev[:10]) + ". A közterületlistába bekerült.")
    if ksh_hiba:
        gondok["kozteruletek:ksh"] = (f"A KSH helységnévtára nem tölthető le ({ksh_hiba}); a településrészeket a korábbi "
                                      f"adatból vesszük.")
    if tk_hiba:
        gondok["kozteruletek:tankerulet"] = (f"A tankerületi felvételi körzetek listája nem tölthető le ({tk_hiba}); a "
                                             f"korábbi adattal dolgozunk. Ha új tanévre új címen jelent meg, a "
                                             f"TANKERULET_URL-t kell átírni.")
    elif tk and tk.get("letoltve") == datetime.date.today().isoformat():
        if tanev_elmult(tk.get("tanev")):
            gondok["kozteruletek:tankerulet_tanev"] = (
                f"A tankerületi felvételi körzetek listája a {tk.get('tanev') or '?'}. tanévre szól, és ezen a címen nincs "
                f"újabb ({TANKERULET_URL}). A nevek attól még érvényesek; ha megjelent az új tanév listája, a "
                f"TANKERULET_URL-t kell átírni.")
        uj_ism = sorted(set(tk_ismeretlen) - set(elozo.get("tankerulet_ismeretlen") or []), key=kulcs)
        if uj_ism:
            gondok["kozteruletek:tankerulet_nevek"] = (
                f"{len(uj_ism)} közterületnév a tankerületi körzetlistában nem köthető a közterületlistánk egyetlen "
                f"tételéhez sem (új utca, elírás vagy rövidítés): {', '.join(uj_ism[:12])}.")
    if uj_eltero and elozo.get("kozteruletek"):
        gondok["kozteruletek:irasmod"] = (f"{len(uj_eltero)} közterület neve másképp szerepel az OpenStreetMapben, mint az "
                                          f"NVI (állami) címjegyzékében; az NVI-alakot mutatjuk: {', '.join(uj_eltero[:10])}.")
    eredmeny = {"osszes": len(tetelek), "osm": len(osm), "varosi_jegyzek": len(jegyzek), "nvi": len(nvi_nevek(nvi)),
                "tankerulet": sum(1 for t in tetelek if t["tankerulet"]), "tankerulet_ismeretlen": len(set(tk_ismeretlen)),
                "elnevezes": len(elnev), "csak_hatarozatban": sum(1 for t in tetelek if t["elnevezes"] and not
                                                                   (t["osm"] or t["nvi"] or t["varosi_jegyzek"])),
                "csak_jegyzekben": sum(1 for t in tetelek if not t["osm"]), "irasmod_elteres": len(eltero),
                "letoltve": bool(letoltve), "valtozott": valtozott}
    if gondok:
        eredmeny["gondok"] = gondok
    log.info("Közterületek: %s", eredmeny)
    ellenorzes_rogzit("kozteruletek", {"forras": "OpenStreetMap; 2/2019. (I.22.) rendelet 1. melléklete; NVI címjegyzék; "
                                                 "tankerületi felvételi körzetek; elnevező határozatok",
                                       "osm_letoltve": ki["osm_letoltve"], "osszes": len(tetelek)})
    return eredmeny


if __name__ == "__main__":
    setup_logging()
    print(run(friss="--friss" in sys.argv))
