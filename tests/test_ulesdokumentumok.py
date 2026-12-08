# SPDX-License-Identifier: EUPL-1.2
"""Az ülésanyagok kibontásának, szövegkinyerésének és elrejtésének tesztjei, hálózat nélkül."""
import io
import json
import zipfile

from fastapi.testclient import TestClient

from api import app as api_app
from pipeline import archiv, epites, rejtes, szovegek
from pipeline import ulesdokumentumok as ud


def docx(szoveg: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{szoveg}</w:t></w:r></w:p></w:body></w:document>")
    return b.getvalue()


def xlsx() -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/sharedStrings.xml", "<sst><si><t>Tétel</t></si><si><t>Összeg</t></si><si><t>Útfelújítás</t></si></sst>")
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet><sheetData><row><c t="s"><v>0</v></c><c t="s"><v>1</v></c></row>'
                                               '<row><c t="s"><v>2</v></c><c><v>1500000</v></c></row></sheetData></worksheet>')
    return b.getvalue()


def zip_csomag() -> bytes:
    belso = io.BytesIO()
    with zipfile.ZipFile(belso, "w") as z:
        z.writestr("melleklet.docx", docx("Belső melléklet szövege"))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("01_Koltsegvetes_eloterjesztes.docx", docx("A költségvetés módosítása"))
        z.writestr("02_tabla.xlsx", xlsx())
        z.writestr("csomag.zip", belso.getvalue())
        z.writestr("__MACOSX/._szemet.docx", b"x")
        z.writestr("kep.jpg", b"\xff\xd8\xff")
    return b.getvalue()


def test_szovegkinyeres_xlsx():
    assert szovegek.kinyer_barmi(xlsx()) == "Tétel\tÖsszeg\nÚtfelújítás\t1500000"


def test_metaadatok_az_utvonalbol():
    nev = "Előterjesztés_útfelújítás.pdf"
    info = zipfile.ZipInfo(nev.encode("cp852").decode("cp437"))  # régi DOS-kódolású név, ahogy a zipfile olvassa
    assert ud.zip_nev(info) == nev
    assert ud.datum("2026/1. Január/KJKB/2026-01-27_KJKB ules_jegyzokonyv.pdf") == "2026-01-27"
    assert ud.datum("Testületi ülések/2026/1. Január_rk_2026.01.22/meghivo.pdf") == "2026-01-22"
    assert ud.datum("2026/2. Február/x.zip") == "" and ud.honap("Testületi ülések/2026/2. Február/x.zip") == "2026-02"
    assert ud.testulet("bizottsagi_jkv", "2026/1. Január/KJKB/a.pdf") == "Bizottság (KJKB)"
    assert ud.testulet("testuleti", "Testületi ülések/2026/2. Február/a.zip") == "Képviselő-testület"
    assert ud.cim_fajlnevbol("2026-01-27_KJKB ules_jegyzokonyv_nyilt.pdf") == "KJKB ules jegyzokonyv nyilt"


def _kornyezet(tmp_path, monkeypatch, fajlok, tartalom):
    adatok = tmp_path / "adatok"
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(ud, "ADATOK", adatok)
    monkeypatch.setattr(ud, "KIMENET", adatok / "ulesdokumentumok")
    monkeypatch.setattr(ud, "GYUJTEMENYEK", {"testuleti": {"nev": "Testületi ülések"}})
    monkeypatch.setattr(ud, "ellenorzes_rogzit", lambda *a, **k: None)
    monkeypatch.setattr(szovegek, "ocr_elerheto", lambda: False)
    rek = archiv.ment(tartalom, azonosito=fajlok[0]["id"], url=fajlok[0]["url"])
    (adatok / "ulesanyagok").mkdir(parents=True)
    (adatok / "ulesanyagok" / "testuleti.json").write_text(json.dumps(fajlok), encoding="utf-8")
    (adatok / "ulesanyagok" / "_allapot.json").write_text(json.dumps({fajlok[0]["id"]: {"sha256": rek["sha256"]}}))
    return adatok


FAJL = {"id": "ules-testuleti-abc", "ut": "Testületi ülések/2026/2. Február/2026.02.17_eloterjesztesek.zip",
        "nev": "2026.02.17_eloterjesztesek.zip", "ev": "2026", "url": "https://ph.szentendre.hu/x.zip"}


def test_zip_kibontas_es_uj_valtozat(tmp_path, monkeypatch):
    adatok = _kornyezet(tmp_path, monkeypatch, [FAJL], zip_csomag())
    e = ud.run()
    dokok = {d["belso_ut"]: d for d in json.loads((adatok / "ulesdokumentumok" / "testuleti.json").read_text())}
    assert set(dokok) == {"01_Koltsegvetes_eloterjesztes.docx", "02_tabla.xlsx", "csomag.zip/melleklet.docx"}
    elo = dokok["01_Koltsegvetes_eloterjesztes.docx"]
    assert elo["datum"] == "2026-02-17" and elo["testulet"] == "Képviselő-testület" and elo["tipus"] == "ulesanyag"
    assert elo["cim"] == "Képviselő-testület, 2026-02-17 – 01 Koltsegvetes eloterjesztes" and elo["fajl_id"] == FAJL["id"]
    assert (adatok / "szoveg" / f"{elo['id']}.txt").read_text(encoding="utf-8").strip() == "A költségvetés módosítása"
    assert e["feldolgozva"] == 1 and ud.run()["feldolgozva"] == 0  # változatlan fájlt nem dolgoz fel újra
    # A város kicseréli a ZIP-et: a régi dokumentumok helyére az újak kerülnek.
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("01_Koltsegvetes_eloterjesztes_kitakart.docx", docx("Kitakart változat"))
    rek = archiv.ment(b.getvalue(), azonosito=FAJL["id"], url=FAJL["url"])
    (adatok / "ulesanyagok" / "_allapot.json").write_text(json.dumps({FAJL["id"]: {"sha256": rek["sha256"]}}))
    ud.run()
    dokok = json.loads((adatok / "ulesdokumentumok" / "testuleti.json").read_text())
    assert [d["belso_ut"] for d in dokok] == ["01_Koltsegvetes_eloterjesztes_kitakart.docx"]
    assert not (adatok / "szoveg" / f"{elo['id']}.txt").exists()


def test_eltunt_forras_atoroklodik(tmp_path, monkeypatch):
    adatok = _kornyezet(tmp_path, monkeypatch, [FAJL], zip_csomag())
    ud.run()
    (adatok / "ulesanyagok" / "testuleti.json").write_text(json.dumps([dict(FAJL, forrasbol_eltunt="2026-12-09")]))
    ud.run()
    assert all(d["forrasbol_eltunt"] == "2026-12-09"
               for d in json.loads((adatok / "ulesdokumentumok" / "testuleti.json").read_text()))


def test_elrejtes_es_kereses(tmp_path, monkeypatch):
    adatok, db = tmp_path / "adatok", tmp_path / "adattar.sqlite"
    (adatok / "ulesdokumentumok").mkdir(parents=True)
    (adatok / "szoveg").mkdir()
    alap = {"tipus": "ulesanyag", "szam": "", "datum": "2026-02-17", "url": "https://x/a.zip", "mellekletek": [],
            "temak": ["ülés"], "forras": "https://szentendre.hu/", "testulet": "Képviselő-testület"}
    dokok = [dict(alap, id="u-1", fajl_id="f1", cim="Előterjesztés a játszótérről", belso_ut="01.docx"),
             dict(alap, id="u-2", fajl_id="f2", cim="Előterjesztés a játszótér fásításáról", belso_ut="02.docx"),
             dict(alap, id="u-3", fajl_id="f3", cim="Levett játszótér-anyag", forrasbol_eltunt="2026-12-01")]
    (adatok / "ulesdokumentumok" / "testuleti.json").write_text(json.dumps(dokok, ensure_ascii=False), encoding="utf-8")
    for d in dokok:
        (adatok / "szoveg" / f"{d['id']}.txt").write_text("játszótér felújítása", encoding="utf-8")
    monkeypatch.setattr(epites, "ADATOK", adatok)
    monkeypatch.setattr(epites, "SITE_API", adatok / "api" / "v1")
    monkeypatch.setattr(epites, "DB_PATH", db)
    monkeypatch.setattr(epites, "REJTETT", tmp_path / "rejtett.json")
    monkeypatch.setattr(api_app, "DB_PATH", db)
    assert epites.run()["rejtett"] == 1  # a városnál eltűnt ülésanyag nyilvánosan nem jelenik meg
    kliens = TestClient(api_app.app)
    t = kliens.get("/api/v1/kereses", params={"q": "játszótér", "tipus": "ulesanyag"}).json()["talalatok"]
    assert {x["id"] for x in t} == {"u-1", "u-2"}
    assert {x["belso_ut"] for x in t} == {"01.docx", "02.docx"} and t[0]["testulet"] == "Képviselő-testület"
    api = adatok / "api" / "v1" / "ulesdokumentumok"
    assert (api / "u-1.json").exists() and not (api / "u-3.json").exists()
    rejtes.elrejt("u-1", "személyesadat-jelzés")  # jelzés után azonnal eltűnik a keresőből és az API-ból
    t = kliens.get("/api/v1/kereses", params={"q": "játszótér"}).json()["talalatok"]
    assert [x["id"] for x in t] == ["u-2"] and not (api / "u-1.json").exists()
    meta = json.loads((adatok / "api" / "v1" / "meta.json").read_text())
    assert meta["ulesanyagok"] == 1 and meta["rejtett"] == 2
    rejtes.visszaallit("u-1")
    assert (api / "u-1.json").exists()
