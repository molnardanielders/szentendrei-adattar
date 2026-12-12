# SPDX-License-Identifier: EUPL-1.2
"""Az elérhetőség-figyelő tesztjei, hálózat nélkül (kitalált válaszokkal)."""
import requests

from pipeline import archiv, elerhetoseg


class Valasz:
    def __init__(self, kod):
        self.status_code = kod

    def close(self):
        pass


class Munkamenet:
    """URL → HTTP-kód (vagy kivétel); naplózza a kéréseket."""
    def __init__(self, kodok):
        self.kodok, self.keresek = kodok, []

    def head(self, url, **_):
        self.keresek.append(url)
        k = self.kodok.get(url, 200)
        if isinstance(k, Exception):
            raise k
        return Valasz(k)

    get = head


def elokeszit(tmp_path, monkeypatch, urlek):
    monkeypatch.setattr(archiv, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(elerhetoseg, "MAPPA", tmp_path / "e")
    monkeypatch.setattr(elerhetoseg, "ALLAPOT", tmp_path / "e" / "allapot.json")
    monkeypatch.setattr(elerhetoseg, "NAPLO", tmp_path / "e" / "naplo.jsonl")
    for i, u in enumerate(urlek):
        archiv.ment(f"tartalom {i}".encode(), azonosito=f"x{i}", url=u)


def test_figyelt_es_archiv_hely():
    assert elerhetoseg.figyelt("https://ph.szentendre.hu/nextcloud/a.zip")
    assert not elerhetoseg.figyelt("https://example.org/a.pdf")
    assert elerhetoseg.archiv_hely("https://szentendre.hu/wp-content/uploads/2017/09/a.pdf") == \
        "https://archiv.szentendre.hu/wp-content/uploads/2017/09/a.pdf"
    assert elerhetoseg.archiv_hely("https://szentendre.hu/hirek/") is None


def test_eltunes_athelyezes_visszakerules(tmp_path, monkeypatch):
    a = "https://szentendre.hu/wp-content/uploads/2017/09/a.pdf"
    b = "https://szentendre.hu/wp-content/uploads/2024/02/b.pdf"
    c = "https://ph.szentendre.hu/nextcloud/c.zip"
    kulso = "https://example.org/d.pdf"
    elokeszit(tmp_path, monkeypatch, [a, b, c, kulso])
    m = Munkamenet({a: 404, elerhetoseg.archiv_hely(a): 200, b: 404, elerhetoseg.archiv_hely(b): 404})
    e = elerhetoseg.run(m, alvas=lambda _: None)
    assert e["figyelt"] == 3 and e["nezve"] == 3 and kulso not in m.keresek  # csak a város tartománya
    assert e["uj_athelyezve"] == 1 and e["uj_eltunt"] == 1 and e["hianyzik"] == 1
    naplo = elerhetoseg.lista()
    assert {ev["esemeny"] for ev in naplo} == {"eltűnt", "áthelyezve"}
    eltunt = next(ev for ev in naplo if ev["esemeny"] == "eltűnt")
    assert eltunt["url"] == b and eltunt["sha256"] and eltunt["letoltve"]  # a mi példányunk a bizonyíték
    # Másnap (a hiányzót csak hetente nézzük újra): b visszakerült → esemény.
    allapot = elerhetoseg.read_json(elerhetoseg.ALLAPOT, {})
    allapot[b]["utoljara_nezve"] = "2026-01-01T00:00:00+00:00"
    elerhetoseg.write_json(elerhetoseg.ALLAPOT, allapot)
    e2 = elerhetoseg.run(Munkamenet({a: 404, elerhetoseg.archiv_hely(a): 200}), alvas=lambda _: None)
    assert e2["visszakerult"] == 1 and elerhetoseg.lista()[0]["esemeny"] == "visszakerült"


def test_lassitasnal_leall_es_nem_eltunes(tmp_path, monkeypatch):
    urlek = [f"https://szentendre.hu/f{i}.pdf" for i in range(4)]
    elokeszit(tmp_path, monkeypatch, urlek)
    m = Munkamenet({urlek[1]: requests.ConnectionError("Connection reset by peer")})
    e = elerhetoseg.run(m, alvas=lambda _: None)
    assert e["nezve"] == 1 and e["megallt"].startswith("kapcsolat") and e["uj_eltunt"] == 0
    assert any("leállt" in s for s in e["esemenyek"])
    # Másnap a hibás URL a sor végén: előbb a még nem nézettek jönnek.
    m2 = Munkamenet({})
    elerhetoseg.run(m2, alvas=lambda _: None)
    assert m2.keresek[:2] == urlek[2:4]


def test_tomeges_eltunes_riaszt(tmp_path, monkeypatch):
    urlek = [f"https://szentendre.hu/hirek/f{i}.pdf" for i in range(25)]
    elokeszit(tmp_path, monkeypatch, urlek)
    e = elerhetoseg.run(Munkamenet({u: 404 for u in urlek[:22]}), alvas=lambda _: None)
    assert e["uj_eltunt"] == 22 and "elerhetoseg:tomeges" in e["gondok"]
