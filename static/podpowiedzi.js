"use strict";
/* CzatAI - podpowiedzi przy parametrach (atrybut data-podpowiedz).
   Decyzja użytkownika (2026-11-06): dymek tylko po najechaniu na znak „?” i znika natychmiast po odsunięciu
   wskaźnika (także Esc). Czytniki ekranu dostają ten sam tekst przez aria-describedby. */

(function podpowiedzi() {
  const dymek = document.createElement("div");
  dymek.id = "dymek-podpowiedzi";
  dymek.className = "dymek-podpowiedzi";
  dymek.setAttribute("role", "tooltip");
  dymek.hidden = true;
  document.body.append(dymek);

  let biezacy = null;

  const POLA = "input:not([type=hidden]), select, textarea, button";

  function przygotuj(element) {
    if (element.dataset.podpowiedzGotowa) return;
    element.dataset.podpowiedzGotowa = "1";
    // znak „?” przy etykiecie (wskazówka, że jest wyjaśnienie)
    const znak = document.createElement("span");
    znak.className = "znak-podpowiedzi";
    znak.setAttribute("aria-hidden", "true");
    znak.textContent = "?";
    const etykieta = element.querySelector(".etykieta-ustawien, .tekst-etykiety") || element;
    const pole = etykieta === element ? element.querySelector("select, input:not([type=checkbox]):not([type=radio])") : null;
    if (pole) etykieta.insertBefore(znak, pole);
    else etykieta.append(znak);
    // tekst dla czytników ekranu
    const opis = document.createElement("span");
    opis.className = "sr";
    opis.id = `podpowiedz-${Math.random().toString(36).slice(2, 9)}`;
    opis.textContent = element.dataset.podpowiedz;
    element.append(opis);
    for (const pole_ of element.querySelectorAll(POLA)) {
      const istniejace = pole_.getAttribute("aria-describedby");
      pole_.setAttribute("aria-describedby", istniejace ? `${istniejace} ${opis.id}` : opis.id);
    }
  }

  function pokaz(element, znak) {
    if (biezacy === element && !dymek.hidden) return;
    biezacy = element;
    dymek.textContent = element.dataset.podpowiedz;
    dymek.hidden = false;
    const r = znak.getBoundingClientRect();
    const d = dymek.getBoundingClientRect();
    const margines = 8;
    let gora = r.bottom + 6;
    if (gora + d.height > window.innerHeight - margines) gora = Math.max(margines, r.top - d.height - 6);
    const lewo = Math.min(Math.max(margines, r.left), window.innerWidth - d.width - margines);
    dymek.style.top = `${gora}px`;
    dymek.style.left = `${lewo}px`;
  }

  function ukryj() {
    dymek.hidden = true;
    biezacy = null;
  }

  document.addEventListener("mouseover", (e) => {
    const element = e.target.closest?.("[data-podpowiedz]");
    if (!element) return;
    przygotuj(element);  // elementy dodane później przez skrypt dostają znak „?” przy pierwszym najechaniu
    const znak = e.target.closest(".znak-podpowiedzi");
    if (znak) pokaz(element, znak);
  });
  document.addEventListener("focusin", (e) => {  // tylko znak „?” i opis dla czytnika ekranu, bez dymka
    const element = e.target.closest?.("[data-podpowiedz]");
    if (element) przygotuj(element);
  });
  document.addEventListener("mouseout", (e) => {
    if (e.target.closest?.(".znak-podpowiedzi")) ukryj();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !dymek.hidden) ukryj();
  });
  window.addEventListener("scroll", ukryj, true);
  window.addEventListener("hashchange", ukryj);

  // znaki „?” i opisy od razu (żeby były widoczne przed pierwszym najechaniem)
  window.addEventListener("DOMContentLoaded", () => {
    for (const element of document.querySelectorAll("[data-podpowiedz]")) przygotuj(element);
  });
})();
