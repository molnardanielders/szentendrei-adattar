# szentendrei.hu – nyílt adattár

Szentendre nyilvános önkormányzati adatai gépileg olvasható formában. **Nem az önkormányzat oldala**: független, állampolgári kezdeményezés.
Ezt a tárolót a szentendrei.hu szervere írja naponta; kézzel nem szerkesztjük. A kód: [szentendrei-adattar](https://github.com/molnardanielders/szentendrei-adattar).

| Mappa | Tartalom |
|---|---|
| `rendeletek/<év>.json` | az önkormányzati rendeletek listája (szám, dátum, cím, eredeti dokumentum linkje) |
| `szoveg/<id>.txt` | a rendeletek teljes szövege, a PDF-ből kinyerve |
| `api/v1/` | a szentendrei.hu statikus API-ja (ugyanez él a https://szentendrei.hu/api/v1/ címen) |
| `futasok/<dátum>.json` | a napi futások gépi naplója |

Minden tétel mellett ott az eredeti forrás (`url`, `forras`); vitás esetben mindig az eredeti, hivatalos dokumentum az irányadó.
A git-előzmény megmutatja, mikor mi változott.

**Licenc:** CC BY 4.0 (`LICENSE`) – szabadon felhasználható, a „szentendrei.hu” forrás megjelölésével.
