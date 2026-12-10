# SPDX-License-Identifier: EUPL-1.2
"""A MOHU szentendrei hulladéknaptárának (PDF) kiolvasása és gépi ellenőrzése.

A PDF két részből áll:
  - VEGYES KÖRZETEK: a kommunális hulladék gyűjtési napja (hétfő–péntek), mindegyik mellett az utcák „ - ” jellel
    elválasztva (a 2027-es naptártól; a 2026-osban ez csak térképen volt);
  - SZELEKTÍV KÖRZETEK: körzetenként („Szentendre (Hétfő) H1; H3 …utcák…”) egy „szelektív” és egy „zöldhulladék”
    sor, havonként a gyűjtési napokkal.

A táblázat oszlopait a szavak helyzete (pdftotext -bbox) alapján rendeljük a hónapokhoz: egy üres havi cella így
nem csúsztatja el a következő hónapokat. Az eredményt az ellenőrzes() vizsgálja; csak hibátlan naptár kerülhet
használatba (pipeline/hulladek_figyelo.py). Kézzel: python -m pipeline.hulladeknaptar_kinyero <pdf> <év>
"""
import datetime
import html
import re
import subprocess
import sys
from pathlib import Path

HONAPOK = ["Január", "Február", "Március", "Április", "Május", "Június", "Július", "Augusztus", "Szeptember",
           "Október", "November", "December"]
NAPOK = ["Hétfő", "Kedd", "Szerda", "Csütörtök", "Péntek"]
_SZO = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>')
_ROVIDITES = [(r"\bu\.(?=\s|$|,|\))", "utca"), (r"\bstny\.", "sétány"), (r"\bltp\.", "lakótelep"),
              (r"\bkrt\.", "körút")]
_UTCATIPUS = {"utca", "út", "köz", "tér", "sétány", "sor", "körút", "lakótelep", "part", "dűlő", "u"}


class KiolvasasiHiba(Exception):
    """A PDF szerkezete nem a megszokott: a naptárt ember nézze át."""


def _szavak(pdf: Path, oldal: int) -> list[tuple[float, float, float, float, str]]:
    ki = subprocess.run(["pdftotext", "-bbox", "-f", str(oldal), "-l", str(oldal), str(pdf), "-"],
                        capture_output=True, text=True, check=True).stdout
    return [(float(a), float(b), float(c), float(d), html.unescape(e)) for a, b, c, d, e in _SZO.findall(ki)]


def _oldalszam(pdf: Path) -> int:
    ki = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    return int(re.search(r"Pages:\s+(\d+)", ki).group(1))


def _kibont(nev: str) -> str:
    for minta, csere in _ROVIDITES:
        nev = re.sub(minta, csere, nev)
    return re.sub(r"\s+", " ", nev).strip(" ,.-")


def _darabol(szoveg: str, jel: str) -> list[str]:
    """Felosztás a jelnél, de zárójelen belül nem (pl. „Barackos út (Szüret utca - Cseresznyés között)”)."""
    reszek, akt, mely = [], "", 0
    i = 0
    while i < len(szoveg):
        c = szoveg[i]
        mely += (c == "(") - (c == ")")
        if mely == 0 and szoveg.startswith(jel, i):
            reszek.append(akt)
            akt = ""
            i += len(jel)
            continue
        akt += c
        i += 1
    reszek.append(akt)
    ki = []
    for r in (_kibont(x) for x in reszek):
        if r and r.lower() not in _UTCATIPUS:
            ki.append(r)
    return ki


# --- vegyes (kommunális) körzetek ------------------------------------------------------------------------------------

def vegyes(pdf: Path) -> dict[str, list[str]]:
    """{nap: [utcák]} a VEGYES KÖRZETEK oldalakról. A nap neve a bal oldali oszlopban áll, az utcák jobbra."""
    napok: dict[str, list[str]] = {}
    for oldal in range(1, _oldalszam(pdf) + 1):
        szavak = _szavak(pdf, oldal)
        if not any(s[4] == "VEGYES" for s in szavak):
            continue
        cimkek = sorted((s for s in szavak if s[4] in NAPOK and s[0] < 80), key=lambda s: s[1])
        if not cimkek:
            continue
        # az utcák a címkék oszlopa után kezdődnek; a táblázat a „Vegyes hulladék gyűjtési napok” sor előtt ér véget
        fej = max((s[3] for s in szavak if s[4] in ("UTCA", "KOMMUNÁLIS")), default=0)
        also = min((s[1] for s in szavak if s[4] in ("Vegyes", "Kérjük,", "Szolgáltató") and s[1] > cimkek[0][1]),
                   default=10 ** 6)
        bal = max(s[2] for s in cimkek) + 4
        sorok: dict[float, list] = {}
        for s in szavak:
            if s[0] >= bal and fej < s[1] < also:
                sorok.setdefault(round(s[1], 0), []).append(s)
        sorrend = sorted(sorok)
        # a sorok csoportokba: két sor közti nagy hézag = új nap; a csoportot a hozzá legközelebbi címke nevezi meg
        csoportok, akt, elozo = [], [], None
        for y in sorrend:
            if elozo is not None and y - elozo > 14:
                csoportok.append(akt)
                akt = []
            akt.append(y)
            elozo = y
        if akt:
            csoportok.append(akt)
        for cs in csoportok:
            kozep = (cs[0] + cs[-1]) / 2
            cimke = min(cimkek, key=lambda c: abs(c[1] - kozep))
            if not (cs[0] - 20 <= cimke[1] <= cs[-1] + 20):
                raise KiolvasasiHiba(f"{oldal}. oldal: egy utcacsoporthoz nem tartozik nap (y={cs[0]:.0f})")
            szoveg = " ".join(" ".join(s[4] for s in sorted(sorok[y], key=lambda s: s[0])) for y in cs)
            napok.setdefault(cimke[4], []).extend(_darabol(szoveg, " - "))
    return napok


# --- szelektív és zöldhulladék körzetek --------------------------------------------------------------------------------

def _datumok(szavak, sor_y: float, bal: float, oszlopok: list[float]) -> list[list[int]]:
    """Egy sor havi dátumai. Egy cella szavai összetartoznak („2, 16, 30”: a vessző után ugyanaz a cella folytatódik),
    és a cellát a közepe alapján rendeljük a hónaphoz; így egy széles cella vége sem csúszik át a szomszéd hónapba."""
    honapok: list[list[int]] = [[] for _ in range(12)]
    sor = sorted((s for s in szavak if abs(s[1] - sor_y) < 3 and s[0] > bal and re.search(r"\d", s[4])),
                 key=lambda s: s[0])
    cellak, akt = [], []
    for s in sor:
        akt.append(s)
        if not s[4].rstrip().endswith(","):
            cellak.append(akt)
            akt = []
    if akt:
        cellak.append(akt)
    for c in cellak:
        kozep = (c[0][0] + c[-1][2]) / 2
        i = min(range(12), key=lambda k: abs(oszlopok[k] - kozep))
        if honapok[i]:
            raise KiolvasasiHiba(f"két cella ugyanabba a hónapba esne ({HONAPOK[i]}): a táblázat szerkezete más")
        honapok[i] = sorted({int(n) for s in c for n in re.findall(r"\d+", s[4])})
    return honapok


def szelektiv(pdf: Path) -> list[dict]:
    """[{korzet, nap, utcak, szelektiv: [[nap, …] × 12], zold: [[…] × 12]}] a SZELEKTÍV KÖRZETEK oldalakról."""
    korzetek: list[dict] = []
    minta = None  # (a hónaposzlopok közepe, a „szelektív” címke x-e) az utolsó fejléces oldalról
    for oldal in range(1, _oldalszam(pdf) + 1):
        szavak = _szavak(pdf, oldal)
        cimkek = [s for s in szavak if s[4] in ("szelektív", "zöldhulladék")]
        if not cimkek or not {"SZELEKTÍV", "KÖRZETEK"} <= {s[4] for s in szavak}:
            continue  # csak a „SZELEKTÍV KÖRZETEK” oldalak (az első oldal leírása is említi a szót)
        tipus_x = min(s[0] for s in cimkek) - 2          # a bal oldali utcaszöveg ettől balra van
        fejlec = {s[4]: s for s in szavak if s[4] in HONAPOK}
        if len(fejlec) == 12:
            oszlopok = [(fejlec[h][0] + fejlec[h][2]) / 2 for h in HONAPOK]
            minta = (oszlopok, tipus_x)
            fej_y = max(s[3] for s in fejlec.values())
        elif minta:  # folytatólagos oldal fejléc nélkül: az előző oszlopai, a táblázat eltolásával igazítva
            oszlopok = [x + tipus_x - minta[1] for x in minta[0]]
            fej_y = max((s[3] for s in szavak if s[4] == "KÖRZETEK"), default=0)
        else:
            raise KiolvasasiHiba(f"{oldal}. oldal: a táblázatnak nincs hónapfejléce")
        # a táblázat alatti lábléc (gyűjtési napok, elérhetőség) már nem tartozik a körzetekhez
        lab = min((s[1] for s in szavak if s[4] in ("Szelektív", "Szolgáltató") and s[1] > fej_y), default=10 ** 6)
        kezdok = sorted((s for s in szavak if s[4] == "Szentendre" and s[0] < tipus_x and fej_y < s[1] < lab),
                        key=lambda s: s[1])
        for i, k in enumerate(kezdok):
            y_ig = kezdok[i + 1][1] if i + 1 < len(kezdok) else lab
            blokk = sorted((s for s in szavak if s[0] < tipus_x and k[1] - 1 <= s[1] < y_ig - 1),
                           key=lambda s: (round(s[1]), s[0]))
            szoveg = " ".join(s[4] for s in blokk)
            m = re.match(r"Szentendre \((\w+)\)\s+((?:[A-ZÁÉÍÓÖŐÚÜŰ]+\d+;?\s*)+)(.*)", szoveg, re.S)
            if not m:
                raise KiolvasasiHiba(f"{oldal}. oldal: nem értelmezhető körzetfejléc: {szoveg[:60]!r}")
            kodok = re.findall(r"[A-ZÁÉÍÓÖŐÚÜŰ]+\d+", m.group(2))
            sorai = {c[4]: c for c in cimkek if k[1] - 1 <= c[1] < y_ig - 1}
            if set(sorai) != {"szelektív", "zöldhulladék"}:
                raise KiolvasasiHiba(f"{oldal}. oldal, {'/'.join(kodok)}: hiányzik a szelektív vagy a zöldhulladék sor")
            korzetek.append({
                "korzet": "/".join(kodok), "nap": m.group(1),
                "szelektiv": _datumok(szavak, sorai["szelektív"][1], sorai["szelektív"][2], oszlopok),
                "zold": _datumok(szavak, sorai["zöldhulladék"][1], sorai["zöldhulladék"][2], oszlopok),
                "utcak": _darabol(m.group(3), ","),
            })
    return korzetek


# --- ellenőrzés ---------------------------------------------------------------------------------------------------------

def ellenorzes(adat: dict, elozo: dict | None = None) -> list[str]:
    """A kiolvasott naptár hibái (üres lista: használható). A hiba nem kerül csendben használatba: riasztás lesz belőle."""
    hibak = []
    ev = adat["ev"]
    korzetek = adat.get("korzetek", [])
    if len(korzetek) < 2:
        hibak.append(f"csak {len(korzetek)} szelektív körzet")
    for k in korzetek:
        nev = f"{k['korzet']} ({k['nap']})"
        if k["nap"] not in NAPOK:
            hibak.append(f"{nev}: ismeretlen gyűjtési nap")
            continue
        het = NAPOK.index(k["nap"])
        if len(k["utcak"]) < 10:
            hibak.append(f"{nev}: csak {len(k['utcak'])} utca")
        for fajta in ("szelektiv", "zold"):
            if len(k[fajta]) != 12:
                hibak.append(f"{nev}, {fajta}: nem 12 hónap")
                continue
            for h, napok in enumerate(k[fajta]):
                if fajta == "szelektiv" and not napok:
                    hibak.append(f"{nev}: {HONAPOK[h].lower()}ban nincs szelektív gyűjtés")
                for n in napok:
                    try:
                        d = datetime.date(ev, h + 1, n)
                    except ValueError:
                        hibak.append(f"{nev}, {fajta}: nem létező dátum ({h + 1}. hó {n}.)")
                        continue
                    # január–februárban a fenyőfagyűjtés más hétköznapra is eshet
                    if d.weekday() != het and not (fajta == "zold" and h < 2):
                        hibak.append(f"{nev}, {fajta}: {d.isoformat()} nem {k['nap'].lower()}")
    napok = adat.get("vegyes", {}).get("napok", {})
    if napok and sum(len(v) for v in napok.values()) < 100:
        hibak.append("a kommunális utcalisták gyanúsan rövidek")
    if elozo:
        if len(korzetek) != len(elozo.get("korzetek", [])):
            hibak.append(f"a szelektív körzetek száma változott: {len(elozo.get('korzetek', []))} → {len(korzetek)}")
        regi = {u for k in elozo.get("korzetek", []) for u in k["utcak"]}
        uj = {u for k in korzetek for u in k["utcak"]}
        if regi and len(uj) < 0.8 * len(regi):
            hibak.append(f"az utcák száma erősen csökkent: {len(regi)} → {len(uj)}")
    return hibak


def kinyer(pdf: Path, ev: int, forras: str, elozo: dict | None = None) -> dict:
    """A naptár adatfájlja (a hulladeknaptar-szentendre-<év>.json szerkezetében). Az általános tudnivalók az előző
    évből jönnek, mert a PDF-ben csak részben vannak benne; ezek megváltozását a szúrópróba veszi észre."""
    napok = vegyes(pdf)
    adat = {
        "leiras": f"Szentendre {ev}. évi hulladéknaptára: a szelektív és zöldhulladék-gyűjtés körzetei, napjai és utcái, "
                  "valamint a kommunális hulladék utcánkénti gyűjtési napja.",
        "ev": ev,
        "szolgaltato": (elozo or {}).get("szolgaltato", "MOHU Budapest Zrt."),
        "forras": forras,
        "forras_oldal": (elozo or {}).get("forras_oldal", "https://mohubudapest.hu/szentendre"),
        "kinyerve": datetime.date.today().isoformat(),
        "kinyerve_gepi": True,
        "megjegyzes": ["Gépi kiolvasás a PDF-ből (pipeline/hulladeknaptar_kinyero.py); az utcanevek a forrás írásmódjával, "
                       "a rövidítések (u., stny.) kibontva."],
        "altalanos": dict((elozo or {}).get("altalanos", {})),
        "korzetek": szelektiv(pdf),
    }
    if napok:
        adat["vegyes"] = {"forras": forras, "forras_leiras": f"a szolgáltató {ev}. évi naptára szerint",
                          "megjegyzes": f"A kommunális (vegyes) hulladék utcánkénti gyűjtési napja a {ev}. évi naptárból. "
                                        "Ha egy utca több napnál szerepel, az utcaszakaszonként eltérhet.",
                          "napok": napok}
        adat["altalanos"]["vegyes"] = f"A kommunális (vegyes) hulladék utcánkénti gyűjtési napja a szolgáltató {ev}. évi naptárából."
    elif elozo and elozo.get("vegyes"):
        adat["vegyes"] = elozo["vegyes"]  # a PDF-ben nincs utcalista: marad az előző, a saját forrásmegjelölésével
    return adat


if __name__ == "__main__":
    import json
    a = kinyer(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else sys.argv[1])
    print(json.dumps(a, ensure_ascii=False, indent=1))
    print("\n".join(ellenorzes(a)) or "Ellenőrzés: nincs hiba.", file=sys.stderr)
