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
    masik = b"AC1018" + b"\x01" * 50
    import hashlib
    sha = hashlib.sha256(masik).hexdigest()
    (tmp_path / "archiv" / sha[:2]).mkdir(parents=True, exist_ok=True)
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


def test_dxf_unicode_feliratok(tmp_path):
    import ezdxf
    doc = ezdxf.new("R2004")
    msp = doc.modelspace()
    msp.add_text(r"megl\U+00E9v\U+0151 kapu")  # a LibreDWG így írja az ékezetes betűt a DXF-be
    msp.add_mtext(r"\U+00E1rt\U+00E9r")
    doc.saveas(tmp_path / "a.dxf")
    k = tervrajzok.dxf_feldolgozas(tmp_path / "a.dxf", tmp_path / "a.svg", tmp_path / "a.geojson")
    assert k["feliratok"] == ["meglévő kapu", "ártér"]


def test_erzekeny_epulet_tervrajza_nem_nyilvanos():
    from pipeline import epites
    ovi = {"id": "a", "tipus": "ulesanyag", "cim": "Testület – Izbeg ovi fszt 231010",
           "belso_ut": "20-hoz_mellekletek_izbegi_ovoda/TERVMELLEKLET/DWG/Izbeg_ovi_fszt_231010.dwg"}
    assert epites.erzekeny_tervrajz(ovi) and epites.rejtve(ovi, {})
    iskola = {**ovi, "belso_ut": "Móricz_Gimnázium/alaprajz.dxf", "cim": "alaprajz"}
    assert epites.erzekeny_tervrajz(iskola)
    kozmosdo = {**ovi, "belso_ut": "19_TOP_PLUSZ_kozmosdo/tervek/Magassági felmérés .dxf", "cim": "Magassági felmérés"}
    assert not epites.erzekeny_tervrajz(kozmosdo) and not epites.rejtve(kozmosdo, {})
    pdf = {**ovi, "belso_ut": "20-hoz_mellekletek_izbegi_ovoda/TERVMELLEKLET/alaprajz.pdf"}
    assert not epites.erzekeny_tervrajz(pdf)  # nem tervrajzfájl: ezt a mappára szóló minta rejti el
    assert epites.rejtve(pdf, {"minta:izbegi_ovoda/TERVMELLEKLET/": {"datum": "2026-12-12", "ok": "érzékeny"}})


def test_leltar_erzekeny_rajz_nem_kerul_ki(tmp_path, monkeypatch):
    import ezdxf
    from pipeline import epites
    adatok = tmp_path / "adatok"
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(tervrajzok, "ADATOK", adatok)
    monkeypatch.setattr(tervrajzok, "KIMENET", adatok / "tervrajzok")
    monkeypatch.setattr(tervrajzok, "NYILVANOS", tmp_path / "site" / "tervrajzok.json")
    monkeypatch.setattr(tervrajzok, "KONVERTALT", tmp_path / "site" / "tervrajzok")
    monkeypatch.setattr(tervrajzok, "GYUJTEMENYEK", {"testuleti": {"nev": "Testületi ülések"}})
    monkeypatch.setattr(epites, "REJTETT", tmp_path / "rejtett.json")
    doc = ezdxf.new("R2004")
    doc.modelspace().add_text("CSOPORTSZOBA 1")
    doc.saveas(tmp_path / "a.dxf")
    csomag = zip_bytes({"izbegi_ovoda/EPITESZ/Izbeg_ovi_fszt.dxf": (tmp_path / "a.dxf").read_bytes()})
    z = archiv.ment(csomag, azonosito="ulesanyag:z1")
    (adatok / "ulesanyagok").mkdir(parents=True)
    (adatok / "ulesanyagok" / "_allapot.json").write_text(json.dumps({"z1": {"sha256": z["sha256"]}}), encoding="utf-8")
    (adatok / "ulesdokumentumok").mkdir()
    (adatok / "ulesdokumentumok" / "testuleti.json").write_text(json.dumps([
        {"id": "ovi", "tipus": "ulesanyag", "fajl_id": "z1", "belso_ut": "izbegi_ovoda/EPITESZ/Izbeg_ovi_fszt.dxf",
         "url": "https://example.org/z1.zip", "cim": "Testület – Izbeg ovi fszt", "datum": "2024-02-21"}]),
        encoding="utf-8")
    # Egy korábbi futás már kitette a nyilvános fájlokat: ezeknek el kell tűnniük.
    (tmp_path / "site" / "tervrajzok").mkdir(parents=True)
    rajz_sha = __import__("hashlib").sha256((tmp_path / "a.dxf").read_bytes()).hexdigest()
    for kit in ("dxf", "svg"):
        (tmp_path / "site" / "tervrajzok" / f"{rajz_sha[:16]}.{kit}").write_text("x")
    e = tervrajzok.run()
    assert e["nem_kozzetett"] == 1 and e["feldolgozva"] == 0
    nyilv = json.loads((tmp_path / "site" / "tervrajzok.json").read_text(encoding="utf-8"))
    assert nyilv["fajlok"] == [] and nyilv["osszesito"]["nem_kozzetett"] == 1
    assert not list((tmp_path / "site" / "tervrajzok").iterdir())  # a korábbi nyilvános fájlok törölve
    assert not (adatok / "szoveg" / "ovi.txt").exists()  # a feliratok nem kerülnek a keresőbe
    leltar = json.loads((adatok / "tervrajzok" / "leltar.json").read_text(encoding="utf-8"))
    assert leltar[0]["nem_kozzetett"].startswith("biztonsági") and leltar[0]["archiv"]  # archiválva megmarad


def test_rejtes_keres(tmp_path, monkeypatch):
    from pipeline import common, epites, rejtes
    monkeypatch.setenv("SZENTENDREI_KARANTEN", "0")  # itt csak a keresést nézzük (a karantént: test_karanten.py)
    monkeypatch.setattr(common, "ADATOK", tmp_path)
    monkeypatch.setattr(epites, "REJTETT", tmp_path / "rejtett.json")
    (tmp_path / "ulesdokumentumok").mkdir()
    (tmp_path / "ulesdokumentumok" / "testuleti.json").write_text(json.dumps([
        {"id": "a", "fajl_id": "f1", "datum": "2025-09-25", "belso_ut": "x/Izbégi Óvoda/E-01 alaprajz.pdf"},
        {"id": "b", "fajl_id": "f1", "datum": "2025-09-25", "belso_ut": "x/Izbégi Óvoda/fotok.pdf"},
        {"id": "c", "fajl_id": "f1", "datum": "2025-09-25", "belso_ut": "x/koltsegvetes.pdf"}]), encoding="utf-8")
    (tmp_path / "rejtett.json").write_text(json.dumps({"a": {"datum": "2026-12-12", "ok": "x"}}), encoding="utf-8")
    assert rejtes.keres("izbegi ovoda") == [("2025-09-25", "testuleti", "x/Izbégi Óvoda", 2, 1)]
