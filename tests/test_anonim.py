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


SZOVEG_MINTA = """Előterjesztés cserelakás bérbeadásáról
Előadó: Fülöp Zsolt polgármester
A Képviselő-testület úgy dönt, hogy 1. Petrik  Péter részére – cserelakásként – bérbe adja a lakást.
2. Felhatalmazza a polgármestert a szerződés aláírására.
Az előterjesztést Balázsfalvi Balázs, Kun Csaba és Zakar Ágnes képviselők nyújtották be.
K. m. f.
Fülöp Zsolt s. k.        dr. Schramm Gábor s. k.
polgármester             jegyző
Kapják: Kossuth Lajos utca 4. lakói, Móricz Zsigmond Gimnázium
"""


def test_szoveg_anonimizalasa_kozfeladatot_ellatok_maradnak():
    from pipeline.anonim import hivatalos_nevek, szoveg_anonimizalasa
    hiv = hivatalos_nevek([SZOVEG_MINTA])
    assert {"fülöp zsolt", "schramm gábor", "balázsfalvi balázs", "kun csaba", "zakar ágnes"} <= hiv
    assert "petrik péter" not in hiv
    uj, db = szoveg_anonimizalasa(SZOVEG_MINTA, hiv)
    assert db == 1 and "Petrik" not in uj and "1. magánszemély részére" in uj
    for marad in ("Fülöp Zsolt", "dr. Schramm Gábor", "Kun Csaba", "Kossuth Lajos utca", "Móricz Zsigmond Gimnázium"):
        assert marad in uj
    # Máshol szerepkörrel álló név (az archívumból) akkor is marad, ha itt szerep nélkül szerepel.
    uj, db = szoveg_anonimizalasa("A határozatot Pilis Dániel és Petrik Péter kapja.", {"pilis dániel"})
    assert "Pilis Dániel" in uj and "Petrik" not in uj and db == 1


def test_epites_csak_maganugyes_szoveget_takar(tmp_path, monkeypatch):
    from pipeline import epites
    monkeypatch.setattr(epites, "ADATOK", tmp_path)
    (tmp_path / "szoveg").mkdir()
    (tmp_path / "szoveg" / "h1.txt").write_text(SZOVEG_MINTA, encoding="utf-8")
    tetelek = [{"id": "h1", "tipus": "hatarozat", "cim": "Előterjesztés cserelakás bérbeadásáról", "szoveg": SZOVEG_MINTA},
               {"id": "h2", "tipus": "hatarozat", "cim": "Előterjesztés a költségvetésről", "szoveg": "Petrik Péter javasolta."},
               {"id": "r1", "tipus": "rendelet", "cim": "Rendelet a lakások bérletéről", "szoveg": "Petrik Péter javasolta."}]
    assert epites.szovegek_anonimizalasa(tetelek) == 1
    assert "Petrik" not in tetelek[0]["szoveg"] and tetelek[0]["nev_eltakarva"]
    assert "Petrik" not in (tmp_path / "szoveg" / "h1.txt").read_text(encoding="utf-8")
    assert "Petrik" in tetelek[1]["szoveg"] and "Petrik" in tetelek[2]["szoveg"]


def test_szakmai_szerepben_marad_maganugyben_nem():
    from pipeline.anonim import hivatalos_nevek, szoveg_anonimizalasa
    szoveg = ("1. a Képviselő-testület elfogadja Szenei  Ferenc  ingatlan  értékbecslő által készített értékbecslést.\n"
              "2. támogatja, hogy Pistyúr Imre: Dalmátok angyala című köztéri alkotása a téren kerüljön elhelyezésre.\n"
              "3. Németh Csaba Lajos vevő a vételárat megfizeti.")
    uj, db = szoveg_anonimizalasa(szoveg, hivatalos_nevek([szoveg]))
    assert "Szenei  Ferenc" in uj and "Pistyúr Imre" in uj and "Németh" not in uj and db == 1
    # A szakmai szerep nem teszi „hivatalossá” a nevet: máshol, magánügyben ugyanő eltakarva.
    assert "szenei ferenc" not in hivatalos_nevek([szoveg])
    uj, _ = szoveg_anonimizalasa("Szenei Ferenc részére bérbe adja a lakást.", hivatalos_nevek([szoveg]))
    assert "Szenei" not in uj


def test_epites_masodik_futasnal_is_jelez(tmp_path, monkeypatch):
    """Az első futás visszaírja a kitakart szöveget; a második is jelölje a dokumentumot (nev_eltakarva)."""
    from pipeline import epites
    monkeypatch.setattr(epites, "ADATOK", tmp_path)
    (tmp_path / "szoveg").mkdir()
    (tmp_path / "szoveg" / "h1.txt").write_text(SZOVEG_MINTA, encoding="utf-8")
    t = {"id": "h1", "tipus": "hatarozat", "cim": "Előterjesztés cserelakás bérbeadásáról", "szoveg": SZOVEG_MINTA}
    assert epites.szovegek_anonimizalasa([t]) == 1
    masodik = {**t, "szoveg": (tmp_path / "szoveg" / "h1.txt").read_text(encoding="utf-8")}
    del masodik["nev_eltakarva"]
    assert epites.szovegek_anonimizalasa([masodik]) == 1 and masodik["nev_eltakarva"]


def test_dontes_torli_a_regi_varakozo_jelzest():
    # a tárolt (régi futásból való) tételen még ott a „döntésre vár” jelzés; az „eltakar” döntés után el kell tűnnie
    regi = {"id": "h", "cim": "28/2010. – magánszemély és a Somogyi és Fiai Kft. ügye", "nev_eltakarva": True,
            "nev_dontesre_var": True}
    t = tetel_anonimizalasa(dict(regi), {"h": {"dontes": "eltakar"}})
    assert "nev_dontesre_var" not in t and t["nev_eltakarva"]
