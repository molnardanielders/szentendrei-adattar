# SPDX-License-Identifier: EUPL-1.2
"""Határidők az Infotv. 29. § szerint: 15 nap, egyszer további 15 nappal hosszabbítható.

Ha a határidő utolsó napja munkaszüneti nap, a következő munkanapon jár le. A mozgó ünnepeket
(húsvét- és pünkösdhétfő, nagypéntek) és az áthelyezett munkanapokat évente frissíteni kell.
"""
import datetime

FIX_UNNEPEK = {(1, 1), (3, 15), (5, 1), (8, 20), (10, 23), (11, 1), (12, 24), (12, 25), (12, 26)}
MOZGO_UNNEPEK = {  # nagypéntek, húsvéthétfő, pünkösdhétfő
    2026: {datetime.date(2026, 4, 3), datetime.date(2026, 4, 6), datetime.date(2026, 5, 25)},
    2027: {datetime.date(2027, 3, 26), datetime.date(2027, 3, 29), datetime.date(2027, 5, 17)},
}


def munkaszunet(d: datetime.date) -> bool:
    return d.weekday() >= 5 or (d.month, d.day) in FIX_UNNEPEK or d in MOZGO_UNNEPEK.get(d.year, set())


def hatarido(beerkezes: datetime.date, napok: int = 15) -> datetime.date:
    """A beérkezést követő naptól számított `napok` nap; munkaszüneti napra eső vég a következő munkanapra tolódik."""
    d = beerkezes + datetime.timedelta(days=napok)
    while munkaszunet(d):
        d += datetime.timedelta(days=1)
    return d


def per_hatarido(kozles: datetime.date) -> datetime.date:
    """Infotv. 31. §: a bírósági út az elutasítás közlésétől vagy a határidő eredménytelen elteltétől számított 30 napon belül."""
    return hatarido(kozles, 30)
