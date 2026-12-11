# SPDX-License-Identifier: EUPL-1.2
"""Alaptérkép a szentendrei.hu térképeihez, külső térképszolgáltató nélkül: az egész város (a közigazgatási
határon belül) vízfelületei (Duna), épületei, zöldterületei és vasútja, valamint a parkolók és a parkolójegy-automaták az
OpenStreetMapből, egyetlen GeoJSON-fájlban, amelyet a saját szerverünk szolgál ki.

Miért nem csempés térkép (tile): a külső csempeszolgáltató minden látogatót látna, a saját csempeszerver pedig
külön szolgáltatás. Az egész város néhány MB vektoradat (tömörítve kb. egy MB); a böngésző rajzolja ki (Leaflet), világos és sötét
színekkel, és az utcarétegünkkel (kozteruletek) együtt teljes alaptérképet ad.

Az OpenStreetMapet kímélve hetente legfeljebb egyszer kérdezzük le (Overpass API), egyetlen kéréssel.
Az utcavonalak a közterület-lépés (pipeline/kozteruletek.py) heti letöltéséből jönnek, külön lekérdezés nélkül.
Kimenet: <adattár>/api/v1/terkepalap.json – ODbL 1.0 (© OpenStreetMap-közreműködők).
Futtatás kézzel:  python -m pipeline.terkepalap [--friss]
"""
import datetime
import hashlib
import json
import sys
import time

from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box, mapping
from shapely.ops import linemerge, polygonize, unary_union

from .common import ADATOK, SITE_API, ellenorzes_rogzit, log, read_json, setup_logging, write_json
from .kozteruletek import osm_letolt

# Az egész város (a közigazgatási határon belül), és a Duna a város mentén. A keret csak a határon átnyúló
# sokszögeket (a Duna, nagy erdők) vágja le; a határt magát is kirajzoljuk.
DEL, NYUGAT, ESZAK, KELET = 47.600, 18.920, 47.745, 19.125
KERET = box(NYUGAT, DEL, KELET, ESZAK)
LEKERDEZES = f"""[out:json][timeout:300];
area["boundary"="administrative"]["admin_level"="8"]["name"="Szentendre"]->.a;
(
  way(area.a)["building"]; relation(area.a)["building"];
  way(area.a)["natural"="water"]; relation(area.a)["natural"="water"];
  way(area.a)["waterway"="riverbank"]; relation(area.a)["waterway"="riverbank"];
  way(area.a)["landuse"~"^(grass|forest|meadow|recreation_ground|cemetery|allotments|vineyard|orchard)$"];
  way(area.a)["leisure"~"^(park|garden|pitch|playground)$"];
  way(area.a)["natural"~"^(wood|scrub|grassland)$"];
  way(area.a)["railway"~"^(rail|light_rail)$"];
  way(area.a)["amenity"="parking"]; relation(area.a)["amenity"="parking"];
  node(area.a)["vending"="parking_tickets"];
  relation["boundary"="administrative"]["admin_level"="8"]["name"="Szentendre"];
);
out geom;"""
NYERS = ADATOK / "terkepalap" / "osm.json"
KIMENET = SITE_API / "terkepalap.json"
FRISSITES_NAP = 7
EGYSZERUSITES = 0.000008  # kb. 0,6–0,9 m: a képernyőn nem látszik, a fájlt harmadára csökkenti
HATAR_EGYSZERUSITES = 0.00005  # a városhatár vonala: kb. 4–5 m elég


def fajta(t: dict) -> str | None:
    if t.get("boundary") == "administrative":
        return "hatar"
    if "building" in t:
        return "epulet"
    if t.get("natural") == "water" or t.get("waterway") == "riverbank":
        return "viz"
    if t.get("amenity") == "parking":
        return "parkolo"
    if t.get("vending") == "parking_tickets":
        return "automata"
    if "railway" in t:
        return "vasut"
    if t.get("landuse") or t.get("leisure") or t.get("natural"):
        return "zold"
    return None


def _vonal(geometria: list[dict]) -> list[tuple]:
    return [(p["lon"], p["lat"]) for p in geometria]


def _sokszog(e: dict) -> Polygon | MultiPolygon | None:
    """Zárt vonal vagy multipoligon-reláció → sokszög. A reláció külső gyűrűit a tagvonalak összefűzéséből
    rakjuk össze (a Duna egy gyűrűje sok darabból áll), a belsőket (szigetek) kivonjuk."""
    if e["type"] == "way":
        g = _vonal(e.get("geometry", []))
        return Polygon(g) if len(g) >= 4 and g[0] == g[-1] else None
    kulso, belso = [], []
    for m in e.get("members", []):
        if m.get("type") == "way" and len(m.get("geometry") or []) > 1:
            (belso if m.get("role") == "inner" else kulso).append(LineString(_vonal(m["geometry"])))
    if not kulso:
        return None
    k = unary_union(list(polygonize(linemerge(kulso))))
    if belso:
        k = k.difference(unary_union(list(polygonize(linemerge(belso)))))
    return k if not k.is_empty else None


def feldolgoz(osm: dict, utcak: dict | None = None) -> dict:
    """osm: az alaptérkép nyers Overpass-válasza; utcak: a közterület-lépés OSM-adata (pipeline.kozteruletek), ebből
    lesznek az utcavonalak névvel (külön lekérdezés nélkül)."""
    jellemzok, varos_keret = [], None
    for w in (utcak or {}).get("elements", []):
        g = w.get("geometry") or []
        if len(g) < 2 or not (w.get("tags") or {}).get("name"):
            continue
        vonal = LineString(_vonal(g)).simplify(EGYSZERUSITES)
        jellemzok.append({"type": "Feature", "properties": {"f": "utca", "n": w["tags"]["name"],
                                                            "h": w["tags"].get("highway", "")},
                          "geometry": _kerekit(mapping(vonal))})
    for e in osm.get("elements", []):
        t = e.get("tags", {})
        f = fajta(t)
        if not f:
            continue
        if f == "automata":
            g = Point(e["lon"], e["lat"])
        elif f == "vasut":
            g = LineString(_vonal(e.get("geometry", []))) if len(e.get("geometry", [])) > 1 else None
        else:
            g = _sokszog(e)
        if g is None or not g.is_valid and not (g := g.buffer(0)).is_valid:
            continue
        g = g.intersection(KERET)
        if g.is_empty:
            continue
        if f == "hatar":  # a város határa vonalként (a térkép kerete és a kitekintés korlátja ebből)
            varos_keret = list(g.bounds)
            g = g.boundary.simplify(HATAR_EGYSZERUSITES)
        elif f != "automata":
            g = g.simplify(EGYSZERUSITES, preserve_topology=True)
        tul = {"f": f}
        if f == "parkolo":
            tul.update({k: t[k] for k in ("name", "fee", "capacity", "access", "parking") if t.get(k)})
            tul["osm"] = f"{e['type']}/{e['id']}"
        jellemzok.append({"type": "Feature", "properties": tul, "geometry": _kerekit(mapping(g))})
    # rajzolási sorrend: víz, zöld, vasút, épület, parkoló, automata
    sorrend = {"hatar": 0, "viz": 1, "zold": 2, "vasut": 3, "epulet": 4, "utca": 5, "parkolo": 6, "automata": 7}
    jellemzok.sort(key=lambda j: sorrend[j["properties"]["f"]])
    return {"type": "FeatureCollection", "licenc": "ODbL-1.0",
            "forras": "© OpenStreetMap-közreműködők (https://www.openstreetmap.org/copyright)",
            "keret": [round(x, 5) for x in varos_keret] if varos_keret else [NYUGAT, DEL, KELET, ESZAK],
            "features": jellemzok}


def _kerekit(g: dict) -> dict:
    """Koordináták 6 tizedesre (kb. 10 cm), hogy a fájl kisebb legyen."""
    def r(x):
        return [r(y) for y in x] if isinstance(x, (list, tuple)) and x and isinstance(x[0], (list, tuple)) \
            else [round(x[0], 6), round(x[1], 6)]
    return {"type": g["type"], "coordinates": r(g["coordinates"])}


def run(friss: bool = False) -> dict:
    nyers = read_json(NYERS)
    kora = (time.time() - NYERS.stat().st_mtime) / 86400 if NYERS.exists() else None
    # Ha a lekérdezés megváltozott (pl. a belváros helyett az egész város), a régi adat nem elég: újra letöltjük,
    # és amíg nem sikerül, minden futás újrapróbálja (nem csak egy hét múlva).
    lenyomat = hashlib.sha256(LEKERDEZES.encode()).hexdigest()[:16]
    regi_lekerdezes = (nyers or {}).get("szentendrei_lekerdezes") != lenyomat
    if friss or nyers is None or kora is None or kora >= FRISSITES_NAP or regi_lekerdezes:
        try:
            nyers = osm_letolt(LEKERDEZES, "az alaptérkép")
            nyers["szentendrei_lekerdezes"] = lenyomat
            NYERS.parent.mkdir(parents=True, exist_ok=True)
            NYERS.write_text(json.dumps(nyers, ensure_ascii=False), encoding="utf-8")
        except Exception as e:  # noqa: BLE001 – az alaptérkép hibája ne állítsa meg a napi futást
            log.warning("Alaptérkép: a letöltés nem sikerült (%s); a korábbi adattal dolgozunk.", e)
            if nyers is None:
                return {"hiba": str(e)}
    ki = feldolgoz(nyers, read_json(ADATOK / "kozteruletek" / "osm.json"))
    ki["letoltve"] = datetime.date.fromtimestamp(NYERS.stat().st_mtime).isoformat() if NYERS.exists() else None
    valtozott = write_json(KIMENET, ki, tomor=True)
    darab: dict[str, int] = {}
    for j in ki["features"]:
        darab[j["properties"]["f"]] = darab.get(j["properties"]["f"], 0) + 1
    ellenorzes_rogzit("terkepalap", {"forras": "OpenStreetMap", "letoltve": ki["letoltve"], **darab})
    log.info("Alaptérkép: %s, változott: %s", darab, valtozott)
    return {"darab": darab, "valtozott": valtozott}


if __name__ == "__main__":
    setup_logging()
    print(run("--friss" in sys.argv))
