# SPDX-License-Identifier: EUPL-1.2
"""Az automatikus karantén tesztjei: a 2026-12-12-i eset valódi útvonalaival."""
import datetime
import json

import pytest

from pipeline import epites, karanten

OVI = "20-hoz_mellekletek_izbegi_ovoda/TERVMELLEKLET/TERVDOKUMENTACIO_2023_Izbegi_ovoda"


@pytest.mark.parametrize("ut, gyanus", [
    (f"{OVI}/EPITESZ/Fotok/IMG_0255.jpg", True),
    (f"{OVI}/GEPESZET_ENERGETIKA_KIVONVA/GSZ_01_kivonva.pdf", True),
    (f"{OVI}/EPULETVILLAMOSSAG/VA-03_Foldszint villamos bontasi terve_REV01.pdf", True),
    (f"{OVI}/EPITESZ/Epiteszet/DWG/Izbeg_ovi_fszt_231010.dwg", True),
    ("12_Izbegi_ovoda_indito_kozbesz/tervek_mindketto_reszhez.zip/tervek_mindketto_reszhez/Építészet/"
     "E-01B Tervezett állapot - Pinceszint alaprajza.pdf", True),
    ("2_Energia menedzsment/6_TENDER_TERV/TV26_111_217_Izbegi_Tagovoda_kivonva.pdf", True),
    ("2_Energia menedzsment/6_TENDER_TERV/TV26_103_217_Puspokmajor_Tagovoda_Bolcsode_kivonva.pdf", True),
    # a döntés és a közpénz iratai nyilvánosak maradnak
    ("20-hoz_mellekletek_izbegi_ovoda/TERVMELLEKLET/ARAZOTT_ARAZATLAN/Szentendre_Izbégi Óvoda_költségvetés_2024-02-12.pdf", False),
    ("12_Izbegi_ovoda_indito_kozbesz/eloterjesztes_inditas.pdf", False),
    ("13_Izbegi_Ovi_kozbesz_zaro/1_melleklet_bontasi jkv.pdf", False),
    ("20_Izbegi_ovoda/5_melleklet_szakmai_osszefoglalo.pdf", False),
    ("2_Energia menedzsment/6_TENDER_TERV/Mellekletek/1_TV26_100_217_Szentendre_DIMOP_Koltsegvetes_kivonva.pdf", False),
    # nem érzékeny épület, vagy nem terv
    ("19_TOP_PLUSZ_kozmosdo/tervek/Teatrum/vegleges_tervek/01_Építész/01_Tervek/alaprajz.pdf", False),
    ("19_eloterj_Ovodak_munkaterv_beszamolo/eloterjesztes.pdf", False),
    ("11_Iskolai korzetek/melleklet.pdf", False),
])
def test_gyanus(ut, gyanus):
    assert bool(karanten.gyanus({"belso_ut": ut})) is gyanus


def test_nem_ulesanyag_nem_karanten():
    assert karanten.gyanus({"tipus": "hatarozat", "belso_ut": f"{OVI}/EPITESZ/Fotok/IMG_1.jpg"}) is None


def _ules(tmp_path, monkeypatch, dokumentumok):
    monkeypatch.setattr(karanten, "ADATOK", tmp_path)
    monkeypatch.setattr(karanten, "DONTESEK", tmp_path / "karanten.json")
    monkeypatch.setattr(karanten, "ALLAPOT", tmp_path / "karanten-allapot.json")
    monkeypatch.setattr(epites, "REJTETT", tmp_path / "rejtett.json")
    (tmp_path / "ulesdokumentumok").mkdir()
    (tmp_path / "ulesdokumentumok" / "testuleti.json").write_text(json.dumps(dokumentumok), encoding="utf-8")


def test_feloldas_es_epites(tmp_path, monkeypatch):
    foto = {"id": "a", "tipus": "ulesanyag", "datum": "2024-02-21", "belso_ut": f"{OVI}/EPITESZ/Fotok/IMG_0255.jpg"}
    kv = {"id": "b", "tipus": "ulesanyag", "datum": "2024-02-21",
          "belso_ut": "20-hoz_mellekletek_izbegi_ovoda/TERVMELLEKLET/ARAZOTT_ARAZATLAN/koltsegvetes_2024-02-12.pdf"}
    _ules(tmp_path, monkeypatch, [foto, kv])
    assert epites.rejtve(foto, {}) and not epites.rejtve(kv, {})
    l = karanten.lista()
    assert len(l) == 1 and l[0]["fajlok"] == 1 and l[0]["mappa"].endswith("Fotok")
    # Feloldás mappára: közölhető lesz (a döntés naplózva), a lista kiürül.
    (tmp_path / "karanten.json").write_text(json.dumps(
        {"minta:TERVDOKUMENTACIO_2023_Izbegi_ovoda/EPITESZ/Fotok": {"dontes": "felold", "datum": "2026-12-12", "ok": "x"}}),
        encoding="utf-8")
    karanten._dontesek.cache_clear()
    assert not epites.rejtve(foto, {}) and karanten.lista() == []
    # Kikapcsolva semmi nincs karanténban.
    (tmp_path / "karanten.json").unlink()
    karanten._dontesek.cache_clear()
    monkeypatch.setenv("SZENTENDREI_KARANTEN", "0")
    assert not epites.rejtve(foto, {})


def test_vegleges_rejtes_nem_szamit_karantennak(tmp_path, monkeypatch):
    foto = {"id": "a", "tipus": "ulesanyag", "belso_ut": f"{OVI}/EPITESZ/Fotok/IMG_0255.jpg"}
    _ules(tmp_path, monkeypatch, [foto])
    (tmp_path / "rejtett.json").write_text(json.dumps({"a": {"datum": "2026-12-12", "ok": "x"}}), encoding="utf-8")
    assert karanten.lista() == []  # már véglegesen elrejtve: nem vár döntésre


def test_napi_jelentes_uj_es_hatarido(tmp_path, monkeypatch):
    foto = {"id": "a", "tipus": "ulesanyag", "datum": "2024-02-21", "belso_ut": f"{OVI}/EPITESZ/Fotok/IMG_0255.jpg"}
    _ules(tmp_path, monkeypatch, [foto])
    e = karanten.run()
    assert e["uj_mappak"] == 1 and "Karanténba került" in e["esemenyek"][0] and not e["gondok"]
    assert karanten.run()["uj_mappak"] == 0  # másnap már nem új
    regi = (datetime.date.today() - datetime.timedelta(days=karanten.HATARIDO + 1)).isoformat()
    (tmp_path / "karanten-allapot.json").write_text(json.dumps({f"2024-02-21|{OVI}/EPITESZ/Fotok": regi}),
                                                     encoding="utf-8")
    assert "karanten:hatarido" in karanten.run()["gondok"]


TERVLAP = """IRATTÁR
14,280 m2
WC
7,560 m2
db
TAKSZER.
2,255 m2
n
be
em
üt
n
be
ülö
-k
em
s
üt
té
pí
ön
ül
aé
rd
-k
g
Já
sé
tő
he
le
NŐI WC
7,018 m2
ELŐTÉR
3,690 m2
KÖZL.
8,746 m2
TERASZ
103,708 m2
15
2.0
0
tel
ek
ha
tár
"""

LEIRAS = "\n".join(["Műszaki leírás és helyiséglista az óvoda épületéről, a jelenlegi állapot szerint, a felmérés alapján."] * 5
                   + [f"Csoportszoba {i}.  {40 + i},5 m2  parketta, jó állapotú" for i in range(30)])


def test_tervlap_felismerese_szovegbol():
    from pipeline import karanten
    assert karanten.tervlap_szoveg(TERVLAP)
    assert not karanten.tervlap_szoveg(LEIRAS)            # helyiséglista, leírás: nyilvános
    assert not karanten.tervlap_szoveg("rövid\nszöveg")


def test_karanten_szoveg_alapjan(tmp_path, monkeypatch):
    from pipeline import karanten
    monkeypatch.setattr(karanten, "ADATOK", tmp_path)
    (tmp_path / "szoveg").mkdir()
    (tmp_path / "szoveg" / "u1.txt").write_text(TERVLAP, encoding="utf-8")
    (tmp_path / "szoveg" / "u2.txt").write_text(LEIRAS, encoding="utf-8")
    ut = "Surgossegi_katolikus_ovi_HONLAPRA_2022_01_31/3_melleklet/Valaszok/TRSZ 2. melléklet Ut_KONCEPCIO_2021_0527.pdf"
    assert "tervlap" in karanten.gyanus({"id": "u1", "tipus": "ulesanyag", "belso_ut": ut})
    assert karanten.gyanus({"id": "u2", "tipus": "ulesanyag", "belso_ut": ut}) is None
    # érzékeny épület nélkül a tervlap sem kerül karanténba (pl. egy útfelújítás helyszínrajza)
    assert karanten.gyanus({"id": "u1", "tipus": "ulesanyag", "belso_ut": "Utfelujitas/helyszin.pdf"}) is None


def test_elrejtesi_minta_ekezet_nelkul_is_illik():
    from pipeline import epites
    t = {"belso_ut": "Ovi/1_Okoparty/petíció az ízbégre tervezett óvóda ellen.docx"}
    assert epites.minta_szerint_rejtett(t, {"minta:1_Okoparty/peticio": {}})
    assert epites.minta_szerint_rejtett(t, {"minta:1_Okoparty/petíció": {}})
    assert not epites.minta_szerint_rejtett({"belso_ut": "Ovi/1_Okoparty/Ökoparty vélemény.pdf"},
                                            {"minta:1_Okoparty/peticio": {}})


def test_terkep_es_diagram_nem_tervlap():
    from pipeline import karanten
    # szabályozási tervlap: töredezett feliratok, övezeti jelek, utcanevek, de nincs helyiségnév és m2
    terkep = "\n".join(["Lk-1", "Vt", "ut", "ca", "Ko", "sút", "h", "ér", "sz", "Gksz", "1:2000", "M", "Z", "SZ-1",
                        "Ady", "End", "re", "ut", "ca", "Ek", "Ev", "Kö", "u", "Vi", "Lke", "t", "telekhatár", "ö", "v"] * 2)
    assert not karanten.tervlap_szoveg(terkep)
    diagram = "\n".join(["2024", "2025", "120", "98", "%", "db", "I.", "II.", "III.", "IV.", "0", "20", "40", "60", "80",
                         "Bűncselekmények száma", "ab", "cd", "x", "y"] * 2)
    assert not karanten.tervlap_szoveg(diagram)


def test_ovezeti_parametertablazat_nem_tervlap():
    from pipeline import karanten
    tabla = "\n".join(["Lk-1", "SZ", "30", "720 m2", "4,5", "K", "Vt", "O", "I", "SZ", "550 m2", "6,0", "50", "%", "Ek", "be",
                       "ép", "ít", "és", "i", "öv", "ez", "et", "folyosó", "raktár", "Gksz", "1500 m2", "Z", "40", "IX"] * 2)
    assert not karanten.tervlap_szoveg(tabla)    # sok m2, két helyiségszerű szó: nem alaprajz
