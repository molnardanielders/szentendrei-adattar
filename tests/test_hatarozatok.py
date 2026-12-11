# SPDX-License-Identifier: EUPL-1.2
"""A határozatgyűjtő (évfolyamok, címek, Nextcloud-mappa) tesztjei, hálózat nélkül."""
from pipeline import hatarozatok as h
from pipeline import szovegek

INDEX = ('<a href="\\u002Fvaroshaza\\u002Fonkormanyzat\\u002Fhatarozatok\\u002F2026-os-hatarozatok">2026</a>'
         '<a href="/varoshaza/onkormanyzat/hatarozatok/2015-os-hatarozatok">2015</a>'
         '<a href="/varoshaza/onkormanyzat/hatarozatok/2020-as-veszelyhelyzettel-kapcsolatos-hatarozatok">vh</a>'
         '<a href="/varoshaza/onkormanyzat/hatarozatok/2020-as-hatarozatok">2020</a>')

OLDAL = ('\\u003Cp\\u003E\\u003Cstrong\\u003E1\\u002F2015.\\u003C\\u002Fstrong\\u003E – Az Egészségterv elfogadása'
         '\\u003C\\u002Fp\\u003E<p><strong>2/2015.</strong> – Költségvetés &amp; zárszámadás</p>'
         '<p><strong>3/2014.</strong> – másik év</p>'
         '<a href="https:\\u002F\\u002Fph.szentendre.hu\\u002Fnextcloud\\u002Findex.php\\u002Fs\\u002FAbC123xyz">mappa</a>')


def test_evfolyamok_sorrend_es_veszelyhelyzet():
    assert h.evfolyamok(INDEX) == [
        ("2026-os-hatarozatok", 2026, False),
        ("2020-as-hatarozatok", 2020, False),
        ("2020-as-veszelyhelyzettel-kapcsolatos-hatarozatok", 2020, True),
        ("2015-os-hatarozatok", 2015, False),
    ]


def test_cimek_es_mappa_token():
    assert h.cimek(OLDAL, 2015) == {1: "Az Egészségterv elfogadása", 2: "Költségvetés & zárszámadás"}
    assert h.mappa_token(OLDAL) == "AbC123xyz"


def test_mappa_tetelek_fajlnevbol_datum_melleklet_es_ures_link():
    fajlok = ["001-2015-Hatarozat-Egeszsegterv-2015-01-27.pdf",
              "001-2015-Melleklet-01-Egeszsegterv.pdf",
              "003-2015-Hatarozat-Csak-A-Mappaban.pdf",
              "005-2014-Hatarozat-Masik-Ev.pdf",
              "jegyzek.xlsx"]
    t = {x["id"]: x for x in h.mappa_tetelek(2015, False, {1: "Egészségterv", 2: "Költségvetés"}, fajlok, "TOK", "szentendre.hu")}
    assert set(t) == {"hatarozat-2015-001", "hatarozat-2015-002", "hatarozat-2015-003"}
    egy = t["hatarozat-2015-001"]
    assert egy["datum"] == "2015-01-27" and egy["cim"] == "1/2015. Kt. határozat – Egészségterv"
    assert egy["url"].endswith("/public.php/dav/files/TOK/001-2015-Hatarozat-Egeszsegterv-2015-01-27.pdf")
    assert len(egy["mellekletek"]) == 1 and not egy["ures_link"]
    assert t["hatarozat-2015-002"]["ures_link"] and t["hatarozat-2015-002"]["url"] == ""
    assert t["hatarozat-2015-003"]["cim"].endswith("Csak A Mappaban")  # tárgy a fájlnévből


def test_veszelyhelyzeti_azonosito():
    t = h.mappa_tetelek(2020, True, {1: "Járványügyi intézkedés"}, [], None, "szentendre.hu")[0]
    assert t["id"] == "hatarozat-2020-vh-001" and t["szam"] == "1/2020 vh" and "veszélyhelyzet" in t["cim"]


def test_osszefesul_kitolti_az_ures_linket():
    egyedi = [{"id": "hatarozat-2026-062", "url": "", "ures_link": True, "mellekletek": [], "datum": ""}]
    mappa = [{"id": "hatarozat-2026-062", "url": "https://x/a.pdf", "ures_link": False, "mellekletek": ["m"],
              "datum": "2026-04-30"},
             {"id": "hatarozat-2026-063", "url": "https://x/b.pdf", "ures_link": False, "mellekletek": [], "datum": ""}]
    ki = h.osszefesul(egyedi, mappa)
    assert [t["id"] for t in ki] == ["hatarozat-2026-062", "hatarozat-2026-063"]
    assert ki[0]["url"] == "https://x/a.pdf" and not ki[0]["ures_link"] and ki[0]["datum"] == "2026-04-30"


def test_letoltesi_url():
    assert szovegek.letoltesi_url("https://ph.szentendre.hu/nextcloud/public.php/dav/files/T/a.pdf").endswith("/T/a.pdf")
    assert szovegek.letoltesi_url("https://ph.szentendre.hu/nextcloud/index.php/s/T?x=1") == \
        "https://ph.szentendre.hu/nextcloud/index.php/s/T/download"


# A honlap 2026 vége óta: a menü megosztásai (vagyonnyilatkozatok stb.) az oldal elején, az évfolyam mappája a
# „teljes szövege” felirat mellett, a Nuxt-adatban.
UJ_OLDAL = ('"https:\\u002F\\u002Fph.szentendre.hu\\u002Fnextcloud\\u002Findex.php\\u002Fs\\u002FMenuVagyon1",'
            '"https:\\u002F\\u002Fph.szentendre.hu\\u002Fnextcloud\\u002Findex.php\\u002Fs\\u002FMenuMasik22",'
            + "x" * 2000 +
            '"download_file",{"custom_title":1,"url":2},"Előterjesztések és mellékletei",'
            '"https:\\u002F\\u002Fph.szentendre.hu\\u002Fnextcloud\\u002Findex.php\\u002Fs\\u002FEvfolyam2026",'
            '"A határozatok teljes szövege"')


def test_mappa_token_a_menu_megosztasait_atlepi():
    assert h.mappa_tokenek(UJ_OLDAL) == ["Evfolyam2026", "MenuMasik22", "MenuVagyon1"]
    assert h.mappa_token(UJ_OLDAL) == "Evfolyam2026"


def test_evfolyam_mappa_a_tartalom_alapjan_dont(monkeypatch):
    mappak = {"Evfolyam2026": ["Boda_kivonva.pdf"],  # nem ez (pl. a felirat rossz helyen)
              "MenuMasik22": ["028-2026-Hatarozat-Aquapalace-Kft-uzleti-terv-2026-02-26.pdf"],
              "MenuVagyon1": ["Fulop_Zsolt_kivonva.pdf"]}
    monkeypatch.setattr(h, "mappa_lista", lambda t: mappak[t])
    assert h.evfolyam_mappa(UJ_OLDAL, 2026) == ("MenuMasik22", mappak["MenuMasik22"])
    assert h.evfolyam_mappa(UJ_OLDAL, 2025) == (None, [])


def test_mappa_nelkul_a_regi_linkek_megmaradnak(monkeypatch, tmp_path):
    import json
    monkeypatch.setattr(h, "ADATOK", tmp_path)
    (tmp_path / "hatarozatok").mkdir()
    regi = [{"id": "hatarozat-2026-028", "tipus": "hatarozat", "szam": "28/2026", "datum": "2026-02-26",
             "cim": "28/2026. Kt. határozat – Aquapalace", "url": "https://x/028.pdf", "mellekletek": [],
             "temak": [], "forras": h.INDEX, "ures_link": False}]
    (tmp_path / "hatarozatok" / "2026.json").write_text(json.dumps(regi), encoding="utf-8")
    oldal = '<a href="/varoshaza/onkormanyzat/hatarozatok/2026-os-hatarozatok">2026</a><p><strong>28/2026.</strong> – Aquapalace</p>'
    monkeypatch.setattr(h, "http_get", lambda u: type("R", (), {"text": oldal})())
    monkeypatch.setattr(h, "mappa_lista", lambda t: [])
    monkeypatch.setattr(h, "ellenorzes_rogzit", lambda *a, **k: None)
    e = h.run()
    assert e["mappa_nincs"] == ["2026"]
    assert json.loads((tmp_path / "hatarozatok" / "2026.json").read_text())[0]["url"] == "https://x/028.pdf"
