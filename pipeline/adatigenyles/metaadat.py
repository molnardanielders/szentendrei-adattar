# SPDX-License-Identifier: EUPL-1.2
"""A kapott iratok beágyazott tulajdonságai (metaadatai).

A metaadat önálló információforrás az adatszolgáltatás folyamatáról: mikor készült ténylegesen
egy kimutatás, mely kérdésekhez készült munkalap, milyen szoftver állította elő, van-e rajta aláírás.

Óvatosan kell értelmezni:
- az üres szerzői mező nem jelent szándékos törlést (exportáló rendszerek rutinszerűen üresen hagyják);
- a létrehozási idő olykor a sablon másolásának ideje, nem a tartalomé;
- a módosítási idő minden mentéskor frissül, érdemi változtatás nélkül is;
- az időzónák miatt órás eltérés lehet;
- a metaadat nem bizonyít szándékot, csak a folyamat időbeli lefutását mutatja.
Ezért a metaadatból nem lesz jelzéspont: megfigyelésként kerül az ügy eseményei közé, emberi értékelésre.
"""
import datetime
import io
import re
import xml.etree.ElementTree as ET
import zipfile

NS = {
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
    "s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
}
OVATOSAN = ("Az üres szerzői mező nem jelent szándékos törlést; a létrehozási idő lehet a sablon másolásáé; "
            "a módosítási idő minden mentéskor frissül; időzóna-eltérés lehetséges; a metaadat nem bizonyít szándékot.")


def _iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.isoformat(timespec="seconds") + " (időzóna nélkül)"
    return dt.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def _pdf_datum(s):
    """PDF-dátum: D:YYYYMMDDHHmmSS+HH'mm' → datetime (időzónával, ha van)."""
    if not s:
        return None
    m = re.match(r"D?:?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?([Zz+\-])?(\d{2})?'?(\d{2})?", str(s))
    if not m:
        return None
    y, mo, d, h, mi, se, z, zh, zm = m.groups()
    dt = datetime.datetime(int(y), int(mo or 1), int(d or 1), int(h or 0), int(mi or 0), int(se or 0))
    if z in ("Z", "z"):
        return dt.replace(tzinfo=datetime.timezone.utc)
    if z in ("+", "-") and zh:
        off = datetime.timedelta(hours=int(zh), minutes=int(zm or 0))
        return dt.replace(tzinfo=datetime.timezone(off if z == "+" else -off))
    return dt


def _w3c(s):
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _pdf(tartalom: bytes) -> dict:
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(tartalom))
    meta = r.metadata or {}
    root = r.trailer["/Root"]
    alairas = False
    try:
        af = root.get("/AcroForm")
        if af is not None:
            af = af.get_object()
            alairas = bool(int(af.get("/SigFlags", 0)) & 1) or any(
                f.get_object().get("/FT") == "/Sig" for f in af.get("/Fields", []))
    except Exception:  # noqa: BLE001
        pass
    return {"letrehozva": _iso(_pdf_datum(meta.get("/CreationDate"))),
            "modositva": _iso(_pdf_datum(meta.get("/ModDate"))),
            "szerzo": (meta.get("/Author") or "").strip() or None,
            "alkalmazas": " / ".join(x for x in [(meta.get("/Creator") or "").strip(), (meta.get("/Producer") or "").strip()] if x) or None,
            "oldalak_vagy_lapok": len(r.pages), "alairas": alairas}


def _ooxml(tartalom: bytes) -> dict:
    z = zipfile.ZipFile(io.BytesIO(tartalom))
    nevek = set(z.namelist())
    e = {}
    if "docProps/core.xml" in nevek:
        c = ET.fromstring(z.read("docProps/core.xml"))
        t = lambda p: (c.findtext(p, namespaces=NS) or "").strip() or None  # noqa: E731
        e.update(letrehozva=_iso(_w3c(t("dcterms:created"))), modositva=_iso(_w3c(t("dcterms:modified"))),
                 szerzo=t("dc:creator"), utolso_modosito=t("cp:lastModifiedBy"))
    if "docProps/app.xml" in nevek:
        a = ET.fromstring(z.read("docProps/app.xml"))
        app = " ".join(x for x in [(a.findtext("ep:Application", namespaces=NS) or "").strip(),
                                    (a.findtext("ep:AppVersion", namespaces=NS) or "").strip()] if x)
        e["alkalmazas"] = app or None
    if "xl/workbook.xml" in nevek:
        w = ET.fromstring(z.read("xl/workbook.xml"))
        e["lapok"] = [s.get("name") for s in w.findall("s:sheets/s:sheet", NS)]
    if "docProps/custom.xml" in nevek:
        e["egyedi_tulajdonsagok"] = True  # pl. dokumentumtárra (SharePoint stb.) utaló beágyazott séma
    e["alairas"] = any(n.startswith("_xmlsignatures/") for n in nevek)
    return e


def kinyer(fajlnev: str, tartalom: bytes) -> dict:
    kit = fajlnev.rsplit(".", 1)[-1].lower() if "." in fajlnev else ""
    try:
        if tartalom.startswith(b"%PDF") or kit == "pdf":
            m = _pdf(tartalom)
        elif kit in ("xlsx", "xlsm", "docx", "pptx"):
            m = _ooxml(tartalom)
        else:
            return {}
    except Exception as hiba:  # noqa: BLE001
        return {"hiba": f"A metaadat nem olvasható: {hiba}"}
    m["ovatosan"] = OVATOSAN
    return m


def megfigyelesek(meta: dict, fajl: str, hatarido: str | None, erkezett: datetime.date) -> list[str]:
    """Tényszerű megfigyelések egy irat időbélyegeiből, értékelés nélkül."""
    ki = []
    keszult = meta.get("modositva") or meta.get("letrehozva")
    if keszult and hatarido:
        try:
            k = datetime.date.fromisoformat(keszult[:10])
            h = datetime.date.fromisoformat(hatarido[:10])
            if k <= h < erkezett:
                ki.append(f"{fajl}: a beágyazott időbélyeg szerint {k.isoformat()}-án készült el, "
                          f"{(h - k).days} nappal a határidő ({h.isoformat()}) előtt; a levél {erkezett.isoformat()}-án érkezett.")
            elif k <= erkezett:
                ki.append(f"{fajl}: a beágyazott időbélyeg szerint {k.isoformat()}-án készült, a levél {erkezett.isoformat()}-án érkezett.")
        except ValueError:
            pass
    if meta.get("lapok"):
        ki.append(f"{fajl}: munkalapok: {', '.join(meta['lapok'])}. Érdemes összevetni a kérdések pontjaival.")
    if meta.get("alairas"):
        ki.append(f"{fajl}: elektronikus aláírást vagy aláírási mezőt tartalmaz.")
    return ki
