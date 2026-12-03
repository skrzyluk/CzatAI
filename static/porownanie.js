"use strict";
/* CzatAI - porównanie dwóch modeli przy odpowiedzi (6.5.4, D77).
   Na karcie 4 GB dwa modele się nie mieszczą: odpowiada model A, aplikacja ładuje model B (6-8 s) i ten
   odpowiada na to samo pytanie. Obie odpowiedzi to warianty jednej wiadomości (D68); dopóki użytkownik nie wybierze
   lepszej, stoją obok siebie (meta.porownanie = [wariant A, wariant B]). Wybór ładuje model wybranej odpowiedzi.
   Korzysta z app.js (stan, el, api, nowy, przycisk, renderuj, renderujMarkdown, generujOdpowiedz, wybierzWariant,
   ustawGenerowanie, zastosujStatus, pokazBaner, modelGotowy, fmt). */

const IKONA_POROWNANIA = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4v16M17 4v16M3 8l4-4 4 4M13 16l4 4 4-4"/></svg>';
let porownywane = null;  // trwające porównanie: {odp: odpowiedź A, modelA, modelB, etap: "laduje" | "generuje"}

const krotkaNazwa = (id) => (id || "model").split("/").pop();

/** Ładuje model i czeka, aż będzie gotowy (status co 0,5 s); błąd ładowania jako wyjątek. */
async function zaladujICzekaj(id) {
  await api("/api/silnik/zaladuj", { method: "POST", body: JSON.stringify({ model_id: id, kwantyzacja: el.kwantyzacja.value,
    na_procesorze: typeof glosPotrzebny === "function" && glosPotrzebny() }) });  // D56: karta dla głosu
  for (;;) {
    await new Promise((r) => setTimeout(r, 500));
    const s = await api("/api/silnik/status");
    zastosujStatus(s);
    if (s.stan === "gotowy" && s.model_id === id) return;
    if (s.stan !== "laduje") throw new Error(s.blad || `Nie udało się załadować modelu ${krotkaNazwa(id)}.`);
  }
}

/** Przycisk „Porównaj z…” pod ostatnią odpowiedzią: lista pozostałych zainstalowanych modeli. */
function przyciskPorownania(w) {
  const inne = stan.modele.filter((m) => m.id !== stan.silnik.model_id);
  const menu = nowy("details", "menu-porownania");
  const naglowek = nowy("summary", "btn btn-g btn-male");
  naglowek.innerHTML = `${IKONA_POROWNANIA}<span>Porównaj z…</span>`;
  const lista = nowy("div", "lista-porownania");
  lista.setAttribute("role", "menu");
  for (const m of inne) {
    const b = nowy("button", "pozycja-porownania", krotkaNazwa(m.id));
    b.type = "button";
    b.setAttribute("role", "menuitem");
    b.title = m.id;
    b.addEventListener("click", () => { menu.open = false; porownaj(w, m.id); });
    lista.append(b);
  }
  menu.append(naglowek, lista);
  menu.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); menu.open = false; naglowek.focus(); } });
  if (!inne.length || stan.generuje || !modelGotowy()) {
    naglowek.classList.add("wylaczony");
    naglowek.setAttribute("aria-disabled", "true");
    naglowek.title = inne.length ? "" : "Zainstaluj drugi model, żeby porównać odpowiedzi";
    naglowek.addEventListener("click", (e) => e.preventDefault());
  }
  return menu;
}

async function porownaj(w, modelB) {
  if (stan.generuje || porownywane) return;
  const modelA = w.meta?.model || stan.silnik.model_id;
  porownywane = { odp: w, modelA, modelB, etap: "laduje" };
  ustawGenerowanie(true);
  renderuj();
  try {
    await zaladujICzekaj(modelB);
  } catch (e) {
    porownywane = null;
    ustawGenerowanie(false);
    pokazBaner(`Porównanie przerwane: ${e.message}`);
    renderuj();
    return;
  }
  porownywane.etap = "generuje";
  ustawGenerowanie(false);
  stan.rozmowa.pop();  // jak „Ponów”: odpowiedź A wraca jako wariant (D68)
  await generujOdpowiedz(w);
  const nowa = stan.rozmowa[stan.rozmowa.length - 1];
  const warianty = nowa.meta?.warianty;
  if (warianty?.length > 1 && nowa.content !== w.content) {
    nowa.meta.porownanie = [warianty.length - 2, warianty.length - 1];
    await zapiszRozmowe();
  }
  porownywane = null;
  renderuj();
}

async function wybierzZPorownania(w, k) {
  const model = w.meta.warianty[k].meta?.model;
  delete w.meta.porownanie;
  await wybierzWariant(w, k);  // zapisuje rozmowę
  if (model && model !== stan.silnik.model_id && stan.modele.some((m) => m.id === model)) {
    pokazBaner(`Ładuję ${krotkaNazwa(model)} - rozmowa toczy się dalej z wybraną odpowiedzią.`, true);
    el.wyborModelu.value = model;
    try {
      await zaladujICzekaj(model);
    } catch (e) {
      pokazBaner(e.message);
    }
  }
}

function kolumna(nazwa, tresc, opcje = {}) {
  const k = nowy("section", "kolumna-porownania");
  k.setAttribute("aria-label", `Odpowiedź modelu ${nazwa}`);
  k.append(nowy("h3", "model-porownania", nazwa));
  const t = nowy("div", "tresc");
  if (opcje.status) t.append(nowy("p", "przypis", opcje.status));
  else if (tresc) renderujMarkdown(t, bezDidaskaliow(tresc));  // D79
  if (opcje.trwa) dodajKursor(t);
  k.append(t);
  if (opcje.blad) k.append(nowy("div", "blad-wiad", opcje.blad));
  const meta = opcje.meta;
  if (meta?.tokeny != null) {
    const czas = meta.czas ?? (meta.tok_s ? meta.tokeny / meta.tok_s : null);
    k.append(nowy("span", "meta", `${fmt(meta.tokeny)} tok.` + (czas != null ? ` · ${String(Math.round(czas * 10) / 10).replace(".", ",")} s` : "")
      + ` · ${String(meta.tok_s).replace(".", ",")} tok/s`));
  }
  if (opcje.wybierz) {
    const b = przycisk("", "Wybieram tę", opcje.wybierz, stan.generuje);
    b.classList.add("wybierz-porownanie");
    k.append(b);
  }
  return k;
}

/** Widok odpowiedzi w porównaniu albo null (zwykła odpowiedź - rysuje ją app.js). */
function widokPorownania(w, i) {
  if (i !== stan.rozmowa.length - 1) return null;
  let lewa, prawa;
  if (porownywane && porownywane.etap === "laduje" && w === porownywane.odp) {
    lewa = kolumna(krotkaNazwa(porownywane.modelA), w.content, { meta: w.meta });
    prawa = kolumna(krotkaNazwa(porownywane.modelB), "", { status: `Ładuję ${krotkaNazwa(porownywane.modelB)}… (zwykle 6–8 s)` });
  } else if (porownywane && porownywane.etap === "generuje" && w.trwa) {
    lewa = kolumna(krotkaNazwa(porownywane.modelA), porownywane.odp.content, { meta: porownywane.odp.meta });
    prawa = kolumna(krotkaNazwa(porownywane.modelB), w.content, { trwa: true, status: w.content ? "" : "Model pisze…" });
    w._tresc = prawa.querySelector(".tresc");  // strumień tokenów odświeża tę kolumnę (app.js)
  } else if (w.meta?.porownanie && w.meta.warianty) {
    const [a, b] = w.meta.porownanie.map((k) => ({ k, ...w.meta.warianty[k] }));
    if (!a.content || !b.content) return null;
    lewa = kolumna(krotkaNazwa(a.meta?.model), a.content, { meta: a.meta, wybierz: () => wybierzZPorownania(w, a.k) });
    prawa = kolumna(krotkaNazwa(b.meta?.model), b.content, { meta: b.meta, blad: w.blad, wybierz: () => wybierzZPorownania(w, b.k) });
  } else {
    return null;
  }
  const wiersz = nowy("div", "wiad-model porownanie");
  wiersz.append(lewa, prawa);
  return wiersz;
}

document.addEventListener("click", (e) => {  // menu „Porównaj z…” zamyka się kliknięciem obok, jak lista wyboru
  for (const m of document.querySelectorAll(".menu-porownania[open]")) if (!m.contains(e.target)) m.open = false;
});
