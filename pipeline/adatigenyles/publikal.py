# SPDX-License-Identifier: EUPL-1.2
"""Az adatigénylések nyilvános oldala: JSON a statikus API-ba (site/api/v1/adatigenylesek*.json).

Kimenő leveleink nyilvánosak. A bejövő leveleket és a kapott iratokat csak emberi átnézés után tesszük közzé,
mert magánszemélyek adatait tartalmazhatják. A gépi kitakarás csak biztonsági háló (e-mail címek, telefonszámok).
"""
import json
import re
import shutil

from ..common import ROOT, SITE_API, write_json
from . import jelzesek, posta

HIVATALOS_DOMAINEK = ("szentendre.hu", "szentendrei.hu")
EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+\.)+[\w-]+")
TELEFON_RE = re.compile(r"(\+36|06)[\s/-]?\d{1,2}[\s/-]?\d{3}[\s-]?\d{3,4}")


def kitakar(szoveg: str) -> str:
    def email(m):
        return m.group(0) if m.group(0).lower().endswith(HIVATALOS_DOMAINEK) else "[kitakarva]"
    return TELEFON_RE.sub("[kitakarva]", EMAIL_RE.sub(email, szoveg or ""))


def nyilvanossa_tesz(con, azon: str, fajlokkal: bool) -> None:
    """Emberi átnézés után: a bejövő levelek (és ha kérik, az iratok) közzétehetők."""
    con.execute("UPDATE level SET nyilvanos=1 WHERE igenyles=? AND irany='be'", (azon,))
    if fajlokkal:
        cel = ROOT / "site" / "adatigenyles" / azon
        cel.mkdir(parents=True, exist_ok=True)
        for p in (posta.FAJLOK / azon).glob("*"):
            if p.is_file() and not p.name.endswith("TERVEZET.txt"):
                shutil.copy2(p, cel / p.name)
    con.commit()


def export(con) -> int:
    lista = []
    for ig in con.execute("SELECT * FROM igenyles WHERE allapot NOT IN ('tervezet','jovahagyasra_var') ORDER BY id"):
        azon = ig["id"]
        jel = [dict(fajta=r["fajta"], pont=r["pont"], ok=kitakar(r["ok"]))
               for r in con.execute("SELECT fajta, pont, ok FROM jelzes WHERE igenyles=? ORDER BY ts", (azon,))]
        levelek = [dict(irany=r["irany"], idopont=r["ts"], targy=kitakar(r["targy"]), szoveg=kitakar(r["szoveg"]))
                   for r in con.execute("SELECT * FROM level WHERE igenyles=? AND nyilvanos=1 ORDER BY ts", (azon,))]
        rejtett = con.execute("SELECT COUNT(*) FROM level WHERE igenyles=? AND nyilvanos=0", (azon,)).fetchone()[0]
        fajlmappa = ROOT / "site" / "adatigenyles" / azon
        docs = []
        for d in con.execute("SELECT fajl, sha256, minoseg FROM dokumentum WHERE igenyles=?", (azon,)):
            mv = json.loads(d["minoseg"] or "{}")
            nev = f"{d['sha256'][:12]}-{d['fajl']}"
            docs.append({"fajl": d["fajl"], "sha256": d["sha256"],
                         "url": f"/adatigenyles/{azon}/{nev}" if (fajlmappa / nev).exists() else None,
                         "jelzesek": [j["ok"] for j in mv.get("jelzesek", [])]})
        tetel = {"id": azon, "tetel": ig["tetel"], "targy": ig["targy"], "cimzett": ig["cimzett"],
                 "allapot": ig["allapot"], "elkuldve": ig["elkuldve"], "hatarido": ig["hatarido"],
                 "hosszabbitva": bool(ig["hosszabbitva"]), "iktatoszam": ig["iktatoszam"],
                 "fontos": bool(ig["fontos"]), "pont": jelzesek.osszpont(con, azon), "jelzesek": jel,
                 "levelek": levelek, "atnezesre_varo_levelek": rejtett, "dokumentumok": docs}
        write_json(SITE_API / "adatigenylesek" / f"{azon}.json", tetel)
        lista.append({k: tetel[k] for k in ("id", "tetel", "targy", "allapot", "elkuldve", "hatarido", "fontos", "pont")})
    write_json(SITE_API / "adatigenylesek.json", lista)
    return len(lista)
