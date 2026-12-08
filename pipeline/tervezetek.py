# SPDX-License-Identifier: EUPL-1.2
"""1c. lépés: a társadalmi vitára bocsátott rendelettervezetek a szentendre.hu-ról.

Kimenet: <adattár>/tervezetek/tervezetek.json – a tervezet tárgya, az ülés napja, a véleményezési határidő,
a vélemények címzettje és a tervezet dokumentuma. A város oldaláról lekerülő tervezeteket megtartjuk
(„lezárult”), így látszik az előzmény is.
"""
import datetime
import json
import re
import sys
import unicodedata

from bs4 import BeautifulSoup

from .common import ADATOK, ellenorzes_rogzit, http_get, log, read_json, setup_logging, write_json
from .rendeletek import temak

FORRAS = "https://szentendre.hu/varoshaza/onkormanyzat/rendeletek/tarsadalmi-vitara-bocsatott-rendelettervezetek"

HONAPOK = {h: i for i, h in enumerate(["január", "február", "március", "április", "május", "június", "július",
                                       "augusztus", "szeptember", "október", "november", "december"], 1)}
DATUM_RE = re.compile(r"(\d{4})\.\s*(" + "|".join(HONAPOK) + r")\s+(\d{1,2})")
IDO_RE = re.compile(r"(\d{1,2})[:.](\d{2})\s*óráig")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def datum(szoveg: str) -> str:
    m = DATUM_RE.search(szoveg or "")
    return f"{m.group(1)}-{HONAPOK[m.group(2)]:02d}-{int(m.group(3)):02d}" if m else ""


def hatarido(szoveg: str) -> str:
    """„2026. november 23-án, 12:00 óráig” → 2026-11-23T12:00 (budapesti idő); óra nélkül a nap vége."""
    nap = datum(szoveg)
    if not nap:
        return ""
    m = IDO_RE.search(szoveg)
    return f"{nap}T{int(m.group(1)):02d}:{m.group(2)}" if m else f"{nap}T23:59"


def fajlok_a_payloadbol(html: str) -> dict[str, str]:
    """A letöltő gombok címe → a fájl URL-je. Az oldal (Nuxt) a linket csak a beágyazott adatban tartja."""
    talalat = {}
    for m in re.finditer(r'"(https?:[^"]+)","([^"]{3,400})"', html):
        try:
            url, cim = json.loads(f'"{m.group(1)}"'), json.loads(f'"{m.group(2)}"')
        except json.JSONDecodeError:
            continue
        talalat.setdefault(" ".join(cim.split()), url)
    return talalat


def parse(html: str, forras_url: str = FORRAS) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    gyoker = soup.find("main") or soup
    fajlok = fajlok_a_payloadbol(html)
    tetelek = []
    for blokk in gyoker.select("div.wysiwyg-content"):
        cim_el = blokk.find("h2")
        if not cim_el or "tervezet" not in cim_el.get_text().lower():
            continue
        cim = " ".join(cim_el.get_text(" ").split())
        bekezdesek = [" ".join(p.get_text(" ").split()) for p in blokk.find_all("p")]
        leiras = bekezdesek[0] if bekezdesek else ""
        hat_szoveg = next((b for b in bekezdesek if "óráig" in b or "véleményeket" in b), "")
        email = next((m.group(0) for p in blokk.find_all("a", href=True)
                      for m in [EMAIL_RE.search(p["href"])] if m), "")
        # A dokumentum a blokkot követő „download_file” szakaszban van.
        dok_cim, url = "", ""
        kovetkezo = blokk.find_parent("div", attrs={"data-type": True})
        kovetkezo = kovetkezo.find_next_sibling("div", attrs={"data-type": "download_file"}) if kovetkezo else None
        if kovetkezo:
            nev = kovetkezo.select_one("span.font-bold")
            dok_cim = " ".join(nev.get_text(" ").split()) if nev else ""
            url = fajlok.get(dok_cim, "")
        ules = datum(cim)
        targy = dok_cim or leiras
        ekezet_nelkul = unicodedata.normalize("NFKD", (dok_cim or cim).lower()).encode("ascii", "ignore").decode()
        azon = f"tervezet-{ules or 'x'}-" + re.sub(r"[^a-z0-9]+", "-", ekezet_nelkul).strip("-")[:48].strip("-")
        tetelek.append({
            "id": azon, "tipus": "tervezet", "szam": f"tervezet ({ules})" if ules else "tervezet",
            "datum": ules, "cim": f"Rendelettervezet – {targy}" if targy else cim, "leiras": leiras,
            "hatarido": hatarido(hat_szoveg), "velemeny_email": email, "url": url, "mellekletek": [],
            "temak": temak(targy + " " + leiras), "forras": forras_url,
        })
    return tetelek


def run() -> dict:
    log.info("Rendelettervezetek letöltése: %s", FORRAS)
    friss = parse(http_get(FORRAS).text)
    path = ADATOK / "tervezetek" / "tervezetek.json"
    regi = {t["id"]: t for t in read_json(path, [])}
    most = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M")
    uj = []
    for t in friss:
        if t["id"] not in regi:
            uj.append(t["id"])
        t["allapot"] = "véleményezhető" if t["hatarido"] and t["hatarido"] > most else "lezárult"
        regi[t["id"]] = t
    for t in regi.values():  # ami lekerült az oldalról, az lezárult
        if t["id"] not in {x["id"] for x in friss}:
            t["allapot"] = "lezárult"
    lista = sorted(regi.values(), key=lambda t: (t["datum"], t["id"]), reverse=True)
    write_json(path, lista)
    log.info("Tervezetek: %s az oldalon, összesen %s, új: %s", len(friss), len(lista), uj)
    ellenorzes_rogzit("tervezetek", {"forras": FORRAS, "oldalon": len(friss), "osszes": len(lista)})
    return {"oldalon": len(friss), "osszes": len(lista), "uj": uj}


if __name__ == "__main__":
    setup_logging()
    try:
        run()
    except Exception as e:  # noqa: BLE001
        log.error("%s", e)
        sys.exit(1)
