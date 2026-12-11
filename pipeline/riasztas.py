# SPDX-License-Identifier: EUPL-1.2
"""Belső riasztás az üzemeltetőnek: ha egy forrás elérhetetlenné válik, kiürül vagy megváltozik.

Csak nekünk szól, a nyilvánosság felé nem. Futásonként legfeljebb egy összesítő levél, és csak akkor, ha van ÚJ
esemény vagy egy korábbi helyreállt: ugyanarról a gondról nem jön minden éjjel levél (az állapot a
data/figyelo/riasztasok.json fájlban).

Beállítás (/etc/szentendrei/env):
  RIASZTAS_CIMZETT=…            kinek menjen (vesszővel több cím)
  RIASZTAS_KULDES=1             éles küldés; különben a levél a data/figyelo/kimeno/ mappába kerül (.eml)
  RIASZTAS_SMTP_HOST / _PORT / _USER / _PASS / RIASZTAS_FELADO – ha nincs megadva, az AI_SMTP_* (adatigénylés) értékei

Futtatás kézzel (a mentés hibájánál ezt hívja a deploy/mentes.sh): python -m pipeline.riasztas "<tárgy>" <szövegfájl>
"""
import datetime
import os
import sys
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .common import ADATOK, DATA, ROOT, log, read_json, write_json

MAPPA = DATA / "figyelo"
ALLAPOT = MAPPA / "riasztasok.json"
KIMENO = MAPPA / "kimeno"


def _env(nev: str, alap: str = "") -> str:
    return os.environ.get(f"RIASZTAS_{nev}") or os.environ.get(f"AI_{nev}") or alap


def targy_osszegzes(esemeny: int, gond: int, helyreallt: int) -> str:
    """A levél tárgyának összegzése, úgy, ahogy a levél tagolja: „1 esemény, 4 gond, 1 helyreállt” (a nullák nélkül)."""
    reszek = [f"{n} {nev}" for n, nev in ((esemeny, "esemény"), (gond, "gond"), (helyreallt, "helyreállt")) if n]
    return ", ".join(reszek) or "nincs változás"


def feldolgoz(aktiv: dict[str, str], esemenyek: list[str] | None = None, *, most: str | None = None) -> dict:
    """aktiv: a most fennálló gondok {kulcs: leírás}; ezeket összeveti a korábbiakkal (csak az új és a helyreállt jelez).
    esemenyek: egyszeri történések (pl. tételek eltűntek egy listáról), ezek mindig bekerülnek a levélbe.

    Visszaad: {"uj": [...], "helyreallt": [...], "esemenyek": [...], "fennall": n, "kuldve": bool}"""
    esemenyek = esemenyek or []
    most = most or datetime.datetime.now().astimezone().isoformat(timespec="minutes")
    regi = read_json(ALLAPOT, {})
    uj = {k: v for k, v in aktiv.items() if k not in regi}
    # Ami már ismert, de még egyetlen elküldött levélben sem szerepelt (pl. a küldés bekapcsolása előtt rögzült, vagy a
    # levél nem ment el), az addig jelez, amíg egy levél valóban el nem megy róla: így semmi nem marad ki csendben.
    jelzetlen = {k: v for k, v in aktiv.items() if k in regi and not regi[k].get("jelezve")}
    helyreallt = {k: v["leiras"] for k, v in regi.items() if k not in aktiv}
    allapot = {k: {"leiras": v, "elso": regi.get(k, {}).get("elso", most), "utolso": most,
                   "jelezve": bool(regi.get(k, {}).get("jelezve"))} for k, v in aktiv.items()}
    kuldve = False
    if uj or jelzetlen or helyreallt or esemenyek:
        sorok = []
        if esemenyek:
            sorok += ["TÖRTÉNT", *[f"- {v}" for v in esemenyek], ""]
        if uj:
            sorok += ["ÚJ GOND", *[f"- {v}" for v in uj.values()], ""]
        if jelzetlen:
            sorok += ["KORÁBBAN RÖGZÍTETT, DE MÉG NEM JELZETT GOND",
                      *[f"- {allapot[k]['leiras']} (első észlelés: {allapot[k]['elso'][:10]})" for k in jelzetlen], ""]
        if helyreallt:
            sorok += ["HELYREÁLLT", *[f"- {v}" for v in helyreallt.values()], ""]
        regebbi = [f"- {v['leiras']} (első jelzés: {v['elso'][:10]})" for k, v in allapot.items()
                   if k not in uj and k not in jelzetlen]
        if regebbi:
            sorok += ["TOVÁBBRA IS FENNÁLL", *regebbi, ""]
        sorok += [f"Napi napló: {ROOT / 'logs'}/<dátum>.log", f"A futások gépi naplója: {ADATOK / 'futasok'}/",
                  f"A figyelő állapota: {DATA / 'figyelo'}/"]
        kuldve = kuld(f"[szentendrei.hu] Forrásfigyelő: {targy_osszegzes(len(esemenyek), len(uj) + len(jelzetlen), len(helyreallt))}",
                      "\n".join(sorok))
    if kuldve:  # a levélben minden fennálló gond szerepelt
        for v in allapot.values():
            v["jelezve"] = True
    write_json(ALLAPOT, allapot)
    for v in [*uj.values(), *jelzetlen.values(), *esemenyek]:
        log.warning("Riasztás: %s", v)
    return {"uj": list(uj.values()), "jelzetlen": list(jelzetlen.values()), "helyreallt": list(helyreallt.values()), "esemenyek": esemenyek,
            "fennall": len(aktiv), "kuldve": kuldve}


def kuld(targy: str, szoveg: str, felado_nev: str = "szentendrei.hu forrásfigyelő") -> bool:
    """Elküldi a riasztást; ha az éles küldés nincs bekapcsolva vagy hiányzik a beállítás, elmenti. True: elküldve."""
    cimzett = os.environ.get("RIASZTAS_CIMZETT", "")
    felado = _env("FELADO") or os.environ.get("AI_EMAIL", "adatigenyles@szentendrei.hu")
    m = EmailMessage()
    m["From"] = f"{felado_nev} <{felado}>"
    m["To"] = cimzett or "nincs-beallitva@invalid"
    m["Subject"] = targy
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=felado.split("@")[-1])
    m.set_content(szoveg)
    if os.environ.get("RIASZTAS_KULDES") == "1" and cimzett and _env("SMTP_HOST"):
        try:
            with smtplib.SMTP_SSL(_env("SMTP_HOST"), int(_env("SMTP_PORT", "465")), timeout=60) as s:
                s.login(_env("SMTP_USER", felado), _env("SMTP_PASS"))
                s.send_message(m)
            return True
        except Exception as e:  # noqa: BLE001 – a riasztás hibája ne állítsa meg a napi futást
            log.error("A riasztó levél nem ment el (%s); elmentve a data/figyelo/kimeno/ mappába.", e)
    KIMENO.mkdir(parents=True, exist_ok=True)
    azon = m["Message-ID"].strip("<>").split("@")[0]  # egyedi: egy másodpercen belüli két levél sem írja felül egymást
    (KIMENO / f"{datetime.datetime.now():%Y-%m-%d_%H%M%S}_{azon}.eml").write_bytes(bytes(m))
    return False


if __name__ == "__main__":
    # python -m pipeline.riasztas "<tárgy>" <fájl, amelynek a végét a levélbe tesszük>
    sorok = open(sys.argv[2], encoding="utf-8", errors="replace").read().splitlines()[-40:] if len(sys.argv) > 2 else []
    elkuldve = kuld(sys.argv[1], "\n".join(sorok) or "(nincs részlet)", "szentendrei.hu szerver")
    print("elküldve" if elkuldve else "nem ment el; elmentve a data/figyelo/kimeno/ mappába")
