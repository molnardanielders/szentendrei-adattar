# SPDX-License-Identifier: EUPL-1.2
"""Mikor lép hatályba egy rendelet, és melyik korábbi rendeletet helyezi hatályon kívül – a rendelet szövegéből.

Miért kell: a város hatályos-listája és a Nemzeti Jogszabálytár egységes szerkezetű szövege a hatálybalépés után
csak késve frissül. Ha egy kihirdetett új rendelet (pl. a 31/2026. parkolási rendelet) január 1-jén felváltja a régit,
az MI-keresőnek már aznap az újat kell irányadónak tekintenie, előtte pedig tudnia kell, hogy az új még nem hatályos.

Az építés (pipeline/epites.py) a rendeletekre ezt jegyzi fel:
  hatalyba_lep            – a hatálybalépés napja (ÉÉÉÉ-HH-NN), ha a szövegből kiolvasható
  hatalyon_kivul_helyezi  – a teljes egészében hatályon kívül helyezett rendeletek számai, pl. ["29/2018"]
a hatályon kívül helyezett rendeletekre (az eredetire és az egységes szerkezetűre is) pedig:
  hatalyat_veszti         – a nap, amikor hatályát veszti
  helyebe                 – a helyébe lépő rendelet száma, pl. "31/2026."; helyebe_id: a dokumentum azonosítója
"""
import datetime
import re

HONAPOK = {h: i + 1 for i, h in enumerate(["január", "február", "március", "április", "május", "június", "július",
                                           "augusztus", "szeptember", "október", "november", "december"])}
_SZOKOZ = re.compile(r"\s+")
# A fő hatálybalépési mondat: „Ez a rendelet …”, „E rendelet …”, „Jelen rendelet …” … „lép hatályba”.
_FO_MONDAT = re.compile(r"\b(?:Ez a|E|Jelen|A jelen)\s+rendelet\b(?:(?!lép hatályba)[^§]){0,200}?lép hatályba")
_DATUM = re.compile(r"(\d{4})\.\s*(" + "|".join(HONAPOK) + r")\s+(\d{1,2})\.?(?:-[a-zé]+|\s+napján)?", re.I)
_KOVETO = re.compile(r"kihirdetés(?:é)?t követő\s+(?:(\d+)\.\s+)?napon")
_SZAM = re.compile(r"\b(\d{1,3})/(\d{4})\.\s*\(")
# A mondat a „Hatályát veszti”-től az első „… önkormányzati rendelet.”-ig tart; §-jelen nem léphet át, így a részleges
# hatályon kívül helyezés („… rendelet 5. §-a.”) nem illeszkedik.
_HATALYAT_VESZTI = re.compile(r"Hatályát veszti\s+([^§]{0,600}?önkormányzati rendelet(?:e|ek)?)\s*\.(?!\d)")


def _egyszeru(szoveg: str) -> str:
    return _SZOKOZ.sub(" ", szoveg or "")


def hatalyba_lepes(szoveg: str, kihirdetes: str = "") -> str:
    """A rendelet (fő) hatálybalépésének napja, vagy üres, ha nem olvasható ki biztosan."""
    s = _egyszeru(szoveg)
    for m in _FO_MONDAT.finditer(s):
        mondat = m.group(0)
        d = _DATUM.search(mondat)
        if d:
            try:
                return datetime.date(int(d.group(1)), HONAPOK[d.group(2).lower()], int(d.group(3))).isoformat()
            except ValueError:
                continue
        k = _KOVETO.search(mondat)
        if k and re.fullmatch(r"\d{4}-\d{2}-\d{2}", kihirdetes or ""):
            nap = int(k.group(1) or 1)
            return (datetime.date.fromisoformat(kihirdetes) + datetime.timedelta(days=nap)).isoformat()
    return ""


def hatalyon_kivul_helyezett(szoveg: str) -> list[str]:
    """A teljes egészében hatályon kívül helyezett rendeletek („29/2018”). Részleges hatályon kívül helyezés
    („… rendelet 5. §-a”) nem számít. Egy mondatban az utolsó szám a hatályon kívül helyezett rendeleté
    (a „… módosításáról szóló … rendelet egyes rendelkezéseinek … szóló 17/2021. rendelet” alakban is)."""
    ki = []
    for m in _HATALYAT_VESZTI.finditer(_egyszeru(szoveg)):
        resz = m.group(1)
        szamok = _SZAM.findall(resz)
        if szamok:
            sorszam, ev = szamok[-1]
            ki.append(f"{int(sorszam)}/{ev}")
    return list(dict.fromkeys(ki))


def _kulcs(szam: str) -> str:
    """„31/2026.” vagy „31/2026” → „2026-31” (az azonosítók végződése: rendelet-2026-31, hatalyos-2026-31)."""
    m = re.match(r"\s*(\d+)/(\d{4})", szam or "")
    return f"{m.group(2)}-{int(m.group(1)):02d}" if m else ""


def jelol(tetelek: list[dict]) -> int:
    """Kitölti a hatálybalépés és a hatályon kívül helyezés mezőit; visszaadja a megjelölt régi rendeletek számát."""
    rendeletek: dict[str, list[dict]] = {}
    for t in tetelek:
        if t["tipus"] in ("rendelet", "hatalyos") and (k := _kulcs(t.get("szam") or "") or _id_kulcs(t["id"])):
            rendeletek.setdefault(k, []).append(t)
    db = 0
    for t in tetelek:
        if t["tipus"] != "rendelet" or not t.get("szoveg"):
            continue
        nap = hatalyba_lepes(t["szoveg"], t.get("datum", ""))
        if not nap:
            continue
        t["hatalyba_lep"] = nap
        kivul = [k for k in hatalyon_kivul_helyezett(t["szoveg"]) if _kulcs(k) != _id_kulcs(t["id"])]
        if not kivul:
            continue
        t["hatalyon_kivul_helyezi"] = kivul
        for k in kivul:
            for regi in rendeletek.get(_kulcs(k), []):
                if regi.get("hatalyat_veszti") and regi["hatalyat_veszti"] <= nap:
                    continue  # egy korábbi rendelet már hatályon kívül helyezte
                regi.update(hatalyat_veszti=nap, helyebe=f"{t['szam'].rstrip('.')}.", helyebe_id=t["id"])
                db += 1
    return db


def _id_kulcs(azon: str) -> str:
    m = re.match(r"(?:rendelet|hatalyos)-(\d{4})-(\d+)$", azon)
    return f"{m.group(1)}-{int(m.group(2)):02d}" if m else ""
