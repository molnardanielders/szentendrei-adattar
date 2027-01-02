# SPDX-License-Identifier: EUPL-1.2
"""Fiókok és tárolt javítások (api/fiok.py): belépés linkkel vagy kóddal, javítás fotóval és helyadattal,
jóváhagyás, pontok, a nyilvános kivonat és a névfeloldó emberi döntései."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from tests.test_feladatok import NEVEK, ZONAK, _kep_b64


@pytest.fixture
def k(tmp_path, monkeypatch):
    import api.app as a
    from api import fiok
    from pipeline import common, nevfeloldas
    (tmp_path / "api").mkdir()
    (tmp_path / "api" / "parkolasi-zonak.json").write_text(json.dumps(ZONAK), encoding="utf-8")
    (tmp_path / "api" / "kozterulet-nevek.json").write_text(json.dumps(NEVEK), encoding="utf-8")
    monkeypatch.setattr(common, "SITE_API", tmp_path / "api")
    monkeypatch.setattr(nevfeloldas, "EMBERI", tmp_path / "api" / "emberi-javitasok.json")
    monkeypatch.setenv("JAVITAS_ADAT", str(tmp_path / "fiokok"))
    monkeypatch.setenv("ADMIN_EMAILS", "admin@pelda.hu")
    monkeypatch.setattr(fiok, "_belepes_ip", fiok.defaultdict(fiok.deque))
    monkeypatch.setattr(fiok, "_belepes_email", fiok.defaultdict(fiok.deque))
    levelek = []
    monkeypatch.setattr(fiok, "level", lambda cim, targy, szoveg: levelek.append((cim, targy, szoveg)) or True)
    c = TestClient(a.app)
    c.levelek, c.tmp = levelek, tmp_path
    return c


def belep(c, email="dani@pelda.hu", kod=False):
    assert c.post("/api/v1/fiok/belepes", json={"email": email}).status_code == 200
    szoveg = c.levelek[-1][2]
    if kod:
        r = c.post("/api/v1/fiok/megerosites", json={"email": email, "kod": re.search(r"kódot: (\d{6})", szoveg).group(1)})
    else:
        r = c.post("/api/v1/fiok/megerosites", json={"token": re.search(r"belepes=([\w-]+)", szoveg).group(1)})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_belepes_linkkel_es_koddal(k):
    assert k.get("/api/v1/fiok").status_code == 401
    assert k.post("/api/v1/fiok/belepes", json={"email": "nem-email"}).status_code == 422
    fej = belep(k)
    cim, targy, szoveg = k.levelek[-1]
    assert cim == "dani@pelda.hu" and "/app/?belepes=" in szoveg and "60 percig" in szoveg and "Nem az önkormányzat" not in targy
    token = re.search(r"belepes=([\w-]+)", szoveg).group(1)
    assert k.post("/api/v1/fiok/megerosites", json={"token": token}).status_code == 422  # egyszer használható
    f = k.get("/api/v1/fiok", headers=fej).json()
    assert re.fullmatch(r"Javító #\d{6}", f["nev"]) and f["pont"] == 0 and f["admin"] is False
    # kóddal (iPhone: a főképernyős app külön tárol); rossz kód ötször, utána a jó sem
    fej2 = belep(k, kod=True)
    assert k.get("/api/v1/fiok", headers=fej2).json()["nev"] == f["nev"]  # ugyanaz a fiók
    k.post("/api/v1/fiok/belepes", json={"email": "dani@pelda.hu"})
    jo = re.search(r"kódot: (\d{6})", k.levelek[-1][2]).group(1)
    for _ in range(5):
        assert k.post("/api/v1/fiok/megerosites", json={"email": "dani@pelda.hu", "kod": "000000" if jo != "000000" else "111111"}).status_code == 422
    assert k.post("/api/v1/fiok/megerosites", json={"email": "dani@pelda.hu", "kod": jo}).status_code == 422
    # ugyanarra a címre óránként legfeljebb 3 levél
    assert k.post("/api/v1/fiok/belepes", json={"email": "dani@pelda.hu"}).status_code == 429
    assert k.post("/api/v1/fiok/kilepes", headers=fej).status_code == 200
    assert k.get("/api/v1/fiok", headers=fej).status_code == 401


def test_nev_valtoztatas(k):
    fej = belep(k)
    assert k.post("/api/v1/fiok/nev", json={"nev": "  Duna   Járó "}, headers=fej).json()["nev"] == "Duna Járó"
    for rossz in ("a@b.hu", "www.pelda.hu", "<b>x</b>"):
        assert k.post("/api/v1/fiok/nev", json={"nev": rossz}, headers=fej).status_code == 422


def test_pontszam():
    from api.fiok import pontszam
    assert pontszam("Nem tudom", None, "", 0) == 1
    assert pontszam("", None, "rövid", 0) == 0
    assert pontszam("X", None, "A tábla szerint Csipke köz, a sarkon.", 0) == 4  # 1 + 3
    assert pontszam("X", None, "A tábla szerint Csipke köz, a sarkon.", 2) == 9  # 1 + 3 + 5
    assert pontszam("", [47.67, 19.07], "", 1) == 6  # pont a térképen 1 + fotó 5


def test_javitas_foto_jovahagyas_es_kivonat(k):
    from api import fiok
    from pipeline import nevfeloldas
    fej = belep(k)
    alap = {"tetel": "nev-cinke-koz", "valasz": "Csipke köz: erről van szó"}
    assert k.post("/api/v1/javitas", json=alap).status_code == 401
    assert k.post("/api/v1/javitas", json=alap | {"tetel": "nincs"}, headers=fej).status_code == 422
    foto = {"kep": _kep_b64(), "lat": 47.6712, "lon": 19.0623, "keszult": "2026:12:27 14:05:00"}
    assert k.post("/api/v1/javitas", json=alap | {"fotok": [foto]}, headers=fej).status_code == 422  # megerősítés nélkül
    r = k.post("/api/v1/javitas", json=alap | {"szoveg": "Az utcatáblán Csipke köz áll, a hulladéknaptár elírta.",
                                               "fotok": [foto], "kep_hozzajarulas": True}, headers=fej)
    assert r.status_code == 200 and r.json()["pont"] == 9, r.text
    assert any("Új javítás vár" in t for _, t, _ in k.levelek)  # értesítés az adminisztrátornak
    fotok = list((k.tmp / "fiokok" / "fotok").glob("*.jpg"))
    assert len(fotok) == 1
    f = k.get("/api/v1/fiok", headers=fej).json()
    assert f["pont"] == 0 and f["fuggo_pont"] == 9 and f["javitasok"][0]["allapot"] == "var"
    # jóváhagyás: csak adminisztrátor
    assert k.get("/api/v1/admin/javitasok", headers=fej).status_code == 403
    admin = belep(k, "admin@pelda.hu")
    lista = k.get("/api/v1/admin/javitasok", headers=admin).json()["javitasok"]
    assert len(lista) == 1 and lista[0]["fotok"][0]["helyadat"] == 1 and lista[0]["fotok"][0]["lat"] == 47.6712
    assert lista[0]["fotok"][0]["hely_forras"] == "foto"  # jelölés nélkül a fájl saját helyadata
    fid = lista[0]["fotok"][0]["id"]
    assert k.get(f"/api/v1/admin/foto/{fid}", headers=admin).headers["content-type"] == "image/jpeg"
    assert k.post(f"/api/v1/admin/javitas/{lista[0]['id']}", json={"allapot": "elfogadva"}, headers=admin).status_code == 200
    # a fotó fájlja a döntés után törlődik, a metaadata megmarad
    assert not list((k.tmp / "fiokok" / "fotok").glob("*.jpg"))
    assert k.get(f"/api/v1/admin/foto/{fid}", headers=admin).status_code == 404
    assert k.get("/api/v1/admin/javitasok?allapot=elfogadva", headers=admin).json()["javitasok"][0]["fotok"][0]["lat"] == 47.6712
    assert k.get("/api/v1/fiok", headers=fej).json()["pont"] == 9
    # nyilvános kivonat név és e-mail nélkül; a névfeloldó emberi döntésként használja
    ki = json.loads((k.tmp / "api" / "emberi-javitasok.json").read_text(encoding="utf-8"))
    t = ki["javitasok"][0]
    assert t["kozterulet"] == "Csipke köz" and t["dontes"] == "helyes" and t["eredeti"] == "Cinke köz" and t["helyadatos_fotoval"]
    assert "dani@pelda.hu" not in json.dumps(ki) and "Javító" not in json.dumps(ki)
    assert nevfeloldas.emberi_dontesek()["Cinke köz"]["helyes"] == "Csipke köz"
    assert fiok.emberi_kozterulet("Nem közterület (pl. dűlő)", "Annavölgy") == (None, "nem_kozterulet")


def test_kozterulet_oldal_jelzi_az_emberi_javitast():
    from pipeline.kozterulet_oldalak import emberi_resz
    t = [{"kozterulet": "Csipke köz", "dontes": "helyes", "eredeti": "Cinke köz", "elfogadva": "2026-12-28",
          "helyadatos_fotoval": True, "fotoval": True, "szoveges": True}]
    h = emberi_resz("Csipke köz", t)
    assert "Emberi javítás" in h and "„Cinke köz”" in h and "helyadatos fotóval, szöveges leírással" in h
    assert emberi_resz("Más utca", t) == ""


def test_regi_foto_30_nap_utan_torlodik(k):
    from api import fiok
    fej = belep(k)
    k.post("/api/v1/javitas", json={"tetel": "postas", "valasz": "Nem tudom", "fotok": [{"kep": _kep_b64()}],
                                    "kep_hozzajarulas": True}, headers=fej)
    with fiok.db() as con:
        con.execute("UPDATE foto SET letrehozva = '2020-01-01T00:00:00+01:00'")
        con.commit()
        assert fiok.takarit(con) == 1
        assert con.execute("SELECT fajl, helyadat FROM foto").fetchone()["fajl"] is None


def test_emberi_javitasok_szama_nev_nelkul(tmp_path, monkeypatch):
    """A döntés mellett nem név áll, hanem hogy hány ember javította; a webapp egyező javításai hozzáadódnak."""
    from pipeline import nevfeloldas
    e = tmp_path / "emberi.json"
    e.write_text(json.dumps({"javitasok": [
        {"tipus": "nev", "eredeti": "Fürk köz", "dontes": "helyes", "kozterulet": "Fürj köz"},
        {"tipus": "nev", "eredeti": "Fürk köz", "dontes": "helyes", "kozterulet": "Fürj köz"},
        {"tipus": "nev", "eredeti": "Cinke köz", "dontes": "helyes", "kozterulet": "Csipke köz"},
        {"tipus": "nev", "eredeti": "Cinke köz", "dontes": "helyes", "kozterulet": "Csipke köz"},
        {"tipus": "nev", "eredeti": "Cinke köz", "dontes": "valodi", "kozterulet": "Cinke köz"}]}), encoding="utf-8")
    monkeypatch.setattr(nevfeloldas, "EMBERI", e)
    app = nevfeloldas.emberi_dontesek()
    assert app["Cinke köz"] == {"helyes": "Csipke köz", "emberek": 2}  # a többség döntése, kettő erősítette meg
    d = nevfeloldas.osszevon({"Fürk köz": {"helyes": "Fürj köz", "indok": "elírás (Valaki döntése)", "emberek": 1},
                              "Füves köz": {"helyes": "Füzes köz"}}, app)
    assert d["Fürk köz"]["emberek"] == 3 and d["Füves köz"]["emberek"] == 1
    assert nevfeloldas.dontes_indok(d["Fürk köz"], "kezi") == "elírás (3 emberi javítás)"  # név nélkül
    assert nevfeloldas.dontes_indok({"nem_kozterulet": True}, "nem_kozterulet") == "nem közterület (1 emberi javítás)"
    t = nevfeloldas.Nevtar({"Fürj köz": None, "Csipke köz": None}, d).felold("Fürk köz")
    assert t.mod == "kezi" and t.nev == "Fürj köz" and t.emberi == 3 and "döntése" not in t.indok


def test_foto_helye_a_telefonrol_es_regi_adatbazis(k):
    from api import fiok
    # régi adatbázis: a foto táblában még nincs hely_forras oszlop; a db() magától hozzáadja
    with fiok.db() as con:
        con.execute("DROP TABLE foto")
        con.execute("CREATE TABLE foto (id INTEGER PRIMARY KEY, javitas_id INTEGER NOT NULL, fajl TEXT, lat REAL, lon REAL, "
                    "keszult TEXT, helyadat INTEGER NOT NULL DEFAULT 0, letrehozva TEXT NOT NULL, torolve TEXT)")
        con.commit()
    fej = belep(k)
    fotok = [{"kep": _kep_b64(), "lat": 47.6701, "lon": 19.0751, "hely_forras": "telefon", "pontossag": 12},
             {"kep": _kep_b64(), "keszult": "2027:01:02 15:04:14"},
             {"kep": _kep_b64(), "lat": 47.67, "lon": 19.07, "hely_forras": "barmi"}]
    r = k.post("/api/v1/javitas", json={"tetel": "nev-cinke-koz", "fotok": fotok, "kep_hozzajarulas": True}, headers=fej)
    assert r.status_code == 200, r.text
    with fiok.db() as con:
        sorok = [tuple(x) for x in con.execute("SELECT helyadat, hely_forras FROM foto ORDER BY id")]
    assert sorok == [(1, "telefon"), (0, None), (1, "foto")]
