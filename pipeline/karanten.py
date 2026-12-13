# SPDX-License-Identifier: EUPL-1.2
"""Automatikus karantén: a gyanús ülésanyagok nyilvános megjelenítése emberi átnézésig felfüggesztve.

Előzmény (2026-12-12): egy óvoda teljes tervdokumentációja (alaprajzok, villamos és gépészeti tervek, belső fotók) a
város nyilvános ülésanyagai között volt, és nálunk is kereshetővé vált; a kézi elrejtés órákig tartott. A tanulság:
a gyanús anyagot közzététel előtt, automatikusan kell félretenni, és az emberi döntésnek utána legyen ideje.

Gyanús (karanténba kerül) az ülésanyag-fájl, ha a ZIP-en belüli útvonalában (ékezet nélkül) EGYÜTT szerepel
  – biztonsági szempontból érzékeny épület (óvoda, bölcsőde, iskola, kollégium, idősotthon, gondozási központ,
    rendőrség, tűzoltóság, kórház, rendelő, egészségház, uszoda …), és
  – tervjelleg: alaprajz, metszet, homlokzat, villamos, gépészet, tűzvédelem, statika, konszignáció, kiviteli vagy
    engedélyezési terv, tervdokumentáció, fotó (vagy képfájl, tervrajzfájl); vagy a fájl kinyert szövege rajzolt
    tervlapra vall (2026-12-13: egy óvoda alaprajza „útkoncepció” néven csúszott át).
Kivétel: a döntés és a közpénz iratai (előterjesztés, határozat, szerződés, költségvetés, költségbecslés, árazott/
árazatlan kiírás, közbeszerzési iratok) a fájlnevük alapján nem kerülnek karanténba: ezek közérdekből nyilvánosak.

Karanténban a fájl nem kereshető, nincs dokumentumoldala, nem készül belőle származékos fájl; az archívumban megvan.
A reggeli riasztólevél mappánként jelzi az újakat, és figyelmeztet, ha egy mappa 7 napnál régebben vár döntésre.
Döntés mappánként (útvonal-minta), naplózva:
  python -m pipeline.karanten lista
  python -m pipeline.karanten felold "<útvonal-minta>" --ok "miért közölhető"
  python -m pipeline.rejtes elrejt-minta "<útvonal-minta>" --ok "miért nem"      (végleges elrejtés)
A döntések a szerveren: data/karanten.json (nem a nyilvános tárolóban). Kikapcsolás: SZENTENDREI_KARANTEN=0.
"""
import datetime
import os
import re
import sys
import unicodedata
from collections import defaultdict
from functools import lru_cache

from .common import ADATOK, DATA, log, read_json, setup_logging, write_json

DONTESEK = DATA / "karanten.json"
ALLAPOT = DATA / "karanten-allapot.json"  # mikor került először karanténba (a 7 napos figyelmeztetéshez)
HATARIDO = 7  # nap

ERZEKENY = re.compile(
    r"ovoda|ovod|(?<![a-z])ovi(?![a-z])|bolcsod|bolcsi|iskol|(?<![a-z])isk(?![a-z])|gimnazium|kollegium|"
    r"idosotthon|idosek|szocialis otthon|gondozasi kozpont|rendorseg|rendor|polgaror|tuzolt|korhaz|rendelo|"
    r"egeszseghaz|egeszsegugyi intezmeny|mentoallomas|borton|uszoda")
TERVJELLEG = re.compile(
    r"alaprajz|metszet|homlokzat|villamos|epuletvillamossag|gepesz|tuzved|statika|konszignacio|kiviteli|"
    r"engedelyezesi|tervdok|tervek|tervmelleklet|tender terv|helyszinrajz|foto|kepek|(?<![a-z])img |(?<![a-z])dsc|"
    r"\.(jpe?g|png|heic|tiff?|dwg|dxf|dwf|dgn)$")
HELYISEG = re.compile(
    r"(?<![a-z])(wc|eloter|terasz|oltozo|mosdo|iroda|irattar|konyha|teakonyha|lepcso|lepcsohaz|folyoso|tarolo|"
    r"kozlekedo|kozl|szelfogo|csoportszoba|foglalkoztato|tornaterem|kazanhaz|raktar|furdo|zuhanyzo|haloszoba|"
    r"nappali|kamra|taksz|takariteszkoz|pihenoszoba|elkulonito|orvosi szoba)(?![a-z])")
KIVETEL = re.compile(
    r"eloterjeszt|hatarozat|szerzodes|koltsegvet|koltsegbecsl|arazott|arazatlan|kozbesz|ajanlat|felhivas|"
    r"bontasi jegyzokonyv|bontasi jkv|ertekeles|osszegezes|jegyzokonyv|meghivo|kiiras")


def _ekezet_nelkul(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c)).replace("_", " ")


def bekapcsolva() -> bool:
    return os.environ.get("SZENTENDREI_KARANTEN", "1") != "0"


def gyanus(t: dict) -> str | None:
    """Ha a fájl gyanús, a karantén oka (rövid szöveg); különben None. Csak ülésanyagra."""
    ut = t.get("belso_ut") or ""
    if t.get("tipus", "ulesanyag") != "ulesanyag" or not ut:
        return None
    teljes = _ekezet_nelkul(ut)
    nev = teljes.rsplit("/", 1)[-1]
    if KIVETEL.search(nev):
        return None
    e = ERZEKENY.search(teljes)
    if not e:
        return None
    j = TERVJELLEG.search(teljes)
    if j:
        return f"érzékeny épület ({e.group(0)}) + tervjelleg ({j.group(0).strip()})"
    if t.get("id") and tervlap_szoveg(_szoveg(t["id"])):
        return f"érzékeny épület ({e.group(0)}) + tervlap a kinyert szöveg alapján"
    return None


def _szoveg(azon: str) -> str:
    p = ADATOK / "szoveg" / f"{azon}.txt"
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:200_000]
    except OSError:
        return ""


def tervlap_szoveg(szoveg: str) -> bool:
    """Rajzolt tervlapból (alaprajz, helyszínrajz, metszet) kinyert szöveg-e.

    A rajz feliratai szétesnek: sok egy-három betűs töredék (a függőleges vagy elforgatott feliratok betűi, pl.
    „te / lek / ha / tár”), méretszámok és helyiségcímkék, de alig van összefüggő mondat. A helyiséglista, az
    állapotleírás vagy a műszaki leírás mondatokból, illetve táblázatsorokból áll, azt nem fogja meg
    (döntés, 2026-12-13: a rajz rejtett, a szöveges leírás és a felsorolás nyilvános)."""
    sorok = [s.strip() for s in szoveg.splitlines() if s.strip()]
    if len(sorok) < 30:
        return False
    toredek = sum(1 for s in sorok if len(s) <= 3)
    mondat = sum(1 for s in sorok if len(s) >= 60 and s.count(" ") >= 6)
    if not (toredek / len(sorok) >= 0.25 and mondat / len(sorok) < 0.1):
        return False
    # Térkép (szabályozási terv), övezeti paramétertáblázat és diagram szövege is töredezett; az épület alaprajzát
    # a különféle helyiségnevek különböztetik meg tőlük (a négyzetméter nem jó jel: a telekméret-táblázat tele van vele).
    return len(set(HELYISEG.findall(_ekezet_nelkul(szoveg)))) >= 3


@lru_cache(maxsize=4)
def _dontesek(utvonal: str, _jel: float) -> list[tuple[re.Pattern, dict]]:
    return [(re.compile(k[6:] if k.startswith("minta:") else re.escape(k), re.I), v)
            for k, v in read_json(DONTESEK, {}).items() if not k.startswith("_")]


def feloldva(t: dict) -> bool:
    """Döntés szerint közölhető-e (feloldott útvonal-minta vagy azonosító)."""
    if not DONTESEK.exists():
        return False
    ut = t.get("belso_ut") or ""
    alakok = (ut, _ekezet_nelkul(ut).replace(" ", "_"), _ekezet_nelkul(ut))  # ékezetes és ékezet nélküli minta is jó
    for minta, _ in _dontesek(str(DONTESEK), DONTESEK.stat().st_mtime):
        if any(minta.search(a) for a in alakok) or minta.fullmatch(t.get("id", "")):
            return True
    return False


def karanten_alatt(t: dict) -> bool:
    """Karanténban van-e: be van kapcsolva, gyanús, és nem oldottuk fel."""
    return bekapcsolva() and bool(gyanus(t)) and not feloldva(t)


def _mappa(t: dict) -> str:
    ut = t.get("belso_ut") or ""
    return ut.rsplit("/", 1)[0] if "/" in ut else ut


def _ulesanyagok():
    for ut in sorted((ADATOK / "ulesdokumentumok").glob("*.json")):
        if not ut.name.startswith("_"):
            for d in read_json(ut, []):
                yield {"tipus": "ulesanyag", **d}


def lista() -> list[dict]:
    """A karanténban lévő fájlok mappánként (a már véglegesen elrejtettek nélkül)."""
    from . import epites
    rejtett = read_json(epites.REJTETT, {})
    mappak: dict = defaultdict(lambda: {"fajlok": 0, "ok": "", "datum": "", "pelda": ""})
    for d in _ulesanyagok():
        if not karanten_alatt(d) or epites.rejtve_karanten_nelkul(d, rejtett):
            continue
        m = mappak[(d.get("datum") or d.get("ules_honap") or "", _mappa(d))]
        m["fajlok"] += 1
        m["ok"] = m["ok"] or gyanus(d)
        m["pelda"] = m["pelda"] or (d.get("belso_ut") or "").rsplit("/", 1)[-1]
    return [{"ules": k[0], "mappa": k[1], **v} for k, v in sorted(mappak.items())]


def run() -> dict:
    """Napi jelentés: új karanténos mappák, és amelyek HATARIDO napnál régebben várnak döntésre."""
    if not bekapcsolva():
        return {"bekapcsolva": False, "gondok": {}, "esemenyek": []}
    ma = datetime.date.today().isoformat()
    allapot = read_json(ALLAPOT, {})
    most = lista()
    uj, lejart = [], []
    for m in most:
        kulcs = f"{m['ules']}|{m['mappa']}"
        if kulcs not in allapot:
            allapot[kulcs] = ma
            uj.append(m)
        elif (datetime.date.fromisoformat(ma) - datetime.date.fromisoformat(allapot[kulcs])).days > HATARIDO:
            lejart.append(m)
    aktiv = {f"{m['ules']}|{m['mappa']}" for m in most}
    write_json(ALLAPOT, {k: v for k, v in allapot.items() if k in aktiv})
    e = {"bekapcsolva": True, "mappak": len(most), "fajlok": sum(m["fajlok"] for m in most), "uj_mappak": len(uj),
         "lejart": len(lejart), "gondok": {}, "esemenyek": []}

    def sor(m):
        return f"{m['ules'] or '?'} – {m['mappa']} ({m['fajlok']} fájl, pl. {m['pelda']}; {m['ok']})"
    if uj:
        e["esemenyek"].append(
            f"Karanténba került ({len(uj)} mappa, nem nyilvános, döntésre vár): " + "; ".join(sor(m) for m in uj[:5])
            + '. Döntés: python -m pipeline.karanten felold "<mappa>" --ok "…" vagy '
              'python -m pipeline.rejtes elrejt-minta "<mappa>" --ok "…"')
    if lejart:
        e["gondok"]["karanten:hatarido"] = (
            f"{len(lejart)} karanténos mappa {HATARIDO} napnál régebben vár döntésre: "
            + "; ".join(sor(m) for m in lejart[:5]) + ". A lista: python -m pipeline.karanten lista")
    log.info("Karantén: %d mappa, %d fájl; új %d, határidőn túl %d", e["mappak"], e["fajlok"], len(uj), len(lejart))
    return e


def felold(minta: str, ok: str) -> dict:
    """Útvonal-minta feloldása (közölhető), dátummal és okkal; utána az adattár újraépül."""
    re.compile(minta)
    d = read_json(DONTESEK, {})
    d[f"minta:{minta}"] = {"dontes": "felold", "datum": datetime.date.today().isoformat(), "ok": ok}
    write_json(DONTESEK, d)
    from . import epites
    return epites.run()


if __name__ == "__main__":
    setup_logging()
    a = sys.argv[1:]
    if a[:1] == ["lista"]:
        for m in lista():
            print(f"{m['ules'] or '?':10} {m['fajlok']:4} fájl  {m['mappa']}  | {m['ok']} | pl. {m['pelda']}")
    elif a[:1] == ["felold"] and len(a) >= 2:
        print(felold(a[1], a[a.index("--ok") + 1] if "--ok" in a else "átnézve, közölhető"))
    else:
        print(__doc__)
