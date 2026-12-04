# SPDX-License-Identifier: EUPL-1.2
"""1. lépés: az önkormányzati rendeletek listájának letöltése a szentendre.hu-ról.

Kimenet: <adattár>/rendeletek/<év>.json – számmal, dátummal, címmel, Nextcloud-linkkel.
"""
import re
import sys

from bs4 import BeautifulSoup

from .common import ADATOK, http_get, log, read_json, setup_logging, write_json

# Évenkénti listaoldalak. Új év: egy sor ide.
FORRASOK = {
    2026: "https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/2026-os-rendeletek",
}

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


def run() -> dict:
    osszesito = {"uj": [], "modositott": [], "osszes": 0}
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
        write_json(path, tetelek)
        osszesito["osszes"] += len(tetelek)
    log.info("Rendeletek: %s db, új: %s, módosult: %s", osszesito["osszes"], osszesito["uj"], osszesito["modositott"])
    return osszesito


if __name__ == "__main__":
    setup_logging()
    try:
        run()
    except Exception as e:  # noqa: BLE001
        log.error("%s", e)
        sys.exit(1)
