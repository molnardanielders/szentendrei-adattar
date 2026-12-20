// SPDX-License-Identifier: EUPL-1.2
// A szentendrei.hu-n választott megjelenés (téma, betűméret) az appban is: a böngésző jegyzi meg, ugyanazon a címen.
// Szinkron fut a <head>-ben, hogy ne villanjon fel a másik téma.
(() => {
  try {
    const t = localStorage.getItem("szentendrei-tema"), b = localStorage.getItem("szentendrei-betu");
    if (["light", "dark", "kontraszt"].includes(t)) document.documentElement.setAttribute("data-theme", t);
    if (["nagy", "nagyobb"].includes(b)) document.documentElement.setAttribute("data-betu", b);
  } catch (e) { /* privát mód: automatikus téma */ }
})();
