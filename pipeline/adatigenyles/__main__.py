# SPDX-License-Identifier: EUPL-1.2
"""Parancssor:  python -m pipeline.adatigenyles <parancs>

  katalogus                      a kikérhető tételek
  tervez <tétel> [--idoszak X]   új igénylés tervezete (jóváhagyásra vár)
  sor                            jóváhagyásra váró levelek
  mutat <sor-id>                 egy levél teljes szövege
  jovahagy <sor-id>              elküldi (AI_KULDES=1 nélkül csak .eml fájl készül)
  elvet <sor-id>
  beolvas                        új válaszok letöltése és elemzése
  ellenoriz                      határidők; emlékeztető és eszkaláció tervezete
  allapot                        összes igénylés, jelzésekkel
  tovabbit <igénylés> <szakértő> --szemelyes-adat-ellenorizve
  nyilvanos <igénylés> [--fajlokkal]   átnézés után a bejövő levelek (és iratok) közzétehetők
  publikal                       a nyilvános oldal JSON-jainak frissítése
  szakertok                      jelentkezések listája
  szakerto-jovahagy <id> | szakerto-elutasit <id> | szakerto-torol <id>
"""
import sys

from . import feldolgozas as f
from . import jelzesek, publikal, tarolo, tovabbitas


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    con = tarolo.kapcsolat()
    kenyszer = "--kenyszer" in args
    args = [a for a in args if a != "--kenyszer"]
    if cmd == "katalogus":
        for t in f.KATALOGUS.values():
            print(f"{t['id']:<28} P{t['prioritas']}  {t['cim']}  [{t['adatkezelo']}]")
    elif cmd == "tervez":
        idoszak = None
        if "--idoszak" in args:
            i = args.index("--idoszak"); idoszak = args[i + 1]; args = args[:i] + args[i + 2:]
        for t in args:
            print(f"{f.tervez(con, t, idoszak, kenyszer)}: tervezet kész, jóváhagyásra vár ({t})")
    elif cmd == "sor":
        for k in con.execute("SELECT * FROM kimeno WHERE allapot='jovahagyasra_var' ORDER BY id"):
            print(f"#{k['id']:<4} {k['igenyles']}  {k['fajta']:<12} {k['targy']}")
    elif cmd == "mutat":
        k = con.execute("SELECT * FROM kimeno WHERE id=?", (int(args[0]),)).fetchone()
        print(f"Címzett: {k['cimzett']}\nTárgy: {k['targy']}\n\n{k['szoveg']}")
    elif cmd == "jovahagy":
        print("Elküldve:", f.jovahagy(con, int(args[0])))
    elif cmd == "elvet":
        f.elvet(con, int(args[0])); print("Elvetve.")
    elif cmd == "beolvas":
        print("Feldolgozott válaszok:", ", ".join(f.beolvas(con)) or "nincs új")
    elif cmd == "ellenoriz":
        print("\n".join(f.ellenoriz(con)) or "Nincs lejárt határidő.")
    elif cmd == "allapot":
        for ig in con.execute("SELECT * FROM igenyles ORDER BY id"):
            jel = "FONTOS " if ig["fontos"] else ""
            print(f"{ig['id']}  {ig['allapot']:<16} határidő: {ig['hatarido'] or '–':<10} "
                  f"pont: {jelzesek.osszpont(con, ig['id']):<3} {jel}{ig['targy']}")
    elif cmd == "tovabbit":
        print("Továbbítva:", tovabbitas.tovabbit(con, args[0], args[1], "--szemelyes-adat-ellenorizve" in args))
    elif cmd == "nyilvanos":
        publikal.nyilvanossa_tesz(con, args[0], "--fajlokkal" in args); print("Közzétehető; futtasd: publikal")
    elif cmd == "publikal":
        print("Közzétett igénylések:", publikal.export(con))
    elif cmd == "szakertok":
        for r in con.execute("SELECT * FROM szakerto ORDER BY id"):
            print(f"#{r['id']:<4} {r['allapot']:<11} {r['nev']} ({r['szervezet'] or '–'}) <{r['email']}> {r['terulet'] or ''}")
    elif cmd in ("szakerto-jovahagy", "szakerto-elutasit"):
        uj = "jovahagyva" if cmd.endswith("jovahagy") else "elutasitva"
        con.execute("UPDATE szakerto SET allapot=? WHERE id=?", (uj, int(args[0]))); con.commit(); print(uj)
    elif cmd == "szakerto-torol":
        con.execute("DELETE FROM szakerto WHERE id=?", (int(args[0]),)); con.commit(); print("Törölve (hozzájárulás visszavonása).")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except RuntimeError as e:
        print(f"Hiba: {e}", file=sys.stderr)
        sys.exit(1)
