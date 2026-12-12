# SPDX-License-Identifier: EUPL-1.2
"""Tervrajz- és térképfájlok leltára és archiválása (DWG, DXF, DGN, shapefile, KML/KMZ, GPX, GeoJSON).

Az első lépés a feldolgozás előtt: feltérképezzük, hol vannak ilyen fájlok, és mindegyiket külön fájlként is
archiváljuk, a forrással, a fájlnévvel, a mérettel és a lenyomattal. A konvertálás (DXF, SVG, GeoJSON) a következő
lépés, a leltárra épül.

Honnan:
  1. az ülésanyagok (pipeline/ulesdokumentumok): a város fájlmegosztóján közvetlenül, vagy egy ZIP-ben (akár ZIP-ben lévő
     ZIP-ben) talált fájlok; a ZIP-ből kiolvassuk és külön archiváljuk őket;
  2. az archívum többi fájlja: ami a fájl eleje szerint DWG („AC10…”), de még nincs a leltárban (más forrásból jött).

Kimenet:
  <adattár>/tervrajzok/leltar.json       – a teljes leltár (lenyomattal, archív útvonallal)
  <site>/api/v1/tervrajzok.json          – a nyilvános leltár (forrás, fájlnév, formátum, verzió, méret, dokumentum)
Futtatás kézzel: python -m pipeline.tervrajzok
"""
import datetime
import sys
import zipfile
from pathlib import PurePosixPath

from . import archiv
from .common import ADATOK, SITE_API, log, read_json, setup_logging, write_json
from .ulesanyagok import GYUJTEMENYEK
from .ulesdokumentumok import KibontasiHiba, MAX_KIBONTOTT

KIMENET = ADATOK / "tervrajzok"
NYILVANOS = SITE_API / "tervrajzok.json"
# kiterjesztés → (formátum, csoport)
FORMATUMOK = {
    ".dwg": ("DWG", "tervrajz"), ".dxf": ("DXF", "tervrajz"), ".dwf": ("DWF", "tervrajz"), ".dgn": ("DGN", "tervrajz"),
    ".shp": ("Shapefile", "térkép"), ".shx": ("Shapefile (index)", "térkép"), ".dbf": ("Shapefile (adattábla)", "térkép"),
    ".prj": ("Shapefile (vetület)", "térkép"), ".kml": ("KML", "térkép"), ".kmz": ("KMZ", "térkép"),
    ".gpx": ("GPX", "térkép"), ".geojson": ("GeoJSON", "térkép"),
}
# A DWG-fájl első hat bájtja a formátum változata.
DWG_VERZIOK = {"AC1.50": "R2.05", "AC2.10": "R2.10", "AC1001": "R2.22", "AC1002": "R2.50", "AC1003": "R2.60",
               "AC1004": "R9", "AC1006": "R10", "AC1009": "R11/R12", "AC1012": "R13", "AC1014": "R14",
               "AC1015": "AutoCAD 2000", "AC1018": "AutoCAD 2004", "AC1021": "AutoCAD 2007",
               "AC1024": "AutoCAD 2010", "AC1027": "AutoCAD 2013", "AC1032": "AutoCAD 2018"}


def formatum(nev: str) -> tuple[str, str] | None:
    return FORMATUMOK.get(PurePosixPath(nev).suffix.lower())


def dwg_verzio(eleje: bytes) -> str | None:
    """A DWG változata a fájl eleje alapján („AC1015” → „AutoCAD 2000”); ha nem DWG, None."""
    kod = eleje[:6].decode("ascii", "replace")
    if not kod.startswith("AC"):
        return None
    return DWG_VERZIOK.get(kod, f"ismeretlen ({kod})")


def _zip_tag(ut, belso: str):
    """A ZIP (és a benne lévő ZIP-ek) belső útvonalán lévő fájl megnyitása: („a.zip/b.dwg”-szerű, „/”-rel tagolt út)."""
    reszek, z = belso.split("/"), zipfile.ZipFile(ut)
    i = 0
    while True:
        # a leghosszabb előtag, amely ennek a ZIP-nek a tagja
        for j in range(len(reszek), i, -1):
            nev = "/".join(reszek[i:j])
            try:
                info = _keres(z, nev)
            except KeyError:
                continue
            if j == len(reszek):
                return z, info
            belso_zip = zipfile.ZipFile(z.open(info))
            z, i = belso_zip, j
            break
        else:
            raise KeyError(belso)


def _keres(z: zipfile.ZipFile, nev: str) -> zipfile.ZipInfo:
    """A tag a ZIP-ben: a nyers név vagy a kódlap-javított név (ulesdokumentumok.zip_nev) szerint."""
    from .ulesdokumentumok import zip_nev
    for info in z.infolist():
        if info.filename == nev or zip_nev(info) == nev:
            return info
    raise KeyError(nev)


def _darabok(fajl, max_bajt: int):
    osszes = 0
    while darab := fajl.read(1 << 20):
        osszes += len(darab)
        if osszes > max_bajt:
            raise KibontasiHiba(f"nagyobb, mint {max_bajt / 1e9:g} GB – nem archiváltuk külön")
        yield darab


def ulesanyag_jeloltek() -> list[dict]:
    """Az ülésanyagok közül a tervrajz- és térképfájlok (a dokumentum adataival)."""
    ki = []
    for gyujtemeny in GYUJTEMENYEK:
        for d in read_json(ADATOK / "ulesdokumentumok" / f"{gyujtemeny}.json", []):
            nev = d.get("belso_ut") or PurePosixPath(d.get("url", "")).name
            if formatum(nev):
                ki.append({**d, "_nev": nev})
    return ki


def run() -> dict:
    KIMENET.mkdir(parents=True, exist_ok=True)
    regi = {t["id"]: t for t in read_json(KIMENET / "leltar.json", [])}
    archivalt = read_json(ADATOK / "ulesanyagok" / "_allapot.json", {})  # fájl-azonosító → {sha256, …}
    most = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    leltar, hibak, uj = [], [], 0
    for d in ulesanyag_jeloltek():
        fmt, csoport = formatum(d["_nev"])
        t = {"id": d["id"], "forras": "ülésanyag", "formatum": fmt, "csoport": csoport,
             "fajlnev": PurePosixPath(d["_nev"]).name, "belso_ut": d.get("belso_ut", ""), "url": d["url"],
             "dokumentum": d["id"], "cim": d["cim"], "datum": d.get("datum", ""),
             "elso_latva": regi.get(d["id"], {}).get("elso_latva", most)}
        if d.get("forrasbol_eltunt"):
            t["forrasbol_eltunt"] = d["forrasbol_eltunt"]
        korabbi = regi.get(d["id"], {})
        sha_zip = archivalt.get(d.get("fajl_id", ""), {}).get("sha256")
        ut = archiv.fajl(sha_zip) if sha_zip else None
        if korabbi.get("sha256") and korabbi.get("forras_sha256") == sha_zip and archiv.fajl(korabbi["sha256"]):
            t.update({k: korabbi[k] for k in ("sha256", "archiv", "meret", "forras_sha256") if k in korabbi})
            if "dwg_verzio" in korabbi:
                t["dwg_verzio"] = korabbi["dwg_verzio"]
        elif ut is None:
            t["hiba"] = "a forrásfájl még nincs letöltve (az ülésanyagok letöltése pótolja)"
        else:
            try:
                if t["belso_ut"]:
                    z, info = _zip_tag(ut, t["belso_ut"])
                    with z.open(info) as be:
                        rek = archiv.ment_folyamkent(_darabok(be, MAX_KIBONTOTT), azonosito=f"tervrajz:{d['id']}",
                                                     url=d["url"], forras="ulesanyag-zip",
                                                     kit=PurePosixPath(t["fajlnev"]).suffix.lower())
                else:
                    rek = {"sha256": sha_zip, "fajl": str(ut.relative_to(archiv.ARCHIV)), "meret": ut.stat().st_size,
                           "uj_valtozat": False}
                t.update(sha256=rek["sha256"], archiv=rek["fajl"], meret=rek["meret"], forras_sha256=sha_zip)
                uj += bool(rek.get("uj_valtozat"))
            except (KeyError, KibontasiHiba, zipfile.BadZipFile, OSError, EOFError, NotImplementedError,
                    RuntimeError) as e:
                t["hiba"] = f"nem olvasható ki: {type(e).__name__}: {str(e)[:120]}"
        if t.get("archiv") and fmt == "DWG" and "dwg_verzio" not in t:
            with open(archiv.ARCHIV / t["archiv"], "rb") as f:
                t["dwg_verzio"] = dwg_verzio(f.read(6)) or "nem DWG (a fájl eleje szerint)"
        if t.get("hiba"):
            hibak.append(f"{t['fajlnev']} ({t['cim']}): {t['hiba']}")
        leltar.append(t)

    # 2. Az archívum többi DWG-je (más forrásból), a fájl eleje szerint.
    ismert = {t.get("sha256") for t in leltar} | {t.get("forras_sha256") for t in leltar}
    for sor in archiv._betolt():
        if sor["sha256"] in ismert or sor.get("forras") == "ulesanyag-zip":
            continue
        hely = archiv.ARCHIV / sor["fajl"]
        if not hely.exists() or hely.suffix not in (".bin", ".dwg"):
            continue
        with open(hely, "rb") as f:
            verzio = dwg_verzio(f.read(6))
        if not verzio:
            continue
        ismert.add(sor["sha256"])
        nev = PurePosixPath(sor.get("url") or sor["azonosito"]).name
        leltar.append({"id": f"archiv-{sor['sha256'][:12]}", "forras": sor.get("forras") or "archívum",
                       "formatum": "DWG", "csoport": "tervrajz", "fajlnev": nev, "belso_ut": "", "url": sor.get("url", ""),
                       "dokumentum": "", "cim": sor["azonosito"], "datum": sor.get("letoltve", "")[:10],
                       "sha256": sor["sha256"], "archiv": sor["fajl"], "meret": sor["meret"], "dwg_verzio": verzio,
                       "elso_latva": regi.get(f"archiv-{sor['sha256'][:12]}", {}).get("elso_latva", most)})

    leltar.sort(key=lambda t: (t["datum"] or "", t["id"]), reverse=True)
    write_json(KIMENET / "leltar.json", leltar)
    nyilvanos = [{k: t[k] for k in ("id", "forras", "formatum", "csoport", "fajlnev", "belso_ut", "url", "dokumentum",
                                    "cim", "datum", "meret", "dwg_verzio", "sha256", "hiba", "forrasbol_eltunt")
                  if t.get(k)} for t in leltar]
    formak: dict[str, int] = {}
    for t in leltar:
        formak[t["formatum"]] = formak.get(t["formatum"], 0) + 1
    osszesito = {"fajlok": len(leltar), "formatumok": formak, "archivalva": sum(1 for t in leltar if t.get("archiv")),
                 "uj_archivalt": uj, "hibas": len(hibak), "hibak": hibak[:20],
                 "uj_fajl": [t["fajlnev"] for t in leltar if t["id"] not in regi]}
    # A forrásfigyelő ezeket a riasztólevélbe teszi (pipeline/forrasfigyelo.py).
    osszesito["gondok"] = ({"tervrajz:hiba": f"{len(hibak)} tervrajz- vagy térképfájl nem archiválható külön, pl. "
                                             f"{'; '.join(hibak[:3])}. A lista: python -m pipeline.tervrajzok --lista"}
                           if hibak else {})
    osszesito["esemenyek"] = ([f"Új tervrajz- vagy térképfájl a forrásokban ({len(osszesito['uj_fajl'])}): "
                               f"{', '.join(osszesito['uj_fajl'][:5])}"] if osszesito["uj_fajl"] and regi else [])
    write_json(NYILVANOS, {"leiras": "Tervrajz- és térképfájlok (DWG, DXF, shapefile …) a forrásokban; a szentendrei.hu "
                                     "archívumában külön is megőrizve. Feldolgozásuk (DXF, SVG, GeoJSON) készül.",
                           "osszesito": {k: osszesito[k] for k in ("fajlok", "formatumok", "archivalva", "hibas")},
                           "fajlok": nyilvanos})
    log.info("Tervrajzok: %d fájl (%s), %d archiválva, %d új, %d hibás", len(leltar),
             ", ".join(f"{k}: {v}" for k, v in sorted(formak.items())), osszesito["archivalva"], uj, len(hibak))
    return osszesito


if __name__ == "__main__":
    setup_logging()
    eredmeny = run()
    print({k: v for k, v in eredmeny.items() if k != "uj_fajl"})
    if "--lista" in sys.argv:
        for t in read_json(KIMENET / "leltar.json", []):
            print(t["formatum"], t.get("dwg_verzio", ""), t.get("meret", ""), t["fajlnev"], "|", t["cim"], "|",
                  t.get("hiba", ""))
