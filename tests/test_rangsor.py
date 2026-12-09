# SPDX-License-Identifier: EUPL-1.2
"""Az MI elé kerülő dokumentumok rangsora és a szervezetlista mint dokumentum."""
import datetime
import json

from api import app as api_app
from pipeline import epites

EV = datetime.date.today().year


def t(id_, tipus, ev):
    return {"id": id_, "tipus": tipus, "datum": f"{ev}-01-01", "szam": f"1/{ev}"}


def test_hatalyos_elore_regi_hatra():
    talalatok = [t("regi-2006", "rendelet", 2006), t("regi-2007", "rendelet", 2007), t("hat", "hatalyos", 2018),
                 t("friss-ules", "ulesanyag", EV), t("hatarozat-friss", "hatarozat", EV - 1)]
    sorrend = [x["id"] for x in api_app.rangsorol(talalatok, 5)]
    assert sorrend[0] == "hat" and sorrend[-2:] == ["regi-2006", "regi-2007"]
    assert api_app.rangsorol(talalatok, 2)[1]["id"] == "friss-ules"
    assert "nem hatályos" in api_app.regi_jelzes(t("x", "rendelet", 2006))
    assert "ma hatályos" in api_app.regi_jelzes(t("x", "hatalyos", 2006)) and api_app.regi_jelzes(t("x", "rendelet", EV)) == ""


def test_szervezetlista_dokumentumkent(tmp_path, monkeypatch):
    forras = tmp_path / "sz.json"
    forras.write_text(json.dumps({"ellenorizve": "2026-12-01", "koltsegvetesi_szervek": [
        {"nev": "Szentendre Városi Óvodák", "feladatok": "Önkormányzati óvodai nevelés.", "honlap": "https://ovi.hu",
         "forras": ["https://szentendre.hu/intezmenyek"]}], "gazdasagi_tarsasagok": []}), encoding="utf-8")
    monkeypatch.setattr(epites, "SZERVEZETEK_FORRAS", forras)
    monkeypatch.setattr(epites, "ADATOK", tmp_path / "adatok")
    assert epites.szervezet_dokumentumok() == 1
    d = json.loads((tmp_path / "adatok" / "szervezetek" / "szentendre.json").read_text())[0]
    assert d["tipus"] == "szervezet" and d["cim"] == "Szentendre Városi Óvodák" and d["forras"] == "https://szentendre.hu/intezmenyek"
    szoveg = (tmp_path / "adatok" / "szoveg" / f"{d['id']}.txt").read_text(encoding="utf-8")
    assert "óvodai nevelés" in szoveg and "költségvetési szerv" in szoveg


def test_mai_datum_az_utasitasban():
    import datetime
    from api.app import mai_utasitas
    s = mai_utasitas(datetime.date(2026, 12, 9))
    assert "2026. december 9." in s and "2026-12-09" in s
    assert "Ami nyilvános" in s or "szentendrei.hu" in s


def test_ules_kerdes_felismerese():
    from api.app import ULES_KERDES
    assert ULES_KERDES.search("Mikor lesz a következő testületi ülés, és mi lesz a napirenden?")
    assert ULES_KERDES.search("Mi a napirend?")
    assert not ULES_KERDES.search("Mennyibe kerül a parkolás a Duna korzón?")


def test_ritka_kerdesszo_resze_bekerul():
    from api.app import reszletek
    tolt = "".join(f"{n}. A parkolás díja parkolás parkolás parkolási övezetben parkolás.\n" * 8 for n in range(60))
    szoveg = "Rendelet a parkolásról\n" + tolt + "1.1.1. Fő tér, Dumtsa Jenő utca, Várdomb utca\n" + tolt
    ki, _ = reszletek(szoveg, ["dumtsa", "parkol"], keret=3000)
    assert "Dumtsa Jenő utca" in ki


def test_dijkerdes_a_dijtablat_is_keresi():
    from api.app import szotovek
    assert "ft/" in szotovek("Mennyibe kerül a parkolás a Duna korzón?")
    assert "ft/" not in szotovek("Mikor viszik el a szemetet?")


def test_modosito_rendelet_hatrebb_es_jelezve():
    from api.app import rangsorol, regi_jelzes
    mod = {"id": "m", "tipus": "rendelet", "datum": "2025-12-19", "szam": "52/2025",
           "cim": "… rendelete a 29/2018. rendelet módosításáról"}
    alap = {"id": "a", "tipus": "rendelet", "datum": "2025-06-01", "szam": "10/2025", "cim": "… rendelete a fákról"}
    assert [t["id"] for t in rangsorol([mod, alap], 2)] == ["a", "m"]
    assert "módosító" in regi_jelzes(mod)
    assert "ma hatályos" in regi_jelzes({"tipus": "hatalyos", "datum": "2018-12-17"})
