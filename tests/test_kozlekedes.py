# SPDX-License-Identifier: EUPL-1.2
"""A HÉV-oldal adatgyűjtőjének tesztjei: egy kis, a BKK GTFS szerkezetét követő menetrend és a hírforrások mintái."""
import datetime
import json
import sqlite3
import zipfile

from pipeline import kozlekedes as k

GTFS = {
    "feed_info.txt": "feed_id,feed_publisher_name,feed_publisher_url,feed_lang,feed_start_date,feed_end_date,feed_version\n"
                     "BKK,BKK Zrt.,https://www.bkk.hu,hu,20261211,20270201,2900.20261212\n",
    "routes.txt": "agency_id,route_id,route_short_name,route_long_name,route_type,route_desc,route_color,route_text_color,route_sort_order\n"
                  "HEV,H5,H5,,109,Batthyány tér / Szentendre,8A236C,FFFFFF,7\nBKK,0050,50,,0,x,,,1\n",
    "trips.txt": "route_id,trip_id,service_id,trip_headsign,direction_id,block_id,shape_id,wheelchair_accessible,bikes_allowed\n"
                 "H5,T1,HK,Batthyány tér,0,,,,\nH5,T2,HK,Szentendre,1,,,,\nH5,T3,VAS,Batthyány tér,0,,,,\n0050,X1,HK,Valahova,0,,,,\n",
    "calendar_dates.txt": "service_id,date,exception_type\nHK,20261214,1\nVAS,20261213,1\nHK,20261213,2\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,stop_code,location_type,location_sub_type,parent_station,wheelchair_boarding\n"
                 "09142221,Szentendre,47.661038,19.075607,09142,,merged,09142,\n09217219,Pannóniatelep,47.652191,19.064901,09217,,merged,09217,\n"
                 "09001,Batthyány tér,47.5,19.03,09001,,,,\nZ1,Valahol,47.4,19.1,Z1,,,,\n",
    "stop_times.txt": "trip_id,stop_id,arrival_time,departure_time,stop_sequence,stop_headsign,pickup_type,drop_off_type,shape_dist_traveled\n"
                      "T1,09142221,05:14:00,05:14:00,1,,,,\nT1,09217219,05:16:00,05:16:00,2,,,,\nT1,09001,05:54:00,05:54:00,3,,,,\n"
                      "T2,09001,23:50:00,23:50:00,1,,,,\nT2,09217219,24:24:00,24:24:00,2,,,,\nT2,09142221,24:27:00,24:27:00,3,,,,\n"
                      "T3,09142221,06:14:00,06:14:00,1,,,,\nT3,09001,06:54:00,06:54:00,2,,,,\nX1,Z1,10:00:00,10:00:00,1,,,,\n",
}


def _zip(tmp_path):
    p = tmp_path / "g.zip"
    with zipfile.ZipFile(p, "w") as z:
        for nev, tartalom in GTFS.items():
            z.writestr(nev, tartalom)
    return p


def test_gtfs_kivonat_es_indulasok(tmp_path):
    kv = k.gtfs_kivonat(_zip(tmp_path))
    assert kv["verzio"] == "2900.20261212" and kv["ervenyes_ig"] == "20270201"
    assert set(kv["menetek"]) == {"T1", "T2", "T3"}
    assert kv["napok"]["HK"] == ["20261214"]                   # a 13-i kivétel törölve
    hetfo = k.indulasok(kv, datetime.date(2026, 12, 14))
    assert hetfo["Szentendre"] == {"Budapest felé": [{"ido": "05:14", "cel": "Batthyány tér"}]}
    assert hetfo["Pannóniatelep"]["Szentendre felé"] == [{"ido": "24:24", "cel": "Szentendre"}]
    assert "Szentendre felé" not in hetfo["Szentendre"]        # a végállomásra érkezés nem indulás
    vasarnap = k.indulasok(kv, datetime.date(2026, 12, 13))
    assert vasarnap["Szentendre"]["Budapest felé"][0]["ido"] == "06:14" and not vasarnap["Pannóniatelep"]


BKK_HTML = """<div class="tile col-10"><a aria-label="Rövidített útvonalon jár a H5-ös HÉV" class="tilefill"
 href="https://bkk.hu/menetrend-utazastervezes/forgalmi-hirek/roviditett-utvonalon-jar-a-h5-os-hev.17171/">
 <span class="tile-date">2026.12.04. 15:12</span><span class="tile-title">Rövidített útvonalon jár a H5-ös HÉV</span></a></div>
<div class="tile"><a aria-label="Pótlóbusz jár a 69-es villamos helyett" href="https://bkk.hu/menetrend-utazastervezes/forgalmi-hirek/potlobusz.17667/">
 <span class="tile-date">2026.12.04. 08:56</span></a></div>"""

RSS = """<?xml version="1.0" encoding="utf-8" ?><rss version="2.0"><channel><title>MÁVINFORM hírek</title>
<item><title>H5: pótlóbusz Békásmegyer és Szentendre között</title><link>https://www.mavcsoport.hu/node/1</link>
<pubDate>Sat, 12 Dec 2026 21:54:17 +0100</pubDate></item>
<item><title>S12-es változások</title><link>https://www.mavcsoport.hu/node/2</link><pubDate>Sat, 12 Dec 2026 19:45:59 +0100</pubDate></item>
</channel></rss>"""


def test_hirforrasok():
    b = k.bkk_hirek(BKK_HTML)
    assert b[0] == {"cim": "Rövidített útvonalon jár a H5-ös HÉV", "datum": "2026-12-04", "kiado": "BKK",
                    "url": "https://bkk.hu/menetrend-utazastervezes/forgalmi-hirek/roviditett-utvonalon-jar-a-h5-os-hev.17171/"}
    m = k.mavinform_hirek(RSS)
    assert m[0]["datum"] == "2026-12-12" and m[0]["kiado"] == "MÁVINFORM"
    assert k.HIR_MINTA.search(b[0]["cim"]) and not k.HIR_MINTA.search(b[1]["cim"])
    assert k.HIR_MINTA.search("Éjszakai munkavégzés a szentendrei HÉV-végállomáson")
    assert not k.HIR_MINTA.search(m[1]["cim"])


def test_run(tmp_path, monkeypatch):
    for nev, ertek in (("MAPPA", tmp_path / "k"), ("H5_FAJL", tmp_path / "k" / "h5.json"),
                       ("HIR_FAJL", tmp_path / "k" / "hirek.json"), ("KIMENET", tmp_path / "hev.json")):
        monkeypatch.setattr(k, nev, ertek)
    monkeypatch.setattr(k, "ellenorzes_rogzit", lambda *a, **kw: None)
    db = tmp_path / "a.sqlite"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE dokumentum (id TEXT, tipus TEXT, datum TEXT, cim TEXT)")
        con.executemany("INSERT INTO dokumentum VALUES (?,?,?,?)", [
            ("hatarozat-2023-085", "hatarozat", "2023-04-26", "85/2023. – a HÉV állomásnál lévő ingatlan"),
            ("cegdok-1", "cegdok", "2024-01-01", "HÉV"), ("hatarozat-2023-001", "hatarozat", "2023-01-01", "Költségvetés")])
    monkeypatch.setattr(k, "DB_PATH", db)
    zipp = _zip(tmp_path)

    class R:
        status_code, headers = 200, {"ETag": "e1"}
        def raise_for_status(self): pass
        def iter_content(self, n): yield zipp.read_bytes()

    class V:
        def __init__(self, t): self.text = t
    oldalak = {k.BKK_HIREK: BKK_HTML, k.MAVINFORM_RSS: RSS, k.VAROS_HIREK: "<html></html>"}
    e = k.run(datetime.date(2026, 12, 13), letolto=lambda url, timeout: V(oldalak[url]),
              gtfs_letolto=lambda url, headers: R())
    ki = json.loads((tmp_path / "hev.json").read_text(encoding="utf-8"))
    assert ki["menetrend"]["napok"]["2026-12-14"]["Szentendre"]["Budapest felé"][0]["ido"] == "05:14"
    assert [h["kiado"] for h in ki["hirek"]] == ["MÁVINFORM", "BKK"]
    assert [d["id"] for d in ki["dontesek"]] == ["hatarozat-2023-085"]
    assert "hev:hirek:Szentendre Város" in e["gondok"]          # üres városi hírlista: szól, nem hallgat
    assert "hev:ures" in e["gondok"]                            # a mintában a legtöbb napra nincs menet

    class R304:
        status_code, headers = 304, {}
    e2 = k.run(datetime.date(2026, 12, 13), letolto=lambda url, timeout: V(oldalak[url]),
               gtfs_letolto=lambda url, headers: R304())
    assert e2["menetrend"] == "2900.20261212" and "hev:menetrend" not in e2["gondok"]



def test_esemeny_vege():
    assert k.esemeny_vege("Éjszakai munkavégzés a szentendrei HÉV-végállomáson december 12-én", "2026-12-10") == "2026-12-12"
    assert k.esemeny_vege("Pótlóbusz a H5 helyett január 5–9.", "2026-12-20") == "2027-01-09"
    assert k.esemeny_vege("Pótlóbusz a H5 helyett január 5-től 9-ig", "2026-12-20") == "2027-01-09"
    assert k.esemeny_vege("Március 3. és 4. között nem jár a H5", "2027-02-25") == "2027-03-04"
    assert k.esemeny_vege("December 12-től rövidített útvonalon jár a H5", "2026-12-10") is None
    assert k.esemeny_vege("Rövidített útvonalon jár a H5-ös HÉV", "2026-12-04") is None


def test_budapestrol_szentendre_fele(tmp_path):
    """A vonal budapesti megállóiról csak a Szentendréig közlekedő menetek: a Békásmegyerig járó nem visz Szentendrére,
    és Budapest felé innen nem mutatunk indulást. A megállók sorrendje a vonalé."""
    eredeti = dict(GTFS)
    try:
        GTFS["trips.txt"] += "H5,T4,HK,Békásmegyer,1,,,,\n"
        GTFS["stops.txt"] += "09002,Békásmegyer,47.6,19.05,09002,,,,\n"
        GTFS["stop_times.txt"] += "T4,09001,06:00:00,06:00:00,1,,,,\nT4,09002,06:25:00,06:25:00,2,,,,\n"
        kv = k.gtfs_kivonat(_zip(tmp_path))
        hetfo = k.indulasok(kv, datetime.date(2026, 12, 14))
    finally:
        GTFS.clear()
        GTFS.update(eredeti)
    assert hetfo["Batthyány tér"] == {"Szentendre felé": [{"ido": "23:50", "cel": "Szentendre"}]}
    assert "Békásmegyer" not in hetfo                         # oda csak a Békásmegyerig járó érkezik
    assert k.vonal_sorrend(kv) == ["Batthyány tér", "Pannóniatelep", "Szentendre"]


def test_valtozott_napok_csak_a_tenyleges_menetrend_valtozas(tmp_path):
    regi = json.loads(json.dumps(k.gtfs_kivonat(_zip(tmp_path))))           # a mentett (JSON) alak: listák
    uj = k.gtfs_kivonat(_zip(tmp_path))
    uj["verzio"] = "2901.20261213"
    ma = datetime.date(2026, 12, 13)
    assert k.valtozott_napok(regi, uj, ma) == []                             # csak a változatszám más
    uj["menetek"]["T1"]["megallok"][0] = ("09142221", "05:20")
    assert k.valtozott_napok(regi, uj, ma) == ["20261214"]
    assert k.valtozott_napok(regi, uj, datetime.date(2026, 12, 15)) == []   # a múlt nem számít
    assert k._nap_kiir("20261214") == "2026. 12. 14."
