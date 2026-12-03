# SPDX-License-Identifier: EUPL-1.2
"""A hivatal válaszának besorolása. Ha van API-kulcs, a Claude sorolja be; ha nincs, egyszerű kulcsszavas szabályok.

A besorolás javaslat: minden követőlevél emberi jóváhagyással megy ki, így a téves besorolás nem okoz kárt.
"""
import json
import os
import re

import httpx

FAJTAK = ("visszaigazolas", "hosszabbitas", "teljesites", "reszleges", "elutasitas",
          "koltsegterites", "pontositas_kerese", "nem_kezeli", "egyeb")

UTASITAS = """Magyar önkormányzati hivatal válaszát elemzed egy közérdekű adatigénylésre (Infotv.).
Csak JSON-t adj vissza, semmi mást, ezekkel a kulcsokkal:
{"fajta": egy ezek közül: visszaigazolas, hosszabbitas, teljesites, reszleges, elutasitas, koltsegterites, pontositas_kerese, nem_kezeli, egyeb,
 "iktatoszam": string vagy null,
 "teljesitett_pontok": [számok], "hianyzo_pontok": [számok], "elutasitott_pontok": [számok],
 "jogalap_megjelolve": true/false (elutasításnál: megnevez-e konkrét jogszabályhelyet),
 "dontes_elokeszitore_hivatkozik": true/false,
 "honlapra_utal": true/false, "pontos_link": string vagy null,
 "kezelot_megnevezi": true/false/null (nem_kezeli esetén),
 "koltseg_ft": szám vagy null,
 "vallalt_datum": "ÉÉÉÉ-HH-NN" vagy null (hosszabbításnál vagy ígéretnél a szerv által megjelölt teljesítési dátum),
 "osszegzes": egy mondat magyarul}
A pontok számozása az eredeti igénylés pontjaié. Ne találj ki semmit; ha nem derül ki, null vagy üres lista."""


HONAPOK = ("január", "február", "március", "április", "május", "június", "július", "augusztus",
           "szeptember", "október", "november", "december")


def _datum_szovegbol(szoveg: str) -> str | None:
    """A szövegben szereplő első jövőbeli jellegű dátum (pl. „2026. november 20.” vagy „2026.11.20.”)."""
    m = re.search(r"(20\d{2})\.\s*(" + "|".join(HONAPOK) + r")\s*(\d{1,2})", szoveg, re.I)
    if m:
        return f"{m.group(1)}-{HONAPOK.index(m.group(2).lower()) + 1:02d}-{int(m.group(3)):02d}"
    m = re.search(r"(20\d{2})\.\s*(\d{1,2})\.\s*(\d{1,2})", szoveg)
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else None


def _szabalyok(szoveg: str) -> dict:
    s = szoveg.lower()
    fajta = "egyeb"
    if re.search(r"meghosszabb|további 15 nap", s):
        fajta = "hosszabbitas"
    elif re.search(r"elutasít|nem áll módunkban|megtagad", s):
        fajta = "elutasitas"
    elif "költségtérítés" in s:
        fajta = "koltsegterites"
    elif re.search(r"pontosít|nem egyértelmű", s):
        fajta = "pontositas_kerese"
    elif re.search(r"nem kezel|nem rendelkezünk|nincs ilyen adat", s):
        fajta = "nem_kezeli"
    elif re.search(r"mellékelten megküld|válaszul", s):
        fajta = "teljesites"
    elif re.search(r"iktat|beérkez", s):
        fajta = "visszaigazolas"
    ikt = re.search(r"iktatószám[a]?:?\s*([A-Za-z0-9/._-]+)", szoveg, re.I)
    return {"fajta": fajta, "iktatoszam": ikt.group(1).rstrip(".") if ikt else None, "teljesitett_pontok": [],
            "hianyzo_pontok": [], "elutasitott_pontok": [],
            "jogalap_megjelolve": bool(re.search(r"\d+\.\s*§", szoveg)),
            "dontes_elokeszitore_hivatkozik": "döntés megalapozás" in s or "döntés-előkészítő" in s,
            "honlapra_utal": "honlap" in s or "weboldal" in s,
            "pontos_link": (re.search(r"https?://\S+", szoveg) or [None])[0],
            "kezelot_megnevezi": None, "koltseg_ft": None, "vallalt_datum": _datum_szovegbol(szoveg) if fajta == "hosszabbitas" else None, "osszegzes": "Kulcsszavas besorolás (nincs API-kulcs)."}


def besorol(igenyles_szoveg: str, valasz_szoveg: str) -> dict:
    kulcs = os.environ.get("ANTHROPIC_API_KEY")
    if not kulcs:
        return _szabalyok(valasz_szoveg)
    r = httpx.post("https://api.anthropic.com/v1/messages", timeout=90,
                   headers={"x-api-key": kulcs, "anthropic-version": "2023-06-01"},
                   json={"model": os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5"), "max_tokens": 800,
                         "system": UTASITAS,
                         "messages": [{"role": "user", "content":
                                       f"<igenyles>\n{igenyles_szoveg[:6000]}\n</igenyles>\n<valasz>\n{valasz_szoveg[:12000]}\n</valasz>"}]})
    if r.status_code != 200:
        return _szabalyok(valasz_szoveg)
    szoveg = "".join(b.get("text", "") for b in r.json().get("content", []))
    try:
        adat = json.loads(re.sub(r"^```(json)?|```$", "", szoveg.strip(), flags=re.M))
    except json.JSONDecodeError:
        return _szabalyok(valasz_szoveg)
    if adat.get("fajta") not in FAJTAK:
        adat["fajta"] = "egyeb"
    return adat
