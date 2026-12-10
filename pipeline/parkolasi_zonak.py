# SPDX-License-Identifier: EUPL-1.2
"""Parkolási zónák térképe: a parkolási rendelet 1. mellékletének sorai az OpenStreetMap utcavonalain.

A melléklet sorai háromfélék:
  - teljes utca vagy tér („Dumtsa Jenő utca”): az utca minden OSM-vonala;
  - utcaszakasz („Malom utca a Bartók Béla utca és Munkácsy Mihály utca között”, „Bogdányi utca a Fő tértől a Rév
    utcáig”): az utca vonalán a két határoló utca kereszteződése közötti legrövidebb út (közös OSM-pontok alapján);
  - parkoló, házszám, utcaoldal („Teátrum parkoló”, „Vuk Karadzsics tér 1.”, „Bükkös patak páros oldala”): ezeket a
    gép nem rajzolja ki, hanem „kézi” állapottal felsorolja; kézzel ellenőrzött rajzuk később a
    pipeline/forrasok/parkolasi-zonak-kezi.json fájlba kerülhet.
A rendelet és a térkép névírása eltérhet („Bercsényi Miklós utca” / „Bercsényi utca”, „Igantovity” / „Ignatovity”):
ilyenkor a megfeleltetést jelöljük, hogy ember ellenőrizhesse.

Kimenet: GeoJSON (FeatureCollection) a sorokkal: zóna, a rendelet szövege, megjegyzés (pl. 10 perces korlát),
hogyan készült a vonal (teljes / szakasz / megfeleltetéssel), és a nem rajzolt sorok listája.
Licenc: a vonalak OpenStreetMap-adatból készülnek (ODbL), a besorolás a rendeletből (nem szerzői mű).
"""
import difflib
import heapq
import math
import re
from collections import defaultdict

from .kozteruletek import kulcs

MEGJEGYZES = re.compile(r"\s*(10 perces korlát|időkorlátos|\d+ órás időkorlát)$")
JELLEG = {"utca", "ut", "ter", "koz", "korzo", "sor", "part", "setany", "korut"}
TOLDALEK = ("tol", "ig", "nal", "hoz", "ban", "en", "on", "ra", "re")
NEM_NEV = {"a", "az", "es", "kozott", "eszak", "del", "teljes", "utszakasz", "valamint"}
NEM_UTCA = re.compile(r"parkol|oldala|ingatlan|mellekutcak|terulet|\b\d+\.\s*$|\b\d+\. es \d+\.")
FOUT = {"11 es ut": "11"}  # „11-es út”: a 11-es főút minden szakasza (Szentendrén több néven fut), a ref címke szerint


def _hossz(a: tuple, b: tuple) -> float:
    """Két pont távolsága méterben (kis távolságra elég a síkbeli közelítés)."""
    dy = (a[0] - b[0]) * 111_320
    dx = (a[1] - b[1]) * 111_320 * math.cos(math.radians(a[0]))
    return math.hypot(dx, dy)


class Utcak:
    """Az OSM-utak név szerint, és a nevek feloldása a rendelet írásmódjáról."""

    def __init__(self, osm: dict):
        self.utak: dict[str, list[dict]] = defaultdict(list)
        self.pont: dict[int, tuple] = {}
        for w in osm.get("elements", []):
            nev = (w.get("tags") or {}).get("name")
            if not nev or not w.get("geometry") or not w.get("nodes"):
                continue
            self.utak[kulcs(nev).replace("-", " ")].append(w)
            for n, g in zip(w["nodes"], w["geometry"]):
                self.pont[n] = (g["lat"], g["lon"])
            ref = (w.get("tags") or {}).get("ref", "")
            for k, r in FOUT.items():
                if r in ref.split(";"):
                    self.utak[k].append(w)
        self.nevek = {k: v[0]["tags"]["name"] for k, v in self.utak.items()}
        for k, r in FOUT.items():
            self.nevek[k] = f"{r}-es főút"

    def felold(self, szavak: list[str]) -> tuple[str, str] | None:
        """[„bercsenyi”, „miklos”, „utca”] → („bercsenyi utca”, „a térképen: Bercsényi utca”) vagy None.
        A második elem üres, ha a név pontosan egyezik."""
        k = " ".join(szavak)
        if k in self.utak:
            return k, ""
        nev, jelleg = szavak[:-1], szavak[-1]
        jeloltek = [f"{nev[0]} {jelleg}"] if len(nev) > 1 else []  # „Bercsényi Miklós utca” → „Bercsényi utca”
        if jelleg in ("utca", "ut"):
            jeloltek.append(" ".join(nev) + (" ut" if jelleg == "utca" else " utca"))  # „Ady Endre utca” / „út”
        for j in jeloltek:
            if j in self.utak:
                eltero = j.rsplit(" ", 1)[-1] != jelleg
                return j, f"a térképen: {self.nevek[j]}" + (" (más közterület-jelleg)" if eltero else "")
        elotag = [x for x in self.utak if x.startswith(nev[0] + " ") and x.endswith(" " + jelleg)]
        if len(nev) == 1 and len(elotag) == 1:  # „Áprily tér” → „Áprily Lajos tér”: egyetlen ilyen kezdetű
            return elotag[0], f"a térképen: {self.nevek[elotag[0]]}"
        hasonlo = difflib.get_close_matches(k, [x for x in self.utak if x.endswith(" " + jelleg) and
                                                x.count(" ") == k.count(" ")], n=1, cutoff=0.88) if len(k) >= 12 else []
        if hasonlo:
            return hasonlo[0], f"a térképen: {self.nevek[hasonlo[0]]} (eltérő írásmód)"
        return None

    def vonalak(self, k: str) -> list[list[tuple]]:
        return [[(g["lat"], g["lon"]) for g in w["geometry"]] for w in self.utak[k]]

    def pontjai(self, k: str) -> set[int]:
        return {n for w in self.utak[k] for n in w["nodes"]}

    def _csatlakozas(self, k: str, sajat: set[int], masik: str, max_m: float = 60) -> set[int]:
        """Az utca pontjai, ahol a másik utca csatlakozik: közös OSM-pont, vagy ha nincs (a térképen a két út nem ér
        össze, pl. egy köztes tér miatt), az utca legközelebbi pontja, ha legfeljebb max_m méterre van."""
        kozos = sajat & self.pontjai(masik)
        if kozos:
            return kozos
        masik_pontok = [self.pont[n] for n in self.pontjai(masik)]
        legjobb = min(((min(_hossz(self.pont[n], p) for p in masik_pontok), n) for n in sajat), default=(math.inf, None))
        return {legjobb[1]} if legjobb[0] <= max_m else set()

    def szakasz(self, k: str, a: str, b: str) -> list[tuple] | None:
        """Az utca vonalán az „a” és a „b” utca kereszteződése közötti legrövidebb út, vagy None."""
        sajat = self.pontjai(k)
        kezdo, cel = self._csatlakozas(k, sajat, a), self._csatlakozas(k, sajat, b)
        if not kezdo or not cel:
            return None
        szomszed: dict[int, list] = defaultdict(list)
        for w in self.utak[k]:
            for x, y in zip(w["nodes"], w["nodes"][1:]):
                d = _hossz(self.pont[x], self.pont[y])
                szomszed[x].append((y, d))
                szomszed[y].append((x, d))
        # Az utca darabjai a térképen nem mindig érnek össze (kereszteződés, tér, csomópont): a 60 m-en belüli
        # végpontokat is összekötjük, hogy a szakasz átérjen rajtuk.
        vegek = {n for w in self.utak[k] for n in (w["nodes"][0], w["nodes"][-1])}
        for x in vegek:
            for y in vegek:
                if x < y and (d := _hossz(self.pont[x], self.pont[y])) <= 60:
                    szomszed[x].append((y, d))
                    szomszed[y].append((x, d))
        tav, elozo = {n: 0.0 for n in kezdo}, {}
        sor = [(0.0, n) for n in kezdo]
        heapq.heapify(sor)
        while sor:
            d, n = heapq.heappop(sor)
            if n in cel:
                ut = [n]
                while ut[-1] in elozo:
                    ut.append(elozo[ut[-1]])
                return [self.pont[x] for x in reversed(ut)] if len(ut) > 1 else None
            if d > tav.get(n, math.inf):
                continue
            for m, dd in szomszed[n]:
                if d + dd < tav.get(m, math.inf):
                    tav[m], elozo[m] = d + dd, n
                    heapq.heappush(sor, (d + dd, m))
        return None


def emlitesek(szoveg: str, utcak: Utcak) -> list[tuple[str, str, int]]:
    """A sorban említett közterületek sorrendben: [(osm-kulcs, megjegyzés, pozíció a szavak között)]."""
    szavak = kulcs(szoveg).replace("-", " ").replace(",", " ").split()
    ki, i = [], 0
    while i < len(szavak):
        szo = szavak[i]
        jelleg = szo if szo in JELLEG else next((j for j in JELLEG if szo.startswith(j) and szo[len(j):] in TOLDALEK), None)
        if jelleg and " ".join(szavak[max(0, i - 2):i] + [jelleg]) in FOUT:  # „11-es út”
            ki.append((" ".join(szavak[i - 2:i] + [jelleg]), "", i - 2))
        elif jelleg:
            # a név a jelleg előtti szavak (legfeljebb 3) az előző kötőszóig vagy közterületig; csak a teljes nevet
            # oldjuk fel (a változatokat a felold() próbálja), hogy a „Rakodczay Pál utca” ne legyen „Pál utca”
            eleje = i
            while eleje > 0 and i - eleje < 3 and szavak[eleje - 1] not in NEM_NEV and szavak[eleje - 1] not in JELLEG \
                    and not any(szavak[eleje - 1].startswith(j) and szavak[eleje - 1][len(j):] in TOLDALEK for j in JELLEG):
                eleje -= 1
            if eleje < i:
                talalat = utcak.felold(szavak[eleje:i] + [jelleg])
                ki.append((*talalat, eleje) if talalat else (None, " ".join(szavak[eleje:i] + [jelleg]), eleje))
        i += 1
    return ki


def sor_vonala(szoveg: str, utcak: Utcak) -> dict:
    """Egy mellékletsor → {allapot, vonalak, megjegyzes, nev}. allapot: teljes / szakasz / kezi."""
    megj = MEGJEGYZES.search(szoveg)
    tiszta = MEGJEGYZES.sub("", szoveg).replace("(teljes útszakasz)", "").strip()
    ki = {"megjegyzes": megj.group(1) if megj else "", "vonalak": [], "egyeztetes": []}
    if NEM_UTCA.search(kulcs(tiszta)):
        return ki | {"allapot": "kezi", "ok": "parkoló, házszám vagy utcaoldal: kézi rajz kell"}
    em = emlitesek(tiszta, utcak)
    if not em or em[0][2] != 0 or em[0][0] is None:
        return ki | {"allapot": "kezi", "ok": "a közterület nincs meg a térképen ezen a néven"}
    fo, megjegyzes, _ = em[0]
    if "más közterület-jelleg" in megjegyzes:  # pl. a rendeletben „Ady Endre utca”, a térképen csak a hosszú „Ady Endre út”
        return ki | {"allapot": "kezi", "ok": f"{megjegyzes}: nem biztos, hogy ugyanaz a közterület"}
    ki["egyeztetes"] = [m for k_, m, _ in em if m and k_]
    ki["nev"] = utcak.nevek[fo]
    k = kulcs(tiszta)
    if " kozott" in k or re.search(r"(tol|ig)\b", k.split(" ", 2)[-1] if " " in k else ""):
        if len(em) < 3 or em[1][0] is None or em[2][0] is None:
            return ki | {"allapot": "kezi", "ok": "a szakasz egyik határa nincs meg a térképen ezen a néven"}
        vonal = utcak.szakasz(fo, em[1][0], em[2][0])
        if not vonal:
            return ki | {"allapot": "kezi", "ok": "a határoló utcák nem csatlakoznak a térképen az utcához"}
        return ki | {"allapot": "szakasz", "vonalak": [vonal]}
    return ki | {"allapot": "teljes", "vonalak": utcak.vonalak(fo)}


def elokeszit(pontok: list[dict]) -> list[dict]:
    """A régi (29/2018.) melléklet pontjai a sor_vonala() számára: egy pont több közterületet is felsorol („Fő tér,
    Dumtsa Jenő utca, …”), névelővel kezdődik, és körülírja a szakaszt („… közötti szakasza”, „teljes hosszában”).
    Az új (31/2026.) táblázatos melléklet sorai már ilyenek, rajtuk nem változtat."""
    ki = []
    for p in pontok:
        sz = p["szoveg"]
        if not p.get("zona") or "jelzőtáblával" in sz or "díjköteles várakozási területek" in sz.lower():
            continue  # fejléc, illetve általános szabály (1.3. pont): nem egy hely
        sz = re.sub(r",?\s*kivéve azokat .*$", "", sz)
        sz = re.sub(r"^A [IV]+\. parkoló zónába tartozó díjköteles várakozási terület:\s*", "", sz)
        sz = re.sub(r"\s*közötti szakasz(?:a|on)\b", " között", sz)
        sz = re.sub(r"\s*(teljes hossz(?:á)?ban|teljes területe|területe)\b", "", sz)
        sz = re.sub(r"[,\s]+(és)?\s*$", "", sz).strip()
        reszek = [sz]
        if not re.search(r" között|tól |től |ig\b|mellékutcák|oldala|parkoló|terület|ingatlan", sz):
            reszek = [r for r in re.split(r",\s*|\s+és\s+", sz) if r.strip()]
        elif ", valamint " in sz:
            elso, tobbi = sz.split(", valamint ", 1)
            reszek = [elso] + [r for r in re.split(r",\s*", tobbi) if r.strip()]
        for r in reszek:
            r = re.sub(r"^(a|az|A|Az)\s+", "", r.strip())
            ki.append(dict(p, szoveg=r, eredeti=p["szoveg"]))
    return ki


def geojson(sorok: list[dict], utcak: Utcak, rendelet: str, forras_url: str) -> dict:
    """sorok: [{pont, zona, szoveg}] (api.kozterulet melléklet-kiolvasója) → GeoJSON a rajzolt sorokkal."""
    jellemzok, kezi = [], []
    for s in sorok:
        v = sor_vonala(s["szoveg"], utcak)
        tul = {"sor": s["pont"], "zona": s["zona"], "szoveg": s.get("eredeti", s["szoveg"]), "hely": v.get("nev", ""),
               "megjegyzes": v["megjegyzes"],
               "allapot": v["allapot"], "egyeztetes": "; ".join(v["egyeztetes"])}
        if v["allapot"] == "kezi":
            kezi.append(tul | {"ok": v["ok"]})
            continue
        jellemzok.append({"type": "Feature", "properties": tul,
                          "geometry": {"type": "MultiLineString",
                                       "coordinates": [[[round(lon, 6), round(lat, 6)] for lat, lon in vonal]
                                                       for vonal in v["vonalak"]]}})
    return {"type": "FeatureCollection", "rendelet": rendelet, "forras": forras_url,
            "licenc": "Vonalak: © OpenStreetMap-közreműködők, ODbL-1.0. Besorolás: a rendelet 1. melléklete.",
            "figyelmeztetes": "Tájékoztató térkép, gépi feldolgozás. Az irányadó a rendelet szövege.",
            "features": jellemzok, "kezi": kezi}
