# SPDX-License-Identifier: EUPL-1.2
"""A hiánylista (pipeline/hianylista.py) és a „Segítek!” végpont tesztjei, hálózat nélkül."""
import json
import sqlite3

from fastapi.testclient import TestClient

from api import app as api_app
from pipeline import hianylista as hl


def _db(path, docs):
    con = sqlite3.connect(path)
    con.executescript("""CREATE TABLE dokumentum (id TEXT PRIMARY KEY, tipus TEXT, szam TEXT, datum TEXT, cim TEXT,
        url TEXT, mellekletek TEXT, temak TEXT, forras TEXT, szoveg TEXT, extra TEXT);
        CREATE VIRTUAL TABLE kereso USING fts5(id UNINDEXED, cim, temak, szoveg, tokenize = 'unicode61 remove_diacritics 2');""")
    for azon, tipus, szoveg in docs:
        con.execute("INSERT INTO dokumentum VALUES (?,?,?,?,?,?,?,?,?,?,?)", (azon, tipus, "", "2026-05-01", azon, "", "", "", "", szoveg, ""))
        con.execute("INSERT INTO kereso VALUES (?,?,?,?)", (azon, azon, "", szoveg))
    con.commit()
    return con


def test_hivatkozas_es_szoveg_megkulonboztetese(tmp_path):
    con = _db(tmp_path / "b.sqlite", [
        ("ules-2", "ulesanyag", "Lejárt határidejű határozatok: 150/2026. (VII. 29.) Kt. sz. határozat végrehajtása megtörtént."),
        ("ules-3", "ulesanyag", "az SZMSZ-ről szóló 15/2025. (VI. 3.) önkormányzati rendelet 8. melléklete szerint")])
    ev = {"ellenorizve": "2026-12-12", "mappa": ""}
    t150 = {"id": "hatarozat-2026-150", "szam": "150/2026", "cim": "Kitüntetés", "mellekletek": []}
    assert hl.tetel(t150, ev, con, [], [], "2026-12-12")["allapot"] == "emlites"  # csak hivatkozás
    t15 = {"id": "hatarozat-2025-015", "szam": "15/2025", "cim": "Interpelláció", "mellekletek": []}
    assert hl.tetel(t15, ev, con, [], [], "2026-12-12")["allapot"] == "nem_talaltuk"  # az azonos számú rendelet nem az


def test_ures_sorszam_nem_hiany():
    import datetime

    from pipeline import hatarozatok as h
    t = [{"id": "h", "szam": "299/2012", "cim": "299/2012. Kt. határozat – ÜRES", "url": "", "nincs_kozzeteve_ota": "2026-12-11"}]
    assert h.nem_kozzetettek(t, datetime.date(2026, 12, 12)) == []


def test_idezes_es_fajlnev():
    m = hl.idezes_minta("82/2026")
    assert m.search("a 82/2026. (IV. 30.) Kt. határozat").groups() == ("IV", "30")
    assert m.search("82/2026.(IV.30.) Kt.") and not m.search("182/2026. (IV. 30.) Kt.") and not m.search("82/2026 szám")
    assert not m.search("82/2026. (IV. 30.) önkormányzati rendelet")
    fajlok = [("2026/4/Testuleti/082_2026_interpellacio.pdf", "u1"), ("2026/4/1820-2026.pdf", "u2")]
    assert [x["url"] for x in hl.fajlnev_talalatok({"szam": "82/2026"}, fajlok)] == ["u1"]


def test_tetel_allapotai(tmp_path):
    con = _db(tmp_path / "a.sqlite", [
        ("ules-1", "ulesanyag", "Jegyzőkönyv. 82/2026. (IV. 30.) Kt. határozat: a Képviselő-testület az interpellációt elfogadja."),
        ("hatarozat-2026-082", "hatarozat", "82/2026. (IV. 30.) a saját szövege nem számít")])
    ev = {"ellenorizve": "2026-12-12", "mappa": "TOK"}
    t82 = {"id": "hatarozat-2026-082", "szam": "82/2026", "cim": "82/2026. Kt. határozat – Interpelláció", "forras": "https://sz",
           "mellekletek": ["https://nc/082-2026-Melleklet-01-Interpellacio-2026-04-30.pdf"], "nincs_kozzeteve_ota": "2026-12-11"}
    x = hl.tetel(t82, ev, con, [], [], "2026-12-12")
    assert x["allapot"] == "jegyzokonyvben" and x["datum_idezetbol"] == "2026-04-30"  # a jegyzőkönyv közli a szövegét
    arch = next(l for l in x["lepesek"] if l["lepes"] == "archivum_szoveg")
    assert [a["id"] for a in arch["talalatok"]] == ["ules-1"]  # a határozat maga nem találat
    mappa = next(l for l in x["lepesek"] if l["lepes"] == "evfolyam_mappa")
    assert "Melleklet-01" in mappa["eredmeny"] and mappa["hol"].endswith("/s/TOK")
    t150 = {"id": "hatarozat-2026-150", "szam": "150/2026", "cim": "150/2026. Kt. határozat – Kitüntetés", "mellekletek": []}
    kezi = [{"hol": "https://kimittud.hu", "mikor": "2026-12-12", "eredmeny": "Nincs korábbi igénylés."}]
    y = hl.tetel(t150, ev, con, [], kezi, "2026-12-12")
    assert y["allapot"] == "nem_talaltuk" and y["lepesek"][-1]["hol"] == "https://kimittud.hu"
    assert hl.tetel({**t150, "mellekletek": ["u"]}, ev, con, [], [], "2026-12-12")["allapot"] == "csak_melleklet"


def test_segitek_vegpont(tmp_path, monkeypatch):
    from pipeline import common
    (tmp_path / "hianylista.json").write_text(json.dumps({"tetelek": [{"id": "hatarozat-2026-150", "szam": "150/2026", "cim": "Kitüntetés"}]}))
    monkeypatch.setattr(common, "SITE_API", tmp_path)
    kuldott = []
    monkeypatch.setattr(api_app, "javaslat_kuld", lambda targy, szoveg, valasz="": kuldott.append((targy, szoveg)) or True)
    api_app._javaslatok.clear()
    k = TestClient(api_app.app)
    r = k.post("/api/v1/segitek", json={"tema": "hatarozat-2026-150", "hol": "https://pelda.hu/150.pdf", "kitoltve_mp": 20})
    assert r.status_code == 200 and "150/2026" in kuldott[0][0] and "pelda.hu" in kuldott[0][1]
    assert k.post("/api/v1/segitek", json={"tema": "modszertan", "szoveg": "A városi lapot is nézzék.", "kitoltve_mp": 20}).status_code == 200
    assert k.post("/api/v1/segitek", json={"tema": "ismeretlen", "szoveg": "x", "kitoltve_mp": 20}).status_code == 422
    assert k.post("/api/v1/segitek", json={"tema": "modszertan", "kitoltve_mp": 20}).status_code == 422  # üres
    assert k.post("/api/v1/segitek", json={"tema": "modszertan", "szoveg": "x", "email": "a@b.hu", "kitoltve_mp": 20}).status_code == 422
    db = len(kuldott)
    api_app._javaslatok.clear()  # óránként öt üzenet IP-nként: a korlátot külön teszt nézi
    assert k.post("/api/v1/segitek", json={"tema": "modszertan", "szoveg": "x", "weboldal": "spam", "kitoltve_mp": 20}).json()["ok"]
    assert len(kuldott) == db  # a csapdába esett robot üzenete nem megy el
