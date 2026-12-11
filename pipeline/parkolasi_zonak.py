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
import pathlib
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
            kezi.append(tul | {"ok": v["ok"], "hely": s["szoveg"]})
            continue
        jellemzok.append({"type": "Feature", "properties": tul,
                          "geometry": {"type": "MultiLineString",
                                       "coordinates": [[[round(lon, 6), round(lat, 6)] for lat, lon in vonal]
                                                       for vonal in v["vonalak"]]}})
    return {"type": "FeatureCollection", "rendelet": rendelet, "forras": forras_url,
            "licenc": "Vonalak: © OpenStreetMap-közreműködők, ODbL-1.0. Besorolás: a rendelet 1. melléklete.",
            "figyelmeztetes": "Tájékoztató térkép, gépi feldolgozás. Az irányadó a rendelet szövege.",
            "features": jellemzok, "kezi": kezi}


# --- területek és a napi futás lépése -------------------------------------------------------------------------------

# A zónák díja és ideje rendeletenként (a térkép jelmagyarázata). Forrás: a rendelet szövege (a 29/2018.-nál a
# Rendészet oldala is, amely a díjakat egy helyen közli). Ha a rendelet változik, ezt is át kell nézni: a forrásfigyelő
# a Rendészet oldalának változásáról jelez.
ZONA_INFO = {
    "29/2018.": {
        "ido": "Díjfizetés minden nap 9–20 óráig.",
        "forras": "29/2018. rendelet, 1. melléklet; díjak: Szentendrei Rendészet (szentendreirendeszet.hu/parkolasi-dijak-zonak)",
        "zonak": {
            "I. védett övezet": "Behajtási hozzájárulással; várakozás legfeljebb 10 percig.",
            "II. védett övezet": "Behajtási hozzájárulással és várakozási engedéllyel.",
            "I. parkolózóna": "Autóbusz és 3,5 t feletti teherautó: 3500 Ft/óra.",
            "II. parkolózóna": "Személyautó: 600 Ft/óra.",
            "III. parkolózóna": "Személyautó: 780 Ft/óra.",
            "IV. parkolózóna": "A Pásztor közi parkoló.",
        },
    },
    "31/2026.": {
        "ido": "Díjfizetés minden nap 9–20 óráig; az időkorlátos utcákon 6:30–9 óráig.",
        "forras": "31/2026. rendelet, 1. melléklet és 7. §",
        "zonak": {
            "I. zóna, védett övezet": "Védett övezet, 600 Ft/óra. A 10 perces korlátos utcákon legfeljebb 10 perc.",
            "II. zóna": "Személyautó: 600 Ft/óra.",
            "III. zóna": "Személyautó: 780 Ft/óra.",
            "IV. zóna": "Személyautó: 600 Ft/óra, legfeljebb 2 óra.",
        },
    },
}
KIMENET = "parkolasi-zonak.json"
TERULET = {"vedett": (14, 55), "egyeb": (11, 18)}  # méter: sáv sugara és zárás (a védett övezet összefüggő terület)


def teruletek(gj: dict) -> dict:
    """A zónák területe az utcavonalakból: a védett övezet tömbökből összeálló terület (mint a város és London,
    Berlin, Párizs zónatérképein), a többi zóna utca menti sáv. Méterben számolunk, helyi síkvetületben."""
    from shapely import transform as atvetit
    from shapely.geometry import mapping, shape
    from shapely.ops import unary_union

    lat0 = 47.667
    kx = 111_320 * math.cos(math.radians(lat0))

    def be(t):
        t = t.copy()
        t[:, 0], t[:, 1] = (t[:, 0] - 19.077) * kx, (t[:, 1] - lat0) * 111_320
        return t

    def ki(t):
        t = t.copy()
        t[:, 0], t[:, 1] = t[:, 0] / kx + 19.077, t[:, 1] / 111_320 + lat0
        return t

    zonak: dict[str, list] = defaultdict(list)
    for f in gj["features"]:
        zonak[f["properties"]["zona"]].append(atvetit(shape(f["geometry"]), be))
    jellemzok = []
    for z, geok in zonak.items():
        r, zar = TERULET["vedett" if "védett" in z else "egyeb"]
        g = unary_union([x.buffer(r) for x in geok]).buffer(zar).buffer(-zar).simplify(2)
        g = atvetit(g, ki)
        jellemzok.append({"type": "Feature", "properties": {"zona": z},
                          "geometry": _kerekit(mapping(g))})
    return {"type": "FeatureCollection", "features": jellemzok}


def _kerekit(g: dict) -> dict:
    def r(x):
        return [r(y) for y in x] if isinstance(x, (list, tuple)) and x and isinstance(x[0], (list, tuple)) \
            else [round(x[0], 6), round(x[1], 6)]
    return {"type": g["type"], "coordinates": r(g["coordinates"])}


JAVITAS_FORRAS = "parkolasi-zonak-javitas.json"


def jelolt_geometria(j: dict, utcak: Utcak, parkolok: dict) -> dict | None:
    """Egy jelölt (OSM-parkoló, egész utca vagy utcaszakasz) GeoJSON-geometriája, vagy None, ha nincs a térképen."""
    if "osm" in j:
        f = parkolok.get(j["osm"])
        return f["geometry"] if f else None
    if "utca" in j and j["utca"] in utcak.utak:
        return {"type": "MultiLineString", "coordinates": [[[round(lo, 6), round(la, 6)] for la, lo in v]
                                                           for v in utcak.vonalak(j["utca"])]}
    if "szakasz" in j and all(k in utcak.utak for k in j["szakasz"]):
        v = utcak.szakasz(*j["szakasz"])
        return {"type": "MultiLineString", "coordinates": [[[round(lo, 6), round(la, 6)] for la, lo in v]]} if v else None
    return None


def javitas(rendeletek: list[dict], utcak: Utcak, parkolok: dict, kezi_forras: dict) -> list[dict]:
    """A /javitas oldal tételei: a kézzel összegyűjtött bizonytalan tételek a jelöltjeikkel, és a legújabb rendelet
    minden további, gépileg nem rajzolható sora („Hol van? Jelölje a térképen.”). Az elfogadott jelölteket
    (elfogadva: a jelölt sorszáma) a zónatérképbe is berajzoljuk, és a sor kikerül a kézi tételek közül."""
    tetelek, lefedett = [], set()
    for t in kezi_forras.get("tetelek", []):
        jeloltek = []
        for j in t.get("jeloltek", []):
            g = jelolt_geometria(j, utcak, parkolok)
            if g:
                jeloltek.append({"type": "Feature", "properties": {"cim": j.get("cim", ""), "tipus": j.get("tipus", "alt")},
                                 "geometry": g})
        lefedett.update((t["rendelet"], s) for s in t.get("sorok", []))
        r = next((r for r in rendeletek if r["rendelet"] == t["rendelet"]), None)
        if r is not None and isinstance(t.get("elfogadva"), int) and t["elfogadva"] < len(t.get("jeloltek", [])):
            g = jelolt_geometria(t["jeloltek"][t["elfogadva"]], utcak, parkolok)
            for k in [k for k in r["kezi"] if k["sor"] in t.get("sorok", [])]:
                r["kezi"].remove(k)
                if g:
                    r["features"].append({"type": "Feature", "geometry": g, "properties": {
                        **{x: k[x] for x in ("sor", "zona", "szoveg", "megjegyzes")}, "hely": t["cim"],
                        "allapot": "kezi_elfogadva", "egyeztetes": "kézzel azonosítva"}})
            continue  # tisztázva: nem kérünk hozzá segítséget
        tetelek.append({"id": t["id"], "rendelet": t["rendelet"], "sorok": t.get("sorok", []), "cim": t["cim"],
                        "kerdes": t["kerdes"], "jeloltek": jeloltek})
    if rendeletek:
        r = rendeletek[-1]  # a legújabb (a kihirdetett új) rendelet többi kézi sora
        for k in r["kezi"]:
            if (r["rendelet"], k["sor"]) in lefedett:
                continue
            tetelek.append({"id": f"sor-{r['rendelet'].split('/')[0]}-{k['sor'].split('.')[0]}", "rendelet": r["rendelet"],
                            "sorok": [k["sor"]], "cim": k.get("hely") or k["szoveg"],
                            "kerdes": f"A rendelet szövege: „{k['szoveg']}”. A gép nem tudta a térképre tenni ({k['ok']}). "
                                      "Hol van? Jelölje a térképen, és írja le röviden.", "jeloltek": []})
    return tetelek


def run(ma: str | None = None) -> dict:
    """A figyelembe veendő parkolási rendelet(ek) zónái (a régi és a kihirdetett új, a hatálybalépés napjáig mindkettő)
    → <adattár>/api/v1/parkolasi-zonak.json. A melléklet sorai az adatbázisból, az utcák a heti OSM-letöltésből."""
    from api import kozterulet as kz

    from .common import ADATOK, SITE_API, ellenorzes_rogzit, log, read_json, write_json
    osm = read_json(ADATOK / "kozteruletek" / "osm.json")
    if not osm:
        return {"hiba": "nincs OpenStreetMap-utcaadat (pipeline.kozteruletek)"}
    utcak = Utcak(osm)
    kz._tar["melleklet"] = {}  # friss adatbázisból olvassunk
    rendeletek, osszesites = [], {}
    for r in kz.parkolasi_rendeletek(ma):
        szoveg, extra, _ = kz._dokumentum(r["id"])
        if not szoveg:
            continue
        pontok = kz._melleklet(r["id"])
        sorok = elokeszit(pontok) if pontok and not pontok[0]["pont"].endswith("sor") else pontok
        gj = geojson(sorok, utcak, r["szam"], f"https://szentendrei.hu/api/v1/{'hatalyos' if r['id'].startswith('hatalyos') else 'rendeletek'}/{r['id']}.json")
        gj["teruletek"] = teruletek(gj)
        gj["mettol"] = r["mettol"]
        gj["info"] = ZONA_INFO.get(r["szam"], {"ido": "", "forras": f"{r['szam']} rendelet", "zonak": {}})
        rendeletek.append(gj)
        osszesites[r["szam"]] = {"rajzolt": len(gj["features"]), "kezi": len(gj["kezi"])}
    gondok = {}
    for szam, o in osszesites.items():
        if o["rajzolt"] < o["kezi"] * 2:  # a sorok kevesebb mint kétharmada rajzolható: valószínűleg változott a melléklet
            gondok[f"parkolasi_zonak:{szam}"] = (f"A parkolási zónatérkép ({szam} rendelet) sorainak csak kis része "
                                                 f"rajzolható ki ({o['rajzolt']} rajzolt, {o['kezi']} kézi): nézze át.")
        if szam not in ZONA_INFO:
            gondok[f"parkolasi_zonak:info:{szam}"] = (f"A {szam} parkolási rendelethez nincs díj- és időleírás a "
                                                      "zónatérképen (pipeline/parkolasi_zonak.py, ZONA_INFO).")
    parkolok = {f["properties"].get("osm"): f for f in (read_json(SITE_API / "terkepalap.json") or {}).get("features", [])
                if f["properties"].get("f") == "parkolo"}
    kezi_forras = read_json(pathlib.Path(__file__).parent / "forrasok" / JAVITAS_FORRAS) or {}
    javitando = javitas(rendeletek, utcak, parkolok, kezi_forras)
    for gj in rendeletek:  # az elfogadott kézi tételek után frissítjük a területeket is
        gj["teruletek"] = teruletek(gj)
        osszesites[gj["rendelet"]] = {"rajzolt": len(gj["features"]), "kezi": len(gj["kezi"])}
    valtozott = write_json(SITE_API / KIMENET, {"rendeletek": rendeletek, "javitas": javitando,
                                               "licenc": "Vonalak és területek: ODbL-1.0 (© OpenStreetMap-közreműködők); "
                                                         "besorolás: a rendelet 1. melléklete"}, tomor=True)
    ellenorzes_rogzit("parkolasi_zonak", {"forras": "parkolási rendelet 1. melléklete + OpenStreetMap", **{
        k: v["rajzolt"] for k, v in osszesites.items()}})
    log.info("Parkolási zónák: %s, változott: %s", osszesites, valtozott)
    return {"rendeletek": osszesites, "valtozott": valtozott, "gondok": gondok}
