"use strict";
/* CzatAI - zadania cykliczne (6.5a.13, D114): karta w Ustawieniach. Zadania zapisują się razem z ustawieniami,
   harmonogram działa na serwerze. Korzysta z app.js (api, nowy, otworzRozmowe), ustawienia.js (zapiszUstawienie)
   i modele.js (potwierdz). */

const DNI_KROTKO = ["Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd"];
let zadaniaCykliczne = [];
let stanCyklicznych = { stan: {}, czeka: [], trwa: null, model_gotowy: false };
let edytowaneZadanie = null;  // null - formularz zamknięty; {} - nowe zadanie

function opisDni(dni) {
  if (dni.length === 7) return "codziennie";
  if (dni.join() === "0,1,2,3,4") return "Pn–Pt";
  if (dni.join() === "5,6") return "So–Nd";
  return dni.map((d) => DNI_KROTKO[d]).join(", ");
}

function opisChwili(iso) {
  const d = new Date(iso);
  const dzien = new Date(d); dzien.setHours(0, 0, 0, 0);
  const dzis = new Date(); dzis.setHours(0, 0, 0, 0);
  const godz = `${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`;
  const roznica = Math.round((dzis - dzien) / 86400000);
  return roznica === 0 ? `dziś ${godz}` : roznica === 1 ? `wczoraj ${godz}`
    : `${String(d.getDate()).padStart(2, "0")}.${String(d.getMonth() + 1).padStart(2, "0")} ${godz}`;
}

function wierszCyklicznego(z) {
  const li = nowy("li", "zadanie-cykliczne");
  const naglowek = nowy("div", "naglowek-zadania");
  const wl = nowy("label", "przelacznik");
  const pole = document.createElement("input");
  pole.type = "checkbox";
  pole.checked = z.wlaczone;
  pole.setAttribute("aria-label", `Włączone: ${z.nazwa}`);
  pole.addEventListener("change", () => zapiszCykliczne(zadaniaCykliczne.map((x) => (x.id === z.id ? { ...x, wlaczone: pole.checked } : x)),
    pole.checked ? "Zadanie włączone" : "Zadanie wyłączone"));
  wl.append(pole, nowy("span", "nazwa-zadania", z.nazwa));
  naglowek.append(wl, nowy("span", "termin-zadania", `${opisDni(z.dni)}, ${z.godzina.replace(/^0/, "")}`));

  const s = stanCyklicznych.stan[z.id];
  const opis = stanCyklicznych.trwa === z.nazwa ? "wykonuje się…"
    : stanCyklicznych.czeka.includes(z.id) ? (stanCyklicznych.model_gotowy ? "czeka, aż model skończy odpowiedź"
      : ["grafika", "muzyka"].includes(stan.silnik.karta?.wlasciciel) && stan.silnik.karta.powod ? "czeka, aż Studio zwolni kartę"  // D123
        : "czeka na załadowanie modelu")
    : !z.wlaczone ? "wyłączone"
    : !s ? "jeszcze nie wykonano"
    : `ostatnio: ${opisChwili(s.ostatnio)}${s.blad ? ` · błąd: ${s.blad}` : ""}`;
  const stanZadania = nowy("div", "stan-zadania" + (s?.blad ? " blad" : ""), opis);
  if (s?.rozmowa && !stanCyklicznych.czeka.includes(z.id)) {
    const link = nowy("a", null, "Otwórz wynik");
    link.href = "#czat";
    link.addEventListener("click", (e) => { e.preventDefault(); otworzRozmowe(s.rozmowa); });
    stanZadania.append(" · ", link);
  }

  const przyciski = nowy("span", "grupa-przyciskow");
  const przycisk = (tekst, akcja) => {
    const b = nowy("button", "btn btn-male", tekst);
    b.type = "button";
    b.setAttribute("aria-label", `${tekst}: ${z.nazwa}`);
    b.addEventListener("click", akcja);
    return b;
  };
  przyciski.append(
    przycisk("Uruchom teraz", async () => {
      try {
        await api(`/api/cykliczne/${z.id}/uruchom`, { method: "POST" });
        statusUstawien("Zadanie w kolejce");
      } catch (e) { statusUstawien(e.message, true); }
      odswiezCykliczne();
    }),
    przycisk("Edytuj", () => { edytowaneZadanie = z; pokazFormularzCyklicznego(); }),
    przycisk("Usuń", async () => {
      if (!await potwierdz({ tytul: "Usunąć zadanie?", tekst: `Zadanie „${z.nazwa}” przestanie się wykonywać. Rozmowy z jego wynikami zostaną.`, tak: "Usuń", niebezpieczne: true })) return;
      zapiszCykliczne(zadaniaCykliczne.filter((x) => x.id !== z.id), "Usunięto zadanie");
    }));
  li.append(naglowek, stanZadania, przyciski);
  return li;
}

function renderujCykliczne() {
  $("lista-cyklicznych").replaceChildren(...zadaniaCykliczne.map(wierszCyklicznego));
}

function pokazFormularzCyklicznego() {
  const z = edytowaneZadanie;
  $("formularz-cyklicznego").hidden = z === null;
  $("dodaj-cykliczne").hidden = z !== null;
  if (z === null) return;
  $("tytul-formularza-cyklicznego").textContent = z.id ? "Edycja zadania" : "Nowe zadanie";
  $("cykliczne-nazwa").value = z.nazwa || "";
  $("cykliczne-polecenie").value = z.polecenie || "";
  $("cykliczne-godzina").value = z.godzina || "08:00";
  for (const pole of document.querySelectorAll("#cykliczne-dni input")) pole.checked = (z.dni || [0, 1, 2, 3, 4, 5, 6]).includes(Number(pole.value));
  $("cykliczne-nazwa").focus();
}

async function zapiszCykliczne(lista, komunikat) {
  const u = await zapiszUstawienie({ cykliczne: lista }, komunikat);  // wypełnia kartę od nowa (wypelnijCykliczne)
  return Boolean(u);
}

async function odswiezCykliczne() {
  try { stanCyklicznych = await api("/api/cykliczne/stan"); } catch { /* zostaje poprzedni stan */ }
  renderujCykliczne();
}

function wypelnijCykliczne(u) {
  zadaniaCykliczne = u.cykliczne || [];
  $("cykliczne-bez-internetu").hidden = Boolean(u.internet);
  renderujCykliczne();
  odswiezCykliczne();
}

$("dodaj-cykliczne").addEventListener("click", () => { edytowaneZadanie = {}; pokazFormularzCyklicznego(); });
$("anuluj-cykliczne").addEventListener("click", () => { edytowaneZadanie = null; pokazFormularzCyklicznego(); });
$("zapisz-cykliczne").addEventListener("click", async () => {
  const dni = [...document.querySelectorAll("#cykliczne-dni input:checked")].map((p) => Number(p.value));
  const dane = { nazwa: $("cykliczne-nazwa").value.trim(), polecenie: $("cykliczne-polecenie").value.trim(),
    godzina: $("cykliczne-godzina").value, dni };
  const brak = !dane.nazwa ? "Podaj nazwę zadania." : !dane.polecenie ? "Napisz polecenie dla modelu."
    : !/^\d\d:\d\d$/.test(dane.godzina) ? "Podaj godzinę." : !dni.length ? "Zaznacz co najmniej jeden dzień." : "";
  if (brak) { statusUstawien(brak, true); return; }
  const z = edytowaneZadanie;
  const lista = z.id ? zadaniaCykliczne.map((x) => (x.id === z.id ? { ...x, ...dane } : x))
    : [...zadaniaCykliczne, { ...dane, wlaczone: true }];
  if (await zapiszCykliczne(lista, "Zapisano zadanie")) {
    edytowaneZadanie = null;
    pokazFormularzCyklicznego();
  }
});
