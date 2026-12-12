# SPDX-License-Identifier: EUPL-1.2
"""Dokumentum elrejtése a nyilvános oldalról személyesadat-jelzés után (és visszaállítása).

A jelzés menete (docs/forrasok.md, „Ülésanyagok”): ha valaki jelzi, hogy egy dokumentumban jogellenesen közzétett
személyes adat szerepel, a dokumentumot rövid határidőn belül elrejtjük, és szükség esetén értesítjük az önkormányzatot.
Az eredeti fájl az archívumban megmarad. Ha a város kicseréli a fájlt kitakart változatra, a régit visszaállítani nem
kell: az új változat új dokumentumként jelenik meg, a régi azonosító rejtve marad.

A lista a szerveren van (data/rejtett.json), nem a nyilvános tárolóban; a mentés része. Személyes adatot nem tartalmaz:
csak az azonosítót, a dátumot és az okot (pl. „személyesadat-jelzés”). A bejelentő adatai a levelezésben maradnak.

Használat (a szerveren, a szentendrei felhasználóként):
  python -m pipeline.rejtes elrejt <azonosító> --ok "személyesadat-jelzés"
  python -m pipeline.rejtes elrejt-minta "<útvonal-minta>" --ok "biztonsági szempontból érzékeny"
      (a ZIP-en belüli útvonalra illő reguláris kifejezés, pl. egy teljes tervdokumentáció mappája)
  python -m pipeline.rejtes visszaallit <azonosító>      (mintánál: minta:<útvonal-minta>)
  python -m pipeline.rejtes lista
  python -m pipeline.rejtes keres "<útvonal-minta>"   (az ülésanyagok mappái, amelyekben illő fájl van: mappánként a
      fájlok száma, és hogy rejtve vannak-e; ékezet nélkül, kis- és nagybetűtől függetlenül keres)
Az elrejtés után az adattár és az API azonnal újraépül, nem kell az éjszakai futásra várni.
"""
import datetime
import sys

from . import epites
from .common import read_json, setup_logging, write_json


def elrejt(azonosito: str, ok: str) -> dict:
    rejtett = read_json(epites.REJTETT, {})
    rejtett[azonosito] = {"datum": datetime.date.today().isoformat(), "ok": ok}
    write_json(epites.REJTETT, rejtett)
    return epites.run()


def keres(minta: str) -> list[tuple]:
    """Az ülésanyagok ZIP-en belüli útvonalai közül a mintára illők, mappánként: (ülés, gyűjtemény, mappa, fájlok,
    ebből rejtve)."""
    import re
    from collections import defaultdict
    from .common import ADATOK
    rejtett = read_json(epites.REJTETT, {})
    m = re.compile(epites._ekezet_nelkul(minta), re.I)
    mappak: dict = defaultdict(lambda: [0, 0, ""])
    for ut in sorted((ADATOK / "ulesdokumentumok").glob("*.json")):
        if ut.name.startswith("_"):
            continue
        for d in read_json(ut, []):
            b = d.get("belso_ut") or ""
            if not b or not m.search(epites._ekezet_nelkul(b)):
                continue
            k = (d.get("fajl_id", ""), ut.stem, b.rsplit("/", 1)[0] if "/" in b else "")
            mappak[k][0] += 1
            mappak[k][1] += epites.rejtve({"tipus": "ulesanyag", **d}, rejtett)
            mappak[k][2] = d.get("datum") or d.get("ules_honap") or ""
    return [(v[2], gy, mappa, v[0], v[1]) for (f, gy, mappa), v in sorted(mappak.items(), key=lambda x: x[1][2])]


def visszaallit(azonosito: str) -> dict:
    rejtett = read_json(epites.REJTETT, {})
    if rejtett.pop(azonosito, None) is None:
        raise SystemExit(f"Nincs ilyen elrejtett azonosító: {azonosito}")
    write_json(epites.REJTETT, rejtett)
    return epites.run()


if __name__ == "__main__":
    setup_logging()
    a = sys.argv[1:]
    if a[:1] == ["elrejt"] and len(a) >= 2:
        ok = a[a.index("--ok") + 1] if "--ok" in a else "személyesadat-jelzés"
        print(elrejt(a[1], ok))
    elif a[:1] == ["elrejt-minta"] and len(a) >= 2:
        import re
        re.compile(a[1])  # hibás minta itt álljon meg, ne az építésnél
        ok = a[a.index("--ok") + 1] if "--ok" in a else "biztonsági szempontból érzékeny"
        print(elrejt(f"minta:{a[1]}", ok))
    elif a[:1] == ["visszaallit"] and len(a) == 2:
        print(visszaallit(a[1]))
    elif a[:1] == ["keres"] and len(a) == 2:
        for datum, gy, mappa, db, rejtve in keres(a[1]):
            print(f"{datum or '?':10} {gy:12} {db:4} fájl, {rejtve:4} rejtve  {mappa}")
    elif a[:1] == ["lista"]:
        for k, v in sorted(read_json(epites.REJTETT, {}).items()):
            print(k, v["datum"], v["ok"])
    else:
        print(__doc__)
        sys.exit(2)
