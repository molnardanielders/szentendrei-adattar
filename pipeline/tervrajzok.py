# SPDX-License-Identifier: EUPL-1.2
"""Tervrajz- és térképfájlok leltára és archiválása (DWG, DXF, DGN, shapefile, KML/KMZ, GPX, GeoJSON).

1. Leltár: feltérképezzük, hol vannak ilyen fájlok, és mindegyiket külön fájlként is archiváljuk, a forrással, a
   fájlnévvel, a mérettel és a lenyomattal.
2. Feldolgozás (DWG és DXF), mert előre nem tudjuk, mire lesz szükség, mindhárom nyílt formátumba:
   – DXF: a DWG-ből a LibreDWG `dwg2dxf` programjával (GNU, GPL-3.0; külön programként hívjuk). A DXF dokumentált,
     nyílt formátum; böngészőben is megjeleníthető;
   – SVG: előnézeti rajz (ezdxf, MIT);
   – GeoJSON: ha a rajz EOV-koordinátákban van (EPSG:23700), WGS84-re számolva, rétegenként: térképre tehető;
   – a feliratok szövege a dokumentum szövegeként kereshető.
   A kimenetek a lenyomat szerint nevezve: /api/v1/tervrajzok/<lenyomat>.{dxf,svg,geojson}.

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
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from . import archiv, epites
import logging

logging.getLogger("ezdxf").setLevel(logging.WARNING)  # az ezdxf INFO-sorai (pl. „creating ACAD_COLOR dictionary”) zajok
from .common import ADATOK, SITE_API, log, read_json, setup_logging, write_json
from .ulesanyagok import GYUJTEMENYEK
from .ulesdokumentumok import KibontasiHiba, MAX_KIBONTOTT

KIMENET = ADATOK / "tervrajzok"
NYILVANOS = SITE_API / "tervrajzok.json"
KONVERTALT = SITE_API / "tervrajzok"  # a nyilvános DXF, SVG és GeoJSON
# A feldolgozó változata: ha nő, minden rajzot újra feldolgozunk (pl. jobb SVG vagy új kimenet).
FELDOLGOZO_VERZIO = 3  # 2: az előnézet lapmérete és kivágása a rajz kiterjedéséből, kitöltés körvonallal;
# 3: a feliratok „\U+00E1” kódjai betűként
DWG2DXF = os.environ.get("SZENTENDREI_DWG2DXF") or shutil.which("dwg2dxf")
KONVERTALAS_IDO = 300  # másodperc fájlonként
# Az EOV-koordináták tartománya (Y: kelet, X: észak, méterben); ha a rajz ebbe esik, térképre tehető.
EOV_Y, EOV_X = (400_000, 950_000), (30_000, 370_000)
SZOVEG_TIPUSOK = "TEXT MTEXT ATTRIB ATTDEF"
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


def dxf_dwgbol(dwg: Path, dxf: Path) -> str | None:
    """DWG → DXF a LibreDWG-vel; hiba esetén a hiba oka."""
    if not DWG2DXF:
        return "nincs telepítve a dwg2dxf (LibreDWG) a szerveren"
    try:
        p = subprocess.run([DWG2DXF, "-y", "-o", str(dxf), str(dwg)], capture_output=True, text=True,
                           timeout=KONVERTALAS_IDO)
    except subprocess.TimeoutExpired:
        return f"a konvertálás {KONVERTALAS_IDO} másodperc alatt nem készült el"
    if not dxf.exists() or dxf.stat().st_size == 0:
        return f"a dwg2dxf nem készített DXF-et: {(p.stderr or p.stdout).strip()[-200:]}"
    return None


EOV_ARANY = 0.9  # ennyi elemnek kell EOV-tartományba esnie (egy-egy elkóborolt elem, pl. a 0,0-ban, ne rontsa el)


def _eov_pont(x: float, y: float) -> bool:
    return EOV_Y[0] <= x <= EOV_Y[1] and EOV_X[0] <= y <= EOV_X[1]


def _eov_elemek(msp) -> tuple[bool, set]:
    """(EOV-e a rajz, az EOV-tartományba eső elemek azonosítói): elemenként a befoglaló téglalap közepe szerint."""
    from ezdxf import bbox
    benne, osszes = set(), 0
    for e in msp:
        try:
            b = bbox.extents([e])
        except Exception:  # noqa: BLE001
            continue
        if not b.has_data:
            continue
        osszes += 1
        if _eov_pont(b.center.x, b.center.y) and _eov_pont(b.extmin.x, b.extmin.y) and _eov_pont(b.extmax.x, b.extmax.y):
            benne.add(e.dxf.handle)
    return bool(osszes) and len(benne) >= EOV_ARANY * osszes, benne


def _wgs84(geometria: dict, atvalto) -> dict:
    """GeoJSON-geometria koordinátái EOV-ból WGS84-be (egymásba ágyazott listák)."""
    def at(k):
        if k and isinstance(k[0], (int, float)):
            lon, lat = atvalto.transform(k[0], k[1])
            return [round(lon, 7), round(lat, 7)]
        return [at(x) for x in k]
    if geometria["type"] == "GeometryCollection":
        return {**geometria, "geometries": [_wgs84(g, atvalto) for g in geometria["geometries"]]}
    return {**geometria, "coordinates": at(geometria["coordinates"])}


LAP_SZELESSEG = 420  # mm (A3)
LAP_MAGASSAG = (100, 840)  # mm: a nagyon lapos vagy nagyon magas rajz se legyen használhatatlan


def _keret(msp, csak: set | None = None):
    """Az előnézet kivágása: a rajz kiterjedése az ezdxf megbízható számításával (a rajzoló a feliratos blokkokra
    rossz kiterjedést adhat, és akkor a rajz egy pontba zsugorodik). Visszaad: (BoundingBox2d vagy None, lapmagasság)."""
    from ezdxf import bbox
    from ezdxf.math import BoundingBox2d
    elemek = [e for e in msp if csak is None or e.dxf.handle in csak]
    hatar = bbox.extents(elemek)
    if not hatar.has_data or hatar.size.x <= 0:
        return None, 297
    m = LAP_SZELESSEG * hatar.size.y / hatar.size.x
    keret = BoundingBox2d([(hatar.extmin.x, hatar.extmin.y), (hatar.extmax.x, hatar.extmax.y)])
    return keret, round(min(max(m, LAP_MAGASSAG[0]), LAP_MAGASSAG[1]), 1)


def _unicode_feliratok(doc) -> int:
    """A feliratokban a DXF-féle „\\U+00E1” kódokat betűvé alakítja (a LibreDWG így írja a nem angol betűket, és az
    ezdxf nem fejti vissza), a modelltérben és a blokkokban (a rajzhoz és a kereséshez). Visszaad: hány felirat volt."""
    from ezdxf.lldxf.encoding import decode_dxf_unicode, has_dxf_unicode
    db = 0
    for blokk in doc.blocks:  # a modelltér is blokk
        for e in blokk:
            elemek = [e, *getattr(e, "attribs", [])]
            for x in elemek:
                if x.dxftype() == "MTEXT" and has_dxf_unicode(x.text):
                    x.text = decode_dxf_unicode(x.text)
                    db += 1
                elif x.dxftype() in ("TEXT", "ATTRIB", "ATTDEF") and has_dxf_unicode(x.dxf.text):
                    x.dxf.text = decode_dxf_unicode(x.dxf.text)
                    db += 1
    return db


def dxf_feldolgozas(dxf: Path, svg_cel: Path, geojson_cel: Path) -> dict:
    """DXF → SVG, GeoJSON (ha EOV) és a feliratok. Visszaad: {feliratok, retegek, entitasok, eov, svg, geojson}."""
    import ezdxf
    from ezdxf import bbox
    from ezdxf.addons import geo
    from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, HatchPolicy

    doc = ezdxf.readfile(str(dxf))
    _unicode_feliratok(doc)
    msp = doc.modelspace()
    feliratok = []
    for e in msp.query(SZOVEG_TIPUSOK):
        try:
            sz = e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text
        except Exception:  # noqa: BLE001 – egy hibás felirat ne állítsa meg
            continue
        sz = " ".join(str(sz).split())
        if sz and sz not in feliratok:
            feliratok.append(sz)
    for blokk in msp.query("INSERT"):  # a blokkok attribútumai (pl. helyrajzi szám)
        for a in getattr(blokk, "attribs", []):
            sz = " ".join(str(a.dxf.text).split())
            if sz and sz not in feliratok:
                feliratok.append(sz)
    ki = {"feliratok": feliratok, "retegek": sorted(l.dxf.name for l in doc.layers), "entitasok": len(msp),
          "eov": False, "svg": False, "geojson": False}
    hatar = bbox.extents(msp)
    ki["kiterjedes"] = [[round(hatar.extmin.x, 3), round(hatar.extmin.y, 3)],
                        [round(hatar.extmax.x, 3), round(hatar.extmax.y, 3)]] if hatar.has_data else None
    eov, eov_elemek = _eov_elemek(msp)
    hatter = svg.SVGBackend()
    # EOV-rajznál a kilógó elemek (pl. a 0,0-ban) nélkül, hogy az előnézet a lényeget mutassa
    szuro = (lambda e: e.dxf.handle in eov_elemek) if eov else None
    # „Fekete-fehér nyomat”: fehér háttér, minden vonal fekete (a CAD-színek, pl. sárga, fehéren olvashatatlanok);
    # az eredeti színek a DXF-ben és az eredeti fájlban megvannak
    # (a kitöltés körvonallal: feketén tömör foltok lennének)
    beallitas = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK,
                              hatch_policy=HatchPolicy.SHOW_OUTLINE)
    Frontend(RenderContext(doc), hatter, config=beallitas).draw_layout(msp, filter_func=szuro)
    # A3 szélességű lapra illesztve, a magasság a rajz arányából (a rajzegység nem mm: egy EOV-rajz kilométeres, egy
    # alaprajz milliméteres; az ezdxf automatikus lapmagassága rajzegységben számolna)
    keret, magassag = _keret(msp, eov_elemek if eov else None)
    svg_cel.write_text(hatter.get_string(layout.Page(LAP_SZELESSEG, magassag, layout.Units.mm,
                                                     margins=layout.Margins.all(5)),
                                         settings=layout.Settings(fit_page=True), render_box=keret), encoding="utf-8")
    ki["svg"] = True
    if eov:
        from pyproj import Transformer
        atvalto = Transformer.from_crs(23700, 4326, always_xy=True)
        elemek = []
        for e in msp:
            if e.dxf.handle not in eov_elemek:
                continue  # kilógó elem (pl. a 0,0-ban): a rajzon ott van, a térképre nem tehető
            try:
                if e.dxftype() in ("TEXT", "MTEXT"):  # felirat: pont a beszúrási helyén, a szöveggel
                    g = {"type": "Point", "coordinates": [e.dxf.insert.x, e.dxf.insert.y]}
                else:
                    g = geo.proxy(e).__geo_interface__
            except Exception:  # noqa: BLE001 – a térképre nem tehető elem (pl. 3D test) kimarad, a rajzon ott van
                continue
            tul = {"reteg": e.dxf.layer, "tipus": e.dxftype()}
            if e.dxftype() in ("TEXT", "MTEXT"):
                tul["szoveg"] = " ".join((e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text).split())
            elemek.append({"type": "Feature", "geometry": _wgs84(g, atvalto), "properties": tul})
        geojson_cel.write_text(json.dumps({"type": "FeatureCollection", "name": dxf.stem, "features": elemek},
                                          ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        ki.update(eov=True, geojson=True, terkepelemek=len(elemek))
    return ki


def feldolgoz(t: dict) -> dict:
    """Egy DWG- vagy DXF-tétel feldolgozása (a lenyomat szerinti nyilvános fájlokba). Visszaad: a feldolgozás adatai."""
    nev = t["sha256"][:16]
    KONVERTALT.mkdir(parents=True, exist_ok=True)
    forras = archiv.ARCHIV / t["archiv"]
    dxf = KONVERTALT / f"{nev}.dxf"
    eredmeny = {"verzio": FELDOLGOZO_VERZIO, "sha256": t["sha256"], "nev": nev,
                "datum": datetime.date.today().isoformat()}
    with tempfile.TemporaryDirectory(prefix="tervrajz-") as d:
        if t["formatum"] == "DWG":
            ideiglenes = Path(d) / "rajz.dxf"
            hiba = dxf_dwgbol(forras, ideiglenes)
            if hiba:
                return {**eredmeny, "hiba": hiba}
            shutil.move(ideiglenes, dxf)
        else:
            shutil.copyfile(forras, dxf)
    eredmeny["dxf"] = True
    try:
        ki = dxf_feldolgozas(dxf, KONVERTALT / f"{nev}.svg", KONVERTALT / f"{nev}.geojson")
    except Exception as e:  # noqa: BLE001 – a DXF megvan; az SVG/GeoJSON hibáját rögzítjük
        return {**eredmeny, "hiba": f"a DXF nem dolgozható fel: {type(e).__name__}: {str(e)[:150]}"}
    return {**eredmeny, **ki}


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
    rejtett = read_json(epites.REJTETT, {})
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
        if epites.rejtve({"tipus": "ulesanyag", **d}, rejtett):  # elrejtett vagy érzékeny épület (óvoda, iskola …) tervrajza: nem tesszük közzé
            t["nem_kozzetett"] = ("biztonsági szempontból érzékeny épület tervrajza" if epites.erzekeny_tervrajz(d)
                                  else (rejtett.get(d["id"]) or {}).get("ok") or "elrejtve")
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

    # 3. Feldolgozás: DWG és DXF → DXF, SVG, GeoJSON, feliratok (lenyomatonként egyszer; újra, ha a feldolgozó nőtt).
    kesz: dict[str, dict] = {}
    for t in leltar:
        k = regi.get(t["id"], {}).get("feldolgozas")
        if k and k.get("sha256") == t.get("sha256") and k.get("verzio") == FELDOLGOZO_VERZIO and \
                (KONVERTALT / f"{k['nev']}.dxf").exists():
            kesz.setdefault(t["sha256"], k)
    feldolgozva, feldolgozasi_hibak = 0, []
    # A nem közzétett rajzok nyilvános fájljai (ha korábban elkészültek) törlődnek, hacsak egy közzétett tétel nem
    # ugyanaz a fájl. Az eredeti az archívumban megmarad.
    kozzetett_sha = {t.get("sha256") for t in leltar if not t.get("nem_kozzetett")}
    for t in leltar:
        if t.get("nem_kozzetett") and t.get("sha256") and t["sha256"] not in kozzetett_sha:
            for kit in ("dxf", "svg", "geojson"):
                (KONVERTALT / f"{t['sha256'][:16]}.{kit}").unlink(missing_ok=True)
    for t in leltar:
        if t["formatum"] not in ("DWG", "DXF") or not t.get("archiv") or t.get("nem_kozzetett"):
            continue
        if t["sha256"] not in kesz:
            kesz[t["sha256"]] = feldolgoz(t)
            feldolgozva += 1
        t["feldolgozas"] = k = kesz[t["sha256"]]
        if k.get("hiba"):
            feldolgozasi_hibak.append(f"{t['fajlnev']}: {k['hiba']}")
        elif t.get("dokumentum") and k.get("feliratok"):  # a feliratok a dokumentum szövegeként kereshetők
            txt = ADATOK / "szoveg" / f"{t['dokumentum']}.txt"
            szoveg = "\n".join(k["feliratok"]) + "\n"
            if not txt.exists() or txt.read_text(encoding="utf-8") != szoveg:
                txt.parent.mkdir(parents=True, exist_ok=True)
                txt.write_text(szoveg, encoding="utf-8")

    leltar.sort(key=lambda t: (t["datum"] or "", t["id"]), reverse=True)
    write_json(KIMENET / "leltar.json", leltar)
    kozzetett = [t for t in leltar if not t.get("nem_kozzetett")]
    nyilvanos = [{k: t[k] for k in ("id", "forras", "formatum", "csoport", "fajlnev", "belso_ut", "url", "dokumentum",
                                    "cim", "datum", "meret", "dwg_verzio", "sha256", "hiba", "forrasbol_eltunt")
                  if t.get(k)} for t in kozzetett]
    for n, t in zip(nyilvanos, kozzetett):
        k = t.get("feldolgozas") or {}
        for kit in ("dxf", "svg", "geojson"):
            if k.get(kit):
                n[kit] = f"/api/v1/tervrajzok/{k['nev']}.{kit}"
        if k.get("hiba"):
            n["feldolgozasi_hiba"] = k["hiba"]
        if k.get("retegek"):
            n["retegek"], n["feliratok_szama"], n["eov"] = k["retegek"], len(k.get("feliratok", [])), k.get("eov", False)
    formak: dict[str, int] = {}
    for t in leltar:
        formak[t["formatum"]] = formak.get(t["formatum"], 0) + 1
    osszesito = {"fajlok": len(leltar), "formatumok": formak, "archivalva": sum(1 for t in leltar if t.get("archiv")),
                 "uj_archivalt": uj, "hibas": len(hibak), "hibak": hibak[:20],
                 "uj_fajl": [t["fajlnev"] for t in leltar if t["id"] not in regi], "feldolgozva": feldolgozva,
                 "feldolgozasi_hibak": feldolgozasi_hibak[:20],
                 "terkepre_teheto": sum(1 for t in leltar if (t.get("feldolgozas") or {}).get("geojson")),
                 "nem_kozzetett": sum(1 for t in leltar if t.get("nem_kozzetett"))}
    # A forrásfigyelő ezeket a riasztólevélbe teszi (pipeline/forrasfigyelo.py).
    osszesito["gondok"] = ({"tervrajz:hiba": f"{len(hibak)} tervrajz- vagy térképfájl nem archiválható külön, pl. "
                                             f"{'; '.join(hibak[:3])}. A lista: python -m pipeline.tervrajzok --lista"}
                           if hibak else {})
    if feldolgozasi_hibak:
        osszesito["gondok"]["tervrajz:feldolgozas"] = (
            f"{len(feldolgozasi_hibak)} tervrajz nem alakítható át (DXF, SVG, GeoJSON), pl. "
            f"{'; '.join(feldolgozasi_hibak[:3])}. Az eredeti archiválva. A lista: python -m pipeline.tervrajzok --lista")
    osszesito["esemenyek"] = ([f"Új tervrajz- vagy térképfájl a forrásokban ({len(osszesito['uj_fajl'])}): "
                               f"{', '.join(osszesito['uj_fajl'][:5])}"] if osszesito["uj_fajl"] and regi else [])
    uj_rejtett = [t["fajlnev"] for t in leltar if t.get("nem_kozzetett") and not regi.get(t["id"], {}).get("nem_kozzetett")]
    if uj_rejtett:
        osszesito["esemenyek"].append(
            f"Nem tettük közzé ({len(uj_rejtett)}, biztonsági szempontból érzékeny épület tervrajza vagy elrejtve): "
            f"{', '.join(uj_rejtett[:5])}. Az eredeti archiválva; ellenőrizd, és ha kell, rejtsd el a teljes "
            f"tervdokumentációt: python -m pipeline.rejtes elrejt-minta \"<mappa>\"")
    write_json(NYILVANOS, {"leiras": "Tervrajz- és térképfájlok (DWG, DXF, shapefile …) a forrásokban; a szentendrei.hu "
                                     "archívumában külön is megőrizve. A DWG- és DXF-rajzok nyílt formátumban is: DXF, SVG "
                                     "előnézet, és ha EOV-koordinátákban vannak, WGS84 GeoJSON (térképre tehető).",
                           "osszesito": {k: osszesito[k] for k in ("fajlok", "formatumok", "archivalva", "hibas",
                                                                   "terkepre_teheto", "nem_kozzetett")},
                           "fajlok": nyilvanos})
    log.info("Tervrajzok: %d fájl (%s), %d archiválva, %d új, %d hibás; %d feldolgozva most, %d térképre tehető, "
             "%d nem alakítható át", len(leltar), ", ".join(f"{k}: {v}" for k, v in sorted(formak.items())),
             osszesito["archivalva"], uj, len(hibak), feldolgozva, osszesito["terkepre_teheto"], len(feldolgozasi_hibak))
    return osszesito


if __name__ == "__main__":
    setup_logging()
    eredmeny = run()
    print({k: v for k, v in eredmeny.items() if k != "uj_fajl"})
    if "--lista" in sys.argv:
        for t in read_json(KIMENET / "leltar.json", []):
            k = t.get("feldolgozas") or {}
            print(t["formatum"], t.get("dwg_verzio", ""), t.get("meret", ""), t["fajlnev"], "|", t["cim"], "|",
                  t.get("hiba", ""), "|", k.get("hiba") or (f"{k.get('entitasok')} elem, {len(k.get('feliratok', []))} "
                  f"felirat, {len(k.get('retegek', []))} réteg, EOV: {'igen' if k.get('eov') else 'nem'}" if k else ""))
