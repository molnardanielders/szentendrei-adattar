# SPDX-License-Identifier: EUPL-1.2
"""A Működés oldal (/mukodes), az átrendezett lábléc és a Működés rovat közös menüje (2027-01-02)."""
from tools import oldalak


def test_lablec_a_latogatoknak_szol():
    l = oldalak.LABLEC
    for ut in ("/hev", "/javitas", "/mukodes", "/adatkezeles", "/impresszum"):
        assert f'href="{ut}"' in l
    for ut in ("/adatforrasok", "/nyilt-adat", "/celok", "/hianylista"):
        assert f'href="{ut}"' not in l  # ezek a Működés oldalról érhetők el


def test_mukodes_rovat_menuje():
    cim, leiras, tartalom = oldalak.OLDALAK["mukodes.html"]
    assert "johogy@szentendrei.hu" in tartalom and "<svg" in tartalom and 'href="/mukodes/kozteruletek"' in tartalom
    assert "<svg" in oldalak.OLDALAK["mukodes/kozteruletek.html"][2]
    for ut in oldalak.MUKODES_MENU:  # a rovat minden oldalán ugyanaz a menü, a saját pontja kiemelve
        h = oldalak.lap("x", "", "<p>x</p>", ut)
        assert all(f'href="{m}"' in h for m in oldalak.MUKODES_MENU)
        assert f'<a href="{ut}" aria-current="page">' in h
    assert "mukodes-menu" not in oldalak.lap("HÉV", "", "<p>x</p>", "/hev")
