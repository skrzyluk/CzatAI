"use strict";
/* CzatAI - szybkie akcje na zaznaczonym fragmencie odpowiedzi modelu (plan 6.5a.8, D107): pasek nad zaznaczeniem
   z akcjami Wyjaśnij, Skróć, Popraw (nowa wiadomość w rozmowie) i Kopiuj.
   Korzysta z app.js (stan, el, nowy, modelGotowy, utworzRozmowe, generujOdpowiedz, renderuj, przewin). */

const MAKS_FRAGMENTU = 4000;  // znaków - dłuższy fragment i tak lepiej wkleić z własnym pytaniem
const AKCJE_ZAZNACZENIA = [
  ["Wyjaśnij", "Wyjaśnij prostym językiem ten fragment twojej odpowiedzi:"],
  ["Skróć", "Skróć ten fragment twojej odpowiedzi, zachowując jego sens:"],
  ["Popraw", "Popraw pisownię, interpunkcję i styl tego fragmentu. Odpowiedz samą poprawioną wersją:"],
];

const pasekZaznaczenia = nowy("div", "pasek-zaznaczenia");
pasekZaznaczenia.setAttribute("role", "toolbar");
pasekZaznaczenia.setAttribute("aria-label", "Akcje dla zaznaczonego fragmentu");
pasekZaznaczenia.hidden = true;
document.body.append(pasekZaznaczenia);
let fragmentZaznaczenia = "";

/** Zaznaczony tekst, jeśli w całości leży w treści jednej odpowiedzi modelu; inaczej "". */
function zaznaczonyFragment() {
  const z = getSelection();
  if (!z || z.isCollapsed || !z.rangeCount) return "";
  const tresc = (wezel) => (wezel?.nodeType === 1 ? wezel : wezel?.parentElement)?.closest(".wiad-model .tresc");
  const poczatek = tresc(z.anchorNode);
  return poczatek && poczatek === tresc(z.focusNode) ? z.toString().trim() : "";
}

function pokazPasekZaznaczenia() {
  const fragment = zaznaczonyFragment();
  if (!fragment) { ukryjPasekZaznaczenia(); return; }
  fragmentZaznaczenia = fragment.slice(0, MAKS_FRAGMENTU);
  const zablokowane = stan.generuje || !modelGotowy();
  pasekZaznaczenia.replaceChildren(...AKCJE_ZAZNACZENIA.map(([nazwa, polecenie]) => {
    const b = nowy("button", "btn btn-male", nazwa);
    b.type = "button";
    b.disabled = zablokowane;
    if (zablokowane) b.title = stan.generuje ? "Model pisze odpowiedź" : "Najpierw załaduj model";
    b.addEventListener("click", () => wyslijFragment(polecenie));
    return b;
  }), Object.assign(nowy("button", "btn btn-male", "Kopiuj"), { type: "button", onclick: kopiujFragment }));
  pasekZaznaczenia.hidden = false;
  // nad zaznaczeniem; gdy brak miejsca u góry okna - pod nim
  const zakres = getSelection().getRangeAt(0);
  const r = zakres.getBoundingClientRect ? zakres.getBoundingClientRect() : { top: 0, bottom: 0, left: 0, width: 0 };  // jsdom
  const wys = pasekZaznaczenia.offsetHeight || 40, szer = pasekZaznaczenia.offsetWidth || 300;
  const gora = r.top - wys - 8 >= 8 ? r.top - wys - 8 : r.bottom + 8;
  pasekZaznaczenia.style.top = `${Math.round(gora)}px`;
  pasekZaznaczenia.style.left = `${Math.round(Math.min(Math.max(8, r.left + r.width / 2 - szer / 2), innerWidth - szer - 8))}px`;
}

function ukryjPasekZaznaczenia() {
  pasekZaznaczenia.hidden = true;
  fragmentZaznaczenia = "";
}

async function wyslijFragment(polecenie) {
  const cytat = fragmentZaznaczenia.split("\n").map((l) => `> ${l}`).join("\n");
  ukryjPasekZaznaczenia();
  getSelection().removeAllRanges();
  if (!cytat || stan.generuje || !modelGotowy()) return;
  // osobna wiadomość - szkic w polu wpisywania i jego załączniki zostają nietknięte
  stan.rozmowa.push({ role: "user", content: `${polecenie}\n\n${cytat}` });
  if (stan.rozmowaId === null) await utworzRozmowe();
  await generujOdpowiedz();
}

async function kopiujFragment() {
  const tekst = fragmentZaznaczenia;
  ukryjPasekZaznaczenia();
  try { await navigator.clipboard.writeText(tekst); } catch { document.execCommand("copy"); }
}

el.wiadomosci.addEventListener("mouseup", () => setTimeout(pokazPasekZaznaczenia));  // po ustaleniu zaznaczenia
el.wiadomosci.addEventListener("keyup", (e) => { if (e.shiftKey) pokazPasekZaznaczenia(); });  // zaznaczanie klawiaturą
el.wiadomosci.addEventListener("scroll", ukryjPasekZaznaczenia);
document.addEventListener("mousedown", (e) => { if (!pasekZaznaczenia.contains(e.target)) ukryjPasekZaznaczenia(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !pasekZaznaczenia.hidden) { ukryjPasekZaznaczenia(); e.stopPropagation(); }
}, true);
window.addEventListener("hashchange", ukryjPasekZaznaczenia);
