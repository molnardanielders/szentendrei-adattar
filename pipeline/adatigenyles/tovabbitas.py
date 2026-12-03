# SPDX-License-Identifier: EUPL-1.2
"""Fontos iratok továbbítása szakértőknek (újságírók, szerkesztőségek, civil szervezetek).

Csak emberi döntésre, és csak akkor, ha a továbbító megerősítette, hogy a csomag nem tartalmaz
magánszemélyek személyes adatát (a közérdekű adat szabadon terjeszthető, a személyes adat nem).
"""
import json
import pathlib

from . import posta, tarolo
from .feldolgozas import KONFIG

SZAKERTOK = pathlib.Path(__file__).parent / "szakertok.json"


def szakertok(con=None) -> dict:
    """Jóváhagyott jelentkezők (kulcs: a jelentkezés száma) és a kézzel felvett szakertok.json bejegyzései."""
    kezi = json.loads(SZAKERTOK.read_text(encoding="utf-8")) if SZAKERTOK.exists() else {}
    kezi = {k: v for k, v in kezi.items() if not k.startswith("_")}
    if con is not None:
        for r in con.execute("SELECT * FROM szakerto WHERE allapot='jovahagyva'"):
            kezi[str(r["id"])] = {"nev": r["nev"], "email": r["email"],
                                  "megszolitas": f"Kedves {r['nev']}!"}
    return kezi


def tovabbit(con, azon: str, szakerto: str, szemelyes_adat_ellenorizve: bool) -> str:
    if not szemelyes_adat_ellenorizve:
        raise RuntimeError("Továbbítás előtt nézd át az iratokat magánszemélyek személyes adataiért, "
                           "majd add meg a --szemelyes-adat-ellenorizve kapcsolót.")
    sz = szakertok(con).get(szakerto)
    if not sz:
        raise RuntimeError(f"Ismeretlen szakértő: {szakerto} (lásd szakertok.json)")
    ig = con.execute("SELECT * FROM igenyles WHERE id=?", (azon,)).fetchone()
    jel = con.execute("SELECT fajta, pont, ok FROM jelzes WHERE igenyles=? ORDER BY ts", (azon,)).fetchall()
    esem = tarolo.esemenyek(con, azon)
    osszefoglalo = "\n".join([
        f"{sz.get('megszolitas', 'Tisztelt Címzett!')}", "",
        f"A szentendrei.hu közérdekű adatigénylése ({azon}) olyan jelzéseket kapott, amelyek további szakértői "
        f"vizsgálatot indokolhatnak. A levelezés és a kapott iratok mellékelve.", "",
        f"Igénylés: {ig['targy']}", f"Címzett: {ig['cimzett']}", f"Benyújtva: {ig['elkuldve'] or '–'}",
        f"Állapot: {ig['allapot']}", "", "Jelzések:", *[f"- {j['ok']} ({j['pont']} pont)" for j in jel], "",
        "Események:", *[f"- {e['ts'][:10]} {e['tipus']}" for e in esem], "",
        f"Tisztelettel:\n{KONFIG['igenylo']['nev']}\nszentendrei.hu"])
    mappa = posta.FAJLOK / azon
    mellek = [(p.name, p.read_bytes()) for p in sorted(mappa.glob("*")) if p.is_file()] if mappa.exists() else []
    msgid = posta.kuld(sz["email"], f"Továbbítás elemzésre: {ig['targy']}", osszefoglalo, KONFIG["igenylo"]["nev"],
                       tovabbi=mellek)
    tarolo.esemeny(con, azon, "tovabbitva", szakerto=szakerto, message_id=msgid)
    con.commit()
    return msgid
