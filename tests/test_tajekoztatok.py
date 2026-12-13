# SPDX-License-Identifier: EUPL-1.2
"""A tájékoztató szakaszok kiemelésének tesztjei, a szentendre.hu szerkesztett oldalainak szerkezetét követve."""
import datetime
import json

import pytest

from pipeline import tajekoztatok as t

OLDAL = """<html><body><main>
<div class="wysiwyg-content">
<h2>Aktuális parkolási díjak</h2>
<p>A díjak 2026. szeptember 1-jétől érvényesek.</p>
<div style="overflow:auto"><table border="1" style="width:100%"><thead><tr><th>Parkolási zóna</th><th>Óradíj</th></tr></thead>
<tbody><tr><td>I. zóna</td><td>600 Ft</td></tr></tbody></table></div>
<p>A díjköteles időszak <strong>minden nap 9:00 és 20:00 között</strong> van.<script>alert(1)</script></p>
<p>&nbsp;</p>
<h2>Gépjármű-regisztráció és díjfizetés</h2>
<h4>Online ügyintézés</h4>
<p>Az <a href="https://ugyfelablak.szentendre.hu/" onclick="x()" class="gomb">Ügyfélablakban</a> is.</p>
<p><a href="javascript:alert(1)">rossz link</a> <a href="/hirek?utm_source=chatgpt.com">belső</a></p>
<h2>Parkolási ügyfélszolgálat</h2>
<p><strong>Ügyfélfogadás:</strong></p>
<p>Hétfő 8–12</p>
</div>
<div class="wysiwyg-content">Weboldalunk sütiket használ. <a href="/jogi">Adatkezelési tájékoztató</a></div>
</main></body></html>"""


def test_szakasz_es_tisztitas():
    s = t.szakasz(OLDAL, r"^Aktuális parkolási díjak")
    assert s["cim"] == "Aktuális parkolási díjak"
    assert "<table>" in s["html"] and "<td>600 Ft</td>" in s["html"] and "style" not in s["html"]
    assert "<script" not in s["html"] and "alert" not in s["html"]
    assert "Gépjármű" not in s["html"]                     # a következő h2-nél véget ér
    r = t.szakasz(OLDAL, r"^Gépjármű-regisztráció")
    assert "<h4>Online ügyintézés</h4>" in r["html"]
    assert '<a href="https://ugyfelablak.szentendre.hu/">Ügyfélablakban</a>' in r["html"]
    assert "onclick" not in r["html"] and "javascript:" not in r["html"] and "rossz link" in r["html"]
    assert 'href="https://szentendre.hu/hirek"' in r["html"]  # belső link teljes címmel, követőparaméter nélkül
    u = t.szakasz(OLDAL, r"^Parkolási ügyfélszolgálat")
    assert "Hétfő 8–12" in u["html"] and "sütiket" not in u["html"]   # a blokkon túl nem megy
    with pytest.raises(ValueError):
        t.szakasz(OLDAL, r"^Nemlétező")


def test_run_hiba_eseten_az_elozo_marad(tmp_path, monkeypatch):
    monkeypatch.setattr(t, "KIMENET", tmp_path / "t.json")
    monkeypatch.setattr(t, "HIR_FAJL", tmp_path / "h.json")
    monkeypatch.setattr(t, "ellenorzes_rogzit", lambda *a, **k: None)
    monkeypatch.setattr(t, "TEMAK", {"parkolas": {"cim": "P", "szakaszok": [("https://a/1", [r"^Aktuális"])],
                                                  "hirek": {"minta": "parkol", "napok": 30, "oldalak": ["https://a/h"]}}})

    class V:
        def __init__(self, x): self.text = x
    hirek = ('<article><a href="/hirek/kozlekedes/x" aria-label="Elfogadták az új parkolási rendeletet"></a>'
             '<time datetime="2026-11-27">x</time></article>'
             '<article><a href="/hirek/varoshaza/x" aria-label="Elfogadták az új parkolási rendeletet"></a>'
             '<time datetime="2026-11-27">x</time></article>')
    oldalak = {"https://a/1": OLDAL, "https://a/h": hirek}
    e = t.run(datetime.date(2026, 12, 13), letolto=lambda url, timeout: V(oldalak[url]))
    assert e["szakaszok"] == 1 and not e["gondok"]
    ki = json.loads((tmp_path / "t.json").read_text(encoding="utf-8"))
    assert len(ki["temak"]["parkolas"]["hirek"]) == 1          # ugyanaz a hír két rovatban: egyszer
    oldalak["https://a/1"] = "<html><div class='wysiwyg-content'><h2>Más</h2><p>x</p></div></html>"
    e = t.run(datetime.date(2026, 12, 14), letolto=lambda url, timeout: V(oldalak[url]))
    assert "tajekoztato:parkolas:^Aktuális" in e["gondok"]
    sz = json.loads((tmp_path / "t.json").read_text(encoding="utf-8"))["temak"]["parkolas"]["szakaszok"][0]
    assert sz["utoljara_frissult"] == "2026-12-13" and "600 Ft" in sz["html"]
