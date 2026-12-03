"use strict";
/* CzatAI - ekran Modele: zainstalowane, wyszukiwarka HF, instalacja, okno „Więcej”.
   Korzysta z funkcji i stanu z app.js (api, gb, fmt, stan, el, renderujMarkdown, wczytajModele, odswiezStatus). */

const em = {
  widokCzat: $("widok-czat"), widokModele: $("widok-modele"),
  zakladkaZ: $("zakladka-zainstalowane"), zakladkaS: $("zakladka-szukaj"),
  panelZ: $("panel-zainstalowane"), panelS: $("panel-szukaj"),
  tabela: $("tabela-modeli"), tabelaRamka: $("tabela-ramka"), brak: $("brak-modeli"),
  zajete: $("zajete"), wolne: $("wolne"), liczba: $("liczba-modeli"), sprawdzono: $("aktualizacje-sprawdzono"), folder: $("otworz-folder"),
  form: $("form-szukaj"), fraza: $("fraza"), sortuj: $("sortuj"), rozmiar: $("rozmiar"),
  fBezCenzury: $("f-bez-cenzury"), fPolski: $("f-polski"), fWolne: $("f-wolne"), fGated: $("f-gated"), fBezSafetensors: $("f-bez-safetensors"), fGguf: $("f-gguf"), fSkwantowane: $("f-skwantowane"),
  fUkryjBazowe: $("f-ukryj-bazowe"), fDopasowanie: $("f-dopasowanie"), fRodzina: $("f-rodzina"), fKontekst: $("f-kontekst"),
  status: $("status-szukania"), wyniki: $("wyniki"), wiecej: $("pokaz-wiecej"),
  instalacja: $("pasek-instalacji"), instTytul: $("instalacja-tytul"), instOpis: $("instalacja-opis"),
  instPasek: $("instalacja-pasek"), instUwaga: $("instalacja-uwaga"),
  instAnuluj: $("instalacja-anuluj"), instZamknij: $("instalacja-zamknij"), navInstalacja: $("nav-instalacja"),
  okno: $("okno-wiecej"), oknoTytul: $("wiecej-tytul"), oknoPodtytul: $("wiecej-podtytul"),
  oknoPlakietki: $("wiecej-plakietki"), oknoTresc: $("wiecej-tresc"), oknoLink: $("wiecej-link"), oknoAkcja: $("wiecej-akcja"),
  potwierdz: $("okno-potwierdz"), potwTytul: $("potwierdz-tytul"), potwTekst: $("potwierdz-tekst"),
  potwTak: $("potwierdz-tak"), potwIkona: $("potwierdz-ikona"), potwSzczegoly: $("potwierdz-szczegoly"),
};

const IK = {
  ok: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 5 5 9-10"/></svg>',
  uwaga: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 2.5 20h19z"/><path d="M12 10v4M12 17h0"/></svg>',
  aktualizacja: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
  obraz: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="m21 16-5-5-8 8"/></svg>',
  stop: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 8l8 8M16 8l-8 8"/></svg>',
  klodka: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/></svg>',
  pobierz: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>',
  kosz: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
  folder: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  strzalka: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
};

const stanModeli = {
  lista: [],
  wyniki: [],
  szukano: false,
  limit: 30,          // „Pokaż więcej” zwiększa o 30
  wiecej: false,
  profil: null,       // profil sprzętu z /api/sprzet (D25)
  instalacja: { stan: "brak" },
  widzianaAktywna: false,   // pokazujemy wynik instalacji tylko, jeśli trwała w tej sesji
  zamknietyWynik: false,
  kluczSilnika: "",
};

const AKTYWNE = ["przygotowanie", "pobiera", "weryfikacja"];
const KROK_WYNIKOW = 30;
const MAKS_WYNIKOW = 300;
const NAZWY_TRYBOW = { "4bit": "4-bit (NF4)", "8bit": "8-bit", brak: "Bez kwantyzacji (FP16)", "jak w pliku": "Jak w pliku (wstępnie skwantowany)" };
const RELACJE = { dostrojenie: "dostrojenie", kwantyzacja: "kwantyzacja", "połączenie": "połączenie", adapter: "adapter", pochodna: "pochodna" };

// --- formatowanie ---

const fmtParam = (n) => (n ? `${(n / 1e9).toFixed(n < 1e10 ? 1 : 0).replace(".", ",")} B` : "–");
const fmtRozmiar = (b) => {
  if (b == null) return "–";
  if (b >= 1024 ** 3) return `${gb(b)} GB`;
  if (b >= 1024 ** 2) return `${Math.round(b / 1024 ** 2)} MB`;
  return `${Math.max(1, Math.round(b / 1024))} KB`;
};
const fmtData = (iso) => (iso ? new Date(iso).toLocaleDateString("pl-PL") : "–");
const fmtIlosc = (n) => {
  if (n == null) return "–";
  if (n >= 1e6) return `${(n / 1e6).toFixed(1).replace(".", ",")} mln`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(1).replace(".", ",")} tys.`;
  return String(n);
};
const fmtCzas = (s) => {
  if (s == null) return "";
  if (s < 60) return "mniej niż minuta";
  if (s < 3600) return `ok. ${Math.round(s / 60)} min`;
  return `ok. ${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min`;
};
const sciezkaId = (id) => id.split("/").map(encodeURIComponent).join("/");
const fmtKontekst = (n) => (n >= 1024 ? `${Math.round(n / 1024)}k` : String(n));

function wezel(tag, klasa, tekst) {
  const w = document.createElement(tag);
  if (klasa) w.className = klasa;
  if (tekst != null) w.textContent = tekst;
  return w;
}

function przyciskM(tekst, klasa, akcja, ikona = "") {
  const b = wezel("button", `btn btn-male ${klasa || ""}`);
  b.type = "button";
  b.innerHTML = ikona;
  b.append(document.createTextNode(tekst));
  if (akcja) b.addEventListener("click", akcja);
  return b;
}

// --- plakietki ---

function plakietka(klasa, tekst, ikona = "", tytul = "") {
  const p = wezel("span", `plakietka ${klasa}`);
  p.innerHTML = ikona;
  p.append(document.createTextNode(tekst));
  if (tytul) p.title = tytul;
  return p;
}

function plakietkaDopasowania(ocena) {
  return {
    ok: () => plakietka("p-ok", "Mieści się w VRAM", IK.ok),
    procesor: () => plakietka("p-uwaga", "Na procesorze – wolniej", IK.uwaga, "Karta graficzna jest za mała dla tego modelu – działa na procesorze"),
    czesciowo: () => plakietka("p-ok", "Płynnie, część w RAM", IK.ok,
      "Model GGUF: llama.cpp trzyma część warstw w RAM, a mimo to odpowiada płynnie (np. Bielik 7B na karcie 4 GB – ok. 12-15 tokenów/s)"),
    offload: () => plakietka("p-uwaga", "Wymaga offloadu do RAM", IK.uwaga, "Część modelu trafi do RAM – działa wolniej"),
    za_duzy: () => plakietka("p-zle", "Za duży na ten komputer", IK.stop),
  }[ocena]?.() || plakietka("p-neutralna", "Nieznany rozmiar");
}

const plakietkaPolski = () => plakietka("p-polski", "polski", "", "Model deklaruje język polski albo jest z polskiej rodziny (Bielik, PLLuM)");

function plakietkaLicencji(l) {
  if (!l || l.wolna == null) return plakietka("p-neutralna", "licencja nieznana");
  return l.wolna
    ? plakietka("p-wolna", l.nazwa, "", "Wolna licencja – bez ograniczeń użycia")
    : plakietka("p-ograniczona", `${l.nazwa} · ograniczenia`, "", "Licencja z ograniczeniami użycia – sprawdź warunki");
}

function plakietkaAutora(ocena) {
  if (!ocena) return null;
  if (ocena.podobny_do) {
    return plakietka("p-zle", `podobny do „${ocena.podobny_do}”`, IK.uwaga,
      `Nazwa autora przypomina oficjalną organizację „${ocena.podobny_do}”, ale nią nie jest – możliwe podszywanie się`);
  }
  if (ocena.oficjalny) return plakietka("p-oficjalny", "oficjalny", IK.ok, "Model od oficjalnej organizacji twórcy");
  return null;
}

function plakietkiModelu(m, { dopasowanie = true } = {}) {
  const lista = [];
  const autor = plakietkaAutora(m.autor_ocena);
  if (autor && m.autor_ocena.podobny_do) lista.push(autor); // ostrzeżenie na początku
  if (m.zrodlo === "modelscope") lista.push(plakietka("p-neutralna", "ModelScope", "", "Model z ModelScope – konto zwykle jest lustrem, a nie autorem modelu (D64)"));
  if (m.zrodlo === "civitai") lista.push(plakietka("p-neutralna", "Civitai", "", "Model z Civitai – rodzaj modelu aplikacja sprawdzi w nagłówku pliku przed instalacją (D93)"));
  if (m.wymaga_logowania) lista.push(plakietka("p-uwaga", "wymaga logowania", IK.uwaga, "Autor udostępnia ten model tylko zalogowanym – dodaj klucz API Civitai w Ustawieniach"));
  if (dopasowanie && m.dopasowanie) lista.push(plakietkaDopasowania(m.dopasowanie));
  if (m.bez_cenzury) lista.push(plakietka("p-bez-cenzury", "bez odmów", IK.klodka));
  if (m.polski) lista.push(plakietkaPolski());
  if (m.licencja) lista.push(plakietkaLicencji(m.licencja));
  if (autor && !m.autor_ocena.podobny_do) lista.push(autor);
  if (m.gated) lista.push(plakietka("p-ograniczona", "gated · wymaga tokenu"));
  if (m.wymaga_kodu) lista.push(plakietka("p-uwaga", "własny kod Pythona", IK.uwaga, "Model uruchamia kod dostarczony przez autora"));
  if (m.czatowy === false) lista.push(plakietka("p-neutralna", "model bazowy", "", "Nie prowadzi rozmowy – tylko dopisuje ciąg dalszy tekstu"));
  if (m.rodzina && m.zadanie) lista.push(plakietka("p-neutralna", m.rodzina, "", m.zrodlo === "civitai" ? "Model bazowy podany przez autora na Civitai" : "Rodzina modelu rozpoznana z nagłówka pliku"));
  if (m.zadanie === "muzyka" && m.muzyka?.length && m.sprawdzone === false) {  // D96
    lista.push(plakietka("p-uwaga", "niesprawdzone", "", "Tego modelu nie zmierzono na tym komputerze – czas i pamięć poznasz po pierwszym utworze"));
  }
  if (m.zadanie === "grafika" && m.rodzina && !m.sprawdzone) {
    lista.push(plakietka("p-uwaga", "niesprawdzone", "", "Tej rodziny nie zmierzono na tym komputerze – ustawienia pochodzą z dokumentacji silnika"));
  }
  if (m.biblioteka && !m.rodzina) lista.push(plakietka("p-neutralna", m.biblioteka, "", "Biblioteka (silnik), dla której autor przygotował model"));
  if (m.nieobslugiwany) lista.push(plakietka("p-zle", m.nieobslugiwany, "", m.zadanie
    ? "CzatAI nie ma jeszcze silnika dla tego zadania (plan multimediów) – model można tylko obejrzeć"
    : "Ten format nie działa z silnikiem CzatAI"));
  if (m.format === "gguf") lista.push(plakietka("p-neutralna", m.kwantyzacja_pliku ? `GGUF ${m.kwantyzacja_pliku}` : "GGUF", "",
    "Format GGUF – uruchamia go silnik llama.cpp (Ustawienia → Silnik GGUF)"));
  else if (m.skwantowany) lista.push(plakietka("p-neutralna", "wstępnie skwantowany", "", "Wagi już skwantowane – może nie działać z tym silnikiem"));
  return lista;
}

// --- okna dialogowe ---

for (const okno of [em.okno, em.potwierdz]) {
  okno.addEventListener("click", (e) => {
    if (e.target === okno) okno.close(); // kliknięcie w tło
    if (e.target.closest("[data-zamknij]")) okno.close();
  });
}

function potwierdz({ tytul, tekst, tak, niebezpieczne = false, ikona = IK.kosz, szczegoly = null }) {
  em.potwTytul.textContent = tytul;
  em.potwTekst.textContent = tekst;
  em.potwSzczegoly.replaceChildren(...(szczegoly ? [szczegoly] : []));
  em.potwSzczegoly.hidden = !szczegoly;
  em.potwierdz.classList.toggle("okno-szersze", Boolean(szczegoly));
  em.potwTak.textContent = tak;
  em.potwTak.className = `btn ${niebezpieczne ? "btn-niebezpieczny" : "btn-p"}`;
  em.potwIkona.innerHTML = ikona;
  em.potwIkona.classList.toggle("niebezpieczna", niebezpieczne);
  em.potwierdz.returnValue = "";
  em.potwierdz.showModal();
  return new Promise((rozwiaz) => {
    const tak_ = () => em.potwierdz.close("tak");
    em.potwTak.addEventListener("click", tak_, { once: true });
    em.potwierdz.addEventListener("close", () => {
      em.potwTak.removeEventListener("click", tak_);
      rozwiaz(em.potwierdz.returnValue === "tak");
    }, { once: true });
  });
}

let komunikatTimer = null;
function komunikat(tekst, blad = false) {
  let k = $("komunikat-modele");
  if (!k) {
    k = wezel("div", "komunikat-modele");
    k.id = "komunikat-modele";
    k.setAttribute("role", blad ? "alert" : "status");
    em.widokModele.querySelector(".naglowek-modele").append(k);
  }
  k.textContent = tekst;
  k.classList.toggle("blad", blad);
  k.hidden = false;
  clearTimeout(komunikatTimer);
  komunikatTimer = setTimeout(() => { k.hidden = true; }, blad ? 10000 : 5000);
}

// --- nawigacja ---

function pokazWidok() {
  const hash = location.hash.replace(/^#/, "");
  const widok = ["modele", "ustawienia", "studio"].find((w) => hash.startsWith(w)) || "czat";
  const naModelach = widok === "modele";
  em.widokCzat.hidden = widok !== "czat";
  em.widokModele.hidden = !naModelach;
  $("widok-ustawienia").hidden = widok !== "ustawienia";
  $("widok-studio").hidden = widok !== "studio";
  if (typeof wejdzStudio === "function") {  // studio.js: D49 - wyjście ze Studio oddaje kartę modelowi czatu
    if (widok === "studio") wejdzStudio();
    else wyjdzStudio();
  }
  for (const link of document.querySelectorAll(".menu .nav[data-widok]")) {
    const aktywny = link.dataset.widok === widok;
    link.classList.toggle("nav-on", aktywny);
    if (aktywny) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (widok === "ustawienia" && typeof pokazUstawienia === "function") pokazUstawienia();
  if (!naModelach) return;
  const szukaj = hash === "modele/szukaj";
  em.zakladkaZ.setAttribute("aria-selected", String(!szukaj));
  em.zakladkaS.setAttribute("aria-selected", String(szukaj));
  em.zakladkaZ.classList.toggle("zakladka-on", !szukaj);
  em.zakladkaS.classList.toggle("zakladka-on", szukaj);
  em.panelZ.hidden = szukaj;
  em.panelS.hidden = !szukaj;
  if (szukaj && !stanModeli.szukano) szukajModeli();
  if (!szukaj) odswiezZainstalowane();
}
window.addEventListener("hashchange", pokazWidok);

// --- zainstalowane ---

function zaladowanyId() {
  const s = stan.silnik;
  return ["laduje", "gotowy", "generuje"].includes(s.stan) ? s.model_id : null;
}

async function odswiezZainstalowane() {
  const dane = await wczytajModele();
  stanModeli.lista = dane.modele || [];
  stanModeli.grafika = [...(dane.grafika || []), ...(dane.lory || []),  // D87, D89, D90: grafika, LoRA i muzyka w tej samej tabeli
    ...(dane.muzyka || []).filter((m) => m.zainstalowany).map((m) => ({ muzyka: true, repo: m.id, nazwa: m.nazwa, kompletny: true,
      nazwa_rodziny: m.wokal ? "piosenki i instrumentalne" : "instrumentalne", rozmiar: m.pamiec_gb * 1024 ** 3, sprawdzone: true })),
    ...(dane.powiekszanie || [])];  // D120: model powiększania obrazów
  stanModeli.grafikaNaKarcie = dane.grafika_na_karcie;
  em.zajete.textContent = fmtRozmiar(dane.zajete || 0);
  em.wolne.textContent = dane.wolne != null ? fmtRozmiar(dane.wolne) : "–";
  em.liczba.textContent = stanModeli.lista.length + stanModeli.grafika.length;
  em.sprawdzono.hidden = !dane.aktualizacje_sprawdzono;
  if (dane.aktualizacje_sprawdzono) em.sprawdzono.textContent = `Aktualizacje: sprawdzono ${fmtKiedy(dane.aktualizacje_sprawdzono)}`;
  renderujTabele();
}

/** D75: „dziś 09:12” albo „2.11.2026 09:12”. */
function fmtKiedy(iso) {
  const d = new Date(iso);
  const godzina = d.toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === new Date().toDateString() ? `dziś ${godzina}` : `${d.toLocaleDateString("pl-PL")} ${godzina}`;
}

const RODZAJE_ZMIAN = { wagi: "plik wag", szablon: "szablon czatu i tokenizer", parametry: "zalecane parametry",
  konfiguracja: "konfiguracja", opis: "opis" };

/** D75: „Zmieniono: szablon czatu i tokenizer, plik wag (pobierze 4,5 GB)” - bez samego opisu. */
function opisZmian(a) {
  const rodzaje = [...new Set(a.zmiany.filter((z) => z.rodzaj !== "opis").map((z) => RODZAJE_ZMIAN[z.rodzaj]))];
  return `Zmieniono: ${rodzaje.join(", ")}` + (a.do_pobrania ? ` (pobierze ${fmtRozmiar(a.do_pobrania)})` : "");
}

async function aktualizuj(m) {
  const a = m.aktualizacja;
  const tabela = wezel("table", "tabela tabela-zwarta");
  for (const z of a.zmiany) {
    const tr = wezel("tr");
    tr.append(wezel("td", null, z.plik), wezel("td", null, z.usuniety ? "usunięty z repozytorium" : RODZAJE_ZMIAN[z.rodzaj]),
      wezel("td", "liczba", fmtRozmiar(z.rozmiar)));
    tabela.append(tr);
  }
  const tak = await potwierdz({
    tytul: `Zaktualizować ${m.id.split("/").pop()}?`, tak: "Aktualizuj", ikona: IK.aktualizacja, szczegoly: tabela,
    tekst: (a.plik_gguf_usuniety ? "Zainstalowanego pliku wag nie ma już w repozytorium - aplikacja dobierze kwantyzację "
      + "jak przy pierwszej instalacji. " : "") + `Pobierze ${fmtRozmiar(a.do_pobrania)}. Stara wersja zostanie usunięta `
      + "po udanej aktualizacji. Rozmowy zostają bez zmian.",
  });
  if (!tak) return;
  try {
    await api("/api/modele/aktualizuj", { method: "POST", body: JSON.stringify({ repo_id: m.id }) });
  } catch (e) {
    komunikat(e.message, true);
  }
}

// --- sortowanie tabel (D82; wyniki także po pobraniach i dacie): nagłówek ↓ malejąco, ↑ rosnąco, potem zwykła kolejność ---

const KOLUMNY_SORTOWANIA = { "Param.": "parametry", "Rozmiar": "rozmiar", "Szybkość": "szybkosc", "Pobrania": "pobrania", "Zaktualizowano": "data", "Wydano": "data" };
const sortowanie = (() => {
  try { return JSON.parse(localStorage.getItem("czatai.sortowanie")) || {}; } catch { return {}; }
})();  // {zainstalowane | wyniki: {pole, kierunek: -1 | 1}}

/** Wartość do sortowania - jak w komórce: „–” (nieznana albo skwantowana spoza GGUF) idzie na koniec.
    „data” - data z kolumny wyników: wydania przy sortowaniu „Najnowsze”, inaczej aktualizacji. */
function wartoscSortowania(m, pole) {
  if (pole === "data") return Date.parse(em.sortuj.value === "najnowsze" ? m.utworzono : m.zaktualizowano) || null;
  if (pole === "szybkosc") return m.szybkosc?.srednia ?? null;  // 6.5a.17
  return pole === "parametry" && m.skwantowany && m.format !== "gguf" ? null : m[pole] ?? null;
}

function posortowane(lista, klucz) {
  const s = sortowanie[klucz];
  if (!s) return lista;
  return [...lista].sort((a, b) => {
    const x = wartoscSortowania(a, s.pole), y = wartoscSortowania(b, s.pole);
    return x === null || y === null ? (x === null) - (y === null) : (x - y) * s.kierunek;
  });
}

/** Nagłówki z KOLUMNY_SORTOWANIA jako przyciski sortowania tabeli `klucz`; odswiez() rysuje ją od nowa. */
function podepnijSortowanie(tabela, klucz, odswiez) {
  for (const th of tabela.querySelectorAll("thead th")) {
    const pole = KOLUMNY_SORTOWANIA[th.textContent.trim()];
    if (!pole) continue;
    const s = sortowanie[klucz];
    th.setAttribute("aria-sort", s?.pole === pole ? (s.kierunek < 0 ? "descending" : "ascending") : "none");
    const b = wezel("button", "sort-naglowek", th.textContent.trim());
    b.type = "button";
    b.title = "Sortuj: malejąco, rosnąco, zwykła kolejność";
    b.addEventListener("click", () => {
      const obecne = sortowanie[klucz];
      sortowanie[klucz] = obecne?.pole !== pole ? { pole, kierunek: -1 } : obecne.kierunek < 0 ? { pole, kierunek: 1 } : null;
      try { localStorage.setItem("czatai.sortowanie", JSON.stringify(sortowanie)); } catch { /* tylko wygoda */ }
      odswiez();
      const nowa = tabela.isConnected ? tabela : em.wyniki.querySelector("table");  // wyniki rysują się od nowa
      nowa?.querySelector(`.sort-naglowek[data-pole="${pole}"]`)?.focus();
    });
    b.dataset.pole = pole;
    th.replaceChildren(b);
  }
}

/** D87: model graficzny w tabeli Zainstalowane - wpis w polach używanych przy sortowaniu. */
const wpisGrafiki = (o) => ({ id: o.repo, grafika: o, parametry: null, rozmiar: o.rozmiar_calkowity ?? o.rozmiar, zainstalowano: o.zainstalowano });

function wierszGrafiki(m) {
  const o = m.grafika;
  const tr = wezel("tr");
  const naKarcie = stanModeli.grafikaNaKarcie === o.repo;
  if (naKarcie) tr.className = "wiersz-aktywny";
  const kol = wezel("div", "komorka-modelu");
  kol.append(wezel("span", "nazwa-modelu", o.nazwa || o.repo.split("/").pop()));
  const pod = wezel("span", "pod-nazwa");
  pod.append(wezel("span", "autor", o.muzyka ? "audio.cpp" : o.repo.split("/")[0]), o.muzyka
    ? plakietka("p-neutralna", "Muzyka", "", "Model muzyki – działa w Studio → Dźwięk")
    : o.powiekszanie
    ? plakietka("p-neutralna", "Powiększanie", IK.obraz, "Powiększa obrazy ×4 – przycisk „Powiększ ×4” w oknie obrazu w Studio")
    : o.lora
    ? plakietka("p-neutralna", "LoRA", IK.obraz, "Dodatek do modeli graficznych tej rodziny – włączasz go w Studio")
    : plakietka("p-neutralna", "Grafika", IK.obraz, "Model graficzny – działa w Studio"),
  plakietka("p-neutralna", o.nazwa_rodziny, "", o.lora ? "Rodzina modeli, do których pasuje ta LoRA" : "Rodzina modelu rozpoznana z nagłówka pliku"));
  if (!o.sprawdzone && !o.lora) pod.append(plakietka("p-uwaga", "niesprawdzone", "", "Tej rodziny nie zmierzono na tym komputerze – ustawienia pochodzą z dokumentacji silnika"));
  kol.append(pod);
  const tdModel = wezel("td");
  tdModel.append(kol);
  const tdStatus = wezel("td", "status-modelu");
  if (!o.kompletny) tdStatus.append(plakietka("p-uwaga", "Niepełna instalacja", IK.uwaga, "Brakuje pliku modelu albo składnika – zainstaluj go ponownie"));
  else if (naKarcie) tdStatus.append(plakietka("p-ok", "Na karcie (Studio)"));
  else tdStatus.textContent = o.lora ? "Zainstalowana" : o.powiekszanie ? "Zainstalowany" : "Nie załadowany";
  const akcje = wezel("div", "akcje-wiersza");
  if (o.kompletny && !o.lora && !o.powiekszanie) akcje.append(przyciskM("Studio", "btn-p", () => otworzStudio(o.repo, o.muzyka ? "dzwiek" : "obraz")));
  akcje.append(przyciskM("Odinstaluj", "btn-odinstaluj", () => odinstalujGrafike(o)));
  const tdAkcje = wezel("td");
  tdAkcje.append(akcje);
  const tdLic = wezel("td");
  tdLic.append(o.licencja ? plakietkaLicencji(o.licencja) : "–");
  tr.append(tdModel, wezel("td", "liczba", "–"), wezel("td", "liczba", fmtRozmiar(m.rozmiar)), wezel("td", "liczba", "–"), tdLic,
    wezel("td", "liczba", fmtData(o.zainstalowano)), tdStatus, tdAkcje);
  return tr;
}

async function odinstalujGrafike(o) {
  const tak = await potwierdz({
    tytul: `Odinstalować ${o.lora ? "LoRA " : ""}${o.nazwa || o.repo.split("/").pop()}?`, tak: "Odinstaluj", niebezpieczne: true,
    tekst: o.muzyka ? `Plik modelu (${fmtRozmiar(o.rozmiar)}) zostanie usunięty z dysku. Utwory w Studio zostają.`
      : o.powiekszanie ? `Plik modelu (${fmtRozmiar(o.rozmiar)}) zostanie usunięty z dysku. Powiększone obrazy zostają; `
        + "przy następnym „Powiększ ×4” Studio zapyta o ponowne pobranie."
      : o.lora ? `Plik LoRA (${fmtRozmiar(o.rozmiar)}) zostanie usunięty z dysku. Obrazy w galerii Studio zostają.`
      : `Plik modelu i składniki (enkodery, VAE), których nie używa inny model graficzny, zostaną usunięte z dysku `
        + `(razem do ${fmtRozmiar(o.rozmiar_calkowity)}). Obrazy w galerii Studio zostają.`,
  });
  if (!tak) return;
  try {
    const w = await api(o.muzyka ? `/api/muzyka/modele/${o.repo}` : o.powiekszanie ? "/api/studio/powiekszanie"
      : `/api/grafika/${o.lora ? "lora" : "modele"}/${o.repo}`, { method: "DELETE" });
    komunikat(`Odinstalowano ${o.repo.split("/").pop()}. Zwolniono ${fmtRozmiar(w.zwolnione || 0)}.`);
  } catch (e) {
    komunikat(e.message, true);
  }
  odswiezZainstalowane();
}

function renderujTabele() {
  const lista = posortowane([...stanModeli.lista, ...(stanModeli.grafika || []).map(wpisGrafiki)], "zainstalowane");
  em.brak.hidden = lista.length > 0;
  em.tabelaRamka.hidden = lista.length === 0;
  const zaladowany = zaladowanyId();
  const silnikZajety = ["laduje", "generuje"].includes(stan.silnik.stan);
  em.tabela.replaceChildren(...lista.map((m) => {
    if (m.grafika) return wierszGrafiki(m);
    const tr = wezel("tr");
    const jestZaladowany = m.id === zaladowany;
    if (jestZaladowany) tr.className = "wiersz-aktywny";

    const tdModel = wezel("td");
    const kol = wezel("div", "komorka-modelu");
    kol.append(wezel("span", "nazwa-modelu", m.id.split("/").pop()));
    const pod = wezel("span", "pod-nazwa");
    pod.append(wezel("span", "autor", m.id.split("/")[0]));
    if (m.bez_cenzury) pod.append(plakietka("p-bez-cenzury", "bez odmów", IK.klodka));
    if (m.polski) pod.append(plakietkaPolski());
    if (m.format === "gguf") pod.append(plakietka("p-neutralna", `GGUF ${m.kwantyzacja_pliku || ""}`.trim(), "",
      "Format GGUF – uruchamia go silnik llama.cpp (Ustawienia → Silnik GGUF)"));
    if (m.wymaga_kodu) pod.append(plakietka("p-uwaga", "własny kod", IK.uwaga));
    if (m.obrazy) pod.append(plakietka("p-neutralna", "obrazy", IK.obraz, "Model widzi obrazy (zainstalowany projektor obrazu)"));
    if (m.dzwiek) pod.append(plakietka("p-neutralna", "dźwięk", "", "Model słyszy nagrania (projektor z koderem dźwięku) – dodasz je spinaczem albo przyciskiem nagrywania (D94)"));
    const doAktualizacji = m.aktualizacja?.stan === "aktualizacja";
    if (doAktualizacji) pod.append(plakietka("p-uwaga", "aktualizacja", IK.aktualizacja, "Autor zmienił pliki modelu po Twojej instalacji"));
    kol.append(pod);
    if (doAktualizacji) kol.append(wezel("span", "opis-aktualizacji", opisZmian(m.aktualizacja)));
    if (m.aktualizacja?.nowsze?.length) {  // D75: heurystyka po nazwie - tylko podpowiedź z linkiem do „Więcej”
      const nowsze = wezel("span", "opis-aktualizacji", "Nowsza wersja u autora: ");
      m.aktualizacja.nowsze.forEach((id, i) => {
        const link = wezel("button", "link-wersji", `${id.split("/").pop()} ›`);
        link.type = "button";
        link.addEventListener("click", () => otworzWiecej(id, false));
        nowsze.append(...(i ? [", "] : []), link);
      });
      kol.append(nowsze);
    }
    tdModel.append(kol);

    const tdStatus = wezel("td", "status-modelu");
    if (!m.kompletny) {
      tdStatus.append(plakietka("p-uwaga", "Niepełna instalacja", IK.uwaga, `Brakuje: ${m.brakuje.join(", ")}`));
    } else if (jestZaladowany) {
      const s = stan.silnik;
      const tekst = s.stan === "laduje" ? "Ładowanie…" : `Załadowany · ${OPIS_KWANTYZACJI[s.kwantyzacja] || ""}`;
      tdStatus.append(plakietka("p-ok", tekst));
    } else {
      tdStatus.textContent = "Nie załadowany";
    }

    const tdAkcje = wezel("td");
    const akcje = wezel("div", "akcje-wiersza");
    if (!m.kompletny) {
      akcje.append(przyciskM("Dokończ instalację", "btn-p", () => zainstaluj(m)));
    } else if (jestZaladowany) {
      const b = przyciskM("Wyładuj", "", () => wyladujZListy());
      b.disabled = silnikZajety;
      akcje.append(b);
    } else {
      const b = przyciskM("Załaduj", "btn-p", () => zaladujZListy(m.id));
      b.disabled = silnikZajety;
      akcje.append(b);
    }
    if (m.kompletny && m.aktualizacja?.stan === "aktualizacja") {
      const b = przyciskM("Aktualizuj", "", () => aktualizuj(m));
      b.disabled = jestZaladowany;
      if (jestZaladowany) b.title = "Najpierw wyładuj model";
      akcje.append(b);
    }
    akcje.append(przyciskM("Więcej", "", () => otworzWiecej(m.id, true)));
    const folder = przyciskM("", "ib", () => pokazFolder(m.id), IK.folder);
    folder.setAttribute("aria-label", `Pokaż folder modelu ${m.id}`);
    folder.title = "Pokaż folder";
    akcje.append(folder);
    const usun = przyciskM("Odinstaluj", "btn-odinstaluj", () => odinstaluj(m));
    if (jestZaladowany) {
      usun.disabled = true;
      usun.title = "Najpierw wyładuj model";
    }
    akcje.append(usun);
    tdAkcje.append(akcje);

    tr.append(tdModel, wezel("td", "liczba", fmtParam(m.parametry)), wezel("td", "liczba", fmtRozmiar(m.rozmiar)), komorkaSzybkosci(m.szybkosc));
    const tdLic = wezel("td");
    tdLic.append(plakietkaLicencji(m.licencja));
    tr.append(tdLic, wezel("td", "liczba", fmtData(m.zainstalowano)), tdStatus, tdAkcje);
    return tr;
  }));
  etykietujKomorki(em.tabela.closest("table"));
  podepnijSortowanie(em.tabela.closest("table"), "zainstalowane", renderujTabele);
}

/** 6.5a.17: średnia szybkość modelu z zapisanych odpowiedzi; szczegóły w dymku. */
function komorkaSzybkosci(s) {
  const td = wezel("td", "liczba", "–");
  if (!s) {
    td.title = "Brak zapisanych odpowiedzi tego modelu (liczą się odpowiedzi od 20 tokenów).";
    return td;
  }
  const l = (x) => String(x).replace(".", ",");
  td.textContent = `${l(s.srednia)} tok/s · ${s.liczba} odp.`;
  td.title = `Średnia z ${s.liczba} odpowiedzi zapisanych w rozmowach (od 20 tokenów). Mediana ${l(s.mediana)} tok/s, `
    + `najszybsza ${l(s.max)}, najwolniejsza ${l(s.min)}. Gdy część modelu działa w RAM albo karta jest zajęta, szybkość spada.`;
  return td;
}

/** Nazwy kolumn przy komórkach - w wąskim oknie tabela układa się w wiersze z etykietami (style.css). */
function etykietujKomorki(tabela) {
  const naglowki = [...tabela.querySelectorAll("thead th")].map((th) => th.textContent.trim());
  for (const tr of tabela.querySelectorAll("tbody tr")) {
    [...tr.children].forEach((td, i) => { if (naglowki[i]) td.dataset.etykieta = naglowki[i]; });
  }
}

async function zaladujZListy(id) {
  try {
    await api("/api/silnik/zaladuj", { method: "POST", body: JSON.stringify({ model_id: id, kwantyzacja: el.kwantyzacja.value }) });
  } catch (e) {
    komunikat(e.message, true);
    return;
  }
  el.wyborModelu.value = id;
  em.okno.close();
  location.hash = "#czat";
  odswiezStatus();
}

async function wyladujZListy() {
  try {
    await api("/api/silnik/wyladuj", { method: "POST" });
  } catch (e) {
    komunikat(e.message, true);
  }
  await odswiezStatus();
  renderujTabele();
}

async function odinstaluj(m) {
  const tak = await potwierdz({
    tytul: `Odinstalować ${m.id.split("/").pop()}?`,
    tekst: `Wszystkie pliki modelu zostaną usunięte z dysku i zwolni się ${fmtRozmiar(m.rozmiar)}. `
      + "Żeby znów go używać, trzeba go zainstalować ponownie.",
    tak: "Odinstaluj",
    niebezpieczne: true,
  });
  if (!tak) return;
  try {
    const { zwolnione } = await api(`/api/modele/${sciezkaId(m.id)}`, { method: "DELETE" });
    komunikat(`Odinstalowano ${m.id}. Zwolniono ${fmtRozmiar(zwolnione || m.rozmiar)}.`);
  } catch (e) {
    komunikat(e.message, true);
  }
  em.okno.close();
  oznaczZainstalowany(m.id, false);
  await odswiezZainstalowane();
}

async function pokazFolder(id) {
  try {
    await api("/api/modele/folder", { method: "POST", body: JSON.stringify({ id: id || null }) });
  } catch (e) {
    komunikat(e.message, true);
  }
}
em.folder.addEventListener("click", () => pokazFolder(null));

// --- wyszukiwarka ---

const zrodlo = () => document.querySelector('input[name="zrodlo"]:checked')?.value || "hf";

/** D64: wyszukiwanie w Hugging Face albo ModelScope; na ModelScope nie ma modeli z bramką. */
function zmienZrodlo() {
  ustawFiltry();
  stanModeli.wyniki = [];
  if (stanModeli.szukano) szukajModeli();
}

// filtry bez znaczenia dla zadania albo źródła - widoczne, ale wyszarzone (D88, D93)
const TYLKO_CZAT = ["f-ukryj-bazowe", "f-kontekst"];
const NIE_CIVITAI = ["f-bez-cenzury", "f-polski", "f-gated", "rozmiar"];  // Civitai: wszystkie treści, bez liczby parametrów
function ustawFiltry() {
  const czat = zadanie() === "czat", civ = zrodlo() === "civitai";
  for (const id of [...TYLKO_CZAT, ...NIE_CIVITAI]) {
    const powod = !czat && TYLKO_CZAT.includes(id) ? "Dotyczy tylko czatu" : civ && NIE_CIVITAI.includes(id) ? "Nie dotyczy Civitai" : "";
    $(id).disabled = Boolean(powod);
    $(id).closest("label").classList.toggle("wylaczony", Boolean(powod));
    $(id).closest("label").title = powod;
  }
  $("opis-modelscope").hidden = zrodlo() !== "modelscope";
  $("opis-civitai").hidden = !civ;
  $("f-gated-etykieta").hidden = zrodlo() === "modelscope";
}
for (const r of document.querySelectorAll('input[name="zrodlo"]')) r.addEventListener("change", zmienZrodlo);

// M0: wyszukiwanie według zadania; te same filtry co w czacie, dopasowane do zadania (decyzja 2026-11-06)
const zadanie = () => document.querySelector('input[name="zadanie"]:checked')?.value || "czat";
const PRZYKLADY_FRAZY = { czat: "np. qwen, llama, gemma 4b", grafika: "np. flux, stable diffusion, sdxl",
  mowa: "np. kokoro, xtts, chatterbox", muzyka: "np. musicgen, ace-step, stable audio", wideo: "np. wan, ltx-video" };
const rodzinyCzatu = em.fRodzina.innerHTML;

/** Filtr „Rodzina”: rodziny czatu (Qwen, Llama...) albo rodziny zadania (grafika: FLUX, SDXL...); bez rodzin - wyszarzony. */
async function ustawRodziny(z) {
  em.fRodzina.value = "";
  if (z === "czat") {
    em.fRodzina.innerHTML = rodzinyCzatu;
  } else {
    let lista = [];
    try { lista = await api(`/api/hf/rodziny?zadanie=${z}`); } catch { /* bez listy - filtr wyszarzony */ }
    em.fRodzina.replaceChildren(Object.assign(wezel("option", null, "Wszystkie"), { value: "" }),
      ...lista.map((n) => Object.assign(wezel("option", null, n), { value: n })));
  }
  const brak = em.fRodzina.options.length < 2;
  em.fRodzina.disabled = brak;
  em.fRodzina.closest("label").classList.toggle("wylaczony", brak);
  em.fRodzina.closest("label").title = brak ? "Dla tego zadania nie ma podziału na rodziny" : "";
}

async function zmienZadanie() {
  const czat = zadanie() === "czat";
  await ustawRodziny(zadanie());
  const ms = document.querySelector('input[name="zrodlo"][value="modelscope"]');
  ms.disabled = !czat;  // ModelScope inaczej oznacza zadania - tylko czat
  ms.closest("label").title = czat ? "" : "Dla tego zadania tylko Hugging Face";
  const civ = document.querySelector('input[name="zrodlo"][value="civitai"]');
  civ.disabled = zadanie() !== "grafika";  // D93: Civitai ma tylko modele graficzne
  civ.closest("label").title = civ.disabled ? "Civitai ma tylko modele graficzne – wybierz zadanie „Grafika”" : "";
  if ((!czat && ms.checked) || (civ.disabled && civ.checked)) document.querySelector('input[name="zrodlo"][value="hf"]').checked = true;
  ustawFiltry();
  em.fraza.placeholder = PRZYKLADY_FRAZY[zadanie()];
  stanModeli.wyniki = [];
  szukajModeli();
}
for (const r of document.querySelectorAll('input[name="zadanie"]')) r.addEventListener("change", zmienZadanie);

function renderujPolecane(lista) {
  $("polecane").hidden = !lista.length;
  $("polecane-lista").replaceChildren(...lista.map((p) => {
    const li = wezel("li");
    li.append(wezel("strong", null, p.nazwa), wezel("span", "opis-polecanego", p.opis + (p.czas_30s
      ? ` Na tym komputerze: ok. ${fmtCzasMuzyki(p.czas_30s)} na 30 s utworu.` : "")), plakietkaDopasowania(p.dopasowanie));
    if (p.instalacja === "glos") {
      li.append(przyciskM("Ustawienia → Głos", "", () => {
        location.hash = "ustawienia";
        requestAnimationFrame(() => $("u-glos").scrollIntoView({ block: "start" }));
      }));
    }
    if (p.instalacja === "grafika") li.append(przyciskM("Zainstaluj", "btn-p", () => zainstalujGrafike(p.id, p.plik), IK.pobierz));
    if (p.instalacja === "muzyka") {  // M3 (D90): urządzenie i czas liczone dla profilu sprzętu
      const b = p.zainstalowany ? przyciskM("Zainstalowany", "btn-wylaczony") : przyciskM("Zainstaluj", "btn-p", () => zainstalujMuzyke(p), IK.pobierz);
      b.disabled = Boolean(p.zainstalowany) || !p.urzadzenie;
      li.append(b);
    }
    return li;
  }));
}

function ustawLinkZrodla(adres, ms) {
  em.oknoLink.href = adres;
  em.oknoLink.lastChild.textContent = ms ? "Otwórz na ModelScope" : "Otwórz na Hugging Face";
}

let numerSzukania = 0;
/** Wyszukuje od nowa albo (dolacz=true) doładowuje kolejne wyniki („Pokaż więcej”). */
async function szukajModeli(dolacz = false) {
  stanModeli.szukano = true;
  stanModeli.limit = dolacz ? Math.min(MAKS_WYNIKOW, stanModeli.limit + KROK_WYNIKOW) : KROK_WYNIKOW;
  const parametry = new URLSearchParams({
    q: em.fraza.value.trim(),
    sort: em.sortuj.value,
    max_param: em.rozmiar.value,
    bez_cenzury: em.fBezCenzury.checked,
    polski: em.fPolski.checked,
    wolne: em.fWolne.checked,
    gated: em.fGated.checked,
    bez_safetensors: em.fBezSafetensors.checked,
    gguf: em.fGguf.checked,
    skwantowane: em.fSkwantowane.checked,
    bazowe: !em.fUkryjBazowe.checked,
    dopasowanie: em.fDopasowanie.value,
    rodzina: em.fRodzina.value,
    min_kontekst: em.fKontekst.value,
    limit: stanModeli.limit,
    zrodlo: zrodlo(),
    zadanie: zadanie(),
  });
  for (const [klucz, wartosc] of [...parametry]) {
    // „Dowolny”/„Wszystkie” = brak parametru; rozmiar zostaje pusty, bo bez niego serwer przyjmuje „do 8 B”
    if (wartosc === "" && klucz !== "max_param") parametry.delete(klucz);
  }
  const nr = ++numerSzukania;
  em.status.textContent = em.fKontekst.value ? "Szukam (sprawdzam długość kontekstu modeli)…" : "Szukam…";
  em.wyniki.setAttribute("aria-busy", "true");
  em.wiecej.disabled = true;
  try {
    const dane = await api(`/api/hf/szukaj?${parametry}`);
    if (nr !== numerSzukania) return;
    stanModeli.wyniki = dane.wyniki;
    stanModeli.wiecej = dane.wiecej && stanModeli.limit < MAKS_WYNIKOW;
    const p = stanModeli.profil;
    const budzet = p ? (p.gpu ? `${gb(p.vram_budzet)} GB VRAM dla modeli` : "pracy na CPU") : "tego komputera";
    em.status.textContent = `Online · ${dane.wyniki.length} wyników${stanModeli.wiecej ? " (są kolejne)" : ""}`
      + ` · dopasowanie ${zadanie() === "czat" ? "liczone" : "szacowane z rozmiaru plików"} dla ${budzet}`;
    renderujPolecane(dane.polecane || []);
  } catch (e) {
    if (nr !== numerSzukania) return;
    stanModeli.wyniki = [];
    stanModeli.wiecej = false;
    em.status.textContent = "";
    renderujWyniki(e.message);
    return;
  } finally {
    if (nr === numerSzukania) {
      em.wyniki.removeAttribute("aria-busy");
      em.wiecej.disabled = false;
    }
  }
  const przewiniecie = em.panelS.closest(".przewijany").scrollTop;
  renderujWyniki();
  if (dolacz) em.panelS.closest(".przewijany").scrollTop = przewiniecie; // zostań w miejscu listy
}
em.wiecej.addEventListener("click", () => szukajModeli(true));

function renderujWyniki(blad = null) {
  em.wiecej.hidden = Boolean(blad) || !stanModeli.wiecej;
  if (blad || !stanModeli.wyniki.length) {
    const p = wezel("div", blad ? "pusto-duze blad-wyszukiwania" : "pusto-duze");
    p.append(wezel("p", null, blad || "Nic nie znaleziono. Zmień frazę albo filtry."));
    em.wyniki.replaceChildren(p);
    return;
  }
  // lista (tabela) zamiast kafelków
  const ramka = wezel("div", "tabela-ramka");
  const tabela = wezel("table", "tabela tabela-wynikow");
  const najnowsze = em.sortuj.value === "najnowsze";
  tabela.innerHTML = '<thead><tr><th scope="col">Model</th><th scope="col">Param.</th><th scope="col">Rozmiar</th>'
    + `<th scope="col">Pobrania</th><th scope="col">${najnowsze ? "Wydano" : "Zaktualizowano"}</th>`
    + '<th scope="col" class="w-prawo">Akcje</th></tr></thead>';
  const tbody = wezel("tbody");
  tbody.append(...posortowane(stanModeli.wyniki, "wyniki").map(wierszWyniku));
  tabela.append(tbody);
  etykietujKomorki(tabela);
  podepnijSortowanie(tabela, "wyniki", () => renderujWyniki());
  ramka.append(tabela);
  em.wyniki.replaceChildren(ramka);
}

function przyciskInstalacji(w, maly = true) {
  const inst = stanModeli.instalacja;
  const rozmiar = w.rozmiar ? ` (${[w.kwantyzacja, fmtRozmiar(w.rozmiar)].filter(Boolean).join(", ")})` : "";
  const klasa = maly ? "" : "btn-normalny";
  if (w.zainstalowany) {
    const b = przyciskM("Zainstalowany", `btn-wylaczony ${klasa}`, null, IK.ok);
    b.setAttribute("aria-disabled", "true");
    return b;
  }
  if (AKTYWNE.includes(inst.stan) && inst.repo_id === w.id) {
    return przyciskM("Anuluj instalację", klasa, anulujInstalacje);
  }
  if (w.zadanie === "grafika" && !w.nieobslugiwany) {  // D86: plan instalacji (silnik, model, składniki) przed pobraniem
    const b = przyciskM(w.dopasowanie === "za_duzy" ? "Zainstaluj mimo to" : "Zainstaluj", w.dopasowanie === "za_duzy" ? klasa : `btn-p ${klasa}`,
      () => zainstalujGrafike(w.id), IK.pobierz);
    if (AKTYWNE.includes(inst.stan)) { b.disabled = true; b.title = "Trwa inna instalacja"; }
    return b;
  }
  if (w.zadanie === "muzyka" && w.muzyka?.length) {  // D96: paczka GGUF dla audio.cpp z katalogu muzyki
    const b = przyciskM(w.dopasowanie === "za_duzy" ? "Zainstaluj mimo to" : "Zainstaluj", w.dopasowanie === "za_duzy" ? klasa : `btn-p ${klasa}`,
      () => zainstalujMuzykeZWyniku(w), IK.pobierz);
    if (AKTYWNE.includes(inst.stan)) { b.disabled = true; b.title = "Trwa inna instalacja"; }
    return b;
  }
  if (w.zadanie === "mowa" && w.glos) {  // D103: model czytania odpowiedzi - instalacja jak w Ustawieniach → Głos
    const b = przyciskM(w.dopasowanie === "za_duzy" ? "Zainstaluj mimo to" : "Zainstaluj", w.dopasowanie === "za_duzy" ? klasa : `btn-p ${klasa}`,
      async () => {
        $("glos-model").value = w.glos;  // po instalacji glos.js wybierze go do czytania
        await zainstalujGlos("mowa", w.glos);
      }, IK.pobierz);
    if (AKTYWNE.includes(inst.stan)) { b.disabled = true; b.title = "Trwa inna instalacja"; }
    return b;
  }
  if (w.nieobslugiwany || w.safetensors === false) {
    const b = przyciskM("Nieobsługiwany", `btn-wylaczony ${klasa}`);
    b.disabled = true;
    b.title = `Silnik CzatAI nie uruchomi tego modelu: ${w.nieobslugiwany || "brak plików safetensors"}.`;
    return b;
  }
  if (w.gated) {
    const b = przyciskM("Wymaga tokenu", `btn-wylaczony ${klasa}`);
    b.disabled = true;
    b.title = "Model gated: zaakceptuj licencję na stronie modelu i dodaj token HF w Ustawieniach (wkrótce).";
    return b;
  }
  const zajete = AKTYWNE.includes(inst.stan);
  const b = w.dopasowanie === "za_duzy"
    ? przyciskM(`Zainstaluj mimo to${maly ? "" : rozmiar}`, klasa, () => zainstaluj(w), IK.pobierz)
    : przyciskM(`Zainstaluj${maly ? "" : rozmiar}`, `btn-p ${klasa}`, () => zainstaluj(w), IK.pobierz);
  if (zajete) {
    b.disabled = true;
    b.title = "Trwa inna instalacja";
  }
  return b;
}

function wierszWyniku(w) {
  const tr = wezel("tr");
  if (w.zainstalowany) tr.className = "wiersz-zainstalowany";

  const tdModel = wezel("td");
  const kol = wezel("div", "komorka-modelu");
  const nazwa = wezel("span", "nazwa-modelu", w.nazwa);
  const pod = wezel("span", "pod-nazwa");
  pod.append(wezel("span", "autor", w.autor));
  for (const t of [w.rodzina, w.kontekst ? `kontekst ${fmtKontekst(w.kontekst)}` : null]) {
    if (t) pod.append(wezel("span", "autor", `· ${t}`));
  }
  const plakietki = wezel("div", "plakietki");
  plakietki.append(...plakietkiModelu(w));
  kol.append(nazwa, pod, plakietki);
  const inst = stanModeli.instalacja;
  if (AKTYWNE.includes(inst.stan) && inst.repo_id === w.id) {
    const postep = wezel("div", "postep postep-maly");
    postep.dataset.postepId = w.id;
    postep.setAttribute("role", "progressbar");
    postep.setAttribute("aria-label", `Instalowanie ${w.nazwa}`);
    postep.append(wezel("span"));
    kol.append(postep);
    ustawPostep(postep, inst);
  }
  if (w.zrodlo === "civitai") {  // D93: miniatura z Civitai (bez rozmycia - decyzja użytkownika)
    const rzad = wezel("div", "model-z-miniatura");
    const img = Object.assign(wezel("img", "miniatura-modelu"), { src: w.miniatura || "", alt: "", loading: "lazy", referrerPolicy: "no-referrer" });
    if (!w.miniatura) img.hidden = true;
    rzad.append(img, kol);
    tdModel.append(rzad);
  } else {
    tdModel.append(kol);
  }

  const najnowsze = em.sortuj.value === "najnowsze";
  const tdAkcje = wezel("td");
  const akcje = wezel("div", "akcje-wiersza");
  const wiecej = w.zrodlo === "civitai"
    ? Object.assign(wezel("a", "btn btn-male", "Strona ↗"), { href: w.strona, target: "_blank", rel: "noopener noreferrer" })
    : przyciskM("Więcej", "", () => otworzWiecej(w.id, false));
  akcje.append(wiecej, przyciskInstalacji(w));
  tdAkcje.append(akcje);
  tr.append(
    tdModel,
    wezel("td", "liczba", w.skwantowany && w.format !== "gguf" ? "–" : fmtParam(w.parametry)),
    wezel("td", "liczba", w.rozmiar ? fmtRozmiar(w.rozmiar) : "–"),
    wezel("td", "liczba", fmtIlosc(w.pobrania)),
    wezel("td", "liczba", fmtData(najnowsze ? w.utworzono : w.zaktualizowano)),
    tdAkcje,
  );
  return tr;
}

// --- profil sprzętu (D25) ---

function opisProfilu(p) {
  const czesci = [];
  if (p.gpu) czesci.push(`${p.gpu} · VRAM ${gb(p.vram_calkowite)} GB (dla modeli ${gb(p.vram_budzet)} GB)`);
  else czesci.push("brak karty NVIDIA – modele działają na procesorze");
  czesci.push(`RAM ${gb(p.ram_calkowite)} GB (na offload ${gb(p.ram_budzet)} GB)`);
  czesci.push(`profil z ${fmtData(p.wykryto)}`);
  return czesci.join(" · ");
}

function pokazProfil(p) {
  stanModeli.profil = p;
  const tekst = $("opis-sprzetu");
  tekst.textContent = p.zmiana
    ? `Sprzęt różni się od zapisanego profilu (${p.zmiana}). Kliknij „Sprawdź ponownie”, żeby oceny modeli pasowały do tego komputera.`
    : opisProfilu(p);
  $("pasek-sprzetu").classList.toggle("zmiana", Boolean(p.zmiana));
  tekst.title = p.zmiana ? opisProfilu(p) : `Wykryto: ${new Date(p.wykryto).toLocaleString("pl-PL")}. `
    + "Rezerwa systemu: VRAM " + `${gb(p.vram_rezerwa)} GB, RAM ${gb(p.ram_rezerwa)} GB.`;
}

async function wczytajProfil() {
  try {
    pokazProfil(await api("/api/sprzet"));
  } catch {
    $("opis-sprzetu").textContent = "Nie udało się odczytać profilu sprzętu.";
  }
}

$("sprawdz-sprzet").addEventListener("click", async (e) => {
  const przycisk = e.currentTarget;
  przycisk.disabled = true;
  try {
    pokazProfil(await api("/api/sprzet/sprawdz", { method: "POST" }));
    komunikat("Zapisano nowy profil sprzętu. Oceny modeli zostały przeliczone.");
    if (stanModeli.szukano) szukajModeli();
  } catch (err) {
    komunikat(err.message, true);
  } finally {
    przycisk.disabled = false;
  }
});

function oznaczZainstalowany(id, zainstalowany) {
  const w = stanModeli.wyniki.find((x) => x.id === id);
  if (w) w.zainstalowany = zainstalowany;
  if (stanModeli.wyniki.length) renderujWyniki();
}

em.form.addEventListener("submit", (e) => { e.preventDefault(); szukajModeli(); });
for (const f of [em.sortuj, em.rozmiar, em.fBezCenzury, em.fPolski, em.fWolne, em.fGated, em.fBezSafetensors, em.fGguf, em.fSkwantowane,
  em.fUkryjBazowe, em.fDopasowanie, em.fRodzina, em.fKontekst]) {
  f.addEventListener("change", () => szukajModeli());
}

// --- instalacja ---

/** w: {id, wymaga_kodu, autor_ocena} - wynik wyszukiwania albo wiersz zainstalowanego modelu. */
async function zainstaluj(w) {
  const podobny = w.autor_ocena?.podobny_do;
  if (podobny) {
    const tak = await potwierdz({
      tytul: "Możliwe podszywanie się pod oficjalny model",
      tekst: `Autor „${w.id.split("/")[0]}” ma nazwę łudząco podobną do oficjalnej organizacji „${podobny}”, `
        + "ale nią nie jest. Złośliwe repozytoria często tak udają znane modele. Sprawdź dokładnie nazwę "
        + "i opis, zanim zainstalujesz.",
      tak: "Zainstaluj mimo to",
      niebezpieczne: true,
      ikona: IK.uwaga,
    });
    if (!tak) return;
  }
  if (w.wymaga_kodu) {
    let analiza = null;
    try {
      analiza = widokAnalizyKodu(await api(`/api/hf/kod?id=${encodeURIComponent(w.id)}`));
    } catch (e) {
      analiza = wezel("p", "blad-wiad", `Nie udało się przeanalizować kodu: ${e.message}`);
    }
    const tak = await potwierdz({
      tytul: "Ten model zawiera własny kod Pythona",
      tekst: "Do działania potrzebuje kodu dostarczonego przez autora modelu. Kod uruchomi się na tym komputerze "
        + "z Twoimi uprawnieniami i może zrobić wszystko, co zwykły program. Instaluj tylko modele z zaufanych źródeł.",
      tak: "Rozumiem, zainstaluj",
      niebezpieczne: true,
      ikona: IK.uwaga,
      szczegoly: analiza,
    });
    if (!tak) return;
  }
  try {
    await api("/api/modele/pobierz", { method: "POST", body: JSON.stringify({ repo_id: w.id, zgoda_na_kod: Boolean(w.wymaga_kodu), plik_gguf: w.plik_gguf, zrodlo: w.zrodlo || "hf",
      obrazy: w.obrazy !== false }) });
  } catch (e) {
    komunikat(e.message, true);
  }
}

/** Wynik analizy plików .py (bezpieczenstwo.podsumuj_kod) jako element do okna. */
function widokAnalizyKodu(a) {
  const ramka = wezel("div", "analiza-kodu");
  if (!a.pliki.length) {
    ramka.append(wezel("p", "przypis", "Model nie ma plików .py w głównym folderze repozytorium."));
    return ramka;
  }
  ramka.append(wezel("p", "przypis", `Pliki kodu: ${a.pliki.map((p) => `${p.nazwa} (${fmt(p.linie)} linii)`).join(", ")}`));
  const lista = wezel("ul", "kategorie-kodu");
  for (const [klucz, nazwa] of Object.entries(a.nazwy_kategorii)) {
    const ile = a.kategorie[klucz];
    const li = wezel("li", ile ? "kategoria-znaleziona" : "kategoria-czysta");
    li.innerHTML = ile ? IK.uwaga : IK.ok;
    li.append(document.createTextNode(`${nazwa}: ${ile ? `${ile} ${ile === 1 ? "miejsce" : "miejsc"}` : "nie znaleziono"}`));
    lista.append(li);
  }
  ramka.append(lista);
  if (a.znaleziska.length) {
    const szczegoly = wezel("details", "znaleziska");
    szczegoly.append(wezel("summary", null, `Pokaż znalezione miejsca (${a.znaleziska.length})`));
    const ul = wezel("ul");
    for (const z of a.znaleziska.slice(0, 200)) ul.append(wezel("li", null, `${z.plik}:${z.linia} – ${z.opis}`));
    szczegoly.append(ul);
    ramka.append(szczegoly);
  }
  ramka.append(wezel("p", "przypis",
    "To automatyczna podpowiedź, a nie gwarancja: sprytnie ukryty kod może ominąć analizę. Znalezisko też nie musi "
    + "oznaczać złych zamiarów (np. model może legalnie pobierać dodatkowe pliki)."));
  return ramka;
}

async function anulujInstalacje() {
  try {
    await api("/api/modele/pobierz/anuluj", { method: "POST" });
  } catch (e) {
    komunikat(e.message, true);
  }
}
em.instAnuluj.addEventListener("click", anulujInstalacje);
em.instZamknij.addEventListener("click", () => { stanModeli.zamknietyWynik = true; em.instalacja.hidden = true; });

function ustawPostep(pasek, s) {
  const [zrobione, razem] = s.stan === "weryfikacja" ? [s.sprawdzone, s.do_sprawdzenia] : [s.pobrane, s.calkowite];
  const procent = razem ? Math.min(100, (100 * zrobione) / razem) : 0;
  const wypelnienie = pasek.querySelector("span");
  pasek.classList.toggle("nieokreslony", s.stan === "przygotowanie");
  wypelnienie.style.width = s.stan === "przygotowanie" ? "" : `${procent}%`;
  pasek.setAttribute("aria-valuenow", String(Math.round(procent)));
  return procent;
}

function zastosujInstalacje(s) {
  const poprzedni = stanModeli.instalacja;
  stanModeli.instalacja = s;
  const aktywna = AKTYWNE.includes(s.stan);
  if (aktywna) { stanModeli.widzianaAktywna = true; stanModeli.zamknietyWynik = false; }
  const nazwa = (s.repo_id || "").split("/").pop();

  // pasek na dole ekranu Modele
  const pokaz = aktywna || (stanModeli.widzianaAktywna && !stanModeli.zamknietyWynik && s.stan !== "brak");
  em.instalacja.hidden = !pokaz;
  em.instAnuluj.hidden = !aktywna;
  em.instZamknij.hidden = aktywna;
  em.instalacja.classList.toggle("blad", s.stan === "blad");
  const procent = ustawPostep(em.instalacja.querySelector(".postep"), s);
  em.instUwaga.textContent = "";
  if (s.stan === "przygotowanie") {
    em.instTytul.textContent = `Instalowanie: ${nazwa}`;
    em.instOpis.textContent = "Przygotowanie…";
  } else if (s.stan === "pobiera") {
    em.instTytul.textContent = `Instalowanie: ${nazwa}`;
    const czesci = [`${fmtRozmiar(s.pobrane)} z ${fmtRozmiar(s.calkowite)}`];
    if (s.predkosc) czesci.push(`${fmtRozmiar(s.predkosc)}/s`);
    if (s.pozostalo_s != null) czesci.push(`zostało ${fmtCzas(s.pozostalo_s)}`);
    em.instOpis.textContent = czesci.join(" · ");
    em.instUwaga.textContent = `${Math.floor(procent)}% · po anulowaniu ukończone pliki zostają na dysku, a przerwany plik pobierze się od nowa`;
  } else if (s.stan === "weryfikacja") {
    em.instTytul.textContent = `Sprawdzanie plików: ${nazwa}`;
    em.instOpis.textContent = `Suma kontrolna SHA-256: ${fmtRozmiar(s.sprawdzone)} z ${fmtRozmiar(s.do_sprawdzenia)}`;
    em.instUwaga.textContent = "Porównuję pliki wag z wartościami podanymi przez Hugging Face, żeby wykryć pliki podmienione lub uszkodzone.";
  } else if (s.stan === "zakonczone") {
    em.instTytul.textContent = `Zainstalowano: ${nazwa}`;
    em.instOpis.textContent = "Pliki sprawdzone (SHA-256). Model jest na liście zainstalowanych i można go załadować.";
  } else if (s.stan === "blad") {
    em.instTytul.textContent = `Instalacja nie powiodła się: ${nazwa}`;
    em.instOpis.textContent = s.blad || "";
  } else if (s.stan === "anulowano") {
    em.instTytul.textContent = `Anulowano instalację: ${nazwa}`;
    em.instOpis.textContent = "Ukończone pliki zostały na dysku; ponowna instalacja pobierze tylko brakujące.";
  }

  // znacznik w menu bocznym
  document.dispatchEvent(new CustomEvent("czatai:instalacja", { detail: s })); // np. sekcja Głos w Ustawieniach
  em.navInstalacja.hidden = !aktywna;
  em.navInstalacja.textContent = s.stan === "pobiera" ? `${Math.floor(procent)}%` : s.stan === "weryfikacja" ? "sprawdzanie" : "…";

  // karty wyników: pełne odświeżenie przy zmianie stanu, w trakcie tylko paski
  if (poprzedni.stan !== s.stan || poprzedni.repo_id !== s.repo_id) {
    if (s.stan === "zakonczone") oznaczZainstalowany(s.repo_id, true);
    else if (stanModeli.wyniki.length) renderujWyniki();
    if (!aktywna && stanModeli.widzianaAktywna) odswiezZainstalowane();
  } else if (aktywna) {
    for (const p of em.wyniki.querySelectorAll("[data-postep-id]")) ustawPostep(p, s);
  }
}

function polaczPostep() {
  const zrodlo = new EventSource("/api/modele/postep");
  zrodlo.addEventListener("stan", (e) => zastosujInstalacje(JSON.parse(e.data)));
  // EventSource sam wznawia połączenie po zerwaniu (np. restart serwera)
}

// --- okno „Więcej” (D12) ---

function sekcja(tytul) {
  const s = wezel("section", "sekcja-okna");
  s.append(wezel("h3", null, tytul));
  return s;
}

function pozycja(dl, etykieta, wartosc) {
  if (wartosc == null || wartosc === "" || (Array.isArray(wartosc) && !wartosc.length)) return;
  const d = wezel("div");
  const dd = wezel("dd");
  if (wartosc instanceof Node) dd.append(wartosc);
  else dd.textContent = Array.isArray(wartosc) ? wartosc.join(", ") : String(wartosc);
  d.append(wezel("dt", null, etykieta), dd);
  dl.append(d);
}

function linkHF(repo, tekst) {
  const a = wezel("a", null, tekst || repo);
  a.href = `https://huggingface.co/${sciezkaId(repo)}`;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

async function otworzWiecej(id, lokalny) {
  em.oknoTytul.textContent = id.split("/").pop();
  em.oknoPodtytul.textContent = "Wczytywanie szczegółów…";
  em.oknoPlakietki.replaceChildren();
  const ms = !lokalny && stanModeli.wyniki.find((x) => x.id === id)?.zrodlo === "modelscope";
  em.oknoTresc.replaceChildren(wezel("div", "wczytywanie", lokalny ? "" : `Pobieram dane z ${ms ? "ModelScope" : "Hugging Face"}…`));
  em.oknoAkcja.replaceChildren();
  ustawLinkZrodla(ms ? `https://www.modelscope.cn/models/${sciezkaId(id)}` : `https://huggingface.co/${sciezkaId(id)}`, ms);
  if (!em.okno.open) em.okno.showModal();
  let d;
  try {
    d = await api(lokalny ? `/api/modele/szczegoly?id=${encodeURIComponent(id)}`
      : `/api/${ms ? "modelscope" : "hf"}/model?id=${encodeURIComponent(id)}`);
  } catch (e) {
    em.oknoPodtytul.textContent = "";
    em.oknoTresc.replaceChildren(wezel("div", "blad-wiad", e.message));
    return;
  }
  renderujWiecej(d, lokalny);
}

/** Ocena w oknie „Więcej” jak na liście wyników (pamiec.najlepsza_ocena): najlepszy osiągalny tryb, nie zawsze 4-bit. */
function najlepszaPamiec(pamiec, gguf) {
  if (gguf) return pamiec[0] || null;
  const tryb = (nazwa) => pamiec.find((p) => p.tryb === nazwa);
  for (const nazwa of ["brak", "4bit", "8bit", "jak w pliku"]) if (tryb(nazwa)?.ocena === "ok") return tryb(nazwa);
  for (const nazwa of ["brak", "8bit"]) if (tryb(nazwa)?.ocena === "offload") return tryb(nazwa);
  return tryb("4bit") || tryb("jak w pliku") || pamiec[0] || null;
}

function renderujWiecej(d, lokalny) {
  const t = d.techniczne;
  const baza = d.pochodzenie.find((p) => p.relacja !== "kwantyzacja") || d.pochodzenie[0];
  em.oknoPodtytul.textContent = d.autor + (baza ? ` · na podstawie ${baza.repo}` : "");
  const najlepszy = najlepszaPamiec(d.pamiec, t.format === "gguf");
  const zZadania = !lokalny && stanModeli.wyniki.find((x) => x.id === d.id && x.zadanie);  // M0: grafika, mowa...
  em.oknoPlakietki.replaceChildren(...plakietkiModelu(zZadania ? zZadania : {
    dopasowanie: najlepszy?.ocena, bez_cenzury: d.bez_cenzury, polski: d.polski, licencja: t.licencja,
    gated: d.gated, wymaga_kodu: d.wymaga_kodu, autor_ocena: d.bezpieczenstwo.autor,
    czatowy: d.czatowy, nieobslugiwany: d.nieobslugiwany, format: t.format,
    kwantyzacja_pliku: t.plik_gguf && (t.plik_gguf.match(/(IQ\d_[A-Z]+|Q\d_K_(?:XL|[SML])|Q\d_K|Q\d_[01]|BF16|F16)/i) || [])[1],
  }));

  // 1. Dane techniczne
  const s1 = sekcja("Dane techniczne");
  if (d.oryginal_hf) {  // D64: lustro z ModelScope porównane z oryginałem na HF (SHA-256 plików wag)
    const o = d.oryginal_hf;
    em.oknoPlakietki.append(o.stan === "zgodny"
      ? plakietka("p-ok", "zgodny z oryginałem na HF", IK.ok, `Pliki wag są identyczne (SHA-256) z ${o.repo} na Hugging Face`)
      : o.stan === "rozny"
        ? plakietka("p-zle", "inny niż oryginał na HF", IK.uwaga, `Pliki wag różnią się od ${o.repo} na Hugging Face – to może być inna wersja albo podmiana`)
        : plakietka("p-uwaga", "brak oryginału do porównania", IK.uwaga, "Na Hugging Face nie znaleziono modelu o tych samych plikach – pochodzenia nie da się potwierdzić"));
    if (o.gated) {
      s1.append(wezel("p", "przypis", `Na Hugging Face ten model (${o.repo}) wymaga akceptacji licencji – jej warunki obowiązują także przy pobraniu z lustra.`));
    }
  }
  const dl = wezel("dl", "dane");
  pozycja(dl, "Parametry", t.skwantowany && t.format !== "gguf" ? `${fmtParam(t.parametry)} (wartość w pliku, wagi skwantowane)` : fmtParam(t.parametry));
  if (t.format === "gguf") pozycja(dl, "Format", `GGUF (silnik llama.cpp) · plik: ${t.plik_gguf || "brak pasującego"}`);
  pozycja(dl, "Architektura", [t.architektura, t.typ_modelu && `(${t.typ_modelu})`].filter(Boolean).join(" ") || null);
  pozycja(dl, "Maks. kontekst", t.kontekst ? `${fmt(t.kontekst)} tokenów` : null);
  pozycja(dl, "Warstwy", t.warstwy);
  const lic = wezel("span");
  lic.append(t.licencja.wolna == null ? document.createTextNode("nieznana") : linkHF(d.id, t.licencja.nazwa));
  if (t.licencja.wolna === false) lic.append(document.createTextNode(" · z ograniczeniami użycia"));
  if (t.licencja.wolna === true) lic.append(document.createTextNode(" · wolna"));
  lic.querySelector("a")?.setAttribute("href", `https://huggingface.co/${sciezkaId(d.id)}/blob/main/README.md`);
  pozycja(dl, "Licencja", lic);
  pozycja(dl, "Autor", d.autor);
  if (t.utworzono || t.zaktualizowano) pozycja(dl, "Utworzono / zaktualizowano", `${fmtData(t.utworzono)} / ${fmtData(t.zaktualizowano)}`);
  if (t.pobrania != null) pozycja(dl, "Pobrania / polubienia", `${fmt(t.pobrania)} / ${fmt(t.polubienia ?? 0)}`);
  pozycja(dl, "Języki", t.jezyki);
  pozycja(dl, "Typy wag", t.typy_wag);
  s1.append(dl);
  if (t.tagi.length) {
    const tagi = wezel("div", "tagi");
    tagi.append(...t.tagi.map((x) => wezel("span", "tag", x)));
    s1.append(tagi);
  }

  // 2. Pamięć i dopasowanie
  const s2 = sekcja("Pamięć i dopasowanie");
  let wybranyGguf = t.plik_gguf;
  let odswiezWybor = () => {};  // przycisk instalacji i lista plików; ustawiane niżej (model z HF)
  const kandydaci = new Set(d.kwantyzacje.map((k) => k.plik));
  if (zZadania) {  // M0: szacunek z rozmiaru plików, bez trybów i kwantyzacji czatu
    const ocena = wezel("p");
    ocena.append(`Wagi: ok. ${zZadania.rozmiar ? fmtRozmiar(zZadania.rozmiar) : "nieznany rozmiar"} `, plakietkaDopasowania(zZadania.dopasowanie));
    s2.append(ocena, wezel("p", "przypis", zZadania.zadanie === "grafika" && !zZadania.nieobslugiwany
      ? "Model z brakującymi składnikami (enkoder tekstu, VAE), które instalacja pobierze razem z nim. Silnik grafiki trzyma część wag "
        + "w RAM i doładowuje je na kartę, więc model większy niż karta też zadziała, tylko wolniej."
      : "Szacunek z rozmiaru plików repozytorium: z każdego składnika (np. unet, enkoder tekstu, VAE) "
        + "najmniejsza wersja wag. CzatAI nie ma jeszcze silnika dla tego zadania – pojawi się w kolejnych etapach planu multimediów."));
  } else if (d.kwantyzacje.length) {
    // 6.2.2: wybór pliku GGUF przed instalacją; domyślnie wybór automatyczny
    const ramka = wezel("div", "tabela-przewijana");
    const tab = wezel("table", "tabela tabela-zwarta");
    tab.innerHTML = `<thead><tr><th scope="col">Kwantyzacja do instalacji</th><th scope="col" class="w-prawo">Plik</th><th scope="col"></th></tr></thead>`;
    const p = stanModeli.profil;
    tab.querySelector("th:last-child").textContent = p?.gpu ? `Ocena dla ${p.gpu}` : "Ocena dla tego komputera (CPU)";
    const tbody = wezel("tbody");
    for (const k of d.kwantyzacje) {
      const id = `gguf-${k.kwantyzacja}`;
      const radio = Object.assign(wezel("input"), { type: "radio", name: "kwantyzacja-gguf", id, value: k.plik, checked: k.plik === wybranyGguf });
      radio.addEventListener("change", () => { wybranyGguf = k.plik; odswiezWybor(); });
      const etykieta = wezel("label", null, k.kwantyzacja);
      etykieta.htmlFor = id;
      if (k.plik === t.plik_gguf) etykieta.append(wezel("span", "przypis", " · automatycznie"));
      const tdWybor = wezel("td", "nazwa-trybu");
      tdWybor.append(radio, " ", etykieta);
      const tdOcena = wezel("td");
      tdOcena.append(plakietkaDopasowania(k.ocena));
      const tr = wezel("tr");
      tr.append(tdWybor, wezel("td", "liczba w-prawo", fmtRozmiar(k.rozmiar)), tdOcena);
      tbody.append(tr);
    }
    tab.append(tbody);
    ramka.append(tab);
    s2.append(ramka, wezel("p", "przypis",
      "Niższa kwantyzacja to mniejszy plik i szybsze działanie, ale słabsze odpowiedzi. „Automatycznie” to wybór "
      + "aplikacji: zalecany kompromis, który mieści się w pamięci tego komputera."));
  } else if (d.pamiec.length) {
    const ramka = wezel("div", "tabela-przewijana");
    const tab = wezel("table", "tabela tabela-zwarta");
    const p = stanModeli.profil;
    tab.innerHTML = `<thead><tr><th scope="col">Kwantyzacja</th><th scope="col">Pamięć (szac.)</th><th scope="col">Z tego w RAM</th><th scope="col"></th></tr></thead>`;
    tab.querySelector("th:last-child").textContent = p?.gpu
      ? `Ocena dla ${p.gpu} · ${gb(p.vram_budzet)} GB VRAM dla modeli` : "Ocena dla tego komputera (CPU)";
    const tbody = wezel("tbody");
    for (const p of d.pamiec) {
      const tr = wezel("tr");
      const tdOcena = wezel("td");
      tdOcena.append(plakietkaDopasowania(p.ocena));
      tr.append(wezel("td", "nazwa-trybu", NAZWY_TRYBOW[p.tryb] || p.tryb), wezel("td", "liczba", `ok. ${fmtRozmiar(p.potrzeba)}`),
        wezel("td", "liczba", p.ram === null ? "nie da się przenieść" : p.ram ? `ok. ${fmtRozmiar(p.ram)}` : "–"), tdOcena);
      tbody.append(tr);
    }
    tab.append(tbody);
    ramka.append(tab);
    s2.append(ramka, wezel("p", "przypis",
      `Szacunek obejmuje rozmowę do ${fmt(d.kontekst_szacunku)} tokenów i narzut CUDA; dłuższa rozmowa zajmie więcej. `
      + "Rzeczywiste zużycie widać po załadowaniu we wskaźniku VRAM. W trybie 4-bit model musi się zmieścić w całości "
      + "na karcie (przenoszenie części do RAM w tym trybie nie działa); 8-bit trzyma przeniesioną część w RAM w czterokrotnie "
      + "większej postaci. Tryb „Automatycznie”: pełna precyzja, gdy model się mieści, potem 4-bit, a dla większych "
      + "modeli pełna precyzja z częścią w RAM (wolniej)."));
  } else {
    s2.append(wezel("p", "przypis", "Brak danych o rozmiarze wag – nie da się oszacować pamięci."));
  }

  // 3. Opis (karta modelu)
  const s3 = sekcja("Opis (karta modelu)");
  if (d.opis) {
    const opis = wezel("div", "tresc opis-modelu");
    renderujMarkdown(opis, d.opis);
    s3.append(opis, wezel("p", "przypis", "Obrazki z opisu nie są wczytywane, żeby nie łączyć się z obcymi serwerami."));
  } else {
    s3.append(wezel("p", "przypis", "Autor nie dodał opisu."));
  }

  // 4. Pliki i pochodzenie
  const s4 = sekcja("Pliki i pochodzenie");
  if (d.pochodzenie.length) {
    const rod = wezel("div", "pochodzenie");
    for (const p of d.pochodzenie) {
      const wiersz = wezel("div", "wiersz-pochodzenia");
      wiersz.append(wezel("span", "przypis", "Model bazowy"), linkHF(p.repo));
      wiersz.insertAdjacentHTML("beforeend", IK.strzalka);
      wiersz.append(wezel("span", "tag", RELACJE[p.relacja] || p.relacja));
      wiersz.insertAdjacentHTML("beforeend", IK.strzalka);
      wiersz.append(wezel("span", null, "ten model"));
      rod.append(wiersz);
    }
    s4.append(rod);
  }
  const plikiWidok = wezel("div");
  s4.append(plikiWidok);
  const pokazPliki = () => {
    if (!d.pliki.length) return;
    const ramka = wezel("div", "tabela-przewijana pliki");
    const tab = wezel("table", "tabela tabela-zwarta");
    tab.innerHTML = '<thead><tr><th scope="col">Plik</th><th scope="col" class="w-prawo">Rozmiar</th><th scope="col">Pobierany</th></tr></thead>';
    const tbody = wezel("tbody");
    let suma = 0;
    for (const p of d.pliki) {
      if (p.pobierany) suma += p.rozmiar || 0;
      const tr = wezel("tr", p.pobierany ? "" : "pominiety");
      tr.append(wezel("td", "nazwa-pliku", p.nazwa), wezel("td", "liczba w-prawo", p.rozmiar != null ? fmtRozmiar(p.rozmiar) : "–"),
        wezel("td", null, p.pobierany ? "tak" : (/\.(bin|pt|pth|pkl)$/i.test(p.nazwa) ? "nie – format pickle, pomijany" : "nie – zbędny")));
      tbody.append(tr);
    }
    tab.append(tbody);
    ramka.append(tab);
    plikiWidok.replaceChildren(ramka, wezel("p", "przypis", `${lokalny ? "Pliki modelu" : "Do pobrania"}: ${fmtRozmiar(suma)}`));
  };
  pokazPliki();
  em.oknoTresc.replaceChildren(s1, s2, s3, s4, sekcjaBezpieczenstwa(d, lokalny));
  em.oknoTresc.scrollTop = 0;

  // przycisk akcji jak w wierszu / na karcie
  ustawLinkZrodla(d.link, d.zrodlo === "modelscope");
  if (lokalny) {
    const m = stanModeli.lista.find((x) => x.id === d.id);
    const przyciski = [];
    if (m && m.kompletny && zaladowanyId() !== d.id) przyciski.push(przyciskM("Załaduj", "btn-p btn-normalny", () => zaladujZListy(d.id)));
    if (m?.kompletny && d.obrazy && !d.obrazy.zainstalowany) {  // D76: projektor obrazu do zainstalowanego modelu
      przyciski.push(przyciskM(`Dodaj obsługę obrazów (+${fmtRozmiar(d.obrazy.rozmiar)})`, "btn-normalny", async () => {
        try {
          await api("/api/modele/obrazy", { method: "POST", body: JSON.stringify({ repo_id: d.id }) });
          em.okno.close();
        } catch (e) {
          komunikat(e.message, true);
        }
      }));
    }
    if (m) {
      const usun = przyciskM("Odinstaluj", "btn-odinstaluj btn-normalny", () => odinstaluj(m));
      if (zaladowanyId() === d.id) { usun.disabled = true; usun.title = "Najpierw wyładuj model"; }
      przyciski.push(usun);
    }
    em.oknoAkcja.replaceChildren(...przyciski);
  } else {
    const w = stanModeli.wyniki.find((x) => x.id === d.id) || {
      id: d.id, gated: d.gated, wymaga_kodu: d.wymaga_kodu, dopasowanie: najlepszy?.ocena,
      zrodlo: d.zrodlo, safetensors: t.format === "gguf" || d.pliki.some((p) => p.nazwa.endsWith(".safetensors")),  // GGUF też obsługiwany
    };
    const kopia = { ...w, zainstalowany: d.zainstalowany || w.zainstalowany, obrazy: Boolean(d.obrazy) };
    if (d.obrazy) {  // D76: projektor obrazu, domyślnie razem z modelem
      const pole = Object.assign(wezel("input"), { type: "checkbox", id: "z-obrazami", checked: true });
      const etykieta = wezel("label", "przelacznik", `Obsługa obrazów – projektor ${d.obrazy.plik.match(/(BF16|F16|F32|Q8_0)/i)?.[1]?.toUpperCase() || "obrazu"} (+${fmtRozmiar(d.obrazy.rozmiar)})`);
      etykieta.prepend(pole);
      pole.addEventListener("change", () => { kopia.obrazy = pole.checked; odswiezWybor(); });
      s2.append(etykieta, wezel("p", "przypis", "Model zobaczy obrazy dodane do wiadomości. Projektor zajmuje dodatkowo ok. "
        + `${fmtRozmiar(d.obrazy.rozmiar)} pamięci karty albo RAM.`));
    }
    odswiezWybor = () => {
      // wybrany plik GGUF: pliki do pobrania, ocena i opis przycisku zgodne z wyborem
      const k = d.kwantyzacje.find((x) => x.plik === wybranyGguf);
      if (k) {
        for (const p of d.pliki) if (kandydaci.has(p.nazwa)) p.pobierany = p.nazwa === k.plik;
        Object.assign(kopia, { plik_gguf: k.plik, kwantyzacja: k.kwantyzacja, dopasowanie: k.ocena });
        pokazPliki();
      }
      const mmproj = d.pliki.find((p) => p.nazwa === d.obrazy?.plik);
      if (mmproj) { mmproj.pobierany = kopia.obrazy; pokazPliki(); }
      kopia.rozmiar = d.pliki.filter((p) => p.pobierany).reduce((a, p) => a + (p.rozmiar || 0), 0);
      const b = przyciskInstalacji(kopia, false);
      b.addEventListener("click", () => setTimeout(() => em.okno.close(), 0));
      em.oknoAkcja.replaceChildren(b);
    };
    odswiezWybor();
  }
}

function wierszBezpieczenstwa(ok, tekst) {
  const li = wezel("li", ok === true ? "bezp-ok" : ok === false ? "bezp-uwaga" : "bezp-info");
  li.innerHTML = ok === true ? IK.ok : ok === false ? IK.uwaga : "";
  li.append(document.createTextNode(tekst));
  return li;
}

function sekcjaBezpieczenstwa(d, lokalny) {
  const s = sekcja("Bezpieczeństwo");
  const b = d.bezpieczenstwo;
  const lista = wezel("ul", "lista-bezpieczenstwa");
  const autor = d.id.split("/")[0];

  if (b.autor.podobny_do) {
    lista.append(wierszBezpieczenstwa(false, `Autor „${autor}” ma nazwę łudząco podobną do oficjalnej organizacji `
      + `„${b.autor.podobny_do}”, ale nią nie jest. To częsty sposób podszywania się pod znane modele.`));
  } else if (b.autor.oficjalny) {
    lista.append(wierszBezpieczenstwa(true, `Autor „${autor}” to oficjalna organizacja twórcy modelu.`));
  } else {
    lista.append(wierszBezpieczenstwa(null, `Autor „${autor}” to twórca społecznościowy (nie organizacja, która wydała model bazowy).`));
  }

  if (!b.skan.wykonany) {
    lista.append(wierszBezpieczenstwa(null, lokalny ? "Brak zapisanego wyniku skanu Hugging Face (model zainstalowany wcześniej)."
      : "Hugging Face nie podał wyniku skanu bezpieczeństwa."));
  } else if (!b.skan.problemy.length) {
    lista.append(wierszBezpieczenstwa(true, "Skan Hugging Face (malware, pickle, wycieki kluczy): bez zastrzeżeń."));
  } else {
    const grozne = b.skan.problemy.filter((p) => p.pobierany);
    lista.append(wierszBezpieczenstwa(false, `Skan Hugging Face zgłosił problemy w plikach: ${b.skan.problemy.map((p) => p.plik).join(", ")}. `
      + (grozne.length ? "Dotyczą plików, które CzatAI by pobrał - instalacja zostanie zablokowana."
        : "Żaden z nich nie jest pobierany przez CzatAI (pomijamy np. pliki .bin).")));
  }

  lista.append(wierszBezpieczenstwa(true, "Wagi w formacie safetensors nie mogą zawierać kodu. Pliki pickle (.bin, .pt) są zawsze pomijane."));

  if (lokalny) {
    const w = b.weryfikacja;
    lista.append(w ? wierszBezpieczenstwa(true, `Pliki sprawdzone przy instalacji (SHA-256): ${w.pliki} ${w.pliki === 1 ? "plik" : "plików"}, `
      + `${fmtRozmiar(w.bajty)}, ${fmtData(w.data)}.`)
      : wierszBezpieczenstwa(null, "Pliki nie były sprawdzane sumą kontrolną (model zainstalowany przed wprowadzeniem weryfikacji)."));
  } else {
    lista.append(wierszBezpieczenstwa(null, "Po instalacji pliki wag zostaną sprawdzone sumą kontrolną SHA-256."));
  }
  s.append(lista);

  if (d.wymaga_kodu) {
    s.append(wezel("p", "przypis", "Model zawiera własny kod Pythona, który uruchomi się na tym komputerze."));
    const przycisk = przyciskM("Pokaż analizę kodu", "", async () => {
      przycisk.disabled = true;
      przycisk.lastChild.textContent = "Analizuję…";
      try {
        const a = await api(lokalny ? `/api/modele/kod?id=${encodeURIComponent(d.id)}` : `/api/hf/kod?id=${encodeURIComponent(d.id)}`);
        przycisk.replaceWith(widokAnalizyKodu(a));
      } catch (e) {
        przycisk.replaceWith(wezel("p", "blad-wiad", e.message));
      }
    });
    s.append(przycisk);
  }
  return s;
}

// --- odświeżanie tabeli przy zmianie stanu silnika ---

setInterval(() => {
  const s = stan.silnik;
  const klucz = `${s.stan}|${s.model_id}|${s.kwantyzacja}`;
  if (klucz !== stanModeli.kluczSilnika) {
    stanModeli.kluczSilnika = klucz;
    if (!em.widokModele.hidden && !em.panelZ.hidden) renderujTabele();
  }
}, 500);

// --- start ---

wczytajProfil();
polaczPostep();
// pierwszy widok po wczytaniu wszystkich skryptów (ustawienia.js ładuje się po tym pliku)
window.addEventListener("DOMContentLoaded", pokazWidok);
