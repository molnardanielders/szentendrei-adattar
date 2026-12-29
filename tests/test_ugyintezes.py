# SPDX-License-Identifier: EUPL-1.2
"""Az Ügyintézés oldal adatgyűjtőjének tesztjei, a forrásoldalak valódi szerkezetét követő mintákkal (2026-12-12)."""
import datetime
import json

import pytest

from pipeline import ugyintezes as u

KH_JARASI = """<html><body>
<h5><button data-toggle="collapse" data-target="#v-collapse-0"> Kormányablak Osztály 2. - Tahitótfalu <i></i></button></h5>
<div id="v-collapse-0"><div>
 <div><span>Vezető: </span><div>Valaki</div></div>
 <div><span>Cím: </span><div><p translate="no"><span>Tahitótfalu</span><br><span>Szabadság tér 3.</span><br><span>2022</span><br><span>Magyarország</span></p></div></div>
 <div><span>E-mail cím: </span><div>kab.tahitotfalu@pest.gov.hu</div></div>
 <div><span>Telefonszám: </span><div>1818 (0-24 órában elérhető)</div></div>
 <div><span>Egyéb információ: </span><div><div><p>Hétfő: 8:00-18:00</p> <p>Kedd: 8:00-16:00</p> <p>Szerda: 11:00-19:00</p></div></div></div>
</div></div>
<h5><button data-target="#v-collapse-1"> Foglalkoztatási Osztály </button></h5>
<div id="v-collapse-1"><div>
 <div><span>Cím: </span><div><p><span>Szentendre</span><br><span>Dunakanyar körút 1.</span><br><span>2000</span><br><span>Magyarország</span></p></div></div>
 <div><span>Telefonszám: </span><div>06 26 500-031(26) 500-032</div></div>
 <div><span>Egyéb információ: </span><div>Hétfő: 08:00 – 16:00 Szerda: 08:00 - 12:00; 13:00 - 16:00 Csütörtök: nincs ügyfélfogadás csak elektronikus ügyintézés. Péntek 08:00 – 12:00</div></div>
</div></div></body></html>"""

KH_OLDAL = """<html><body><section>
<div id="block-views-block-rendkivuli-kozlemeny-block-1"><div><p><strong>Szünetel az akadálymentes ügyfélfogadás</strong></p><p>Technikai okok miatt.</p></div></div>
<div id="block-views-block-kormanyablak-aloldal-informaciok-block-9"><div id="collapsiblock-wrapper-x"><h2>Ügyfélszolgálat alapadatok</h2></div>
<div><div><div><div><div>
 <div><span>E-mail: </span><div>foldhivatal.szentendre@pest.gov.hu</div></div>
 <div><span>Telefon: </span><div>06 26 312-413</div></div>
 <div><span>Cím: </span><div>2000 Szentendre, Dunakanyar körút 1. </div></div>
</div></div></div></div></div></div>
<div id="block-views-block-kormanyablak-aloldal-informaciok-block-2"><div id="collapsiblock-wrapper-y"><h2>Nyitvatartás</h2></div>
<div><div><div><div><div><div><div><div>
 <div> <span>hétfő: </span> <span>8:00-12:30</span> <span>Sorszámosztás: 11:30-ig</span> <span><br></span> </div>
 <div> <span>kedd: </span> <span>Zárva</span> <span><br></span> </div>
 <div> <span>szerda: </span> <span>8:00-12:30</span> <span>Sorszámosztás: 11:30-ig</span> </div>
</div></div></div><div><p>Sorszámot legkésőbb a nyitvatartási idő vége előtt 15 perccel lehet húzni. </p></div></div></div></div></div></div>
</div></section></body></html>"""

SZ_OLDAL = """<html><body>
<div class="wysiwyg-content"><h3>A Szentendrei Közös Önkormányzati Hivatal ügyfélfogadási rendje</h3>
<p>Telefon:</p><p>+36 26 300 407</p><p>Cím:</p><p>2000 Szentendre, Városház tér 3</p><p>E-mail:</p><p>ugyfelszolgalat@szentendre.hu</p><p>&nbsp;</p>
<p>Ügyfélfogadás ideje:</p><p>&nbsp;</p>
<div><table><tbody><tr><td>Hétfő</td><td>13:00 - 17:00</td></tr><tr><td>Kedd</td><td>nincs ügyfélfogadás</td></tr>
<tr><td>Szerda</td><td>9:00 - 12:00, 13:00 - 16:00</td></tr></tbody></table></div></div>
<div class="wysiwyg-content"><h2>Városi Ügyfélszolgálat</h2><p>Telefon:</p><p>+36 26 300 407</p><p>Cím:</p><p>„Fehér Ház”</p><p>2000 Szentendre, Duna korzó 25.</p><p></p>
<div><table><tr><td>Hétfő</td><td>8:00 - 20:00</td></tr><tr><td>Kedd</td><td>–</td></tr></table></div></div>
</body></html>"""

SZ_UGYELET = """<html><body><div class="wysiwyg-content">
<h2>Orvosi segítségre van szükség rendelési időn kívül?</h2><p><strong>Telefonszám:</strong></p><p><a href="tel:1830">1830</a></p>
<h3>Mikor és hol érhető el személyesen is az ügyelet Szentendrén?</h3><p>Hétköznap délután …</p>
<div><table border="1"><tbody><tr><td>Hétköznapokon</td><td>16:00 –&nbsp;&nbsp;22:00</td></tr>
<tr><td>Hétvégén és ünnepnapokon</td><td>8:00 – 14:00</td></tr></tbody></table></div>
<p><span><strong>Cím:</strong></span></p><p><a href="x">2000 Szentendre, Bükkös part 27.</a></p>
<div class="wysiwyg__line-left bg-purple-50 ">Fontos: gyermekeket is fogadnak, de az ügyeletet ellátó nem gyermekorvos.</div>
<p>&nbsp;</p><p><strong><a href="tel:1830" class="wysiwyg__button ">Felhívom az Ügyeletet</a></strong></p>
<h2>Gyermekorvosi ügyelet</h2><p>Ha …</p><p><span><strong>Cím:</strong></span></p><p>2600 Vác, Argenti Döme tér 1-3.</p>
<p><strong>Telefonszám:</strong></p><p><a href="tel:1830">1830</a></p>
<div><table><tr><td>Hétköznapokon</td><td>16:00 – 22:00</td></tr><tr><td>Hétvégén és ünnepnapokon</td><td>8:00 – 22:00</td></tr></table></div>
<h2>Életveszély? Hívd a 112-t.</h2></div></body></html>"""

SZ_PATIKAK = """<html><body>
<div class="wysiwyg-content"><h2>Ulcisia Gyógyszertár</h2><p><strong>Cím</strong></p><p><a href="m">Dobogókői út 7. (InterSpar)</a></p><p>&nbsp;</p>
<p><strong>Telefon</strong></p><p><a href="tel:+36302141091">+36 30 214 1091</a></p><p>&nbsp;</p><p><strong>Facebook</strong></p><p><a href="f">facebook.com/x</a></p><p>&nbsp;</p>
<p><strong>Nyitvatartás<br></strong></p><div><table><tbody><tr><td><span>Hétfő</span></td><td><span>8:00-20:00</span></td></tr>
<tr><td>Vasárnap</td><td>10:00-18:00</td></tr></tbody></table></div></div>
<div class="wysiwyg-content"><h2>Legközelebbi 0-24 óráig nyitva tartó gyógyszertár</h2><h3>Huszár Gyógyszertár (Pomáz)</h3><p>Cím</p><p>2013 Pomáz, Huszár utca 25.</p><p></p><p>Telefon</p><p>+36 26 999 425</p><hr></div>
</body></html>"""

SZ_HIREK = """<html><body>
<article><a href="/hirek/varoshaza/december-21-tol" aria-label="December 21-től év végéig szünetel a személyes ügyfélfogadás az önkormányzati hivatalban"></a><time datetime="2026-12-09">2026. 12. 09.</time></article>
<article><a href="/hirek/varoshaza/regi" aria-label="Szünetel az ügyfélfogadás"></a><time datetime="2026-09-01">x</time></article>
<article><a href="/hirek/varoshaza/hev" aria-label="2028 nyarán kezdődhet a HÉV felújítása"></a><time datetime="2026-12-10">x</time></article>
</body></html>"""

SZEI = """<html><body><div class="szei-kapcsolat-adatsor"><strong>Cím:</strong> <span><strong><a href="m">2000 Szentendre, Kanonok utca 1.</a></strong></span></div>
<div class="szei-kapcsolat-adatsor"><strong>Nyitvatartás:</strong> <span><strong>Hétköznapokon 7:00 – 19:00 óra között</strong></span></div>
<div class="szei-kapcsolat-adatsor"><strong>Központ:</strong> <span><a href="tel:+3626501444"><strong>+36 26 501 444</strong></a></span></div></body></html>"""


def test_savok():
    assert u.savok("08:00 - 12:00; 13:00 - 16:00") == "8:00–12:00, 13:00–16:00"
    assert u.savok("Zárva") is None and u.savok("–") is None


def test_kh_jarasi():
    a = u.kh_jarasi(KH_JARASI, "Tahitótfalu")
    assert a["cim"] == "2022 Tahitótfalu, Szabadság tér 3."
    assert a["nyitva"] == {"hetfo": "8:00–18:00", "kedd": "8:00–16:00", "szerda": "11:00–19:00"}
    assert a["email"] == "kab.tahitotfalu@pest.gov.hu"
    f = u.kh_jarasi(KH_JARASI, "Foglalkoztatási Osztály")
    assert f["nyitva"] == {"hetfo": "8:00–16:00", "szerda": "8:00–12:00, 13:00–16:00", "pentek": "8:00–12:00"}
    assert any("csak elektronikus" in m for m in f["megjegyzes_forras"])
    with pytest.raises(u.SzerkezetHiba):
        u.kh_jarasi(KH_JARASI, "Nemlétező Osztály")


def test_kh_oldal_es_kozlemeny():
    a = u.kh_oldal(KH_OLDAL)
    assert a["cim"] == "2000 Szentendre, Dunakanyar körút 1."
    assert a["telefon"] == ["06 26 312-413"] and a["email"] == "foldhivatal.szentendre@pest.gov.hu"
    assert a["nyitva"] == {"hetfo": "8:00–12:30", "szerda": "8:00–12:30"}
    assert "Sorszámosztás: 11:30-ig" in a["megjegyzes_forras"]
    assert a["megjegyzes_forras"].count("Sorszámosztás: 11:30-ig") == 1
    assert "Szünetel az akadálymentes ügyfélfogadás" in u.kh_kozlemeny(KH_OLDAL)
    with pytest.raises(u.SzerkezetHiba):
        u.kh_oldal("<html><h2>Valami más</h2></html>")


def test_szentendre_oldal():
    v = u.szentendre_oldal(SZ_OLDAL, "Közös Önkormányzati Hivatal")
    assert v["cim"] == "2000 Szentendre, Városház tér 3" and v["telefon"] == ["+36 26 300 407"]
    assert v["nyitva"] == {"hetfo": "13:00–17:00", "szerda": "9:00–12:00, 13:00–16:00"}
    assert "Kedd: nincs ügyfélfogadás" in v["megjegyzes_forras"]
    f = u.szentendre_oldal(SZ_OLDAL, "^Városi Ügyfélszolgálat$")
    assert f["cim"] == "„Fehér Ház”, 2000 Szentendre, Duna korzó 25." and f["nyitva"] == {"hetfo": "8:00–20:00"}


def test_ugyelet():
    a = u.szentendre_oldal(SZ_UGYELET, "személyesen")
    assert a["cim"] == "2000 Szentendre, Bükkös part 27."
    assert a["nyitva"]["hetfo"] == "16:00–22:00" and a["nyitva"]["vasarnap"] == "8:00–14:00" and a["nyitva"]["unnepnap"] == "8:00–14:00"
    assert any("nem gyermekorvos" in m for m in a["megjegyzes_forras"])
    g = u.szentendre_oldal(SZ_UGYELET, "^Gyermekorvosi ügyelet$")
    assert g["cim"].startswith("2600 Vác") and g["telefon"] == ["1830"] and g["nyitva"]["szombat"] == "8:00–22:00"


def test_patikak():
    p = u.szentendre_lista(SZ_PATIKAK, "2000 Szentendre")
    assert [h["nev"] for h in p] == ["Ulcisia Gyógyszertár", "Huszár Gyógyszertár (Pomáz)"]
    assert p[0]["cim"] == "2000 Szentendre, Dobogókői út 7. (InterSpar)" and p[0]["nyitva"]["vasarnap"] == "10:00–18:00"
    assert p[1]["cim"] == "2013 Pomáz, Huszár utca 25." and p[1]["nyitva"]["vasarnap"] == "0:00–24:00"


def test_hirek():
    h = u.szentendre_hirek(SZ_HIREK, "ügyfélfogadás|igazgatási szünet", datetime.date(2026, 12, 12), 30)
    assert len(h) == 1 and h[0]["forras"] == "https://szentendre.hu/hirek/varoshaza/december-21-tol"


def test_szei():
    a = u.szei_kapcsolat(SZEI)
    assert a["cim"] == "2000 Szentendre, Kanonok utca 1." and a["telefon"] == ["+36 26 501 444 (központ)"]
    assert a["nyitva"] == {n: "7:00–19:00" for n in u.NAPOK[:5]}


def test_run_hiba_eseten_megtartja_az_elozot(tmp_path, monkeypatch):
    beall = {"kozlemenyek": [], "csoportok": [{"azonosito": "x", "cim": "X", "bevezeto": "",
             "helyek": [{"nev": "Földhivatal", "tipus": "kh_oldal", "url": "https://a/1"},
                        {"nev": "Tahi", "tipus": "kh_jarasi", "url": "https://a/2", "egyseg": "Tahitótfalu"}]}]}
    (tmp_path / "b.json").write_text(json.dumps(beall), encoding="utf-8")
    monkeypatch.setattr(u, "BEALLITAS", tmp_path / "b.json")
    monkeypatch.setattr(u, "KIMENET", tmp_path / "ki.json")
    monkeypatch.setattr(u, "VALTOZAS", tmp_path / "v.json")
    monkeypatch.setattr(u, "ellenorzes_rogzit", lambda *a, **k: None)

    class V:
        def __init__(self, t): self.text = t
    oldalak = {"https://a/1": KH_OLDAL, "https://a/2": KH_JARASI}
    e = u.run(datetime.date(2026, 12, 12), letolto=lambda url, timeout: V(oldalak[url]))
    assert e["frissult"] == 2 and not e["gondok"]

    oldalak["https://a/1"] = "<html>átszervezett oldal</html>"
    oldalak["https://a/2"] = KH_JARASI.replace("Szerda: 11:00-19:00", "Szerda: 12:00-19:00")
    e = u.run(datetime.date(2026, 12, 13), letolto=lambda url, timeout: V(oldalak[url]))
    assert e["hibas"] == 1 and "ugyintezes:Földhivatal" in e["gondok"]
    assert any("Tahi" in s and "nyitva" in s for s in e["esemenyek"])
    ki = json.loads((tmp_path / "ki.json").read_text(encoding="utf-8"))
    fh = ki["csoportok"][0]["helyek"][0]
    assert fh["nev"] == "Földhivatal" and fh["utoljara_frissult"] == "2026-12-12" and fh["nyitva"]["hetfo"] == "8:00–12:30"


def test_valaszt_a_frissebbet():
    fo = ({"url": "https://a"}, {"cim": "X utca 1.", "nyitva": {"kedd": "8:00–16:00"}})
    masik = ({"url": "https://b"}, {"cim": "X utca 1.", "nyitva": {"kedd": "11:00–19:00"}})
    assert u.valaszt([fo, masik], {})[0]["url"] == "https://a"                       # nincs ismert változás: elsődleges
    assert u.valaszt([fo, masik], {"https://b": {"valtozott": "2026-12-13"}})[0]["url"] == "https://b"
    assert u.valaszt([fo, masik], {"https://a": {"valtozott": "2026-12-14"},
                                   "https://b": {"valtozott": "2026-12-13"}})[0]["url"] == "https://a"
    assert u._cim_kulcs("2000 Szentendre, Kanonok u. 1.") == u._cim_kulcs("Kanonok utca 1")


def test_run_eltereskor_a_legutobb_valtozott_forras_nyer(tmp_path, monkeypatch):
    beall = {"kozlemenyek": [], "csoportok": [{"azonosito": "x", "cim": "X", "helyek": [
        {"nev": "Tahi", "tipus": "kh_jarasi", "url": "https://a/1", "egyseg": "Tahitótfalu",
         "tovabbi_forrasok": [{"tipus": "kh_jarasi", "url": "https://a/2", "egyseg": "Tahitótfalu"}]}]}]}
    (tmp_path / "b.json").write_text(json.dumps(beall), encoding="utf-8")
    monkeypatch.setattr(u, "BEALLITAS", tmp_path / "b.json")
    monkeypatch.setattr(u, "KIMENET", tmp_path / "ki.json")
    monkeypatch.setattr(u, "VALTOZAS", tmp_path / "v.json")
    monkeypatch.setattr(u, "ellenorzes_rogzit", lambda *a, **k: None)

    class V:
        def __init__(self, t): self.text = t
    regi = KH_JARASI.replace("Kedd: 8:00-16:00", "Kedd: 11:00-19:00")
    oldalak = {"https://a/1": KH_JARASI, "https://a/2": regi}
    ki = lambda: json.loads((tmp_path / "ki.json").read_text(encoding="utf-8"))["csoportok"][0]["helyek"][0]  # noqa: E731
    e = u.run(datetime.date(2026, 12, 12), letolto=lambda url, timeout: V(oldalak[url]))
    assert ki()["forras"] == "https://a/1" and "ugyintezes:elteres:Tahi" in e["gondok"]   # első futás: elsődleges
    assert "megerosites" not in ki()
    oldalak["https://a/2"] = KH_JARASI.replace("Kedd: 8:00-16:00", "Kedd: 9:00-17:00")     # a másik forrás frissült
    u.run(datetime.date(2026, 12, 13), letolto=lambda url, timeout: V(oldalak[url]))
    assert ki()["forras"] == "https://a/2" and ki()["nyitva"]["kedd"] == "9:00–17:00"
    oldalak["https://a/1"] = KH_JARASI.replace("Kedd: 8:00-16:00", "Kedd: 9:00-17:00")     # utolér: egyeznek
    e = u.run(datetime.date(2026, 12, 14), letolto=lambda url, timeout: V(oldalak[url]))
    assert not any(k.startswith("ugyintezes:elteres") for k in e["gondok"])


def test_kh_oldal_szunet_es_eloegyzes():
    html = KH_OLDAL.replace('<span>8:00-12:30</span> <span>Sorszámosztás: 11:30-ig</span> <span><br></span> </div>\n <div> <span>kedd: ',
        '<span>8:00-16:00</span> <span>Az ügyfélfogadás 12:00- 13:00 között szünetel.</span> <span><br></span> </div>\n <div> <span>kedd: ')
    html = html.replace('<span>szerda: </span> <span>8:00-12:30</span> <span>Sorszámosztás: 11:30-ig</span>',
                        '<span>szerda: </span> <span>8:30-12:15</span> <span>Előjegyzés, időpont kérése: 08:00-08:30 </span>')
    html = html.replace("<div>06 26 312-413</div>", "06 26 501 468<br>06 26 501 467")
    a = u.kh_oldal(html)
    assert a["nyitva"] == {"hetfo": "8:00–12:00, 13:00–16:00", "szerda": "8:30–12:15"}
    assert "Előjegyzés, időpont kérése: 08:00-08:30" in a["megjegyzes_forras"]
    assert a["telefon"] == ["06 26 501 468", "06 26 501 467"]


def test_cimsor_elotti_tartalom_is_szakasz():
    html = ('<div class="wysiwyg-content"><p>Telefon:</p><p>+36 1 776 7777</p><p>Cím:</p><p>2000 Szentendre, Duna korzó 25.</p>'
            '<p>&nbsp;</p><div><table><tr><td>Hétfő</td><td>08:00 - 20:00</td></tr><tr><td>Szerda</td><td>11:00 - 16:00</td></tr>'
            '</table></div><h2>Más téma</h2><p>x</p></div>')
    a = u.szentendre_oldal(html, r"^\(az oldal eleje\)$")
    assert a["cim"] == "2000 Szentendre, Duna korzó 25." and a["nyitva"] == {"hetfo": "8:00–20:00", "szerda": "11:00–16:00"}


def test_olvashatatlan_forrasnal_az_elteres_jelzese_megmarad(tmp_path, monkeypatch):
    """Ha az összevetett második forrás nem olvasható, a korábbi eltérés nem „áll helyre”."""
    from pipeline import riasztas
    beall = {"kozlemenyek": [], "csoportok": [{"azonosito": "x", "cim": "X", "helyek": [
        {"nev": "Tahi", "tipus": "kh_jarasi", "url": "https://a/1", "egyseg": "Tahitótfalu",
         "tovabbi_forrasok": [{"tipus": "kh_jarasi", "url": "https://a/2", "egyseg": "Tahitótfalu"}]}]}]}
    (tmp_path / "b.json").write_text(json.dumps(beall), encoding="utf-8")
    monkeypatch.setattr(u, "BEALLITAS", tmp_path / "b.json")
    monkeypatch.setattr(u, "KIMENET", tmp_path / "ki.json")
    monkeypatch.setattr(u, "VALTOZAS", tmp_path / "v.json")
    monkeypatch.setattr(u, "ellenorzes_rogzit", lambda *a, **k: None)
    monkeypatch.setattr(riasztas, "ALLAPOT", tmp_path / "riasztasok.json")

    class V:
        def __init__(self, t): self.text = t
    oldalak = {"https://a/1": KH_JARASI, "https://a/2": KH_JARASI.replace("Kedd: 8:00-16:00", "Kedd: 11:00-19:00")}

    def letolto(url, timeout):
        if oldalak[url] is None:
            raise ConnectionError("Connection refused")
        return V(oldalak[url])
    e = u.run(datetime.date(2026, 12, 12), letolto=letolto)
    riasztas.write_json(riasztas.ALLAPOT, {k: {"leiras": v} for k, v in e["gondok"].items()})
    oldalak["https://a/2"] = None                                            # a második forrás kiesik
    e = u.run(datetime.date(2026, 12, 13), letolto=letolto)
    assert "ugyintezes:elteres:Tahi" in e["gondok"]
    assert "ugyintezes:forras:Tahi:https://a/2" in e["gondok"]
