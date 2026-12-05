# SPDX-License-Identifier: EUPL-1.2
"""A MI-kereső költségkerete: napi és havi felső határ USD-ben.

Csak összegeket és darabszámot tárolunk (napra bontva), a kérdések szövegét és a kérdezőt soha.
SQLite-ban, mert az API több munkafolyamattal fut (uvicorn --workers 2), és mindegyiknek ugyanazt kell látnia.
"""
import datetime
import os
import sqlite3
from zoneinfo import ZoneInfo

from pipeline.common import DATA

KERET_DB = DATA / "kerdes" / "keret.sqlite"  # az API csak ezt a mappát írhatja (systemd: ReadWritePaths)
TZ = ZoneInfo("Europe/Budapest")

HAVI_USD = float(os.environ.get("KERDES_HAVI_KERET_USD", "100"))
NAPI_USD = float(os.environ.get("KERDES_NAPI_KERET_USD", str(round(HAVI_USD / 30 * 1.5, 2))))


def _kapcsolat() -> sqlite3.Connection:
    KERET_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(KERET_DB, timeout=10)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS koltes (
        nap TEXT PRIMARY KEY, usd REAL NOT NULL DEFAULT 0, kerdes INTEGER NOT NULL DEFAULT 0,
        token_be INTEGER NOT NULL DEFAULT 0, token_ki INTEGER NOT NULL DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS koltes_modell (
        nap TEXT NOT NULL, modell TEXT NOT NULL, usd REAL NOT NULL DEFAULT 0, kerdes INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (nap, modell))""")
    return con


def ma() -> str:
    return datetime.datetime.now(TZ).date().isoformat()


def koltseg(token_be: int, token_ki: int, ar: tuple[float, float]) -> float:
    """USD; az ár egymillió tokenre (bemenet, kimenet)."""
    return token_be / 1e6 * ar[0] + token_ki / 1e6 * ar[1]


def allapot() -> dict:
    nap = ma()
    with _kapcsolat() as con:
        napi = con.execute("SELECT COALESCE(SUM(usd),0), COALESCE(SUM(kerdes),0) FROM koltes WHERE nap = ?", (nap,)).fetchone()
        havi = con.execute("SELECT COALESCE(SUM(usd),0), COALESCE(SUM(kerdes),0) FROM koltes WHERE nap LIKE ?", (nap[:7] + "%",)).fetchone()
    return {"napi_usd": round(napi[0], 4), "napi_kerdes": napi[1], "havi_usd": round(havi[0], 4), "havi_kerdes": havi[1],
            "napi_keret_usd": NAPI_USD, "havi_keret_usd": HAVI_USD}


def van_keret(becsult_usd: float = 0.0) -> bool:
    a = allapot()
    return a["napi_usd"] + becsult_usd <= NAPI_USD and a["havi_usd"] + becsult_usd <= HAVI_USD


def konyvel(token_be: int, token_ki: int, ar: tuple[float, float], modell: str = "") -> float:
    usd = koltseg(token_be, token_ki, ar)
    with _kapcsolat() as con:
        con.execute("""INSERT INTO koltes (nap, usd, kerdes, token_be, token_ki) VALUES (?, ?, 1, ?, ?)
                       ON CONFLICT(nap) DO UPDATE SET usd = usd + excluded.usd, kerdes = kerdes + 1,
                       token_be = token_be + excluded.token_be, token_ki = token_ki + excluded.token_ki""",
                    (ma(), usd, token_be, token_ki))
        if modell:
            con.execute("""INSERT INTO koltes_modell (nap, modell, usd, kerdes) VALUES (?, ?, ?, 1)
                           ON CONFLICT(nap, modell) DO UPDATE SET usd = usd + excluded.usd, kerdes = kerdes + 1""",
                        (ma(), modell, usd))
    return usd


def modellenkent(honap: str = "") -> dict:
    """A hónap költése modellenként: {modell: (usd, kérdés)}."""
    honap = honap or ma()[:7]
    with _kapcsolat() as con:
        return {m: (round(u, 4), n) for m, u, n in con.execute(
            "SELECT modell, SUM(usd), SUM(kerdes) FROM koltes_modell WHERE nap LIKE ? GROUP BY modell", (honap + "%",))}
