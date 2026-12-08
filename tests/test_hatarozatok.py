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
