# SPDX-License-Identifier: EUPL-1.2
"""A dokumentumoldalak közterületnév-jelölése: a szöveg betűi nem változnak, csak jelölés kerül köréjük."""
import json


def test_jeloles_es_megjegyzesek(tmp_path, monkeypatch):
    from api import dokumentum_oldal as d
    from pipeline import nevfeloldas
    lista = tmp_path / "kozteruletek.json"
    lista.write_text(json.dumps({"kozteruletek": [{"nev": n} for n in
                                                 ["Kossuth Lajos utca", "Ady Endre út", "Fő tér", "Martinovics utca"]]},
                                ensure_ascii=False), encoding="utf-8")
    dont = tmp_path / "dontesek.json"
    dont.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(nevfeloldas, "NEVLISTA", lista)
    monkeypatch.setattr(nevfeloldas, "DONTESEK", dont)
    d._nevtar.cache_clear(), d._feloldas.cache_clear()
    kt = tmp_path / "kozterulet"
    kt.mkdir()
    (kt / "kossuth-lajos-utca.html").write_text("<h1>Kossuth Lajos utca</h1>", encoding="utf-8")
    szoveg = "A Kossuth L. utcai járda és a Martinovics úton <b> álló fa. A Fő téren nincs gond. Kossuth L. utca 2."
    ert = d.ertelmezesek(szoveg, kt)
    assert [(x["eredeti"], x["nev"], x["biztos"]) for x in ert] == [
        ("Kossuth L. utcai", "Kossuth Lajos utca", True), ("Martinovics úton", "Martinovics utca", False),
        ("Kossuth L. utca", "Kossuth Lajos utca", True)]
    html, _ = d.szoveg_html(szoveg, ert)
    assert '<span class="dok-ert-nev">Kossuth L. utcai</span><a class="dok-ert-jel" href="#ert-1"' in html
    assert "&lt;b&gt;" in html and "Fő téren nincs" in html          # escape megmarad, a pontos név nem jelölt
    # a szöveg betűi változatlanok: a jelölések nélkül az eredeti (escape-elt) szöveg marad
    import re
    tiszta = re.sub(r'<a class="dok-ert-jel"[^>]*>ⓘ\d+</a>|</?span[^>]*>|</?p>', "", html)
    assert tiszta == szoveg.replace("<", "&lt;").replace(">", "&gt;")
    m = d.megjegyzesek_html(ert)
    assert "Nem részei a hivatalos szövegnek" in m and 'href="/kozterulet/kossuth-lajos-utca"' in m
    assert "ember még nem döntött" in m and m.count("<li") == 3 and 'href="/javitas#t-nev-martinovics-ut"' in m
