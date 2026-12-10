# SPDX-License-Identifier: EUPL-1.2
"""Alaptérkép a szentendrei.hu térképeihez, külső térképszolgáltató nélkül: a belváros és környéke
vízfelületei (Duna), épületei, zöldterületei és vasútja, valamint a parkolók és a parkolójegy-automaták az
OpenStreetMapből, egyetlen GeoJSON-fájlban, amelyet a saját szerverünk szolgál ki.

Miért nem csempés térkép (tile): a külső csempeszolgáltató minden látogatót látna, a saját csempeszerver pedig
külön szolgáltatás. A belváros egy-két MB-os vektoradat; a böngésző rajzolja ki (Leaflet), világos és sötét
színekkel, és az utcarétegünkkel (kozteruletek) együtt teljes alaptérképet ad.

Az OpenStreetMapet kímélve hetente legfeljebb egyszer kérdezzük le (Overpass API), egyetlen kéréssel.
Az utcavonalak a közterület-lépés (pipeline/kozteruletek.py) heti letöltéséből jönnek, külön lekérdezés nélkül.
Kimenet: <adattár>/api/v1/terkepalap.json – ODbL 1.0 (© OpenStreetMap-közreműködők).
Futtatás kézzel:  python -m pipeline.terkepalap [--friss]
"""
import datetime
import json
import sys
import time

from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box, mapping
from shapely.ops import linemerge, polygonize, unary_union

from .common import ADATOK, SITE_API, ellenorzes_rogzit, log, read_json, setup_logging, write_json
from .kozteruletek import osm_letolt

DEL, NYUGAT, ESZAK, KELET = 47.650, 19.055, 47.683, 19.098  # a belváros és a parkolási zónák környéke
KERET = box(NYUGAT, DEL, KELET, ESZAK)
LEKERDEZES = f"""[out:json][timeout:240][bbox:{DEL},{NYUGAT},{ESZAK},{KELET}];
(
  way["building"]; relation["building"];
  way["natural"="water"]; relation["natural"="water"];
  way["waterway"="riverbank"]; relation["waterway"="riverbank"];
  way["landuse"~"^(grass|forest|meadow|recreation_ground|cemetery|allotments|vineyard|orchard)$"];
  way["leisure"~"^(park|garden|pitch|playground)$"];
  way["natural"~"^(wood|scrub|grassland)$"];
  way["railway"~"^(rail|light_rail)$"];
  way["amenity"="parking"]; relation["amenity"="parking"];
  node["vending"="parking_tickets"];
);
out geom;"""
NYERS = ADATOK / "terkepalap" / "osm.json"
KIMENET = SITE_API / "terkepalap.json"
FRISSITES_NAP = 7
EGYSZERUSITES = 0.000008  # kb. 0,6–0,9 m: a képernyőn nem látszik, a fájlt harmadára csökkenti


def fajta(t: dict) -> str | None:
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
    jellemzok = []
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
        if f != "automata":
            g = g.simplify(EGYSZERUSITES, preserve_topology=True)
        tul = {"f": f}
        if f == "parkolo":
            tul.update({k: t[k] for k in ("name", "fee", "capacity", "access", "parking") if t.get(k)})
            tul["osm"] = f"{e['type']}/{e['id']}"
        jellemzok.append({"type": "Feature", "properties": tul, "geometry": _kerekit(mapping(g))})
    # rajzolási sorrend: víz, zöld, vasút, épület, parkoló, automata
    sorrend = {"viz": 0, "zold": 1, "vasut": 2, "epulet": 3, "utca": 4, "parkolo": 5, "automata": 6}
    jellemzok.sort(key=lambda j: sorrend[j["properties"]["f"]])
    return {"type": "FeatureCollection", "licenc": "ODbL-1.0",
            "forras": "© OpenStreetMap-közreműködők (https://www.openstreetmap.org/copyright)",
            "keret": [NYUGAT, DEL, KELET, ESZAK], "features": jellemzok}


def _kerekit(g: dict) -> dict:
    """Koordináták 6 tizedesre (kb. 10 cm), hogy a fájl kisebb legyen."""
    def r(x):
        return [r(y) for y in x] if isinstance(x, (list, tuple)) and x and isinstance(x[0], (list, tuple)) \
            else [round(x[0], 6), round(x[1], 6)]
    return {"type": g["type"], "coordinates": r(g["coordinates"])}


def run(friss: bool = False) -> dict:
    nyers = read_json(NYERS)
    kora = (time.time() - NYERS.stat().st_mtime) / 86400 if NYERS.exists() else None
    if friss or nyers is None or kora is None or kora >= FRISSITES_NAP:
        try:
            nyers = osm_letolt(LEKERDEZES)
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
