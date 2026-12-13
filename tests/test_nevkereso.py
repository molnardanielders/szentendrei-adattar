# SPDX-License-Identifier: EUPL-1.2
"""A dokumentumok közterületnév-kigyűjtésének és a rövidítések feloldásának tesztjei."""
from pipeline.nevfeloldas import Nevtar
from pipeline.nevkereso import kigyujt


def test_kigyujt_ragozva_es_zajszurve():
    szoveg = ("A Bükkös parton és a Kossuth Lajos utcai járdán, valamint Szentendre, Dózsa Gy. úton. "
              "B Széchenyi tér 2. A Hivatal útján kell benyújtani. A Képviselő-testület sorra vette. "
              "a sorszám, a közgyűlés, a partner")
    assert kigyujt(szoveg) == ["Bükkös part", "Kossuth Lajos utca", "Dózsa Gy. út", "Széchenyi tér"]


def test_rovidites_feloldasa():
    n = Nevtar({"József Attila utca": None, "József utca": None, "Kossuth Lajos utca": None, "Toldi köz": None,
                "Rákóczi Ferenc utca": None, "Dózsa György út": None})
    f = n.felold("József A. utca")
    assert (f.nev, f.biztos) == ("József Attila utca", True)          # nem a József utca elütése
    assert n.felold("Dózsa Gy. út").nev == "Dózsa György út"
    assert n.felold("Kossuth L. utca").biztos
    f = n.felold("Toldi F. köz")                                      # csak a rövidítés elhagyásával illik
    assert f.nev == "Toldi köz" and not f.biztos
    assert n.felold("II. Rákóczi Ferenc utca").nev == "Rákóczi Ferenc utca"


def test_zaj_es_sortores():
    szoveg = ("Barcsay\nJenő utca 3. HM Dózsa György út. A felújításra sor kerül. Előterjesztés Fürj utca ügyében. "
              "A Képviselő-testület sor\nkerül. A TDM Nonprofit Kft. sor")
    assert kigyujt(szoveg) == ["Barcsay Jenő utca", "Dózsa György út", "Fürj utca"]


def test_alak_csak_keresztnevben():
    n = Nevtar({"Munkácsy utca": None, "György utca": None, "Tegez utca": None, "Széchenyi István tér": None})
    assert n.felold("Munkácsy Mihály utca").biztos
    assert n.felold("Széchenyi tér").biztos
    assert not n.felold("György Aladár utca").biztos      # a György maga is keresztnév
    assert not n.felold("Tegez-Táltos utca").biztos       # két utca, nem a Tegez utca hosszú alakja
