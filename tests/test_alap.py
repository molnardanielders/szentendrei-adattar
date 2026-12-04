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


TERVEZET_HTML = """<main>
<div data-type="tinymce"><div class="wysiwyg-content"><h2>A képviselő-testület 2026. december 17-i ülésén tárgyalandó társadalmi vitára bocsátott rendelettervezet</h2>
<p>A pirotechnikai eszközök felhasználásának szabályozásáról szóló rendelettervezet véleményezésére nyílik lehetőség.</p>
<p>A véleményeket <strong>2026. december 2-án, szerdán 16:00 óráig</strong> a</p>
<p><a href="mailto:Mailto:jegyzo@szentendre.hu">jegyzo@szentendre.hu</a> e-mail címre várjuk.</p></div></div>
<div data-type="download_file"><span class="font-bold">Pirotechnikai eszközök szabályozásáról</span><button>Megnézem</button></div>
</main>
<script>[{"url":1,"name":2},"https:\\u002F\\u002Fph.szentendre.hu\\u002Fnextcloud\\u002Findex.php\\u002Fs\\u002FTTT","Pirotechnikai eszközök szabályozásáról"]</script>"""


def test_tervezetek():
    from pipeline import tervezetek
    lista = tervezetek.parse(TERVEZET_HTML)
    assert len(lista) == 1
    t = lista[0]
    assert t["datum"] == "2026-12-17" and t["hatarido"] == "2026-12-02T16:00"
    assert t["velemeny_email"] == "jegyzo@szentendre.hu"
    assert t["url"] == "https://ph.szentendre.hu/nextcloud/index.php/s/TTT"
    assert t["id"].startswith("tervezet-2026-12-17-pirotechnikai")


def test_hatalyos_lista_es_jogszabalytar():
    from pipeline import hatalyos
    html = """<main>
    <p><strong>Szentendre Város Önkormányzata Képviselő-testületének 4/2026. (II. 17.) önkormányzati rendelete a költségvetésről</strong></p>
    <a href="https://or.njt.hu/eli/731290/r/2026/4">Rendelet</a>
    <p><strong>Szentendre Város Önkormányzat Képviselő-testületének 12/2010. (IV.15.) Önk. sz. rendelete az állattartásról</strong></p>
    <a href="https://njt.jog.gov.hu/jogszabaly/2010-12-SP-5Y420.0">Rendelet</a>
    <p><strong>Társulási hulladékgazdálkodási terv</strong></p>
    <a href="https://ph.szentendre.hu/nextcloud/index.php/s/ABC">Rendelet</a></main>"""
    lista = {t["id"]: t for t in hatalyos.parse(html)}
    assert lista["hatalyos-2026-04"]["njt_url"] == "https://njt.jog.gov.hu/jogszabaly/2026-4-SP-5Y420"
    assert lista["hatalyos-2010-12"]["njt_url"] == "https://njt.jog.gov.hu/jogszabaly/2010-12-SP-5Y420"  # „.0” nélkül
    assert lista["hatalyos-2010-12"]["datum"] == "2010-04-15"
    assert lista["hatalyos-egyeb-ABC"]["njt_url"] == ""
    njt = """<div id="jogszab"><div class="changeVersionParent">x</div><h1>Cím</h1><div class="hataly">2026.11.04.</div>
    <div class="szakasz">1. § A rendelet <span class="fnSup">1</span> hatálya kiterjed mindenkire, aki Szentendrén lakik vagy itt dolgozik, és ezt a mondatot elég hosszúra írjuk.</div>
    <a class="resource_link" href="/document/aa/x.pdf">1. melléklet</a><div class="footnote">1 Módosította a 16/2026. rendelet.</div></div>"""
    idoallapot, szoveg, mell = hatalyos.njt_szoveg(njt)
    assert idoallapot == "2026-11-04" and mell == ["https://njt.jog.gov.hu/document/aa/x.pdf"]
    assert "A rendelet [1] hatálya" in szoveg and "Lábjegyzetek" in szoveg and "changeVersion" not in szoveg
