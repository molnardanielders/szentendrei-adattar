# SPDX-License-Identifier: EUPL-1.2
"""Az adatigénylések nyilvántartása (SQLite). Nem kerül gitbe: levelezést és az igénylő adatait tartalmazza."""
import datetime
import json
import sqlite3

from ..common import DATA

DB = DATA / "adatigenyles" / "allapot.sqlite"

ALLAPOTOK = (
    "tervezet",            # a gép megírta, még senki nem nézte
    "jovahagyasra_var",    # emberi jóváhagyásra vár
    "elkuldve",            # kiment, várjuk a választ
    "hosszabbitva",        # a hivatal élt a +15 napos hosszabbítással
    "teljesitve",          # megkaptuk, amit kértünk
    "reszben",             # egy része megjött, a többit még kérjük
    "elutasitva",          # megtagadták
    "lejart",              # a határidő eredménytelenül telt el
    "eszkalalva",          # NAIH-bejelentés vagy bírósági út javasolva
    "lezarva",
)

SEMA = """
CREATE TABLE IF NOT EXISTS igenyles (
  id TEXT PRIMARY KEY,            -- SZH-2026-0001
  tetel TEXT NOT NULL,            -- katalógus-azonosító
  cimzett TEXT NOT NULL,
  targy TEXT NOT NULL,
  szoveg TEXT NOT NULL,
  allapot TEXT NOT NULL,
  letrehozva TEXT NOT NULL,
  elkuldve TEXT,
  hatarido TEXT,
  hosszabbitva INTEGER DEFAULT 0,
  iktatoszam TEXT,
  message_id TEXT,
  fontos INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS esemeny (
  igenyles TEXT NOT NULL, ts TEXT NOT NULL, tipus TEXT NOT NULL, adat TEXT
);
CREATE TABLE IF NOT EXISTS dokumentum (
  igenyles TEXT NOT NULL, fajl TEXT NOT NULL, sha256 TEXT NOT NULL, minoseg TEXT
);
CREATE TABLE IF NOT EXISTS jelzes (
  igenyles TEXT NOT NULL, ts TEXT NOT NULL, fajta TEXT NOT NULL, pont INTEGER NOT NULL, ok TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS level (        -- a teljes levelezés, a nyilvános oldalhoz
  igenyles TEXT NOT NULL, irany TEXT NOT NULL, ts TEXT NOT NULL, felado TEXT, targy TEXT, szoveg TEXT,
  nyilvanos INTEGER NOT NULL DEFAULT 0      -- kimenő: 1; bejövő: csak emberi átnézés után
);
CREATE TABLE IF NOT EXISTS szakerto (     -- szakértői jelentkezések (személyes adat: nem nyilvános)
  id INTEGER PRIMARY KEY AUTOINCREMENT, nev TEXT NOT NULL, szervezet TEXT, email TEXT NOT NULL,
  terulet TEXT, bemutatkozas TEXT, allapot TEXT NOT NULL DEFAULT 'uj',  -- uj | jovahagyva | elutasitva
  letrehozva TEXT NOT NULL, hozzajarulas TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kimeno (       -- jóváhagyásra váró és elküldött levelek
  id INTEGER PRIMARY KEY AUTOINCREMENT, igenyles TEXT NOT NULL, fajta TEXT NOT NULL,
  cimzett TEXT NOT NULL, targy TEXT NOT NULL, szoveg TEXT NOT NULL,
  allapot TEXT NOT NULL DEFAULT 'jovahagyasra_var', letrehozva TEXT NOT NULL, elkuldve TEXT
);
"""


def most() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def kapcsolat(path=None) -> sqlite3.Connection:
    p = path or DB
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p)
    con.row_factory = sqlite3.Row
    con.executescript(SEMA)
    return con


def uj_azonosito(con, ev: int) -> str:
    n = con.execute("SELECT COUNT(*) FROM igenyles WHERE id LIKE ?", (f"SZH-{ev}-%",)).fetchone()[0]
    return f"SZH-{ev}-{n + 1:04d}"


def esemeny(con, igenyles: str, tipus: str, **adat) -> None:
    con.execute("INSERT INTO esemeny VALUES (?,?,?,?)", (igenyles, most(), tipus, json.dumps(adat, ensure_ascii=False)))


def esemenyek(con, igenyles: str) -> list[dict]:
    return [dict(r) | {"adat": json.loads(r["adat"] or "{}")}
            for r in con.execute("SELECT * FROM esemeny WHERE igenyles=? ORDER BY ts", (igenyles,))]
