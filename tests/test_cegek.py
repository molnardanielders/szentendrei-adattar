# SPDX-License-Identifier: EUPL-1.2
"""A városi cégek dokumentumgyűjtőjének tesztjei, hálózat nélkül (kitalált WordPress-oldalakkal)."""
from pipeline.cegek import dokumentumok as cd
from pipeline.cegek import wordpress

CEG = {
    "azonosito": "vsz", "nev": "Városi Szolgáltató Nonprofit Zrt.", "rovid": "VSZ", "honlap": "https://www.vszzrt.hu",
    "kategoriak": {
        "1168": {"pont": "", "cimke": "közérdekű", "nev": "Közérdekű adatok"},
        "173": {"pont": "III.4", "cimke": "szerződések", "nev": "5 millió Ft feletti szerződések"},
        "2633": {"pont": "II.", "cimke": "működés", "nev": "Válogatás", "kihagy": True},
    },
    "kihagyott_fajlnevek": ["Panaszbejelento"],
}


def oldal(id_, parent, cim, tartalom, link="https://www.vszzrt.hu/kozerdeku-adatok/x/"):
    return {"id": id_, "parent": parent, "link": link, "title": {"rendered": cim}, "modified": "2026-10-06T10:00:00",
            "content": {"rendered": tartalom}}


def test_fajl_linkek_csak_sajat_feltoltesek_es_egysegesitve():
    h = ('<a href="http://vszzrt.hu/wp-content/uploads/2020/01/VSZ_beszamolo_2009.pdf">VSZ beszámoló 2009</a>'
         '<a href="https://www.vszzrt.hu/wp-content/uploads/2020/01/VSZ_beszamolo_2009.pdf">ugyanaz</a>'
         '<a href="https://www.vszzrt.hu/hirek/">belső oldal</a>'
         '<a href="https://masik.hu/wp-content/uploads/a.pdf">idegen</a>'
         '<a href="mailto:x@szentendre.hu">levél</a>')
    assert wordpress.fajl_linkek(h, "https://www.vszzrt.hu") == [
        ("https://www.vszzrt.hu/wp-content/uploads/2020/01/VSZ_beszamolo_2009.pdf", "VSZ beszámoló 2009")]


def test_lista_kategoria_oroklodik_kihagy_es_cim():
    oldalak = [
        oldal(1168, 0, "Közérdekű adatok", ""),
        oldal(163, 1168, "Gazdálkodási adatok", '<a href="/wp-content/uploads/2026/06/Uzleti-terv_2026.pdf">Üzleti terv 2026</a>'),
        oldal(173, 163, "5 millió Ft feletti szerződések",
              '<a href="/wp-content/uploads/2020/12/2016_VSZ_5_millio_feletti_szerzodesek.jpg">2016</a>'
              '<a href="/wp-content/uploads/2024/10/33_Panaszbejelento.pdf">űrlap</a>'),
        oldal(2633, 151, "Válogatás", '<a href="/wp-content/uploads/a.pdf">kép</a>'),
        oldal(9000, 0, "Karrier", '<a href="/wp-content/uploads/allas.pdf">állás</a>', link="https://www.vszzrt.hu/karrier/"),
    ]
    oldalak.append(oldal(151, 1168, "Tevékenység", ""))
    dokok, besorolatlan = cd.lista(CEG, oldalak)
    cimek = {d["cim"]: d for d in dokok}
    assert set(cimek) == {"VSZ: Üzleti terv 2026 (Gazdálkodási adatok)", "VSZ: 5 millió Ft feletti szerződések – 2016"}
    szerz = cimek["VSZ: 5 millió Ft feletti szerződések – 2016"]
    assert szerz["pont"] == "III.4" and szerz["ev"] == "2016" and szerz["temak"] == ["VSZ", "szerződések"]
    assert cimek["VSZ: Üzleti terv 2026 (Gazdálkodási adatok)"]["pont"] == ""  # a 163-as a 1168-tól örököl
    assert besorolatlan == []  # a karrier-oldal nem közérdekű, nem jelzünk rá
    assert szerz["id"] == cd.dok_id("vsz", szerz["url"]) and szerz["id"].startswith("vsz-")


def test_besorolatlan_kozerdeku_oldal_jelzest_ad():
    oldalak = [oldal(5000, 0, "Új közzététel", '<a href="/wp-content/uploads/uj.pdf">új</a>')]
    assert cd.lista(CEG, oldalak) == ([], ["Új közzététel"])


def test_ev_kitalalas():
    assert cd.ev_kitalal("VSZ beszámoló 2014 kiegészítő melléklet", "x.pdf") == "2014"
    assert cd.ev_kitalal("Hőközpont szolgáltató", "https://h/wp-content/uploads/2026/06/Hokozpont-2025-2026.pdf") == "2026"
    assert cd.ev_kitalal("Számlázási információk", "https://h/wp-content/uploads/2024/10/Szamlazasi.pdf") == ""


def test_letoltes_korlat_es_allapot(tmp_path, monkeypatch):
    from pipeline import archiv

    class Valasz:
        content = b"%PDF-1.4 nem valodi pdf"

    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(cd, "ADATOK", tmp_path / "adatok")
    monkeypatch.setattr(cd, "http_get", lambda url, timeout=0: Valasz())
    monkeypatch.setattr(cd, "kinyer", lambda b: "kinyert szöveg")
    monkeypatch.setattr(cd.wordpress, "SZUNET", 0)
    dokok = [{"id": f"vsz-{i}", "url": f"https://www.vszzrt.hu/wp-content/uploads/{i}.pdf", "forras": "vszzrt.hu"}
             for i in range(3)]
    allapot = {}
    e = cd.letolt(dokok, allapot, korlat=2)
    assert e["letoltve"] == 2 and e["hatravan"] == 1 and len(allapot) == 2
    assert (tmp_path / "adatok" / "szoveg" / "vsz-0.txt").read_text(encoding="utf-8").strip() == "kinyert szöveg"
    e = cd.letolt(dokok, allapot, korlat=2)  # a már letöltötteket nem kéri újra
    assert e["letoltve"] == 1 and e["hatravan"] == 0
