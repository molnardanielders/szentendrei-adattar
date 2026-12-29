# SPDX-License-Identifier: EUPL-1.2
"""A forrásfigyelő, a riasztás, a szervezetlista és a régi rendeletek tesztjei, hálózat nélkül."""
import io
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from pipeline import common, forrasfigyelo as ff, rendeletek, riasztas, szovegek

SZERVEZETEK = Path(__file__).resolve().parents[1] / "pipeline" / "forrasok" / "szervezetek-szentendre.json"


# --- szervezetlista -----------------------------------------------------------------------------------------------

def test_szervezetlista_kotelezo_mezok_es_https():
    adat = json.loads(SZERVEZETEK.read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", adat["ellenorizve"])
    nevek = set()
    for kulcs in ("gazdasagi_tarsasagok", "koltsegvetesi_szervek"):
        assert adat[kulcs], kulcs
        for t in adat[kulcs]:
            for mezo in ("nev", "feladatok", "honlap", "forras"):
                assert t.get(mezo), (t.get("nev"), mezo)
            assert t["nev"] not in nevek, t["nev"]
            nevek.add(t["nev"])
            for u in [t["honlap"], *t["forras"]]:
                assert u.startswith("https://") and urlparse(u).netloc, (t["nev"], u)
            if kulcs == "gazdasagi_tarsasagok":
                assert t.get("tulajdon"), t["nev"]


def test_szervezet_oldalak_pdf_nelkul():
    forras, honlap = ff.szervezet_oldalak({"gazdasagi_tarsasagok": [
        {"nev": "A", "honlap": "https://a.hu", "forras": ["https://szentendre.hu/x", "https://szentendre.hu/terv.PDF"]}]})
    assert forras == {"https://szentendre.hu/x": "A"} and honlap == {"https://a.hu": "A"}


# --- eltűnt tételek -----------------------------------------------------------------------------------------------

def test_eltunteket_megtart_es_visszakerul():
    regi = [{"id": "r-1", "szam": "1/2015"}, {"id": "r-2", "szam": "2/2015"}]
    lista, eltunt = common.eltunteket_megtart(regi, [{"id": "r-1", "szam": "1/2015"}], "2026-12-08")
    assert eltunt == ["2/2015"] and lista[1] == {"id": "r-2", "szam": "2/2015", "forrasbol_eltunt": "2026-12-08"}
    lista2, eltunt2 = common.eltunteket_megtart(lista, [{"id": "r-1", "szam": "1/2015"}], "2026-12-09")
    assert eltunt2 == [] and lista2[1]["forrasbol_eltunt"] == "2026-12-08"  # az első nap marad
    lista3, _ = common.eltunteket_megtart(lista2, [{"id": "r-1"}, {"id": "r-2", "szam": "2/2015"}], "2026-12-10")
    assert "forrasbol_eltunt" not in lista3[1]


# --- riasztás -----------------------------------------------------------------------------------------------------

def test_riasztas_csak_uj_es_helyreallt(tmp_path, monkeypatch):
    monkeypatch.setattr(riasztas, "ALLAPOT", tmp_path / "r.json")
    monkeypatch.setattr(riasztas, "KIMENO", tmp_path / "ki")
    monkeypatch.delenv("RIASZTAS_KULDES", raising=False)
    eredeti = riasztas.kuld
    monkeypatch.setattr(riasztas, "kuld", lambda *a, **k: eredeti(*a, **k) or True)  # mintha a levél elment volna
    e = riasztas.feldolgoz({"a": "A gond"}, most="2026-12-08T03:00")
    assert e["uj"] == ["A gond"] and len(list((tmp_path / "ki").glob("*.eml"))) == 1
    e = riasztas.feldolgoz({"a": "A gond"}, most="2026-12-09T03:00")
    assert e["uj"] == [] and len(list((tmp_path / "ki").glob("*.eml"))) == 1  # ugyanarról nincs új levél
    e = riasztas.feldolgoz({}, ["Eltűnt 3 tétel"], most="2026-12-10T03:00")
    assert e["helyreallt"] == ["A gond"] and e["esemenyek"] == ["Eltűnt 3 tétel"]
    assert len(list((tmp_path / "ki").glob("*.eml"))) == 2


def test_riasztas_jelzetlen_gond_addig_jelez_amig_level_nem_megy(tmp_path, monkeypatch):
    """A küldés bekapcsolása előtt rögzült (vagy el nem ment levélben szereplő) gond nem marad ki csendben."""
    monkeypatch.setattr(riasztas, "ALLAPOT", tmp_path / "r.json")
    monkeypatch.setattr(riasztas, "KIMENO", tmp_path / "ki")
    kuldott = []
    sikeres = [False]
    monkeypatch.setattr(riasztas, "kuld", lambda targy, szoveg, *a: kuldott.append(szoveg) or sikeres[0])
    riasztas.feldolgoz({"a": "A gond"}, most="2026-12-08T03:00")          # a levél nem megy el
    e = riasztas.feldolgoz({"a": "A gond"}, most="2026-12-09T03:00")
    assert e["jelzetlen"] == ["A gond"] and "MÉG NEM JELZETT" in kuldott[-1]
    sikeres[0] = True
    riasztas.feldolgoz({"a": "A gond"}, most="2026-12-10T03:00")          # most elment
    n = len(kuldott)
    e = riasztas.feldolgoz({"a": "A gond"}, most="2026-12-11T03:00")
    assert e["jelzetlen"] == [] and len(kuldott) == n                      # utána már nincs ismétlés
    # régi állapotfájl („jelezve” mező nélkül): a gond jelzetlennek számít
    (tmp_path / "r.json").write_text('{"b": {"leiras": "B gond", "elso": "2026-12-01T03:00", "utolso": "x"}}')
    e = riasztas.feldolgoz({"b": "B gond"}, most="2026-12-12T03:00")
    assert e["jelzetlen"] == ["B gond"]


# --- dokumentumok ellenőrzése ---------------------------------------------------------------------------------------

def _figyelo(tmp_path, monkeypatch, urlek, valaszok):
    monkeypatch.setattr(ff, "NYILVANOS", tmp_path / "elerhetetlen.json")
    monkeypatch.setattr(ff, "SZUNET", 0)
    monkeypatch.setattr(ff, "dokumentumok", lambda: urlek)
    monkeypatch.setattr(ff, "elerheto", lambda u, fej=True: valaszok[u])


def test_ket_hiba_utan_elerhetetlen_es_helyreall(tmp_path, monkeypatch):
    urlek = {"d1": "https://a.hu/1.pdf", "d2": "https://a.hu/2.pdf"}
    valaszok = {"https://a.hu/1.pdf": (False, "404"), "https://a.hu/2.pdf": (True, "200")}
    _figyelo(tmp_path, monkeypatch, urlek, valaszok)
    allapot, gondok = {}, {}
    ff.dokumentumok_ellenorzese(allapot, gondok, 10)
    assert json.loads((tmp_path / "elerhetetlen.json").read_text()) == {}  # egy hiba még nem elég
    allapot["dokumentumok"]["d1"]["ellenorizve"] = allapot["dokumentumok"]["d2"]["ellenorizve"] = "2000-01-01"
    ff.dokumentumok_ellenorzese(allapot, gondok, 10)
    ny = json.loads((tmp_path / "elerhetetlen.json").read_text())
    assert list(ny) == ["d1"] and ny["d1"]["kod"] == "404" and "dokumentumok" in gondok
    valaszok["https://a.hu/1.pdf"] = (True, "200")
    ff.dokumentumok_ellenorzese(allapot, {}, 10)
    assert json.loads((tmp_path / "elerhetetlen.json").read_text()) == {}


def test_kiszolgalohiba_nem_jelol_dokumentumot(tmp_path, monkeypatch):
    urlek = {f"d{i}": f"https://le.hu/{i}.pdf" for i in range(6)}
    _figyelo(tmp_path, monkeypatch, urlek, {u: (False, "ConnectionError") for u in urlek.values()})
    allapot, gondok = {}, {}
    for _ in range(3):
        e = ff.dokumentumok_ellenorzese(allapot, gondok, 10)
    assert e["kiszolgalohiba"] == ["le.hu"] and "kiszolgalo:le.hu" in gondok
    assert json.loads((tmp_path / "elerhetetlen.json").read_text()) == {}


def test_minta_a_legregebben_ellenorzottekbol(tmp_path, monkeypatch):
    urlek = {"a": "https://x.hu/a", "b": "https://x.hu/b", "c": "https://x.hu/c"}
    _figyelo(tmp_path, monkeypatch, urlek, {u: (True, "200") for u in urlek.values()})
    allapot = {"dokumentumok": {"a": {"ellenorizve": "2026-12-01"}, "b": {"ellenorizve": "2026-11-01"}}}
    ff.dokumentumok_ellenorzese(allapot, {}, 2)
    assert allapot["dokumentumok"]["a"]["ellenorizve"] == "2026-12-01"  # a legfrissebb kimaradt
    assert allapot["dokumentumok"]["c"]["ellenorizve"] != "" and allapot["dokumentumok"]["b"]["ellenorizve"] != "2026-11-01"


def test_futas_gondjai():
    gondok, esemenyek = {}, []
    ff.gyujtok_gondjai({"hiba": "X", "lepesek": {
        "tervezetek": {"hiba": "timeout"},
        "rendeletek": {"eltunt": [], "archiv": {"ures": [2012], "eltunt": ["3/2015"]}},
        "hatarozatok": {"eltunt": ["5/2020"], "eltunt_db": 1},
        "cegdokumentumok": {"vsz": {"besorolatlan": ["Új oldal"], "eltunt": 2}}}}, gondok, esemenyek)
    assert {"futas", "lepes:tervezetek", "ures:rendelet-2012", "besorolatlan:vsz"} <= set(gondok)
    assert len(esemenyek) == 3 and "3/2015" in esemenyek[0]


# --- régi rendeletek és Word-szöveg --------------------------------------------------------------------------------

ARCHIV_OLDAL = """<div class="entry-content"><table><tbody>
<tr><td><h4><a href="https://archiv.szentendre.hu/wp-content/uploads/2017/08/1.doc">1/2015.</a></h4></td>
<td><h4><strong>Szentendre Város Önkormányzat Képviselő-testületének 1/2015. (I.27.) önkormányzati rendelete
egyes rendeletek módosításáról</strong></h4></td></tr>
<tr><td><a href="https://archiv.szentendre.hu/wp-content/uploads/2017/08/2.doc">2/2015.</a></td>
<td><strong>… 2/2015. (II. 17.) önkormányzati rendelete a költségvetésről</strong>
<p><a href="https://archiv.szentendre.hu/wp-content/uploads/2017/08/2-mell.pdf">melléklet</a></p></td></tr>
<tr><td><a href="https://archiv.szentendre.hu/wp-content/uploads/x.doc">11/20153.</a></td>
<td><strong>… 11/2015. (V.14.) önkormányzati rendelete a településképről</strong></td></tr>
<tr><td>7/2015.</td><td>ÜRES</td></tr>
</tbody></table></div>"""


def test_regi_rendeletek_tablazata():
    t = {x["szam"]: x for x in rendeletek.parse_archiv(ARCHIV_OLDAL, "https://archiv.szentendre.hu/x/", 2015)}
    assert set(t) == {"1/2015", "2/2015", "11/2015"}  # az elírt sorszám a címből, az „ÜRES” kimarad
    assert t["1/2015"]["datum"] == "2015-01-27" and t["2/2015"]["datum"] == "2015-02-17"
    assert t["2/2015"]["url"].endswith("/2.doc") and t["2/2015"]["mellekletek"] == [
        "https://archiv.szentendre.hu/wp-content/uploads/2017/08/2-mell.pdf"]
    assert t["2/2015"]["cim"].endswith("a költségvetésről") and "költségvetés" in t["2/2015"]["temak"]


def test_docx_szoveg_es_letoltes_forrasai():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", '<w:document><w:body><w:p><w:r><w:t>Első</w:t></w:r><w:r><w:t xml:space="preserve"> sor</w:t>'
                                        "</w:r></w:p><w:p><w:r><w:t>Második &amp; sor</w:t></w:r></w:p></w:body></w:document>")
    assert szovegek.kinyer_barmi(b.getvalue()) == "Első sor\nMásodik & sor"
    assert szovegek.kinyer_barmi(b"Rar!") is None
    assert szovegek.letoltheto("https://archiv.szentendre.hu/wp-content/uploads/2017/08/1.doc")
    assert not szovegek.letoltheto("https://njt.hu/jogszabaly/2015-1-20-X")
    assert szovegek.letoltesi_url("https://archiv.szentendre.hu/wp-content/uploads/a.doc").endswith("/a.doc")


def test_kimaradt_fajlok_riasztanak():
    gondok, esemenyek = {}, []
    ff.gyujtok_gondjai({"lepesek": {
        "ulesanyagok": {"hibas": ["a.zip"], "futtathato_kihagyva": ["testuleti: x/telepito.exe"]},
        "ulesdokumentumok": {"kimaradt": 3, "uj_kimaradt": ["x.zip / rajz.dwg: ismeretlen"], "uj_kimaradt_db": 1,
                             "hibas": 1, "hibas_fajlok": ["y.zip: BadZipFile"]},
        "szovegek": {"hibas": ["5/2012"], "mellekletek": {"hibas": 2}}}}, gondok, esemenyek)
    assert {"letoltes:ulesanyagok", "futtathato:ulesanyagok", "kimaradt:ulesdokumentumok", "hibas:ulesdokumentumok",
            "szoveg:rendelet-hatarozat", "letoltes:mellekletek"} <= set(gondok)
    assert any("rajz.dwg" in e for e in esemenyek)


def test_tartalomfigyelt_oldal_valtozasa_teendovel(monkeypatch):
    """A Rendészet parkolási oldala: a tartalma változásáról jelzés megy, a saját teendővel."""
    from types import SimpleNamespace

    from pipeline import forrasfigyelo as ff
    url = next(iter(ff.TARTALOM_FIGYELT))
    szoveg = {"html": "<main>II. zóna 600 Ft/óra</main>"}
    monkeypatch.setattr(ff, "figyelt_oldalak", lambda: {})
    monkeypatch.setattr(ff, "read_json", lambda *a, **k: {})
    monkeypatch.setattr(ff, "SZUNET", 0)
    monkeypatch.setattr(ff.requests, "get", lambda u, **k: SimpleNamespace(status_code=200, text=szoveg["html"]))
    allapot, gondok = {}, {}
    ff.oldalak_ellenorzese(allapot, gondok)
    assert not gondok and allapot["lenyomatok"][url]["nyugtazva"]
    szoveg["html"] = "<main>II. zóna 700 Ft/óra</main>"
    e = ff.oldalak_ellenorzese(allapot, gondok)
    assert url in e["valtozott"] and "parkolási díjak és zónák oldala" in gondok[f"valtozas:{url}"]
    assert "vesse össze a parkolási rendelettel" in gondok[f"valtozas:{url}"]


def test_szervezetlista_pdf_archivalas_eltunes_es_valtozas(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from pipeline import archiv
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(ff, "SZUNET", 0)
    url = "https://ph.szentendre.hu/nextcloud/terv.pdf"
    monkeypatch.setattr(ff, "read_json", lambda *a, **k: {"gazdasagi_tarsasagok": [
        {"nev": "Cég", "honlap": "https://c.hu", "forras": ["https://szentendre.hu/oldal", url]}]})
    valasz = {"r": SimpleNamespace(status_code=200, content=b"%PDF-1 v1")}
    monkeypatch.setattr(ff.requests, "get", lambda u, **k: valasz["r"])
    allapot, gondok, esem = {}, {}, []
    e = ff.pdf_forrasok_ellenorzese(allapot, gondok, esem)
    assert e == {"pdf": 1, "archivalt_uj": 1, "hibas": []} and not gondok and not esem
    assert archiv.legutobbi(ff.pdf_azonosito(url)) == b"%PDF-1 v1"
    valasz["r"] = SimpleNamespace(status_code=200, content=b"%PDF-1 v2")  # a forrás kicserélte
    ff.pdf_forrasok_ellenorzese(allapot, gondok, esem)
    assert len(esem) == 1 and "Megváltozott" in esem[0] and len(archiv.valtozatok(ff.pdf_azonosito(url))) == 2
    valasz["r"] = SimpleNamespace(status_code=404, content=b"{}")  # eltűnt: két hiba után riaszt
    ff.pdf_forrasok_ellenorzese(allapot, gondok, esem)
    assert not gondok
    ff.pdf_forrasok_ellenorzese(allapot, gondok, esem)
    assert list(gondok) == [f"pdf:{url}"] and "archív másolatunk megvan" in gondok[f"pdf:{url}"]
    valasz["r"] = SimpleNamespace(status_code=200, content=b"<html>hiba</html>")  # nem PDF: az is hiba
    g2 = {}
    ff.pdf_forrasok_ellenorzese(allapot, g2, esem)
    assert g2 and "nem PDF" in g2[f"pdf:{url}"]


def test_hatarozat_mappa_hianya_riaszt():
    gondok, esem = {}, []
    ff.gyujtok_gondjai({"lepesek": {"hatarozatok": {"mappa_nincs": ["2026"]}}}, gondok, esem)
    assert "mappa:hatarozatok" in gondok and "2026" in gondok["mappa:hatarozatok"]


def test_forrasnal_nem_letezo_fajl_hetente_es_kulon_okkal(tmp_path, monkeypatch):
    """A régi honlap nem létező fájlra hivatkozik (404): nem napi „hibás”, hanem külön jelzés, és hetente próbáljuk."""
    import requests as rq
    from types import SimpleNamespace
    from pipeline import archiv, szovegek
    adatok = tmp_path / "adatok"
    (adatok / "rendeletek").mkdir(parents=True)
    url = "https://archiv.szentendre.hu/wp-content/uploads/2017/08/19.-rossz-nevE.doc"
    mell = "https://archiv.szentendre.hu/wp-content/uploads/2017/08/29-Melleklet.pdf"
    (adatok / "rendeletek" / "2017.json").write_text(json.dumps(
        [{"id": "rendelet-2017-019", "szam": "19/2017", "url": url, "mellekletek": [mell]}]), encoding="utf-8")
    monkeypatch.setattr(szovegek, "ADATOK", adatok)
    monkeypatch.setattr(szovegek, "ALLAPOT", adatok / "szoveg" / "_allapot.json")
    monkeypatch.setattr(szovegek, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    hivasok = []

    def nincs(u, **k):
        hivasok.append(u)
        raise rq.HTTPError("404 Client Error", response=SimpleNamespace(status_code=404))
    monkeypatch.setattr(szovegek, "http_get", nincs)
    e = szovegek.run()
    assert e["hibas"] == [] and e["forrasnal_hianyzik"] == ["19/2017"]
    assert e["mellekletek"]["hibas"] == 0 and e["mellekletek"]["forrasnal_hianyzik"] == [f"19/2017 melléklete: {mell}"]
    gondok, esem = {}, []
    ff.gyujtok_gondjai({"lepesek": {"szovegek": e}}, gondok, esem)
    assert list(gondok) == ["hianyzik:forras"] and "404" in gondok["hianyzik:forras"]
    hivasok.clear()
    e = szovegek.run()  # másnap: a várost nem kérjük le újra (csak a Jogszabálytárat), de továbbra is jelezzük
    assert not [h for h in hivasok if "szentendre" in h] and e["forrasnal_hianyzik"] == ["19/2017"]


NJT_OLDAL = """<html><body><div id="jogszab"><div class="hataly">2017. 05. 16.</div>
<h1>Szentendre Város Önkormányzat Képviselő-testületének 19/2017. (V.15.) önkormányzati rendelete</h1>
<p>a szentendrei lokálpatriotizmus erősítéséről</p><p>1. § A rendelet célja …</p></div></body></html>"""


def test_404_es_rendelet_szovege_a_jogszabalytarbol(tmp_path, monkeypatch):
    """Ha a város linkje nem létező fájlra mutat, a rendelet szövege a Nemzeti Jogszabálytárból pótlódik, és a
    hiányzó melléklet jelzésében ott, hogy melyik dokumentumé; a már nem hivatkozott régi hiányzó kikerül."""
    import requests as rq
    from types import SimpleNamespace
    from pipeline import archiv, szovegek
    adatok = tmp_path / "adatok"
    (adatok / "rendeletek").mkdir(parents=True)
    url = "https://archiv.szentendre.hu/wp-content/uploads/2017/08/19.-rossz-nevE.doc"
    (adatok / "rendeletek" / "2017.json").write_text(json.dumps(
        [{"id": "rendelet-2017-19", "szam": "19/2017", "url": url, "mellekletek": []}]), encoding="utf-8")
    (adatok / "szoveg").mkdir()
    (adatok / "szoveg" / "_allapot.json").write_text(json.dumps(
        {"_hianyzo_mellekletek": {"https://regi/x.pdf": {"url": "https://regi/x.pdf", "ota": "2026-12-01",
                                                          "utolso_proba": "2026-12-28"}}}), encoding="utf-8")
    monkeypatch.setattr(szovegek, "ADATOK", adatok)
    monkeypatch.setattr(szovegek, "ALLAPOT", adatok / "szoveg" / "_allapot.json")
    monkeypatch.setattr(szovegek, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")

    def letolt(u, **k):
        if "njt.jog.gov.hu" in u:
            return SimpleNamespace(text=NJT_OLDAL, content=NJT_OLDAL.encode())
        raise rq.HTTPError("404 Client Error", response=SimpleNamespace(status_code=404))
    monkeypatch.setattr(szovegek, "http_get", letolt)
    e = szovegek.run()
    assert e["forrasnal_hianyzik"] == [] and e["njt_potolva"] == ["19/2017"]
    assert e["mellekletek"]["forrasnal_hianyzik"] == []                   # a régi, már nem hivatkozott kikerült
    assert "lokálpatriotizmus" in (adatok / "szoveg" / "rendelet-2017-19.txt").read_text(encoding="utf-8")
    a = json.loads((adatok / "szoveg" / "_allapot.json").read_text(encoding="utf-8"))["rendelet-2017-19"]
    assert a["szoveg_forras"].endswith("2017-19-SP-5Y420.0") and a["szoveg_idoallapot"] == "2017-05-16"
    gondok, esem = {}, []
    ff.gyujtok_gondjai({"lepesek": {"szovegek": e}}, gondok, esem)
    assert "hianyzik:forras" not in gondok and any("Jogszabálytárból pótoltuk" in x for x in esem)
    assert szovegek.njt_potlas({"id": "hatarozat-2017-19"}) is None       # határozat nincs a Jogszabálytárban


def test_level_targya_a_tagolast_koveti():
    assert riasztas.targy_osszegzes(1, 4, 0) == "1 esemény, 4 gond"
    assert riasztas.targy_osszegzes(0, 0, 2) == "2 helyreállt"
