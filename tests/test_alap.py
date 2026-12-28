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


class _HamisValasz:
    status_code = 200

    def __init__(self, adat):
        self._adat = adat

    def json(self):
        return self._adat


@pytest.fixture
def mi_kereso(adattar, tmp_path, monkeypatch):
    """Az MI-kereső hálózat nélkül: a Claude-hívást egy hamis kliens válaszolja meg, a keret ideiglenes fájlban."""
    from api import keret
    monkeypatch.setattr(keret, "KERET_DB", tmp_path / "keret.sqlite")
    monkeypatch.setattr(api_app, "API_KEY", "teszt")
    monkeypatch.setattr(api_app, "NYILVANOS", True)
    monkeypatch.setattr(api_app, "NYILVANOS_MODELLEK", ["haiku", "sonnet"])
    elkuldott = {}

    class HamisKliens:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            elkuldott.update(json)
            return _HamisValasz({"content": [{"type": "text", "text": "A díjat **havonta** számlázzák [1]. Rossz hivatkozás [7]."}],
                                 "usage": {"input_tokens": 5000, "output_tokens": 400}})

    monkeypatch.setattr(api_app.httpx, "AsyncClient", HamisKliens)
    return elkuldott, keret


def test_mi_kereso_valasz_forrassal_es_koltseggel(mi_kereso):
    elkuldott, keret = mi_kereso
    kliens = TestClient(api_app.app)
    assert kliens.get("/api/v1/kerdes/allapot").json()["elerheto"] is True
    d = kliens.post("/api/v1/kerdes", json={"kerdes": "Milyen gyakran számlázza a távhőt a szolgáltató?"}).json()
    assert elkuldott["model"] == "claude-haiku-5-5"
    assert "havonta számlázza" in elkuldott["messages"][-1]["content"]  # a dokumentum szövege a modell elé kerül
    assert [f["id"] for f in d["forrasok"]] == ["rendelet-2026-06"] and d["forrasok"][0]["n"] == 1
    a = keret.allapot()
    assert a["havi_kerdes"] == 1 and abs(a["havi_usd"] - (5000 * 0.10 + 400 * 0.50) / 1e6) < 1e-9


def test_mi_kereso_keret_elfogyott(mi_kereso, monkeypatch):
    _, keret = mi_kereso
    monkeypatch.setattr(keret, "NAPI_USD", 0.0)
    kliens = TestClient(api_app.app)
    assert kliens.get("/api/v1/kerdes/allapot").json()["elerheto"] is False
    r = kliens.post("/api/v1/kerdes", json={"kerdes": "távhő számlázás"})
    assert r.status_code == 503 and "keret" in r.json()["detail"]


def test_mi_kereso_talalat_nelkul_nem_hiv_modellt(mi_kereso):
    elkuldott, _ = mi_kereso
    d = TestClient(api_app.app).post("/api/v1/kerdes", json={"kerdes": "Mikor lesz űrhajóskiállítás?"}).json()
    assert d["forrasok"] == [] and not elkuldott


def test_reszletek_a_relevans_bekezdest_tartja_meg():
    szoveg = "Cím\n" + "\n".join(f"{i}. § Általános szabály, semmi különös itt." for i in range(300)) + "\n301. § A parkolási díj 400 forint óránként.\n"
    ki, _ = api_app.reszletek(szoveg, api_app.szotovek("Mennyi a parkolási díj?"), keret=1500)
    assert ki.startswith("Cím") and "400 forint" in ki and "[…]" in ki and len(ki) < 2000


def test_mi_kereso_mistral_eu_vegpont(adattar, tmp_path, monkeypatch):
    from api import keret
    monkeypatch.setattr(keret, "KERET_DB", tmp_path / "keret.sqlite")
    monkeypatch.setattr(api_app, "NYILVANOS_MODELLEK", ["mistral"])
    monkeypatch.setattr(api_app, "MISTRAL_API_KEY", "teszt")
    monkeypatch.setattr(api_app, "API_KEY", "")
    monkeypatch.setattr(api_app, "NYILVANOS", True)
    hivas = {}

    class HamisKliens:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            hivas.update(url=url, json=json)
            return _HamisValasz({"choices": [{"message": {"content": "Havonta számlázzák [1]."}}],
                                 "usage": {"prompt_tokens": 1000, "completion_tokens": 100}})

    monkeypatch.setattr(api_app.httpx, "AsyncClient", HamisKliens)
    kliens = TestClient(api_app.app)
    allapot = kliens.get("/api/v1/kerdes/allapot").json()
    assert allapot["alapertelmezett"] == "mistral" and allapot["modellek"][0]["eu"] is True
    assert allapot["modellek"][0]["cimke"] == "Mistral Large (EU, lassabb)" and allapot["modellek"][0]["lassu"] is True
    d = kliens.post("/api/v1/kerdes", json={"kerdes": "távhő számlázás"}).json()
    assert hivas["url"].startswith("https://api.eu.mistral.ai/") and hivas["json"]["messages"][0]["role"] == "system"
    assert d["modell"] == "mistral-large-4-0" and d["forrasok"][0]["n"] == 1 and "_usd" not in d
    assert keret.allapot()["havi_kerdes"] == 1
    assert abs(keret.koltseg(1000, 100, api_app.MODELLEK["mistral"]["ar"]) - (1000 * 0.77 + 100 * 2.31) / 1e6) < 1e-12


def test_mi_kereso_alapbol_nem_nyilvanos(monkeypatch):
    monkeypatch.setattr(api_app, "API_KEY", "teszt")
    monkeypatch.setattr(api_app, "NYILVANOS", False)
    kliens = TestClient(api_app.app)
    assert kliens.get("/api/v1/kerdes/allapot").json()["elerheto"] is False
    assert kliens.post("/api/v1/kerdes", json={"kerdes": "távhő"}).status_code == 503


def test_mi_kereso_modellvalasztas(mi_kereso):
    elkuldott, keret = mi_kereso
    kliens = TestClient(api_app.app)
    a = kliens.get("/api/v1/kerdes/allapot").json()
    assert [m["kulcs"] for m in a["modellek"]] == ["haiku", "sonnet"] and a["alapertelmezett"] == "haiku"
    assert a["modellek"][0]["cimke"] == "Claude Haiku 5.5" and a["modellek"][0]["lassu"] is False
    d = kliens.post("/api/v1/kerdes", json={"kerdes": "távhő számlázás", "modell": "sonnet"}).json()
    assert elkuldott["model"] == "claude-sonnet-5-5" and "temperature" not in elkuldott
    assert elkuldott["output_config"] == {"effort": "medium"} and d["modell_nev"] == "Claude Sonnet 5.5"
    assert "sonnet" in keret.modellenkent()
    r = kliens.post("/api/v1/kerdes", json={"kerdes": "távhő", "modell": "opus"})  # kutatóknak lesz, nyilvánosan nem
    assert r.status_code == 400
    assert "magázd" in api_app.UTASITAS


def test_vegyes_irasu_szo_javitasa_cirill_idezet_marad():
    # „órадíj”: latin szóban cirill а és д (a modell elcsúszása); a „Благовештенска” tisztán cirill idézet
    szoveg = "A parkolás órадíja 600 Ft. A templom neve: Благовештенска црква. A kеrеsés gyors."
    javitott, gyanus = api_app.vegyes_irasok(szoveg)
    assert "óraдíja" in javitott and gyanus == ["óraдíja"]        # az а javítva, a nem egyértelmű д csak jelezve
    assert "Благовештенска црква" in javitott                      # tisztán cirill: érintetlen
    assert "A keresés gyors." in javitott                            # cirill е → latin e
    assert api_app.vegyes_irasok("Tiszta magyar szöveg, ékezetekkel: őrült ügy.")[1] == []


def test_reszletek_oldalszam_es_paragrafus():
    # PDF-szöveg: az oldalakat lapdobás (\f) választja el
    pdf = "Cím\n1. § Bevezetés.\n" + "\f".join(
        ["\n".join(f"Általános rendelkezés {o}-{i}, semmi különös." for i in range(40)) for o in range(1, 3)]
        + ["A parkolási díj 400 forint óránként.\n" + "\n".join("Egyéb szöveg." for _ in range(30))])
    ki, helyek = api_app.reszletek(pdf, api_app.szotovek("Mennyi a parkolási díj?"), keret=1500)
    assert helyek == ["3. oldal"] and "[3. oldal]" in ki and "400 forint" in ki and "\f" not in ki
    # Jogszabálytár-szöveg: nincs oldal, a szakaszt adjuk meg
    njt = "Cím\n" + "\n".join(f"{n}. § " + "Általános szabály. " * 30 for n in range(1, 9)) + "\n9. § A parkolási díj 400 forint.\n"
    ki, helyek = api_app.reszletek(njt, api_app.szotovek("parkolási díj"), keret=1500)
    assert helyek == ["9. §"]
    # rövid szöveg: az egész megy, a hely mégis kiderül
    assert api_app.reszletek("A\f\fparkolási díj 300 Ft", ["parkol"])[1] == ["3. oldal"]


def test_pdf_oldalhatar_megmarad():
    from pipeline import szovegek

    class Oldal:
        def __init__(self, t):
            self.t = t

        def extract_text(self):
            return self.t

    class Olvaso:
        def __init__(self, _):
            self.pages = [Oldal("első"), Oldal(""), Oldal("harmadik")]

    import pytest as _p
    mp = _p.MonkeyPatch()
    mp.setattr(szovegek, "PdfReader", Olvaso)
    try:
        assert szovegek.kinyer(b"%PDF-1.7 ...") == "első\f\fharmadik"  # az üres oldal is számít
    finally:
        mp.undo()


# --- Közterület-adat (OpenStreetMap + városi jegyzék + parkolási melléklet) ---

JEGYZEK_SZOVEG = "1. melléklet\nA\nKözterület neve\n1\nTAVASZ\nutca\n2\nBOLGÁR\nutca\n3\nBOLGÁR\nköz\n4\nBOGDÁNYI\nút\n5\nÁPRILY LAJOS\ntér\n"
PARKOLAS_SZOVEG = """1. melléklet a 29/2018. (XII.17.) önkormányzati rendelethez[88]
Szentendre Város közigazgatási területén kialakított díjköteles várakozási területek
1. A védett övezetekbe tartozó díjköteles várakozási területek
1.1. Az I. védett övezet:
1.1.3.[91] a Bogdányi utca Rév utca és Dézsma utca közötti szakaszára csatlakozó mellékutcák, kivéve a Szerb utca
1.2. A II. védett övezet
1.2.9.[93] Szerb utca
3.[96] A II. parkoló zónába tartozó díjköteles várakozási területek:
3.10. a Kossuth Lajos utca a Bolgár utcától a Római sánc közig,
3.11. a Bolgár utca teljes hosszában,
2. melléklet a 29/2018. (XII.17.) önkormányzati rendelethez
"""


def _ut(i, nev, nodes, **tags):
    return {"type": "way", "id": i, "tags": {"name": nev, "highway": "residential", **tags}, "nodes": nodes,
            "geometry": [{"lat": 47.66, "lon": 19.07}, {"lat": 47.68, "lon": 19.07}]}


OSM_MINTA = {"elements": [_ut(1, "Tavasz utca", [1, 2]), _ut(2, "Bolgár utca", [3, 4]), _ut(3, "Bolgár köz", [4, 5]),
                          _ut(4, "Bogdányi út", [10, 11, 12]), _ut(5, "Ady Endre utca", [12, 20], oneway="yes"),
                          _ut(6, "Szerb utca", [11, 21]), _ut(7, "Kossuth Lajos utca", [3, 30])]}


def test_kozteruletek_feldolgozasa():
    from pipeline import kozteruletek as kt
    assert kt.jegyzek_feldolgoz(JEGYZEK_SZOVEG) == ["Áprily Lajos tér", "Bogdányi út", "Bolgár köz", "Bolgár utca", "Tavasz utca"]
    osm = kt.osm_feldolgoz(OSM_MINTA)
    assert osm["bolgar utca"]["csatlakozik"] == ["Bolgár köz", "Kossuth Lajos utca"]  # közös csomópont
    assert osm["ady endre utca"]["egyiranyu_osm"] == "igen" and osm["tavasz utca"]["egyiranyu_osm"] == "nem"
    tetelek = {t["nev"]: t for t in kt.egyesit(osm, kt.jegyzek_feldolgoz(JEGYZEK_SZOVEG))}
    assert tetelek["Áprily Lajos tér"]["osm"] is False and tetelek["Áprily Lajos tér"]["varosi_jegyzek"] is True
    assert tetelek["Szerb utca"]["varosi_jegyzek"] is False


@pytest.fixture
def kozteruleti_adat(tmp_path, monkeypatch):
    import sqlite3

    from api import kozterulet
    from pipeline import kozteruletek as kt
    db = tmp_path / "kt.sqlite"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE dokumentum (id TEXT, szoveg TEXT)")
        con.execute("INSERT INTO dokumentum VALUES (?, ?)", (kozterulet.PARKOLASI_DOK, PARKOLAS_SZOVEG))
    api_dir = tmp_path / "v1"
    api_dir.mkdir()
    tetelek = kt.egyesit(kt.osm_feldolgoz(OSM_MINTA), kt.jegyzek_feldolgoz(JEGYZEK_SZOVEG))
    (api_dir / "kozteruletek.json").write_text(json.dumps({"kozteruletek": tetelek}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(kozterulet, "DB_PATH", db)
    monkeypatch.setattr(kozterulet, "SITE_API", api_dir)
    monkeypatch.setitem(kozterulet._tar, "mtime", None)
    from api import utcalap
    monkeypatch.setattr(utcalap, "ADATOK", tmp_path)  # a közterület-oldalak adatlapja (itt nincs: az adatbázisból)
    return kozterulet


def test_kozterulet_kontextus(kozteruleti_adat):
    kz = kozteruleti_adat
    k = kz.kontextus("Mennyi a parkolási díj a Tavasz utcában?")
    assert "Tavasz utca: létező közterület" in k and "az 1. mellékletben (díjköteles várakozási területek) nem szerepel" in k
    k = kz.kontextus("A Bolgár utca melyik parkolási zónához tartozik?")
    assert "3.11. pont (II. parkolózóna; érintett)" in k and "3.10. pont (II. parkolózóna; határolóként" in k
    assert "Bolgár köz:" not in k  # azonos nevű, más jellegű közterületet nem keverünk össze
    k = kz.kontextus("Lehet parkolni a Szerb utcában?")
    assert "1.1.3. pont (I. védett övezet; kivételként említve" in k and "1.2.9. pont (II. védett övezet; érintett)" in k
    assert "ilyen nevű közterület" not in k  # a „parkolni” és a mondatkezdő „Lehet” nem utcanév
    k = kz.kontextus("Az Ady Endre utcában kell fizetni?")
    assert "csatlakozik ehhez az úthoz" in k and "Egyirányú az OpenStreetMap szerint: igen" in k
    k = kz.kontextus("A Bogdányi utcában hol lehet parkolni?")  # a térképen „Bogdányi út”
    assert "Bogdányi út: létező közterület" in k and "a pont a hozzá csatlakozó mellékutcákról szól" in k
    k = kz.kontextus("A Lekvár utca mióta egyirányú?")
    assert "„Lekvár utca”: ilyen nevű közterület" in k
    assert kz.kontextus("Mennyibe kerül a parkolás a belvárosban?") == ""


UJ_PARKOLAS_SZOVEG = """1. melléklet a 31/2026. (XI. 30.) önkormányzati rendelethez
A várakozási övezet és az egyes zónák területi meghatározása
 A B C
1 kategória területi meghatározás megjegyzés
2 I. zóna, védett
övezet

3  Fő tér 10 perces korlát
4  Szerb köz 10 perces korlát
5  Alkotmány utca a Templom domb feljáró és Kívánság
tér között

6  Janicsár utca\f19
7 II. zóna
8  Tavasz utca
9 IV . zóna
10  Bolgár utca 2 órás időkorlát
11  Kossuth Lajos utca  2 órás időkorlát21
2. melléklet a 31/2026. (XI. 30.) önkormányzati rendelethez
P+R terület meghatározása
"""


def test_kozterulet_uj_parkolasi_rendelet_hatalybalepese(kozteruleti_adat, monkeypatch):
    """A kihirdetett új parkolási rendelet: előtte mindkét melléklet a nappal, a hatályba lépéstől csak az új."""
    import datetime
    import sqlite3
    kz = kozteruleti_adat
    with sqlite3.connect(kz.DB_PATH) as con:
        con.execute("DROP TABLE dokumentum")
        con.execute("CREATE TABLE dokumentum (id TEXT, szam TEXT, szoveg TEXT, extra TEXT)")
        con.execute("INSERT INTO dokumentum VALUES (?,?,?,?)", (kz.PARKOLASI_DOK, "29/2018", PARKOLAS_SZOVEG, json.dumps(
            {"hatalyat_veszti": "2027-01-01", "helyebe": "31/2026.", "helyebe_id": "rendelet-2026-31"})))
        con.execute("INSERT INTO dokumentum VALUES (?,?,?,?)", ("rendelet-2026-31", "31/2026", UJ_PARKOLAS_SZOVEG,
                                                                json.dumps({"hatalyba_lep": "2027-01-01"})))
    monkeypatch.setitem(kz._tar, "melleklet", {})
    pontok = kz._melleklet("rendelet-2026-31")
    assert [p["zona"] for p in pontok] == ["I. zóna, védett övezet"] * 4 + ["II. zóna"] + ["IV. zóna"] * 2
    assert pontok[2]["szoveg"] == "Alkotmány utca a Templom domb feljáró és Kívánság tér között"
    assert pontok[3]["szoveg"] == "Janicsár utca" and pontok[6]["szoveg"] == "Kossuth Lajos utca 2 órás időkorlát"
    assert [r["id"] for r in kz.parkolasi_rendeletek("2026-12-20")] == [kz.PARKOLASI_DOK, "rendelet-2026-31"]
    assert [r["id"] for r in kz.parkolasi_rendeletek("2027-01-01")] == ["rendelet-2026-31"]

    class Nap(datetime.datetime):
        ertek = datetime.datetime(2026, 12, 20, 12)

        @classmethod
        def now(cls, tz=None):
            return cls.ertek.replace(tzinfo=tz)
    monkeypatch.setattr(kz.datetime, "datetime", Nap)
    k = kz.kontextus("Mennyi a parkolási díj a Tavasz utcában?")
    assert "Parkolási rendelet (29/2018.): az 1. mellékletben" in k and "hatályba lép: 2027. január 1." in k
    assert "Parkolási rendelet (31/2026.), 2027. január 1-jétől hatályos, 1. melléklet:\n  8. sor (II. zóna; érintett)" in k
    Nap.ertek = datetime.datetime(2027, 1, 2, 12)
    k = kz.kontextus("A Bolgár utca melyik parkolási zónához tartozik?")
    assert "29/2018" not in k and "10. sor (IV. zóna; érintett): „Bolgár utca 2 órás időkorlát”" in k


def test_hatalyba_lepes_es_hatalyon_kivul_helyezes():
    from pipeline import hatalyba
    szoveg = ("47. § Hatályát veszti a járművel történő várakozás rendjéről szóló 29/2018. (XII.17.) önkormányzati "
              "rendelet. 48. § Hatályát veszti a behajtás rendjéről szóló 2/2019. (I.22.) önkormányzati rendelet "
              "módosításáról szóló 2/2021. (II.1) önkormányzati rendelet egyes rendelkezéseinek a hatályba nem lépéséről "
              "szóló 17/2021. (IV .29.) önkormányzati rendelet. 49. § Hatályát veszti a közterületekről szóló 25/2016. "
              "(V.1.) önkormányzati rendelet 5. §-a. 51. § Ez a rendelet 2027. január 1-jén lép hatályba.")
    assert hatalyba.hatalyba_lepes(szoveg, "2026-11-30") == "2027-01-01"
    assert hatalyba.hatalyon_kivul_helyezett(szoveg) == ["29/2018", "17/2021"]  # a részleges (5. §-a) nem számít
    assert hatalyba.hatalyba_lepes("2. § Ez a rendelet a kihirdetését követő napon lép hatályba.", "2026-03-31") == "2026-04-01"
    assert hatalyba.hatalyba_lepes("3. § (1) E rendelet 2026. május 1. napján lép hatályba.") == "2026-05-01"
    tetelek = [
        {"id": "rendelet-2026-31", "tipus": "rendelet", "szam": "31/2026", "datum": "2026-11-30", "szoveg": szoveg},
        {"id": "hatalyos-2018-29", "tipus": "hatalyos", "szam": "29/2018", "datum": "2018-12-17", "szoveg": "x"},
        {"id": "rendelet-2018-29", "tipus": "rendelet", "szam": "29/2018", "datum": "2018-12-17", "szoveg": ""},
        {"id": "rendelet-2016-25", "tipus": "rendelet", "szam": "25/2016", "datum": "2016-05-01", "szoveg": ""}]
    assert hatalyba.jelol(tetelek) == 2
    assert tetelek[1]["hatalyat_veszti"] == "2027-01-01" and tetelek[1]["helyebe"] == "31/2026."
    assert tetelek[2]["helyebe_id"] == "rendelet-2026-31" and "hatalyat_veszti" not in tetelek[3]


def test_mi_kereso_uj_rendelet_jelzese():
    from api import app as a
    uj = {"id": "rendelet-2026-31", "tipus": "rendelet", "cim": "… a járművel történő behajtás és várakozás rendjéről",
          "szam": "31/2026", "datum": "2026-11-30", "hatalyba_lep": "2027-01-01", "hatalyon_kivul_helyezi": ["29/2018"]}
    regi = {"id": "hatalyos-2018-29", "tipus": "hatalyos", "cim": "…", "szam": "29/2018", "datum": "2018-12-17",
            "hatalyat_veszti": "2027-01-01", "helyebe": "31/2026."}
    assert "még nem hatályos rendelet (hatályba lép: 2027. január 1.)" in a.regi_jelzes(uj, "2026-12-20")
    assert "hatályát veszti: 2027. január 1., helyébe a 31/2026. rendelet lép" in a.regi_jelzes(regi, "2026-12-20")
    assert "hatályos új rendelet (hatályba lépett: 2027. január 1.)" in a.regi_jelzes(uj, "2027-01-01")
    assert a.regi_jelzes(regi, "2027-01-01").startswith(" – nem hatályos (hatályát vesztette: 2027. január 1.")
    assert not a.uj_rendelet(uj, "2029-02-01")  # két év után már nem „új”


def test_mi_kereso_kozterulet_forrassal(mi_kereso, kozteruleti_adat):
    elkuldott, _ = mi_kereso
    d = TestClient(api_app.app).post("/api/v1/kerdes", json={"kerdes": "Mennyi a távhő díja a Tavasz utcában?"}).json()
    uzenet = elkuldott["messages"][-1]["content"]
    assert 'tipus="utcalap – közterület' in uzenet and "Tavasz utca: létező közterület" in uzenet
    assert "Ellenőrzött források" in uzenet  # az utcalap lefedettségi sora
    assert d["forrasok"][0]["n"] == 1  # a dokumentum továbbra is az 1-es; az utcalap a lista végén
    assert any(t["tipus"] == "kozterulet" for t in d["forrasok"] + d["tovabbi"])


def test_overpass_tovabblep_masik_szerverre(monkeypatch):
    from pipeline import kozteruletek as kt

    class V:
        def __init__(self, kod, tipus, szoveg, adat=None):
            self.status_code, self.headers, self.text, self._adat = kod, {"Content-Type": tipus}, szoveg, adat

        def json(self):
            return self._adat

    valaszok = iter([V(502, "text/plain", "# 502 Gateway Timeout ... at capacity"),
                     V(200, "text/html", "<html>runtime error</html>"),
                     V(200, "application/json", "", OSM_MINTA)])
    monkeypatch.setattr(kt.requests, "post", lambda *a, **k: next(valaszok))
    monkeypatch.setattr(kt, "OVERPASS_URLOK", ["https://a", "https://b"])
    monkeypatch.setattr(kt, "VARAKOZAS", [0, 0])
    monkeypatch.setattr(kt.time, "sleep", lambda s: None)
    assert kt.osm_letolt() is OSM_MINTA  # 1. kör: a telített és a hibás szerver; 2. kör: sikerül


# --- Hulladéknaptár ---

def test_hulladeknaptar_kontextus():
    import datetime

    from api import hulladek as h
    ma = datetime.date(2026, 12, 6)
    assert h.kontextus("Mennyi a parkolási díj a Tavasz utcában?", ["Tavasz utca"], ma) == ""  # nem hulladékkérdés
    k = h.kontextus("A Tavasz utcában melyik napon viszik el a szemetet?", ["Tavasz utca"], ma)
    assert "K1/K3 körzet, gyűjtési nap: kedd" in k and "december 8., december 22." in k and "reggel 4 óráig" in k
    assert "kommunális (vegyes) hulladék gyűjtési napja: kedd" in k
    assert "hétfő vagy szerda" in h.kontextus("Mikor viszik a szemetet az Attila utcában?", ["Attila utca"], ma)
    k = h.kontextus("Zöldhulladék a Barackos úton?", ["Barackos út"], ma)  # két szakasz, két körzet; az egyik elírással
    assert "H1/H3 körzet" in k and "H2/H4 körzet" in k and "Szüret utca - Cseresznyés között" in k
    assert "K1/K3" in h.kontextus("Mikor viszik a szelektívet a Móricz Zsigmond utcában?", ["Móricz Zsigmond utca"], ma)
    k = h.kontextus("Mikor lesz lomtalanítás?", [], ma)
    assert "előre egyeztetett időpontban" in k and "+36 1 776 7777" in k
    # 2027: a kérdés napjának éve számít; a forrás februári hibájára csak addig figyelmeztet, amíg érinti a választ
    k = h.kontextus("Mikor viszik a szelektívet a Tavasz utcában?", ["Tavasz utca"], datetime.date(2027, 1, 20))
    assert "hulladéknaptára, 2027" in k and "Figyelem (K1/K3)" in k and "2027. évi naptára szerint" in k
    k = h.kontextus("Mikor viszik a szelektívet a Tavasz utcában?", ["Tavasz utca"], datetime.date(2027, 3, 1))
    assert "március 2." in k and "Figyelem (K1/K3)" not in k
    h._tar["ev"] = None


def test_hulladeknaptar_adatfajl_ellenorzese():
    """Minden emberi naptárfájl átmegy a gépi ellenőrzésen; a forrás ismert hibái csak felsorolva maradhatnak benne."""
    import json

    from api.hulladek import FORRAS_MAPPA
    from pipeline.hulladeknaptar_kinyero import ellenorzes
    fajlok = {}
    for f in FORRAS_MAPPA.glob("hulladeknaptar-szentendre-*.json"):
        adat = json.loads(f.read_text(encoding="utf-8"))
        fajlok[adat["ev"]] = adat
    assert fajlok
    for ev, adat in fajlok.items():
        for kz in adat["korzetek"]:
            assert len(kz["szelektiv"]) == 12 and len(kz["zold"]) == 12 and kz["utcak"]
        hibak = ellenorzes(adat, fajlok.get(ev - 1))
        assert sorted(hibak) == sorted(adat.get("elfogadott_hibak", [])), (ev, hibak)
        for fm in adat.get("figyelmeztetesek", []):  # a figyelmeztetés létező körzetre vonatkozik
            assert fm["korzet"] in {kz["korzet"] for kz in adat["korzetek"]}


def _naptar(ev, korzetek=None):
    """Kis, szabályos próbanaptár: két körzet, minden dátum a körzet napjára esik."""
    import calendar
    nevek = korzetek or [("H1/H3", "Hétfő", 0), ("K1/K3", "Kedd", 1)]
    kz = []
    for nev, nap, hetnap in nevek:
        honapok = [[d for d in range(1, calendar.monthrange(ev, h)[1] + 1) if calendar.weekday(ev, h, d) == hetnap][::2]
                   for h in range(1, 13)]
        kz.append({"korzet": nev, "nap": nap, "szelektiv": [list(x) for x in honapok], "zold": [list(x) for x in honapok],
                   "utcak": [f"{nev} utca {i}" for i in range(12)]})
    return {"ev": ev, "forras": f"https://pelda.hu/{ev}_Szentendre_Hulladeknaptar{ev}.pdf", "altalanos": {},
            "korzetek": kz, "vegyes": {"napok": {"Hétfő": [f"Utca {i}" for i in range(120)]}}}


def test_hulladeknaptar_ellenorzes_megfogja_a_hibakat():
    from pipeline.hulladeknaptar_kinyero import ellenorzes
    elozo, jo = _naptar(2026), _naptar(2027)
    assert ellenorzes(jo, elozo) == []
    rossz = _naptar(2027)
    rossz["korzetek"][0]["szelektiv"][2] = [2]           # 2027. március 2. kedd, nem hétfő
    rossz["korzetek"][1]["szelektiv"][5] = []            # üres hónap
    rossz["korzetek"][1]["utcak"] = ["Más utca"] * 12    # az utcák nem egyeznek az előző évvel
    hibak = " | ".join(ellenorzes(rossz, elozo))
    assert "2027-03-02 nem hétfő" in hibak and "K1/K3" in hibak and len(ellenorzes(rossz, elozo)) >= 3
    jan = _naptar(2027)
    jan["korzetek"][0]["zold"][0] = [5]                  # januári fenyőfagyűjtés más napon: megengedett
    assert ellenorzes(jan, elozo) == []


def test_hulladek_figyelo_uj_naptar_hatarido_es_hiba(tmp_path, monkeypatch):
    import datetime
    from types import SimpleNamespace

    from api import hulladek as h
    from pipeline import archiv, hulladek_figyelo as hf
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(h, "GEPI_MAPPA", tmp_path / "hulladek")
    monkeypatch.setattr(hf, "GEPI_MAPPA", tmp_path / "hulladek")
    monkeypatch.setattr(h, "FORRAS_MAPPA", tmp_path / "forrasok")
    monkeypatch.setattr(hf, "FORRAS_MAPPA", tmp_path / "forrasok")
    monkeypatch.setattr(hf, "ALLAPOT", tmp_path / "hulladek" / "_allapot.json")
    monkeypatch.setattr(hf, "ellenorzes_rogzit", lambda *a, **k: None)
    (tmp_path / "forrasok").mkdir()
    regi = _naptar(2026)
    (tmp_path / "forrasok" / "hulladeknaptar-szentendre-2026.json").write_text(json.dumps(regi), encoding="utf-8")
    pdfek = {}

    def letolto(url, timeout=0):
        if url == hf.OLDAL:
            return SimpleNamespace(text="".join(f'<a href="{u}">x</a>' for u in [regi["forras"], *pdfek]))
        return SimpleNamespace(content=b"%PDF-1.4 " + url.encode())

    # december 15. előtt nincs gond; utána határidő-riasztás, ha nincs új naptár
    assert hf.run(datetime.date(2026, 12, 10), letolto)["gondok"] == {}
    assert "hulladeknaptar:hatarido:2027" in hf.run(datetime.date(2026, 12, 16), letolto)["gondok"]
    # jön a 2027-es: hibás kiolvasás → riasztás, nem lép életbe, másnap nem töltjük le újra
    url = "https://pelda.hu/2027/2000_Szentendre_Hulladeknaptar2027.pdf"
    pdfek[url] = 1
    hibas = _naptar(2027)
    hibas["korzetek"][0]["szelektiv"][2] = [2]
    monkeypatch.setattr(hf, "kinyer", lambda *a, **k: hibas)
    e = hf.run(datetime.date(2026, 12, 16), letolto)
    assert "hulladeknaptar:hibas:2027" in e["gondok"] and e["feldolgozva"] == []
    assert not (tmp_path / "hulladek" / "hulladeknaptar-szentendre-2027.json").exists()
    monkeypatch.setattr(hf, "kinyer", lambda *a, **k: 1 / 0)  # ha újra letöltené, kivétel lenne
    assert "hulladeknaptar:hibas:2027" in hf.run(datetime.date(2026, 12, 17), letolto)["gondok"]
    # a szolgáltató javított PDF-et tesz ki: hibátlan → gépi fájl, esemény, a kereső januártól ezt használja
    url2 = url.replace(".pdf", "_javitott.pdf")
    pdfek.clear()
    pdfek[url2] = 1
    jo = _naptar(2027)
    jo["forras"] = url2
    monkeypatch.setattr(hf, "kinyer", lambda *a, **k: jo)
    e = hf.run(datetime.date(2026, 12, 18), letolto)
    assert e["feldolgozva"] == [2027] and e["esemenyek"] and not any("2027" in g for g in e["gondok"])
    h._tar["ev"] = None
    assert h.betolt(2027)["forras"] == url2 and h.betolt(2026)["ev"] == 2026
    # ha az évre emberi fájl is van, az számít; egy újabb PDF-változat csak jelzést ad
    ember = _naptar(2027)
    ember["forras"] = url2
    ember["kezi"] = True
    (tmp_path / "forrasok" / "hulladeknaptar-szentendre-2027.json").write_text(json.dumps(ember), encoding="utf-8")
    h._tar["ev"] = None
    assert h.betolt(2027).get("kezi")
    pdfek["https://pelda.hu/2027/2000_Szentendre_Hulladeknaptar2027_v3.pdf"] = 1
    assert "hulladeknaptar:modosult:2027" in hf.run(datetime.date(2027, 1, 5), letolto)["gondok"]
    h._tar["ev"] = None


def test_archivum_nem_ir_felul_es_valtozatokat_orzi(tmp_path, monkeypatch):
    from pipeline import archiv
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    regi = b"%PDF-1.4 regi"
    uj = b"%PDF-1.4 uj valtozat"
    r1 = archiv.ment(regi, azonosito="hatarozat-2026-001", url="https://pelda.hu/a")
    r2 = archiv.ment(regi, azonosito="hatarozat-2026-001", url="https://pelda.hu/a")  # ugyanaz újra: nincs új sor
    r3 = archiv.ment(uj, azonosito="hatarozat-2026-001", url="https://pelda.hu/a")    # kicserélt fájl
    assert r1["uj_valtozat"] and not r2["uj_valtozat"] and r3["uj_valtozat"]
    assert r1["fajl"].endswith(".pdf") and (tmp_path / "archiv" / r1["fajl"]).read_bytes() == regi
    assert [v["sha256"] for v in archiv.valtozatok("hatarozat-2026-001")] == [r1["sha256"], r3["sha256"]]
    assert archiv.legutobbi("hatarozat-2026-001") == uj
    assert len((tmp_path / "archiv" / "index.jsonl").read_text().splitlines()) == 2
    # ugyanaz a tartalom másik azonosítóval: egy fájl, két indexsor
    archiv.ment(regi, azonosito="masik", url="")
    assert len(list((tmp_path / "archiv").glob("*/*.pdf"))) == 2


def test_archivum_athozas_a_regi_gyorsitotarbol(tmp_path, monkeypatch):
    from pipeline import archiv
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "rendelet-2026-01.bin").write_bytes(b"%PDF-1.7 r1")
    (cache / "hatarozat-2026-002.bin").write_bytes(b"<html><body>x</body></html>")
    assert archiv.athoz_gyorsitotarbol(cache, {"rendelet-2026-01": "https://pelda.hu/r1"}) == 2
    assert archiv.athoz_gyorsitotarbol(cache, {}) == 0  # másodszor nem fut le
    assert archiv.valtozatok("rendelet-2026-01")[0]["url"] == "https://pelda.hu/r1"
    assert archiv.valtozatok("hatarozat-2026-002")[0]["fajl"].endswith(".html")


def test_terkepalap_feldolgozasa():
    """Az alaptérkép: a több darabból álló Duna-gyűrű sokszöggé áll össze, a sziget kimarad; épület, parkoló, automata."""
    from pipeline import terkepalap as ta
    p = lambda x, y: {"lon": x, "lat": y}  # noqa: E731
    osm = {"elements": [
        {"type": "relation", "id": 1, "tags": {"natural": "water", "water": "river"}, "members": [
            {"type": "way", "role": "outer", "geometry": [p(19.080, 47.655), p(19.090, 47.655), p(19.090, 47.675)]},
            {"type": "way", "role": "outer", "geometry": [p(19.090, 47.675), p(19.080, 47.675), p(19.080, 47.655)]},
            {"type": "way", "role": "inner", "geometry": [p(19.084, 47.660), p(19.086, 47.660), p(19.086, 47.662),
                                                         p(19.084, 47.662), p(19.084, 47.660)]}]},
        {"type": "way", "id": 2, "tags": {"building": "yes"}, "geometry": [p(19.07, 47.66), p(19.0702, 47.66),
                                                                            p(19.0702, 47.6602), p(19.07, 47.66)]},
        {"type": "way", "id": 3, "tags": {"amenity": "parking", "name": "Rév utca parkoló", "fee": "yes"},
         "geometry": [p(19.071, 47.661), p(19.0712, 47.661), p(19.0712, 47.6612), p(19.071, 47.661)]},
        {"type": "node", "id": 4, "lon": 19.072, "lat": 47.662, "tags": {"vending": "parking_tickets"}},
        {"type": "way", "id": 5, "tags": {"highway": "residential"}, "geometry": [p(19.07, 47.66), p(19.08, 47.66)]}]}
    g = ta.feldolgoz(osm)
    fajtak = [f["properties"]["f"] for f in g["features"]]
    assert fajtak == ["viz", "epulet", "parkolo", "automata"]  # a rajzolás sorrendjében; az út nem kerül bele
    viz = g["features"][0]["geometry"]
    assert viz["type"] == "Polygon" and len(viz["coordinates"]) == 2  # külső gyűrű + a sziget mint lyuk
    assert g["features"][2]["properties"]["name"] == "Rév utca parkoló" and g["features"][2]["properties"]["osm"] == "way/3"


def _mini_osm():
    """Négy utca egy kis rácson: Fő utca (nyugat–kelet), és három keresztutca, amely a Fő utcát metszi."""
    def ut(i, nev, pontok, ref=None):
        t = {"name": nev, "highway": "residential"} | ({"ref": ref} if ref else {})
        return {"type": "way", "id": i, "tags": t, "nodes": [n for n, _ in pontok],
                "geometry": [{"lat": la, "lon": lo} for _, (la, lo) in pontok]}
    return {"elements": [
        ut(1, "Fő utca", [(10, (47.66, 19.070)), (11, (47.66, 19.071)), (12, (47.66, 19.072)), (13, (47.66, 19.073))]),
        ut(2, "Bercsényi utca", [(20, (47.659, 19.071)), (11, (47.66, 19.071))]),
        ut(3, "Kert utca", [(30, (47.659, 19.073)), (13, (47.66, 19.073))]),
        ut(4, "Dózsa György út", [(40, (47.661, 19.070)), (10, (47.66, 19.070))], ref="11")]}


def test_parkolasi_zonak_sorai_a_terkepen():
    from pipeline import parkolasi_zonak as pz
    u = pz.Utcak(_mini_osm())
    assert pz.sor_vonala("Fő utca 10 perces korlát", u) | {"vonalak": None} == {
        "megjegyzes": "10 perces korlát", "vonalak": None, "egyeztetes": [], "nev": "Fő utca", "allapot": "teljes"}
    v = pz.sor_vonala("Fő utca a Bercsényi Miklós utca és Kert utca között", u)  # névváltozat: „Bercsényi utca”
    assert v["allapot"] == "szakasz" and v["vonalak"] == [[(47.66, 19.071), (47.66, 19.072), (47.66, 19.073)]]
    assert v["egyeztetes"] == ["a térképen: Bercsényi utca"]
    assert pz.sor_vonala("Fő utca a 11-es út és Bercsényi utca között", u)["allapot"] == "szakasz"  # ref=11
    assert pz.sor_vonala("Teátrum parkoló", u)["allapot"] == "kezi"
    assert pz.sor_vonala("Fő utca a Templom domb feljáró és Kert utca között", u)["allapot"] == "kezi"
    regi = pz.elokeszit([{"pont": "1.1.1", "zona": "I. védett övezet", "szoveg": "Fő tér, Kert utca és Fő utca"},
                         {"pont": "3.2", "zona": "II. parkolózóna", "szoveg": "a Fő utca teljes hosszban,"}])
    assert [r["szoveg"] for r in regi] == ["Fő tér", "Kert utca", "Fő utca", "Fő utca"]
    gj = pz.geojson(pz.elokeszit([{"pont": "3.2", "zona": "II. parkolózóna", "szoveg": "a Fő utca teljes hosszban,"}]),
                    u, "29/2018.", "")
    t = pz.teruletek(gj)
    assert t["features"][0]["properties"]["zona"] == "II. parkolózóna" and t["features"][0]["geometry"]["type"] == "Polygon"


def test_overpass_hibauzenet_kiolvasasa():
    from pipeline.kozteruletek import overpass_hiba
    html = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN">\n<html><body>\n'
            '<p>The data included in this document is from www.openstreetmap.org.</p>\n'
            '<p><strong style="color:#FF0000">Error</strong>: runtime error: open64: 2 No such file or directory '
            '/opt/osm/db//osm3s_osm_base Unix_Socket::7 </p>\n</body></html>')
    assert overpass_hiba(200, html) == ("HTTP 200: Error : runtime error: open64: 2 No such file or directory "
                                        "/opt/osm/db//osm3s_osm_base Unix_Socket::7")
    assert overpass_hiba(502, "# 502 Gateway Timeout\nThis Overpass API server is currently at capacity.").startswith(
        "HTTP 502: # 502 Gateway Timeout This Overpass API server is currently at capacity.")


def test_javaslat_vegpont(tmp_path, monkeypatch):
    """Javítási javaslat: ellenőrzés, csapda, korlát; a levél a projektnek megy, tárolás nincs."""
    import api.app as a
    from pipeline import common
    (tmp_path / "parkolasi-zonak.json").write_text(json.dumps({"javitas": [
        {"id": "postas", "rendelet": "31/2026.", "sorok": ["86. sor"], "cim": "Postás parkoló", "kerdes": "?", "jeloltek": []}]}),
        encoding="utf-8")
    monkeypatch.setattr(common, "SITE_API", tmp_path)
    elkuldott = []
    monkeypatch.setattr(a, "javaslat_kuld", lambda targy, szoveg, valaszcim="": elkuldott.append((targy, szoveg, valaszcim)) or True)
    monkeypatch.setattr(a, "_javaslatok", __import__("collections").defaultdict(__import__("collections").deque))
    monkeypatch.setattr(a, "_javaslat_nap", ["", 0])
    monkeypatch.setattr(a, "JAVASLAT_PER_ORA", 5)  # a korlát viselkedése kis számmal
    c = TestClient(a.app)
    alap = {"tetel": "postas", "valasz": "Fizetős parkoló a Duna korzó déli részén", "kitoltve_mp": 20}
    r = c.post("/api/v1/javaslat", json=alap | {"pont": [47.6608, 19.0792], "szoveg": "Ez az,\x07 a strand mellett."})
    assert r.status_code == 200 and len(elkuldott) == 1
    targy, szoveg, valaszcim = elkuldott[0]
    assert targy == "[szentendrei.hu javítás] Postás parkoló" and valaszcim == ""
    assert "/javitas oldaláról küldve" in szoveg
    assert "Ez az, a strand mellett." in szoveg and "openstreetmap.org/?mlat=47.660800" in szoveg and "\x07" not in szoveg
    assert c.post("/api/v1/javaslat", json=alap | {"tetel": "nincs-ilyen"}).status_code == 422
    assert c.post("/api/v1/javaslat", json=alap | {"email": "valaki@pelda.hu"}).status_code == 422  # hozzájárulás nélkül
    assert c.post("/api/v1/javaslat", json=alap | {"pont": [48.5, 19.0]}).status_code == 422  # Szentendrén kívül
    assert c.post("/api/v1/javaslat", json={"tetel": "postas", "kitoltve_mp": 20}).status_code == 422  # üres
    assert c.post("/api/v1/javaslat", json=alap).status_code == 429  # a hibás kérések is számítanak a korlátba
    monkeypatch.setattr(a, "_javaslatok", __import__("collections").defaultdict(__import__("collections").deque))
    r = c.post("/api/v1/javaslat", json=alap | {"email": "valaki@pelda.hu", "hozzajarulas": True})
    assert r.status_code == 200 and elkuldott[-1][2] == "valaki@pelda.hu"
    n = len(elkuldott)
    assert c.post("/api/v1/javaslat", json=alap | {"weboldal": "spam"}).json()["ok"] and len(elkuldott) == n  # csapda
    assert c.post("/api/v1/javaslat", json=alap | {"kitoltve_mp": 1}).json()["ok"] and len(elkuldott) == n  # túl gyors
    for _ in range(2):
        assert c.post("/api/v1/javaslat", json=alap).status_code == 200
    assert c.post("/api/v1/javaslat", json=alap).status_code == 429  # óránként legfeljebb öt
    monkeypatch.setattr(a, "_javaslatok", __import__("collections").defaultdict(__import__("collections").deque))
    monkeypatch.setattr(a, "javaslat_kuld", lambda *x, **k: False)
    r = c.post("/api/v1/javaslat", json=alap)
    assert r.status_code == 503 and "johogy@szentendrei.hu" in r.json()["detail"]  # nem ment el: nem mondjuk, hogy igen
    # közterületnév-tétel: csak a nem biztos tételhez lehet javaslatot küldeni
    (tmp_path / "kozterulet-nevek.json").write_text(json.dumps({"tetelek": [
        {"id": "nev-cinke-koz", "eredeti": "Cinke köz", "nev": "Csipke köz", "biztos": False, "indok": "elütés",
         "jeloltek": ["Csipke köz"], "forrasok": [{"forras": "2027. évi hulladéknaptár, SZ3 körzet", "url": "https://pelda.hu/n.pdf"}]},
        {"id": "nev-barackis-koz", "eredeti": "Barackis köz", "nev": "Barackos köz", "biztos": True}]}), encoding="utf-8")
    monkeypatch.setattr(a, "_javaslatok", __import__("collections").defaultdict(__import__("collections").deque))
    monkeypatch.setattr(a, "javaslat_kuld", lambda targy, szoveg, valaszcim="": elkuldott.append((targy, szoveg, valaszcim)) or True)
    r = c.post("/api/v1/javaslat", json={"tetel": "nev-cinke-koz", "valasz": "Létező közterület, pontosan így hívják", "kitoltve_mp": 9})
    assert r.status_code == 200
    targy, szoveg, _ = elkuldott[-1]
    assert targy == "[szentendrei.hu javítás] közterületnév: Cinke köz"
    assert "2027. évi hulladéknaptár, SZ3 körzet https://pelda.hu/n.pdf" in szoveg and "kozterulet-nevek.json" in szoveg
    assert c.post("/api/v1/javaslat", json={"tetel": "nev-barackis-koz", "valasz": "x", "kitoltve_mp": 9}).status_code == 422
    # a szentendrei API webappból: a levél jelzi, honnan jött; ismeretlen forrásjelölés nem fogadható el
    r = c.post("/api/v1/javaslat", json={"tetel": "nev-cinke-koz", "valasz": "Nem tudom", "kitoltve_mp": 9, "honnan": "app"})
    assert r.status_code == 200 and "webappból (/app/) küldve" in elkuldott[-1][1]
    assert c.post("/api/v1/javaslat", json={"tetel": "nev-cinke-koz", "valasz": "x", "kitoltve_mp": 9, "honnan": "x"}).status_code == 422


def test_dokumentumoldal(adattar, monkeypatch):
    (adattar / "kozterulet").mkdir()
    (adattar / "kozterulet" / "bukkos-part.html").write_text("<h1>Bükkös part</h1>", encoding="utf-8")
    (adattar / "szoveg" / "rendelet-2026-06.txt").write_text(
        "A távhőszolgáltató a díjat havonta számlázza.\n\nA Bükkös parton <b>új</b> vezeték épül.\fMásodik oldal.", encoding="utf-8")
    epites.run()
    monkeypatch.setattr(api_app, "ADATOK", adattar)
    kliens = TestClient(api_app.app)
    r = kliens.get("/dokumentum/rendelet-2026-06")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    h = r.text
    assert "<h1>" in h and "havonta számlázza" in h and "&lt;b&gt;új&lt;/b&gt;" in h  # a szöveg escape-elve
    assert 'href="/kozterulet/bukkos-part"' in h and "2. oldal" in h
    assert '"@type": "Legislation"' in h and 'rel="canonical" href="https://szentendrei.hu/dokumentum/rendelet-2026-06"' in h
    assert 'name="robots" content="noindex"' not in h
    assert kliens.get("/dokumentum/nincs-ilyen-2026").status_code == 404
    assert kliens.get("/dokumentum/..%2Fetc").status_code == 404
    assert kliens.head("/dokumentum/sitemap.xml").status_code == 200  # a robotok egy része HEAD-del kezd
    assert kliens.head("/dokumentum/rendelet-2026-06").status_code == 200
    index = kliens.get("/dokumentum/sitemap.xml").text
    assert "/dokumentum/sitemap-rendelet-1.xml" in index
    t = kliens.get("/dokumentum/sitemap-rendelet-1.xml").text
    assert "https://szentendrei.hu/dokumentum/rendelet-2026-06" in t and "rendelet-2026-25" in t
    assert kliens.get("/dokumentum/sitemap-ulesanyag-1.xml").status_code == 404  # az ülésanyag nem indexelt


def test_dokumentumoldal_tervrajz(adattar, monkeypatch):
    """A nyilvános tervrajz-leltárban szereplő dokumentum oldalán előnézet és letöltések; más oldalon nincs."""
    import json
    epites.run()
    (adattar / "api" / "v1").mkdir(parents=True, exist_ok=True)
    (adattar / "api" / "v1" / "tervrajzok.json").write_text(json.dumps({"fajlok": [
        {"id": "rendelet-2026-06", "dokumentum": "rendelet-2026-06", "formatum": "DXF", "retegek": ["A", "B"],
         "feliratok_szama": 84, "eov": True, "svg": "/api/v1/tervrajzok/abc.svg", "dxf": "/api/v1/tervrajzok/abc.dxf",
         "geojson": "/api/v1/tervrajzok/abc.geojson"}]}), encoding="utf-8")
    monkeypatch.setattr(api_app, "ADATOK", adattar)
    kliens = TestClient(api_app.app)
    h = kliens.get("/dokumentum/rendelet-2026-06").text
    assert '<img src="/api/v1/tervrajzok/abc.svg"' in h and 'href="/api/v1/tervrajzok/abc.dxf" download' in h
    assert "GeoJSON (térképre)" in h and "2 réteg" in h and "EOV-koordinátákban" in h
    assert "Tervrajz" not in kliens.get("/dokumentum/rendelet-2026-25").text


def test_kozteruletek_nvi_forras_es_irasmod():
    from pipeline import kozteruletek as kt
    nvi = {"data": {"kozteruletek": [{"kt_nev": "Vanília", "kt_jelleg": "utca"}, {"kt_nev": "Kőhegy", "kt_jelleg": "undefined"},
                                     {"kt_nev": "Csepp", "kt_jelleg": "utca"}]}}
    assert kt.nvi_nevek(nvi) == ["Vanília utca", "Kőhegy", "Csepp utca"]
    osm = {kt.kulcs("Vanilia utca"): {"nev": "Vanilia utca", "kozeppont": [47.6, 19.0]},
           kt.kulcs("Fő tér"): {"nev": "Fő tér"}}
    t = {x["nev"]: x for x in kt.egyesit(osm, ["Fő tér"], kt.nvi_nevek(nvi))}
    assert t["Vanília utca"]["nev_osm"] == "Vanilia utca" and t["Vanília utca"]["osm"] and t["Vanília utca"]["nvi"]
    assert t["Csepp utca"]["nvi"] and not t["Csepp utca"]["osm"]          # csak az állami listában: létező utca
    assert "nev_osm" not in t["Fő tér"] and not t["Fő tér"]["nvi"]


def test_nvi_roviditett_nev_osszevonva():
    """Az NVI rövidítve írja: „Apáti Abkarovics B. utca” = a térkép és a jegyzék „Apáti Abkarovics Béla utca”-ja (egy
    tétel, három forrással); rövid és hosszú alakot („Stromfeld utca”) és több jelöltet nem vonunk össze."""
    from pipeline import kozteruletek as kt
    osm = {kt.kulcs(n): {"nev": n} for n in ("Apáti Abkarovics Béla utca", "Stromfeld Aurél utca",
                                             "Kovács Béla utca", "Kovács Bálint utca")}
    t = {x["nev"]: x for x in kt.egyesit(osm, ["Apáti Abkarovics Béla utca"],
                                         ["Apáti Abkarovics B. utca", "Stromfeld utca", "Kovács B. utca"])}
    a = t["Apáti Abkarovics Béla utca"]
    assert a["osm"] and a["varosi_jegyzek"] and a["nvi"] and a["nev_nvi"] == "Apáti Abkarovics B. utca"
    assert "Apáti Abkarovics B. utca" not in t
    assert t["Stromfeld utca"]["nvi"] and not t["Stromfeld utca"]["osm"]       # rövid alak: nem vonjuk össze
    assert "Kovács B. utca" in t and not t["Kovács Béla utca"]["nvi"]          # két jelölt: nem döntünk
    assert kt.rovidites_parja("Quad track I.", {"quad track ii"}) is None


TK_MINTA = """                           VÁCI TANKERÜLETI KÖZPONT
            AZ ÁLTALÁNOS ISKOLA FELVÉTELI KÖRZETE
                           A 2025/2026. TANÉVBEN
                                   SZENTENDRE
Köznevelési intézmény:          Szentendrei II. Rákóczi Ferenc Általános
                                Iskola és Gimnázium
                                2000 Szentendre, Rákóczi Ferenc utca 6.
Felvételi körzet:
Acél u.                         Apáti Abkarovics Béla                    Ady Endre út 91-től
Szőke L. u.                     u.                                       János u.: Deli Antal u.
Csapás u.                       Bükkös part 40-ig                        és Kálvária út közötti
dr. Dragon Pál tér              Károly u.,                               szakasza
                      Székhely: 2600 Vác, Dr. Csányi László krt. 45. I. em.
                                                                                             1
\fFelvételi körzet:               Szentendre város közigazgatási területe
"""


def test_tankerulet_feldolgoz_es_egyesit():
    """A tankerületi körzetlista: hasábonként olvasva, a sortörés folytatása az előző tételhez tartozik, a házszám és a
    szakasz-leírás nem része a névnek; a lista csak megerősít, a hozzá nem köthető név az ismeretlenek közé kerül."""
    import datetime

    from pipeline import kozteruletek as kt
    tanev, nevek = kt.tankerulet_feldolgoz(TK_MINTA)
    assert tanev == "2025/2026"
    assert nevek == ["Acél utca", "Szőke L. utca", "Csapás utca", "dr. Dragon Pál tér", "Apáti Abkarovics Béla utca",
                     "Bükkös part", "Károly utca", "Ady Endre út", "János utca"]
    osm = {kt.kulcs(n): {"nev": n} for n in ("Acél utca", "Szőke Lajos utca", "Apáti Abkarovics Béla utca")}
    ism = []
    t = {x["nev"]: x for x in kt.egyesit(osm, ["Ady Endre út"], ["Acél utca"], nevek, ism)}
    assert t["Acél utca"]["tankerulet"] and t["Szőke Lajos utca"]["tankerulet"] and t["Ady Endre út"]["tankerulet"]
    assert "Csapás utca" not in t and "Csapás utca" in ism and "dr. Dragon Pál tér" in ism
    assert kt.tanev_elmult("2025/2026", datetime.date(2026, 9, 1)) and not kt.tanev_elmult("2025/2026", datetime.date(2026, 8, 31))
    assert kt.rovidites_parja("Széchenyi I. tér", {"szechenyi istvan ter"}) == "szechenyi istvan ter"


def test_ksh_telepulesreszek_xlsx_bol():
    """A KSH helységnévtár xlsx-éből Szentendre településrészei, külső csomag nélkül olvasva."""
    import io
    import zipfile

    from pipeline import kozteruletek as kt
    sorok = [["Helység KSH kód", "Helység", "Megye", "Településrész megnevezése", "Jelleg", "Irsz", "Kt", "Táv", "Nép"],
             ["15440", "Szentendre", "Pest", "Annavölgy", "02", "2000", "Lh.", "4.5", "25"],
             ["15440", "Szentendre", "Pest", "Központi belterület", "00", "2000", "", "", "27292"],
             ["15440", "Szentendre", "Pest", "Külterület", "02", "2000", "Ki.", "2", "2"],
             ["03504", "Szendrő", "Borsod", "Galvács", "02", "3752", "Lh.", "3", "9"]]
    kozos = sorted({c for s in sorok for c in s})
    def cella(i, j, v):
        return f'<c r="{chr(65 + j)}{i + 1}" t="s"><v>{kozos.index(v)}</v></c>'
    lap = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
           + "".join(f'<row r="{i + 1}">' + "".join(cella(i, j, v) for j, v in enumerate(s)) + "</row>"
                     for i, s in enumerate(sorok)) + "</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   '<sheet name="Helységek" sheetId="1" r:id="rId1"/><sheet name="Településrészek 2026.01.01." '
                   'sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                   'relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" '
                   'Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   + "".join(f"<si><t>{v}</t></si>" for v in kozos) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
                   '2006/main"><sheetData/></worksheet>')
        z.writestr("xl/worksheets/sheet2.xml", lap)
    assert kt.ksh_feldolgoz(buf.getvalue()) == [{"nev": "Annavölgy", "kulterulet": "lakóhely", "nepesseg": 25}]


ELNEVEZO_SZOVEGEK = {
    "hatarozat-2022-072": "Szentendre Város Önkormányzat Képviselő-testülete úgy dönt, hogy 1. a 898 hrsz-ú közterületet "
                          "„Deim Pál tér”-nek nevezi el; 2. felkéri a Jegyzőt, hogy a közterületnév-változásról …",
    "hatarozat-2010-453": "Képviselő-testülete 1. a 7021 hrsz-ú névtelen utca megjelölésű területet Pálma utcának "
                          "nevezi el; 2. felkéri a Jegyzőt",
    "hatarozat-2009-342": "Képviselő-testülete: 1. 2009. november 1-től a 2942/2 hrsz-ú közterületet Modok Mária tér "
                          "– nek nevezi el; 2. felkéri",
    "hatarozat-2018-170": "úgy dönt, hogy 1. a 7791 hrsz-ú közterület elnevezését Szivárvány utcáról „Bodza utca”-ra "
                          "módosítja; 2. felkéri",
    "hatarozat-2025-127": "úgy dönt, hogy a Kőzúzó utcai sporttelepet Batári Csaba sporttelepnek nevezi el.",
    "hatarozat-2020-102": "úgy dönt, hogy a 4441 helyrajzi számú ingatlanon található Városi Csónakházat Pirk Ambrusról "
                          "nevezi el",
}


def test_elnevezes_kinyer():
    """A város elnevező határozatai: idézőjeles és régi, idézőjel nélküli mondatforma, átnevezés; ami nem közterület
    (sporttelep, csónakház), kimarad."""
    from pipeline import kozteruletek as kt
    ki = {i: kt.elnevezes_kinyer(s) for i, s in ELNEVEZO_SZOVEGEK.items()}
    assert ki["hatarozat-2022-072"] == [{"nev": "Deim Pál tér", "hrsz": ["898"]}]
    assert ki["hatarozat-2010-453"] == [{"nev": "Pálma utca", "hrsz": ["7021"]}]
    assert ki["hatarozat-2009-342"] == [{"nev": "Modok Mária tér", "hrsz": ["2942/2"]}]
    assert ki["hatarozat-2018-170"] == [{"nev": "Bodza utca", "hrsz": ["7791"], "regi_nev": "Szivárvány utca"}]
    assert ki["hatarozat-2025-127"] == [] and ki["hatarozat-2020-102"] == []


def test_elnevezes_uj_tetelt_hoz_letre(tmp_path, monkeypatch):
    """Az elnevező határozat a város döntése: a csak ott szereplő közterület is felkerül a listára; a meglévőhöz
    hozzákerül a határozat; a közterület oldalán látszik, melyik határozat adta a nevét."""
    import sqlite3

    from pipeline import kozterulet_oldalak as ko
    from pipeline import kozteruletek as kt
    db = tmp_path / "a.sqlite"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE dokumentum (id TEXT, datum TEXT, cim TEXT, szoveg TEXT)")
        for i, s in ELNEVEZO_SZOVEGEK.items():
            con.execute("INSERT INTO dokumentum VALUES (?, ?, ?, ?)", (i, i[10:14] + "-01-01", f"{i} – cím", s))
    monkeypatch.setattr(kt, "DB_PATH", db)
    el = kt.elnevezesek()
    assert [t["nev"] for t in el] == ["Modok Mária tér", "Pálma utca", "Bodza utca", "Deim Pál tér"]
    osm = {kt.kulcs(n): {"nev": n} for n in ("Pálma utca", "Bodza utca")}
    t = {x["nev"]: x for x in kt.egyesit(osm, [], [], None, None, el)}
    assert t["Deim Pál tér"]["elnevezes"]["hatarozat"] == "hatarozat-2022-072" and not t["Deim Pál tér"]["osm"]
    assert t["Pálma utca"]["osm"] and t["Pálma utca"]["elnevezes"]["hrsz"] == ["7021"]
    resz = ko.elnevezes_resz(el[2])
    assert 'href="/dokumentum/hatarozat-2018-170"' in resz and "7791 hrsz" in resz and "Korábbi neve: Szivárvány utca." in resz


def test_tankerulet_emberi_dontessel_es_terkep_nelkuli_oldal():
    """Az emberi döntés a tankerületi nevekre is vonatkozik („Kmetty tér” → Kmetty János tér; „Jóvízmajor utca”
    létezik, de a gépi forrásokból hiányzik: új tétel). A térképről hiányzó közterület oldala térkép nélkül készül."""
    from pipeline import kozterulet_oldalak as ko
    from pipeline import kozteruletek as kt
    osm = {kt.kulcs("Kmetty János tér"): {"nev": "Kmetty János tér"}}
    ism = []
    dont = {"Kmetty tér": {"helyes": "Kmetty János tér"}, "Jóvízmajor utca": {"valodi": True}, "_leiras": "x"}
    t = {x["nev"]: x for x in kt.egyesit(osm, [], [], ["Kmetty tér", "Jóvízmajor utca", "Alig utca"], ism, None, dont)}
    assert t["Kmetty János tér"]["tankerulet"] and not t["Kmetty János tér"]["emberi_dontes"]
    assert t["Jóvízmajor utca"]["emberi_dontes"] and t["Jóvízmajor utca"]["tankerulet"] and not t["Jóvízmajor utca"]["osm"]
    assert ism == ["Alig utca"]
    utcak = type("U", (), {"utak": {}})()
    _, _, tartalom = ko.oldal("Deim Pál tér", "igazolt:deim pal ter", utcak, {}, {}, [], 0)
    assert "kt-nincs-terkep" in tartalom
