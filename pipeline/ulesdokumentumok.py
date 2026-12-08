# SPDX-License-Identifier: EUPL-1.2
"""Az archivált ülésanyagok (pipeline/ulesanyagok.py) kereshetővé tétele: kibontás és szövegkinyerés.

Minden archivált fájlból (PDF, DOCX, XLSX, DOC, illetve a ZIP-ek minden fájljából, a ZIP-ben lévő ZIP-pel együtt)
egy „ulesanyag” típusú dokumentum lesz: az ülés adataival (testület vagy bizottság, dátum), a fájlnévből készített
címmel, a forrás linkjével (a város fájlmegosztóján lévő fájl, ZIP-nél a ZIP-en belüli útvonallal) és a szöveggel.
A ZIP-et az archívumból olvassuk, lemezre nem bontjuk ki. Szkennelt PDF: szövegfelismerés (OCR), futásonként
legfeljebb OCR_OLDAL oldal; a hátralévőt a következő futások pótolják.

A szöveg változtatás nélkül, ahogy a város közzétette (a döntés és a biztosítékok: docs/forrasok.md, „Ülésanyagok”).
Ha a város kicseréli a fájlt, az új változatot dolgozzuk fel. Ha leveszi, a dokumentum nyilvánosan elrejtődik
(epites.py), nálunk megmarad, és a forrásfigyelő riaszt.

Kimenet:
  <adattár>/ulesdokumentumok/<gyűjtemény>.json – a dokumentumok listája (az epites.py ebből építi az adattárat)
  <adattár>/ulesdokumentumok/_allapot.json      – archivált fájl → lenyomat, kész-e, hátralévő OCR
  <adattár>/szoveg/<id>.txt                     – a szöveg (a nyilvános gitbe nem kerül: az archívumból újra előáll)
Futtatás kézzel: python -m pipeline.ulesdokumentumok [--korlat N] [--ocr N]
"""
import datetime
import hashlib
import io
import re
import sys
import zipfile
from pathlib import PurePosixPath

from . import archiv, szovegek
from .common import ADATOK, ellenorzes_rogzit, log, read_json, setup_logging, write_json
from .rendeletek import temak
from .ulesanyagok import FORRAS_OLDAL, GYUJTEMENYEK

KIMENET = ADATOK / "ulesdokumentumok"
KORLAT = 150  # archivált fájl futásonként (egy ZIP több tucat dokumentum is lehet)
OCR_OLDAL = 300  # szkennelt oldal futásonként
MAX_BELSO = 300_000_000  # ennél nagyobb ZIP-beli fájlt nem olvasunk memóriába
SZOVEGES = (".pdf", ".docx", ".doc", ".xlsx", ".odt", ".txt", ".rtf")
BIZOTTSAGI_OLDAL = "https://szentendre.hu/varoshaza/onkormanyzat/kepviselo-testulet/bizottsagi-ulesek"
HONAPOK = {"január": 1, "február": 2, "március": 3, "április": 4, "május": 5, "június": 6, "július": 7,
           "augusztus": 8, "szeptember": 9, "október": 10, "november": 11, "december": 12}
TESTULETI = {"testuleti", "jegyzokonyvek", "interpellaciok"}


def zip_nev(info: zipfile.ZipInfo) -> str:
    """A ZIP-beli fájlnév helyes ékezetekkel: a Windows régi ZIP-jei a nevet DOS-kódlappal (CP852) írják."""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("cp852")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def datum(ut: str) -> str:
    """Az ülés napja az útvonalból: „2026-01-27_…”, „2026.01.27”, „20260127”, „_rk_2026.01.22”."""
    for m in re.finditer(r"(20\d\d)[.\-_ ]?(0[1-9]|1[0-2])[.\-_ ]?(0[1-9]|[12]\d|3[01])(?!\d)", ut):
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            continue
    return ""


def honap(ut: str) -> str:
    """Az ülés hónapja a mappanévből („2026/2. Február/…”), ha napot nem találunk."""
    m = re.search(r"(20\d\d)/\s*\d{1,2}\s*\.?\s*([A-Za-zÁÉÍÓÖŐÚÜŰáéíóöőúüű]+)", ut)
    if m and m.group(2).lower() in HONAPOK:
        return f"{m.group(1)}-{HONAPOK[m.group(2).lower()]:02d}"
    return ""


def testulet(gyujtemeny: str, ut: str) -> str:
    if gyujtemeny in TESTULETI:
        return "Képviselő-testület"
    # Bizottsági mappák: <év>/<hónap>/<bizottság rövid neve>/… (pl. „KJKB”, „PEB”)
    reszek = [r for r in ut.split("/") if r]
    for i, r in enumerate(reszek[:-1]):
        if re.fullmatch(r"\d{1,2}\s*\.\s*\S+", r) and i + 1 < len(reszek) - 1:
            return f"Bizottság ({reszek[i + 1]})"
    return "Bizottság"


def cim_fajlnevbol(nev: str) -> str:
    nev = PurePosixPath(nev).stem
    nev = re.sub(r"^(20\d\d)[.\-_]?\d\d[.\-_]?\d\d[_ ]*", "", nev)
    nev = re.sub(r"[_]+", " ", nev)
    nev = re.sub(r"(?<=\w)-(?=\w)", " ", nev) if " " not in nev else nev
    return " ".join(nev.split()) or "dokumentum"


def dok_id(fajl_id: str, belso: str = "") -> str:
    return fajl_id if not belso else f"{fajl_id}-{hashlib.sha1(belso.encode()).hexdigest()[:8]}"


def tetel(fajl: dict, gyujtemeny: str, belso: str = "") -> dict:
    teljes = f"{fajl['ut']}/{belso}" if belso else fajl["ut"]
    nap = datum(teljes)
    tl = testulet(gyujtemeny, fajl["ut"])
    cimresz = cim_fajlnevbol(belso or fajl["nev"])
    mikor = nap or honap(fajl["ut"]) or fajl.get("ev", "")
    cim = f"{tl}, {mikor} – {cimresz}" if mikor else f"{tl} – {cimresz}"
    return {
        "id": dok_id(fajl["id"], belso), "tipus": "ulesanyag", "fajl_id": fajl["id"], "gyujtemeny": gyujtemeny,
        "gyujtemeny_nev": GYUJTEMENYEK[gyujtemeny]["nev"], "testulet": tl, "szam": "", "datum": nap,
        "ules_honap": nap[:7] if nap else honap(fajl["ut"]), "cim": cim, "url": fajl["url"], "belso_ut": belso,
        "mellekletek": [], "temak": sorted(set(temak(cimresz)) | {"ülés"}),
        "forras": FORRAS_OLDAL if gyujtemeny in TESTULETI else BIZOTTSAGI_OLDAL,
        **({"forrasbol_eltunt": fajl["forrasbol_eltunt"]} if fajl.get("forrasbol_eltunt") else {}),
    }


def szoveg_belole(tartalom: bytes, ocr_keret: list[int]) -> tuple[str, bool]:
    """(szöveg, OCR-re vár-e). ocr_keret: egyelemű lista, a még felhasználható OCR-oldalak száma (közös a futásban)."""
    try:
        szoveg = szovegek.kinyer_barmi(tartalom)
    except Exception as e:  # noqa: BLE001 – egy sérült fájl ne állítsa meg a feldolgozást
        log.warning("Ülésanyag: a szöveg nem nyerhető ki (%s)", e)
        return "", False
    if szoveg is None:
        return "", False
    if tartalom.startswith(b"%PDF") and len(szoveg.replace("\f", "").strip()) < 200:
        if not szovegek.ocr_elerheto():
            return szoveg, True
        if ocr_keret[0] <= 0:
            return szoveg, True
        ocr, oldalak = szovegek.kinyer_ocr(tartalom, ocr_keret[0])
        ocr_keret[0] -= oldalak
        return (ocr or szoveg), False
    return szoveg, False


def zip_bejar(tartalom: bytes, elotag: str = "", melyseg: int = 0):
    """(belső útvonal, bájtok) a ZIP minden fájljára; a ZIP-ben lévő ZIP-et is bejárja (két szintig)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(tartalom))
    except zipfile.BadZipFile:
        return
    for info in z.infolist():
        if info.is_dir() or info.file_size > MAX_BELSO:
            continue
        nev = elotag + zip_nev(info)
        if nev.lower().endswith(".zip") and melyseg < 2:
            yield from zip_bejar(z.read(info), nev + "/", melyseg + 1)
        elif nev.lower().endswith(SZOVEGES) and "__MACOSX" not in nev:
            yield nev, z.read(info)


def feldolgoz(fajl: dict, gyujtemeny: str, tartalom: bytes, ocr_keret: list[int], csak: set | None = None) -> tuple[list, list]:
    """Egy archivált fájl → (dokumentumok, OCR-re váró belső útvonalak). csak: csak ezeket a belső fájlokat (OCR-pótlás)."""
    dokok, var = [], []
    if tartalom.startswith(b"PK") and fajl["nev"].lower().endswith(".zip"):
        for belso, adat in zip_bejar(tartalom):
            if csak is not None and belso not in csak:
                continue
            szoveg, ocr_kell = szoveg_belole(adat, ocr_keret)
            t = tetel(fajl, gyujtemeny, belso)
            (ADATOK / "szoveg" / f"{t['id']}.txt").write_text(szoveg + "\n", encoding="utf-8")
            dokok.append(t)
            if ocr_kell:
                var.append(belso)
    elif fajl["nev"].lower().endswith(SZOVEGES):
        szoveg, ocr_kell = szoveg_belole(tartalom, ocr_keret)
        t = tetel(fajl, gyujtemeny)
        (ADATOK / "szoveg" / f"{t['id']}.txt").write_text(szoveg + "\n", encoding="utf-8")
        dokok.append(t)
        if ocr_kell:
            var.append("")
    return dokok, var


def run(korlat: int = KORLAT, ocr_oldal: int = OCR_OLDAL) -> dict:
    (ADATOK / "szoveg").mkdir(parents=True, exist_ok=True)
    archivalt = read_json(ADATOK / "ulesanyagok" / "_allapot.json", {})  # fájl-azonosító → {etag, sha256, …}
    allapot = read_json(KIMENET / "_allapot.json", {})  # fájl-azonosító → {sha256, dokumentumok, ocr_var}
    ocr_keret = [ocr_oldal]
    e = {"feldolgozva": 0, "dokumentum": 0, "hatravan": 0, "ocr_var": 0, "hibas": 0}
    for gyujtemeny in GYUJTEMENYEK:
        fajlok = read_json(ADATOK / "ulesanyagok" / f"{gyujtemeny}.json", [])
        kimenet = KIMENET / f"{gyujtemeny}.json"
        dokok = {d["id"]: d for d in read_json(kimenet, [])}
        # A legfrissebb évek elöl, mint a letöltésnél.
        for f in sorted(fajlok, key=lambda x: (-int(x.get("ev") or 0), x["ut"])):
            sha = archivalt.get(f["id"], {}).get("sha256")
            if not sha:
                continue  # még nincs letöltve
            a = allapot.get(f["id"], {})
            uj_valtozat = a.get("sha256") != sha
            ocr_potlas = not uj_valtozat and a.get("ocr_var") and ocr_keret[0] > 0 and szovegek.ocr_elerheto()
            if not uj_valtozat and not ocr_potlas:
                for d in dokok.values():  # a forrásból eltűnt fájl jelzése a dokumentumokra is
                    if d.get("fajl_id") == f["id"]:
                        if f.get("forrasbol_eltunt"):
                            d["forrasbol_eltunt"] = f["forrasbol_eltunt"]
                        else:
                            d.pop("forrasbol_eltunt", None)
                continue
            if e["feldolgozva"] >= korlat:
                e["hatravan"] += 1
                continue
            utvonal = archiv.fajl(sha)
            if utvonal is None:
                e["hibas"] += 1
                continue
            try:
                uj, var = feldolgoz(f, gyujtemeny, utvonal.read_bytes(), ocr_keret,
                                    csak=set(a["ocr_var"]) if ocr_potlas else None)
            except Exception as ex:  # noqa: BLE001
                log.warning("Ülésanyag nem dolgozható fel: %s (%s)", f["ut"], ex)
                e["hibas"] += 1
                continue
            if uj_valtozat:  # a fájl régi dokumentumai helyett az újak
                for regi_id in [i for i, d in dokok.items() if d.get("fajl_id") == f["id"]]:
                    dokok.pop(regi_id)
                    if regi_id not in {d["id"] for d in uj}:
                        (ADATOK / "szoveg" / f"{regi_id}.txt").unlink(missing_ok=True)
                var_most = var
            else:
                var_most = [b for b in a["ocr_var"] if b in set(var)]
            for d in uj:
                dokok[d["id"]] = d
            allapot[f["id"]] = {"sha256": sha, "dokumentumok": sum(1 for d in dokok.values() if d["fajl_id"] == f["id"]),
                                "ocr_var": var_most, "feldolgozva": datetime.date.today().isoformat()}
            e["feldolgozva"] += 1
            write_json(KIMENET / "_allapot.json", allapot)
        write_json(kimenet, sorted(dokok.values(), key=lambda d: d["id"]))
        e["dokumentum"] += len(dokok)
    e["ocr_var"] = sum(len(a.get("ocr_var") or []) for a in allapot.values())
    e["ocr_oldal"] = ocr_oldal - ocr_keret[0]
    ellenorzes_rogzit("ulesdokumentumok", {"dokumentum": e["dokumentum"], "hatravan": e["hatravan"], "ocr_var": e["ocr_var"]})
    log.info("Ülésdokumentumok: %s fájl feldolgozva, %s dokumentum, hátravan %s fájl, OCR-re vár %s, OCR most %s oldal",
             e["feldolgozva"], e["dokumentum"], e["hatravan"], e["ocr_var"], e["ocr_oldal"])
    return e


if __name__ == "__main__":
    setup_logging()
    args = sys.argv[1:]
    k = int(args[args.index("--korlat") + 1]) if "--korlat" in args else KORLAT
    o = int(args[args.index("--ocr") + 1]) if "--ocr" in args else OCR_OLDAL
    print(run(k, o))
