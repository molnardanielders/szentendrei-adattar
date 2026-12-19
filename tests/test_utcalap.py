# SPDX-License-Identifier: EUPL-1.2
"""Az utcalap (api/utcalap.py) tesztjei: a forrásnyilvántartás, az aktív utca öröklése, a fókusz, a lefedettségi sor,
és a 2026-12-19-i hibajegy három kérdése (docs/utcalap.md)."""
import datetime
import json
import re

import pytest
from fastapi.testclient import TestClient

from api import app as api_app
from api import hulladek, utcalap
from tests.test_alap import adattar, kozteruleti_adat, mi_kereso  # noqa: F401  (pytest-fixture-ök)

MA = datetime.date(2026, 12, 19)


@pytest.fixture
def lap(kozteruleti_adat, tmp_path, monkeypatch):  # noqa: F811
    """Közterület-adat (a test_alap mintája), a közterület-oldalak adatlapja a Tavasz utcához, hulladéktérkép nélkül."""
    (tmp_path / "kozterulet").mkdir()
    (tmp_path / "kozterulet" / "tavasz-utca.json").write_text(json.dumps({
        "nev": "Tavasz utca", "url": "https://szentendrei.hu/kozterulet/tavasz-utca", "osszes": 2,
        "dokumentumok": [{"id": "hatarozat-2026-201", "tipus": "hatarozat", "szam": "201/2026", "datum": "2026-11-26",
                          "cim": "201/2026. Kt. határozat – a Tavasz utca járdájának felújításáról",
                          "idezet": "… a Tavasz utca járdájának felújítására …"},
                         {"id": "hatarozat-2025-12", "tipus": "hatarozat", "szam": "12/2025", "datum": "2025-02-01",
                          "cim": "12/2025. Kt. határozat", "idezet": "… Tavasz utca …"}]}), encoding="utf-8")
    monkeypatch.setattr(utcalap, "ADATOK", tmp_path)
    monkeypatch.setattr(hulladek, "SITE_API", tmp_path)  # nincs hulladek-terkep.json: a naptárfájl névkeresése
    monkeypatch.setitem(hulladek._terkep_tar, "mtime", "-")
    monkeypatch.setitem(hulladek._tar, "ev", None)
    utcalap._adatlap_tar.clear()
    return utcalap


def tipusok(l):
    return [b["tipus"] for b in l.blokkok]


def szoveg(l):
    return "\n".join(b["szoveg"] for b in l.blokkok)


# --- 1. a forrásnyilvántartás: minden forrás megjelenik, külön szabály nélkül --------------------------------------------

def test_minden_regisztralt_forras_benne_van_az_altalanos_utcakerdesben(lap):
    """Önbővülő teszt: ha valaki új forrást regisztrál, és az a Tavasz utcáról nem ad rövid sort, ez a teszt szól.
    (Az új forráshoz ilyenkor tesztadat is kell a fenti lap-fixture-be.)"""
    l = lap.osszeallit("Mit tudsz a Tavasz utcáról?", ma=MA)
    assert l.fokusz == "altalanos" and [t["nev"] for t in l.utcak] == ["Tavasz utca"]
    for f in lap.FORRASOK:
        assert f"utcalap – {f.cim}" in tipusok(l), f.azon
        assert re.search(re.escape(f.cim) + r": van adat[;.]", l.blokkok[0]["szoveg"]), f.azon


def test_uj_forras_regisztralasa_magatol_megjelenik(lap, monkeypatch):
    monkeypatch.setattr(lap, "FORRASOK", list(lap.FORRASOK))
    lap.regisztral(lap.Forras(azon="proba", cim="próbaforrás", tema=None, rovid=lambda t, k: f"{t['nev']}: próbaadat",
                              reszletes=None, hivatkozas=lambda u, k: lap._hivatkozas("proba", "proba", "Próba", "https://x")))
    l = lap.osszeallit("Mit tudsz a Tavasz utcáról?", ma=MA)
    assert "utcalap – próbaforrás" in tipusok(l) and "Tavasz utca: próbaadat" in szoveg(l)
    assert "próbaforrás: van adat" in l.blokkok[0]["szoveg"]
    l = lap.osszeallit("Mikor viszik a kukát a Tavasz utcában?", ma=MA)
    assert "Tavasz utca: próbaadat" in szoveg(l)  # témakérdésnél is: minden forrás rövid sora bekerül


# --- 2. a hibajegy (2026-12-19) ------------------------------------------------------------------------------------------

def test_hibajegy_altalanos_kerdes_minden_forrast_megkap(lap):
    l = lap.osszeallit("Mit tudsz a Tavasz utcáról?", ma=MA)
    s = szoveg(l)
    assert "K1/K3 körzet, kedd" in s and "a következő szelektív: december 22." in s  # eddig hiányzott
    assert "kommunális (vegyes): kedd" in s
    assert "a díjköteles várakozási területek között nem szerepel" in s and "védett övezeteket" in s
    assert "2 városi dokumentum említi" in s and "járdájának felújításáról" in s
    assert "https://szentendrei.hu/kozterulet/tavasz-utca" in l.blokkok[0]["szoveg"]


def test_hibajegy_visszakerdezes_orokli_az_utcat(lap):
    elozmeny = [{"kerdes": "Mit tudsz a Tavasz utcáról?", "valasz": "…"}]
    l = lap.osszeallit("Biztos nem tudod mikor viszik a kukát?", elozmeny, ma=MA)
    assert l.orokolt and [t["nev"] for t in l.utcak] == ["Tavasz utca"] and l.fokusz == "tema"
    assert "utcalap – hulladékszállítás (a szolgáltató naptára)" in tipusok(l)
    assert "Tavasz utca (a naptárban: „Tavasz utca”): K1/K3 körzet, gyűjtési nap: kedd" in szoveg(l)
    assert "korábbi kérdéséből vettük" in l.blokkok[0]["szoveg"]


def test_hibajegy_teljes_kerdes(lap):
    l = lap.osszeallit("Mikor viszik a kukát a Tavasz utcában?", ma=MA)
    assert not l.orokolt and l.illo == ["hulladek"]
    assert len(tipusok(l)) == len(lap.FORRASOK)  # minden forrás benne van; a hulladékszállítás részletesen
    lef = l.blokkok[0]["szoveg"]
    assert "parkolás (a parkolási rendelet 1. melléklete): van adat;" in lef
    assert "hulladékszállítás (a szolgáltató naptára): van adat (részletesen)" in lef
    assert "Kihelyezés:" in szoveg(l) and "nem küldtük el" not in lef


# --- 3. az aktív utca öröklése ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kerdes, orokol", [
    ("Biztos nem tudod mikor viszik a kukát?", True),   # kétkedés
    ("És a zöldhulladékot?", True),                      # folytatás
    ("És ott mikor viszik a szemetet?", True),           # erős utalás
    ("És mit tudsz még róla?", True),
    ("Akkor mennyi ott a parkolás?", True),
    ("És mikor van nyitva az okmányiroda?", False),     # új hely: intézmény
    ("Mit döntött a testület az egészségtervről?", False),
    ("És a Városháza mikor van nyitva?", False),         # új hely: nagybetűs név
    ("Mennyi az idegenforgalmi adó?", False),
    ("Szelektív?", True),                                # rövid, és egy forrás témájába vág
])
def test_orokolhet(lap, kerdes, orokol):
    assert lap.orokolhet(kerdes) is orokol


def test_temavaltasnal_nem_oroklodik(lap):
    elozmeny = [{"kerdes": "Mikor viszik a szelektívet a Bolgár utcában?", "valasz": "…"}]
    assert lap.osszeallit("És mikor van nyitva az okmányiroda?", elozmeny, ma=MA).blokkok == []
    l = lap.osszeallit("És a zöldhulladékot?", elozmeny, ma=MA)
    assert l.orokolt and [t["nev"] for t in l.utcak] == ["Bolgár utca"]
    # az utca a legutóbbi, utcát említő kérdésből jön, legfeljebb három kérdéssel visszafelé
    hosszu = elozmeny + [{"kerdes": "Köszönöm. És a zöldhulladékot?", "valasz": "…"}]
    assert [t["nev"] for t in lap.osszeallit("Biztos?", hosszu, ma=MA).utcak] == ["Bolgár utca"]
    regi = elozmeny + [{"kerdes": f"{i}. kérdés", "valasz": "…"} for i in range(3)]
    assert lap.osszeallit("Biztos?", regi, ma=MA).utcak == []


# --- 4. a fókusz: általános, témakérdés, mellékes említés -----------------------------------------------------------------

def test_fokusz(lap):
    tavasz = lap.utcak("Tavasz utca")[0]
    assert lap.fokusz("Mit tudsz a Tavasz utcáról?", tavasz)[0] == "altalanos"
    assert lap.fokusz("Tavasz utca?", tavasz)[0] == "altalanos"
    assert lap.fokusz("Mit tudsz a Tavasz utca parkolásáról?", tavasz) == ("tema", ["parkolas"])
    assert lap.fokusz("Mennyi a távhő díja a Tavasz utcában?", tavasz) == ("mellekes", [])
    assert lap.fokusz("Mit döntött a testület a Tavasz utca 4. ingatlanról?", tavasz) == ("tema", ["dokumentumok"])


def test_mellekes_emlitesnel_is_minden_forras_rovid_sora(lap):
    """Második hibajegy (2026-12-19): az „Acél utcáról mondj valamit.” mellékesnek számított, a modell csak a
    lefedettségi sort kapta, és azt mondta el („van adat, de nem küldtük el”) adat helyett. Most minden forrás
    rövid sora mindig bekerül; a mellékes fókusz csak annyit jelent, hogy egyik sem részletes."""
    l = lap.osszeallit("Mennyi a távhő díja a Tavasz utcában?", ma=MA)
    assert l.fokusz == "mellekes" and len(tipusok(l)) == len(lap.FORRASOK)
    assert "K1/K3 körzet, kedd" in szoveg(l) and "Kihelyezés:" not in szoveg(l)  # röviden, nem részletesen


@pytest.mark.parametrize("kerdes", ["Tavasz utcáról mondj valamit.", "Mesélj a Tavasz utcáról!",
                                    "Írj valamit a Tavasz utcáról", "Milyen utca a Tavasz utca?"])
def test_altalanos_kerdes_mas_megfogalmazasban(lap, kerdes):
    assert lap.fokusz(kerdes, lap.utcak(kerdes)[0])[0] == "altalanos"


def test_parkolasi_temakerdes_reszletesen(lap):
    l = lap.osszeallit("Mennyi a parkolási díj a Tavasz utcában?", ma=MA)
    assert "utcalap – parkolás (a parkolási rendelet 1. melléklete)" in tipusok(l)
    assert "az 1. mellékletben (díjköteles várakozási területek) nem szerepel" in szoveg(l)
    assert "Kihelyezés:" not in szoveg(l)  # a hulladékszállítás csak röviden
    l = lap.osszeallit("A Bolgár utca melyik parkolási zónához tartozik?", ma=MA)
    assert "3.11. pont (II. parkolózóna; érintett)" in szoveg(l)
    park = next(b for b in l.blokkok if b["tipus"].startswith("utcalap – parkolás"))
    assert park["forras"]["url"].endswith("/dokumentum/hatalyos-2018-29")  # a forrás maga a rendelet


def test_dokumentum_temakerdes_idezettel(lap):
    l = lap.osszeallit("Milyen felújításról döntöttek a Tavasz utcában?", ma=MA)
    s = szoveg(l)
    assert "2 dokumentum említi" in s and "„… a Tavasz utca járdájának felújítására …”" in s
    assert "https://szentendrei.hu/dokumentum/hatarozat-2026-201" in s


# --- 5. utca nélkül és ismeretlen utcanév ----------------------------------------------------------------------------------

def test_utca_nelkul_csak_a_temaba_vago_altalanos_adat(lap):
    l = lap.osszeallit("Mikor lesz lomtalanítás?", ma=MA)
    assert tipusok(l) == ["hulladéknaptár"] and "előre egyeztetett időpontban" in szoveg(l)
    assert lap.osszeallit("Mennyi az idegenforgalmi adó?", ma=MA).blokkok == []


def test_ismeretlen_utcanev(lap):
    l = lap.osszeallit("A Lekvár utca mióta egyirányú?", ma=MA)
    assert tipusok(l) == ["közterület-adat"] and "„Lekvár utca”: ilyen nevű közterület" in szoveg(l)


def test_jegyzekbeli_es_terkepi_nev_osszevonasa(lap, monkeypatch):
    """A jegyzékben „X út”, a térképen „X utca”: ugyanaz a közterület, a térképi tétellel dolgozunk."""
    jegyzek = {"nev": "Bükkös út", "osm": False, "varosi_jegyzek": True}
    terkep = {"nev": "Bükkös utca", "osm": True, "varosi_jegyzek": False, "csatlakozik": ["Tavasz utca"]}
    monkeypatch.setitem(lap.kozterulet._tar, "alapok", {"bukkos": [jegyzek, terkep]})
    t = lap.osszevon(jegyzek)
    assert t["nev"] == "Bükkös utca" and t["varosi_jegyzek"] and t["jegyzek_nev"] == "Bükkös út"
    assert "A város közterület-jegyzékében: Bükkös út." in lap._kozterulet_rovid(t, None)
    koz = {"nev": "Bükkös köz", "osm": True}
    monkeypatch.setitem(lap.kozterulet._tar, "alapok", {"bukkos": [jegyzek, koz]})
    assert lap.osszevon(jegyzek) is jegyzek  # köz ↔ út: lehet két külön közterület, nem vonjuk össze


# --- 6. a hulladékszállítás a térképpel közös utca–körzet kötésből --------------------------------------------------------

def test_hulladek_a_terkep_kotese_elsobbseget_kap(lap, tmp_path):
    adat = hulladek.betolt(2026)
    k = [i for i, kz in enumerate(adat["korzetek"]) if kz["korzet"] == "K2/K4"][0]
    (tmp_path / "hulladek-terkep.json").write_text(json.dumps({"evek": [{
        "ev": 2026, "korzetek": adat["korzetek"],
        "utcak": {"features": [{"properties": {"n": "Tavasz utca", "k": [k], "v": ["Szerda"],
                                               "sz": "K2/K4: páros oldal"}}]}}]}), encoding="utf-8")
    hulladek._terkep_tar["mtime"] = None
    sor = hulladek.rovid("Tavasz utca", MA)
    assert "K2/K4 körzet" in sor and "(páros oldal)" in sor and "kommunális (vegyes): szerda" in sor
    assert "szakasz: páros oldal" in "\n".join(hulladek.utca_sorok("Tavasz utca", MA))


# --- 7. a teljes út: az MI-kereső végpontja --------------------------------------------------------------------------------

def test_mi_kereso_altalanos_utcakerdes_es_visszakerdezes(lap, mi_kereso):  # noqa: F811
    elkuldott, _ = mi_kereso
    api_app._hivasok.clear()  # a percenkénti korlát a teszt-kliens közös címére a korábbi tesztekből is számol
    kliens = TestClient(api_app.app)
    d = kliens.post("/api/v1/kerdes", json={"kerdes": "Mit tudsz a Tavasz utcáról?"}).json()
    uzenet = elkuldott["messages"][-1]["content"]
    assert uzenet.startswith('DOKUMENTUMOK:\n<dokumentum szam="1" tipus="utcalap – közterület')  # nincs kulcsszavas zaj
    assert "hulladékszállítás" in uzenet and "Ellenőrzött források" in uzenet
    assert "_utcalap" not in d  # belső összefoglaló: nem kerül a nyilvános válaszba
    v = kliens.post("/api/v1/kerdes", json={"kerdes": "Biztos nem tudod mikor viszik a kukát?",
                                           "elozmeny": [{"kerdes": "Mit tudsz a Tavasz utcáról?", "valasz": d["valasz"]}]})
    assert v.status_code == 200, v.text
    uzenet = elkuldott["messages"][-1]["content"]
    assert "Tavasz utca (a naptárban: „Tavasz utca”): K1/K3 körzet" in uzenet


def test_utasitas_az_utcalaprol():
    assert "„utcalap” jelzésű" in api_app.UTASITAS and "Ellenőrzött források" in api_app.UTASITAS
    assert "ne jelentsd ki biztosra" in api_app.UTASITAS


# --- 8. a közterület-oldal adatlapja ------------------------------------------------------------------------------------------

def test_kozterulet_oldal_adatlapja():
    from pipeline import kozterulet_oldalak as ko
    doks = [{"id": f"d{i}", "tipus": "hatarozat", "szam": f"{i}/2026", "datum": "2026-01-01", "cim": f"{i}. határozat",
             "url": "https://x", "idezet": "…", "talalat": "Tavasz utca"} for i in range(12)]
    a = json.loads(ko.adatlap("Tavasz utca", "tavasz-utca", doks, 12))
    assert a["url"] == "https://szentendrei.hu/kozterulet/tavasz-utca" and a["osszes"] == 12
    assert len(a["dokumentumok"]) == ko.ADATLAP_DOK and set(a["dokumentumok"][0]) == {"id", "tipus", "szam", "datum",
                                                                                        "cim", "idezet"}


def test_testver_nevek_es_emlitesek_mindket_alakra(tmp_path):
    import sqlite3

    from pipeline import kozterulet_oldalak as ko
    lista = [{"nev": "Bogdányi út", "osm": False}, {"nev": "Bogdányi utca", "osm": True},
             {"nev": "Bolgár köz", "osm": False}, {"nev": "Bolgár utca", "osm": True},  # köz: nem testvér
             {"nev": "Rév út", "osm": False}, {"nev": "Rév utca", "osm": True}, {"nev": "Rév útja", "osm": True}]
    assert ko.testver_nevek(lista) == {"Bogdányi utca": ["Bogdányi út"], "Rév utca": ["Rév út"]}
    con = sqlite3.connect(tmp_path / "t.sqlite")
    con.executescript("""CREATE TABLE dokumentum (id TEXT, tipus TEXT, szam TEXT, datum TEXT, cim TEXT, url TEXT,
        szoveg TEXT, extra TEXT); CREATE VIRTUAL TABLE kereso USING fts5(id UNINDEXED, cim, szoveg,
        tokenize = 'unicode61 remove_diacritics 2');""")
    for i, (datum, szoveg) in enumerate([("2026-01-01", "a Bogdányi út 41. szám alatti"),
                                         ("2026-02-01", "a Bogdányi utcában"),
                                         ("2026-03-01", "a Bogdányi utca és a Bogdányi út sarkán")]):
        con.execute("INSERT INTO dokumentum VALUES (?,?,?,?,?,?,?,?)", (f"d{i}", "hatarozat", "", datum, f"{i}.", "", szoveg, ""))
        con.execute("INSERT INTO kereso VALUES (?,?,?)", (f"d{i}", f"{i}.", szoveg))
    assert ko.emlitesek(con, "Bogdányi utca")[1] == 2
    doks, osszes = ko.emlitesek_nevekkel(con, ["Bogdányi utca", "Bogdányi út"], 2)
    assert osszes == 3 and [d["id"] for d in doks] == ["d2", "d1"]  # egy dokumentum egyszer, a legújabbak elöl
