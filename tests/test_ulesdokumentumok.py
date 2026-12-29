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
    # A kép is dokumentum lesz (szövegfelismerésre vár), a Mac szemétfájlja nem.
    assert set(dokok) == {"01_Koltsegvetes_eloterjesztes.docx", "02_tabla.xlsx", "csomag.zip/melleklet.docx", "kep.jpg"}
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


def test_szkennelt_pdf_ocr_tobb_futasban_folytatodik(tmp_path, monkeypatch):
    """Egy 25 oldalas szkennelt PDF 10 oldalas OCR-kerettel: három futás alatt készül el, oldalról oldalra folytatva."""
    fajl = dict(FAJL, id="ules-testuleti-pdf", ut="Testületi ülések/2026/2. Február/2026.02.17_jegyzokonyv.pdf",
                nev="2026.02.17_jegyzokonyv.pdf")
    adatok = _kornyezet(tmp_path, monkeypatch, [fajl], b"%PDF-1.4 szkennelt")
    monkeypatch.setattr(szovegek, "ocr_elerheto", lambda: True)
    monkeypatch.setattr(szovegek, "kinyer_pdf_fajlbol", lambda ut: "")
    monkeypatch.setattr(szovegek, "pdf_oldalszam", lambda ut: 25)
    hivasok = []

    def ocr(ut, elso, max_oldal):
        db = min(max_oldal, 25 - elso + 1)
        hivasok.append((elso, db))
        return "\f".join(f"oldal {i}" for i in range(elso, elso + db)), db

    monkeypatch.setattr(szovegek, "kinyer_ocr_fajlbol", ocr)
    allapot_ut = adatok / "ulesdokumentumok" / "_allapot.json"
    assert ud.run(ocr_oldal=10)["ocr_var"] == 1
    assert json.loads(allapot_ut.read_text())[fajl["id"]]["ocr_var"] == {"": 11}
    ud.run(ocr_oldal=10)
    e = ud.run(ocr_oldal=10)
    assert hivasok == [(1, 10), (11, 10), (21, 5)] and e["ocr_var"] == 0
    szoveg = (adatok / "szoveg" / f"{fajl['id']}.txt").read_text(encoding="utf-8")
    assert szoveg.count("\f") == 24 and szoveg.startswith("oldal 1") and szoveg.strip().endswith("oldal 25")
    assert ud.run(ocr_oldal=10)["feldolgozva"] == 0  # kész: többet nem nyúl hozzá


def test_minden_fajl_feldolgozva_vagy_okkal_rogzitve(tmp_path, monkeypatch):
    """Nincs csendes kihagyás: minden ZIP-beli fájlból dokumentum lesz; ami nem olvasható, az okkal együtt rögzül."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("nagy_eloterjesztes.pdf", b"%PDF-1.4 " + b"x" * 1000)
        z.writestr("nagy_tabla.xlsx", xlsx())
        z.writestr("ures_lap.docx", docx(""))
        z.writestr("rajz.dwg", b"AC1027 tervrajz")
        z.writestr("adat.xyz", b"ismeretlen")
        z.writestr("Thumbs.db", b"szemet")
    adatok = _kornyezet(tmp_path, monkeypatch, [FAJL], b.getvalue())
    monkeypatch.setattr(szovegek, "kinyer_pdf_fajlbol", lambda ut: "Hosszú előterjesztés szövege. " * 10)
    e = ud.run()
    dokok = {d["belso_ut"]: d for d in json.loads((adatok / "ulesdokumentumok" / "testuleti.json").read_text())}
    assert set(dokok) == {"nagy_eloterjesztes.pdf", "nagy_tabla.xlsx", "ures_lap.docx", "rajz.dwg", "adat.xyz"}
    szoveg = lambda n: (adatok / "szoveg" / f"{dokok[n]['id']}.txt").read_text(encoding="utf-8")  # noqa: E731
    assert szoveg("nagy_eloterjesztes.pdf").startswith("Hosszú") and "Útfelújítás" in szoveg("nagy_tabla.xlsx")
    hibak = json.loads((adatok / "ulesdokumentumok" / "_allapot.json").read_text())[FAJL["id"]]["hibak"]
    # A tervrajz nem kimaradt: a pipeline.tervrajzok dolgozza fel; az ismeretlen formátum okkal rögzítve.
    assert set(hibak) == {"ures_lap.docx", "adat.xyz"} and "ismeretlen formátum (.xyz)" in hibak["adat.xyz"]
    assert e["kimaradt"] == 2 and e["uj_kimaradt_db"] == 2
    assert ud.run()["uj_kimaradt_db"] == 0  # ugyanarról nem jelez újra, de nyilvántartja
    assert ud.run()["kimaradt"] == 2


def test_office_fajlok_lemezrol_nevterrel(tmp_path):
    """Valódi (névteres) DOCX és PPTX darabonkénti olvasása a lemezről."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    d = tmp_path / "a.docx"
    with zipfile.ZipFile(d, "w") as z:
        z.writestr("word/document.xml", f'<w:document {w}><w:body><w:p><w:r><w:t>Első</w:t></w:r><w:r><w:tab/>'
                                        '<w:t>bekezdés</w:t></w:r></w:p><w:p><w:r><w:t>Második</w:t></w:r></w:p>'
                                        '</w:body></w:document>')
    assert szovegek.kinyer_office_fajlbol(d) == "Első\tbekezdés\nMásodik"
    p = tmp_path / "b.pptx"
    with zipfile.ZipFile(p, "w") as z:
        for i, t in ((2, "Második dia"), (1, "Első dia"), (10, "Tizedik dia")):
            z.writestr(f"ppt/slides/slide{i}.xml", f"<p:sld {a} xmlns:p='p'><a:p><a:r><a:t>{t}</a:t></a:r></a:p></p:sld>")
    assert szovegek.kinyer_office_fajlbol(p) == "Első dia\fMásodik dia\fTizedik dia"
    assert szovegek.fajl_fajta(p) == "office"


def test_zip_bomba_nem_bontodik_ki_de_nem_marad_ki(tmp_path):
    """A megengedettnél nagyobb kicsomagolt fájl nem kerül a lemezre, de a hiba okával továbbmegy (nincs csendes kihagyás)."""
    import io
    import zipfile
    from pipeline import ulesdokumentumok as ud
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bomba.txt", b"0" * (3 << 20))          # tömörítve pár KB, kicsomagolva 3 MB
        z.writestr("rendes.txt", "Előterjesztés a parkolásról")
        z.writestr("belso.zip", b"PK\x03\x04 ez nem igazi zip")
    buf.seek(0)
    with zipfile.ZipFile(buf) as z:
        eredmeny = [(nev, hely is not None, hiba) for nev, hely, hiba in ud.zip_bejar(z, tmp_path, max_bajt=1 << 20)]
    szerint = {nev: (van, hiba) for nev, van, hiba in eredmeny}
    assert szerint["bomba.txt"][0] is False and "ZIP-bomba" in szerint["bomba.txt"][1]
    assert szerint["rendes.txt"] == (True, None)
    assert szerint["belso.zip"][0] is False and "sérült" in szerint["belso.zip"][1]
    assert list(tmp_path.iterdir()) == []  # az ideiglenes fájlok sem maradnak ott


# --- régi Excel (.xls) ------------------------------------------------------------------------------------------

MINTA_XLS = __import__("pathlib").Path(__file__).resolve().parent / "adat" / "minta.xls"  # xlwt-vel készült, 2 munkalap


def test_regi_excel_nem_word_hanem_tablazat(tmp_path):
    from pipeline import szovegek
    adat = MINTA_XLS.read_bytes()
    assert szovegek.ole_tipus(adat) == "xls" and szovegek.fajl_fajta(MINTA_XLS) == "xls"
    szoveg = szovegek.kinyer_xls(adat)
    assert "Kábel NYM-J 3x2,5\t120\t450.5" in szoveg and "Elosztó\t2\t38000" in szoveg
    assert szovegek.kinyer_barmi(adat) == szoveg  # rendelet/határozat mellékleteként is
    ut = tmp_path / "Villamos_kv_I_arazott.xls"
    ut.write_bytes(adat)
    kinyert, kov, hiba = ud.szoveg_fajlbol(ut, [0])
    assert hiba is None and "Egységár" in kinyert


def test_ole_tipus_word_es_powerpoint():
    from pipeline import szovegek
    fej = b"\xd0\xcf\x11\xe0" + b"\x00" * 100
    assert szovegek.ole_tipus(fej + "WordDocument".encode("utf-16-le")) == "doc"
    assert szovegek.ole_tipus(fej + "PowerPoint Document".encode("utf-16-le")) == "ppt"
    assert szovegek.ole_tipus(fej) == "ole"


def test_regi_kinyeroval_kimaradt_xls_egyszer_ujraprobal(tmp_path, monkeypatch):
    """A régi kinyerő az .xls-t Wordként kezelte („régi Word (.doc)” hibával): az új egyszer, csak azt dolgozza fel újra."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("01_eloterjesztes.docx", docx("Az előterjesztés"))
        z.writestr("arazott/Villamos_kv_I_arazott.xls", MINTA_XLS.read_bytes())
        z.writestr("adat.xyz", b"ismeretlen")
    adatok = _kornyezet(tmp_path, monkeypatch, [FAJL], b.getvalue())
    ud.run()
    allapot_ut = adatok / "ulesdokumentumok" / "_allapot.json"
    allapot = json.loads(allapot_ut.read_text())
    a = allapot[FAJL["id"]]
    a.pop("kinyero")  # a régi futás állapota: kinyerő-változat nélkül, az .xls Word-hibával
    a["hibak"]["arazott/Villamos_kv_I_arazott.xls"] = "régi Word (.doc): nincs átalakító (antiword) a szerveren"
    allapot_ut.write_text(json.dumps(allapot), encoding="utf-8")
    dokok = {d["belso_ut"]: d for d in json.loads((adatok / "ulesdokumentumok" / "testuleti.json").read_text())}
    (adatok / "szoveg" / f"{dokok['arazott/Villamos_kv_I_arazott.xls']['id']}.txt").write_text("\n")
    elo_txt = adatok / "szoveg" / f"{dokok['01_eloterjesztes.docx']['id']}.txt"
    elo_txt.write_text("KÉZI JELÖLŐ\n")  # ha a fájl többi részét is újrafeldolgozná, ez eltűnne
    e = ud.run()
    a = json.loads(allapot_ut.read_text())[FAJL["id"]]
    assert e["feldolgozva"] == 1 and set(a["hibak"]) == {"adat.xyz"} and a["kinyero"] == ud.KINYERO_VERZIO
    assert "Egységár" in (adatok / "szoveg" / f"{dokok['arazott/Villamos_kv_I_arazott.xls']['id']}.txt").read_text()
    assert elo_txt.read_text() == "KÉZI JELÖLŐ\n" and e["uj_kimaradt_db"] == 0
    assert len(json.loads((adatok / "ulesdokumentumok" / "testuleti.json").read_text())) == 3
    assert ud.run()["feldolgozva"] == 0  # egyszer próbálja újra


def test_szoveg_nelkuli_kep():
    from pipeline import ulesdokumentumok as ud
    ok = "üres: a fájlban nincs kinyerhető szöveg (szövegfelismeréssel sem)"
    assert ud.szoveg_nelkuli_kep(f"Testületi ülések/2022/01/a.zip / velemeny/DSC05482.JPG: {ok}")
    assert not ud.szoveg_nelkuli_kep(f"Testületi ülések/2022/01/jegyzokonyv.pdf: {ok}")
    assert not ud.szoveg_nelkuli_kep("2023/04. Április/Readme.md: nem szöveges vagy ismeretlen formátum (.md)")
    assert not ud.szoveg_nelkuli_kep("2023/04/kep.png: hibás fájl")


def test_onkicsomagolo_exe(tmp_path, monkeypatch):
    """A ZIP-alapú önkicsomagoló .exe-t futtatás nélkül kibontjuk; a más típusú futtatható fájl kimarad, okkal."""
    import io
    import zipfile as zf
    from pipeline import ulesdokumentumok as ud
    monkeypatch.setattr(ud, "ADATOK", tmp_path)
    (tmp_path / "szoveg").mkdir()
    puffer = io.BytesIO()
    with zf.ZipFile(puffer, "w") as z:
        z.writestr("meghivo.txt", "Meghívó a rendkívüli testületi ülésre " * 10)
    sfx = tmp_path / "a.exe"
    sfx.write_bytes(b"MZ" + b"\x00" * 5000 + puffer.getvalue())       # program-előtag + ZIP
    fajl = {"id": "f1", "ut": "Testületi ülések/2020/03 márc/TESTÜLETI 202003 RK.EXE", "nev": "TESTÜLETI 202003 RK.EXE",
            "url": "https://nextcloud.example/x/TESTÜLETI 202003 RK.EXE", "ev": "2020"}
    dokok, _, hibak = ud.feldolgoz(fajl, "testuleti", sfx, [100])
    assert [d["belso_ut"] for d in dokok] == ["meghivo.txt"] and hibak == {}
    rar = tmp_path / "b.exe"
    rar.write_bytes(b"MZ" + b"\x00" * 100 + b"Rar!\x1a\x07\x00" + b"\x00" * 100)
    dokok, _, hibak = ud.feldolgoz(fajl, "testuleti", rar, [100])
    assert dokok == [] and "RAR önkicsomagoló" in hibak[""]
