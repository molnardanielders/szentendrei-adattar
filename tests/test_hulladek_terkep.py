# SPDX-License-Identifier: EUPL-1.2
"""A hulladéknaptár-térkép utcapárosításának és kimenetének tesztjei, hálózat nélkül."""
import datetime

from pipeline import hulladek_terkep as ht
from pipeline.parkolasi_zonak import Utcak

NAPTAR = {
    "ev": 2027, "forras": "https://mohu/naptar.pdf", "forras_oldal": "https://mohu/szentendre", "szolgaltato": "MOHU",
    "altalanos": {"kihelyezes": "Reggel 4 óráig."},
    "korzetek": [
        {"korzet": "H1/H3", "nap": "Hétfő", "szelektiv": [[4, 18]] + [[]] * 11, "zold": [[]] * 12,
         "utcak": ["Acél", "Bartók Béla utca", "Szőlő köz", "Móricz Zsigmnd utca", "Barackos út (Szüret utca - Cseresznyés között)"]},
        {"korzet": "K1/K3", "nap": "Kedd", "szelektiv": [[5]] + [[]] * 11, "zold": [[]] * 12,
         "utcak": ["Hajós utca", "Barackos út (11-es és a Szüret utca között)", "Marx Károly tér"]},
    ],
    "vegyes": {"napok": {"Hétfő": ["Acél utca, Szőlő köz"], "Kedd": ["Bartók Béla utca"]}},
    "figyelmeztetesek": [],
}


def _utcak(*nevek):
    elemek = []
    for i, n in enumerate(nevek):
        lat = 47.66 + i * 0.001
        elemek.append({"type": "way", "id": i, "tags": {"name": n}, "nodes": [i * 10, i * 10 + 1],
                       "geometry": [{"lat": lat, "lon": 19.07}, {"lat": lat, "lon": 19.071}]})
    return Utcak({"elements": elemek})


def test_parositas_szabalyai():
    u = _utcak("Acél utca", "Bartók Béla út", "Szőlő utca", "Szőlő köz", "Móricz Zsigmond utca", "Hajó utca",
               "Hajós utca", "Barackos út")
    t = ht.ev_terkep(NAPTAR, u)
    p = {f["properties"]["n"]: f["properties"] for f in t["utcak"]["features"]}
    assert p["Acél utca"]["k"] == [0] and "a naptárban: Acél" in p["Acél utca"]["e"]  # jelleg nélkül a naptárban
    assert p["Bartók Béla út"]["k"] == [0] and p["Bartók Béla út"]["v"] == ["Kedd"]  # utca/út eltérés, jelölve
    assert "Szőlő utca" not in p  # a „Szőlő köz” nem a „Szőlő utca”: Szentendrén két külön közterület
    assert p["Szőlő köz"]["k"] == [0] and "e" not in p["Szőlő köz"] and p["Szőlő köz"]["v"] == ["Hétfő"]
    assert p["Móricz Zsigmond utca"]["k"] == [0] and "Zsigmnd" in p["Móricz Zsigmond utca"]["e"]  # elírás, jelölve
    assert p["Hajós utca"]["k"] == [1] and "Hajó utca" not in p  # létező utca neve nem kerül át egy hasonlóra
    assert p["Barackos út"]["k"] == [0, 1] and "Szüret" in p["Barackos út"]["sz"]  # szakaszonként más körzet
    assert [x["nev"] for x in t["nem_rajzolt"]] == ["Marx Károly tér"]
    # A területbe csak az egyértelműen egy körzetbe tartozó utcák számítanak.
    assert {f["properties"]["k"] for f in t["teruletek"]["features"]} == {0, 1}


def test_mutatott_evek():
    naptarak = {2025: {}, 2026: {}, 2027: {}}
    assert ht.evek(datetime.date(2026, 12, 11), naptarak) == [2026, 2027]
    assert ht.evek(datetime.date(2028, 1, 2), naptarak) == [2027]  # ha idei még nincs: a legutóbbi


def test_javitott_nev_nem_kerul_a_nem_rajzoltak_koze():
    """A névfeloldó által javított naptárnév a térképre kerül, és nem szerepel a „nem rajzolt” listán."""
    from pipeline.nevfeloldas import Nevtar
    adat = {**NAPTAR, "korzetek": [{**NAPTAR["korzetek"][0], "utcak": ["Piapcs utca", "Hajós utca"]}], "vegyes": {}}
    utcak = _utcak("Pipacs utca", "Hajós utca")
    nevtar = Nevtar({"Pipacs utca": (47.66, 19.07), "Hajós utca": (47.661, 19.07)})
    t = ht.ev_terkep(adat, utcak, nevtar)
    rajzolt = {f["properties"]["n"]: f["properties"] for f in t["utcak"]["features"]}
    assert "Pipacs utca" in rajzolt and "Piapcs utca" in rajzolt["Pipacs utca"].get("e", "")
    assert t["nem_rajzolt"] == []
