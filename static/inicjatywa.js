"use strict";
/* CzatAI - inicjatywa postaci (D81): po 5 minutach ciszy postać sama zagaduje, a w nowej pustej rozmowie wita się.
   Szablony czatu wymagają naprzemiennych wiadomości, więc model dostaje ukrytą wiadomość „od rozmówcy” z opisem
   sytuacji (meta.ukryta) - zostaje w historii, a w widoku jest tylko cienka linia „5 minut ciszy”.
   Działa też przy karcie w tle (decyzja użytkownika): odpowiedź czyta głos, gdy czytanie jest włączone, a gdy nie -
   krótki dźwięk. Korzysta z app.js (stan, el, modelGotowy, generujOdpowiedz, utworzRozmowe, renderuj). */

const CISZA_MS = 5 * 60 * 1000;
const BEZ_INICJATYWY = new Set(["", "profesjonalna"]);  // zwykła i profesjonalna rozmowa - bez zagadywania
let ostatniaAktywnosc = Date.now();
let zagaduje = false;
let inicjatywaWlaczona = true;  // testy interfejsu wyłączają ją, żeby nie zagadywała w cudzych scenariuszach

const POWITANIE = "(Rozmówca właśnie otworzył rozmowę i jeszcze nic nie napisał. Odezwij się pierwszy, jak w prawdziwej "
  + "rozmowie: przywitaj się i zagadnij - nawiąż do pory dnia albo do tego, co o nim wiesz. Nie wspominaj o tej notatce.)";
const ciszaTekst = (minuty) => `(Rozmówca nic nie pisze od ${minuty} minut. Odezwij się sam, jak w prawdziwej rozmowie: `
  + "zagadnij go, zapytaj o coś albo zaproponuj nowy temat - nawiąż do tego, o czym rozmawialiście, albo do tego, co o nim "
  + "wiesz. Nie powtarzaj poprzednich pytań i nie wspominaj o tej notatce.)";

function aktywnosc() { ostatniaAktywnosc = Date.now(); }

/** Postać może zagadać: rozmowa z postacią, model gotowy, nic się nie dzieje i nie piszesz właśnie wiadomości. */
function moznaZagadac() {
  return inicjatywaWlaczona && !BEZ_INICJATYWY.has(stan.rodzaj) && stan.silnik.stan === "gotowy" && modelGotowy() && !stan.generuje && !zagaduje
    && stan.edycja === null && !el.pole.value.trim() && !stan.zalaczniki?.length
    // glos.js: nie wchodzimy w dyktowanie ani w wypowiedź w rozmowie głosowej (samo słuchanie - można)
    && (typeof dyktowanie === "undefined" || dyktowanie.stan === "bezczynne")
    && (typeof rozmowa === "undefined" || !rozmowa.aktywna || rozmowa.stan === "slucha");
}

/** Liczba kolejnych zagadnięć bez odpowiedzi rozmówcy (do „od 10 minut” itd.). */
function zagadnieciaZRzedu() {
  let ile = 0;
  for (let i = stan.rozmowa.length - 1; i >= 0; i--) {
    const w = stan.rozmowa[i];
    if (w.role !== "user") continue;
    if (!w.meta?.ukryta) break;
    if (w.meta.cisza) ile++;
  }
  return ile;
}

function dzwiek() {  // karta w tle bez czytania na głos - krótki sygnał, że postać się odezwała
  try {
    const ctx = new AudioContext();
    const osc = ctx.createOscillator(), gain = ctx.createGain();
    osc.frequency.value = 660;
    gain.gain.setValueAtTime(0.15, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.4);
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.4);
  } catch { /* przeglądarka bez dźwięku - zostaje sama wiadomość */ }
}

async function zagadaj(powitanie) {
  zagaduje = true;
  try {
    const minuty = Math.round((zagadnieciaZRzedu() + 1) * CISZA_MS / 60000);
    stan.rozmowa.push({ role: "user", content: powitanie ? POWITANIE : ciszaTekst(minuty),
      meta: { ukryta: true, cisza: powitanie ? 0 : minuty } });
    if (stan.rozmowaId === null) await utworzRozmowe();
    await generujOdpowiedz();
    const odp = stan.rozmowa[stan.rozmowa.length - 1];
    if (odp?.role === "assistant" && odp.content) {
      odp.meta = { ...odp.meta, sam: true };  // „· sam zagadał” pod odpowiedzią
      renderuj();
      await zapiszRozmowe();
      if (document.hidden && !(typeof glosPotrzebny === "function" && glosPotrzebny())) dzwiek();
    } else if (stan.rozmowa.at(-1)?.meta?.ukryta) {
      stan.rozmowa.pop();  // nieudana odpowiedź - bez osieroconej notatki o ciszy
      renderuj();
    }
  } finally {
    zagaduje = false;
    aktywnosc();  // następne zagadnięcie po kolejnych 5 minutach ciszy
    rozmowaLicznika = stan.rozmowaId;  // powitanie utworzyło rozmowę - to nie przejście do innej
  }
}

/** Linia w miejscu ukrytej wiadomości: „5 minut ciszy”; powitanie - bez linii. */
function widokCiszy(w) {
  if (!w.meta?.cisza) return document.createComment("powitanie postaci");
  const linia = nowy("div", "granica-streszczenia");
  linia.setAttribute("role", "note");
  linia.append(nowy("span", null, `${w.meta.cisza} minut ciszy`));
  return linia;
}

let rozmowaLicznika = stan.rozmowaId;
setInterval(() => {
  // inna rozmowa albo trwająca odpowiedź (także Twoja) - cisza liczy się od nowa
  if (stan.generuje || rozmowaLicznika !== stan.rozmowaId) { rozmowaLicznika = stan.rozmowaId; aktywnosc(); }
  if (!moznaZagadac()) return;
  if (!stan.rozmowa.length) zagadaj(true);
  else if (Date.now() - ostatniaAktywnosc >= CISZA_MS) zagadaj(false);
}, 3000);

el.pole.addEventListener("input", aktywnosc);
el.formularz.addEventListener("submit", aktywnosc);
