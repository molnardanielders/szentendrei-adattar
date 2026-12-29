# SPDX-License-Identifier: EUPL-1.2
"""2. lépés: a rendeletek és határozatok dokumentumainak letöltése és a szöveg kinyerése.

A Nextcloud nyilvános megosztási linkjéből a /download végződéssel tölthető le a fájl; a mappán belüli fájl (DAV) és
a régi honlap (archiv.szentendre.hu) feltöltései közvetlenül. Formátumok: PDF, DOCX (beépítve), DOC (antiword, ha nincs:
LibreOffice). Ami nem alakítható szöveggé (ZIP, kép, hiányzó átalakító), az is az archívumba kerül, és az állapotfájl
megjegyzi, hogy ne töltsük le minden éjjel újra.
Kimenet: <adattár>/szoveg/<id>.txt (gitben verziózva). Az eredeti fájl a saját archívumba kerül (data/archiv/,
nem kerül gitbe, de mentjük; lásd archiv.py): egy kicserélt dokumentum minden változata megmarad.
"""
import datetime
import hashlib
import io
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from html import unescape

from pypdf import PdfReader

from . import archiv
from .common import ADATOK, CACHE, http_get, log, read_json, setup_logging, write_json

ALLAPOT = ADATOK / "szoveg" / "_allapot.json"  # azonosító -> a letöltött fájl SHA-256 lenyomata
MELLEKLET_KORLAT = 300  # futásonként ennyi melléklet kerül az archívumba (kb. 3150 melléklet: néhány éjszaka)
LETOLTES_KORLAT = 400  # futásonként ennyi új fájl: a korábbi évfolyamok (kb. 8500 határozat) így több éjszakára oszlanak


def kinyer(tartalom: bytes) -> str | None:
    if not tartalom.startswith(b"%PDF"):
        return None
    reader = PdfReader(io.BytesIO(tartalom))
    oldalak = [(p.extract_text() or "").strip() for p in reader.pages]
    if not any(oldalak):
        return ""
    # Az oldalakat lapdobás (\f) választja el, így később megmondható, melyik oldalon van egy részlet.
    # Az üres oldalak is megmaradnak, hogy a számozás egyezzen a PDF-fel.
    return "\f".join(oldalak)


def kinyer_docx(tartalom: bytes) -> str | None:
    try:
        with zipfile.ZipFile(io.BytesIO(tartalom)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError):
        return None
    bekezdesek = []
    for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        p = re.sub(r"<w:tab/>", "\t", p)
        bekezdesek.append(unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p))))
    return "\n".join(b for b in bekezdesek).strip()


KINYERO_VERZIO = 2  # ha nő, a régi Office-fájlként (DOC_FEJ) kimaradt dokumentumokat egyszer újrapróbáljuk (2: .xls)
DOC_FEJ = "d0cf11e0"  # a régi Word (.doc) fájlok első négy bájtja


def doc_atalakito() -> bool:
    return bool(shutil.which("antiword") or shutil.which("soffice") or shutil.which("libreoffice"))


def kinyer_doc(tartalom: bytes) -> str | None:
    """Régi Word (.doc): antiword, ha nincs, LibreOffice; ha egyik sincs telepítve: None."""
    if shutil.which("antiword"):
        with tempfile.NamedTemporaryFile(suffix=".doc") as f:
            f.write(tartalom)
            f.flush()
            r = subprocess.run(["antiword", "-m", "UTF-8.txt", "-w", "0", f.name], capture_output=True, timeout=120)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.decode("utf-8", "replace").lstrip("\ufeff").strip()
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "be.doc").write_bytes(tartalom)
            subprocess.run([soffice, "--headless", "--convert-to", "txt:Text (encoded):UTF8", "--outdir", d,
                            str(Path(d) / "be.doc")], capture_output=True, timeout=180)
            ki = Path(d) / "be.txt"
            if ki.exists():
                return ki.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff").strip()
    return None


def kinyer_xlsx(tartalom: bytes) -> str | None:
    """Excel-tábla (.xlsx) → szöveg, munkalaponként, soronként tabulátorral; külső csomag nélkül."""
    try:
        z = zipfile.ZipFile(io.BytesIO(tartalom))
        nevek = z.namelist()
        if "xl/workbook.xml" not in nevek:
            return None
        kozos = []
        if "xl/sharedStrings.xml" in nevek:
            xml = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
            kozos = [unescape("".join(re.findall(r"<t[^>]*>([^<]*)</t>", si)))
                     for si in re.findall(r"<si>(.*?)</si>", xml, re.S)]
        lapok = []
        for nev in sorted(n for n in nevek if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)):
            xml = z.read(nev).decode("utf-8", "replace")
            sorok = []
            for sor in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
                cellak = []
                for attr, belso in re.findall(r"<c([^>]*)>(.*?)</c>", sor, re.S):
                    v = re.search(r"<v>([^<]*)</v>", belso)
                    if 't="s"' in attr and v:
                        i = int(v.group(1))
                        cellak.append(kozos[i] if i < len(kozos) else "")
                    elif 't="inlineStr"' in attr:
                        cellak.append(unescape("".join(re.findall(r"<t[^>]*>([^<]*)</t>", belso))))
                    elif v:
                        cellak.append(unescape(v.group(1)))
                if any(c.strip() for c in cellak):
                    sorok.append("\t".join(cellak))
            lapok.append("\n".join(sorok))
        return "\f".join(lapok).strip()
    except (zipfile.BadZipFile, KeyError, ValueError):
        return None


# A régi Office-fájlok (Word, Excel, PowerPoint) ugyanazzal a tárolóformátummal (OLE) kezdődnek; hogy melyik melyik,
# a belső adatfolyam neve dönti el (UTF-16 kódolással szerepel a fájl könyvtárában).
OLE_FOLYAMOK = (("doc", "WordDocument".encode("utf-16-le")), ("xls", "Workbook".encode("utf-16-le")),
                ("xls", "Book".encode("utf-16-le") + b"\x00\x00"), ("ppt", "PowerPoint Document".encode("utf-16-le")))


def ole_tipus(adat) -> str:
    """Régi Office-fájl fajtája: doc, xls, ppt, vagy „ole”, ha nem derül ki. adat: bytes vagy mmap."""
    for tipus, nev in OLE_FOLYAMOK:
        if adat.find(nev) >= 0:
            return tipus
    return "ole"


def _xls_cella(c) -> str:
    import xlrd
    if c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
        return ""
    if c.ctype == xlrd.XL_CELL_NUMBER:
        return str(int(c.value)) if float(c.value).is_integer() else repr(c.value)
    if c.ctype == xlrd.XL_CELL_BOOLEAN:
        return "IGAZ" if c.value else "HAMIS"
    return str(c.value).strip()


def kinyer_xls(tartalom: bytes) -> str | None:
    """Régi Excel-tábla (.xls) → szöveg, munkalaponként (lapdobással elválasztva), soronként tabulátorral.
    None, ha nem olvasható (vagy nincs telepítve az xlrd)."""
    try:
        import xlrd
    except ImportError:
        return None
    try:
        wb = xlrd.open_workbook(file_contents=tartalom)
    except Exception:  # noqa: BLE001 – sérült vagy nem Excel-fájl
        return None
    lapok = []
    for lap in wb.sheets():
        sorok = []
        for r in range(lap.nrows):
            cellak = [_xls_cella(c) for c in lap.row(r)]
            if any(cellak):
                sorok.append("\t".join(cellak).rstrip("\t"))
        lapok.append("\n".join(sorok))
    return "\f".join(lapok).strip()


OCR_ESZKOZOK = ("pdftoppm", "tesseract")


_OCR_ALLAPOT: dict = {}


def ocr_elerheto() -> bool:
    """Van-e szövegfelismerés: poppler, tesseract és a magyar nyelvi csomag (enélkül a tesseract üres szöveget adna)."""
    if "ok" not in _OCR_ALLAPOT:
        ok = all(shutil.which(e) for e in OCR_ESZKOZOK)
        if ok:
            r = subprocess.run(["tesseract", "--list-langs"], capture_output=True, timeout=60)
            ok = "hun" in (r.stdout + r.stderr).decode("utf-8", "replace").split()
            if not ok:
                log.warning("A tesseract magyar nyelvi csomagja (tesseract-ocr-hun) hiányzik: nincs szövegfelismerés.")
        _OCR_ALLAPOT["ok"] = ok
    return _OCR_ALLAPOT["ok"]


def _tesseract(kep: Path) -> str:
    r = subprocess.run(["tesseract", str(kep), "-", "-l", "hun"], capture_output=True, timeout=600)
    if r.returncode != 0:  # ne legyen belőle csendben „üres” szöveg
        raise RuntimeError(f"tesseract hiba: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout.decode("utf-8", "replace").strip()


def pdf_oldalszam(ut: Path) -> int:
    """A PDF oldalszáma (poppler pdfinfo); 0, ha nem állapítható meg."""
    if not shutil.which("pdfinfo"):
        return 0
    r = subprocess.run(["pdfinfo", str(ut)], capture_output=True, timeout=120)
    m = re.search(rb"^Pages:\s+(\d+)", r.stdout, re.M)
    return int(m.group(1)) if m else 0


def kinyer_pdf_fajlbol(ut: Path) -> str | None:
    """PDF-szöveg a lemezről, kevés memóriával (poppler pdftotext; oldalhatár: lapdobás). None, ha nincs pdftotext."""
    if not shutil.which("pdftotext"):
        return None
    r = subprocess.run(["pdftotext", "-enc", "UTF-8", str(ut), "-"], capture_output=True, timeout=1800)
    return r.stdout.decode("utf-8", "replace").rstrip("\f").strip() if r.returncode == 0 else None


def kinyer_ocr_fajlbol(ut: Path, elso: int, max_oldal: int) -> tuple[str, int]:
    """Szövegfelismerés a lemezen lévő PDF elso. oldalától legfeljebb max_oldal oldalon. (szöveg, feldolgozott oldalak).

    Oldalanként egy képet készít és dolgoz fel, így a memóriaigény a PDF méretétől független."""
    if not ocr_elerheto() or max_oldal <= 0:
        return "", 0
    oldalak = []
    with tempfile.TemporaryDirectory() as d:
        utolso = elso + max_oldal - 1
        for tol in range(elso, utolso + 1, 10):  # tízoldalas adagokban, hogy a képek ne foglaljanak sok lemezt
            ig = min(tol + 9, utolso)
            subprocess.run(["pdftoppm", "-r", "200", "-gray", "-png", "-f", str(tol), "-l", str(ig), str(ut),
                            str(Path(d) / "o")], capture_output=True, timeout=1800)
            kepek = sorted(Path(d).glob("o-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
            if not kepek:
                break  # elfogytak az oldalak
            for kep in kepek:
                oldalak.append(_tesseract(kep))
                kep.unlink()
    return "\f".join(oldalak), len(oldalak)


def _xml_szovegek(z: zipfile.ZipFile, nev: str, elem: str, bekezdes: str):
    """Egy ZIP-beli XML (Office-dokumentum része) szövegdarabjai bekezdésenként, darabonként olvasva (iterparse)."""
    import xml.etree.ElementTree as ET

    reszek = []
    with z.open(nev) as f:
        for _, e in ET.iterparse(f, events=("end",)):
            cimke = e.tag.rsplit("}", 1)[-1]
            if cimke == elem and e.text:
                reszek.append(e.text)
            elif cimke == "tab" and elem == "t":
                reszek.append("\t")
            elif cimke == bekezdes:
                yield "".join(reszek)
                reszek = []
                e.clear()
    if reszek:
        yield "".join(reszek)


def kinyer_office_fajlbol(ut: Path) -> str | None:
    """DOCX, XLSX, PPTX, ODT/ODS a lemezről, darabonként (a fájlméret nem számít). None, ha egyik sem.

    Ha az XML hibás (pl. hiányzó névtér-deklaráció), a türelmesebb, szabályos kifejezéses olvasóra vált."""
    import xml.etree.ElementTree as ET

    try:
        return _kinyer_office_fajlbol(ut)
    except ET.ParseError:
        tartalom = ut.read_bytes()
        szoveg = kinyer_docx(tartalom)
        return szoveg if szoveg is not None else kinyer_xlsx(tartalom)


def _kinyer_office_fajlbol(ut: Path) -> str | None:
    try:
        z = zipfile.ZipFile(ut)
    except (zipfile.BadZipFile, OSError):
        return None
    with z:
        nevek = set(z.namelist())
        if "word/document.xml" in nevek:
            return "\n".join(_xml_szovegek(z, "word/document.xml", "t", "p")).strip()
        if "xl/workbook.xml" in nevek:
            kozos = list(_xml_szovegek(z, "xl/sharedStrings.xml", "t", "si")) if "xl/sharedStrings.xml" in nevek else []
            import xml.etree.ElementTree as ET

            lapok = []
            for nev in sorted((n for n in nevek if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                              key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[-1]).group(1))):
                sorok, cellak, tipus = [], [], None
                with z.open(nev) as f:
                    for esemeny, e in ET.iterparse(f, events=("start", "end")):
                        cimke = e.tag.rsplit("}", 1)[-1]
                        if esemeny == "start" and cimke == "c":
                            tipus = e.get("t")
                        elif esemeny == "end" and cimke == "v" and e.text is not None:
                            if tipus == "s" and e.text.isdigit() and int(e.text) < len(kozos):
                                cellak.append(kozos[int(e.text)])
                            else:
                                cellak.append(e.text)
                        elif esemeny == "end" and cimke == "t" and tipus == "inlineStr" and e.text:
                            cellak.append(e.text)
                        elif esemeny == "end" and cimke == "row":
                            if any(c.strip() for c in cellak):
                                sorok.append("\t".join(cellak))
                            cellak = []
                            e.clear()
                lapok.append("\n".join(sorok))
            return "\f".join(lapok).strip()
        diak = sorted((n for n in nevek if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                      key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[-1]).group(1)))
        if diak:
            return "\f".join("\n".join(_xml_szovegek(z, d, "t", "p")) for d in diak).strip()
        if "content.xml" in nevek:  # OpenDocument (ODT, ODS, ODP)
            import xml.etree.ElementTree as ET

            with z.open("content.xml") as f:
                fa = ET.parse(f)
            bekezdesek = ["".join(e.itertext()) for e in fa.iter() if e.tag.rsplit("}", 1)[-1] in ("p", "h")]
            return "\n".join(bekezdesek).strip()
    return None


def kinyer_doc_fajlbol(ut: Path) -> str | None:
    """Régi Word (.doc) a lemezről: antiword, ha nincs, LibreOffice."""
    if shutil.which("antiword"):
        r = subprocess.run(["antiword", "-m", "UTF-8.txt", "-w", "0", str(ut)], capture_output=True, timeout=600)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.decode("utf-8", "replace").lstrip("\ufeff").strip()
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([soffice, "--headless", "--convert-to", "txt:Text (encoded):UTF8", "--outdir", d, str(ut)],
                           capture_output=True, timeout=600)
            ki = next(Path(d).glob("*.txt"), None)
            if ki:
                return ki.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff").strip()
    return None


KEP_FEJEK = (b"\xff\xd8\xff", b"\x89PNG", b"II*\x00", b"MM\x00*")  # JPEG, PNG, TIFF


def kinyer_kep_ocr(ut: Path) -> str | None:
    """Kép (szkennelt lap, fotó) szövegfelismeréssel; None, ha nincs tesseract."""
    if not ocr_elerheto():
        return None
    return _tesseract(ut)


def fajl_fajta(ut: Path) -> str:
    """A fájl tartalom szerinti fajtája: pdf, office, doc, xls, ppt, kep, rtf, szoveg vagy ismeretlen."""
    with open(ut, "rb") as f:
        eleje = f.read(8)
    if eleje.startswith(b"%PDF"):
        return "pdf"
    if eleje.startswith(b"PK"):
        return "office"
    if eleje.startswith(b"\xd0\xcf\x11\xe0"):
        import mmap
        with open(ut, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            tipus = ole_tipus(m)
        return {"xls": "xls", "ppt": "ppt"}.get(tipus, "doc")
    if eleje.startswith(KEP_FEJEK):
        return "kep"
    if eleje.startswith(b"{\\rtf"):
        return "rtf"
    if ut.suffix.lower() in (".txt", ".csv"):
        return "szoveg"
    return "ismeretlen"


def kinyer_barmi(tartalom: bytes) -> str | None:
    """PDF, DOCX, XLSX vagy DOC → szöveg; None, ha a formátum nem alakítható (vagy nincs hozzá átalakító)."""
    if tartalom.startswith(b"%PDF"):
        return kinyer(tartalom)
    if tartalom.startswith(b"PK"):
        szoveg = kinyer_docx(tartalom)
        return szoveg if szoveg is not None else kinyer_xlsx(tartalom)
    if tartalom.startswith(b"\xd0\xcf\x11\xe0"):
        tipus = ole_tipus(tartalom)
        if tipus == "xls":
            return kinyer_xls(tartalom)
        if tipus == "ppt":
            return None
        return kinyer_doc(tartalom)
    return None


def letoltheto(url: str) -> bool:
    """A városi dokumentumok: a Nextcloud-megosztás és a régi honlap feltöltései (a Jogszabálytárat a hatalyos.py tölti)."""
    return "nextcloud" in url or "archiv.szentendre.hu/wp-content/uploads/" in url


def letoltesi_url(url: str) -> str:
    """A letöltési cím. A Nextcloud-megosztás linkje /download végződést kap; a mappán belüli fájl (public.php/dav/…)
    és a régi honlap feltöltései közvetlenül letölthetők."""
    if "/public.php/dav/" in url or "nextcloud" not in url:
        return url
    return url.split("?")[0].rstrip("/") + "/download"


HIANYZO_UJRAPROBA_NAP = 7  # a forrásnál nem létező (404) fájlt ennyi naponta próbáljuk újra, nem minden nap


def _nem_letezik(hiba: Exception) -> bool:
    """A forrás szerint a fájl nem létezik (404/410): nem átmeneti hiba, a forrás linkje rossz."""
    valasz = getattr(hiba, "response", None)
    return valasz is not None and getattr(valasz, "status_code", None) in (404, 410)


def _hianyzo_proba_esedekes(bejegyzes: dict | None) -> bool:
    if not bejegyzes:
        return True
    utolso = datetime.date.fromisoformat(bejegyzes["utolso_proba"])
    return (datetime.date.today() - utolso).days >= HIANYZO_UJRAPROBA_NAP


def _hianyzo_rogzit(tar: dict, kulcs: str, url: str) -> dict:
    ma = datetime.date.today().isoformat()
    b = tar.setdefault(kulcs, {"url": url, "ota": ma})
    b["utolso_proba"] = ma
    return b


RENDELET_ID_RE = re.compile(r"^rendelet-(\d{4})-(\d+)$")


def njt_potlas(t: dict, letolto=None) -> tuple[str, str, str] | None:
    """Ha a város egy rendeletnél nem létező fájlra hivatkozik (404), a szöveg a Nemzeti Jogszabálytárból: előbb az
    eredeti (első) időállapot, ha az nem érhető el, a ma hatályos egységes szerkezet. Visszaad: (szöveg, cím,
    időállapot) vagy None. Csak rendeletnél (a határozatok nincsenek a Jogszabálytárban)."""
    from .hatalyos import NJT, SZENTENDRE_KOD, njt_szoveg
    m = RENDELET_ID_RE.match(t.get("id", ""))
    if not m:
        return None
    ev, szam = m.group(1), int(m.group(2))
    letolto = letolto or http_get
    alap = f"{NJT}/jogszabaly/{ev}-{szam}-SP-{SZENTENDRE_KOD}"
    for url in (f"{alap}.0", alap):
        try:
            valasz = letolto(url, timeout=90)
            eredm = njt_szoveg(valasz.text)
        except Exception as e:  # noqa: BLE001
            log.info("Jogszabálytár-pótlás, %s: %s", url, e)
            continue
        if eredm and re.search(rf"\b{szam}/{ev}\b", eredm[1][:2000]):
            archiv.ment(valasz.content, azonosito=t["id"], url=url, forras="Nemzeti Jogszabálytár")
            return eredm[1], url, eredm[0]
    return None


def _njt_potol(t: dict, txt: Path, allapot: dict, eredmeny: dict) -> bool:
    """A 404-es rendelet szövegét a Jogszabálytárból pótolja; True, ha sikerült."""
    p = njt_potlas(t)
    if not p:
        return False
    szoveg, url, idoallapot = p
    txt.write_text(szoveg + "\n", encoding="utf-8")
    allapot[t["id"]] = {"sha256": hashlib.sha256(szoveg.encode()).hexdigest(), "karakter": len(szoveg),
                        "szoveg_forras": url, "szoveg_idoallapot": idoallapot}
    eredmeny.setdefault("njt_potolva", []).append(t["szam"])
    log.info("A(z) %s szövege a város oldalán nem létezik (404); pótolva a Jogszabálytárból: %s", t["szam"], url)
    return True


def mellekletek_archivalasa(listak: list, allapot: dict, korlat: int = MELLEKLET_KORLAT) -> dict:
    """A rendeletek és határozatok mellékletei az archívumba (szöveg nélkül; a kereshetővé tétel külön lépés).

    Egy mellékletet egyszer töltünk le (az állapotfájl „_mellekletek” kulcsa: URL → lenyomat); a lemezvédelem
    (archiv.lemez_engedi) megállítja, ha fogy a hely."""
    kesz = allapot.setdefault("_mellekletek", {})
    hianyzo = allapot.setdefault("_hianyzo_mellekletek", {})  # URL → {ota, utolso_proba}: a forrásnál 404
    e = {"letoltve": 0, "hibas": 0, "hatravan": 0, "lemez_megallitotta": False}
    hivatkozo: dict[str, str] = {}  # melléklet URL → a dokumentum száma (vagy azonosítója)
    for path in listak:
        if path.name.startswith("_"):
            continue
        for t in read_json(path, []):
            for url in t.get("mellekletek") or []:
                hivatkozo.setdefault(url, t.get("szam") or t["id"])
            for i, url in enumerate(t.get("mellekletek") or [], 1):
                if url in kesz or not letoltheto(url) or not _hianyzo_proba_esedekes(hianyzo.get(url)):
                    continue
                if e["letoltve"] >= korlat:
                    e["hatravan"] += 1
                    continue
                if not archiv.lemez_engedi(50_000_000):
                    e["lemez_megallitotta"] = True
                    e["hatravan"] += 1
                    continue
                try:
                    r = http_get(letoltesi_url(url), timeout=300)
                    rek = archiv.ment(r.content, azonosito=f"{t['id']}-m{i:02d}", url=url,
                                      forras="városi fájlmegosztó" if "nextcloud" in url else "archiv.szentendre.hu")
                except Exception as ex:  # noqa: BLE001
                    log.warning("Melléklet nem tölthető le: %s (%s)", url, ex)
                    if _nem_letezik(ex):
                        _hianyzo_rogzit(hianyzo, url, url)
                    else:
                        e["hibas"] += 1
                    continue
                kesz[url] = rek["sha256"]
                hianyzo.pop(url, None)
                e["letoltve"] += 1
    # Csak azok a hiányzó mellékletek számítanak, amelyekre ma is hivatkozik egy dokumentum (a régi, azóta javított vagy
    # levett hivatkozás kikerül), és a jelzésben ott, hogy melyik dokumentumé.
    for url in [u for u in hianyzo if u not in hivatkozo]:
        hianyzo.pop(url)
    e["forrasnal_hianyzik"] = sorted(f"{hivatkozo[u]} melléklete: {u}" for u in hianyzo)
    if e["lemez_megallitotta"]:
        log.warning("Mellékletek: a lemezvédelem megállította a letöltést (hátravan %s).", e["hatravan"])
    return e


def run(force: bool = False, oldalak: bool = False, korlat: int = LETOLTES_KORLAT) -> dict:
    """force: mindent újratölt; oldalak: a régi (oldalhatár nélküli) szövegeket újra kinyeri, lehetőleg az archívumból."""
    (ADATOK / "szoveg").mkdir(parents=True, exist_ok=True)
    allapot = read_json(ALLAPOT, {})
    eredmeny = {"frissitett": [], "hibas": [], "szkennelt": [], "uj_valtozat": [], "hatravan": 0,
                "forrasnal_hianyzik": []}
    hianyzo = allapot.setdefault("_hianyzo", {})  # dokumentum-azonosító → {url, ota, utolso_proba}: a forrásnál 404
    # A legújabb évfolyamok elöl: a korlát miatt a friss dokumentumok mindig sorra kerülnek.
    listak = [p for mappa in ("rendeletek", "hatarozatok", "tervezetek", "hatalyos")
              for p in sorted((ADATOK / mappa).glob("*.json"), reverse=True)]
    letoltve = 0
    urlek = {t["id"]: t.get("url", "") for path in listak if not path.name.startswith("_") for t in read_json(path, [])}
    eredmeny["athozva"] = archiv.athoz_gyorsitotarbol(CACHE, urlek)  # egyszeri átállás a régi data/cache/-ből
    for path in listak:
        if path.name.startswith("_"):
            continue
        for t in read_json(path, []):
            if not letoltheto(t.get("url", "")):
                continue  # nincs link, vagy nem városi dokumentum (pl. Jogszabálytár: hatalyos.py tölti le)
            txt = ADATOK / "szoveg" / f"{t['id']}.txt"
            if txt.exists() and not force and not oldalak:
                continue  # a kihirdetett rendelet/határozat szövege nem változik; --force újratölti
            nincs = allapot.get(t["id"], {}).get("nincs_szoveg")
            ujraprobal = nincs == DOC_FEJ and ((doc_atalakito() and not allapot[t["id"]].get("atalakito_probalva"))
                                               or allapot[t["id"]].get("kinyero", 1) < KINYERO_VERZIO)
            if nincs and not force and not ujraprobal:
                continue  # már letöltöttük (archívumban van), de nem alakítható szöveggé
            if oldalak and txt.exists() and "\f" in txt.read_text(encoding="utf-8"):
                continue  # már oldalhatárokkal készült
            meglevo = archiv.legutobbi(t["id"]) if (oldalak or ujraprobal) else None
            if meglevo is not None:
                tartalom = meglevo  # --oldalak: újrafeldolgozás az archivált fájlból, letöltés nélkül
            else:
                h = hianyzo.get(t["id"])
                if h and h.get("url") == t["url"] and not _hianyzo_proba_esedekes(h) and not force:
                    if not _njt_potol(t, txt, allapot, eredmeny):
                        eredmeny["forrasnal_hianyzik"].append(t["szam"])
                    continue
                if letoltve >= korlat:
                    eredmeny["hatravan"] += 1
                    continue
                letoltve += 1
                try:
                    tartalom = http_get(letoltesi_url(t["url"]), timeout=120).content
                except Exception as e:  # noqa: BLE001
                    log.warning("Nem tölthető le: %s (%s)", t["szam"], e)
                    if _nem_letezik(e):
                        if h and h.get("url") != t["url"]:
                            hianyzo.pop(t["id"], None)  # új link, az is rossz: újrakezdjük a számlálást
                        _hianyzo_rogzit(hianyzo, t["id"], t["url"])
                        if not _njt_potol(t, txt, allapot, eredmeny):
                            eredmeny["forrasnal_hianyzik"].append(t["szam"])
                    else:
                        eredmeny["hibas"].append(t["szam"])
                    continue
                hianyzo.pop(t["id"], None)
            lenyomat = hashlib.sha256(tartalom).hexdigest()
            forras = "városi fájlmegosztó" if "nextcloud" in t["url"] else "archiv.szentendre.hu"
            if archiv.ment(tartalom, azonosito=t["id"], url=t["url"], forras=forras)["uj_valtozat"] \
                    and t["id"] in allapot and allapot[t["id"]].get("sha256") != lenyomat:
                eredmeny["uj_valtozat"].append(t["szam"])  # a forrás kicserélte a fájlt: a régi is megmarad
            szoveg = kinyer_barmi(tartalom)
            if szoveg is None:
                log.warning("Nem alakítható szöveggé (formátum vagy hiányzó átalakító): %s", t["szam"])
                eredmeny["hibas"].append(t["szam"])
                allapot[t["id"]] = {"sha256": lenyomat, "karakter": 0, "nincs_szoveg": tartalom[:4].hex(),
                                    "atalakito_probalva": doc_atalakito(), "kinyero": KINYERO_VERZIO}  # ha később lesz antiword, újrapróbáljuk
                continue
            if len(szoveg) < 200:
                # Szkennelt PDF: OCR kell hozzá (következő verzió).
                eredmeny["szkennelt"].append(t["szam"])
            txt.write_text(szoveg + "\n", encoding="utf-8")
            allapot[t["id"]] = {"sha256": lenyomat, "karakter": len(szoveg)}
            eredmeny["frissitett"].append(t["szam"])
    eredmeny["mellekletek"] = mellekletek_archivalasa(listak, allapot)
    write_json(ALLAPOT, allapot)
    log.info("Szövegek: frissítve %s, hibás %s, szkennelt %s, hátravan (korlát miatt) %s",
             len(eredmeny["frissitett"]), eredmeny["hibas"], eredmeny["szkennelt"], eredmeny["hatravan"])
    return eredmeny


if __name__ == "__main__":
    setup_logging()
    run(force="--force" in sys.argv, oldalak="--oldalak" in sys.argv)
