# SPDX-License-Identifier: EUPL-1.2
"""A javítási feladatok listája (pipeline/feladatok.py) és a szentendrei API webapp (/app/) statikus fájljai."""
import json
import pathlib

from pipeline import feladatok

ROOT = pathlib.Path(__file__).resolve().parents[1]

ZONAK = {"javitas": [
    {"id": "postas", "cim": "Postás parkoló", "rendelet": "31/2026.", "sorok": ["86. sor"], "kerdes": "Jó így?",
     "jeloltek": [
         {"type": "Feature", "properties": {"cim": "Duna korzó déli része", "tipus": "fo"},
          "geometry": {"type": "LineString", "coordinates": [[19.0790, 47.6600], [19.0800, 47.6610]]}},
         {"type": "Feature", "properties": {"cim": "Strand utca", "tipus": "hatar"},
          "geometry": {"type": "LineString", "coordinates": [[19.0700, 47.6500], [19.0710, 47.6510]]}}]},
    {"id": "jeloltek-nelkul", "cim": "Ismeretlen szakasz", "rendelet": "31/2026.", "sorok": ["3. sor"], "kerdes": "Hol van?",
     "jeloltek": []}]}
NEVEK = {"tetelek": [
    {"id": "nev-cinke-koz", "eredeti": "Cinke köz", "nev": "Csipke köz", "biztos": False, "jeloltek": ["Csipke köz"],
     "kozep": None, "forrasok": [{"forras": "hulladéknaptár", "url": "https://pelda.hu/n.pdf"},
                                 {"forras": "városi dokumentum", "url": "/dokumentum/x"}]},
    {"id": "nev-korzetes", "eredeti": "Felhő köz", "nev": None, "biztos": False, "jeloltek": [], "kozep": [47.67, 19.08],
     "forrasok": [{"forras": "hulladéknaptár, H2 körzet"}]},
    {"id": "nev-biztos", "eredeti": "Barackis köz", "nev": "Barackos köz", "biztos": True},
    {"eredeti": "azonosító nélkül", "biztos": False}]}
TERKEPALAP = {"features": [
    {"properties": {"f": "utca", "n": "Csipke köz"}, "geometry": {"type": "LineString", "coordinates": [[19.0612345, 47.6712345], [19.0632345, 47.6732345]]}},
    {"properties": {"f": "epulet"}, "geometry": {"type": "Polygon", "coordinates": [[[19, 47], [19.1, 47], [19, 47.1], [19, 47]]]}}]}


def test_osszeallit_kartyak_es_pontok():
    a = feladatok.osszeallit(ZONAK, NEVEK, TERKEPALAP)
    ids = [f["id"] for f in a["feladatok"]]
    assert ids == ["postas", "jeloltek-nelkul", "nev-cinke-koz", "nev-korzetes"]  # a biztos és az azonosító nélküli nem
    assert a["osszes"] == 4
    p = a["feladatok"][0]
    assert p["pont"] == [47.6605, 19.0795]  # a fő jelölt közepe, a határ nem számít bele
    assert p["lehetosegek"] == ["Duna korzó déli része", "Egyik sem", "Nem tudom"]  # a határ nem választható
    assert "31/2026. parkolási rendelet, 1. melléklet: 86. sor" == p["hol"]
    assert a["feladatok"][1]["pont"] is None  # nincs hely: a lista végén, de elvégezhető
    n = a["feladatok"][2]
    assert n["cim"] == "„Cinke köz”" and n["kornyek"] is None
    assert n["lehetosegek"][0] == "Csipke köz: erről van szó" and n["lehetosegek"][-1] == "Nem tudom"
    assert n["pont"] == [47.67223, 19.06223]  # a hasonló nevű létező utca közepe (a kerekített vonalból)
    assert n["jeloltek"][0]["geometry"]["coordinates"][0] == [19.06123, 47.67123]  # 5 tizedesre kerekítve
    assert n["hol"] == "hulladéknaptár (és még 1 helyen)" and len(n["forrasok"]) == 2
    k = a["feladatok"][3]
    assert k["pont"] == k["kornyek"] == [47.67, 19.08] and "hasonlót sem találtunk" in k["kerdes"]


def test_hianyzo_forras_nem_allitja_meg():
    a = feladatok.osszeallit(None, NEVEK, None)
    assert a["forrasok_elerhetok"] == {"parkolas": False, "kozteruletnevek": True}
    assert [f["id"] for f in a["feladatok"]] == ["nev-cinke-koz", "nev-korzetes"]
    assert a["feladatok"][0]["pont"] is None  # térképalap nélkül nincs utcaközép


def test_run_csak_valtozasnal_ir(tmp_path, monkeypatch):
    monkeypatch.setattr(feladatok, "SITE_API", tmp_path)
    (tmp_path / "parkolasi-zonak.json").write_text(json.dumps(ZONAK), encoding="utf-8")
    (tmp_path / "kozterulet-nevek.json").write_text(json.dumps(NEVEK), encoding="utf-8")
    elso = feladatok.run()
    assert elso == {"feladatok": 4, "pont_nelkul": 2, "valtozott": True}
    ido = json.loads((tmp_path / "feladatok.json").read_text(encoding="utf-8"))["frissitve"]
    assert feladatok.run()["valtozott"] is False  # ugyanaz az adat: a frissítés ideje sem változik
    assert json.loads((tmp_path / "feladatok.json").read_text(encoding="utf-8"))["frissitve"] == ido


def test_webapp_fajlok():
    app = ROOT / "site" / "app"
    m = json.loads((app / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["name"] == "szentendrei API" and m["start_url"] == m["scope"] == "/app/" and m["display"] == "standalone"
    for i in m["icons"]:
        assert (ROOT / "site" / i["src"].lstrip("/")).exists()
    html = (app / "index.html").read_text(encoding="utf-8")
    assert "Nem az önkormányzat" in html and 'name="robots" content="noindex"' in html
    assert "<script>" not in html and "style=" not in html  # a CSP nem enged beágyazott szkriptet és stílust
    sw = (app / "sw.js").read_text(encoding="utf-8")
    for u in json.loads("[" + sw.split("const HEJ = [", 1)[1].split("];", 1)[0].rstrip().rstrip(",") + "]"):
        assert (ROOT / "site" / (u.lstrip("/") or "index.html")).exists() or u == "/app/", u
    js = (app / "javito.js").read_text(encoding="utf-8")
    assert 'honnan: "app"' in js and "/api/v1/javaslat" in js and 'style="' not in js
