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
