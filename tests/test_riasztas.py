# SPDX-License-Identifier: EUPL-1.2
"""A belső riasztás tesztjei: egy kiesett kiszolgáló gondjainak összevonása és a helyreállás jelzése."""
from pipeline import riasztas as r

HIBA = ("HTTPSConnectionPool(host='szentendre.hu', port=443): Max retries exceeded with url: /x (Caused by "
        "NewConnectionError(\"HTTPSConnection(host='szentendre.hu', port=443): Failed to establish a new connection: "
        "[Errno 111] Connection refused\"))")
KIESES = {
    "ugyintezes:forras:Kormányablak": f"Ügyintézés oldal: a(z) „Kormányablak” egyik forrása nem olvasható ({HIBA}) – https://szentendre.hu/kapcsolat",
    "hev:hirek": f"HÉV-oldal: a(z) Szentendre Város forgalmi hírei nem frissültek ({HIBA}) – https://szentendre.hu/hirek",
    "taj:parkolas:1": f"Tájékoztató (parkolas): {HIBA} – https://szentendre.hu/p",
    "taj:parkolas:2": f"Tájékoztató (parkolas): {HIBA} – https://szentendre.hu/p",
}


def test_kiesett_gazda():
    assert r.kiesett_gazda(KIESES["hev:hirek"]) == "szentendre.hu"
    assert r.kiesett_gazda("HÉV-oldal: a menetrend nem frissült (404 Client Error) – https://go.bkk.hu/x") is None
    assert r.kiesett_gazda("ConnectTimeout – https://www.kormanyhivatalok.hu/a") == "kormanyhivatalok.hu"


def test_osszevonas_egy_sorba():
    tartos = {"kozzetetel:hatarozatok": "30 határozat szövege hiányzik."}
    ki = r.osszevon({**KIESES, **tartos})
    assert set(ki) == {"kieses:szentendre.hu", "kozzetetel:hatarozatok"}
    sor = ki["kieses:szentendre.hu"]
    assert "4 forrása nem frissült" in sor and "HÉV-oldal, Tájékoztató (parkolas), Ügyintézés oldal" in sor


def test_egyetlen_kapcsolati_hiba_nem_vonodik_ossze_de_az_azonos_szoveg_igen():
    ki = r.osszevon({"a": KIESES["hev:hirek"], "b": "Ugyanaz.", "c": "Ugyanaz."})
    assert ki == {"a": KIESES["hev:hirek"], "b": "Ugyanaz."}


def test_feldolgozas_kieses_es_helyreallas(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "ALLAPOT", tmp_path / "allapot.json")
    levelek = []
    monkeypatch.setattr(r, "kuld", lambda targy, szoveg: levelek.append((targy, szoveg)) or True)
    e = r.feldolgoz(dict(KIESES), most="2026-12-29T06:30+01:00")
    assert len(e["uj"]) == 1 and levelek[-1][0].endswith("Forrásfigyelő: 1 gond")
    e = r.feldolgoz({}, most="2026-12-30T06:30+01:00")
    assert e["helyreallt"] == ["A(z) szentendre.hu újra elérhető, a forrásai ismét olvashatók."]


def test_regi_egyenkenti_allapot_helyreallasa_is_egy_sor(tmp_path, monkeypatch):
    """Az összevonás előtti állapotfájlban a kieső források egyenként szerepelnek: a helyreállás akkor is egy sor."""
    monkeypatch.setattr(r, "ALLAPOT", tmp_path / "allapot.json")
    monkeypatch.setattr(r, "kuld", lambda targy, szoveg: True)
    r.write_json(r.ALLAPOT, {k: {"leiras": v, "elso": "2026-12-29", "utolso": "2026-12-29", "jelezve": True}
                             for k, v in KIESES.items()})
    e = r.feldolgoz({}, most="2026-12-30T06:30+01:00")
    assert len(e["helyreallt"]) == 1 and e["helyreallt"][0].startswith("A(z) szentendre.hu újra elérhető: 4 forrása")


def test_korabbi_gond(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "ALLAPOT", tmp_path / "allapot.json")
    assert r.korabbi_gond("x") is None
    r.write_json(r.ALLAPOT, {"x": {"leiras": "Eltér."}})
    assert r.korabbi_gond("x") == "Eltér."
