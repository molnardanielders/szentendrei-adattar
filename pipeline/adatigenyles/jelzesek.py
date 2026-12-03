# SPDX-License-Identifier: EUPL-1.2
"""Jelzések: visszatartás és rossz minőségű átadás. Pontozás tényekből; a küszöb fölött az igénylés „fontos”.

A jelzés nem vád: azt rögzíti, ami ténylegesen történt, hogy ember dönthessen a továbbiakról.
"""
FONTOS_KUSZOB = 5

# fajta -> (pont, magyarázat)
VISSZATARTAS = {
    "hatarido_tullepes": (3, "A törvényi határidő válasz nélkül eltelt."),
    "hosszabbitas": (1, "A hivatal élt a 15 napos hosszabbítással."),
    "elutasitas": (2, "Az igénylést részben vagy egészben elutasították."),
    "elutasitas_jogalap_nelkul": (3, "Az elutasítás nem jelöl meg jogalapot."),
    "dontes_elokeszito_dontes_utan": (3, "Döntés-előkészítő jellegre hivatkoztak, pedig a döntés már megszületett."),
    "nem_kezeli_megnevezes_nelkul": (2, "Azt írták, nem ők kezelik az adatot, de nem nevezték meg, ki."),
    "honlap_link_nelkul": (1, "A honlapra utaltak pontos hivatkozás nélkül."),
    "koltsegterites": (2, "Költségtérítést állapítottak meg."),
    "hianyzo_pontok": (1, "A válasz nem tért ki minden pontra."),
    "ismetelt_pontositas": (2, "Többször kértek pontosítást ugyanarra az igénylésre."),
}


def besorolasbol(elemzes: dict, korabbi_pontositasok: int, dontes_megszuletett: bool) -> list[tuple[str, int, str]]:
    j = []
    f = elemzes.get("fajta")
    if f == "hosszabbitas":
        j.append("hosszabbitas")
    if f in ("elutasitas", "reszleges") and elemzes.get("elutasitott_pontok") or f == "elutasitas":
        j.append("elutasitas")
        if not elemzes.get("jogalap_megjelolve"):
            j.append("elutasitas_jogalap_nelkul")
    if elemzes.get("dontes_elokeszitore_hivatkozik") and dontes_megszuletett:
        j.append("dontes_elokeszito_dontes_utan")
    if f == "nem_kezeli" and elemzes.get("kezelot_megnevezi") is False:
        j.append("nem_kezeli_megnevezes_nelkul")
    if elemzes.get("honlapra_utal") and not elemzes.get("pontos_link"):
        j.append("honlap_link_nelkul")
    if f == "koltsegterites":
        j.append("koltsegterites")
    if elemzes.get("hianyzo_pontok"):
        j.append("hianyzo_pontok")
    if f == "pontositas_kerese" and korabbi_pontositasok >= 1:
        j.append("ismetelt_pontositas")
    return [(k, *VISSZATARTAS[k]) for k in j]


def osszpont(con, igenyles: str) -> int:
    return con.execute("SELECT COALESCE(SUM(pont),0) FROM jelzes WHERE igenyles=?", (igenyles,)).fetchone()[0]


def rogzit(con, igenyles: str, fajta: str, pont: int, ok: str, most: str) -> None:
    con.execute("INSERT INTO jelzes VALUES (?,?,?,?,?)", (igenyles, most, fajta, pont, ok))
    if osszpont(con, igenyles) >= FONTOS_KUSZOB:
        con.execute("UPDATE igenyles SET fontos=1 WHERE id=?", (igenyles,))
