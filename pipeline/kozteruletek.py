# SPDX-License-Identifier: EUPL-1.2
"""Szentendre közterületei: utcanevek, csatlakozó utcák és egyirányúság az OpenStreetMapből,
kiegészítve a város saját közterület-jegyzékével (a behajtási rendelet 1. melléklete).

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
import sys
import time
import unicodedata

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
JEGYZEK_DOK = "hatalyos-2019-02"  # Szentendre védett és korlátozott forgalmú övezeteibe történő behajtás rendjéről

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


def egyesit(osm: dict[str, dict], jegyzek: list[str]) -> list[dict]:
    hivatalos = {kulcs(n): n for n in jegyzek}
    tetelek = []
    for k in sorted(set(osm) | set(hivatalos)):
        o = osm.get(k)
        tetelek.append({
            "nev": (o or {}).get("nev") or hivatalos[k],
            "osm": bool(o),
            "varosi_jegyzek": k in hivatalos,
            "csatlakozik": (o or {}).get("csatlakozik", []),
            "egyiranyu_osm": (o or {}).get("egyiranyu_osm"),
            "kozeppont": (o or {}).get("kozeppont"),
            "osm_utak": (o or {}).get("osm_utak", []),
        })
    return tetelek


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
    tetelek = egyesit(osm, jegyzek)
    elozo = read_json(KIMENET, {})
    ki = {
        "leiras": "Szentendre közterületei: név, csatlakozó utcák, egyirányúság (OpenStreetMap), "
                  "és hogy szerepel-e a város behajtási rendeletének közterület-jegyzékében.",
        "licenc": "ODbL-1.0",
        "forras": "© OpenStreetMap-közreműködők (https://www.openstreetmap.org/copyright); "
                  "Szentendre 2/2019. (I.22.) önkormányzati rendelet 1. melléklete",
        "osm_letoltve": letoltve or elozo.get("osm_letoltve"),
        "darab": len(tetelek),
        "kozteruletek": tetelek,
    }
    valtozott = write_json(KIMENET, ki)
    eredmeny = {"osszes": len(tetelek), "osm": len(osm), "varosi_jegyzek": len(jegyzek),
                "csak_jegyzekben": sum(1 for t in tetelek if not t["osm"]), "letoltve": bool(letoltve), "valtozott": valtozott}
    log.info("Közterületek: %s", eredmeny)
    ellenorzes_rogzit("kozteruletek", {"forras": "OpenStreetMap; 2/2019. (I.22.) rendelet 1. melléklete",
                                       "osm_letoltve": ki["osm_letoltve"], "osszes": len(tetelek)})
    return eredmeny


if __name__ == "__main__":
    setup_logging()
    print(run(friss="--friss" in sys.argv))
