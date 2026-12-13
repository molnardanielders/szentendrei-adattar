# SPDX-License-Identifier: EUPL-1.2
"""Közterületnevek a város dokumentumaiban: kigyűjtés és feloldás (próbafutás).

A rendeletek, határozatok és a hatályos rendeletek szövegéből kigyűjti a közterület-neveket (nagybetűs névszavak +
közterület-jelleg, ragozva is: „a Bükkös parton”, „a Kossuth Lajos utcai”), és mindegyiket a névfeloldóval
(pipeline/nevfeloldas.py) a létező közterületekhez köti. A cél: megtudni, hány név nem egyezik pontosan, mennyit
javít a gép biztosan, és mennyi vár emberi döntésre – mielőtt a bizonytalanokat a /javitas oldalra tennénk.

Jogi dokumentumról van szó: a szöveget soha nem írjuk át. A jelentés: <adattár>/nevkereso/jelentes.json; ebből a
javaslatok (nem biztos, de van létező jelölt) a névfeloldó nyilvános jelentésébe és a /javitas oldalra kerülnek, az
ismeretlen nevek (sok köztük a más település címe és a szövegtöredék) nem. A dokumentumoldalak
(api/dokumentum_oldal.py) ugyanezekkel a szabályokkal jelölik a szövegben a nem pontos neveket.

Futtatás: python -m pipeline.nevkereso [--tipus rendelet,hatarozat,hatalyos] [--peldak 3]
"""
import collections
import json
import re
import sqlite3
import sys

from . import nevfeloldas
from .common import ADATOK, DB_PATH, write_json

NAGY = "A-ZÁÉÍÓÖŐÚÜŰ"
KIS = "a-záéíóöőúüű"
# jelleg → a ragozott alakjai (a kezdőbetű kis; csak ezek számítanak, hogy a „sorszám”, „közgyűlés”, „partner” ne)
RAGOK = {
    "utca": r"utc[aá](?:i|ban|ba|ból|n|ra|ról|t|ig|tól|hoz|nál|nak|k|kon|kban)?",
    "út": r"(?:út(?:on|i|ig|tól|ra|ról|hoz|nál|ba|ból|nak)?|utat|utak|utakon)",   # „útján” = valami által: nem
    "tér": r"(?:tér(?:en|i|re|ről|ig|től|hez|nél|nek)?|terén|terét|teret|tere)",
    "köz": r"köz(?:ben|i|be|ből|re|ről|ig|től|höz|nél|t)?",
    "sor": r"sor(?:on|i|ról|ig|tól|hoz|nál)?(?!\s+kerül)",   # „sorra” (egymás után), „sor kerül”: nem
    "fasor": r"fasor(?:on|i|ra|ról|ig|tól|hoz|nál|ban)?",
    "sétány": r"sétány(?:on|i|ra|ról|ig|tól|hoz|nál|t)?",
    "körút": r"körút(?:on|i|ra|ról|ig|tól|hoz|nál|ja|ját)?",
    "part": r"part(?:on|i|ra|ról|ig|tól|hoz|nál|ja|ján)?",
    "lépcső": r"lépcső(?:n|i|re|ről|höz|nél)?",
    "dűlő": r"dűlő(?:n|i|ben|re|ről|ig|től|höz|nél)?",
    "lakótelep": r"lakótelep(?:en|i|re|ről|ig|től|hez|nél)?",
    "liget": r"liget(?:ben|i|be|ből|re|ről|ig|től|hez|nél)?",
    "sánc": r"sánc(?:on|i|ra|ról|ig|tól|hoz|nál)?",
}
_SZO = rf"(?:Dr\.|Id\.|Ifj\.|[{NAGY}][{KIS}{NAGY}]*(?:-[{NAGY}{KIS}][{KIS}]*)?\.?)"
MINTA = re.compile(
    rf"(?<![\w{KIS}{NAGY}])((?:{_SZO}[ \t]*\n?[ \t]+|{_SZO}[ \t]*\n){{1,4}})(" + "|".join(f"(?P<{_k}>{_r})" for _k, _r in
                                                           [(f"j{i}", r) for i, r in enumerate(RAGOK.values())]) +
    rf")(?![\w{KIS}{NAGY}])")
JELLEG_SORREND = list(RAGOK)
# a név elejéről levágandó szavak (mondatkezdő névelő, helynév, megszólítás)
ELOTAG = {"a", "az", "egy", "és", "szentendre", "szentendrén", "szentendrei", "szentendre,", "város", "városi",
          "budapest", "pest", "megyei", "magyarország", "ingatlan", "ingatlanok", "hrsz", "hrsz.", "cím", "címe",
          "lakóhely", "székhely", "telephely", "helyszín", "helyrajzi", "számú", "valamint", "illetve", "továbbá"}


INTEZMENY = {"kft", "zrt", "bt", "nonprofit", "kepviselotestulet", "képviselőtestület", "képviselőtestületet",
             "bizottság", "bizottsága", "hivatal", "hivatala", "önkormányzat", "önkormányzata", "előterjesztés"}


def helyek(szoveg: str) -> list[tuple[int, int, str]]:
    """A szövegben említett közterületnevek helye és alapalakja: (kezdet, vég, „Bükkös part”). A kezdet a levágott
    előtagok (névelő, intézménynév) utáni első szó; a vég a jelleg ragos alakjának vége."""
    ki = []
    for m in MINTA.finditer(szoveg):
        szavak = list(re.finditer(r"\S+", m.group(1)))
        # mondatkezdő névelő, helynév, felsorolásjel („B”, „D I”) a név előtt
        while szavak and (szavak[0].group().lower().strip(",") in ELOTAG
                          or re.sub(r"\W", "", szavak[0].group()).lower() in INTEZMENY
                          or re.fullmatch(r"[A-Z]|[IVX]+|[A-ZÁÉÍÓÖŐÚÜŰ]{2,}\.?", szavak[0].group())):
            szavak = szavak[1:]
        if not szavak or any(re.sub(r"\W", "", w.group()).lower() in INTEZMENY for w in szavak):
            continue   # „Képviselő-testület sor”, „TDM Nonprofit Kft. sor”: szövegtöredék, nem közterület
        jelleg = next(JELLEG_SORREND[int(k[1:])] for k, v in m.groupdict().items() if v)
        ki.append((m.start(1) + szavak[0].start(), m.end(2), " ".join([w.group() for w in szavak] + [jelleg])))
    return ki


def kigyujt(szoveg: str) -> list[str]:
    """A szövegben említett közterületnevek, jelleggel, alapalakban („a Bükkös parton” → „Bükkös part”)."""
    return [n for _, _, n in helyek(szoveg)]


def dokumentum_feloldas(nevtar: "nevfeloldas.Nevtar", nev: str) -> "nevfeloldas.Feloldas":
    """A névfeloldó a jogi dokumentumok szigorúbb szabályaival."""
    fl = nevtar.felold(nev)
    # A név előtt álló szó gyakran nem a név része („Előterjesztés Fürj utca”, „Püspökmajor Radnóti Miklós
    # utca”, „Dunakorzó Kert utca”): ha a név az első szavai nélkül pontosan létezik, azt vesszük.
    if fl.mod != "pontos" and not fl.biztos:
        szavak = nev.split()
        for i in range(1, len(szavak) - 1):
            f2 = nevtar.felold(" ".join(szavak[i:]))
            if f2.mod == "pontos":
                return f2
    # Rövid név két betű eltéréssel a dokumentumokban szinte mindig egy másik szó, nem elütés („Jenő utca”, „Vár
    # utca”): nem javasoljuk.
    if fl.mod == "elires" and "2 betű" in fl.indok and len(re.sub(r"\W", "", nev)) < 12:
        return nevfeloldas.Feloldas(nev, None, "ismeretlen", False, "csak távoli hasonló név van", fl.jeloltek)
    # Jogi dokumentumban szigorúbban: környezet (körzet) nincs, és a szövegben más település címe is állhat
    # („Növény utca”, „Kornis utca”), ezért az elütés és a jellegcsere itt soha nem automatikus, csak javaslat.
    if fl.biztos and fl.mod in ("elires", "jelleg"):
        fl.biztos = False
        fl.indok += "; dokumentumban csak javaslat"
    return fl


def _cimek() -> dict[str, str]:
    """Dokumentumazonosító → cím az adatbázisból (a Javítás oldal „Hol szerepel” sorához)."""
    if not DB_PATH.exists():
        return {}
    with sqlite3.connect(DB_PATH) as con:
        return dict(con.execute("SELECT id, cim FROM dokumentum").fetchall())


def run(tipusok=("rendelet", "hatarozat", "hatalyos"), peldak: int = 3) -> dict:
    nevtar = nevfeloldas.Nevtar.betolt()
    emlites: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)  # név → dokumentum → db
    fajlok = 0
    for f in sorted((ADATOK / "szoveg").glob("*.txt")):
        if not f.stem.startswith(tuple(f"{t}-" for t in tipusok)):
            continue
        fajlok += 1
        for nev in kigyujt(f.read_text(encoding="utf-8", errors="replace")):
            emlites[nev][f.stem] += 1
    tetelek, mod_db = [], collections.Counter()
    for nev, doks in emlites.items():
        fl = dokumentum_feloldas(nevtar, nev)
        mod = fl.mod
        mod_db[(mod, fl.biztos)] += 1
        if mod == "pontos":
            continue
        tetelek.append({"eredeti": nev, "nev": fl.nev, "mod": fl.mod, "biztos": fl.biztos, "indok": fl.indok,
                        "jeloltek": fl.jeloltek, "dokumentumok": len(doks), "emlites": sum(doks.values()),
                        "pelda": [d for d, _ in doks.most_common(peldak)]})
    tetelek.sort(key=lambda t: (t["biztos"], -t["dokumentumok"], t["eredeti"]))
    cimek = _cimek()
    for t in tetelek:
        t["pelda_cim"] = [cimek.get(d, d) for d in t["pelda"]]
    osszes = {"fajl": fajlok, "egyedi_nev": len(emlites), "pontos": mod_db[("pontos", True)],
              "biztos_javitas": sum(v for (m, b), v in mod_db.items() if b and m != "pontos"),
              "javaslat": sum(v for (m, b), v in mod_db.items() if not b and m != "ismeretlen"),
              "ismeretlen": mod_db[("ismeretlen", False)]}
    write_json(ADATOK / "nevkereso" / "jelentes.json", {"osszesites": osszes, "tetelek": tetelek})
    return {"osszesites": osszes, "tetelek": tetelek}


if __name__ == "__main__":
    tip = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--tipus=")), "rendelet,hatarozat,hatalyos")
    e = run(tuple(tip.split(",")))
    print(json.dumps(e["osszesites"], ensure_ascii=False))
    for cim, felt in [("BIZTOS JAVÍTÁS", lambda t: t["biztos"]),
                      ("JAVASLAT (ember dönt)", lambda t: not t["biztos"] and t["mod"] != "ismeretlen"),
                      ("ISMERETLEN", lambda t: t["mod"] == "ismeretlen")]:
        lista = [t for t in e["tetelek"] if felt(t)]
        print(f"\n== {cim}: {len(lista)} név ==")
        for t in sorted(lista, key=lambda t: -t["dokumentumok"])[:60]:
            print(f"  {t['eredeti']!r:40} → {t['nev'] or '–':32} {t['dokumentumok']:4} dok  {t['indok']}"
                  + (f"  [{', '.join(t['jeloltek'][:3])}]" if t["jeloltek"] and not t["biztos"] else ""))
