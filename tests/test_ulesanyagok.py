# SPDX-License-Identifier: EUPL-1.2
"""Az ülésanyag-archiváló tesztjei, hálózat nélkül."""
import json

from pipeline import archiv
from pipeline import ulesanyagok as u

LISTA = """<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">
<d:response><d:href>/nextcloud/public.php/dav/files/TOK/Test%C3%BCleti%20%C3%BCl%C3%A9sek/</d:href>
<d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
<d:response><d:href>/nextcloud/public.php/dav/files/TOK/Test%C3%BCleti%20%C3%BCl%C3%A9sek/2025/1.%20Janu%C3%A1r/meghivo.pdf</d:href>
<d:propstat><d:prop><d:getcontentlength>1000</d:getcontentlength><d:getetag>&quot;e1&quot;</d:getetag>
<d:getlastmodified>Tue, 16 Sep 2025 05:33:36 GMT</d:getlastmodified><d:resourcetype/></d:prop></d:propstat></d:response>
<d:response><d:href>/nextcloud/public.php/dav/files/TOK/Test%C3%BCleti%20%C3%BCl%C3%A9sek/2026/2.%20Febru%C3%A1r/eloterjesztesek.zip</d:href>
<d:propstat><d:prop><d:getcontentlength>5000</d:getcontentlength><d:getetag>"e2"</d:getetag><d:resourcetype/></d:prop></d:propstat></d:response>
<d:response><d:href>/nextcloud/public.php/dav/files/TOK/Test%C3%BCleti%20%C3%BCl%C3%A9sek/2026/telepito.exe</d:href>
<d:propstat><d:prop><d:getcontentlength>10</d:getcontentlength><d:getetag>"e3"</d:getetag><d:resourcetype/></d:prop></d:propstat></d:response>
</d:multistatus>"""


def test_lista_feldolgozasa():
    f = {x["nev"]: x for x in u.feldolgoz_listat(LISTA, "TOK", "testuleti")}
    assert set(f) == {"meghivo.pdf", "eloterjesztesek.zip", "telepito.exe"}
    m = f["meghivo.pdf"]
    assert m["ut"] == "Testületi ülések/2025/1. Január/meghivo.pdf" and m["ev"] == "2025"
    assert m["meret"] == 1000 and m["etag"] == "e1" and m["id"] == u.fajl_id("testuleti", m["ut"])
    assert m["url"].endswith("/files/TOK/Test%C3%BCleti%20%C3%BCl%C3%A9sek/2025/1.%20Janu%C3%A1r/meghivo.pdf")
    assert f["eloterjesztesek.zip"]["etag"] == "e2"


def _kornyezet(tmp_path, monkeypatch, lemez=True):
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(u, "ADATOK", tmp_path / "adatok")
    monkeypatch.setattr(u, "SZUNET", 0)
    monkeypatch.setattr(u, "GYUJTEMENYEK", {"testuleti": {"token": "TOK", "mappa": "", "nev": "x"}})
    monkeypatch.setattr(u, "listaz", lambda gy, nev: u.feldolgoz_listat(LISTA, "TOK", nev))
    monkeypatch.setattr(archiv, "lemez_engedi", lambda meret=0: lemez)
    letoltott = []

    def letolt(f, nev):
        letoltott.append(f["nev"])
        return archiv.ment_folyamkent(iter([b"PK\x03\x04", f["nev"].encode()]), azonosito=f["id"], url=f["url"])

    monkeypatch.setattr(u, "letolt", letolt)
    return letoltott


def test_legfrissebb_elol_keret_es_nem_ismetel(tmp_path, monkeypatch):
    """Az .exe-t is letöltjük (önkicsomagoló archívum lehet; soha nem futtatjuk), a többi futtathatót nem."""
    letoltott = _kornyezet(tmp_path, monkeypatch)
    e = u.run(napi_gb=0.000001)  # 1000 bájt: az első fájl mindig mehet, a többi a keret miatt vár
    assert letoltott == ["eloterjesztesek.zip", "telepito.exe"] and e["hatravan_db"] == 1
    assert e["futtathato_kihagyva"] == []
    e = u.run(napi_gb=1)
    assert letoltott == ["eloterjesztesek.zip", "telepito.exe", "meghivo.pdf"] and e["hatravan_db"] == 0
    assert len(json.loads((tmp_path / "adatok" / "ulesanyagok" / "testuleti.json").read_text())) == 3


def test_lemezvedelem_megallit(tmp_path, monkeypatch):
    letoltott = _kornyezet(tmp_path, monkeypatch, lemez=False)
    e = u.run(napi_gb=1)
    assert letoltott == [] and e["lemez_megallitotta"] and e["hatravan_db"] == 3


def test_folyamkent_mentes(tmp_path, monkeypatch):
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    r = archiv.ment_folyamkent(iter([b"%PDF-1.4 ", b"tartalom"]), azonosito="x", url="https://a/b.pdf")
    assert r["uj_valtozat"] and r["meret"] == 17 and archiv.fajl(r["sha256"]).suffix == ".pdf"
    assert not archiv.ment_folyamkent(iter([b"%PDF-1.4 tartalom"]), azonosito="x")["uj_valtozat"]
    assert archiv.legutobbi("x") == b"%PDF-1.4 tartalom"
    assert not list((tmp_path / "archiv").glob("*.tmp"))
