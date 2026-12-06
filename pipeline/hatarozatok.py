# SPDX-License-Identifier: EUPL-1.2
"""1b. lépés: a képviselő-testületi határozatok listájának letöltése a szentendre.hu-ról.

Kimenet: <adattár>/hatarozatok/<év>.json – számmal, tárggyal, Nextcloud-linkkel.
A határozat dátuma a listán nem szerepel; a szövegből olvassuk ki az építéskor (epites.datum_szovegbol).
Ahol a város oldalán a link üres („#”), a határozat cím szerint akkor is kereshető, és jelezzük, hogy nincs dokumentum.
"""
import datetime
import re
import sys
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from .common import ADATOK, SITE_API, http_get, log, read_json, setup_logging, write_json
from .rendeletek import temak

FORRASOK = {
    2026: "https://szentendre.hu/varoshaza/onkormanyzat/hatarozatok/2026-os-hatarozatok",
}

CIM_RE = re.compile(r"^(\d+)/(\d{4})\.\s*(.+)$", re.S)


def parse(html: str, forras_url: str, ev: int) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    gyoker = soup.find("main") or soup
    tetelek: dict[str, dict] = {}
    aktualis = None
    for el in gyoker.find_all(["strong", "b", "a"]):
        if el.name in ("strong", "b"):
            szoveg = " ".join(el.get_text(" ").split())
            m = CIM_RE.match(szoveg)
            if not m or int(m.group(2)) != ev:
                continue
            sorszam, _, targy = m.groups()
            azon = f"hatarozat-{ev}-{int(sorszam):03d}"
            if azon in tetelek:  # ugyanaz a cím kétszer (pl. <p><strong>) – az elsőt tartjuk meg
                aktualis = tetelek[azon]
                continue
            aktualis = tetelek[azon] = {
                "id": azon, "tipus": "hatarozat", "szam": f"{sorszam}/{ev}", "datum": "",
                "cim": f"{sorszam}/{ev}. Kt. határozat – {targy.strip()}", "url": "", "mellekletek": [],
                "temak": temak(targy), "forras": forras_url, "ures_link": False,
            }
        elif aktualis is not None:
            href = el.get("href") or ""
            felirat = el.get_text(" ", strip=True).lower()
            if href.strip() == "#":
                aktualis["ures_link"] = True
            elif "nextcloud" in href:
                if "melléklet" in felirat:
                    aktualis["mellekletek"].append(href)
                elif not aktualis["url"]:
                    aktualis["url"] = href
    lista = sorted(tetelek.values(), key=lambda t: t["id"])
    for t in lista:
        t["ures_link"] = t["ures_link"] and not t["url"]
    return lista


def run() -> dict:
    osszesito = {"uj": [], "modositott": [], "osszes": 0, "link_nelkul": 0}
    for ev, url in FORRASOK.items():
        log.info("Határozatok letöltése: %s", url)
        tetelek = parse(http_get(url).text, url, ev)
        if not tetelek:
            raise RuntimeError(f"Egyetlen határozatot sem találtam itt: {url} – lehet, hogy megváltozott az oldal szerkezete.")
        path = ADATOK / "hatarozatok" / f"{ev}.json"
        regi = {t["id"]: t for t in read_json(path, [])}
        for t in tetelek:
            if t["id"] not in regi:
                osszesito["uj"].append(t["szam"])
            elif regi[t["id"]] != t:
                osszesito["modositott"].append(t["szam"])
        write_json(path, tetelek)
        osszesito["osszes"] += len(tetelek)
        osszesito["link_nelkul"] += sum(1 for t in tetelek if not t["url"])
    # Mikor néztük meg utoljára a város oldalát: az „üres link” jelzés ehhez a naphoz igaz.
    # Külön fájl, hogy a napi ellenőrzés ne számítson adatváltozásnak (meta.json „frissitve”).
    write_json(SITE_API / "ellenorzes.json", {
        "hatarozatok": datetime.datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat(),
        "hatarozatok_forras": list(FORRASOK.values()),
        "hatarozatok_link_nelkul": osszesito["link_nelkul"],
    } | {k: v for k, v in read_json(SITE_API / "ellenorzes.json", {}).items() if not k.startswith("hatarozatok")})
    log.info("Határozatok: %s db (link nélkül: %s), új: %s, módosult: %s", osszesito["osszes"],
             osszesito["link_nelkul"], len(osszesito["uj"]), len(osszesito["modositott"]))
    return osszesito


if __name__ == "__main__":
    setup_logging()
    try:
        run()
    except Exception as e:  # noqa: BLE001
        log.error("%s", e)
        sys.exit(1)
