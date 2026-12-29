# SPDX-License-Identifier: EUPL-1.2
"""Forrásfigyelő: elérhetők-e még a forrásaink, és változott-e, amire figyelünk.

1. Oldalak (naponta egy-egy kérés): a listaoldalak (rendeletek, határozatok, tervezetek, hatályos rendeletek, régi
   honlap), a városi cégek honlapja, és a szervezetlista forrásoldalai. Ez utóbbiaknál a látható szöveg lenyomatát
   is megjegyezzük: ha változik, jelzünk, mert a szervezetlistát (pipeline/forrasok/szervezetek-szentendre.json)
   kézzel kell átnézni.
1b. A szervezetlista PDF-forrásai (üzleti tervek stb., naponta egy-egy letöltés): elmentjük őket a saját archívumba,
   így akkor is megmaradnak, ha a forrás leveszi őket. Ha egy ilyen PDF két egymást követő napon sem érhető el,
   riasztunk (a szervezetlistában ki kell cserélni a linket); ha a tartalma megváltozik, jelezzük.
2. Dokumentumok: az archívumban (data/archiv) meglévő dokumentumok forrás-URL-jei közül naponta MINTA darab, mindig a
   legrégebben ellenőrzöttek (egy könnyű HEAD-kérés, 1 mp szünettel). Ha egy URL két egymást követő ellenőrzésen sem
   érhető el, „elérhetetlen” lesz az első hiba napjától; ha újra elérhető, a jelzés lekerül.
   Ha egy kiszolgálónál a mai ellenőrzések többsége hibás, az kiszolgálóhiba, nem a dokumentumok eltűnése: ilyenkor
   a dokumentumokat nem jelöljük, hanem a kiszolgálóra riasztunk.
3. Riasztás nekünk (riasztas.py): új gond, illetve helyreállás esetén egy összesítő levél.

Kimenet:
  <adattár>/figyelo/elerhetetlen.json – nyilvános: azonosító → {url, elerhetetlen_ota, ellenorizve}; az epites.py
                                        ebből teszi a dokumentum mellé a „forrás nem érhető el” jelzést
  data/figyelo/allapot.json           – belső: URL-enkénti utolsó ellenőrzés, hibaszám, oldal-lenyomatok
"""
import datetime
import hashlib
import time
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from . import archiv, hatalyos, hatarozatok, rendeletek, riasztas, tervezetek, ulesanyagok
from .cegek import dokumentumok as cegdok
from .common import ADATOK, DATA, ROOT, UA, ellenorzes_rogzit, log, read_json, setup_logging, write_json

ALLAPOT = DATA / "figyelo" / "allapot.json"
NYILVANOS = ADATOK / "figyelo" / "elerhetetlen.json"
SZERVEZETEK = ROOT / "pipeline" / "forrasok" / "szervezetek-szentendre.json"
MINTA = 500  # dokumentum naponta: kb. 15 000 archivált fájllal havonta egyszer kerül sorra mindegyik
SZUNET = 1.0
HIBA_KUSZOB = 2  # ennyi egymást követő hibás ellenőrzés után számít elérhetetlennek
# Oldalak, amelyek tartalmának változásáról tudni akarunk (a látható szöveg lenyomata): {url: (mi ez, mi a teendő)}.
TARTALOM_FIGYELT = {
    "https://szentendreirendeszet.hu/parkolasi-dijak-zonak/": (
        "a Szentendrei Rendészet parkolási díjak és zónák oldala",
        "vesse össze a parkolási rendelettel és a zónatérképpel (óradíjak, díjfizetési idő, zónakódok)"),
}


def _ma() -> str:
    return datetime.date.today().isoformat()


def elerheto(url: str, *, fej: bool = True) -> tuple[bool, str]:
    """(elérhető-e, állapot). 404/410: biztosan eltűnt; 5xx és hálózati hiba: átmeneti is lehet."""
    try:
        if fej:
            r = requests.head(url, headers={"User-Agent": UA}, timeout=30, allow_redirects=True)
            if r.status_code in (403, 405, 501):  # van, ahol a HEAD nem engedélyezett: GET, tartalom nélkül
                r = requests.get(url, headers={"User-Agent": UA}, timeout=30, stream=True)
                r.close()
        else:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=60)
        return r.status_code < 400, str(r.status_code)
    except requests.RequestException as e:
        return False, type(e).__name__


def lathato_szoveg(html: str) -> str:
    s = BeautifulSoup(html, "html.parser")
    for x in s(["script", "style", "noscript", "nav", "footer", "header"]):
        x.decompose()
    gyoker = s.find("main") or s.body or s
    return " ".join(gyoker.get_text(" ").split())


def figyelt_oldalak() -> dict[str, str]:
    """{url: mit jelent} – a gyűjtők listaoldalai és a cégek honlapjai (elérhetőség)."""
    oldalak = {u: f"rendeletek ({ev})" for ev, u in rendeletek.FORRASOK.items()}
    oldalak[rendeletek.archiv_url(max(rendeletek.ARCHIV_EVEK))] = "rendeletek, régi honlap (archiv.szentendre.hu)"
    oldalak[hatarozatok.INDEX] = "határozatok"
    oldalak[tervezetek.FORRAS] = "rendelettervezetek"
    oldalak[hatalyos.FORRAS] = "hatályos rendeletek"
    oldalak[ulesanyagok.FORRAS_OLDAL] = "testületi ülések (az ülésanyag-megosztások linkjei)"
    for azon in cegdok.osszes_leiro():
        ceg = cegdok.leiro(azon)
        oldalak[ceg["honlap"]] = f"{ceg['rovid']} honlapja"
    return oldalak


def szervezet_oldalak(adat: dict) -> tuple[dict[str, str], dict[str, str]]:
    """(forrásoldalak {url: szervezet}, honlapok {url: szervezet}) a szervezetlistából; PDF-et nem figyelünk."""
    forras, honlap = {}, {}
    for kulcs in ("gazdasagi_tarsasagok", "koltsegvetesi_szervek"):
        for t in adat.get(kulcs, []):
            honlap[t["honlap"]] = t["nev"]
            for u in t.get("forras", []):
                if not urlparse(u).path.lower().endswith(".pdf"):
                    forras.setdefault(u, t["nev"])
    return forras, honlap


def szervezet_pdfek(adat: dict) -> dict[str, str]:
    """A szervezetlista PDF-forrásai: {url: szervezet}."""
    ki = {}
    for kulcs in ("gazdasagi_tarsasagok", "koltsegvetesi_szervek"):
        for t in adat.get(kulcs, []):
            for u in t.get("forras", []):
                if urlparse(u).path.lower().endswith(".pdf"):
                    ki.setdefault(u, t["nev"])
    return ki


def pdf_azonosito(url: str) -> str:
    """Az archívumbeli azonosító egy szervezetlista-PDF-hez (az URL lenyomatából, hogy változatlan maradjon)."""
    return "szervezetforras-" + hashlib.sha1(url.encode()).hexdigest()[:12]


def pdf_forrasok_ellenorzese(allapot: dict, gondok: dict[str, str], esemenyek: list[str]) -> dict:
    """A szervezetlista PDF-forrásainak letöltése és archiválása; eltűnésnél riasztás, változásnál jelzés."""
    hibak = allapot.setdefault("pdf_hibak", {})
    eredmeny = {"pdf": 0, "archivalt_uj": 0, "hibas": []}
    for u, nev in szervezet_pdfek(read_json(SZERVEZETEK, {})).items():
        eredmeny["pdf"] += 1
        azon = pdf_azonosito(u)
        try:
            r = requests.get(u, headers={"User-Agent": UA}, timeout=120)
            ok, kod = r.status_code < 400 and r.content.startswith(b"%PDF"), str(r.status_code)
            if r.status_code < 400 and not ok:
                kod = "nem PDF"  # pl. a honlap átirányít egy hibaoldalra
        except requests.RequestException as e:
            ok, kod = False, type(e).__name__
        if ok:
            hibak.pop(u, None)
            volt = archiv.valtozatok(azon)
            rekord = archiv.ment(r.content, azonosito=azon, url=u, forras=f"szervezetlista: {nev}")
            if rekord["uj_valtozat"]:
                eredmeny["archivalt_uj"] += 1
                if volt:
                    esemenyek.append(f"Megváltozott a szervezetlista egyik PDF-forrása ({nev}): {u} – a régi és az új "
                                     f"változat is megvan az archívumban; nézd át, kell-e frissíteni a szervezetlistát.")
        else:
            h = hibak.setdefault(u, {"elso": _ma(), "db": 0})
            h["db"] += 1
            h["kod"] = kod
            eredmeny["hibas"].append(u)
            if h["db"] >= HIBA_KUSZOB:
                masolat = "megvan" if archiv.valtozatok(azon) else "NINCS meg"
                gondok[f"pdf:{u}"] = (f"Nem érhető el {h['elso']} óta a szervezetlista PDF-forrása ({nev}): {u} ({kod}). "
                                      f"A saját archív másolatunk {masolat}. Teendő: keresd meg az új helyét, és a "
                                      f"szervezetlistában tedd át a régit a korabbi_forras közé.")
        time.sleep(SZUNET)
    return eredmeny


def dokumentumok() -> dict[str, str]:
    """Az archivált dokumentumok legutóbbi forrás-URL-je: {azonosító: url}."""
    ki = {}
    for s in archiv._betolt():  # noqa: SLF001 – az index soronként, időrendben
        if s.get("url", "").startswith("http"):
            ki[s["azonosito"]] = s["url"]
    return ki


def oldalak_ellenorzese(allapot: dict, gondok: dict[str, str]) -> dict:
    eredmeny = {"oldalak": 0, "hibas": [], "valtozott": []}
    lenyomatok = allapot.setdefault("lenyomatok", {})
    oldal_hibak = allapot.setdefault("oldal_hibak", {})
    szerv = read_json(SZERVEZETEK, {})
    forras, honlapok = szervezet_oldalak(szerv)
    cel = figyelt_oldalak()
    for u, nev in honlapok.items():
        cel.setdefault(u, f"{nev} honlapja")
    teendo = {u: "nézze át a szervezetlistát" for u in forras}
    for u, (leiras, mit) in TARTALOM_FIGYELT.items():
        forras.setdefault(u, leiras)
        teendo.setdefault(u, mit)
    for u, nev in {**cel, **{u: (f"szervezetlista forrása ({n})" if u not in TARTALOM_FIGYELT else n)
                             for u, n in forras.items()}}.items():
        eredmeny["oldalak"] += 1
        if u in forras:
            try:
                r = requests.get(u, headers={"User-Agent": UA}, timeout=60)
                ok, kod = r.status_code < 400, str(r.status_code)
                if ok:
                    h = hashlib.sha256(lathato_szoveg(r.text).encode()).hexdigest()
                    elozo = lenyomatok.get(u)
                    if elozo and elozo["sha256"] != h:
                        eredmeny["valtozott"].append(u)
                        lenyomatok[u] = {"sha256": h, "valtozott": _ma(), "nyugtazva": False}
                    elif not elozo:
                        lenyomatok[u] = {"sha256": h, "valtozott": _ma(), "nyugtazva": True}
            except requests.RequestException as e:
                ok, kod = False, type(e).__name__
        else:
            ok, kod = elerheto(u)
        if ok:
            oldal_hibak.pop(u, None)
        else:
            h = oldal_hibak.setdefault(u, {"elso": _ma(), "db": 0})
            h["db"] += 1
            h["kod"] = kod
            eredmeny["hibas"].append(u)
            if h["db"] >= HIBA_KUSZOB:
                gondok[f"oldal:{u}"] = f"Nem érhető el {h['elso']} óta: {nev} – {u} ({kod})"
        time.sleep(SZUNET)
    for u, l in lenyomatok.items():
        if not l.get("nyugtazva") and u in forras:
            mi = forras[u] if u in TARTALOM_FIGYELT else f"{forras[u]} forrásoldala"
            gondok[f"valtozas:{u}"] = (f"Megváltozott {l['valtozott']}-án/én: {mi} – {u}. "
                                       f"Teendő: {teendo[u]}, majd nyugtázza: python -m pipeline.forrasfigyelo --nyugtaz")
    return eredmeny


def dokumentumok_ellenorzese(allapot: dict, gondok: dict[str, str], minta: int) -> dict:
    nyilv = read_json(NYILVANOS, {})
    dok = allapot.setdefault("dokumentumok", {})
    urlek = dokumentumok()
    # Legrégebben ellenőrzöttek elöl; amit még sosem néztünk, az a legelején.
    sor = sorted(urlek, key=lambda i: (dok.get(i, {}).get("ellenorizve", ""), i))[:minta]
    mai: dict[str, list[tuple[str, bool, str]]] = {}
    for azon in sor:
        ok, kod = elerheto(urlek[azon])
        mai.setdefault(urlparse(urlek[azon]).netloc, []).append((azon, ok, kod))
        time.sleep(SZUNET)
    eredmeny = {"ellenorizve": len(sor), "hibas": 0, "kiszolgalohiba": []}
    for gazda, lista in mai.items():
        hibak = sum(1 for _, ok, _ in lista if not ok)
        if len(lista) >= 5 and hibak > len(lista) / 2:
            eredmeny["kiszolgalohiba"].append(gazda)
            gondok[f"kiszolgalo:{gazda}"] = (f"A(z) {gazda} kiszolgáló ma {len(lista)} dokumentumából {hibak} nem volt "
                                            f"elérhető – kiszolgálóhiba vagy átszervezés? A dokumentumokat nem jelöltük meg.")
            continue  # nem a dokumentumok tűntek el
        for azon, ok, kod in lista:
            d = dok.setdefault(azon, {})
            d["ellenorizve"] = _ma()
            if ok:
                d.pop("hiba_db", None)
                d.pop("elso_hiba", None)
                nyilv.pop(azon, None)
                continue
            eredmeny["hibas"] += 1
            d["hiba_db"] = d.get("hiba_db", 0) + 1
            d.setdefault("elso_hiba", _ma())
            d["kod"] = kod
            if d["hiba_db"] >= HIBA_KUSZOB:
                nyilv[azon] = {"url": urlek[azon], "elerhetetlen_ota": d["elso_hiba"], "ellenorizve": _ma(), "kod": kod}
    if nyilv:
        gondok["dokumentumok"] = (f"{len(nyilv)} archivált dokumentum forrása nem érhető el (a szöveg a saját "
                                  f"másolatunkból elérhető marad); lista: <adattár>/figyelo/elerhetetlen.json")
    write_json(NYILVANOS, nyilv)
    eredmeny["elerhetetlen"] = len(nyilv)
    return eredmeny


def gyujtok_gondjai(futas: dict, gondok: dict[str, str], esemenyek: list[str]) -> None:
    """A napi futás lépéseinek jelzései: hiba és kiürült évfolyam (gond), a forrásból eltűnt tételek (esemény)."""
    if (futas or {}).get("hiba"):
        gondok["futas"] = f"A napi futás megszakadt: {futas['hiba']}"
    for lepes, e in (futas or {}).get("lepesek", {}).items():
        if isinstance(e, dict) and e.get("hiba"):
            gondok[f"lepes:{lepes}"] = f"A(z) „{lepes}” lépés hibával állt le: {e['hiba']}"
    rend = (futas or {}).get("lepesek", {}).get("rendeletek", {})
    if isinstance(rend, dict):
        for ev in rend.get("archiv", {}).get("ures", []):
            gondok[f"ures:rendelet-{ev}"] = f"A régi honlap {ev}-es rendelet-évfolyama üres vagy nem érhető el."
    for lepes in ("rendeletek", "hatarozatok"):
        e = (futas or {}).get("lepesek", {}).get(lepes, {})
        db = e.get("eltunt_db", len(e.get("eltunt", []))) if isinstance(e, dict) else 0
        db += len((e.get("archiv") or {}).get("eltunt", [])) if isinstance(e, dict) else 0
        if db:
            esemenyek.append(f"{db} tétel eltűnt a(z) {lepes} forrásoldaláról (nálunk megmarad, „forrasbol_eltunt” "
                             f"jelzéssel), pl. {', '.join([*e.get('eltunt', []), *(e.get('archiv') or {}).get('eltunt', [])][:5])}")
    hat = (futas or {}).get("lepesek", {}).get("hatarozatok", {})
    if isinstance(hat, dict) and hat.get("mappa_nincs"):
        gondok["mappa:hatarozatok"] = (f"Nem találom a határozatok teljes szövegének mappáját ezekben az évfolyamokban: "
                                       f"{', '.join(hat['mappa_nincs'])} (a korábbi linkek megmaradtak). Megváltozott a "
                                       f"szentendre.hu évfolyamoldala?")
    if isinstance(hat, dict) and hat.get("nincs_kozzeteve_db"):
        gondok["kozzetetel:hatarozatok"] = (
            f"{hat['nincs_kozzeteve_db']} képviselő-testületi határozatnak a város közli a címét, de a szövegét legalább "
            f"{hatarozatok.KOZZETETEL_TURELEM} napja nem tette fel a fájlmegosztóra, pl. {', '.join(hat['nincs_kozzeteve'][:10])}. "
            f"Ezek a közérdekű adatigénylés jelöltjei; a teljes lista: a határozatok adatában a „nincs_kozzeteve_ota” mező.")
    if isinstance(hat, dict) and hat.get("nev_dontesre_var"):
        gondok["anonim:dontes"] = (f"{len(hat['nev_dontesre_var'])} határozatcímben döntésre vár, hogy a név eltakarva "
                                   f"maradjon-e (magánügy és szervezet is szerepel benne; a döntésig eltakarva), pl. "
                                   f"{', '.join(hat['nev_dontesre_var'][:5])}. A lista: python -m pipeline.anonim; a "
                                   f"döntés helye: pipeline/forrasok/anonim-dontesek.json.")
    for lepes in ("hulladeknaptar", "parkolasi_zonak", "hulladek_terkep", "tervrajzok", "elerhetoseg", "karanten", "ugyintezes", "hev", "tajekoztatok", "kozteruletek", "idojaras"):  # a lépések maguk fogalmazzák meg a gondjaikat
        e = (futas or {}).get("lepesek", {}).get(lepes)
        if isinstance(e, dict):
            gondok.update(e.get("gondok") or {})
            esemenyek.extend(e.get("esemenyek") or [])
    lemez = (futas or {}).get("lemez", {})
    if lemez.get("foglalt_szazalek", 0) >= 80:
        gondok["lemez"] = (f"A szerver lemeze {lemez['foglalt_szazalek']}%-ig foglalt ({lemez.get('szabad_gb')} GB szabad): "
                           f"ideje bővíteni.")
    lepesek = (futas or {}).get("lepesek", {})
    for lepes, e in (("ulesanyagok", lepesek.get("ulesanyagok")), ("mellékletek", (lepesek.get("szovegek") or {}).get("mellekletek"))):
        if isinstance(e, dict) and e.get("lemez_megallitotta"):
            gondok[f"lemezvedelem:{lepes}"] = (f"A lemezvédelem megállította a(z) {lepes} letöltését (fogy a hely); "
                                               f"bővítés után magától folytatja.")
    ules = lepesek.get("ulesanyagok") or {}
    for gy, e in (ules.get("gyujtemenyek") or {}).items():
        if isinstance(e, dict) and e.get("hiba"):
            gondok[f"ulesanyag:{gy}"] = f"Az ülésanyagok „{gy}” megosztása nem listázható: {e['hiba']}"
    if ules.get("eltunt_db"):
        esemenyek.append(f"{ules['eltunt_db']} ülésanyag-fájl eltűnt a város fájlmegosztójáról: nálunk megmarad, a "
                         f"nyilvános oldalon elrejtettük (a levétel oka adatvédelmi javítás is lehet – nézd át), "
                         f"pl. {'; '.join(ules.get('eltunt', [])[:3])}")
    # Nincs csendes kihagyás: ami nem tölthető le vagy nem alakítható szöveggé, arról mindig tudunk.
    if ules.get("hibas"):
        gondok["letoltes:ulesanyagok"] = (f"{len(ules['hibas'])} ülésanyag-fájl nem tölthető le (a következő futás újrapróbálja), "
                                          f"pl. {'; '.join(ules['hibas'][:3])}")
    if ules.get("futtathato_kihagyva"):
        gondok["futtathato:ulesanyagok"] = (f"{len(ules['futtathato_kihagyva'])} futtatható fájl a város megosztásán, "
                                            f"biztonsági okból nincs archiválva: {'; '.join(ules['futtathato_kihagyva'][:3])}")
    ud = lepesek.get("ulesdokumentumok") or {}
    if ud.get("kimaradt"):
        gondok["kimaradt:ulesdokumentumok"] = (
            f"{ud['kimaradt']} ülésanyag-dokumentum szövege nem nyerhető ki"
            + (f" (ebből {ud['kimaradt_kep']} szöveg nélküli fénykép)" if ud.get("kimaradt_kep") else "")
            + "; a dokumentum a címével kereshető, az eredeti archiválva. A teljes lista okkal: "
            "python -m pipeline.ulesdokumentumok --kimaradt")
    if ud.get("uj_kimaradt"):
        db = ud.get("uj_kimaradt_db", len(ud["uj_kimaradt"]))
        esemenyek.append(f"{db} új ülésanyag-dokumentum szövege nem nyerhető ki{', pl.' if db > 5 else ':'} "
                         f"{'; '.join(ud['uj_kimaradt'][:5])}"
                         + (f" (a teljes lista okkal: python -m pipeline.ulesdokumentumok --kimaradt)" if db > 5 else ""))
    if ud.get("hibas_fajlok"):
        gondok["hibas:ulesdokumentumok"] = (f"{ud.get('hibas', len(ud['hibas_fajlok']))} ülésanyag-fájl feldolgozása hibával "
                                            f"állt le (a következő futás újrapróbálja): {'; '.join(ud['hibas_fajlok'][:3])}")
    sz = lepesek.get("szovegek") or {}
    if sz.get("hibas"):
        gondok["szoveg:rendelet-hatarozat"] = (f"{len(sz['hibas'])} rendelet vagy határozat szövege nem tölthető le vagy nem "
                                               f"alakítható szöveggé, pl. {', '.join(map(str, sz['hibas'][:5]))}")
    mell = sz.get("mellekletek") or {}
    if mell.get("hibas"):
        gondok["letoltes:mellekletek"] = f"{mell['hibas']} melléklet nem tölthető le (a következő futás újrapróbálja)."
    if sz.get("njt_potolva"):
        esemenyek.append(f"{len(sz['njt_potolva'])} rendelet szövegét a Nemzeti Jogszabálytárból pótoltuk, mert a város "
                         f"oldalán a linkje nem létező fájlra mutat: {', '.join(sz['njt_potolva'][:10])}.")
    hianyzik = [*sz.get("forrasnal_hianyzik", []), *mell.get("forrasnal_hianyzik", [])]
    if hianyzik:
        # A forrás maga hivatkozik nem létező fájlra (404): ezen mi nem tudunk javítani, hetente újrapróbáljuk.
        gondok["hianyzik:forras"] = (f"{len(hianyzik)} dokumentumra a forrás nem létező fájllal hivatkozik (404), "
                                     f"ezért nincs meg nálunk: {'; '.join(hianyzik[:5])}. Hetente újrapróbáljuk; "
                                     f"ha máshol (pl. a Jogszabálytárban) megvan, kézzel pótolható.")
    ceg = (futas or {}).get("lepesek", {}).get("cegdokumentumok", {})
    if isinstance(ceg, dict):
        for azon, e in ceg.items():
            if isinstance(e, dict) and e.get("besorolatlan"):
                gondok[f"besorolatlan:{azon}"] = f"{azon}: új, besorolatlan közérdekű oldal(ak): {'; '.join(e['besorolatlan'])}"
            if isinstance(e, dict) and e.get("eltunt"):
                esemenyek.append(f"{azon}: {e['eltunt']} dokumentum eltűnt a honlapról (nálunk megmarad).")


def run(futas: dict | None = None, minta: int = MINTA) -> dict:
    allapot = read_json(ALLAPOT, {})
    gondok: dict[str, str] = {}
    esemenyek: list[str] = []
    eredmeny = {"oldalak": oldalak_ellenorzese(allapot, gondok),
                "pdf_forrasok": pdf_forrasok_ellenorzese(allapot, gondok, esemenyek),
                "dokumentumok": dokumentumok_ellenorzese(allapot, gondok, minta)}
    write_json(ALLAPOT, allapot)
    gyujtok_gondjai(futas, gondok, esemenyek)
    eredmeny["riasztas"] = riasztas.feldolgoz(gondok, esemenyek)
    ellenorzes_rogzit("forrasfigyelo", {"oldalak": eredmeny["oldalak"]["oldalak"],
                                        "dokumentumok": eredmeny["dokumentumok"]["ellenorizve"],
                                        "elerhetetlen": eredmeny["dokumentumok"]["elerhetetlen"]})
    log.info("Forrásfigyelő: %s oldal (hibás %s, változott %s), %s dokumentum (elérhetetlen összesen %s), riasztás: %s új",
             eredmeny["oldalak"]["oldalak"], len(eredmeny["oldalak"]["hibas"]), len(eredmeny["oldalak"]["valtozott"]),
             eredmeny["dokumentumok"]["ellenorizve"], eredmeny["dokumentumok"]["elerhetetlen"],
             len(eredmeny["riasztas"]["uj"]))
    return eredmeny


def nyugtaz() -> list[str]:
    """A szervezetlista forrásoldalainak változását átnéztük: a jelzés lekerül (a következő futáskor helyreálltként)."""
    allapot = read_json(ALLAPOT, {})
    ki = [u for u, l in allapot.get("lenyomatok", {}).items() if not l.get("nyugtazva")]
    for u in ki:
        allapot["lenyomatok"][u]["nyugtazva"] = True
    write_json(ALLAPOT, allapot)
    return ki


if __name__ == "__main__":
    import sys

    setup_logging()
    if "--nyugtaz" in sys.argv:
        print("Nyugtázva:", nyugtaz() or "nem volt nyugtázatlan változás")
    else:
        print(run(minta=int(sys.argv[sys.argv.index("--minta") + 1]) if "--minta" in sys.argv else MINTA))
