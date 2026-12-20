# SPDX-License-Identifier: EUPL-1.2
"""Javítási feladatok egy listában, kártyánként: a szentendrei API webapp (/app/) és később a Javítás oldal adata.

Két forrásból áll össze, és mindkettő megmarad a saját helyén (a beküldés is ugyanazt az azonosítót használja):
  - a parkolási zónatérkép bizonytalan tételei (parkolasi-zonak.json, „javitas”);
  - a gépileg nem biztosan azonosítható közterületnevek (kozterulet-nevek.json, a nem „biztos” tételek).

Minden feladathoz egy pontot is számolunk (szélesség, hosszúság), hogy a telefon a látogatóhoz legközelebbit
ajánlhassa. A távolságot a telefon számolja: a látogató helye nem jön el a szerverre. A pont:
  - parkolási tételnél a fő jelölt (vagy ha nincs, az összes jelölt) vonalainak közepe;
  - közterületnévnél a forrásban megadott környék közepe, ha van; különben a hasonló nevű létező utcák közepe;
  - ha egyik sincs, nincs pont: a feladat a lista végére kerül, de elvégezhető.

Kimenet: <adattár>/api/v1/feladatok.json. A vonalak OpenStreetMap-adatból (ODbL), a tételek a saját feldolgozásunkból.
"""
import datetime
import logging

from .common import SITE_API, read_json, write_json

KIMENET = "feladatok.json"
log = logging.getLogger(__name__)


def _pontok(geom: dict) -> list[list[float]]:
    """Egy GeoJSON-geometria összes pontja ([hosszúság, szélesség])."""
    t, c = geom.get("type"), geom.get("coordinates") or []
    if t == "Point":
        return [c]
    if t in ("LineString", "MultiPoint"):
        return list(c)
    if t in ("MultiLineString", "Polygon"):
        return [p for r in c for p in r]
    if t == "MultiPolygon":
        return [p for poly in c for r in poly for p in r]
    return []


def kozep(geometriak: list[dict]) -> list[float] | None:
    """A geometriák pontjainak átlaga [szélesség, hosszúság] alakban (a Leaflet és a GPS sorrendje), 6 tizedesre."""
    p = [q for g in geometriak for q in _pontok(g) if len(q) >= 2]
    if not p:
        return None
    return [round(sum(q[1] for q in p) / len(p), 6), round(sum(q[0] for q in p) / len(p), 6)]


def _kerekit(geom: dict, tizedes: int = 5) -> dict:
    """A koordináták 5 tizedesre (kb. 1 m): a telefonra kevesebb adat megy."""
    def r(x):
        return [r(y) for y in x] if isinstance(x, list) and x and isinstance(x[0], list) else [round(v, tizedes) for v in x]
    return {"type": geom["type"], "coordinates": r(geom["coordinates"])}


def parkolasi_feladat(t: dict) -> dict:
    jeloltek = t.get("jeloltek") or []
    fo = [j["geometry"] for j in jeloltek if j.get("properties", {}).get("tipus") == "fo"]
    lehetosegek = [j["properties"]["cim"] for j in jeloltek if j.get("properties", {}).get("tipus") != "hatar"]
    return {
        "id": t["id"], "tipus": "parkolas", "cim": t.get("cim", t["id"]),
        "hol": f"{t.get('rendelet', '')} parkolási rendelet, 1. melléklet: {', '.join(t.get('sorok', []))}".strip(),
        "forrasok": [], "kerdes": t.get("kerdes", ""), "valaszkerdes": "Melyik a jó?",
        "lehetosegek": lehetosegek + ["Egyik sem", "Nem tudom"],
        "pont": kozep(fo or [j["geometry"] for j in jeloltek]),
        "jeloltek": [{"type": "Feature", "properties": {"cim": j["properties"].get("cim", ""), "tipus": j["properties"].get("tipus", "")},
                      "geometry": _kerekit(j["geometry"])} for j in jeloltek],
    }


def nev_feladat(t: dict, utcak: dict[str, list[dict]]) -> dict:
    jeloltek = list(dict.fromkeys(j for j in [t.get("nev"), *(t.get("jeloltek") or [])] if j))
    if jeloltek:
        kerdes = (f"Pontosan ilyen nevű szentendrei közterületet nem ismerünk. Valószínűleg elírás vagy más névalak; a "
                  f"hozzá legközelebb álló létező {'nevek' if len(jeloltek) > 1 else 'név'}: {', '.join(jeloltek)}. "
                  "Melyikről lehet szó?")
    else:
        kerdes = "Ilyen nevű szentendrei közterületet nem ismerünk, és hasonlót sem találtunk. Létezik ilyen hely?"
    vonalak = [{"type": "Feature", "properties": {"cim": n, "tipus": "alt"}, "geometry": _kerekit(g)}
               for n in jeloltek for g in utcak.get(n.lower(), [])]
    k = t.get("kozep")
    return {
        "id": t["id"], "tipus": "nev", "cim": f"„{t.get('eredeti', t['id'])}”",
        "hol": "; ".join(h.get("forras", "") for h in t.get("forrasok", [])[:1]) + (
            f" (és még {len(t['forrasok']) - 1} helyen)" if len(t.get("forrasok", [])) > 1 else ""),
        "forrasok": [{"forras": h.get("forras", ""), "url": h.get("url", "")} for h in t.get("forrasok", [])],
        "kerdes": kerdes, "valaszkerdes": "Mit tud róla?",
        "lehetosegek": [f"{j}: erről van szó" for j in jeloltek] + [
            "Létező közterület, pontosan így hívják", "Nem közterület (pl. dűlő, városrész, terület neve)", "Nem tudom"],
        "pont": [round(k[0], 6), round(k[1], 6)] if k else kozep([v["geometry"] for v in vonalak]),
        "kornyek": [round(k[0], 6), round(k[1], 6)] if k else None,  # a forrás szerinti környék (300 m-es kör)
        "jeloltek": vonalak,
    }


def osszeallit(zonak: dict | None, nevek: dict | None, terkepalap: dict | None) -> dict:
    utcak: dict[str, list[dict]] = {}
    for f in (terkepalap or {}).get("features", []):
        if f.get("properties", {}).get("f") == "utca" and f["properties"].get("n"):
            utcak.setdefault(f["properties"]["n"].lower(), []).append(f["geometry"])
    feladatok = [parkolasi_feladat(t) for t in (zonak or {}).get("javitas", []) if t.get("id")]
    feladatok += [nev_feladat(t, utcak) for t in (nevek or {}).get("tetelek", []) if t.get("id") and not t.get("biztos")]
    return {
        "leiras": "Javítási feladatok a szentendrei.hu térképeihez és közterületneveihez, kártyánként. A beküldés: "
                  "POST /api/v1/javaslat, a feladat azonosítójával. A pont [szélesség, hosszúság]: a feladat helye, "
                  "amelyből a telefon a legközelebbit ajánlja.",
        "licenc": "A vonalak: © OpenStreetMap-közreműködők, ODbL 1.0. A tételek: szentendrei.hu, CC BY 4.0.",
        "osszes": len(feladatok),
        "forrasok_elerhetok": {"parkolas": zonak is not None, "kozteruletnevek": nevek is not None},
        "feladatok": feladatok,
    }


def run() -> dict:
    zonak = read_json(SITE_API / "parkolasi-zonak.json")
    nevek = read_json(SITE_API / "kozterulet-nevek.json")
    adat = osszeallit(zonak, nevek, read_json(SITE_API / "terkepalap.json"))
    regi = read_json(SITE_API / KIMENET) or {}
    adat["frissitve"] = regi.get("frissitve") if {k: v for k, v in regi.items() if k != "frissitve"} == adat else \
        datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    valtozott = write_json(SITE_API / KIMENET, adat, tomor=True)
    pont_nelkul = sum(1 for f in adat["feladatok"] if not f["pont"])
    log.info("Javítási feladatok: %d (pont nélkül: %d)%s", adat["osszes"], pont_nelkul, ", változott" if valtozott else "")
    return {"feladatok": adat["osszes"], "pont_nelkul": pont_nelkul, "valtozott": valtozott}


if __name__ == "__main__":
    from .common import setup_logging
    setup_logging()
    print(run())
