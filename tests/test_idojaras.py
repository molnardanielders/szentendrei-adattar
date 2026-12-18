# SPDX-License-Identifier: EUPL-1.2
"""Az időjárás-gyűjtő tesztjei: valódi minták (Open-Meteo, HungaroMet, 2026-12-18) és kitalált figyelmeztetések."""
import datetime
import io
import json
import pathlib
import zipfile

import pytest

from pipeline import idojaras as i

MINTA = pathlib.Path(__file__).parent / "adat" / "idojaras"
IDO = datetime.datetime(2026, 12, 18, 13, 50, tzinfo=i.TZ)


class Valasz:
    def __init__(self, tartalom: bytes):
        self.content = tartalom
        self.text = tartalom.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)


def _lista(*nevek):
    return ("<html><body><table>" + "".join(f'<tr><td><a href="{n}">{n}</a></td></tr>' for n in nevek) + "</table></body></html>").encode()


def _zip(nev: str, tartalom: bytes) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(nev, tartalom)
    return b.getvalue()


def letolto_mintakkal(felulir: dict | None = None, hibas: set | None = None):
    """Hamis letöltő: a valódi mintafájlokat adja; felulir: URL-végződés → tartalom; hibas: ezekre kivételt dob."""
    fajlok = {
        "/wahx/": _lista("wahx20261217_2150.xml.zip", "wahx20261218_0830.xml.zip"),
        "/wbhx/": _lista("wbhx20261218_0830.xml.zip"),
        "/wchx/": _lista("wchx20261218_0830.xml.zip"),
        "/iRhh/txt/": _lista("iRhh20261218_0435.txt.zip", "iRhh20261218_0830.txt.zip"),
        "wahx20261218_0830.xml.zip": (MINTA / "wahx20261218_0830.xml.zip").read_bytes(),
        "wbhx20261218_0830.xml.zip": (MINTA / "wbhx20261218_0830.xml.zip").read_bytes(),
        "wchx20261218_0830.xml.zip": (MINTA / "wbhx20261218_0830.xml.zip").read_bytes(),
        "iRhh20261218_0830.txt.zip": (MINTA / "iRhh20261218_0830.txt.zip").read_bytes(),
    }
    fajlok.update(felulir or {})
    hivasok = []

    def letolt(url, timeout=60):
        hivasok.append(url)
        if any(url.endswith(h) or h in url for h in (hibas or ())):
            raise ConnectionError("nem érhető el")
        if "api.open-meteo.com" in url:
            return Valasz((MINTA / "open-meteo.json").read_bytes())
        for veg, tartalom in fajlok.items():
            if url.endswith(veg):
                return Valasz(tartalom)
        raise AssertionError(f"váratlan URL: {url}")
    letolt.hivasok = hivasok
    return letolt


@pytest.fixture()
def hely(monkeypatch, tmp_path):
    monkeypatch.setattr(i, "MAPPA", tmp_path / "idojaras")
    monkeypatch.setattr(i, "ALLAPOT", tmp_path / "idojaras" / "allapot.json")
    monkeypatch.setattr(i, "KIMENET", tmp_path / "api" / "idojaras.json")
    return tmp_path


def test_ikon_es_szelirany():
    assert i.ikon_leiras(0, True) == ("derult", "Derült")
    assert i.ikon_leiras(1, False) == ("derult-ejjel", "Többnyire derült")
    assert i.ikon_leiras(2, False)[0] == "felhos-ejjel"
    assert i.ikon_leiras(45)[0] == "kod" and i.ikon_leiras(66) == ("eso", "Ónos eső")
    assert i.ikon_leiras(73)[0] == "ho" and i.ikon_leiras(95)[0] == "zivatar"
    assert i.ikon_leiras(1234) == ("borult", "Nincs adat")
    assert i.szelirany(8) == "északi" and i.szelirany(315) == "északnyugati" and i.szelirany(None) == ""


def test_elorejelzes_valodi_mintabol():
    om = json.loads((MINTA / "open-meteo.json").read_text())
    e = i.elorejelzes_feldolgoz(om, IDO)
    assert e["most"]["hom"] == 7.3 and e["most"]["leiras"] == "Borult" and e["most"]["szelirany"] == "északi"
    assert len(e["orak"]) == 24 and e["orak"][0]["ido"] == "2026-12-18T13:00"      # a mostani órától
    assert len(e["napok"]) == 7 and e["napok"][0]["napkelte"] == "07:27" and e["napok"][3]["leiras"] == "Gyenge eső"
    assert all(o["ikon"] in {"derult", "reszben", "borult", "kod", "eso", "ho", "zivatar", "derult-ejjel", "felhos-ejjel"}
               for o in e["orak"])


def test_valodi_figyelmeztetes_nincs():
    xml = i.zipbol((MINTA / "wahx20261218_0830.xml.zip").read_bytes())
    e = i.figyelmeztetes_ertelmez(xml, {"1314"}, "Szentendrei járás")
    assert e["allapot"] == "nincs" and e["esemenyek"] == [] and "2026-12-18 09:30" in e["kiadva"]
    xml = i.zipbol((MINTA / "wbhx20261218_0830.xml.zip").read_bytes())
    assert i.figyelmeztetes_ertelmez(xml, {"13", "Pest"}, "Pest megye")["allapot"] == "nincs"


ESEMENYTIPUSOK = ('<eventtypes><eventtype code="a" name="ts">Zivatar</eventtype>'
                  '<eventtype code="d" name="fzra">Ónos eső</eventtype></eventtypes>')


def test_kitalalt_figyelmeztetes_attributumban_es_gyermekelemben():
    # Az aktív figyelmeztetés valódi szerkezetét még nem láttuk: mindkét kézenfekvő alakot elfogadjuk.
    attr = (f'<msg><issued>2026-12-20 18:00</issued><leveloverone>yes</leveloverone>{ESEMENYTIPUSOK}<msgAreas>'
            '<msgArea code="1313">Ráckevei</msgArea><msgArea code="1314" event="d" level="2">Szentendrei</msgArea></msgAreas></msg>')
    e = i.figyelmeztetes_ertelmez(attr.encode(), {"1314"}, "Szentendrei járás")
    assert e["allapot"] == "van" and e["esemenyek"] == [{"jelenseg": "Ónos eső", "kod": "d", "fokozat": "2",
                                                          "fokozat_nev": "narancs (2. fokozat)"}]
    gyermek = (f'<msg><leveloverone>yes</leveloverone>{ESEMENYTIPUSOK}<msgAreas><msgArea code="13">Pest'
               '<event code="a" level="1"/></msgArea></msgAreas></msg>')
    e = i.figyelmeztetes_ertelmez(gyermek.encode(), {"13", "Pest"}, "Pest megye")
    assert e["allapot"] == "van" and e["esemenyek"][0]["jelenseg"] == "Zivatar"


def test_figyelmeztetes_mashol_de_nem_ertjuk_ismeretlen():
    mashol = (f'<msg><leveloverone>yes</leveloverone>{ESEMENYTIPUSOK}<msgAreas><msgArea code="1314">Szentendrei</msgArea>'
              '</msgAreas><warnings><w a="0902" x="d" y="1"/></warnings></msg>')
    assert i.figyelmeztetes_ertelmez(mashol.encode(), {"1314"}, "Szentendrei járás")["allapot"] == "ismeretlen"


def test_szoveges_valtozatlanul():
    sz = i.szoveges_ertelmez(i.zipbol((MINTA / "iRhh20261218_0830.txt.zip").read_bytes()))
    assert sz["bekezdesek"][0] == ["Figyelmeztető előrejelzés Magyarország területére", "2026.12.19 szombat éjfélig"]
    assert sz["bekezdesek"][1] == ["Kritériumokat elérő veszélyes időjárási jelenség valószínűsége alacsony."]
    assert sz["bekezdesek"][-1] == ["2026.12.18. 09:30", "HungaroMet Nonprofit Zrt."]


def test_legujabb_fajl():
    assert i.legujabb_fajl(_lista("wahx20261217_2150.xml.zip", "wahx20261218_0830.xml.zip").decode(), "wahx", "xml.zip") \
        == "wahx20261218_0830.xml.zip"
    assert i.legujabb_fajl("<html></html>", "wahx", "xml.zip") is None


def test_futas_kimenet_es_csak_uj_fajlt_tolt(hely):
    levelek = []
    l1 = letolto_mintakkal()
    r = i.run(IDO, letolto=l1, kuldo=lambda *a: levelek.append(a))
    assert r == {"elorejelzes": True, "figyelmeztetes": True, "levelek": 0} and not levelek
    k = json.loads((hely / "api" / "idojaras.json").read_text())
    assert k["elorejelzes"]["most"]["hom"] == 7.3 and k["figyelmeztetes"]["riasztas"]["allapot"] == "nincs"
    assert k["figyelmeztetes"]["hivatkozas"] == "Adatbázis: Meteorológiai Adattár, HungaroMet Nonprofit Zrt."
    assert k["figyelmeztetes"]["szoveges"]["bekezdesek"][1][0].startswith("Kritériumokat")
    l2 = letolto_mintakkal()
    i.run(IDO + datetime.timedelta(minutes=15), letolto=l2, kuldo=lambda *a: levelek.append(a))
    assert not any(u.endswith(".zip") for u in l2.hivasok)       # ugyanazok a fájlok: csak a mappalistát kérte le


def test_kieses_egy_ora_utan_egy_level_es_helyreallas(hely):
    levelek = []
    k = lambda t, s, f: levelek.append(t)  # noqa: E731
    i.run(IDO, letolto=letolto_mintakkal(), kuldo=k)
    for perc in (15, 30, 45):
        i.run(IDO + datetime.timedelta(minutes=perc), letolto=letolto_mintakkal(hibas={"open-meteo"}), kuldo=k)
    assert levelek == []                                            # 45 perc még türelmi idő
    i.run(IDO + datetime.timedelta(minutes=75), letolto=letolto_mintakkal(hibas={"open-meteo"}), kuldo=k)
    i.run(IDO + datetime.timedelta(minutes=90), letolto=letolto_mintakkal(hibas={"open-meteo"}), kuldo=k)
    assert len(levelek) == 1 and "Open-Meteo" in levelek[0] and "nem válaszol" in levelek[0]
    kimenet = json.loads((hely / "api" / "idojaras.json").read_text())
    assert kimenet["elorejelzes"]["frissitve"] == IDO.isoformat(timespec="minutes")   # a régi adat marad, a korával
    assert "idojaras:Open-Meteo" in i.napi_ellenorzes(IDO + datetime.timedelta(minutes=95))["gondok"]
    i.run(IDO + datetime.timedelta(minutes=105), letolto=letolto_mintakkal(), kuldo=k)
    assert len(levelek) == 2 and "helyreállt" in levelek[1]
    assert i.napi_ellenorzes(IDO + datetime.timedelta(minutes=110))["gondok"] == {}


def test_napi_ellenorzes_idozito_nem_fut(hely):
    assert "idojaras:idozito" in i.napi_ellenorzes(IDO)["gondok"]
    i.run(IDO, letolto=letolto_mintakkal(), kuldo=lambda *a: None)
    assert i.napi_ellenorzes(IDO + datetime.timedelta(hours=2))["gondok"] == {}
    assert "idojaras:idozito" in i.napi_ellenorzes(IDO + datetime.timedelta(hours=4))["gondok"]


def test_ismeretlen_szerkezet_egyszer_jelez(hely):
    furcsa = (f'<msg><leveloverone>yes</leveloverone>{ESEMENYTIPUSOK}<msgAreas/><x y="1"/></msg>').encode()
    levelek = []
    l1 = letolto_mintakkal({"/wahx/": _lista("wahx20261220_1800.xml.zip"),
                            "wahx20261220_1800.xml.zip": _zip("wahx20261220_1800.xml", furcsa)})
    i.run(IDO, letolto=l1, kuldo=lambda t, s, f: levelek.append(t))
    k = json.loads((hely / "api" / "idojaras.json").read_text())
    assert k["figyelmeztetes"]["riasztas"]["allapot"] == "ismeretlen"
    assert len(levelek) == 1 and "ismeretlen szerkezettel" in levelek[0]
    assert (hely / "idojaras" / "ismeretlen-wahx20261220_1800.xml").exists()
    l2 = letolto_mintakkal({"/wahx/": _lista("wahx20261220_1900.xml.zip"),
                            "wahx20261220_1900.xml.zip": _zip("wahx20261220_1900.xml", furcsa)})
    i.run(IDO + datetime.timedelta(minutes=15), letolto=l2, kuldo=lambda t, s, f: levelek.append(t))
    assert len(levelek) == 1                                         # fajtánként egyszer
