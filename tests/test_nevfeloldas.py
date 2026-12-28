# SPDX-License-Identifier: EUPL-1.2
"""A közterületnév-feloldó szabályainak tesztjei (valódi szentendrei esetekkel a hulladéknaptárból)."""
from pipeline import hulladek_terkep as ht
from pipeline.nevfeloldas import Nevtar, damerau, tisztit

NEVEK = {
    "Barackos köz": (47.676, 19.06), "Barackos út": (47.677, 19.061), "Barackvirág köz": (47.65, 19.04),
    "Bokréta utca": None, "Margaréta utca": None, "Pipacs utca": None, "Üstökös utca": None,
    "Hunyadi utca": None, "Stromfeld Aurél utca": None, "Ilosvai Varga István utca": None, "Radnóti sétány": None,
    "Radnóti Miklós utca": None, "Lévai utca": None, "Jókai Mór utca": None, "Dunakanyar körút": None,
    "Felső köz": None, "Fürj köz": None, "Réti sétány": None, "Réti utca": None, "Apáti Abkarovics Béla utca": None,
    "Csipke köz": None, "Szőlő köz": None, "Szőlő utca": None, "Batthyány utca": None,
}


def nt(dontesek=None):
    return Nevtar(NEVEK, dontesek)


def test_segedfuggvenyek():
    assert damerau("piapcs", "pipacs") == 1 and damerau("barackis", "barackos") == 1 and damerau("abc", "xyz") == 3
    assert tisztit("Dunakanyar krt. (Római Sánc - Ady Endre között)") == "Dunakanyar körút"
    assert tisztit("Szilvafa so r") == "Szilvafa sor"


def test_biztos_javitasok():
    n = nt()
    for eredeti, helyes, mod in [("Barackis köz", "Barackos köz", "elires"), ("Bokréte utca", "Bokréta utca", "elires"),
                                 ("Margeréta utca", "Margaréta utca", "elires"), ("Piapcs utca", "Pipacs utca", "elires"),
                                 ("Östökös utca", "Üstökös utca", "elires"), ("Batthyányi utca", "Batthyány utca", "elires"),
                                 ("Hunyadi János utca", "Hunyadi utca", "alak"), ("Stromfeld utca", "Stromfeld Aurél utca", "alak"),
                                 ("Ilosvai Varga I. utca", "Ilosvai Varga István utca", "alak"),
                                 ("Radnóti Miklós sétány", "Radnóti sétány", "alak"), ("LÉvai utca", "Lévai utca", "pontos"),
                                 ("Jókai mór utca", "Jókai Mór utca", "pontos"), ("Dunakanyar krt.", "Dunakanyar körút", "pontos")]:
        f = n.felold(eredeti)
        assert (f.nev, f.mod, f.biztos) == (helyes, mod, True), (eredeti, f)


def test_nem_biztos_vagy_ismeretlen():
    n = nt()
    f = n.felold("Felhő köz")                     # rövid név: Felhő köz is lehet valódi
    assert f.nev == "Felső köz" and not f.biztos
    assert not n.felold("Fürk köz").biztos
    f = n.felold("Apáti Abrakovics utca")         # rövid alak + elütés: csak javaslat
    assert f.nev == "Apáti Abkarovics Béla utca" and not f.biztos
    f = n.felold("Réti u./sétány")                 # mindkét írásmód létezik: nem dönthető, a kettő a jelölt
    assert not f.biztos and set(f.jeloltek) == {"Réti sétány", "Réti utca"}
    f = n.felold("Cinke köz")                     # rövid név, 2 betű (Csipke köz?): csak javaslat
    assert f.mod == "elires" and f.nev == "Csipke köz" and not f.biztos
    assert n.felold("Vak Bottyán köz").mod == "ismeretlen"
    assert n.felold("Szőlő köz").nev == "Szőlő köz"     # a jelleg számít: a Szőlő utca másik közterület


def test_kezi_dontes_es_tavolsag():
    n = nt({"Felhő köz": {"valodi": True, "indok": "új utca"}, "Annavölgy": {"nem_kozterulet": True},
            "Fürk köz": {"helyes": "Fürj köz"}})
    assert n.felold("Felhő köz").mod == "valodi" and n.felold("Felhő köz").nev == "Felhő köz"
    assert n.felold("Annavölgy").mod == "nem_kozterulet" and n.felold("Annavölgy").nev is None
    assert n.felold("Fürk köz").nev == "Fürj köz" and n.felold("Fürk köz").biztos
    # a körzet közepétől messze eső jelölt nem biztos
    assert not n.felold("Barackis köz", kozep=(47.60, 19.20)).biztos
    assert n.felold("Barackis köz", kozep=(47.675, 19.06)).biztos


def test_naptar_a_javitott_nevet_a_letezo_utcahoz_koti():
    adat = {"ev": 2027, "korzetek": [{"korzet": "SZ1", "utcak": ["Barackos út", "Barackis köz"]},
                                     {"korzet": "SZ2", "utcak": ["Felhő köz"]}]}
    osm = {ht.nev_kulcs("Barackos köz"), ht.nev_kulcs("Barackos út"), ht.nev_kulcs("Felső köz")}
    n = ht.Naptar(adat, osm, nt())
    korzet, megj = n.korzetei("Barackos köz")
    assert [i for _, _, i in korzet] == [0] and "Barackis köz" in megj
    assert not n.korzetei("Felső köz")[0]          # nem biztos javítás: nem kerül a térképre
    assert {f["eredeti"] for f in n.feloldasok} == {"Barackis köz", "Felhő köz"}


def test_ket_betus_elires():
    n = Nevtar({"Szarvashegyi út": (47.67, 19.05), "Bárány utca": None, "Sármány utca": None, "Páfrány utca": None,
                "Margaréta utca": (47.66, 19.06), "Kökény utca": None})
    # hosszú név, egyetlen jelölt, illik a környezetbe: biztos
    f = n.felold("Szavrashegy út", kozep=(47.671, 19.05))
    assert (f.nev, f.biztos) == ("Szarvashegyi út", True)
    # környezet nélkül vagy messze: csak javaslat
    assert not n.felold("Szavrashegy út").biztos
    assert not n.felold("Szavrashegy út", kozep=(47.60, 19.20)).biztos
    # rövid név két hibával: javaslat, soha nem automatikus
    f = n.felold("Bárnyá utca", kozep=(47.67, 19.05))
    assert f.mod == "elires" and not f.biztos
    # három hiba: nem javaslunk
    assert n.felold("Mrgrtéa utca").mod == "ismeretlen"


def test_jelleg_cim_es_kornyezet_pontjai():
    n = Nevtar({"Dózsa György út": (47.665, 19.068), "Kálvária út": None, "Kálvária tér": None, "Kölcsey utca": (47.67, 19.07),
                "Dr. Cséby Antal utca": None, "Pipacs utca": (47.667, 19.064)})
    kornyezet = [(47.668, 19.066), (47.70, 19.05)]          # a körzet ismert utcái (az egyik közel, a másik messze)
    assert (n.felold("Dózsa György utca", kornyezet).nev, n.felold("Dózsa György utca", kornyezet).biztos) == ("Dózsa György út", True)
    assert not n.felold("Dózsa György utca").biztos       # környezet nélkül csak javaslat
    f = n.felold("Kálvária utca", kornyezet)               # út és tér is van
    assert not f.biztos and set(f.jeloltek) == {"Kálvária út", "Kálvária tér"}
    f = n.felold("Kölcsey Ferenc", kornyezet)              # hiányzó jelleg: csak javaslat
    assert f.nev == "Kölcsey utca" and not f.biztos
    n2 = Nevtar({"Körte utca": (47.668, 19.066)})
    assert not n2.felold("Körte köz", kornyezet).biztos    # a köz lehet külön közterület
    f = n.felold("Cséby Antal utca")
    assert (f.nev, f.biztos) == ("Dr. Cséby Antal utca", True)
    # nagy (összevont) körzet: a középpontja messze lehet, de a jelölt mellett van a körzet egy ismert utcája
    nagy = [(47.667, 19.065), (47.72, 19.04)]
    assert n.felold("Piapcs utca", nagy).biztos
    assert not n.felold("Piapcs utca", [(47.72, 19.04)]).biztos


def test_gepi_megerosites_forrasonkent():
    """A biztos javítás jelölése: a gépi szabály, és mely hiteles listákban szerepel a javított név (egy forrás egy
    megerősítés); emberi döntésnél nincs gépi szabály, csak a források és az emberek száma."""
    from pipeline.nevfeloldas import tetel
    n = Nevtar({"Pipacs utca": None, "Füzes köz": None},
               {"Fürk köz": {"helyes": "Füzes köz", "indok": "elírás", "emberek": 2}},
               {"Pipacs utca": ["NVI címjegyzék", "városi jegyzék", "OpenStreetMap"], "Füzes köz": ["OpenStreetMap"]})
    g = tetel(n.felold("Piapcs utca"), "teszt")["gepi"]
    assert g == {"szabaly": "elütés (1 betű eltérés)", "forrasok": ["NVI címjegyzék", "városi jegyzék", "OpenStreetMap"]}
    t = tetel(n.felold("Fürk köz"), "teszt")
    assert t["gepi"] == {"szabaly": None, "forrasok": ["OpenStreetMap"]} and t["emberi"] == 2
    assert tetel(n.felold("Nincs ilyen tér"), "teszt")["gepi"] == {"szabaly": "nincs hasonló név a listákban (legfeljebb 2 betű eltéréssel)", "forrasok": []}


def test_telepulesresz_ksh_szerint():
    """A KSH helységnévtárának településrésze („Annavölgy”, „Külterület (Kőhegy)”) valódi hely, de nem közterület:
    biztos, ember nem kell hozzá; a létező utca neve (pontos egyezés) előbbre való."""
    n = Nevtar({"Pomázi út": None, "Annavölgyi út": None}, None, None, ["Annavölgy", "Kőhegy", "Pomázi út"])
    a = n.felold("Annavölgy")
    assert (a.mod, a.biztos, a.nev) == ("telepulesresz", True, None) and "KSH" in a.indok
    assert n.felold("Külterület (Kőhegy)").mod == "telepulesresz"
    assert n.felold("Pomázi út").mod == "pontos"
