# SPDX-License-Identifier: EUPL-1.2
"""Hulladéknaptár-térkép: a szolgáltató naptárának körzetei és utcái az OpenStreetMap utcavonalain.

A naptár (pipeline/forrasok/hulladeknaptar-szentendre-<év>.json, illetve a gépileg kiolvasott data/hulladek/) két
dolgot közöl utcánként:
  - a szelektív és a zöldhulladék körzetét (pl. „H1/H3”, hétfő), a körzet dátumaival;
  - a kommunális (vegyes) hulladék gyűjtési napját.
Ezeket az utcák neve alapján tesszük a térképre. A párosítás szigorú (pontos név, vagy nagyon kis írásmód-eltérés,
amelyet jelölünk), mert egy rossz utca rossz napot mutatna. Ami nem párosítható (régi vagy elírt név, külterület),
az okkal együtt a térkép alatt felsorolva marad. Ha egy utca szakaszonként más körzetbe tartozik, az utca vonala
szaggatott, és a felugró ablak a naptár szakaszleírását mutatja; a körzet-területekbe ezek nem számítanak bele.

Kimenet: <adattár>/api/v1/hulladek-terkep.json (az idei és – ha már megjelent – a jövő évi naptár).
Licenc: a vonalak és a területek OpenStreetMap-adatból készülnek (ODbL), a besorolás a szolgáltató naptárából.
"""
import datetime
import difflib
import math
import re
from collections import defaultdict

from .kozteruletek import kulcs
from . import nevfeloldas
from .parkolasi_zonak import FOUT, Utcak, _kerekit

KIMENET = "hulladek-terkep.json"
TERULET = (16, 45)  # méter: az utca menti sáv sugara és a zárás (a szomszédos utcák sávjai egy területté állnak össze)
HASONLOSAG = 0.93  # ennél kisebb írásmód-eltérés még ugyanaz az utca (pl. „Móricz Zsigmnd” / „Móricz Zsigmond”)


JELLEGEK = {"utca", "ut", "ter", "koz", "sor", "fasor", "setany", "dulo", "korut", "lepcso", "sikator", "liget", "park",
            "part", "korzo", "lejto", "domb", "udvar", "lakotelep"}


def _tiszta(nev: str) -> str:
    """Zárójeles megjegyzés nélkül, a forrás gyakori elírásaival javítva („uca” → „utca”)."""
    return re.sub(r"\buca\b", "utca", re.sub(r"\(.*?\)", "", nev)).strip()


def nev_kulcs(nev: str) -> str:
    """Összevetéshez: ékezet, szóköz és kötőjel nélkül (mint az MI-kereső, api/hulladek.py)."""
    return kulcs(_tiszta(nev)).replace(" ", "").replace("-", "")


def alap_kulcs(nev: str) -> str:
    """A név a közterület jellege nélkül („Bartók Béla utca” → „bartokbela”; „Acél” → „acel”)."""
    szavak = kulcs(_tiszta(nev)).replace("-", " ").split()
    if szavak and szavak[-1] in JELLEGEK:
        szavak = szavak[:-1]
    return "".join(szavak)


def _jelleg(nev: str) -> str:
    szavak = kulcs(_tiszta(nev)).split()
    return szavak[-1] if szavak and szavak[-1] in JELLEGEK else ""


class Naptar:
    """Egy év naptára névindexszel: körzetek (szelektív, zöld) és a kommunális gyűjtés napjai.

    A párosítás sorrendje, hogy egy utca ne kapjon idegen napot:
      1. pontos név;
      2. ugyanaz a név jelleg nélkül vagy utca/út eltéréssel („Acél” / „Acél utca”, „Bartók Béla utca” / „út”), ha a
         naptárban egyetlen ilyen név van, és az nem egy másik, a térképen létező utca neve (köz, sétány, sor stb.
         eltérésnél nem: azok Szentendrén gyakran külön közterületek);
      3. nagyon kis írásmód-eltérés („Móricz Zsigmnd”), azonos jelleggel, ugyanezzel a feltétellel.
    A 2. és 3. eset jelölve kerül a térképre (szaggatott vonal, „a naptárban: …”), hogy ember ellenőrizhesse."""

    def __init__(self, adat: dict, osm_kulcsok: set[str] = frozenset(), nevtar=None):
        self.adat = adat
        self.osm = set(osm_kulcsok)  # a térkép utcáinak kulcsai: ezek a naptárnevek csak pontosan párosíthatók
        self.nevtar = nevtar
        self.feloldasok: list[dict] = []   # a nem pontos névfeloldások (elütés, rövid alak…) a jelentéshez
        pontok = {nev_kulcs(n): p for n, p in (nevtar.nevek.items() if nevtar else []) if p}
        self.korzet_nevek: dict[str, list[tuple[str, str, int]]] = defaultdict(list)  # kulcs → [(név, szakasz, körzet)]
        for i, k in enumerate(adat.get("korzetek", [])):
            # a körzet közepe: a pontosan azonosított utcáiból (az elütésjavítás ezzel ellenőrzi, hogy a jelölt a
            # körzetben van-e)
            kozep = [pontok.get(nev_kulcs(u)) for u in k["utcak"] if nev_kulcs(u) in self.osm and pontok.get(nev_kulcs(u))]
            kozep = kozep or None
            for u in k["utcak"]:
                m = re.search(r"\((.*?)\)", u)
                self.korzet_nevek[self._kulcs(u, kozep, f"{adat.get('ev')}. évi hulladéknaptár, {k['korzet']} körzet")
                                  ].append((u, m.group(1) if m else "", i))
        self.vegyes_nevek: dict[str, list[tuple[str, str]]] = defaultdict(list)  # kulcs → [(név, nap)]
        for nap, utcak in (adat.get("vegyes") or {}).get("napok", {}).items():
            for u in utcak:
                for resz in u.split(","):
                    if resz.strip():
                        self.vegyes_nevek[self._kulcs(resz.strip(), None, f"{adat.get('ev')}. évi hulladéknaptár, kommunális, {nap}")
                                          ].append((resz.strip(), nap))

    def _kulcs(self, u: str, kozep, forras: str) -> str:
        """A naptárnév kulcsa; ha nincs ilyen utca a térképen, de a névfeloldó biztosan azonosítja (elütés, rövid
        alak), a létező utca kulcsa. A nem biztos esetek a jelentésbe kerülnek, a térképre nem."""
        k = nev_kulcs(u)
        if k in self.osm or not self.nevtar:
            return k
        f = self.nevtar.felold(u, kozep)
        if f.mod not in ("pontos",):
            self.feloldasok.append(nevfeloldas.tetel(f, forras, kozep,
                                                     self.adat.get("forras_oldal") or self.adat.get("forras", "")))
        if f.biztos and f.nev and nev_kulcs(f.nev) in self.osm:
            return nev_kulcs(f.nev)
        return k

    def _keres(self, index: dict, nev: str) -> tuple[list, str]:
        """(találatok, egyeztetés). Az egyeztetés üres, ha a név pontosan egyezik."""
        k = nev_kulcs(nev)
        if k in index:
            elterok = list(dict.fromkeys(e[0] for e in index[k] if nev_kulcs(e[0]) != k))
            return index[k], (f"a naptárban: {', '.join(elterok)} (a névfeloldó javította)" if elterok else "")
        szabad = [x for x in index if x not in self.osm]  # naptárnevek, amelyeknek nincs pontos párjuk a térképen
        alap, jelleg = alap_kulcs(nev), _jelleg(nev)
        # Más jelleg csak akkor ugyanaz az utca, ha a naptár nem ír jelleget, vagy utca/út a különbség: a „Szőlő köz”
        # és a „Szőlő utca” Szentendrén két külön közterület.
        azonos_alap = [x for x in szabad if alap_kulcs(index[x][0][0]) == alap
                       and (not _jelleg(index[x][0][0]) or {_jelleg(index[x][0][0]), jelleg} <= {"utca", "ut"})]
        if len(azonos_alap) == 1:
            return index[azonos_alap[0]], f"a naptárban: {index[azonos_alap[0]][0][0]}"
        hasonlo = [x for x in difflib.get_close_matches(k, szabad, n=2, cutoff=HASONLOSAG)
                   if _jelleg(index[x][0][0]) == jelleg]
        if len(hasonlo) == 1:
            return index[hasonlo[0]], f"a naptárban: {index[hasonlo[0]][0][0]}"
        return [], ""

    def korzetei(self, nev: str) -> tuple[list[tuple[str, str, int]], str]:
        return self._keres(self.korzet_nevek, nev)


def _vonal(v: list[tuple]) -> list[list[float]]:
    return [[round(lon, 6), round(lat, 6)] for lat, lon in v]


def ev_terkep(adat: dict, utcak: Utcak, nevtar=None) -> dict:
    """Egy év naptára térképre: utcavonalak (körzet, szakasz, kommunális nap), körzet-területek, nem rajzolt nevek."""
    n = Naptar(adat, {nev_kulcs(v) for v in utcak.nevek.values()}, nevtar)
    jellemzok, hasznalt_korzet, hasznalt_vegyes = [], set(), set()
    for k, osm_nev in sorted(utcak.nevek.items(), key=lambda x: x[1]):
        if k in FOUT:
            continue  # a „11-es út” a főút összes szakasza más néven is: az utcák a saját nevükön szerepelnek
        korzet, egy1 = n.korzetei(osm_nev)
        vegyes_talalat, egy2 = n._keres(n.vegyes_nevek, osm_nev)
        vegyes = list(dict.fromkeys(nap for _, nap in vegyes_talalat))
        if not korzet and not vegyes:
            continue
        # a találat listája maga az indexbeli lista: a kulcsa jelöli felhasználtnak (a névfeloldó által javított név
        # kulcsa a létező utcáé, nem az eredeti naptárnévé, ezért nem a nevekből számoljuk)
        hasznalt_korzet.update(kk for kk, lista in n.korzet_nevek.items() if lista is korzet)
        hasznalt_vegyes.update(kk for kk, lista in n.vegyes_nevek.items() if lista is vegyes_talalat)
        indexek = sorted({i for _, _, i in korzet})
        szakasz = "; ".join(f"{adat['korzetek'][i]['korzet']}: {m}" for _, m, i in korzet if m)
        tul = {"n": osm_nev, "k": indexek, "v": vegyes}
        if szakasz or len(indexek) > 1:
            tul["sz"] = szakasz or "az utca több körzetben is szerepel"
        if egy1 or egy2:
            tul["e"] = "; ".join(x for x in dict.fromkeys([egy1, egy2]) if x)
        jellemzok.append({"type": "Feature", "properties": tul,
                          "geometry": {"type": "MultiLineString", "coordinates": [_vonal(v) for v in utcak.vonalak(k)]}})
    nem_rajzolt = []
    for kk, lista in sorted(n.korzet_nevek.items(), key=lambda x: x[1][0][0]):
        if kk not in hasznalt_korzet:
            for u, _, i in lista:
                nem_rajzolt.append({"nev": u, "korzet": adat["korzetek"][i]["korzet"],
                                    "ok": "ezen a néven nincs a térképen (régi vagy eltérő név, külterület)"})
    vegyes_nem = sorted({u for kk, lista in n.vegyes_nevek.items() if kk not in hasznalt_vegyes for u, _ in lista})
    return {
        "ev": adat["ev"], "forras": adat.get("forras", ""), "forras_oldal": adat.get("forras_oldal", ""),
        "szolgaltato": adat.get("szolgaltato", ""), "altalanos": adat.get("altalanos", {}),
        "korzetek": [{"korzet": k["korzet"], "nap": k["nap"], "szelektiv": k["szelektiv"], "zold": k["zold"]}
                     for k in adat.get("korzetek", [])],
        "figyelmeztetesek": adat.get("figyelmeztetesek", []),
        "utcak": {"type": "FeatureCollection", "features": jellemzok},
        "teruletek": teruletek(jellemzok),
        "nem_rajzolt": nem_rajzolt, "vegyes_nem_rajzolt": vegyes_nem,
        "_feloldasok": n.feloldasok,
    }


def teruletek(jellemzok: list[dict]) -> dict:
    """A körzetek területe az egyértelműen egy körzetbe tartozó utcák sávjaiból (méterben, helyi síkvetületben)."""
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

    korzetek: dict[int, list] = defaultdict(list)
    for f in jellemzok:
        p = f["properties"]
        if len(p["k"]) == 1 and "sz" not in p:
            korzetek[p["k"][0]].append(atvetit(shape(f["geometry"]), be))
    r, zar = TERULET
    ki_lista = []
    for i, geok in sorted(korzetek.items()):
        g = unary_union([x.buffer(r) for x in geok]).buffer(zar).buffer(-zar).simplify(3)
        ki_lista.append({"type": "Feature", "properties": {"k": i}, "geometry": _kerekit(mapping(atvetit(g, ki)))})
    return {"type": "FeatureCollection", "features": ki_lista}


def evek(ma: datetime.date, naptarak: dict[int, dict]) -> list[int]:
    """A térképen mutatott évek: az idei és a jövő évi naptár, ha megvan; ha idei még nincs, a legutóbbi."""
    ki = [e for e in sorted(naptarak) if e >= ma.year][:2]
    return ki or ([max(naptarak)] if naptarak else [])


def run(ma: datetime.date | None = None) -> dict:
    from api import hulladek as hu

    from .common import ADATOK, SITE_API, ellenorzes_rogzit, log, read_json, write_json
    ma = ma or datetime.date.today()
    osm = read_json(ADATOK / "kozteruletek" / "osm.json")
    if not osm:
        return {"hiba": "nincs OpenStreetMap-utcaadat (pipeline.kozteruletek)"}
    utcak = Utcak(osm)
    naptarak = {ev: adat for ev, (_, adat) in hu.naptarfajlok().items()}
    nevtar = nevfeloldas.Nevtar.betolt()
    terkepek = [ev_terkep(naptarak[ev], utcak, nevtar) for ev in evek(ma, naptarak)]
    feloldasok = [f for t in terkepek for f in t.pop("_feloldasok", [])]
    nevek = nevfeloldas.jelentes_ir(feloldasok)
    osszesites = {t["ev"]: {"utca": len(t["utcak"]["features"]), "nem_rajzolt": len(t["nem_rajzolt"])} for t in terkepek}
    gondok = {}
    for t in terkepek:
        osszes = len(t["nem_rajzolt"]) + len(t["utcak"]["features"])
        if osszes and len(t["nem_rajzolt"]) > osszes * 0.15:
            gondok[f"hulladek_terkep:{t['ev']}"] = (f"A {t['ev']}. évi hulladéknaptár utcáinak nagy része nem tehető a "
                                                   f"térképre ({len(t['nem_rajzolt'])} név): nézze át a naptár kiolvasását.")
    if nevek["dontesre_var"]:
        gondok["kozterulet_nevek"] = (f"{nevek['dontesre_var']} közterületnév a hulladéknaptárban nem azonosítható "
                                      f"biztosan (elütés, hiányzó vagy nem létező név), pl. {', '.join(nevek['pelda'][:6])}. "
                                      "A látogatók segítségét a /javitas oldalon kérjük. A lista: python -m pipeline.nevfeloldas --lista; döntés: "
                                      "pipeline/forrasok/kozterulet-nevek.json.")
    valtozott = write_json(SITE_API / KIMENET, {
        "evek": terkepek,
        "licenc": "Vonalak és területek: ODbL-1.0 (© OpenStreetMap-közreműködők); besorolás: a szolgáltató hulladéknaptára"},
        tomor=True)
    ellenorzes_rogzit("hulladek_terkep", {"forras": "hulladéknaptár + OpenStreetMap",
                                          **{str(ev): o["utca"] for ev, o in osszesites.items()}})
    log.info("Hulladéknaptár-térkép: %s, változott: %s", osszesites, valtozott)
    return {"evek": osszesites, "valtozott": valtozott, "gondok": gondok}


if __name__ == "__main__":
    from .common import setup_logging
    setup_logging()
    print(run())
