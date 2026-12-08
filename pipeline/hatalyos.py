# SPDX-License-Identifier: EUPL-1.2
"""1d. lépés: a hatályos rendeletek listája (szentendre.hu) és egységes szerkezetű szövegük (Nemzeti Jogszabálytár).

Kimenet: <adattár>/hatalyos/hatalyos.json és <adattár>/szoveg/hatalyos-<év>-<szám>.txt
A Jogszabálytár mindig a ma hatályos, egységes szerkezetű szöveget adja; hetente egyszer töltjük le újra,
hogy a módosítások átvezetődjenek. Ahol a város nem a Jogszabálytárra, hanem a saját fájlmegosztójára linkel,
ott a szöveget a 2. lépés (szovegek.py) nyeri ki a PDF-ből.
"""
import datetime
import re
import sys

from bs4 import BeautifulSoup

from . import archiv
from .common import ADATOK, ellenorzes_rogzit, http_get, log, read_json, setup_logging, write_json
from .rendeletek import ROMAI, temak

FORRAS = "https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/hatalyos-rendeletek"
NJT = "https://njt.jog.gov.hu"
SZENTENDRE_KOD = "5Y420"  # Szentendre azonosítója a Jogszabálytár címeiben
UJRATOLTES_NAP = 7

ELI_RE = re.compile(r"or\.njt\.hu/eli/\d+/r/(\d{4})/(\d+)")
NJT_RE = re.compile(r"njt\.jog\.gov\.hu/jogszabaly/(\d{4})-(\d+)-SP-(\w+?)(?:\.\d+)?(?:[/?#]|$)")


def njt_cim(url: str) -> str:
    """Bármely Jogszabálytár-link → a ma hatályos szöveg címe (a régi időállapotra mutató „.0” végződés nélkül)."""
    if m := ELI_RE.search(url):
        return f"{NJT}/jogszabaly/{m.group(1)}-{m.group(2)}-SP-{SZENTENDRE_KOD}"
    if m := NJT_RE.search(url):
        return f"{NJT}/jogszabaly/{m.group(1)}-{m.group(2)}-SP-{m.group(3)}"
    return ""


CIM_LAZA_RE = re.compile(r"(\d+)/(\d{4})\.?\s*\(\s*([IVX]+)\.?\s*(\d+)\.?\s*\)")


def parse(html: str, forras_url: str = FORRAS) -> list[dict]:
    """Minden „Rendelet” gomb egy tétel; a címe az előtte álló félkövér sor.
    A régi rendeletek címe többféle („Önk. sz. rendelete”, szám nélküli terv), ezért lazán olvassuk."""
    soup = BeautifulSoup(html, "html.parser")
    gyoker = soup.find("main") or soup
    tetelek: dict[str, dict] = {}
    for link in gyoker.find_all("a", href=True):
        if not link.get_text(strip=True).lower().startswith("rendelet") or link["href"].startswith("/"):
            continue
        cim_el = link.find_previous(["strong", "b"])
        cim = " ".join(cim_el.get_text(" ").split()) if cim_el else ""
        if not cim:
            continue
        url = link["href"]
        m = CIM_LAZA_RE.search(cim)
        if m:
            sorszam, ev, ho, nap = m.groups()
            datum = f"{ev}-{ROMAI[ho]:02d}-{int(nap):02d}" if ho in ROMAI else ""
        elif (n := ELI_RE.search(url) or NJT_RE.search(url)):
            sorszam, ev, datum = n.group(2), n.group(1), ""
        else:
            sorszam, ev, datum = "", "", ""
        if sorszam:
            azon, szam = f"hatalyos-{ev}-{int(sorszam):02d}", f"{sorszam}/{ev}"
        else:  # szám nélküli dokumentum (pl. társulási terv): a link utolsó része azonosít
            azon, szam = "hatalyos-egyeb-" + re.sub(r"[^A-Za-z0-9]", "", url.rstrip("/").rsplit("/", 1)[-1])[:24], ""
        if azon in tetelek:
            continue
        tetelek[azon] = {
            "id": azon, "tipus": "hatalyos", "szam": szam, "datum": datum,
            "cim": cim, "url": url, "njt_url": njt_cim(url), "mellekletek": [],
            "temak": temak(cim), "forras": forras_url, "idoallapot": "",
        }
    return sorted(tetelek.values(), key=lambda t: t["id"])


def njt_szoveg(html: str) -> tuple[str, str, list[str]] | None:
    """A Jogszabálytár oldalából: (időállapot ÉÉÉÉ-HH-NN, szöveg lábjegyzetekkel, mellékletek PDF-linkjei)."""
    soup = BeautifulSoup(html, "html.parser")
    j = soup.find(id="jogszab")
    if j is None:
        return None
    for e in j.select(".changeVersionParent, script, style"):
        e.decompose()
    hataly = j.find(class_="hataly")
    m = re.search(r"(\d{4})\.\s*(\d{2})\.\s*(\d{2})", hataly.get_text(" ") if hataly else "")
    idoallapot = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
    mellekletek = []
    for a in j.select("a.resource_link[href]"):
        href = a["href"]
        mellekletek.append(href if href.startswith("http") else NJT + "/" + href.lstrip("/"))
    for e in j.select(".fnSup"):
        e.replace_with(f"[{e.get_text(strip=True)}]")
    labj = j.select(".footnote")
    if labj:
        labj[0].insert_before("\n\nLábjegyzetek\n")
    for e in j.find_all(["div", "p", "h1", "h2", "h3", "h4", "h5", "li", "br", "tr"]):
        e.insert_before("\n")
    szoveg = re.sub(r"[ \t ]+", " ", j.get_text(""))
    sorok = [s.strip() for s in szoveg.split("\n")]
    return idoallapot, "\n".join(s for s in sorok if s), mellekletek


def run(force: bool = False) -> dict:
    log.info("Hatályos rendeletek listája: %s", FORRAS)
    tetelek = parse(http_get(FORRAS).text)
    if not tetelek:
        raise RuntimeError(f"Egyetlen hatályos rendeletet sem találtam itt: {FORRAS}")
    (ADATOK / "szoveg").mkdir(parents=True, exist_ok=True)
    allapot_path = ADATOK / "hatalyos" / "_allapot.json"
    allapot = read_json(allapot_path, {})
    ma = datetime.date.today()
    eredmeny = {"osszes": len(tetelek), "letoltve": [], "hibas": [], "njt_nelkul": []}
    for t in tetelek:
        if not t["njt_url"]:
            eredmeny["njt_nelkul"].append(t["szam"])  # a városi fájlmegosztóra mutat: a 2. lépés dolgozza fel
            continue
        regi = allapot.get(t["id"], {})
        txt = ADATOK / "szoveg" / f"{t['id']}.txt"
        friss = regi.get("letoltve") and (ma - datetime.date.fromisoformat(regi["letoltve"])).days < UJRATOLTES_NAP
        if txt.exists() and friss and not force:
            t["idoallapot"], t["mellekletek"] = regi.get("idoallapot", ""), regi.get("mellekletek", [])
            continue
        try:
            valasz = http_get(t["njt_url"], timeout=90)
            archiv.ment(valasz.content, azonosito=t["id"], url=t["njt_url"], forras="Nemzeti Jogszabálytár")
            eredm = njt_szoveg(valasz.text)
        except Exception as e:  # noqa: BLE001
            log.warning("Jogszabálytár: nem tölthető le %s (%s)", t["szam"], e)
            eredmeny["hibas"].append(t["szam"])
            t["idoallapot"], t["mellekletek"] = regi.get("idoallapot", ""), regi.get("mellekletek", [])
            continue
        if not eredm or len(eredm[1]) < 200:
            log.warning("Jogszabálytár: nincs szöveg %s", t["szam"])
            eredmeny["hibas"].append(t["szam"])
            continue
        t["idoallapot"], szoveg, t["mellekletek"] = eredm
        txt.write_text(szoveg + "\n", encoding="utf-8")
        allapot[t["id"]] = {"letoltve": ma.isoformat(), "idoallapot": t["idoallapot"], "mellekletek": t["mellekletek"]}
        eredmeny["letoltve"].append(t["szam"])
    write_json(allapot_path, allapot)
    write_json(ADATOK / "hatalyos" / "hatalyos.json", tetelek)
    ellenorzes_rogzit("hatalyos", {"forras": FORRAS, "osszes": len(tetelek), "hibas": len(eredmeny["hibas"])})
    log.info("Hatályos rendeletek: %s db, letöltve: %s, hibás: %s, fájlmegosztón: %s", eredmeny["osszes"],
             len(eredmeny["letoltve"]), eredmeny["hibas"], eredmeny["njt_nelkul"])
    return eredmeny


if __name__ == "__main__":
    setup_logging()
    try:
        run(force="--force" in sys.argv)
    except Exception as e:  # noqa: BLE001
        log.error("%s", e)
        sys.exit(1)
