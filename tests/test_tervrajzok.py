# SPDX-License-Identifier: EUPL-1.2
"""A tervrajz- és térképfájlok leltárának tesztjei, hálózat nélkül."""
import io
import json
import zipfile

from pipeline import archiv, tervrajzok

DWG = b"AC1015" + b"\x00" * 200  # AutoCAD 2000 formátumú fájl eleje


def zip_bytes(fajlok: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nev, tartalom in fajlok.items():
            z.writestr(nev, tartalom)
    return b.getvalue()


def test_dwg_verzio():
    assert tervrajzok.dwg_verzio(b"AC1032....") == "AutoCAD 2018"
    assert tervrajzok.dwg_verzio(b"AC1099") == "ismeretlen (AC1099)"
    assert tervrajzok.dwg_verzio(b"%PDF-1.4") is None
    assert archiv.kiterjesztes(DWG) == ".dwg"


def test_leltar(tmp_path, monkeypatch):
    adatok, site = tmp_path / "adatok", tmp_path / "site"
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(tervrajzok, "ADATOK", adatok)
    monkeypatch.setattr(tervrajzok, "KIMENET", adatok / "tervrajzok")
    monkeypatch.setattr(tervrajzok, "NYILVANOS", site / "tervrajzok.json")
    monkeypatch.setattr(tervrajzok, "GYUJTEMENYEK", {"testuleti": {"nev": "Testületi ülések"}})
    # Egy ülésanyag-ZIP, benne egy ZIP, benne a tervrajz; és egy közvetlenül közzétett DXF.
    csomag = zip_bytes({"01_eloterjesztes.docx": b"PK", "tervek.zip": zip_bytes({"szabalyozasi_terv.dwg": DWG})})
    z = archiv.ment(csomag, azonosito="ulesanyag:z1", url="https://example.org/z1.zip")
    dxf = archiv.ment(b"0\nSECTION\n", azonosito="ulesanyag:d1", url="https://example.org/helyszinrajz.dxf")
    (adatok / "ulesanyagok").mkdir(parents=True)
    (adatok / "ulesanyagok" / "_allapot.json").write_text(json.dumps(
        {"z1": {"sha256": z["sha256"]}, "d1": {"sha256": dxf["sha256"]}}), encoding="utf-8")
    (adatok / "ulesdokumentumok").mkdir()
    (adatok / "ulesdokumentumok" / "testuleti.json").write_text(json.dumps([
        {"id": "z1-a", "fajl_id": "z1", "belso_ut": "tervek.zip/szabalyozasi_terv.dwg", "url": "https://example.org/z1.zip",
         "cim": "Testület, 2024-05-30 – szabalyozasi terv", "datum": "2024-05-30"},
        {"id": "z1-b", "fajl_id": "z1", "belso_ut": "01_eloterjesztes.docx", "url": "https://example.org/z1.zip",
         "cim": "Testület – előterjesztés", "datum": "2024-05-30"},
        {"id": "d1", "fajl_id": "d1", "belso_ut": "", "url": "https://example.org/helyszinrajz.dxf",
         "cim": "Testület – helyszínrajz", "datum": "2023-01-10"}]), encoding="utf-8")
    # Más forrásból archivált DWG (pl. egy határozat melléklete), régi „.bin” kiterjesztéssel.
    (tmp_path / "archiv" / "ab").mkdir(parents=True)
    masik = b"AC1018" + b"\x01" * 50
    import hashlib
    sha = hashlib.sha256(masik).hexdigest()
    (tmp_path / "archiv" / sha[:2]).mkdir(exist_ok=True)
    (tmp_path / "archiv" / sha[:2] / f"{sha}.bin").write_bytes(masik)
    with (tmp_path / "archiv" / "index.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"azonosito": "melleklet:x", "sha256": sha, "fajl": f"{sha[:2]}/{sha}.bin",
                            "meret": len(masik), "url": "https://example.org/x.dwg", "forras": "mellekletek"}) + "\n")
    archiv._index["utvonal"] = None  # az index újraolvasása

    e = tervrajzok.run()
    assert e["fajlok"] == 3 and e["formatumok"] == {"DWG": 2, "DXF": 1} and e["hibas"] == 0
    leltar = {t["id"]: t for t in json.loads((adatok / "tervrajzok" / "leltar.json").read_text(encoding="utf-8"))}
    dwg = leltar["z1-a"]
    assert dwg["dwg_verzio"] == "AutoCAD 2000" and dwg["meret"] == len(DWG)
    assert (archiv.ARCHIV / dwg["archiv"]).read_bytes() == DWG and dwg["archiv"].endswith(".dwg")  # külön archiválva
    assert leltar["d1"]["sha256"] == dxf["sha256"]  # közvetlen fájl: az ülésanyag archivált példánya
    assert any(t.get("dwg_verzio") == "AutoCAD 2004" and t["url"] == "https://example.org/x.dwg" for t in leltar.values())
    nyilv = json.loads((site / "tervrajzok.json").read_text(encoding="utf-8"))
    assert nyilv["osszesito"]["archivalva"] == 3 and not any("archiv" in t for t in nyilv["fajlok"])
    # Második futás: semmi új, a korábbi archív példányt használja.
    e2 = tervrajzok.run()
    assert e2["uj_archivalt"] == 0 and e2["uj_fajl"] == [] and not e2["esemenyek"]


def test_dxf_feldolgozas_eov_terkep(tmp_path, monkeypatch):
    import ezdxf
    monkeypatch.setattr(tervrajzok, "KONVERTALT", tmp_path / "ki")
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    doc = ezdxf.new("R2004")
    msp = doc.modelspace()
    doc.layers.add("SZABALYOZASI_VONAL")
    msp.add_lwpolyline([(650000, 256000), (650100, 256000), (650100, 256080)], dxfattribs={"layer": "SZABALYOZASI_VONAL"})
    msp.add_text("1234/5 hrsz", dxfattribs={"insert": (650050, 256040), "height": 2})
    for i in range(10):  # telekhatárok
        msp.add_line((650000 + 10 * i, 256100), (650000 + 10 * i, 256150), dxfattribs={"layer": "TELEKHATAR"})
    msp.add_mtext("Bükkös part\\Pszabályozási terv")  # a 0,0-ban: kilógó elem, a térképre nem kerül
    forras = tmp_path / "rajz.dxf"
    doc.saveas(forras)
    rek = archiv.ment(forras.read_bytes(), azonosito="ulesanyag:x")
    k = tervrajzok.feldolgoz({"formatum": "DXF", "sha256": rek["sha256"], "archiv": rek["fajl"]})
    assert not k.get("hiba") and k["eov"] and k["svg"] and k["geojson"]
    assert "1234/5 hrsz" in k["feliratok"] and any("Bükkös part" in f for f in k["feliratok"])
    assert "SZABALYOZASI_VONAL" in k["retegek"]
    gj = json.loads((tmp_path / "ki" / f"{k['nev']}.geojson").read_text(encoding="utf-8"))
    vonal = next(f for f in gj["features"] if f["properties"]["reteg"] == "SZABALYOZASI_VONAL")
    lon, lat = vonal["geometry"]["coordinates"][0]
    assert 19.0 < lon < 19.1 and 47.6 < lat < 47.7  # Szentendre környéke
    assert len(gj["features"]) == 12 and k["terkepelemek"] == 12  # a 0,0-beli felirat nélkül
    rajz = (tmp_path / "ki" / f"{k['nev']}.svg").read_text(encoding="utf-8")
    assert "<svg" in rajz[:200] and 'width="420mm"' in rajz  # A3 szélességre illesztve
    assert (tmp_path / "ki" / f"{k['nev']}.dxf").exists()


def test_nem_eov_rajz_nem_kerul_terkepre(tmp_path, monkeypatch):
    import ezdxf
    monkeypatch.setattr(tervrajzok, "KONVERTALT", tmp_path / "ki")
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    doc = ezdxf.new("R2004")
    doc.modelspace().add_line((0, 0), (12.5, 8))  # alaprajz méterben, helyi koordinátákban
    forras = tmp_path / "alaprajz.dxf"
    doc.saveas(forras)
    rek = archiv.ment(forras.read_bytes(), azonosito="ulesanyag:y")
    k = tervrajzok.feldolgoz({"formatum": "DXF", "sha256": rek["sha256"], "archiv": rek["fajl"]})
    assert k["svg"] and not k["eov"] and not k["geojson"]
    assert not (tmp_path / "ki" / f"{k['nev']}.geojson").exists()


def test_dwg_konverter_nelkul_okkal(tmp_path, monkeypatch):
    monkeypatch.setattr(tervrajzok, "DWG2DXF", None)
    assert "nincs telepítve" in tervrajzok.dxf_dwgbol(tmp_path / "a.dwg", tmp_path / "a.dxf")
