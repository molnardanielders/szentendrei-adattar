# SPDX-License-Identifier: EUPL-1.2
"""A napi futás újrapróbálása, ha egy forráskiszolgáló épp nem volt elérhető."""
import sys
import types

from pipeline import napi

HIBA = "Tájékoztató (parkolas): HTTPSConnectionPool(host='szentendre.hu', port=443): Connection refused – https://szentendre.hu/p"


def test_nincs_kapcsolati_hiba_nincs_ujraprobalas():
    alvasok = []
    assert napi.ujraprobalas({"tajekoztatok": {"gondok": {"x": "404 Client Error"}}}, alvas=alvasok.append) == {}
    assert alvasok == []


def test_kapcsolati_hiba_utan_ujrafuttat(monkeypatch):
    modul = types.ModuleType("pipeline.tajekoztatok")
    modul.run = lambda: {"gondok": {}, "esemenyek": ["új hír"]}
    monkeypatch.setitem(sys.modules, "pipeline.tajekoztatok", modul)
    lepesek = {"tajekoztatok": {"gondok": {"t": HIBA}, "esemenyek": ["régi esemény"]},
               "rendeletek": {"gondok": {"r": HIBA}}}                          # lassú lépés: nem ismételjük
    alvasok = []
    e = napi.ujraprobalas(lepesek, varakozas=60, alvas=alvasok.append)
    assert alvasok == [60]
    assert e == {"gazdak": ["szentendre.hu"], "lepesek": ["tajekoztatok"], "tovabbra_sem": []}
    assert lepesek["tajekoztatok"] == {"gondok": {}, "esemenyek": ["régi esemény", "új hír"]}
    assert lepesek["rendeletek"] == {"gondok": {"r": HIBA}}
