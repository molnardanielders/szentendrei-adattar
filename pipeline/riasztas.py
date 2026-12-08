# SPDX-License-Identifier: EUPL-1.2
"""Belső riasztás az üzemeltetőnek: ha egy forrás elérhetetlenné válik, kiürül vagy megváltozik.

Csak nekünk szól, a nyilvánosság felé nem. Futásonként legfeljebb egy összesítő levél, és csak akkor, ha van ÚJ
esemény vagy egy korábbi helyreállt: ugyanarról a gondról nem jön minden éjjel levél (az állapot a
data/figyelo/riasztasok.json fájlban).

Beállítás (/etc/szentendrei/env):
  RIASZTAS_CIMZETT=…            kinek menjen (vesszővel több cím)
  RIASZTAS_KULDES=1             éles küldés; különben a levél a data/figyelo/kimeno/ mappába kerül (.eml)
  RIASZTAS_SMTP_HOST / _PORT / _USER / _PASS / RIASZTAS_FELADO – ha nincs megadva, az AI_SMTP_* (adatigénylés) értékei
"""
import datetime
import os
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .common import DATA, log, read_json, write_json

MAPPA = DATA / "figyelo"
ALLAPOT = MAPPA / "riasztasok.json"
KIMENO = MAPPA / "kimeno"


def _env(nev: str, alap: str = "") -> str:
    return os.environ.get(f"RIASZTAS_{nev}") or os.environ.get(f"AI_{nev}") or alap


def feldolgoz(aktiv: dict[str, str], esemenyek: list[str] | None = None, *, most: str | None = None) -> dict:
    """aktiv: a most fennálló gondok {kulcs: leírás}; ezeket összeveti a korábbiakkal (csak az új és a helyreállt jelez).
    esemenyek: egyszeri történések (pl. tételek eltűntek egy listáról), ezek mindig bekerülnek a levélbe.

    Visszaad: {"uj": [...], "helyreallt": [...], "esemenyek": [...], "fennall": n, "kuldve": bool}"""
    esemenyek = esemenyek or []
    most = most or datetime.datetime.now().astimezone().isoformat(timespec="minutes")
    regi = read_json(ALLAPOT, {})
    uj = {k: v for k, v in aktiv.items() if k not in regi}
    helyreallt = {k: v["leiras"] for k, v in regi.items() if k not in aktiv}
    allapot = {k: {"leiras": v, "elso": regi.get(k, {}).get("elso", most), "utolso": most} for k, v in aktiv.items()}
    write_json(ALLAPOT, allapot)
    kuldve = False
    if uj or helyreallt or esemenyek:
        sorok = []
        if esemenyek:
            sorok += ["TÖRTÉNT", *[f"- {v}" for v in esemenyek], ""]
        if uj:
            sorok += ["ÚJ GOND", *[f"- {v}" for v in uj.values()], ""]
        if helyreallt:
            sorok += ["HELYREÁLLT", *[f"- {v}" for v in helyreallt.values()], ""]
        regebbi = [f"- {v['leiras']} (első jelzés: {v['elso'][:10]})" for k, v in allapot.items() if k not in uj]
        if regebbi:
            sorok += ["TOVÁBBRA IS FENNÁLL", *regebbi, ""]
        sorok.append("A napi futás naplója: <adattár>/futasok/; a figyelő állapota: data/figyelo/.")
        kuldve = kuld(f"[szentendrei.hu] Forrásfigyelő: {len(uj) + len(esemenyek)} új, {len(helyreallt)} helyreállt",
                      "\n".join(sorok))
    for v in [*uj.values(), *esemenyek]:
        log.warning("Riasztás: %s", v)
    return {"uj": list(uj.values()), "helyreallt": list(helyreallt.values()), "esemenyek": esemenyek,
            "fennall": len(aktiv), "kuldve": kuldve}


def kuld(targy: str, szoveg: str) -> bool:
    """Elküldi a riasztást; ha az éles küldés nincs bekapcsolva vagy hiányzik a beállítás, elmenti. True: elküldve."""
    cimzett = os.environ.get("RIASZTAS_CIMZETT", "")
    felado = _env("FELADO") or os.environ.get("AI_EMAIL", "adatigenyles@szentendrei.hu")
    m = EmailMessage()
    m["From"] = f"szentendrei.hu forrásfigyelő <{felado}>"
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
