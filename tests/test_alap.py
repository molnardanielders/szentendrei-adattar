# SPDX-License-Identifier: EUPL-1.2
"""Alaptesztek: rendeletlista-feldolgozás, adattár-építés, keresés. Hálózat nélkül futnak.

Futtatás:  pip install -r requirements-dev.txt && python -m pytest -q
"""
import json

import pytest
from fastapi.testclient import TestClient

from api import app as api_app
from pipeline import epites, rendeletek

FORRAS = "https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/2026-os-rendeletek"

MINTA_HTML = """
<p><strong>Szentendre Város Önkormányzata Képviselő-testületének 6/2026. (III. 3.) önkormányzati rendelete
a távhőszolgáltatásról és a szolgáltatási díjak alkalmazásáról</strong></p>
<p><a href="https://ph.szentendre.hu/nextcloud/index.php/s/AAA">rendelet</a>
   <a href="https://ph.szentendre.hu/nextcloud/index.php/s/BBB">1. melléklet</a></p>
<p><strong>Szentendre Város Önkormányzata Képviselő-testületének 25/2026. (IX. 24.) önkormányzati rendelete
a járművel történő várakozás rendjéről</strong></p>
<p><strong>Szentendre Város Önkormányzata Képviselő-testületének 25/2026. (IX. 24.) önkormányzati rendelete
a járművel történő várakozás rendjéről</strong></p>
"""


def test_rendeletlista_feldolgozasa():
    lista = rendeletek.parse(MINTA_HTML, FORRAS)
    assert [t["id"] for t in lista] == ["rendelet-2026-06", "rendelet-2026-25"]  # a duplikátum kiesik
    tavho, parkolas = lista
    assert tavho["szam"] == "6/2026" and tavho["datum"] == "2026-03-03"
    assert tavho["url"].endswith("/AAA") and tavho["mellekletek"][0].endswith("/BBB")
    assert "közszolgáltatás" in tavho["temak"]
    assert parkolas["url"] == "" and parkolas["temak"] == ["parkolás"]  # link nélküli rendelet is bekerül
    assert all(t["forras"] == FORRAS for t in lista)


def test_ures_oldal_nem_uriti_ki_az_adattarat():
    assert rendeletek.parse("<html><body>Átalakult az oldal</body></html>", FORRAS) == []


@pytest.fixture
def adattar(tmp_path, monkeypatch):
    """Ideiglenes adattár két rendelettel; az építés és az API is ezt látja."""
    adatok, db = tmp_path / "adatok", tmp_path / "adattar.sqlite"
    (adatok / "rendeletek").mkdir(parents=True)
    (adatok / "szoveg").mkdir()
    lista = rendeletek.parse(MINTA_HTML, FORRAS)
    (adatok / "rendeletek" / "2026.json").write_text(json.dumps(lista, ensure_ascii=False), encoding="utf-8")
    (adatok / "szoveg" / "rendelet-2026-06.txt").write_text(
        "A távhőszolgáltató a díjat havonta számlázza.", encoding="utf-8")
    monkeypatch.setattr(epites, "ADATOK", adatok)
    monkeypatch.setattr(epites, "SITE_API", adatok / "api" / "v1")
    monkeypatch.setattr(epites, "DB_PATH", db)
    monkeypatch.setattr(api_app, "DB_PATH", db)
    epites.run()
    return adatok


def test_statikus_api(adattar):
    meta = json.loads((adattar / "api" / "v1" / "meta.json").read_text(encoding="utf-8"))
    assert meta["rendeletek"] == 2 and meta["teljes_szoveggel"] == 1 and meta["frissitve"]
    egy = json.loads((adattar / "api" / "v1" / "rendeletek" / "rendelet-2026-06.json").read_text(encoding="utf-8"))
    assert "havonta" in egy["szoveg"]


def test_kereses_ekezet_nelkul_is(adattar):
    kliens = TestClient(api_app.app)
    for q in ("távhő", "tavho", "SZÁMLÁZZA"):
        talalatok = kliens.get("/api/v1/kereses", params={"q": q}).json()["talalatok"]
        assert [t["id"] for t in talalatok] == ["rendelet-2026-06"], q
        assert talalatok[0]["van_szoveg"] is True
    parkolas = kliens.get("/api/v1/kereses", params={"q": "várakozás"}).json()["talalatok"]
    assert parkolas[0]["id"] == "rendelet-2026-25" and parkolas[0]["van_szoveg"] is False


def test_kereses_furcsa_bemenettel(adattar):
    kliens = TestClient(api_app.app)
    for q in ('"', "a", "') OR 1=1 --", "NEAR(x y)", "*", "é" * 500):
        r = kliens.get("/api/v1/kereses", params={"q": q})
        assert r.status_code == 200, q
    assert kliens.get("/api/v1/kereses", params={"q": "távhő", "limit": 9999}).status_code == 200


HATAROZAT_HTML = """<main>
<p><strong>1/2026. Előterjesztés a távhőszolgáltatáshoz szükséges gáz beszerzéséről</strong></p>
<p><a href="https://ph.szentendre.hu/nextcloud/index.php/s/HHH">Határozat</a></p>
<p><strong>62/2026.    Előterjesztés a Szentendre Város Egészségterv 2026. évi Cselekvési Programjáról</strong></p>
<p><a href="#">Határozat</a> <a href="#">Melléklet</a></p>
</main>"""


def test_hatarozatlista_es_datum():
    from pipeline import hatarozatok
    lista = hatarozatok.parse(HATAROZAT_HTML, FORRAS, 2026)
    assert [t["id"] for t in lista] == ["hatarozat-2026-001", "hatarozat-2026-062"]
    assert lista[0]["url"].endswith("/HHH") and not lista[0]["ures_link"]
    assert lista[1]["url"] == "" and lista[1]["ures_link"] is True
    assert "egészségügy" in lista[1]["temak"]
    szoveg = "KIVONAT ...\nSzentendre Város Önkormányzat Képviselő-testületének\n1/2026. (I.22.) Kt. sz. határozata:"
    assert epites.datum_szovegbol("1/2026", szoveg) == "2026-01-22"
    assert epites.datum_szovegbol("1/2026", "nincs benne dátum") == ""


def test_kereses_tipus_szerint(adattar, tmp_path):
    from pipeline import hatarozatok
    (adattar / "hatarozatok").mkdir()
    (adattar / "hatarozatok" / "2026.json").write_text(
        json.dumps(hatarozatok.parse(HATAROZAT_HTML, FORRAS, 2026), ensure_ascii=False), encoding="utf-8")
    epites.run()
    kliens = TestClient(api_app.app)
    mind = {t["tipus"] for t in kliens.get("/api/v1/kereses", params={"q": "távhő"}).json()["talalatok"]}
    assert mind == {"rendelet", "hatarozat"}
    csak = kliens.get("/api/v1/kereses", params={"q": "távhő", "tipus": "hatarozat"}).json()["talalatok"]
    assert [t["id"] for t in csak] == ["hatarozat-2026-001"]
    assert (adattar / "api" / "v1" / "hatarozatok" / "hatarozat-2026-062.json").exists()
