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
import contextlib
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from . import archiv, szovegek
from .common import ADATOK, ellenorzes_rogzit, log, read_json, setup_logging, write_json
from .rendeletek import temak
from .ulesanyagok import FORRAS_OLDAL, GYUJTEMENYEK

KIMENET = ADATOK / "ulesdokumentumok"
KORLAT = 150  # archivált fájl futásonként (egy ZIP több tucat dokumentum is lehet)
OCR_OLDAL = 300  # szkennelt oldal futásonként
# ZIP-bomba elleni védelem: egy kicsomagolt fájl legfeljebb ennyi bájt lehet, és a kicsomagolás nem fogyaszthatja el a
# lemez tartalékát (archiv.lemez_engedi). Ami ezen elakad, nem marad ki csendben: dokumentum lesz a címével, és a
# kimaradtak listáján a forrásfigyelő riaszt róla.
MAX_KIBONTOTT = int(float(os.environ.get("ULESANYAG_MAX_KIBONTOTT_GB", "2")) * 1e9)
# A szövegkinyerő változata. Ha nő, a korábban kimaradt belső fájlok közül azokat, amelyekre a kinyerő azóta
# javult, egyszer újra feldolgozzuk (a fájl többi része érintetlen marad). 2: a régi Excel (.xls) már nem Wordként megy.
KINYERO_VERZIO = 2
UJRAPROBALANDO = ("régi Word (.doc)",)  # ezekkel az okokkal kimaradt fájlokat az új kinyerő újrapróbálja
RENDSZERFAJLOK = {".ds_store", "thumbs.db", "desktop.ini"}  # az operációs rendszer szemétfájljai, nem dokumentumok


TERVRAJZ_KITERJESZTESEK = {".dwg", ".dxf", ".dwf", ".dgn", ".shp", ".shx", ".dbf", ".prj", ".kml", ".kmz", ".gpx",
                           ".geojson"}  # pipeline/tervrajzok.FORMATUMOK


def tervrajz_fajl(ut: Path) -> bool:
    """Tervrajz- vagy térképfájl (kiterjesztés vagy a DWG/DXF fájl eleje szerint): nem itt dolgozzuk fel."""
    if ut.suffix.lower() in TERVRAJZ_KITERJESZTESEK:
        return True
    with open(ut, "rb") as f:
        eleje = f.read(32)
    return eleje.startswith((b"AC10", b"AC1.", b"AC2.")) or eleje.lstrip().startswith(b"0\r\nSECTION") \
        or eleje.lstrip().startswith(b"0\nSECTION")


def _tervrajz_hiba(fajl_ut: str, belso: str, ok: str) -> bool:
    """Korábban „ismeretlen formátumként” rögzített tervrajz: már nem kimaradt (a tervrajzok lépés kezeli)."""
    nev = belso or fajl_ut
    return ok.startswith("nem szöveges vagy ismeretlen formátum") and \
        PurePosixPath(nev).suffix.lower() in TERVRAJZ_KITERJESZTESEK


def rendszerfajl(nev: str) -> bool:
    """Nem dokumentum: az operációs rendszer szemétfájlja, vagy az Office zárolófájlja („~$…”, a megnyitott
    dokumentum mellé írt, 162 bájtos ideiglenes fájl). Ezekből nem készül dokumentum; a futás megszámolja őket."""
    n = PurePosixPath(nev).name.lower()
    return n in RENDSZERFAJLOK or n.startswith("~$") or "__macosx/" in nev.lower()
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


def _rtf_szoveg(ut: Path) -> str:
    """Egyszerű RTF → szöveg (vezérlőszavak és csoportok elhagyásával); ha van LibreOffice, azzal."""
    s = szovegek.kinyer_doc_fajlbol(ut) if (shutil.which("soffice") or shutil.which("libreoffice")) else None
    if s:
        return s
    nyers = ut.read_text(encoding="cp1250", errors="replace")
    nyers = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1250", "replace"), nyers)
    nyers = re.sub(r"\\par[d]?\b", "\n", nyers)
    nyers = re.sub(r"\\[a-zA-Z]+-?\d* ?|[{}]", "", nyers)
    return "\n".join(" ".join(sor.split()) for sor in nyers.splitlines()).strip()


def szoveg_fajlbol(ut: Path, ocr_keret: list[int], elso: int = 1,
                   korabbi: str = "") -> tuple[str, int | None, str | None]:
    """Egy lemezen lévő fájl szövege. Visszaad: (szöveg, a következő OCR-re váró oldal vagy None, hiba oka vagy None).

    Minden formátumot a lemezről, darabonként olvas, így a fájl mérete nem számít:
      PDF – a szövegréteg (pdftotext); ha nincs (szkennelt), szövegfelismerés az elso. oldaltól, amíg a futás
            OCR-kerete (ocr_keret, egyelemű lista) engedi; a következő futás onnan folytatja (korabbi: az eddigi szöveg);
      DOCX, XLSX, PPTX, ODT/ODS – az XML darabonként; DOC – antiword; XLS – xlrd; kép – szövegfelismerés; RTF, TXT.
    Ha a szöveg nem nyerhető ki, vagy üres, a hiba okát adja vissza: a hívó rögzíti, és a forrásfigyelő riaszt.
    Kihagyott fájl így nincs: ami nem dolgozható fel, az név szerint, okkal együtt nyilván van tartva."""
    if tervrajz_fajl(ut):
        return "", None, None  # tervrajz vagy térkép: a pipeline.tervrajzok dolgozza fel (feliratok, DXF, SVG, GeoJSON)
    fajta = szovegek.fajl_fajta(ut)
    try:
        if fajta == "pdf":
            if elso > 1:
                szoveg = korabbi
            else:
                szoveg = szovegek.kinyer_pdf_fajlbol(ut)
                if szoveg is None:  # nincs pdftotext: a beépített olvasó
                    szoveg = szovegek.kinyer(ut.read_bytes()) or ""
                if len(szoveg.replace("\f", "").strip()) >= 200:
                    return szoveg, None, None  # van szövegréteg
            if not szovegek.ocr_elerheto():
                return szoveg, elso, None  # OCR-re vár (a szerveren még nincs telepítve)
            if ocr_keret[0] <= 0:
                return szoveg, elso, None  # OCR-re vár (a futás kerete elfogyott)
            ocr, kesz = szovegek.kinyer_ocr_fajlbol(ut, elso, ocr_keret[0])
            ocr_keret[0] -= kesz
            szoveg = (szoveg + ("\f" if szoveg and ocr else "") + ocr) if elso > 1 else (ocr or szoveg)
            oldalszam = szovegek.pdf_oldalszam(ut)
            if kesz and oldalszam and elso + kesz <= oldalszam:
                return szoveg, elso + kesz, None  # a többi oldal a következő futásban
        elif fajta == "office":
            szoveg = szovegek.kinyer_office_fajlbol(ut)
            if szoveg is None:
                return "", None, "ismeretlen ZIP-alapú formátum"
        elif fajta == "doc":
            szoveg = szovegek.kinyer_doc_fajlbol(ut)
            if szoveg is None:
                ok = ("nincs átalakító (antiword) a szerveren" if not szovegek.doc_atalakito()
                      else "az átalakító (antiword) nem tudta olvasni: sérült vagy nem Word-fájl")
                return "", None, f"régi Word (.doc): {ok}"
        elif fajta == "xls":
            szoveg = szovegek.kinyer_xls(ut.read_bytes())
            if szoveg is None:
                return "", None, "régi Excel (.xls): nem olvasható (sérült fájl, vagy nincs telepítve az xlrd)"
        elif fajta == "ppt":
            return "", None, "régi PowerPoint (.ppt): nincs hozzá átalakító (a címével kereshető, az eredeti archiválva)"
        elif fajta == "kep":
            if not szovegek.ocr_elerheto() or ocr_keret[0] <= 0:
                return "", 1, None  # OCR-re vár
            szoveg = szovegek.kinyer_kep_ocr(ut) or ""
            ocr_keret[0] -= 1
        elif fajta == "rtf":
            szoveg = _rtf_szoveg(ut)
        elif fajta == "szoveg":
            nyers = ut.read_bytes()
            try:
                szoveg = nyers.decode("utf-8")
            except UnicodeDecodeError:
                szoveg = nyers.decode("cp1250", "replace")
        else:
            return "", None, f"nem szöveges vagy ismeretlen formátum ({ut.suffix.lower() or 'kiterjesztés nélkül'})"
    except Exception as e:  # noqa: BLE001 – egy sérült fájl ne állítsa meg a feldolgozást, de rögzítjük
        return "", None, f"hiba a szövegkinyerésnél: {type(e).__name__}: {str(e)[:120]}"
    if not szoveg.replace("\f", "").strip():
        return "", None, "üres: a fájlban nincs kinyerhető szöveg (szövegfelismeréssel sem)"
    return szoveg, None, None


@contextlib.contextmanager
def _ideiglenes():
    with tempfile.TemporaryDirectory(prefix="ulesanyag-") as d:
        yield Path(d)


class KibontasiHiba(Exception):
    """Egy ZIP-beli fájl nem bontható ki biztonságosan (túl nagy, vagy elfogyna a lemez tartaléka)."""


def _kibont(be, ki_ut: Path, max_bajt: int) -> None:
    """Darabonként másol, és megáll, ha a fájl nagyobb a megengedettnél vagy fogy a lemez (a ZIP-ben közölt méretben
    nem bízunk: egy ZIP-bomba hazudhat róla)."""
    osszes = 0
    with open(ki_ut, "wb") as ki:
        while darab := be.read(1 << 20):
            osszes += len(darab)
            if osszes > max_bajt:
                raise KibontasiHiba(f"kicsomagolva nagyobb, mint {max_bajt / 1e9:g} GB – nem bontottuk ki (ZIP-bomba elleni védelem)")
            if osszes % (256 << 20) < len(darab) and not archiv.lemez_engedi(256 << 20):
                raise KibontasiHiba("a kicsomagolás elfogyasztaná a lemez tartalékát – nem bontottuk ki")
            ki.write(darab)


def zip_bejar(z: zipfile.ZipFile, mappa: Path, elotag: str = "", melyseg: int = 0, max_bajt: int | None = None):
    """(belső útvonal, ideiglenes fájl vagy None, hiba vagy None) a ZIP minden fájljára; a ZIP-ben lévő ZIP-et is bejárja
    (öt szintig).

    Csak a rendszerek szemétfájljait hagyja ki (RENDSZERFAJLOK), minden mást – a szövegeseken túl a képeket és az
    ismeretlen formátumot is – továbbad: a feldolgozás vagy kinyeri a szöveget, vagy név szerint rögzíti, miért nem.
    A ki nem bontható fájl (túl nagy, sérült belső ZIP) is továbbmegy, ideiglenes fájl nélkül és a hiba okával.

    Minden fájlt darabonként egy ideiglenes fájlba másol (a memóriába nem kerül egészben), és a következő előtt törli."""
    max_bajt = MAX_KIBONTOTT if max_bajt is None else max_bajt
    for info in z.infolist():
        if info.is_dir():
            continue
        nev = elotag + zip_nev(info)
        if rendszerfajl(nev):
            continue
        belso_zip = nev.lower().endswith(".zip") and melyseg < 5
        cel = mappa / (f"z{melyseg}.zip" if belso_zip else f"f{melyseg}{PurePosixPath(nev).suffix.lower()[:8]}")
        try:
            with z.open(info) as be:
                _kibont(be, cel, max_bajt)
        except KibontasiHiba as e:
            cel.unlink(missing_ok=True)
            yield nev, None, str(e)
            continue
        except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError, RuntimeError) as e:
            cel.unlink(missing_ok=True)
            yield nev, None, f"nem bontható ki a ZIP-ből: {type(e).__name__}: {str(e)[:120]}"
            continue
        if belso_zip:
            try:
                with zipfile.ZipFile(cel) as bz:
                    yield from zip_bejar(bz, mappa, nev + "/", melyseg + 1, max_bajt)
            except zipfile.BadZipFile:
                yield nev, None, "sérült belső ZIP – a tartalma nem olvasható"
            finally:
                cel.unlink(missing_ok=True)
        else:
            try:
                yield nev, cel, None
            finally:
                cel.unlink(missing_ok=True)


KEP_KITERJESZTESEK = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".webp")
URES_OK = "üres:"


def _kep_ures(ut: str, ok: str) -> bool:
    return ut.lower().endswith(KEP_KITERJESZTESEK) and ok.startswith(URES_OK)


def szoveg_nelkuli_kep(sor: str) -> bool:
    """A kimaradtak listájának egy sora („<út>[ / <belső út>]: <ok>”) szöveg nélküli fénykép-e."""
    ut, elvalaszto, _ = sor.rpartition(": " + URES_OK)
    return bool(elvalaszto) and _kep_ures(ut, URES_OK)


EXE_ALAIRASOK = ((b"Rar!\x1a\x07", "RAR önkicsomagoló"), (b"7z\xbc\xaf\x27\x1c", "7-Zip önkicsomagoló"),
                 (b"MSCF\x00\x00\x00\x00", "CAB önkicsomagoló"))


def exe_tipus(ut: Path) -> str:
    """Mi lehet egy nem ZIP-alapú .exe: a benne talált archívum-aláírás alapján (az első 4 MB-ban)."""
    with open(ut, "rb") as f:
        eleje = f.read(4 << 20)
    for alairas, nev in EXE_ALAIRASOK:
        if alairas in eleje:
            return nev
    return "program vagy ismeretlen archívum"


def feldolgoz(fajl: dict, gyujtemeny: str, ut: Path, ocr_keret: list[int],
              folytat: dict | None = None) -> tuple[list, dict, dict]:
    """Egy archivált fájl → (dokumentumok, {belső útvonal: a következő OCR-re váró oldal}, {belső útvonal: hiba oka}).

    folytat: OCR-pótlásnál csak ezeket a belső fájlokat, a megadott oldaltól. A fájlokat a lemezről olvassa.
    Minden fájlból dokumentum lesz (a címe akkor is kereshető), annak is, amelynek a szövege nem nyerhető ki."""
    dokok, var, hibak = [], {}, {}

    def egy(belso: str, hely: Path | None, kibontasi_hiba: str | None = None):
        t = tetel(fajl, gyujtemeny, belso)
        txt = ADATOK / "szoveg" / f"{t['id']}.txt"
        elso = (folytat or {}).get(belso, 1)
        korabbi = txt.read_text(encoding="utf-8").rstrip("\n") if elso > 1 and txt.exists() else ""
        if hely is None:
            szoveg, kovetkezo, hiba = "", None, kibontasi_hiba
        else:
            szoveg, kovetkezo, hiba = szoveg_fajlbol(hely, ocr_keret, elso, korabbi)
        txt.write_text(szoveg + "\n", encoding="utf-8")
        dokok.append(t)
        if kovetkezo:
            var[belso] = kovetkezo
        if hiba:
            hibak[belso] = hiba
            log.warning("Ülésanyag szövege nem nyerhető ki: %s%s – %s", fajl["ut"], f" / {belso}" if belso else "", hiba)

    with open(ut, "rb") as f:
        zip_e = f.read(2) == b"PK" and fajl["nev"].lower().endswith(".zip")
    if fajl["nev"].lower().endswith(".exe"):
        # Önkicsomagoló archívum: a ZIP-alapút a zipfile futtatás nélkül megnyitja (a program-előtagot átugorja);
        # minden más futtatható fájl kimarad, és soha nem futtatjuk.
        if zipfile.is_zipfile(ut):
            zip_e = True
        else:
            if folytat is None:
                hibak[""] = f"futtatható fájl, nem ZIP-alapú önkicsomagoló archívum ({exe_tipus(ut)}); nem futtatjuk"
                log.warning("Ülésanyag: %s – %s", fajl["ut"], hibak[""])
            return dokok, var, hibak
    if zip_e:
        with _ideiglenes() as mappa, zipfile.ZipFile(ut) as z:
            for belso, hely, hiba in zip_bejar(z, mappa):
                if folytat is None or belso in folytat:
                    egy(belso, hely, hiba)
    elif (folytat is None or "" in folytat) and not rendszerfajl(fajl["ut"]):
        egy("", ut)
    return dokok, var, hibak


def run(korlat: int = KORLAT, ocr_oldal: int = OCR_OLDAL) -> dict:
    (ADATOK / "szoveg").mkdir(parents=True, exist_ok=True)
    archivalt = read_json(ADATOK / "ulesanyagok" / "_allapot.json", {})  # fájl-azonosító → {etag, sha256, …}
    allapot = read_json(KIMENET / "_allapot.json", {})  # fájl-azonosító → {sha256, dokumentumok, ocr_var}
    ocr_keret = [ocr_oldal]
    e = {"feldolgozva": 0, "dokumentum": 0, "hatravan": 0, "ocr_var": 0, "hibas": 0, "hibas_fajlok": [],
         "uj_kimaradt": [], "kimaradt": 0, "kimaradt_kep": 0, "uj_kep_szoveg_nelkul": 0}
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
            if isinstance(a.get("ocr_var"), list):  # régi alak: belső útvonalak listája → {útvonal: 1. oldal}
                a["ocr_var"] = {b: 1 for b in a["ocr_var"]}
            uj_valtozat = a.get("sha256") != sha
            ocr_potlas = not uj_valtozat and a.get("ocr_var") and ocr_keret[0] > 0 and szovegek.ocr_elerheto()
            ujraprobal = {} if uj_valtozat or a.get("kinyero", 1) >= KINYERO_VERZIO else {
                b: 1 for b, ok in (a.get("hibak") or {}).items() if ok.startswith(UJRAPROBALANDO)}
            if a and not uj_valtozat and not ujraprobal and a.get("kinyero", 1) < KINYERO_VERZIO:
                a["kinyero"] = KINYERO_VERZIO  # nincs mit újrapróbálni
            if not uj_valtozat and not ocr_potlas and not ujraprobal:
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
                e["hibas_fajlok"].append(f"{f['ut']}: az archívumban nincs meg a fájl")
                continue
            try:
                folytat = None if uj_valtozat else {**ujraprobal, **(a["ocr_var"] if ocr_potlas else {})}
                uj, var, hibak = feldolgoz(f, gyujtemeny, utvonal, ocr_keret, folytat=folytat)
            except Exception as ex:  # noqa: BLE001 – a fájl a következő futásban újra sorra kerül
                log.warning("Ülésanyag nem dolgozható fel: %s (%s)", f["ut"], ex)
                e["hibas"] += 1
                e["hibas_fajlok"].append(f"{f['ut']}: {type(ex).__name__}: {str(ex)[:120]}")
                continue
            regi_hibak = {} if uj_valtozat else dict(a.get("hibak") or {})
            for belso in {d["belso_ut"] for d in uj}:
                regi_hibak.pop(belso, None)  # amit most újra feldolgoztunk, annak az eredménye számít
            e["uj_kimaradt"] += [f"{f['ut']}{' / ' + b if b else ''}: {ok}" for b, ok in hibak.items()
                                 if b not in (a.get("hibak") or {}) or uj_valtozat]
            hibak = {**regi_hibak, **hibak}
            if uj_valtozat:  # a fájl régi dokumentumai helyett az újak
                for regi_id in [i for i, d in dokok.items() if d.get("fajl_id") == f["id"]]:
                    dokok.pop(regi_id)
                    if regi_id not in {d["id"] for d in uj}:
                        (ADATOK / "szoveg" / f"{regi_id}.txt").unlink(missing_ok=True)
            var_most = var if uj_valtozat else {**{b: o for b, o in (a.get("ocr_var") or {}).items()
                                                   if b not in {d["belso_ut"] for d in uj}}, **var}
            for d in uj:
                dokok[d["id"]] = d
            allapot[f["id"]] = {"sha256": sha, "dokumentumok": sum(1 for d in dokok.values() if d["fajl_id"] == f["id"]),
                                "ocr_var": var_most, "hibak": hibak, "ut": f["ut"], "kinyero": KINYERO_VERZIO,
                                "feldolgozva": datetime.date.today().isoformat()}
            e["feldolgozva"] += 1
            write_json(KIMENET / "_allapot.json", allapot)
        write_json(kimenet, sorted(dokok.values(), key=lambda d: d["id"]))
        e["dokumentum"] += len(dokok)
    e["ocr_var"] = sum(len(a.get("ocr_var") or []) for a in allapot.values())
    e["kimaradt"] = sum(1 for a in allapot.values() for b, ok in (a.get("hibak") or {}).items()
                        if not _tervrajz_hiba(a.get("ut", ""), b, ok))
    # A szöveg nélküli fényképek (pl. egy beszkennelt vélemény fotója, amelyen a szövegfelismerés sem talál szöveget)
    # várhatóak: nem napi esemény, csak az összesítőben számoljuk őket.
    kepek = [x for x in e["uj_kimaradt"] if szoveg_nelkuli_kep(x)]
    e["uj_kimaradt"] = [x for x in e["uj_kimaradt"] if not szoveg_nelkuli_kep(x)]
    e["uj_kep_szoveg_nelkul"] = len(kepek)
    e["kimaradt_kep"] = sum(1 for a in allapot.values() for b, ok in (a.get("hibak") or {}).items()
                            if not _tervrajz_hiba(a.get("ut", ""), b, ok) and _kep_ures(b or a.get("ut", ""), ok))
    e["uj_kimaradt_db"], e["uj_kimaradt"] = len(e["uj_kimaradt"]), e["uj_kimaradt"][:20]
    e["hibas_fajlok"] = e["hibas_fajlok"][:20]
    e["ocr_oldal"] = ocr_oldal - ocr_keret[0]
    ellenorzes_rogzit("ulesdokumentumok", {"dokumentum": e["dokumentum"], "hatravan": e["hatravan"], "ocr_var": e["ocr_var"]})
    log.info("Ülésdokumentumok: %s fájl feldolgozva, %s dokumentum, hátravan %s fájl, OCR-re vár %s, OCR most %s oldal, "
             "szöveg nélkül %s (új: %s), hibás fájl %s", e["feldolgozva"], e["dokumentum"], e["hatravan"], e["ocr_var"],
             e["ocr_oldal"], e["kimaradt"], e["uj_kimaradt_db"], e["hibas"])
    return e


if __name__ == "__main__":
    setup_logging()
    args = sys.argv[1:]
    k = int(args[args.index("--korlat") + 1]) if "--korlat" in args else KORLAT
    o = int(args[args.index("--ocr") + 1]) if "--ocr" in args else OCR_OLDAL
    if "--kimaradt" in args:  # a teljes lista: mely dokumentumok szövege nem nyerhető ki, és miért
        for a in read_json(KIMENET / "_allapot.json", {}).values():
            for b, ok in (a.get("hibak") or {}).items():
                if _tervrajz_hiba(a.get("ut", ""), b, ok):
                    continue
                print(f"{a.get('ut', '?')}{' / ' + b if b else ''}: {ok}")
    else:
        print(run(k, o))
