# SPDX-License-Identifier: EUPL-1.2
"""Fiókok és javítások a szentendrei API webappban (/app/): belépés jelszó nélkül, tárolt javítások, jóváhagyás, pontok.

Miért: a javításokat ellenőrzött körülmények között kell tárolni és feldolgozni, és tudni kell, ki küldte (később a
fórum modulhoz is). A funkció embereknek készül, nem gépeknek: nincs jelszó, nincs bonyolultság.

Belépés: a látogató megadja az e-mail-címét; levelet kap egy linkkel és egy 6 jegyű kóddal (60 percig érvényes, egyszer
használható). A link vagy a kód után 30 napig be van lépve (munkamenet). A kód azért kell, mert iPhone-on a
főképernyőre tett app és a Safari külön tárol: ott a link a böngészőben nyílik meg, a kódot az appba lehet beírni.
A tokenekből csak a SHA-256 lenyomatot tároljuk.

Név: alapból „Javító #123456” (véletlen számsor); a felhasználó átírhatja becenévre vagy a valódi nevére.

Javítás: a beküldés az adatbázisba kerül „ellenőrzésre vár” állapotban; az adminisztrátor (ADMIN_EMAILS) a webapp
Jóváhagyás lapján elfogadja vagy elveti. Az elfogadott javítások név és e-mail nélkül kikerülnek a nyilvános
<adattár>/api/v1/emberi-javitasok.json fájlba: ebből jelöli a közterület oldala, hogy emberi javítás történt, és a
névfeloldó (pipeline/nevfeloldas.py) emberi döntésként használja őket.

Pontok (a befektetett munka szerint, 2026-12-28): választás vagy pont a térképen 1, szöveges leírás (legalább 20 betű) 3,
fotó 5; egy javítás pontja ezek összege. Csak az elfogadott javítás pontja számít; a pontokat csak a felhasználó látja.

Fotó: a telefon kicsinyíti és elhomályosíthatja; a fotó helyadatát (GPS, készítés ideje) a telefon az eredeti
fájlból olvassa ki, és külön küldi; a szerver a képet metaadat nélkül újrakódolva tárolja, a helyadatot az adatbázisban.
A képfájlt a döntés után, legkésőbb 30 nap múlva töröljük; a metaadat (helyadatos fotó volt, hol, mikor) megmarad.

Tárolás: SQLite, alapból data/fiokok/ (JAVITAS_ADAT); a gitbe soha nem kerül, a nyilvános adattárba sem.
"""
import datetime
import hashlib
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter()

MUNKAMENET_NAP = 30
LINK_PERC = 60
KOD_PROBA = 5
FOTO_NAP = 30
PONT_VALASZTAS, PONT_SZOVEG, PONT_FOTO = 1, 3, 5
SZOVEG_MIN = 20  # ennyi betűtől számít szöveges leírásnak
SZENTENDRE = (47.55, 47.80, 18.85, 19.20)  # dél, észak, nyugat, kelet

_zar = threading.Lock()
_belepes_ip: dict[str, deque] = defaultdict(deque)
_belepes_email: dict[str, deque] = defaultdict(deque)


def adat_dir() -> Path:
    alap = Path(__file__).resolve().parents[1] / "data" / "fiokok"
    d = Path(os.environ.get("JAVITAS_ADAT") or alap)
    (d / "fotok").mkdir(parents=True, exist_ok=True)
    return d


SEMA = """
CREATE TABLE IF NOT EXISTS felhasznalo (
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, nev TEXT NOT NULL,
  letrehozva TEXT NOT NULL, utolso_belepes TEXT);
CREATE TABLE IF NOT EXISTS belepo (
  token TEXT PRIMARY KEY, kod TEXT NOT NULL, felhasznalo_id INTEGER NOT NULL, lejar REAL NOT NULL,
  probak INTEGER NOT NULL DEFAULT 0, felhasznalva INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS munkamenet (
  token TEXT PRIMARY KEY, felhasznalo_id INTEGER NOT NULL, lejar REAL NOT NULL);
CREATE TABLE IF NOT EXISTS javitas (
  id INTEGER PRIMARY KEY, felhasznalo_id INTEGER NOT NULL, tetel TEXT NOT NULL, tetel_cim TEXT,
  valasz TEXT, szoveg TEXT, lat REAL, lon REAL, honnan TEXT, letrehozva TEXT NOT NULL,
  allapot TEXT NOT NULL DEFAULT 'var', dontes_ido TEXT, dontes_megj TEXT, pont INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS foto (
  id INTEGER PRIMARY KEY, javitas_id INTEGER NOT NULL, fajl TEXT, lat REAL, lon REAL, keszult TEXT,
  helyadat INTEGER NOT NULL DEFAULT 0, letrehozva TEXT NOT NULL, torolve TEXT, hely_forras TEXT);
CREATE INDEX IF NOT EXISTS javitas_allapot ON javitas(allapot);
CREATE INDEX IF NOT EXISTS javitas_felh ON javitas(felhasznalo_id);
"""


def db() -> sqlite3.Connection:
    con = sqlite3.connect(adat_dir() / "javitasok.sqlite", timeout=10)
    con.row_factory = sqlite3.Row
    con.executescript(SEMA)
    oszlopok = {r[1] for r in con.execute("PRAGMA table_info(foto)")}
    if "hely_forras" not in oszlopok:  # 2027-01-02: honnan van a fotó helye (a régebbi adatbázisban még nincs ilyen oszlop)
        con.execute("ALTER TABLE foto ADD COLUMN hely_forras TEXT")
    return con


def _hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _most() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _alap_url() -> str:
    return os.environ.get("SZENTENDREI_ALAP", "https://szentendrei.hu").rstrip("/")


def admin_emailek() -> set[str]:
    return {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}


def pontszam(valasz: str, pont, szoveg: str, fotok: int) -> int:
    """Egy javítás pontja a befektetett munka szerint: választás/pont 1, szöveg 3, fotó 5 (összeadva)."""
    p = PONT_VALASZTAS if (valasz or pont) else 0
    if len(re.sub(r"\W", "", szoveg or "")) >= SZOVEG_MIN:
        p += PONT_SZOVEG
    if fotok:
        p += PONT_FOTO
    return p


def level(cimzett: str, targy: str, szoveg: str) -> bool:
    """Egyszerű szöveges levél a projekt címéről (a beállítás a riasztásé: /etc/szentendrei/env)."""
    import smtplib
    from email.message import EmailMessage
    from email.utils import formatdate, make_msgid

    from pipeline.riasztas import _env
    felado = _env("FELADO") or os.environ.get("AI_EMAIL", "")
    if os.environ.get("RIASZTAS_KULDES") != "1" or not felado or not _env("SMTP_HOST"):
        return False
    m = EmailMessage()
    m["From"] = f"szentendrei.hu <{felado}>"
    m["To"] = cimzett
    m["Subject"] = targy
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=felado.split("@")[-1])
    m.set_content(szoveg)
    try:
        with smtplib.SMTP_SSL(_env("SMTP_HOST"), int(_env("SMTP_PORT", "465")), timeout=30) as s:
            s.login(_env("SMTP_USER", felado), _env("SMTP_PASS"))
            s.send_message(m)
        return True
    except Exception as e:  # noqa: BLE001
        import logging
        logging.getLogger("szentendrei").error("A levél nem ment el: %s", e)
        return False


def _korlat(q: deque, db_: int, ablak: int, uzenet: str) -> None:
    most = time.time()
    while q and most - q[0] > ablak:
        q.popleft()
    if len(q) >= db_:
        raise HTTPException(429, uzenet)
    q.append(most)


def takarit(con: sqlite3.Connection) -> int:
    """Lejárt belépők és munkamenetek; a döntés utáni vagy 30 napnál régebbi fotók fájlja. A törölt fotók száma."""
    most = time.time()
    con.execute("DELETE FROM belepo WHERE lejar < ?", (most - 86400,))
    con.execute("DELETE FROM munkamenet WHERE lejar < ?", (most,))
    hatar = (datetime.datetime.now().astimezone() - datetime.timedelta(days=FOTO_NAP)).isoformat(timespec="seconds")
    sorok = con.execute(
        "SELECT f.id, f.fajl FROM foto f JOIN javitas j ON j.id = f.javitas_id "
        "WHERE f.torolve IS NULL AND (j.allapot != 'var' OR f.letrehozva < ?)", (hatar,)).fetchall()
    for s in sorok:
        if s["fajl"]:
            (adat_dir() / "fotok" / s["fajl"]).unlink(missing_ok=True)
        con.execute("UPDATE foto SET fajl = NULL, torolve = ? WHERE id = ?", (_most(), s["id"]))
    con.commit()
    return len(sorok)


def felhasznalo(authorization: str | None, kotelezo: bool = True) -> dict | None:
    """A bejelentkezett felhasználó a „Bearer <token>” fejlécből; None, ha nincs (vagy 401, ha kötelező)."""
    t = (authorization or "").removeprefix("Bearer ").strip()
    if t:
        with db() as con:
            s = con.execute("SELECT f.* FROM munkamenet m JOIN felhasznalo f ON f.id = m.felhasznalo_id "
                            "WHERE m.token = ? AND m.lejar > ?", (_hash(t), time.time())).fetchone()
            if s:
                f = dict(s)
                f["admin"] = f["email"].lower() in admin_emailek()
                return f
    if kotelezo:
        raise HTTPException(401, "Kérjük, lépjen be.")
    return None


# --- belépés ---------------------------------------------------------------------------------------------------------

class Belepes(BaseModel):
    email: str = Field(max_length=200)
    weboldal: str = ""  # csapda a robotoknak


class Megerosites(BaseModel):
    token: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=200)
    kod: str = Field(default="", max_length=12)


@router.post("/api/v1/fiok/belepes")
def belepes(b: Belepes, request: Request):
    from api.app import kliens_ip
    email = b.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", email):
        raise HTTPException(422, "Az e-mail-cím formátuma nem jó.")
    valasz = {"ok": True, "uzenet": "Elküldtük a belépő linket és a kódot. Nézze meg a postafiókját (a levélszemétben is)."}
    if b.weboldal:
        return valasz
    with _zar:
        _korlat(_belepes_ip[kliens_ip(request)], 6, 3600, "Túl sok belépési kérés. Kérjük, próbálja később.")
        _korlat(_belepes_email[email], 3, 3600, "Erre a címre nemrég küldtünk linket. Kérjük, nézze meg a postafiókját.")
    token, kod = secrets.token_urlsafe(32), f"{secrets.randbelow(1_000_000):06d}"
    with db() as con:
        sor = con.execute("SELECT id FROM felhasznalo WHERE email = ?", (email,)).fetchone()
        if sor:
            fid = sor["id"]
        else:
            fid = con.execute("INSERT INTO felhasznalo (email, nev, letrehozva) VALUES (?, ?, ?)",
                              (email, f"Javító #{secrets.randbelow(900_000) + 100_000}", _most())).lastrowid
        con.execute("UPDATE belepo SET felhasznalva = 1 WHERE felhasznalo_id = ?", (fid,))  # a régi link már nem jó
        con.execute("INSERT INTO belepo (token, kod, felhasznalo_id, lejar) VALUES (?, ?, ?, ?)",
                    (_hash(token), _hash(kod), fid, time.time() + LINK_PERC * 60))
        con.commit()
    link = f"{_alap_url()}/app/?belepes={token}"
    szoveg = (f"Jó napot kívánunk!\n\nA szentendrei API alkalmazásba ezzel a linkkel léphet be:\n\n{link}\n\n"
              f"Vagy írja be az alkalmazásba ezt a kódot: {kod}\n\n"
              f"A link és a kód {LINK_PERC} percig érvényes, és csak egyszer használható. Belépés után {MUNKAMENET_NAP} "
              "napig nem kell újra belépnie.\n\nHa nem Ön kérte, nincs teendője: a levelet nyugodtan törölheti.\n\n"
              "szentendrei.hu – független, állampolgári kezdeményezés, nem az önkormányzat oldala.\n"
              f"Adatkezelés: {_alap_url()}/adatkezeles\n")
    if not level(email, f"Belépés a szentendrei API alkalmazásba (kód: {kod})", szoveg):
        raise HTTPException(503, "A levelet most nem sikerült elküldeni. Kérjük, próbálja újra később.")
    return valasz


@router.post("/api/v1/fiok/megerosites")
def megerosites(m: Megerosites):
    with db() as con:
        if m.token:
            s = con.execute("SELECT * FROM belepo WHERE token = ?", (_hash(m.token.strip()),)).fetchone()
        else:
            s = con.execute("SELECT b.* FROM belepo b JOIN felhasznalo f ON f.id = b.felhasznalo_id WHERE f.email = ? "
                            "AND b.felhasznalva = 0 ORDER BY b.lejar DESC LIMIT 1", (m.email.strip().lower(),)).fetchone()
            if s:
                con.execute("UPDATE belepo SET probak = probak + 1 WHERE token = ?", (s["token"],))
                con.commit()
                if s["probak"] >= KOD_PROBA or not secrets.compare_digest(s["kod"], _hash(re.sub(r"\D", "", m.kod))):
                    raise HTTPException(422, "A kód nem jó, vagy lejárt. Kérjen új belépő levelet.")
        if not s or s["felhasznalva"] or s["lejar"] < time.time():
            raise HTTPException(422, "A belépő link lejárt vagy már felhasználták. Kérjen újat.")
        con.execute("UPDATE belepo SET felhasznalva = 1 WHERE token = ?", (s["token"],))
        munkamenet = secrets.token_urlsafe(32)
        con.execute("INSERT INTO munkamenet (token, felhasznalo_id, lejar) VALUES (?, ?, ?)",
                    (_hash(munkamenet), s["felhasznalo_id"], time.time() + MUNKAMENET_NAP * 86400))
        con.execute("UPDATE felhasznalo SET utolso_belepes = ? WHERE id = ?", (_most(), s["felhasznalo_id"]))
        con.commit()
    return {"ok": True, "token": munkamenet, "lejar_nap": MUNKAMENET_NAP}


@router.post("/api/v1/fiok/kilepes")
def kilepes(authorization: str | None = Header(default=None)):
    t = (authorization or "").removeprefix("Bearer ").strip()
    with db() as con:
        con.execute("DELETE FROM munkamenet WHERE token = ?", (_hash(t),))
        con.commit()
    return {"ok": True}


@router.get("/api/v1/fiok")
def fiok(authorization: str | None = Header(default=None)):
    f = felhasznalo(authorization)
    with db() as con:
        j = [dict(r) for r in con.execute(
            "SELECT id, tetel, tetel_cim, valasz, allapot, pont, letrehozva, dontes_megj, "
            "(SELECT COUNT(*) FROM foto WHERE javitas_id = javitas.id) AS fotok FROM javitas "
            "WHERE felhasznalo_id = ? ORDER BY id DESC LIMIT 100", (f["id"],))]
        o = con.execute("SELECT COALESCE(SUM(CASE WHEN allapot = 'elfogadva' THEN pont END), 0) AS pont, "
                        "COALESCE(SUM(CASE WHEN allapot = 'var' THEN pont END), 0) AS fuggo, COUNT(*) AS db "
                        "FROM javitas WHERE felhasznalo_id = ?", (f["id"],)).fetchone()
    return {"nev": f["nev"], "email": f["email"], "admin": f["admin"], "pont": o["pont"], "fuggo_pont": o["fuggo"],
            "javitasok_szama": o["db"], "javitasok": j,
            "pontozas": {"valasztas": PONT_VALASZTAS, "szoveg": PONT_SZOVEG, "foto": PONT_FOTO, "szoveg_min": SZOVEG_MIN}}


class Nev(BaseModel):
    nev: str = Field(min_length=2, max_length=40)


@router.post("/api/v1/fiok/nev")
def nev_valtoztatas(n: Nev, authorization: str | None = Header(default=None)):
    f = felhasznalo(authorization)
    nev = " ".join(n.nev.split())
    if len(nev) < 2 or "@" in nev or re.search(r"https?:|www\.", nev, re.I) or re.search(r"[<>{}\[\]\\]", nev):
        raise HTTPException(422, "Ez a név nem használható. 2–40 betű, e-mail-cím és link nélkül.")
    with db() as con:
        con.execute("UPDATE felhasznalo SET nev = ? WHERE id = ?", (nev, f["id"]))
        con.commit()
    return {"ok": True, "nev": nev}


# --- javítás ---------------------------------------------------------------------------------------------------------

class Foto(BaseModel):
    kep: str = Field(max_length=3_500_000)  # base64 (data URL), a telefon már kicsinyítette
    lat: float | None = None  # a fotó helyadata az eredeti fájlból (EXIF GPS), ha volt
    lon: float | None = None
    keszult: str = Field(default="", max_length=40)  # az eredeti fájl készítési ideje (EXIF)
    # honnan van a hely: "foto" = a fájl saját helyadata (EXIF GPS); "telefon" = a telefon helye az app kamerájával
    # fotózáskor (a böngésző a fájlból gyakran kiveszi a helyadatot, ezért a fotózás pillanatában kérdezzük le)
    hely_forras: str = Field(default="", max_length=10)


class Javitas(BaseModel):
    tetel: str = Field(max_length=80)
    valasz: str = Field(default="", max_length=200)
    szoveg: str = Field(default="", max_length=1500)
    pont: list[float] | None = Field(default=None, min_length=2, max_length=2)
    fotok: list[Foto] = Field(default_factory=list, max_length=3)
    kep_hozzajarulas: bool = False
    honnan: str = Field(default="app", max_length=10)


def _szentendren(lat, lon) -> bool:
    return lat is not None and lon is not None and SZENTENDRE[0] <= lat <= SZENTENDRE[1] and SZENTENDRE[2] <= lon <= SZENTENDRE[3]


@router.post("/api/v1/javitas")
def javitas_bekuld(j: Javitas, authorization: str | None = Header(default=None)):
    from api.app import _tiszta, kep_feldolgoz
    from pipeline.common import SITE_API, read_json
    f = felhasznalo(authorization)
    tetelek = {t["id"]: t.get("cim", "") for t in (read_json(SITE_API / "parkolasi-zonak.json") or {}).get("javitas", [])}
    tetelek.update({t["id"]: f"„{t.get('eredeti', '')}”" for t in (read_json(SITE_API / "kozterulet-nevek.json") or {})
                    .get("tetelek", []) if t.get("id")})
    if j.tetel not in tetelek:
        raise HTTPException(422, "Ismeretlen tétel. Kérjük, frissítse az alkalmazást.")
    if j.fotok and not j.kep_hozzajarulas:
        raise HTTPException(422, "Fotó küldéséhez kérjük, erősítse meg, hogy nincs rajta felismerhető ember vagy rendszám.")
    valasz, szoveg = _tiszta(j.valasz), _tiszta(j.szoveg)
    if j.pont and not _szentendren(*j.pont):
        raise HTTPException(422, "A jelölt pont Szentendrén kívül esik.")
    kepek = [kep_feldolgoz(x.kep) for x in j.fotok]  # ellenőrzés és újrakódolás metaadat nélkül
    if not (valasz or szoveg or j.pont or kepek):
        raise HTTPException(422, "Kérjük, válasszon, jelöljön a térképen, írjon le valamit, vagy küldjön fotót.")
    pont = pontszam(valasz, j.pont, szoveg, len(kepek))
    with db() as con:
        jid = con.execute(
            "INSERT INTO javitas (felhasznalo_id, tetel, tetel_cim, valasz, szoveg, lat, lon, honnan, letrehozva, pont) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (f["id"], j.tetel, tetelek[j.tetel], valasz, szoveg, *(j.pont or (None, None)), j.honnan[:10], _most(), pont)).lastrowid
        for i, (x, adat) in enumerate(zip(j.fotok, kepek), 1):
            fajl = f"{jid}-{i}-{secrets.token_hex(4)}.jpg"
            (adat_dir() / "fotok" / fajl).write_bytes(adat)
            hely = x.lat is not None and x.lon is not None and -90 <= x.lat <= 90 and -180 <= x.lon <= 180
            forras = (x.hely_forras if x.hely_forras in ("foto", "telefon") else "foto") if hely else None
            con.execute("INSERT INTO foto (javitas_id, fajl, lat, lon, keszult, helyadat, letrehozva, hely_forras) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (jid, fajl, x.lat if hely else None, x.lon if hely else None, _tiszta(x.keszult)[:40], int(hely), _most(),
                         forras))
        con.commit()
        takarit(con)
    for cim in admin_emailek():  # értesítés: új javítás vár jóváhagyásra (a tartalom a webappban, nem a levélben)
        level(cim, f"[szentendrei.hu] Új javítás vár jóváhagyásra: {tetelek[j.tetel]}"[:180],
              f"Új javítás érkezett ({f['nev']}): {tetelek[j.tetel]}\nVálasz: {valasz or '–'}\nFotó: {len(kepek)} db\n\n"
              f"Jóváhagyás: {_alap_url()}/app/#jovahagyas\n")
    return {"ok": True, "id": jid, "pont": pont,
            "uzenet": f"Köszönjük! A javítást megkaptuk; ha elfogadjuk, {pont} pontot ér."}


# --- jóváhagyás (adminisztrátor) ---------------------------------------------------------------------------------------

def _admin(authorization: str | None) -> dict:
    f = felhasznalo(authorization)
    if not f["admin"]:
        raise HTTPException(403, "Ehhez nincs jogosultsága.")
    return f


@router.get("/api/v1/admin/javitasok")
def admin_lista(allapot: str = "var", authorization: str | None = Header(default=None)):
    _admin(authorization)
    if allapot not in ("var", "elfogadva", "elvetve"):
        raise HTTPException(422, "Ismeretlen állapot.")
    with db() as con:
        takarit(con)
        sorok = [dict(r) for r in con.execute(
            "SELECT j.*, f.nev AS bekuldo FROM javitas j JOIN felhasznalo f ON f.id = j.felhasznalo_id "
            "WHERE j.allapot = ? ORDER BY j.id DESC LIMIT 200", (allapot,))]
        for s in sorok:
            s["fotok"] = [dict(r) for r in con.execute(
                "SELECT id, lat, lon, keszult, helyadat, hely_forras, fajl IS NOT NULL AS van FROM foto WHERE javitas_id = ?", (s["id"],))]
    return {"javitasok": sorok}


@router.get("/api/v1/admin/foto/{fid}")
def admin_foto(fid: int, authorization: str | None = Header(default=None)):
    from fastapi.responses import Response
    _admin(authorization)
    with db() as con:
        s = con.execute("SELECT fajl FROM foto WHERE id = ?", (fid,)).fetchone()
    if not s or not s["fajl"] or not (adat_dir() / "fotok" / s["fajl"]).exists():
        raise HTTPException(404, "A fotó már nincs meg (a döntés után, legkésőbb 30 nap múlva töröljük).")
    return Response((adat_dir() / "fotok" / s["fajl"]).read_bytes(), media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store"})


class Dontes(BaseModel):
    allapot: str = Field(pattern="^(elfogadva|elvetve)$")
    megjegyzes: str = Field(default="", max_length=500)


@router.post("/api/v1/admin/javitas/{jid}")
def admin_dontes(jid: int, d: Dontes, authorization: str | None = Header(default=None)):
    _admin(authorization)
    with db() as con:
        if not con.execute("SELECT 1 FROM javitas WHERE id = ?", (jid,)).fetchone():
            raise HTTPException(404, "Nincs ilyen javítás.")
        con.execute("UPDATE javitas SET allapot = ?, dontes_ido = ?, dontes_megj = ? WHERE id = ?",
                    (d.allapot, _most(), d.megjegyzes.strip(), jid))
        con.commit()
        takarit(con)  # a döntés után a fotó fájlja törlődik, a metaadata megmarad
        kiir(con)
    return {"ok": True}


# --- nyilvános kivonat: az elfogadott emberi javítások, név és e-mail nélkül ----------------------------------------

def emberi_kozterulet(valasz: str, eredeti: str) -> tuple[str | None, str]:
    """Az elfogadott válaszból: melyik közterületre vonatkozik a név, és milyen döntés ez a névfeloldónak."""
    m = re.match(r"^(.+): erről van szó$", valasz or "")
    if m:
        return m.group(1).strip(), "helyes"
    if (valasz or "").startswith("Létező közterület"):
        return eredeti, "valodi"
    if (valasz or "").startswith("Nem közterület"):
        return None, "nem_kozterulet"
    return None, ""


def kiir(con: sqlite3.Connection) -> int:
    from pipeline.common import SITE_API, read_json, write_json
    nevek = {t["id"]: t for t in (read_json(SITE_API / "kozterulet-nevek.json") or {}).get("tetelek", []) if t.get("id")}
    tetelek = []
    for r in con.execute("SELECT j.*, (SELECT COUNT(*) FROM foto WHERE javitas_id = j.id) AS fotok, "
                         "(SELECT COUNT(*) FROM foto WHERE javitas_id = j.id AND helyadat = 1) AS helyfotok "
                         "FROM javitas j WHERE allapot = 'elfogadva' ORDER BY dontes_ido"):
        t = {"tetel": r["tetel"], "tipus": "nev" if r["tetel"].startswith("nev-") else "parkolas", "cim": r["tetel_cim"],
             "valasz": r["valasz"] or "", "szoveges": bool(r["szoveg"]), "fotoval": r["fotok"] > 0,
             "helyadatos_fotoval": r["helyfotok"] > 0, "pont_a_terkepen": [r["lat"], r["lon"]] if r["lat"] else None,
             "elfogadva": (r["dontes_ido"] or "")[:10]}
        if t["tipus"] == "nev":
            eredeti = (nevek.get(r["tetel"]) or {}).get("eredeti") or (r["tetel_cim"] or "").strip("„”")
            t["eredeti"] = eredeti
            t["kozterulet"], t["dontes"] = emberi_kozterulet(r["valasz"], eredeti)
        tetelek.append(t)
    # Az API csak a saját mappáját írhatja (deploy/szentendrei-api.service); a nyilvános adattárba a napi futás
    # másolja ki (pipeline/napi.py, emberi_javitasok_kimasol), előtte a tesztekben és helyben ide is írjuk.
    write_json(adat_dir() / "emberi-javitasok.json", {
        "leiras": "A szentendrei.hu felhasználóinak elfogadott (ellenőrzött) javításai: a parkolási zónatérkép tételei és "
                  "a közterületnevek. Név és e-mail-cím nélkül. A „kozterulet”: melyik közterületre vonatkozik a név; "
                  "a „dontes”: helyes (elírás), valodi (létező közterület), nem_kozterulet.",
        "licenc": "CC BY 4.0, szentendrei.hu", "osszes": len(tetelek), "javitasok": tetelek}, tomor=False)
    try:  # helyben és tesztben azonnal; a szerveren ez nem írható, ott a napi futás másolja
        kimasol()
    except OSError:
        pass
    return len(tetelek)


def kimasol() -> bool:
    """Az elfogadott javítások kivonata a nyilvános adattárba (<adattár>/api/v1/emberi-javitasok.json). True: változott."""
    from pipeline.common import SITE_API
    alap = Path(__file__).resolve().parents[1] / "data" / "fiokok"
    forras = Path(os.environ.get("JAVITAS_ADAT") or alap) / "emberi-javitasok.json"
    if not forras.exists():
        return False
    cel = SITE_API / "emberi-javitasok.json"
    adat = forras.read_bytes()
    if cel.exists() and cel.read_bytes() == adat:
        return False
    cel.write_bytes(adat)
    return True
