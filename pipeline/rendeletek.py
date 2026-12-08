# SPDX-License-Identifier: EUPL-1.2
"""1. lépés: az önkormányzati rendeletek listájának letöltése a szentendre.hu-ról.

A tárgyév a szentendre.hu-ról jön (Nextcloud-linkekkel). A 2004–2025-ös évfolyamok a város régi honlapján
(archiv.szentendre.hu) vannak, évenként egy táblázatban: sorszám (link a .doc/.docx/.pdf fájlra), cím, mellékletek.
Ezeket hetente nézzük meg újra (évfolyamonként egy kérés); ha egy évfolyam üresen jön vissza, a korábbi adat marad.

Kimenet: <adattár>/rendeletek/<év>.json – számmal, dátummal, címmel, a dokumentum linkjével.
"""
import datetime
import re
import sys

from bs4 import BeautifulSoup

from .common import ADATOK, ellenorzes_rogzit, eltunteket_megtart, http_get, log, read_json, setup_logging, write_json

# Évenkénti listaoldalak. Új év: egy sor ide.
FORRASOK = {
    2026: "https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/2026-os-rendeletek",
}

ARCHIV_ALAP = ("https://archiv.szentendre.hu/varoshaza/hivatali-kozerdeku-adatok/tevekenysegre-mukodesre-vonatkozo-adatok/"
               "kepviselo-testuleti-ulesek/rendeletek-eves-bontasban/")
ARCHIV_EVEK = range(2004, 2026)
ARCHIV_SLUG = {2019: "2019-4"}  # a többi „<év>-2”
REGI_EVFOLYAM_NAP = 7

ROMAI = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12}
CIM_RE = re.compile(r"(\d+)/(\d{4})\.\s*\(\s*([IVX]+)\.\s*(\d+)\.\s*\)\s*önkormányzati rendelete\s+(.+)", re.S)

# Egyszerű témacímkék a kereséshez; bővíthető.
TEMAK = {
    "parkolás": ["várakozás", "parkol"],
    "költségvetés": ["költségvetés", "zárszámadás"],
    "építés": ["építési szabályzat", "településrendez", "telepítési tanulmányterv"],
    "szociális": ["szociális", "gyermekjóléti", "térítési díj"],
    "anyakönyv": ["anyakönyv"],
    "vagyon": ["vagyon"],
    "környezet": ["zöldfelület", "természeti", "szennyvíz"],
    "közszolgáltatás": ["távhő", "közszolgáltatás", "szennyvíz"],
    "elismerés": ["elismerés"],
    "tiszteletdíj": ["tiszteletdíj"],
    "illetmény": ["köztisztviselő", "illetmény"],
    "közrend": ["közösségi együttélés"],
    "közbeszerzés": ["közbeszerz", "beszerzés"],
    "ingatlan": ["hrsz", "ingatlan", "bérbeadás", "elidegenít", "cserelakás", "lakás"],
    "egészségügy": ["orvos", "praxis", "egészség", "rendelő"],
    "oktatás": ["óvoda", "iskola", "tanév", "bölcsőde"],
    "kultúra": ["könyvtár", "múzeum", "kulturális", "művészet"],
    "turizmus": ["turiszt", "látogatóközpont"],
    "sport": ["sport", "uszoda", "aquapalace"],
    "cégek": ["kft.", "korlátolt felelősségű", "ügyvezető", "nonprofit"],
    "pályázat": ["pályázat", "program", "támogatás"],
    "képviselő-testület": ["interpelláció", "szervezeti és működési", "bizottság"],
}


def temak(cim: str) -> list[str]:
    c = cim.lower()
    return sorted({t for t, kulcsok in TEMAK.items() if any(k in c for k in kulcsok)})


def parse(html: str, forras_url: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    tetelek = []
    for el in soup.find_all(["strong", "b"]):
        szoveg = " ".join(el.get_text(" ").split())
        m = CIM_RE.search(szoveg)
        if not m:
            continue
        sorszam, ev, ho, nap, _ = m.groups()
        # A rendelethez tartozó linkek: a következő rendeletcímig minden Nextcloud-hivatkozás.
        linkek = []
        for nxt in el.find_all_next():
            if nxt.name in ("strong", "b") and nxt is not el and CIM_RE.search(" ".join(nxt.get_text(" ").split())):
                break
            if nxt.name == "a" and "nextcloud" in (nxt.get("href") or ""):
                linkek.append((nxt.get_text(" ").strip().lower(), nxt["href"]))
        if not linkek:
            log.warning("Nincs dokumentumlink: %s", szoveg[:80])
        fo = next((h for t, h in linkek if "melléklet" not in t), linkek[0][1] if linkek else "")
        mellekletek = [h for t, h in linkek if "melléklet" in t]
        tetelek.append({
            "id": f"rendelet-{ev}-{int(sorszam):02d}",
            "tipus": "rendelet",
            "szam": f"{sorszam}/{ev}",
            "datum": f"{ev}-{ROMAI[ho]:02d}-{int(nap):02d}",
            "cim": szoveg,
            "url": fo,
            "mellekletek": mellekletek,
            "temak": temak(szoveg),
            "forras": forras_url,
        })
    # Ugyanaz a rendelet ne kerüljön be kétszer (pl. ha egy cím két <strong>-ban is szerepel).
    egyedi = {t["id"]: t for t in tetelek}
    return sorted(egyedi.values(), key=lambda t: t["id"])


def archiv_url(ev: int) -> str:
    return f"{ARCHIV_ALAP}{ARCHIV_SLUG.get(ev, f'{ev}-2')}/"


def parse_archiv(html: str, forras_url: str, ev: int) -> list[dict]:
    """A régi honlap évfolyam-táblázata: soronként sorszám (link a rendeletre), cím, esetleg „melléklet” linkek."""
    tartalom = BeautifulSoup(html, "html.parser").select_one("div.entry-content")
    if tartalom is None:
        return []
    tetelek = {}
    for tr in tartalom.find_all("tr"):
        cellak = tr.find_all("td")
        if not cellak:
            continue
        cim = " ".join(" ".join(c.get_text(" ") for c in cellak[1:]).split())
        m = re.search(r"(\d{1,3})\s*/\s*(\d{4})", cellak[0].get_text(" "))
        if m and int(m.group(2)) != ev:  # elírás a sorszámban (pl. „11/20103.”): a címből vesszük
            m = re.search(rf"(\d{{1,3}})/({ev})\.\s*\(", cim)
        if not m or cim.upper() == "ÜRES":  # „ÜRES”: kihagyott sorszám
            continue
        sorszam = int(m.group(1))
        cim = re.sub(r"\s*\bmelléklet(ek)?\b\s*$", "", cim, flags=re.I).strip() or f"{sorszam}/{ev}. rendelet"
        d = re.search(rf"{sorszam}\s*/\s*{ev}\.?\s*\(\s*([IVX]+)\.?\s*(\d{{1,2}})\.?\s*\)", cim)
        datum = f"{ev}-{ROMAI[d.group(1)]:02d}-{int(d.group(2)):02d}" if d and d.group(1) in ROMAI else ""
        linkek = [a["href"].strip() for a in tr.find_all("a", href=True) if a["href"].strip().startswith("http")]
        elso = [a["href"].strip() for a in cellak[0].find_all("a", href=True)]
        fo = elso[0] if elso else (linkek[0] if linkek else "")
        tetelek.setdefault(sorszam, {
            "id": f"rendelet-{ev}-{sorszam:02d}", "tipus": "rendelet", "szam": f"{sorszam}/{ev}", "datum": datum,
            "cim": cim, "url": fo, "mellekletek": [u for u in linkek if u != fo], "temak": temak(cim),
            "forras": forras_url,
        })
    return [tetelek[k] for k in sorted(tetelek)]


def run_archiv(minden: bool = False) -> dict:
    """A 2004–2025-ös évfolyamok a régi honlapról; hetente (minden=True: most mindet)."""
    osszesito = {"uj": [], "modositott": [], "osszes": 0, "kihagyva": 0, "ures": [], "eltunt": []}
    allapot_ut = ADATOK / "rendeletek" / "_allapot.json"
    allapot = read_json(allapot_ut, {})
    ma = datetime.date.today()
    for ev in ARCHIV_EVEK:
        path = ADATOK / "rendeletek" / f"{ev}.json"
        utolso = allapot.get(str(ev), {}).get("ellenorizve")
        if not minden and path.exists() and utolso and (ma - datetime.date.fromisoformat(utolso)).days < REGI_EVFOLYAM_NAP:
            osszesito["kihagyva"] += 1
            osszesito["osszes"] += len(read_json(path, []))
            continue
        url = archiv_url(ev)
        try:
            tetelek = parse_archiv(http_get(url).text, url, ev)
        except Exception as e:  # noqa: BLE001
            log.warning("Rendeletek %s: a régi honlap nem érhető el (%s) – a korábbi adat marad.", ev, e)
            tetelek = []
        if not tetelek:
            osszesito["ures"].append(ev)
            osszesito["osszes"] += len(read_json(path, []))
            continue
        regi = {t["id"]: t for t in read_json(path, [])}
        osszesito["uj"] += [t["szam"] for t in tetelek if t["id"] not in regi]
        osszesito["modositott"] += [t["szam"] for t in tetelek if t["id"] in regi and regi[t["id"]] != t]
        tetelek, eltunt = eltunteket_megtart(list(regi.values()), tetelek, ma.isoformat())
        osszesito["eltunt"] += eltunt
        write_json(path, tetelek)
        allapot[str(ev)] = {"ellenorizve": ma.isoformat(), "tetelek": len(tetelek)}
        osszesito["osszes"] += len(tetelek)
    write_json(allapot_ut, allapot)
    osszesito["uj"], osszesito["modositott"] = osszesito["uj"][:50], osszesito["modositott"][:50]
    osszesito["eltunt_db"], osszesito["eltunt"] = len(osszesito["eltunt"]), osszesito["eltunt"][:50]
    return osszesito


def run(minden: bool = False) -> dict:
    osszesito = {"uj": [], "modositott": [], "osszes": 0, "eltunt": []}
    ma = datetime.date.today().isoformat()
    for ev, url in FORRASOK.items():
        log.info("Rendeletek letöltése: %s", url)
        tetelek = parse(http_get(url).text, url)
        if not tetelek:
            # Ha a város átalakítja az oldalt, inkább álljunk meg, mint hogy kiürítsük az adattárat.
            raise RuntimeError(f"Egyetlen rendeletet sem találtam itt: {url} – lehet, hogy megváltozott az oldal szerkezete.")
        path = ADATOK / "rendeletek" / f"{ev}.json"
        regi = {t["id"]: t for t in read_json(path, [])}
        for t in tetelek:
            if t["id"] not in regi:
                osszesito["uj"].append(t["szam"])
            elif regi[t["id"]] != t:
                osszesito["modositott"].append(t["szam"])
        tetelek, eltunt = eltunteket_megtart(list(regi.values()), tetelek, ma)
        osszesito["eltunt"] += eltunt
        write_json(path, tetelek)
        osszesito["osszes"] += len(tetelek)
    log.info("Rendeletek: %s db, új: %s, módosult: %s", osszesito["osszes"], osszesito["uj"], osszesito["modositott"])
    osszesito["archiv"] = run_archiv(minden)
    a = osszesito["archiv"]
    log.info("Rendeletek (régi honlap, 2004–2025): %s db, új %s, módosult %s, kihagyva %s évfolyam, üres: %s",
             a["osszes"], len(a["uj"]), len(a["modositott"]), a["kihagyva"], a["ures"])
    ellenorzes_rogzit("rendeletek", {"forras": FORRASOK[max(FORRASOK)], "osszes": osszesito["osszes"] + a["osszes"],
                                     "regi_honlap": ARCHIV_ALAP, "regi_honlap_ures": a["ures"]})
    return osszesito


if __name__ == "__main__":
    setup_logging()
    try:
        run()
    except Exception as e:  # noqa: BLE001
        log.error("%s", e)
        sys.exit(1)
