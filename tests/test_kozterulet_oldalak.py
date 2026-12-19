# SPDX-License-Identifier: EUPL-1.2
"""A közterület-oldalak tesztjei: névből cím, az említések pontossága, a lap részei."""
import sqlite3

from pipeline import kozterulet_oldalak as ko


def test_slug():
    assert ko.slug("Dr. Nagy Lajos utca") == "dr-nagy-lajos-utca"
    assert ko.slug("Bükkös part") == "bukkos-part" and ko.slug("Fő tér") == "fo-ter"


def _db(tmp_path, docs):
    con = sqlite3.connect(tmp_path / "t.sqlite")
    con.executescript("""CREATE TABLE dokumentum (id TEXT PRIMARY KEY, tipus TEXT, szam TEXT, datum TEXT, cim TEXT,
        url TEXT, mellekletek TEXT, temak TEXT, forras TEXT, szoveg TEXT, extra TEXT);
        CREATE VIRTUAL TABLE kereso USING fts5(id UNINDEXED, cim, temak, szoveg, tokenize = 'unicode61 remove_diacritics 2');""")
    for i, (datum, szoveg) in enumerate(docs):
        con.execute("INSERT INTO dokumentum VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (f"d{i}", "hatarozat", f"{i}/2026", datum, f"{i}/2026. határozat", f"https://x/{i}.pdf", "", "", "", szoveg, ""))
        con.execute("INSERT INTO kereso VALUES (?,?,?,?)", (f"d{i}", f"{i}/2026. határozat", "", szoveg))
    return con


def test_emlitesek_ragozva_es_kozszo_nelkul(tmp_path):
    con = _db(tmp_path, [("2026-05-01", "A járda a Bükkös parton megújul."),
                         ("2026-06-01", "Rendezvény a Fő téren."),
                         ("2026-07-01", "A fő tér fogalma a városrendezésben közszó."),
                         ("2026-08-01", "Bükkös-parti fasor ápolása."),
                         ("2026-09-01", "A Bükkös patak medre.")])
    doks, osszes = ko.emlitesek(con, "Bükkös part")
    assert osszes == 2 and [d["id"] for d in doks] == ["d3", "d0"]  # a legújabb elöl; a „Bükkös patak” nem az
    assert "Bükkös parton" in doks[1]["idezet"]
    doks, osszes = ko.emlitesek(con, "Fő tér")
    assert [d["id"] for d in doks] == ["d1"]  # a kisbetűs „fő tér” közszó nem találat


def test_parkolas_resz_harom_eset():
    zonak = {"rendeletek": [{"rendelet": "31/2026.", "mettol": "2027-01-01", "forras": "https://r", "info": {"zonak": {"II. zóna": "600 Ft/óra"}},
                             "features": [{"properties": {"hely": "Bolgár utca", "zona": "II. zóna", "szoveg": "Bolgár utca", "megjegyzes": ""}}],
                             "kezi": [{"hely": "Dobozi utca páros oldala", "szoveg": "Dobozi utca páros oldala", "zona": "III. zóna"}]}]}
    assert "600 Ft/óra" in ko.parkolas_resz("Bolgár utca", zonak) and "2027. január 1-jétől" in ko.parkolas_resz("Bolgár utca", zonak)
    assert "még nem ábrázolt" in ko.parkolas_resz("Dobozi utca", zonak)
    assert "nem díjköteles" in ko.parkolas_resz("Ág utca", zonak)


def test_nem_kozterulet():
    assert ko.NEM_KOZTERULET.search("Quad track II.") and not ko.NEM_KOZTERULET.search("Bükkös part")


def test_magyar_abc_rendezes():
    from pipeline.kozteruletek import abc_betu, abc_kulcs
    nevek = ["Kömény utca", "Kondor Béla utca", "Kőfaragó utca", "Kocsigyári híd", "Kócsag utca", "Kadarka utca",
             "Kada köz", "Kánya utca", "Kanonok utca", "Csokonai utca", "Czóbel park", "Szent András utca", "Sas utca"]
    assert sorted(nevek, key=abc_kulcs) == [
        "Czóbel park", "Csokonai utca", "Kada köz", "Kadarka utca", "Kanonok utca", "Kánya utca", "Kócsag utca",
        "Kocsigyári híd", "Kondor Béla utca", "Kőfaragó utca", "Kömény utca", "Sas utca", "Szent András utca"]
    assert [abc_betu(n) for n in ("Áprily Lajos tér", "Ősz utca", "Csokonai utca", "Zsélyi Aladár utca", "11-es")] \
        == ["A", "Ö", "Cs", "Zs", "#"]


def test_emlites_a_megnyult_szovegi_maganhangzoval():
    """utca → utcában, utcán, utcát: a szóvégi a toldalék előtt á lesz (2026-12-19: eddig ezek nem számítottak)."""
    m = ko.emlites_minta("Tavasz utca")
    for szoveg in ("a Tavasz utcában", "a Tavasz utcán", "a Tavasz utcát", "a Tavasz utcai", "a Tavasz utca"):
        assert m.search(szoveg), szoveg
    assert not ko.emlites_minta("Fő tér").search("a fő téren")
