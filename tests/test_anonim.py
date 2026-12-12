# SPDX-License-Identifier: EUPL-1.2
"""A magánszemélyek nevének eltakarása a címekben (pipeline/anonim.py)."""
from pipeline.anonim import cim_anonimizalasa, nevek_cserelese, tetel_anonimizalasa


def test_maganugy_cimeben_cserel():
    cim, v = cim_anonimizalasa("212/2016. Kt. határozat – Előterjesztés bérlői tartozásból eredő részletfizetési "
                               "kérelemről – Kovács János és Kovács Jánosné")
    assert v and cim.endswith("– magánszemély és magánszemély") and "Kovács" not in cim
    assert cim_anonimizalasa("Méltányossági kérelem – dr. Nagy Éva Mária")[0] == "Méltányossági kérelem – magánszemély"


def test_kozfeladat_es_helynev_marad():
    # nem magánügy: a közfeladatot ellátó neve közölhető
    assert cim_anonimizalasa("Az AQUAPALACE Kft. új ügyvezetőjének megválasztása – Kovács János")[1] is False
    # magánügy, de közterület és intézmény neve nem név
    cim, v = cim_anonimizalasa("Bérlő kérelme a Kossuth Lajos utca 5. szám alatti lakásra")
    assert not v and "Kossuth Lajos utca" in cim
    assert not cim_anonimizalasa("A Móricz Zsigmond Gimnázium kérelme")[1]
    assert not cim_anonimizalasa("Kérelem a Dunakanyar Kft. részéről")[1]  # nincs utónév


def test_tetel_jelzi():
    t = tetel_anonimizalasa({"cim": "Lakásbérleti kérelem – Szabó Péterné", "id": "x"})
    assert t["cim"] == "Lakásbérleti kérelem – magánszemély" and t["nev_eltakarva"] is True
    assert "nev_eltakarva" not in tetel_anonimizalasa({"cim": "Rendelet a parkolásról"})
    assert nevek_cserelese("Tóth Anna és Molnár Dániel Ders")[1] == 1  # „Ders” nem ismert utónév: óvatosan kihagyja


def test_tapasztalatok_az_eles_probabol():
    # utca rövidítve, jelzőként, házszámmal: nem személy
    for cim in ("Bérleti szerződés meghosszabbításával kapcsolatos fellebbezés – Dózsa György u. 18. szám alatti lakás",
                "Telekhatár-rendezés a Kovács László utcai magántulajdonosokkal, kérelem",
                "Lakás hasznosítása: Rákóczi Ferenc 6/a műemlék ingatlan, kérelem",
                "Tulajdonosi hozzájárulás kérelem: Vajda Lajos – Anna Margit Múzeum homlokzata"):
        assert not cim_anonimizalasa(cim)[1], cim
    # nevek, amelyeket az első változat nem vett észre
    assert cim_anonimizalasa("Előterjesztés Mendzsák László és Kiss Éva egyezségi ajánlata bérleti díj tárgyában")[0] == \
        "Előterjesztés magánszemély és magánszemély egyezségi ajánlata bérleti díj tárgyában"
    assert cim_anonimizalasa("Kaliczáné Juhász Orsolya méltányossági kérelme")[0] == "magánszemély méltányossági kérelme"
    assert cim_anonimizalasa("Kiss Péter és Horváthné Deli Mária részletfizetési kérelméről")[0] == \
        "magánszemély és magánszemély részletfizetési kérelméről"


def test_cegnev_marad_kezes_eset_dontesre_var():
    assert not cim_anonimizalasa("Dr. Kiss Péter és Társa Bt. bérlői tartozásából eredő részletfizetési kérelem")[1]
    assert not cim_anonimizalasa("Kovács János Kft. közterület-használati kérelme")[1]
    assert cim_anonimizalasa("Kovács János e.v. közterület-használati kérelme")[1]  # egyéni vállalkozó: magánszemély
    cim = "Kovács János által kötött jogügyletek jóváhagyásáról és a Városi Kht. alapító okiratáról, az Alapítvány kérelméről"
    t = tetel_anonimizalasa({"id": "hatarozat-2008-227", "cim": cim})
    assert t["nev_eltakarva"] and t["nev_dontesre_var"] and "Kovács" not in t["cim"]  # a döntésig eltakarva
    d = {"hatarozat-2008-227": {"dontes": "marad", "indok": "ügyvezető, hivatali minőségében"}}
    t = tetel_anonimizalasa({"id": "hatarozat-2008-227", "cim": cim}, d)
    assert t["cim"] == cim and "nev_eltakarva" not in t  # döntés: a név közölhető


def test_ane_alak_es_polgarmesteri_dontes():
    assert cim_anonimizalasa("Kiss Anna és Palczel Gyuláné méltányossági kérelméről")[0] == \
        "magánszemély és magánszemély méltányossági kérelméről"
    t = tetel_anonimizalasa({"id": "h", "cim": "75/2020. polgármesteri döntés (veszélyhelyzet) – Kiss Anna részletfizetési kérelméről"})
    assert t["nev_eltakarva"] and "nev_dontesre_var" not in t


def test_dontes_eltakar_es_marad():
    from pipeline.anonim import tetel_anonimizalasa
    cim = ("28/2010. Kt. határozat – Előterjesztés a Somogyi és Fiai Kft. és Laczkó Erzsébet Ibolya "
           "közterület-használati ügyeikben benyújtott fellebbezéseik elbírálásáról")
    # döntés nélkül: eltakarva, döntésre vár
    t = tetel_anonimizalasa({"id": "h", "cim": cim}, {})
    assert "Laczkó" not in t["cim"] and t.get("nev_dontesre_var")
    # „eltakar”: eltakarva, a cégnév marad, már nem vár döntésre
    t = tetel_anonimizalasa({"id": "h", "cim": cim}, {"h": {"dontes": "eltakar"}})
    assert "Laczkó" not in t["cim"] and "Somogyi és Fiai Kft." in t["cim"]
    assert t["nev_eltakarva"] and not t.get("nev_dontesre_var")
    # „marad”: a cím változatlan
    t = tetel_anonimizalasa({"id": "h", "cim": cim}, {"h": {"dontes": "marad"}})
    assert t["cim"] == cim and "nev_eltakarva" not in t
